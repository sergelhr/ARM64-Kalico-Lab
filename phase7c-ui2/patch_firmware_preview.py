#!/usr/bin/env python3
"""Phase 7C UI2: leave firmware unverified, allow configuration review."""
import hashlib
from pathlib import Path
import sys

BEFORE = {
    "src/components/setup-steps/mcu/flash.tsx": "e5df3d17ac871063f91e0e02485b06de1d1f7d781ed86f03653b858de5c820f5",
    "src/components/setup-steps/mcu-preparation.tsx": "6d3fd3e7f8204f336af5536acabef01f0702a6ae0f670b57afad0c151215ba96",
    "src/components/setup-steps/index.tsx": "105e71dd9ac57805ef75da784ce24795c77435aae125c9c4eda560ab816e00e6",
    "src/components/setup-steps/wizard-complete.tsx": "6c8b9008401d5dfc622d22cbd861baeeceb308dcd260e15be441fbbce5ebc7a2",
}
UI1 = {
    "src/moonraker/hooks.tsx": "3bab850264274e7984c6179a1ba97855bca0beb0ecf6d98369137ccb83413dbb",
    "src/components/sync-with-moonraker.tsx": "43ecb24682be07e882a4cd5b2d4de61709b7152bd94d780af7a55d63c86d70eb",
    "src/pages/api/debug-zip.ts": "0972844dfffd7d38e16e033232d33fb88e2298f6a51c0b9a57a6d81c0cc44ec4",
    "src/app/sidebar-nav.tsx": "c8d895a85e51b495d35c181e3bb5ffed2bef055716237649be13bce3babb4e45",
}

BOARD_REVIEW = """import React from 'react';
import { StepNavButtons } from '@/components/step-nav-buttons';
import type { MCUStepScreenProps } from '@/components/setup-steps/mcu-preparation';

// The original wizard requires firmware interrogation/flashing. Preview must
// not start, stop, reset, interrogate or flash a board just to review settings.
export const MCUFlashing: React.FC<MCUStepScreenProps> = (props) => {
    const { selectedControlboard, selectedToolboard, toolhead, selectedPrinter } = props;
    const board = toolhead != null ? selectedToolboard : selectedControlboard;
    const optionalToolboard = toolhead != null && selectedPrinter != null &&
        selectedControlboard != null && selectedControlboard.driverCount >= selectedPrinter.driverCountRequired;
    const canReview = board != null || optionalToolboard;
    return (
        <>
            <div className="space-y-4 p-4 @sm:p-8">
                <h3 className="text-xl font-medium">{props.name}</h3>
                {props.children}
                <p className="font-medium">{board != null ? `${board.manufacturer} ${board.name}` : 'No board selected'}</p>
                {board != null && (
                    <p>USB detection: {board.detected ? 'Detected' : 'Not detected'}. Firmware version: not verified.</p>
                )}
                <p className="rounded border border-amber-500 p-3 text-amber-400">
                    Review only: firmware checking, compiling and flashing are deferred until commissioning.
                    Continuing does not confirm firmware compatibility or activate a printer configuration.
                </p>
                {!canReview && <p>Select the required control board or toolboard before continuing.</p>}
            </div>
            <StepNavButtons
                left={{ onClick: props.previousScreen }}
                right={{
                    onClick: props.nextScreen,
                    label: 'Continue without firmware validation',
                    disabled: !canReview,
                }}
            />
        </>
    );
};
"""

def replace(s,old,new):
    if s.count(old)!=1:
        raise RuntimeError(f"Unexpected patch anchor: {old[:90]!r}")
    return s.replace(old,new,1)

def board_steps(s):
    s=replace(s,"} flashing`,","} firmware review`,")
    s=replace(s,"`Make sure your ${","`Review the selected ${")
    return replace(s,"} is flashed and up to date.`,","}. Firmware verification is deferred.`,")

def main_steps(s):
    for old,new in (
        ("Connect to and flash your control board","Select the control board; firmware validation is deferred"),
        ("Connect to and flash an optional toolboard located on","Select the optional toolboard located on"),
        ("Confirm your setup and start printing","Review candidate configuration files; no saving or printing"),
        ("name: 'Confirm your setup',","name: 'Review configuration',"),
    ):
        s=replace(s,old,new)
    return s

def final_review(s):
    s=replace(s,"\tserializePartialPrinterConfiguration,\n","")
    s=replace(s,"import { StepScreen, StepScreenProps, useSteps } from '@/hooks/useSteps';","import { StepScreenProps } from '@/hooks/useSteps';")
    s=replace(s,"import { useQuery } from '@tanstack/react-query';\n","")
    start=s.index("const CompletionSteps:");end=s.index("interface ConfirmToolheadProps",start)
    s=s[:start]+s[end:]
    s=replace(s,"const [filesToOverwrite, setFilesToOverwrite]","const [, setFilesToOverwrite]")
    s=replace(s,"const [filesToIgnore, setFilesToIgnore]","const [, setFilesToIgnore]")
    start=s.index("\tconst saveConfigurationMutation =")
    end=s.index("\tif (parsedPrinterConfiguration.success === false)",start)
    s=s[:start]+s[end:]
    # Keep the actual FileChanges component and schema/rail validation intact.
    start=s.index("\t\t\t\t\t\t\t\t\t\t<InfoMessage>")
    end=s.index("</InfoMessage>",start)+len("</InfoMessage>")
    if "go ahead and save" not in s[start:end]:
        raise RuntimeError("Unexpected final review info block")
    s=s[:start]+"""\t\t\t\t\t\t\t\t\t\t<InfoMessage>
                                            These are candidate configuration changes only. Nothing is saved or activated.
                                            Firmware and electrical/mechanical commissioning are still required.
                                        </InfoMessage>"""+s[end:]
    # Match the exact observed lines, including upstream indentation, without assuming
    # a fixed number of tabs.
    import re
    for target in ("toolboard","controlboard"):
        pattern=rf"The {target} you have selected does not seem to be connected, you can still save\s+(?:the )?config\s+and proceed to mainsail, but you will get an 'mcu' connection error\."
        s,n=re.subn(pattern,f"The selected {target} is not detected. Firmware and physical connectivity remain unverified.",s)
        if n!=1:
            raise RuntimeError(f"Unexpected {target} warning anchor")
    start=s.index("\t\t\t\t\tright={{") if "\t\t\t\t\tright={{" in s else s.index("\t\t\t\tright={{")
    end=s.index("\n\t\t\t/>",start)
    if "onClick: saveConfiguration" not in s[start:end]:
        raise RuntimeError("Unexpected confirmation control")
    s=s[:start]+"\t\t\t\tright={{}}"+s[end:]
    start=s.index("export const ProceedToMainsail:")
    s=s[:start]+"""export const WizardComplete: React.FC<StepScreenProps> = (props) => (
    <ConfirmConfig {...props} hasNextScreen={false} nextScreen={undefined} />
);
"""
    return s

PATCHERS = {
    "src/components/setup-steps/mcu/flash.tsx": lambda s: BOARD_REVIEW,
    "src/components/setup-steps/mcu-preparation.tsx": board_steps,
    "src/components/setup-steps/index.tsx": main_steps,
    "src/components/setup-steps/wizard-complete.tsx": final_review,
}

def patch(root):
    root=Path(root)
    pending={}
    for rel,sha in {**UI1,**BEFORE}.items():
        p=root/rel
        if not p.is_file() or p.is_symlink() or hashlib.sha256(p.read_bytes()).hexdigest()!=sha:
            raise RuntimeError(f"Unexpected source or missing UI1 repair: {rel}; no changes written")
        if rel in BEFORE:
            pending[p]=PATCHERS[rel](p.read_text())
    for p,s in pending.items():
        p.write_text(s)
        print(f"Firmware preview patched: {p.relative_to(root)}")

if __name__=="__main__":
    if len(sys.argv)!=2:
        raise SystemExit("usage: patch_firmware_preview.py PINNED_CONFIGURATOR_CHECKOUT")
    patch(sys.argv[1])
