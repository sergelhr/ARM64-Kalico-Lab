#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
bash phase8/validate.sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s phase8b/tests -v
