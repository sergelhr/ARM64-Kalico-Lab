#!/usr/bin/env python3
"""Extend the Phase 7E report reader; retain every existing denied route."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "phase7e/overlay/files"))
from patch_firmware_review import ROUTE, PANEL, replace

EXTRA = """					bench_protocol_compatible: z.boolean().optional(),
					protocol_scope: z.literal('identify-get_config-clocksync-only').optional(),
					dictionary_matches: z.boolean().optional(),
					clock_hz: z.number().finite().positive().optional(),
					estimated_clock_hz: z.number().finite().positive().optional(),
					clock_error_pct: z.number().finite().nonnegative().optional(),
					clock_progress_windows: z.number().int().min(0).optional(),
"""
NEW_ROUTE = replace(ROUTE, "\t\t\t\t\tprotocol_compatible: z.null(),\n",
                    "\t\t\t\t\tprotocol_compatible: z.null(),\n" + EXTRA)
DETAIL = """                                {report.bench_protocol_compatible != null && (
                                    <div className="space-y-1">
                                        <p className="font-medium">Native read-only MCU protocol: {report.bench_protocol_compatible ? 'passed' : 'not passed'}</p>
                                        <p>Scope: identify, get_config, clock synchronization only.</p>
                                        {report.dictionary_matches != null && <p>Reviewed firmware dictionary: {report.dictionary_matches ? 'matches' : 'mismatch'}</p>}
                                        {report.clock_hz != null && report.estimated_clock_hz != null && (
                                            <p>Clock: {report.estimated_clock_hz} Hz measured / {report.clock_hz} Hz declared ({report.clock_error_pct}% deviation).</p>
                                        )}
                                        {report.clock_progress_windows != null && <p>Clock progress windows: {report.clock_progress_windows} / 5</p>}
                                    </div>
                                )}
"""
NEW_PANEL = replace(PANEL, "                                {report.error && <p>{report.error}</p>}\n",
                    DETAIL + "                                {report.error && <p>{report.error}</p>}\n")
NEW_PANEL = replace(NEW_PANEL,
    "This is the last observed firmware identity, not live USB detection or proof of protocol compatibility.",
    "This is a historical bench report, not live detection. The read-only protocol test does not qualify pin I/O, cross-MCU scheduling or printer operation.")


def patch(root):
    root = Path(root)
    router = root / "src/server/routers/mcu.ts"
    panel = root / "src/components/setup-steps/mcu/flash.tsx"
    trpc = root / "src/server/trpc.ts"
    for p in (router, panel, trpc):
        if not p.is_file() or p.is_symlink():
            raise RuntimeError("Unexpected UI source " + str(p))
    if '"mcu.firmwareReview"' not in trpc.read_text():
        raise RuntimeError("Phase 7E review allowlist absent")
    old_panel = panel.read_text()
    if old_panel != PANEL:
        raise RuntimeError("Expected unmodified Phase 7E firmware panel")
    new_router = replace(router.read_text(), ROUTE, NEW_ROUTE)
    router.write_text(new_router)
    panel.write_text(NEW_PANEL)


if __name__ == "__main__":
    patch(sys.argv[1])
