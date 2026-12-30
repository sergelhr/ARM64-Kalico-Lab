#!/usr/bin/env python3
"""Add a report-reading query only, retaining the device-isolated preview."""
import hashlib
from pathlib import Path
import sys

BEFORE={
 "src/server/trpc.ts":"91f3dbe7a5f4df29fab7535203c8a0b03265753b7d2a54ae4e4b5be681ce18c8",
 "src/server/routers/mcu.ts":"3fff361be89fbdf14c09246a91029a074970b99be48b5a97de7cfdd2290d7f81",
 "src/components/setup-steps/mcu/flash.tsx":"24fa4972bebb00e2e22afbc5d36aa144711862f5e84a8ce8cebcc430baa0c3ee",
 "src/components/setup-steps/mcu-preparation.tsx":"9b39673356a9d016c8275978f029b92594ce0abb109b7ffa58e66e2303fff7d6",
 "src/components/setup-steps/index.tsx":"e779893fc22fc30d543f606c3589bc79a15f5ddd7198438ba404dc4e530c7304",
}

ROUTE="""	firmwareReview: mcuProcedure
		.input(inputSchema)
		.meta({ boardRequired: true })
		.query(({ ctx }) => {
			if (ctx.board == null) return null;
			const boardId = getBoardChipId(ctx.board, ctx.toolhead);
			if (boardId !== 'btt-manta-m8p-20' && boardId !== 'ldo-orbitool-o2s-t0') return null;
			const reportPath = '/var/lib/ratos-kalico-firmware-review/' + boardId + '.json';
			try {
				const stat = fs.lstatSync(reportPath);
				if (!stat.isFile() || stat.uid !== 0 || (stat.mode & 0o022) !== 0 || stat.size > 16384) return null;
				const report = z.object({
					board: z.string(),
					host_commit: z.literal('d13618c659f49b1a9235c80a5b16fc4cc6967952'),
					checked_at: z.string().datetime({ offset: true }),
					status: z.enum(['identified', 'mcu-mismatch', 'unavailable']),
					protocol_compatible: z.null(),
					version: z.string().max(512).optional(),
					build: z.string().max(1024).optional(),
					app: z.string().max(128).optional(),
					mcu: z.string().max(128).optional(),
					mcu_matches: z.boolean().optional(),
					source_commit_matches: z.boolean().optional(),
					app_is_kalico: z.boolean().optional(),
					alias_present: z.boolean().optional(),
					error: z.string().max(300).optional(),
				}).parse(JSON.parse(fs.readFileSync(reportPath, 'utf8')));
				return report.board === boardId ? report : null;
			} catch {
				return null;
			}
		}),
"""

PANEL="""import React from 'react';
import { StepNavButtons } from '@/components/step-nav-buttons';
import { trpc } from '@/helpers/trpc';
import type { MCUStepScreenProps } from '@/components/setup-steps/mcu-preparation';

export const MCUFlashing: React.FC<MCUStepScreenProps> = (props) => {
    const { selectedControlboard, selectedToolboard, toolhead, selectedPrinter } = props;
    const board = toolhead != null ? selectedToolboard : selectedControlboard;
    const optionalToolboard = toolhead != null && selectedPrinter != null &&
        selectedControlboard != null && selectedControlboard.driverCount >= selectedPrinter.driverCountRequired;
    const canReview = board != null || optionalToolboard;
    const firmware = trpc.mcu.firmwareReview.useQuery(
        { boardPath: board?.path ?? '', toolhead: toolhead?.serialize() },
        { enabled: board != null, refetchOnWindowFocus: false, retry: false },
    );
    const report = firmware.data;
    const supported = board?.id === 'btt-manta-m8p-20' || board?.id === 'ldo-orbitool-o2s';
    return (
        <>
            <div className="space-y-4 p-4 @sm:p-8">
                <h3 className="text-xl font-medium">{props.name}</h3>
                {props.children}
                <p className="font-medium">{board != null ? `${board.manufacturer} ${board.name}` : 'No board selected'}</p>
                {supported && (
                    <div className="space-y-2 rounded border border-zinc-500 p-3">
                        <p className="font-medium">MCU firmware identification</p>
                        {report == null ? (
                            <p>No firmware report yet. Run the isolated bench check over SSH, then refresh.</p>
                        ) : (
                            <>
                                <p>Last checked: {report.checked_at}</p>
                                <p>Status: {report.status}</p>
                                {report.version && <p>Firmware: {report.version}</p>}
                                {report.app && <p>Application: {report.app}</p>}
                                {report.mcu && <p>MCU: {report.mcu} — {report.mcu_matches ? 'expected chip' : 'mismatch'}</p>}
                                {report.status === 'identified' && (
                                    <p>Source commit: {report.source_commit_matches ? 'matches pinned Kalico source' : 'not confirmed'}.</p>
                                )}
                                {report.alias_present != null && <p>RatOS alias at check: {report.alias_present ? 'present' : 'missing'}</p>}
                                {report.error && <p>{report.error}</p>}
                            </>
                        )}
                        <button type="button" className="rounded border border-zinc-500 px-3 py-2"
                            disabled={firmware.isFetching} onClick={() => { void firmware.refetch(); }}>
                            {firmware.isFetching ? 'Loading report…' : 'Refresh firmware report'}
                        </button>
                    </div>
                )}
                {board != null && !supported && <p>Bench firmware identification is not qualified for this board.</p>}
                <p className="rounded border border-amber-500 p-3 text-amber-400">
                    This is the last observed firmware identity, not live USB detection or proof of protocol compatibility.
                    Configuration saving, automatic flashing and printer activation remain disabled.
                </p>
            </div>
            <StepNavButtons left={{ onClick: props.previousScreen }}
                right={{ onClick: props.nextScreen, label: 'Continue to configuration review', disabled: !canReview }} />
        </>
    );
};
"""

def replace(s,a,b):
    if s.count(a)!=1: raise RuntimeError("Unexpected patch anchor "+repr(a))
    return s.replace(a,b,1)

def patch(root):
    root=Path(root)
    pending={}
    for rel,sha in BEFORE.items():
        p=root/rel
        if not p.is_file() or p.is_symlink() or hashlib.sha256(p.read_bytes()).hexdigest()!=sha:
            raise RuntimeError("Unexpected Phase 7C UI2/7D source: "+rel)
        s=p.read_text()
        if rel.endswith("/trpc.ts"):
            s=replace(s,'"mcu.dfuDetect"]);','"mcu.dfuDetect", "mcu.firmwareReview"]);')
        elif rel.endswith("/mcu.ts"):
            s=replace(s,"\tboardVersion: mcuProcedure",ROUTE+"\tboardVersion: mcuProcedure")
        elif rel.endswith("/flash.tsx"): s=PANEL
        elif rel.endswith("/mcu-preparation.tsx"):
            s=replace(s,"Firmware verification is deferred.","Review the last bench firmware identification.")
        elif rel.endswith("/index.tsx"):
            s=replace(s,"Select the control board; firmware validation is deferred","Select the control board and review bench firmware identification")
        pending[p]=s
    for p,s in pending.items(): p.write_text(s)

if __name__=="__main__": patch(sys.argv[1])
