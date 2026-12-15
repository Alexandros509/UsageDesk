"""Refresh the local, pinnable copy after all packaged smoke tests pass."""

import shutil
import tempfile
import tomllib
from pathlib import Path


def promote(dist, version):
    root = dist.resolve(strict=True)
    source = (root / version / 'UsageDesk').resolve(strict=True)
    if not source.is_relative_to(root) or not (source / 'UsageDesk.exe').is_file():
        raise ValueError('Invalid UsageDesk bundle')
    current = root / 'current'
    marker = '.usagedesk-build'
    if current.is_symlink() or current.is_junction() or (
        current.exists() and not (current / marker).is_file()
    ):
        raise ValueError('Refusing to replace an unmanaged dist/current')
    if current.exists():
        import win32file

        handle = win32file.CreateFile(str(current / 'UsageDesk.exe'), win32file.GENERIC_READ,
                                      0, None, win32file.OPEN_EXISTING, 0, None)
        handle.Close()
    with tempfile.TemporaryDirectory(dir=root) as temp:
        staged = Path(temp) / 'new'
        shutil.copytree(source, staged)
        (staged / marker).write_text(version, encoding='utf-8')
        backup = root / (Path(temp).name + '-previous')
        if current.exists():
            current.rename(backup)
        try:
            staged.rename(current)
        except OSError:
            if backup.exists():
                backup.rename(current)
            raise
        if backup.exists():
            print(f'Previous local copy retained at {backup}')
    return current / 'UsageDesk.exe'


if __name__ == '__main__':
    project = Path(__file__).resolve().parents[1]
    version = tomllib.loads((project / 'pyproject.toml').read_text(encoding='utf-8'))['project']['version']
    print(promote(project / 'dist', version))
