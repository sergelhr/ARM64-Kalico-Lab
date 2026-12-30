# Phase 7C UI2 — firmware-independent configuration review

The CM5 successfully displayed printer and mainboard selection with UI1.
The original wizard then required a firmware version or USB detection to
advance: boardVersion stops/restarts Klipper and is intentionally blocked,
and Next was disabled for an undetected board.

This patch changes only four UI files. It requires the exact pinned
Configurator source and the already-applied UI1 patch hashes. The MCU
screen shows USB detection separately from firmware verification and offers
**Continue without firmware validation** for a selected board. A required
mainboard/toolboard must still be selected. It never starts/stops Klipper,
queries firmware, compiles, nor flashes. The existing nested wizard
navigation proceeds to the next top-level step. Final confirmation is now
a candidate configuration diff review; the save action and "start printing"
completion are removed. The tRPC security policy stays unchanged.

Actual pinned sources were patched in a fixture and static tests passed.
A device production rebuild and browser workflow test remain necessary.

## Install on the existing CM5
From the Ubuntu VM checkout of the first hotfix:

```bash
cd ~/RatOS-Kalico-phase7c-ui
git fetch origin kalico/phase-7c-ui2
git worktree add --detach ~/RatOS-Kalico-phase7c-ui2 FETCH_HEAD
scp -r ~/RatOS-Kalico-phase7c-ui2/phase7c-ui2 pi@192.168.1.123:~/
```

On the CM5 as pi:

```bash
bash ~/phase7c-ui2/repair.sh
```

The repair backs up the current UI1 sources and build, requires 3 GiB
free on the Pi, rebuilds only Configurator and rolls back on failure.
Keep the previous backup/images. Reload the SSH-tunneled browser.
Choose printer, mainboard and toolboard again, then use the new review
button at each firmware step. Confirm the final hardware and candidate
file review. There is no live save, firmware validation or hardware
commissioning; no GitHub Actions.
