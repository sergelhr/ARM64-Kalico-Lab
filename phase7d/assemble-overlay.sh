#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
dest=$(realpath -m "${1:?empty destination}")
bash phase7c/assemble-overlay.sh "$dest"
mv "$dest/files/patch_configurator.py" "$dest/files/patch_configurator_base.py"
cp -a phase7d/overlay/. "$dest/"
cp phase7c-ui/patch_ui.py phase7c-ui2/patch_firmware_preview.py "$dest/files/"
python3 - "$dest/files/smoke_configurator.sh" <<'PY'
import sys
from pathlib import Path
p=Path(sys.argv[1])
s=p.read_text()
needle='echo "Preview smoke checks passed"'
assert s.count(needle)==1
p.write_text(s.replace(needle, """[[ "$(curl --silent --output /dev/null --write-out '%{http_code}' "$url/api/debug-zip")" == 403 ]]
echo "Preview smoke checks passed (including debug archive denial)" """))
PY
bash -n "$dest/77-remaining-runtime"
test -x "$dest/77-remaining-runtime"
