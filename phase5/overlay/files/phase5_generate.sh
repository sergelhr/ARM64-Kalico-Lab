#!/usr/bin/env bash
# Run as an unprivileged user with a pinned checkout and installed dependencies.
set -Eeuo pipefail
repo=$(realpath "${1:?Configurator directory}")
kalico=$(realpath "${2:?Kalico directory}")
out=$(realpath "${3:?empty output directory}")
assets=$(realpath "${4:?Phase 5 assets directory}")
python=${5:-python3}
[[ -f "$assets/phase5-profile.json" && -f "$assets/check_phase5.py" ]] || { echo "Missing Phase 5 assets directory: $assets"; exit 1; }
[[ -d "$out" && -z "$(ls -A "$out")" ]]
[[ "$(id -u)" != 0 ]] || { echo "Run review generator as an unprivileged user"; exit 1; }
scratch=$(mktemp -d)
envfile="$repo/src/.env.test.local"
[[ ! -e "$envfile" && ! -L "$envfile" ]]
cleanup() { rm -f -- "$envfile"; rm -rf -- "$scratch"; }
trap cleanup EXIT
mkdir -p "$scratch"/{config,logs,data,venv,moonraker,work}
ln -s "$repo/configuration" "$scratch/config/RatOS"
cat > "$envfile" <<EOF
USER=$(id -un)
NODE_ENV=test
RATOS_CONFIGURATION_PATH=$repo/configuration
RATOS_SCRIPT_DIR=$repo/src/scripts
KLIPPER_CONFIG_PATH=$scratch/config
KLIPPER_DIR=$kalico
KLIPPER_ENV=$scratch/venv
MOONRAKER_DIR=$scratch/moonraker
LOG_FILE=$scratch/logs/ratos-preview.log
RATOS_DATA_DIR=$scratch/data
EOF
set -a
source "$envfile"
set +a
export PHASE5_OUTPUT="$out"
export PHASE5_PROFILE="$assets/phase5-profile.json"
export PHASE4_WORKDIR="$scratch/work"
export PHASE4_ENV_FILE="$envfile"
export CI=true NEXT_TELEMETRY_DISABLED=1
cd "$repo/src"
pnpm exec vitest run __tests__/phase5-review.test.ts --pool=forks --maxWorkers=1 --minWorkers=1
"$python" "$assets/check_phase5.py" "$repo" "$kalico" "$out"
[[ ! -e "$scratch/config/printer.cfg" && ! -e "$scratch/config/RatOS.cfg" ]]
[[ ! -e "$scratch/data/last-printer-settings.json" ]]
echo "Phase 5 review complete; no live configuration saved"
