#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
bash -n phase1/overlay/10-kalico
bash -n phase1/overlay/files/versions.env
bash -n phase1/custopizer.conf
source phase1/overlay/files/versions.env
[[ "$MAINSAILOS_VERSION" == 3.0.2 ]]
[[ "$MAINSAILOS_IMAGE_URL" == https://github.com/mainsail-crew/MainsailOS/releases/download/3.0.2/*arm64*trixie*.img.xz ]]
[[ "$MAINSAILOS_IMAGE_SHA256" =~ ^[a-f0-9]{64}$ ]]
[[ "$KALICO_COMMIT" =~ ^[a-f0-9]{40}$ ]]
[[ "$KALICO_REPO" == https://github.com/KalicoCrew/kalico.git ]]
[[ "$KALICO_BRANCH" == main ]]
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s phase1/tests -v
