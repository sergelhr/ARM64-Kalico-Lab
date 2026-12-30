#!/usr/bin/env python3
"""Generate a pinned Moonraker module for the image-managed Kalico deployment.
The original checkout is never modified. The compatibility status is read-only.
"""
import argparse
import ast
import hashlib
from pathlib import Path

SOURCE_BLOB = 'cd580c9c931c5856b4871cc8c34dfbc29ff01faa'

MANAGED = '''class ImageManagedKalico(BaseDeploy):
    """Kalico is deployed with the RatOS-Kalico image, not by Moonraker Git."""
    def __init__(self, config, connection):
        super().__init__(config)
        self.connection = connection

    async def refresh(self):
        # Only the updater's bookkeeping is refreshed. No network or Git I/O.
        self._save_state()

    async def update(self):
        raise self.server.error("Kalico is image-managed; use a RatOS-Kalico release.")

    def get_update_status(self):
        info = self.connection.klippy_info
        if not self.connection.is_connected() or not info.get("software_version"):
            # Native Mainsail omits undetected software rather than showing a
            # stale or invented version before the host identifies itself.
            return {}
        version = str(info["software_version"])
        valid = (info.get("app") == "Kalico"
                 and pathlib.Path(info.get("klipper_path", "")) in (
                     pathlib.Path("/home/pi/klipper"),
                     pathlib.Path("/home/pi/ratos-kalico-live/runtime"))
                 and version.endswith(("-gd13618c6", "-gd13618c6-dirty")))
        # Use the release-artifact status shape understood by Mainsail. This
        # is NOT a Git checkout updater. The offered version is the locally
        # pinned image version, not a claim about the latest upstream release.
        return {
            "name": "klipper", "configured_type": "zip", "channel": "stable",
            "channel_invalid": False, "debug_enabled": False,
            "is_valid": valid, "info_tags": ["desc=Kalico (image-managed / pinned)"],
            "owner": "KalicoCrew", "repo_name": "kalico",
            "version": version, "remote_version": version if valid else "?",
            "rollback_version": "?", "last_error": "", "anomalies": [],
            "warnings": [] if valid else ["Unexpected Kalico host identity or version; review the image."],
        }


'''


def once(text, old, new):
    if text.count(old) != 1:
        raise ValueError('Unexpected pinned Moonraker anchor: '+repr(old[:100]))
    return text.replace(old, new, 1)


def transform(raw):
    actual = hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
    if actual != SOURCE_BLOB:
        raise ValueError('Moonraker update_manager source is not the pinned blob')
    text = raw.decode()
    text = once(text, 'class UpdateManager:\n', MANAGED+'class UpdateManager:\n')
    text = once(text, '''        kclass = BaseDeploy
        if (
            os.path.exists(kcfg.get("path")) and
            os.path.exists(kcfg.get("env"))
        ):
            kclass = get_deploy_class(kcfg.get("type"), BaseDeploy)
        self.updaters['klipper'] = kclass(kcfg)
''', '''        # Keep the conventional internal key (RPC compatibility), but
        # never construct a GitDeploy for an image-managed Kalico runtime.
        self.updaters['klipper'] = ImageManagedKalico(kcfg, self.kconn)
''')
    start = text.index('    def _set_klipper_repo(self) -> None:\n')
    end = text.index('    async def _update_klipper_repo(', start)
    old = text[start:end]
    if 'AppType.detect(kconn.path)' not in old or 'self._update_klipper_repo' not in old:
        raise ValueError('Unexpected Moonraker identification flow')
    text = text[:start]+'''    def _set_klipper_repo(self) -> None:
        # Do not let an identified private runtime become a Git updater.
        if self.klippy_identified_evt is not None:
            self.klippy_identified_evt.set()
        if self.initial_refresh_complete:
            self.cmd_helper.notify_update_refreshed()

'''+text[end:]
    ast.parse(text)
    return text


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    args.destination.write_text(transform(args.source.read_bytes()))
