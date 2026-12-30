#!/usr/bin/env python3
"""Replace the exact existing two-board panel with the full catalogue."""
import importlib
import json
from pathlib import Path
import sys
from catalogue import DATA, PROFILES
both=importlib.import_module("patch-both")
once=both.once
HERE=Path(__file__).resolve().parent
CAT="src/helpers/ratos-kalico-catalogue.ts"
HELPER="src/server/helpers/ratos-kalico-firmware.ts"
PANEL="src/components/setup-steps/mcu/flash.tsx"
PAGE="src/app/wizard/page.tsx"
FILES=(PANEL,HELPER,PAGE)
METHODS={
    "stm32-auto":"Automatic USB (STM32 ROM DFU)",
    "dfu-manual":"Manual DFU (RatOS disables automatic flash)",
    "board-manual":"Board-specific manual firmware update",
    "sd-card":"SD card (firmware.bin)",
    "uf2-manual":"RP2040 BOOTSEL / UF2",
    "katapult-manual":"RP2040 Katapult bootloader / BIN",
    "avr-manual":"AVR programmer / Intel HEX",
    "host-install":"Linux host MCU / ELF",
}

def generated_ts():
    # Keep the client module JSON-only, no privileged code or filesystem access.
    fields=("label","mcu","tool","host","serial_path","native_usb","binary","download","method","initial_pins","hardware_tested","documentation","upstream_dfu")
    public={b:{k:p[k] for k in fields} for b,p in PROFILES.items()}
    for b,p in public.items():
        p["method_label"]=METHODS[p["method"]]
        dfu=p.pop("upstream_dfu")
        p["manual_steps"]=dfu.get("instructions",[]) if isinstance(dfu,dict) and p["method"]=="dfu-manual" else []
        # Compiler output must be installed via the real board bootloader,
        # not treated as an arbitrary DFU image.
        if p["method"]=="sd-card": p["manual_steps"]=["Use the board's SD-card update procedure and the required firmware.bin filename."]
        if p["method"]=="uf2-manual": p["manual_steps"]=["Put only the selected board in BOOTSEL mode; copy the downloaded UF2 to its RP2040 boot volume using its board instructions."]
        if p["method"]=="katapult-manual": p["manual_steps"]=["Use the board's documented Katapult USB update procedure for the 16 KiB application offset. Do not overwrite the bootloader with a full UF2."]
        if p["method"]=="host-install": p["manual_steps"]=["Host MCU installation is a separate attended system operation. The downloaded ELF is compiled only; this wizard does not replace or restart the host MCU service."]
        if p["method"]=="avr-manual": p["manual_steps"]=["Use the board's documented AVR programmer procedure with the Intel HEX file. The wizard cannot safely infer a USB-to-serial adapter identity."]
        if p["method"]=="board-manual": p["manual_steps"]=["Use the board manufacturer's documented bootloader procedure. No generic DFU write is permitted for this profile."]
    return ("// Generated from pinned RatOS catalogue; do not edit.\n"
            "export const boardIds = "+json.dumps(list(PROFILES))+" as const;\n"
            "export type FirmwareBoard = typeof boardIds[number];\n"
            "export interface FirmwareProfile {label:string;mcu:string;tool:number|null;host:boolean;serial_path:string|null;"
            "native_usb:boolean;binary:string;download:string;method:string;initial_pins:string;hardware_tested:boolean;"
            "documentation:string|null;method_label:string;manual_steps:string[]}\n"
            "export const firmwareProfiles: Record<FirmwareBoard,FirmwareProfile> = "+json.dumps(public,indent=2)+";\n"
            "export function resolveFirmwareBoard(board:string|undefined, tool:number|undefined):FirmwareBoard|null {\n"
            "    if (!board) return null;\n"
            "    const key = tool == null ? board : board+'-t'+tool;\n"
            "    return Object.prototype.hasOwnProperty.call(firmwareProfiles,key) ? key as FirmwareBoard : null;\n"
            "}\n")

def patch(root):
    root=Path(root)
    pending={}
    for rel in FILES:
        p=root/rel
        if not p.is_file() or p.is_symlink(): raise RuntimeError("Unexpected source "+rel)
        s=p.read_text()
        if rel==PANEL:
            s=once(s,"import React from 'react';","import React from 'react';\nimport { firmwareProfiles, resolveFirmwareBoard } from '@/helpers/ratos-kalico-catalogue';")
            start=s.index("    const firmwareBoard = board?.id === 'btt-manta-m8p-20'")
            end=s.index("    const supported =",start)
            s=s[:start]+'''    const firmwareBoard = resolveFirmwareBoard(board?.id, toolhead?.serialize().toolNumber);
    const profile = firmwareBoard == null ? null : firmwareProfiles[firmwareBoard];
    const automatic = profile?.method === 'stm32-auto';
'''+s[end:]
            s=once(s,"binary: string; dictionarySha256?: string", "binary: string; download?: string; dictionarySha256?: string")
            s=once(s,"if (operation === 'flash' && (currentCandidate == null || !confirmed", "if (operation === 'flash' && (!automatic || currentCandidate == null || !confirmed")
            s=once(s,"if (operation === 'identify' && !confirmed)", "if (operation === 'identify' && (!profile?.native_usb || !confirmed))")
            s=once(s,"a.href = url; a.download = currentCandidate.board + '-kalico.bin';","a.href = url; a.download = currentCandidate.download ?? profile?.download ?? currentCandidate.board + '-kalico.bin';")
            s=once(s,"                            <label className=\"flex items-start gap-2\">","                            {profile?.native_usb && <>\n                            <label className=\"flex items-start gap-2\">")
            s=once(s,"                                {action === 'identify' ? 'Detecting firmware…' : 'Detect installed USB firmware'}\n                            </button>",
                       "                                {action === 'identify' ? 'Detecting firmware…' : 'Detect installed USB firmware'}\n                            </button>\n                            </>}\n"
                       "                            {!profile?.native_usb && <p>Installed version is available only through a matching connected Klippy object for this interface.</p>}")
            s=once(s,"<p>Compile for the selected board with USB and no relay startup pin. Compilation does not touch hardware.</p>",
                       "<p>{profile?.mcu} · {profile?.method_label}</p>\n"
                       "                        <p>Compiles the pinned Kalico source using the selected RatOS board profile. No hardware connection is needed.</p>\n"
                       "                        {profile?.initial_pins && <p className=\"text-amber-400\">Upstream startup pins: {profile.initial_pins}. Review before installing firmware.</p>}\n"
                       "                        {profile && !profile.hardware_tested && <p>Firmware method has not yet been verified on this physical board.</p>}")
            start=s.index("                                <p>Automatic USB flashing:")
            end=s.index("                            </div>",start)
            s=s[:start]+'''                                {automatic ? <>
                                    <p>Automatic USB flash checks the exact board and application flash map, then verifies the returned dictionary. Matching firmware is skipped.</p>
                                    <button type="button" className="rounded border border-amber-500 px-3 py-2 disabled:opacity-50"
                                        disabled={!confirmed || action != null || dictionaryMatches} onClick={() => { void callFirmware('flash'); }}>
                                        {action === 'flash' ? 'Checking / updating firmware…' : dictionaryMatches ? 'Firmware already matches' : 'Automatic USB flash'}
                                    </button>
                                </> : <>
                                    <p>Manual update: {profile?.method_label}. No terminal authorization or automatic write is used.</p>
                                    <ul className="list-disc pl-5">
                                        {profile?.manual_steps.map((step, index) => <li key={index}>{step}</li>)}
                                    </ul>
                                </>}
'''+s[end:]
            s=once(s,"Direct USB flashing is available for the supported boards after isolation confirmation;",
                     "Automatic USB flashing is available for compatible STM32 catalogue profiles after isolation confirmation; other profiles use their specific firmware format and loader;")
            s=once(s,"This board or tool number does not yet have a validated Kalico firmware method. Configuration review is available.",
                     "This board or tool number is not present in the pinned Kalico catalogue. Configuration review is available.")
        elif rel==PAGE:
            s=once(s,"direct USB firmware updates for supported boards","RatOS catalogue firmware updates")
        else: s=(HERE/"catalogue-firmware.ts").read_text()
        pending[p]=s
    cat=root/CAT
    if cat.exists() or cat.is_symlink(): raise RuntimeError("Unexpected existing catalogue module")
    pending[cat]=generated_ts()
    for path,s in pending.items(): path.write_text(s)

if __name__=="__main__":patch(sys.argv[1])
