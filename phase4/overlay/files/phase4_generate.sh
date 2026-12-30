#!/usr/bin/env bash
# Run as an unprivileged user with a pinned checkout and installed dependencies.
set -Eeuo pipefail
repo=$(realpath "${1:?Configurator directory}")
kalico=$(realpath "${2:?Kalico directory}")
out=$(realpath "${3:?empty output directory}")
assets=$(realpath "${4:?Phase 4 assets directory}")
python=${5:-python3}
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
export PHASE4_OUTPUT="$out"
export PHASE4_WORKDIR="$scratch/work"
export PHASE4_ENV_FILE="$envfile"
export CI=true NEXT_TELEMETRY_DISABLED=1
cd "$repo/src"
pnpm exec vitest run __tests__/phase4-review.test.ts --pool=forks --maxWorkers=1 --minWorkers=1
"$python" "$assets/check_generated.py" "$repo" "$kalico" "$out"
# Bundled production-style CLI, limited to inspection of a supplied copy.
pnpm build:cli
if [[ ! -s bin/ratos-postprocess-preview.mjs ]]; then
    echo "Expected CLI bundle missing; listing build outputs"
    find "$repo/src" -maxdepth 3 -type f -name '*postprocess-preview*' -print
    ls -la bin || true
    exit 1
fi
echo "CLI bundle present"
ls -lh bin/ratos-postprocess-preview.mjs
cp __tests__/server/gcode-processor/fixtures/other/small_PS_2.8.0.gcode "$scratch/work/fixture.gcode"
sha256sum "$scratch/work/fixture.gcode" > "$scratch/fixture.sha256"
# Use production log mode so stdout is a clean NDJSON stream. Environment
# values still point at an isolated scratch folder.
sed -i 's/^NODE_ENV=test$/NODE_ENV=production/' "$envfile"
export NODE_ENV=production
if ! node bin/ratos-postprocess-preview.mjs postprocess --non-interactive "$scratch/work/fixture.gcode" > "$out/postprocessor-cli.ndjson"; then
    echo "Offline CLI returned failure"
    cat "$out/postprocessor-cli.ndjson"
    if [[ -f "$scratch/logs/ratos-preview.log" ]]; then tail -n 25 "$scratch/logs/ratos-preview.log"; fi
    exit 1
fi
cat "$out/postprocessor-cli.ndjson"
sha256sum --check "$scratch/fixture.sha256"
"$python" "$assets/check_cli.py" "$out/postprocessor-cli.ndjson"
# It must refuse files outside the isolated work dir and any overwrite option.
if node bin/ratos-postprocess-preview.mjs postprocess --non-interactive "$scratch/work/fixture.gcode" --overwrite-input; then
    echo "CLI allowed overwrite operation"; exit 1
fi
if node bin/ratos-postprocess-preview.mjs postprocess --non-interactive "$repo/src/__tests__/server/gcode-processor/fixtures/other/small_PS_2.8.0.gcode"; then
    echo "CLI allowed input outside staging"; exit 1
fi
[[ ! -e "$scratch/config/printer.cfg" && ! -e "$scratch/config/RatOS.cfg" ]]
[[ ! -e "$scratch/data/last-printer-settings.json" ]]
echo "Review files generated; no live config saved"
