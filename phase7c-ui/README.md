# Phase 7C UI hotfix — on-device preview repair

The owner's actual boot audit passed (native probe, mesh, offsets and
safe homing review; no hardware tested). All four systemd services were
active and USB enumeration worked. The Configurator page returned HTTP
200, but the client raised the deliberate tRPC preview FORBIDDEN error.

The pinned SidebarNav calls debugFileList.useSuspenseQuery() while
constructing the Debug ZIP modal, regardless of whether it is open.
Remove that widget rather than allow the restricted endpoint. Also
disable the raw debug ZIP download route. An SSH tunnel to port 3000
does not forward the upstream same-host Moonraker websocket. Keep
wizard selection state in Recoil memory, with no live database sync or
websocket. Reloading the page can discard those selections. Moonraker
status can appear disconnected inside this preview; Mainsail remains
separate and unaffected.

No tRPC allowlist is widened. Saving, firmware flashing, system changes
and macro activation remain blocked. This only repairs the preview UI;
hardware commissioning is still prohibited.

The patch was checked against the exact four source files from the
pinned Configurator commit. Four local static tests passed; the actual
Next production rebuild and browser rendering still need device review.

## Transfer from Ubuntu VM (no Actions)

From the Phase 7C worktree:
```bash
git fetch origin kalico/phase-7c-ui
git worktree add --detach ~/RatOS-Kalico-phase7c-ui FETCH_HEAD
scp -r ~/RatOS-Kalico-phase7c-ui/phase7c-ui pi@192.168.1.123:~/
```

On the CM5, logged in as pi:
```bash
bash ~/phase7c-ui/repair.sh
```

This checks the image manifest and Configurator pin, requires 3 GiB
free disk, backs up the four sources and old compiled build, rebuilds
only Configurator with its installed dependencies, then restarts only
the Configurator service. It rolls back if rebuilding or HTTP smoke
checks fail. Retain the successful backup until the wizard has been
tested. Do not delete the previous SD image.

Keep the Windows SSH tunnel active. Reload
http://127.0.0.1:3000/configure/wizard with Ctrl+F5, then try selecting
a printer model and size. Do not flash, save or apply configuration.
If the page still crashes, capture the failing tRPC request name on
the browser Network tab and journalctl logs. Browser-level verification
is necessary before merging this repair into the image overlays.
