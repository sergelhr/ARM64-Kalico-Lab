#!/usr/bin/env python3
"""Extend the installed direct menu to both already-qualified board identities.

The upstream board catalogue is not an implicit authorization to flash a board.
"""
from pathlib import Path
import importlib
import sys
direct = importlib.import_module("patch-direct")
once = direct.once
HERE = Path(__file__).resolve().parent
FILES = direct.usb.FILES

def patch(root):
    root = Path(root)
    pending = {}
    for rel in FILES:
        p = root / rel
        if not p.is_file() or p.is_symlink():
            raise RuntimeError("Unexpected source " + rel)
        s = p.read_text()
        if rel.endswith('/mcu.ts'):
            s = once(s, "board: z.literal('ldo-orbitool-o2s-t0'), confirmed: z.literal(true)", "board: z.enum(firmwareBoards), confirmed: z.literal(true)")
            s = once(s, ".mutation(() => identifyCandidate())", ".mutation(({ input }) => identifyCandidate(input.board))")
        elif rel.endswith('/flash.tsx'):
            s = once(s, "    const supported = board?.id === 'btt-manta-m8p-20' || board?.id === 'ldo-orbitool-o2s';\n", "")
            # Both exact boards use the same direct panel; others remain review-only.
            s = once(s, "    const currentCandidate =", "    const supported = firmwareBoard != null;\n    const currentCandidate =")
            s = once(s, "if (operation === 'identify' && (firmwareBoard !== 'ldo-orbitool-o2s-t0' || !confirmed))", "if (operation === 'identify' && !confirmed)")
            # Drop duplicated historical identification panel: the installed query
            # carries the timestamp, exact identity and current source.
            start = s.index("                {supported && firmwareBoard !== 'ldo-orbitool-o2s-t0' && (")
            end = s.index("                {firmwareBoard != null && (", start)
            s = s[:start] + s[end:]
            start = s.index("    const firmware = trpc.mcu.firmwareReview.useQuery(")
            end = s.index("    const [candidate,", start)
            s = s[:start] + s[end:]
            s = once(s, "                void firmware.refetch();\n", "")
            start = s.index("                            {firmwareBoard === 'ldo-orbitool-o2s-t0' ? (")
            end = s.index("                        </div>", start)
            s = s[:start] + '''                            <label className="flex items-start gap-2">
                                <input type="checkbox" checked={confirmed} disabled={action != null}
                                    onChange={e => setConfirmed(e.target.checked)} />
                                <span>Klipper is stopped, the selected board is connected normally, and heaters, motors and relay signal are electrically isolated.</span>
                            </label>
                            <button type="button" className="rounded border px-3 py-2" disabled={!confirmed || action != null}
                                onClick={() => { void callFirmware('identify'); }}>
                                {action === 'identify' ? 'Detecting firmware…' : 'Detect installed USB firmware'}
                            </button>
''' + s[end:]
            start = s.index("                                {firmwareBoard === 'ldo-orbitool-o2s-t0' ? (")
            end = s.index('                                <button type="button" className="rounded border border-amber-500', start)
            s = s[:start] + '''                                <p>Automatic USB flashing: the wizard checks the selected board again, enters the bootloader only if needed, and verifies the returned firmware. No terminal authorization or BOOT/RESET buttons. A matching dictionary is skipped.</p>
''' + s[end:]
            s = once(s, "(firmwareBoard === 'ldo-orbitool-o2s-t0' ? 'Automatic USB flash' : 'Flash armed DFU board')", "'Automatic USB flash'")
            s = once(s, "Orbitool USB flashing is available directly after isolation confirmation. Manta manual DFU is unchanged;", "Direct USB flashing is available for the supported boards after isolation confirmation;")
            s = once(s, "Bench firmware identification is not qualified for this board.", "This board or tool number does not yet have a validated Kalico firmware method. Configuration review is available.")
            # Do not offer a write for a matching last USB report. The detect button
            # refreshes that report if the board changes. The broker still rechecks
            # identity/dictionary on any actual flash request.
            s = once(s, "    const observed = firmwareBoard != null && installed.data?.board === firmwareBoard ? installed.data : null;",
                     "    const observed = firmwareBoard != null && installed.data?.board === firmwareBoard ? installed.data : null;\n"
                     "    const dictionaryMatches = observed?.sourceMatches === true && observed.dictionarySha256 != null && observed.dictionarySha256 === currentCandidate?.dictionarySha256;")
            s = once(s, "{observed?.dictionarySha256 != null && observed.dictionarySha256 === currentCandidate.dictionarySha256 &&", "{dictionaryMatches &&")
            s = once(s, 'disabled={!confirmed || action != null} onClick={() => { void callFirmware(\'flash\'); }}',
                     'disabled={!confirmed || action != null || dictionaryMatches} onClick={() => { void callFirmware(\'flash\'); }}')
            s = once(s, "Last USB identification matches the compiled firmware dictionary. Automatic flashing will skip a matching board.",
                     "Last USB identification matches the compiled firmware dictionary. Flash is not needed. Detect installed USB firmware again if the board has changed.")
            s = once(s, "{action === 'flash' ? 'Writing firmware…' : 'Automatic USB flash'}",
                     "{action === 'flash' ? 'Checking / updating firmware…' : dictionaryMatches ? 'Firmware already matches' : 'Automatic USB flash'}")
        elif rel.endswith('/page.tsx'):
            s = once(s, "Orbitool USB firmware updates from the wizard", "direct USB firmware updates for supported boards")
        else:
            s = (HERE / "firmware.ts").read_text()
        pending[p] = s
    for p,s in pending.items():
        p.write_text(s)

if __name__ == "__main__":
    patch(sys.argv[1])
