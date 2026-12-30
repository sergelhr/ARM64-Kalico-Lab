#!/usr/bin/env python3
"""Upgrade either installed firmware menu; only O2s gains direct USB access."""
from pathlib import Path
import sys
import importlib

usb = importlib.import_module("patch-usb")
once = usb.old.once
HERE = Path(__file__).resolve().parent
FILES = ("src/server/trpc.ts", *usb.FILES)
ROUTE = """
    candidateIdentify: publicProcedure
        .input(z.object({ board: z.literal('ldo-orbitool-o2s-t0'), confirmed: z.literal(true) }))
        .mutation(() => identifyCandidate()),
"""
ISOLATION = """                            {firmwareBoard === 'ldo-orbitool-o2s-t0' && (
                                <label className="flex items-start gap-2">
                                    <input type="checkbox" checked={confirmed} disabled={action != null}
                                        onChange={e => setConfirmed(e.target.checked)} />
                                    <span>Klipper is stopped, the Orbitool is connected normally, and heaters, motors and relay signal are electrically isolated.</span>
                                </label>
                            )}
"""
DISPLAY = """                            {firmwareBoard === 'ldo-orbitool-o2s-t0' ? (
                                <>
                                    {ISOLATION_PLACEHOLDER}
                                    <button type="button" className="rounded border px-3 py-2"
                                        disabled={!confirmed || action != null}
                                        onClick={() => { void callFirmware('identify'); }}>
                                        {action === 'identify' ? 'Detecting firmware…' : 'Detect installed USB firmware'}
                                    </button>
                                </>
                            ) : (
                                <>
                                    <button type="button" className="rounded border px-3 py-2" disabled={installed.isFetching}
                                        onClick={() => { void installed.refetch(); }}>Check installed firmware</button>
                                    {observed?.source !== 'connected' && <pre className="whitespace-pre-wrap break-all rounded bg-zinc-800 p-2 text-xs">
                                        {'sudo ratos-kalico-arm-flash ' + firmwareBoard + ' --identify-only --heaters-and-motors-isolated --relay-isolated'}
                                    </pre>}
                                </>
                            )}
""".replace("                                    {ISOLATION_PLACEHOLDER}\n", ISOLATION)
# The outer O2s conditional already guards the checkbox; JSX fragment nesting is intentional.

def patch(root):
    root=Path(root)
    router=root/usb.FILES[0]
    if "installedFirmware: publicProcedure" not in router.read_text():
        usb.patch(root)
    pending={}
    for rel in FILES:
        p=root/rel
        if not p.is_file() or p.is_symlink(): raise RuntimeError("Unexpected source "+rel)
        s=p.read_text()
        if rel.endswith('/trpc.ts'):
            # The preview middleware has separate query and mutation allowlists.
            # installedFirmware reads Moonraker/report data only; never allow all queries.
            s=once(s,'"mcu.firmwareReview"]);','"mcu.firmwareReview", "mcu.installedFirmware"]);')
            s=once(s,'"mcu.candidateCompile", "mcu.candidateFlash"','"mcu.candidateCompile", "mcu.candidateFlash", "mcu.candidateIdentify"')
        elif rel.endswith('/mcu.ts'):
            s=once(s,'compileCandidate, flashCandidate, installedFirmware }','compileCandidate, flashCandidate, installedFirmware, identifyCandidate }')
            s=once(s,'    candidateCompile: publicProcedure',ROUTE+'    candidateCompile: publicProcedure')
        elif rel.endswith('/flash.tsx'):
            s=once(s,"    const currentCandidate = candidate?.board === firmwareBoard ? candidate : null;",
                       "    const currentCandidate = candidate?.board === firmwareBoard ? candidate : null;\n    React.useEffect(() => { setConfirmed(false); }, [firmwareBoard]);")
            s=once(s,"React.useState<'compile' | 'flash' | null>","React.useState<'compile' | 'flash' | 'identify' | null>")
            s=once(s,"(operation: 'compile' | 'flash')","(operation: 'compile' | 'flash' | 'identify')")
            s=once(s,"        setAction(operation);","        if (operation === 'identify' && (firmwareBoard !== 'ldo-orbitool-o2s-t0' || !confirmed)) return;\n        setAction(operation);")
            s=once(s,"operation === 'compile' ? 'candidateCompile' : 'candidateFlash'","operation === 'compile' ? 'candidateCompile' : operation === 'identify' ? 'candidateIdentify' : 'candidateFlash'")
            s=once(s,"operation === 'compile' ? {board: firmwareBoard} :", "operation === 'compile' ? {board: firmwareBoard} : operation === 'identify' ? {board: firmwareBoard, confirmed: true} :")
            s=once(s,"Flash the physically isolated, explicitly authorized selected board?","Confirm firmware write to the selected, physically isolated board?")
            s=once(s,"Check the Pi authorization terminal.","Check the firmware service result.")
            # Keep the existing historical report only for boards other than the directly identified T0.
            s=once(s,"{supported && (","{supported && firmwareBoard !== 'ldo-orbitool-o2s-t0' && (")
            s=once(s,"Last attended USB identification","Last USB identification")
            s=once(s,"No current firmware identity. When Klipper is stopped, use the isolated USB identification below.","No current firmware identity. Use the USB identification button below when Klipper is stopped.")
            start=s.index('                            <button type="button" className="rounded border px-3 py-2" disabled={installed.isFetching}')
            end=s.index('                        </div>',start)
            s=s[:start]+DISPLAY+s[end:]
            start=s.index("                                        <p>Automatic USB flashing (RatOS-style)")
            end=s.index("                                    </>",start)
            s=s[:start]+'''                                        <p>Automatic USB flashing: the wizard checks the installed firmware, enters the bootloader, writes only if needed, and verifies the returned toolboard. No terminal authorization or BOOT/RESET buttons.</p>
'''+s[end:]
            s=once(s,'                                <label className="flex items-start gap-2"><input type="checkbox" checked={confirmed}',"                                {firmwareBoard !== 'ldo-orbitool-o2s-t0' && <label className=\"flex items-start gap-2\"><input type=\"checkbox\" checked={confirmed}")
            s=once(s,"                                </label>\n                                <button type=\"button\" className=\"rounded border border-amber-500","                                </label>}\n                                <button type=\"button\" className=\"rounded border border-amber-500")
            s=once(s,"USB firmware flashing requires a separate short-lived operator authorization; printer activation remains disabled.","Orbitool USB flashing is available directly after isolation confirmation. Manta manual DFU is unchanged; printer activation remains disabled.")
            s=once(s,"This is a historical bench report, not live detection. The read-only protocol test does not qualify pin I/O, cross-MCU scheduling or printer operation.","Firmware identification does not qualify pin I/O, cross-MCU scheduling or printer operation.")
            s=once(s,"disabled: !canReview","disabled: !canReview || action != null")
        elif rel.endswith('/page.tsx'):
            s=once(s,"explicit authorized USB firmware updates","Orbitool USB firmware updates from the wizard")
        else:
            s=(HERE/"firmware.ts").read_text()
        pending[p]=s
    for p,s in pending.items(): p.write_text(s)

if __name__=="__main__":
    patch(sys.argv[1])
