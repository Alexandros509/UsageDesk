"""A link to an official CLI. The CLI owns sign-in; only its path is remembered here."""

import threading
from pathlib import Path

from .ports import ProviderError


class CliSession:
    key = ''

    def __init__(self, vault, directory, runner):
        self.vault, self.directory, self.runner = vault, directory, runner
        self.tokens = None  # Link preference only, never a credential.
        self.cli_path = None
        self.epoch = 0
        self.lock = threading.RLock()
        self.cancel = threading.Event()

    def validate(self, path):
        raise NotImplementedError

    def normalize(self, body):
        raise NotImplementedError

    def check(self, epoch):
        if epoch != self.epoch or self.cancel.is_set():
            raise ProviderError('CANCELLED')

    def reset(self, delete=False):
        with self.lock:
            self.cancel.set()
            self.cancel = threading.Event()
            self.epoch += 1
            self.tokens = self.cli_path = None
            if delete:
                self.vault.delete(self.key)
            return self.epoch

    def restore(self, epoch):
        with self.lock:
            self.check(epoch)
            saved = self.vault.load(self.key)
            if not saved or saved.get('cli_link') is not True:
                return False
            value = saved.get('cli_path')
            if not isinstance(value, str):
                raise ProviderError('STORAGE_ERROR')
            self.cli_path, self.tokens = Path(value), True
            return True

    def connect(self, epoch, path):
        path = self.validate(path)
        with self.lock:
            self.check(epoch)
            self.vault.save(self.key, {'cli_link': True, 'cli_path': str(path)})
            self.cli_path, self.tokens = path, True
        return self.fetch(epoch)

    def fetch(self, epoch):
        with self.lock:
            self.check(epoch)
            path, cancel = self.cli_path, self.cancel
            if self.tokens is None:
                raise ProviderError('AUTH_REQUIRED')
        value = self.normalize(self.runner(path, cancel, self.directory / f'{self.key}-workspace'))
        with self.lock:
            self.check(epoch)
        return value
