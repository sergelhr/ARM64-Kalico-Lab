#!/usr/bin/env python3
"""Add persistent save and tightly scoped firmware actions to consolidated preview."""
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
PATHS = (
    "src/server/trpc.ts",
    "src/server/routers/printer.ts",
    "src/server/routers/mcu.ts",
    "src/components/setup-steps/wizard-complete.tsx",
    "src/components/setup-steps/mcu/flash.tsx",
    "src/components/setup-steps/index.tsx",
    "src/app/wizard/page.tsx",
)
NEW = {
    "src/server/helpers/ratos-kalico-save.ts": "save-candidate.ts",
    "src/server/helpers/ratos-kalico-firmware.ts": "firmware.ts",
}
ROUTES = """
    candidateCompile: publicProcedure
        .input(z.object({ board: z.enum(firmwareBoards) }))
        .mutation(({ input }) => compileCandidate(input.board)),
    candidateFlash: publicProcedure
        .input(z.object({ board: z.enum(firmwareBoards), sha256: z.string().regex(/^[0-9a-f]{64}$/), confirmed: z.literal(true) }))
        .mutation(({ input }) => flashCandidate(input.board, input.sha256)),
"""
HOOK = """
    const [candidate, setCandidate] = React.useState<{board: string; sha256: string; version: string; address: string; bytes: number; binary: string} | null>(null);
    const [action, setAction] = React.useState<'compile' | 'flash' | null>(null);
    const [message, setMessage] = React.useState<string | null>(null);
    const [failure, setFailure] = React.useState<string | null>(null);
    const [confirmed, setConfirmed] = React.useState(false);
    const firmwareBoard = board?.id === 'btt-manta-m8p-20' && toolhead == null ? 'btt-manta-m8p-20'
        : board?.id === 'ldo-orbitool-o2s' && toolhead?.serialize().toolNumber === 0 ? 'ldo-orbitool-o2s-t0' : null;
    const currentCandidate = candidate?.board === firmwareBoard ? candidate : null;

    const callFirmware = async (operation: 'compile' | 'flash') => {
        if (firmwareBoard == null || action != null) return;
        if (operation === 'flash' && (currentCandidate == null || !confirmed || !window.confirm('Flash the physically isolated, explicitly authorized DFU board?'))) return;
        setAction(operation);
        setFailure(null);
        setMessage(null);
        try {
            const response = await fetch('/configure/api/trpc/mcu.' + (operation === 'compile' ? 'candidateCompile' : 'candidateFlash'), {
                method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify(operation === 'compile' ? {board: firmwareBoard} :
                    {board: firmwareBoard, sha256: currentCandidate?.sha256, confirmed: true}),
                cache: 'no-store',
            });
            const payload = await response.json();
            if (!response.ok || payload.error) throw new Error(payload.error?.message ?? 'Firmware request failed');
            if (operation === 'compile') {
                const data = payload.result?.data;
                if (data?.board !== firmwareBoard || !/^[0-9a-f]{64}$/.test(data.sha256) || typeof data.binary !== 'string')
                    throw new Error('Invalid candidate response');
                setCandidate(data);
                setConfirmed(false);
                setMessage('Firmware candidate compiled. Nothing has been flashed.');
            } else {
                setMessage(payload.result?.data?.message ?? 'Check the Pi authorization terminal.');
                setConfirmed(false);
            }
        } catch (e) {
            setFailure(e instanceof Error ? e.message : 'Firmware request failed');
        } finally { setAction(null); }
    };

    const downloadFirmware = () => {
        if (currentCandidate == null) return;
        const decoded = Uint8Array.from(atob(currentCandidate.binary), c => c.charCodeAt(0));
        const url = URL.createObjectURL(new Blob([decoded], {type: 'application/octet-stream'}));
        const a = document.createElement('a');
        a.href = url; a.download = currentCandidate.board + '-kalico.bin';
        document.body.appendChild(a); a.click(); a.remove();
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    };
"""
PANEL = """
                {firmwareBoard != null && (
                    <div className="space-y-3 rounded border border-zinc-500 p-3">
                        <h4 className="font-medium">Kalico firmware</h4>
                        <p>Compile for the selected board with USB and no relay startup pin. Compilation does not touch hardware.</p>
                        <button type="button" className="rounded border border-zinc-500 px-3 py-2" disabled={action != null}
                            onClick={() => { void callFirmware('compile'); }}>
                            {action === 'compile' ? 'Compiling…' : 'Compile firmware'}
                        </button>
                        {currentCandidate != null && (
                            <div className="space-y-2">
                                <p>Version: {currentCandidate.version} · {currentCandidate.bytes} bytes · address {currentCandidate.address}</p>
                                <p className="break-all font-mono text-xs">SHA256: {currentCandidate.sha256}</p>
                                <button type="button" className="rounded border px-3 py-2" disabled={action != null} onClick={downloadFirmware}>Download firmware</button>
                                <p>For DFU flashing, stop Klipper, isolate heaters and motors and the relay signal, put only the selected board into DFU, and arm it from an attended Pi terminal. Replace YOUR_DFU_PATH with the path from dfu-util -l.</p>
                                <pre className="whitespace-pre-wrap break-all rounded bg-zinc-800 p-2 text-xs">
                                    {'sudo ratos-kalico-arm-flash ' + firmwareBoard + ' --dfu-path YOUR_DFU_PATH --sha256 ' + currentCandidate.sha256 + ' --heaters-and-motors-isolated --relay-isolated'}
                                </pre>
                                <label className="flex items-start gap-2"><input type="checkbox" checked={confirmed} disabled={action != null}
                                    onChange={e => setConfirmed(e.target.checked)} />
                                    <span>I have isolated the outputs, physically identified the selected board, and armed its exact firmware hash in the Pi terminal.</span>
                                </label>
                                <button type="button" className="rounded border border-amber-500 px-3 py-2 disabled:opacity-50"
                                    disabled={!confirmed || action != null} onClick={() => { void callFirmware('flash'); }}>
                                    {action === 'flash' ? 'Writing firmware…' : 'Flash armed DFU board'}
                                </button>
                            </div>
                        )}
                        {message && <p role="status">{message}</p>}
                        {failure && <p role="alert" className="text-red-500">{failure}</p>}
                    </div>
                )}
"""


def once(s, old, new):
    if s.count(old)!=1:
        raise RuntimeError("Unexpected patch anchor: "+repr(old[:100]))
    return s.replace(old,new,1)


def patch(root):
    root=Path(root)
    pending={}
    for rel in PATHS:
        p=root/rel
        if not p.is_file() or p.is_symlink(): raise RuntimeError("Missing or linked source "+rel)
        s=p.read_text()
        if rel.endswith("/trpc.ts"):
            s=once(s,'"printer.exportReviewBundle"]','"printer.exportReviewBundle", "mcu.candidateCompile", "mcu.candidateFlash"]')
        elif rel.endswith("/printer.ts"):
            s=once(s,"import { z } from 'zod';","import { z } from 'zod';\nimport { saveCandidate } from '@/server/helpers/ratos-kalico-save';")
            start=s.index("\texportReviewBundle: publicProcedure")
            end=s.index("\tsaveConfiguration: publicProcedure", start)
            route=s[start:end]
            route=once(route,".input(z.object({ config: SerializedPrinterConfiguration }))", ".input(z.object({ config: SerializedPrinterConfiguration, persist: z.boolean().optional() }))")
            route=once(route,"\t\t\treturn {\n\t\t\t\tschema:", "\t\t\tconst bundle = {\n\t\t\t\tschema:")
            route=once(route,"\t\t\t};\n\t\t}),", "\t\t\t};\n\t\t\treturn { ...bundle, saved_path: input.persist === true ? saveCandidate(bundle) : null };\n\t\t}),")
            s=s[:start]+route+s[end:]
        elif rel.endswith("/mcu.ts"):
            s=once(s,"import { ZodError, z } from 'zod';","import { ZodError, z } from 'zod';\nimport { boards as firmwareBoards, compileCandidate, flashCandidate } from '@/server/helpers/ratos-kalico-firmware';")
            s=once(s,"\tboardVersion: mcuProcedure",ROUTES+"\tboardVersion: mcuProcedure")
        elif rel.endswith("/wizard-complete.tsx"):
            s=once(s,"const downloadReview = async () => {","const downloadReview = async (persist = false) => {")
            s=once(s,"body: JSON.stringify({ config: serializedPrinterConfiguration }),","body: JSON.stringify({ config: serializedPrinterConfiguration, persist }),")
            s=once(s,"\t\t\tconst blob = new Blob(", """\t\t\tif (persist) {
                if (typeof bundle.saved_path !== 'string') throw new Error('Save did not return a path');
                setReviewMessage('Configuration saved on Pi: ' + bundle.saved_path + ' (not activated)');
                return;
            }
\t\t\tconst blob = new Blob(""")
            s=once(s,"Download actual candidate configuration","Save or download configuration")
            anchor="{reviewLoading ? 'Generating review…' : 'Download review JSON'}"
            s=once(s,anchor,anchor)
            anchor2="{reviewError && <p role=\"alert\""
            s=once(s,anchor2,'''<button type="button" className="rounded border border-green-500 px-4 py-2"
                                    disabled={serializedPrinterConfiguration == null || reviewLoading}
                                    onClick={() => { void downloadReview(true); }}>
                                    {reviewLoading ? 'Working…' : 'Save configuration on Pi'}
                                </button>
                                '''+anchor2)
            s=once(s,"These are candidate configuration changes only. Nothing is saved or activated.","Save creates a persistent candidate snapshot. The running printer configuration is not changed.")
        elif rel.endswith("/mcu/flash.tsx"):
            s=once(s,"    return (\n",HOOK+"    return (\n")
            s=once(s,"                {board != null && !supported",PANEL+"                {board != null && !supported")
            s=once(s,"Configuration saving, automatic flashing and printer activation remain disabled.","Configuration saving is available in the final step. DFU flashing requires a separate short-lived operator authorization; printer activation remains disabled.")
        elif rel.endswith("/index.tsx"):
            s=once(s,"Review candidate configuration files; no saving or printing","Save or download candidate configuration files; no printer activation")
        elif rel.endswith("/page.tsx"):
            s=once(s,"RatOS-Kalico preview: configuration review only. Saving, firmware flashing and system changes are disabled.",
                   "RatOS-Kalico commissioning: save configurations without applying them; explicit armed DFU only. No automatic printer activation.")
        pending[p]=s
    for rel,name in NEW.items():
        p=root/rel
        if not p.parent.is_dir() or p.parent.is_symlink() or p.exists() or p.is_symlink(): raise RuntimeError("Unexpected helper path "+rel)
        pending[p]=(HERE/name).read_text()
    # No partial source write on a failed anchor.
    for p,s in pending.items(): p.write_text(s)

if __name__=="__main__":
    patch(sys.argv[1])
