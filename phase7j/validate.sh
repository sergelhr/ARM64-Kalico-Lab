#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
bash phase7i/validate.sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s phase7j/tests -v
echo 'Phase 7J read-only preflight local validation passed; physical commissioning remains blocked.'
