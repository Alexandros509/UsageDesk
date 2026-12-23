"""Run an official CLI as a short, hidden and cancellable child process.

Output stays in memory and is never logged.
"""

import json
import queue
import subprocess
import threading
import time
from pathlib import Path

from .ports import ProviderError

OUTPUT_LIMIT = 1024 * 1024
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def validate(value, code, suffixes=('.exe',)):
    if not isinstance(value, (str, Path)) or not str(value):
        raise ProviderError(code)
    path = Path(value)
    if not path.is_absolute() or path.suffix.casefold() not in suffixes or not path.is_file():
        raise ProviderError(code)
    return path


def first_valid(candidates, check):
    for value in candidates:
        try:
            return check(value)
        except ProviderError:
            continue
    return None


def start(command, cancel, workspace, failed, popen, **options):
    if cancel.is_set():
        raise ProviderError('CANCELLED')
    workspace.mkdir(parents=True, exist_ok=True)
    try:
        return popen([str(part) for part in command], cwd=str(workspace), stdout=subprocess.PIPE,
                     stderr=subprocess.DEVNULL, creationflags=NO_WINDOW, **options)
    except OSError:
        raise ProviderError(failed) from None


def kill(process):
    """End only the process started here, including the child of a .cmd launcher."""
    subprocess.run(['taskkill', '/T', '/F', '/PID', str(process.pid)], stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, creationflags=NO_WINDOW, check=False)
    process.kill()
    process.wait(timeout=3)


def run_cli(command, cancel, workspace, failed, *, timeout=30, env=None, popen=subprocess.Popen):
    """Return the exit code and the output of a command that ends by itself."""
    process = start(command, cancel, workspace, failed, popen, stdin=subprocess.DEVNULL, env=env)
    chunks, total = [], 0
    overflow, done, read_failed = threading.Event(), threading.Event(), threading.Event()

    def read():
        nonlocal total
        try:
            while chunk := process.stdout.read(65536):
                total += len(chunk)
                if total > OUTPUT_LIMIT:
                    overflow.set()
                    break
                chunks.append(chunk)
        except OSError:
            read_failed.set()
        finally:
            done.set()

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    deadline = time.monotonic() + timeout
    try:
        while process.poll() is None:
            if cancel.wait(.05):
                raise ProviderError('CANCELLED')
            if overflow.is_set():
                raise ProviderError('PARSE_ERROR')
            if time.monotonic() >= deadline:
                raise ProviderError('TIMEOUT')
        reader.join(1)
        if cancel.is_set():
            raise ProviderError('CANCELLED')
        if overflow.is_set() or read_failed.is_set() or not done.is_set():
            raise ProviderError('PARSE_ERROR')
        return process.returncode, b''.join(chunks)
    finally:
        if process.poll() is None:
            kill(process)
        reader.join(1)
        if done.is_set():
            process.stdout.close()


class CliServer:
    """A CLI that answers JSON-RPC lines on stdin and stdout until its input closes."""

    def __init__(self, command, cancel, workspace, failed, *, timeout=30, popen=subprocess.Popen,
                 envelope=None, auth_error=None):
        self.cancel, self.failed = cancel, failed
        self.envelope, self.auth_error = envelope or {}, auth_error
        self.lines = queue.Queue()
        self.process = start(command, cancel, workspace, failed, popen, stdin=subprocess.PIPE)
        self.deadline = time.monotonic() + timeout
        self.reader = threading.Thread(target=self.read, daemon=True)
        self.reader.start()

    def read(self):
        total = 0
        try:
            while line := self.process.stdout.readline(OUTPUT_LIMIT):
                total += len(line)
                if total > OUTPUT_LIMIT:
                    break
                self.lines.put(line)
        except (OSError, ValueError):
            pass
        self.lines.put(None)

    def send(self, message):
        try:
            self.process.stdin.write(json.dumps({**self.envelope, **message}).encode() + b'\n')
            self.process.stdin.flush()
        except OSError:
            raise ProviderError(self.failed) from None

    def ask(self, number, method, params=None):
        self.send({'id': number, 'method': method, 'params': params})
        while True:
            if self.cancel.is_set():
                raise ProviderError('CANCELLED')
            if time.monotonic() >= self.deadline:
                raise ProviderError('TIMEOUT')
            try:
                line = self.lines.get(timeout=.05)
            except queue.Empty:
                continue
            if line is None:
                raise ProviderError(self.failed)
            try:
                reply = json.loads(line)
            except ValueError:
                raise ProviderError('PARSE_ERROR') from None
            if not isinstance(reply, dict) or reply.get('id') != number or 'method' in reply:
                continue  # Notifications and server requests are not answers.
            if 'error' in reply:
                error = reply['error']
                code = error.get('code') if isinstance(error, dict) else None
                signed_out = self.auth_error is not None and code == self.auth_error
                raise ProviderError('AUTH_REQUIRED' if signed_out else self.failed)
            result = reply.get('result')
            if not isinstance(result, dict):
                raise ProviderError('PARSE_ERROR')
            return result

    def __enter__(self):
        return self

    def __exit__(self, *_):
        try:
            self.process.stdin.close()  # The server exits by itself when its input closes.
        except OSError:
            pass
        try:
            self.process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            kill(self.process)
        self.reader.join(1)
        if not self.reader.is_alive():
            self.process.stdout.close()
