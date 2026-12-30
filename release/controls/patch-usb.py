#!/usr/bin/env python3
"""Upgrade the exact controls menu; no legacy mutation permissions reopened."""
from pathlib import Path
import sys
from importlib.util import spec_from_file_location, module_from_spec
HERE=Path(__file__).resolve().parent
spec=spec_from_file_location("controls_patch", HERE/"patch.py")
old=module_from_spec(spec);spec.loader.exec_module(old)

FILES=("src/server/routers/mcu.ts", "src/components/setup-steps/mcu/flash.tsx",
       "src/server/helpers/ratos-kalico-firmware.ts", "src/app/wizard/page.tsx")
ROUTE="""
    installedFirmware: publicProcedure
        .input(z.object({ board: z.enum(firmwareBoards) }))
        .query(({ input }) => installedFirmware(input.board)),
"""
HOOK="""
    const installed = trpc.mcu.installedFirmware.useQuery(
        { board: firmwareBoard ?? 'btt-manta-m8p-20' },
        { enabled: firmwareBoard != null, refetchOnWindowFocus: true, retry: false, refetchInterval: 10000 },
    );
    const observed = firmwareBoard != null && installed.data?.board === firmwareBoard ? installed.data : null;
"""
DISPLAY="""
                        <div className="space-y-2 border-b border-zinc-500 pb-3">
                            <p className="font-medium">Installed firmware</p>
                            {observed?.version != null ? (
                                <>
                                    <p>{observed.app} {observed.version} · {observed.mcu}</p>
                                    <p>{observed.source === 'connected' ? 'Connected MCU' : 'Last attended USB identification'} · {observed.checked_at}</p>
                                    <p>{observed.sourceMatches ? 'Installed firmware source matches this Kalico host.' : 'Different or unconfirmed firmware source.'} This is not a full hardware test.</p>
                                </>
                            ) : <p>{installed.isFetching ? 'Checking…' : 'No current firmware identity. When Klipper is stopped, use the isolated USB identification below.'}</p>}
                            <button type="button" className="rounded border px-3 py-2" disabled={installed.isFetching}
                                onClick={() => { void installed.refetch(); }}>Check installed firmware</button>
                            {observed?.source !== 'connected' && <pre className="whitespace-pre-wrap break-all rounded bg-zinc-800 p-2 text-xs">
                                {'sudo ratos-kalico-arm-flash ' + firmwareBoard + ' --identify-only --heaters-and-motors-isolated --relay-isolated'}
                            </pre>}
                        </div>
"""
AUTO_PANEL="""
                                {observed?.dictionarySha256 != null && observed.dictionarySha256 === currentCandidate.dictionarySha256 &&
                                    <p className="text-green-500">Last USB identification matches the compiled firmware dictionary. Automatic flashing will skip a matching board.</p>}
                                {firmwareBoard === 'ldo-orbitool-o2s-t0' ? (
                                    <>
                                        <p>Automatic USB flashing (RatOS-style): leave the Orbitool connected in normal USB mode. Stop Klipper, isolate heaters, motors and relay, then arm the exact candidate from the Pi terminal. No BOOT or RESET buttons are needed.</p>
                                        <pre className="whitespace-pre-wrap break-all rounded bg-zinc-800 p-2 text-xs">
                                            {'sudo ratos-kalico-arm-flash ' + firmwareBoard + ' --auto-usb --sha256 ' + currentCandidate.sha256 + ' --heaters-and-motors-isolated --relay-isolated'}
                                        </pre>
                                    </>
                                ) : (
                                    <>
                                        <p>Manta: manual DFU only. Stop Klipper and isolate outputs. Replace YOUR_DFU_PATH with the path from dfu-util -l.</p>
                                        <pre className="whitespace-pre-wrap break-all rounded bg-zinc-800 p-2 text-xs">
                                            {'sudo ratos-kalico-arm-flash ' + firmwareBoard + ' --dfu-path YOUR_DFU_PATH --sha256 ' + currentCandidate.sha256 + ' --heaters-and-motors-isolated --relay-isolated'}
                                        </pre>
                                    </>
                                )}
"""
def patch(root):
    root=Path(root)
    pending={}
    for rel in FILES:
        p=root/rel
        if not p.is_file() or p.is_symlink(): raise RuntimeError("Unexpected source "+rel)
        s=p.read_text()
        if rel.endswith('/mcu.ts'):
            s=old.once(s,'compileCandidate, flashCandidate }','compileCandidate, flashCandidate, installedFirmware }')
            s=old.once(s,'    candidateCompile: publicProcedure',ROUTE+'    candidateCompile: publicProcedure')
        elif rel.endswith('/flash.tsx'):
            s=old.once(s,'bytes: number; binary: string}', 'bytes: number; binary: string; dictionarySha256?: string}')
            s=old.once(s,'    const currentCandidate = candidate?.board === firmwareBoard ? candidate : null;', '    const currentCandidate = candidate?.board === firmwareBoard ? candidate : null;\n'+HOOK)
            s=old.once(s,"Flash the physically isolated, explicitly authorized DFU board?", "Flash the physically isolated, explicitly authorized selected board?")
            s=old.once(s,"setMessage(payload.result?.data?.message ?? 'Check the Pi authorization terminal.');",
                       "setMessage(payload.result?.data?.message ?? 'Check the Pi authorization terminal.');\n                void installed.refetch();\n                void firmware.refetch();")
            s=old.once(s,'                        <h4 className="font-medium">Kalico firmware</h4>',DISPLAY+'                        <h4 className="font-medium">Kalico firmware</h4>')
            a=s.index('                                <p>For DFU flashing,')
            b=s.index('                                <label',a)
            s=s[:a]+AUTO_PANEL+s[b:]
            s=old.once(s,"'Flash armed DFU board'","(firmwareBoard === 'ldo-orbitool-o2s-t0' ? 'Automatic USB flash' : 'Flash armed DFU board')")
            s=old.once(s,"DFU flashing requires a separate short-lived operator authorization","USB firmware flashing requires a separate short-lived operator authorization")
            s=old.once(s,"No firmware report yet. Run the isolated bench check over SSH, then refresh.","No historical bench report yet. See Installed firmware below for the current host connection.")
        elif rel.endswith('/page.tsx'):
            s=old.once(s,"explicit armed DFU only","explicit authorized USB firmware updates")
        else:
            s=(HERE/"firmware.ts").read_text()
        pending[p]=s
    for p,s in pending.items(): p.write_text(s)

if __name__=="__main__":
    patch(sys.argv[1])
