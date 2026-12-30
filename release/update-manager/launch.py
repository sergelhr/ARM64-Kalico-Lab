#!/usr/bin/env python3
"""Fail-closed service launcher for the root-owned generated updater module."""
import hashlib
import importlib.abc
import importlib.util
from pathlib import Path
import sys

MODULE = 'moonraker.components.update_manager.update_manager'
HOME = Path('/home/pi/moonraker')
ROOT = Path('/usr/local/share/ratos-kalico-update-manager')
SOURCE_BLOB = 'cd580c9c931c5856b4871cc8c34dfbc29ff01faa'


class ManagedFinder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == MODULE:
            spec = importlib.util.spec_from_file_location(fullname, ROOT/'managed_update_manager.py')
            if spec is None or spec.loader is None:
                raise ImportError('Missing image-managed updater')
            return spec
        return None


def main():
    # The stock service passes -m moonraker in MOONRAKER_ARGS; preserve its
    # remaining command-line options and all environment-based paths.
    if sys.argv[1:3] != ['-m', 'moonraker']:
        raise SystemExit('Unexpected Moonraker service arguments')
    original = HOME/'moonraker/components/update_manager/update_manager.py'
    raw = original.read_bytes()
    digest = hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
    if digest != SOURCE_BLOB:
        raise SystemExit('Moonraker source changed; requalify RatOS-Kalico updater')
    sys.path.insert(0, str(HOME))
    sys.meta_path.insert(0, ManagedFinder())
    # Preload and check the exact managed implementation before server startup.
    from moonraker.components.update_manager import update_manager
    if Path(update_manager.__file__).resolve() != (ROOT/'managed_update_manager.py').resolve():
        raise SystemExit('Managed updater not loaded')
    if not hasattr(update_manager, 'ImageManagedKalico'):
        raise SystemExit('Managed updater class missing')
    sys.argv = ['moonraker', *sys.argv[3:]]
    from moonraker.server import main as moonraker_main
    moonraker_main()


if __name__ == '__main__':
    main()
