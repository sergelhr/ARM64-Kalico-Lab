#!/usr/bin/env python3
"""Guarded Phase 7C frontend fix; no changes to tRPC allowlists or live configs."""
import hashlib
from pathlib import Path
import sys

BEFORE = {
    "src/app/sidebar-nav.tsx": "bb7c83116b73f207618f1997e562e6b483ce085d39d2e20ea0a37fb9d207c5dd",
    "src/pages/api/debug-zip.ts": "c317454307ba2d5faa2f8a13ebcbe90fd1187aa01b53200962833fe7e61155c3",
    "src/components/sync-with-moonraker.tsx": "bd059f1395c6465406a3c1378df04c60a9f6823aec984d0a90b8b36e0d19acac",
    "src/moonraker/hooks.tsx": "7639cbe3a81dc23b7b170131584a0a79ae099e24e47c32c3c5ba7e2c43d979fd",
}
LOCAL_SYNC = """'use client';
import React from 'react';
import { ReadItem, RecoilSync } from 'recoil-sync';
import { AtomEffect, DefaultValue } from 'recoil';

// Preview-only: the wizard keeps selections in the Recoil tree.
// Never read/write the live Moonraker database or wait for its websocket.
const read: ReadItem = () => new DefaultValue();
export const DispatchSaveAtomEvent = (_itemKey: string, _value: unknown) => {};
export const moonrakerWriteEffect = <T extends any = unknown>(): AtomEffect<T> => () => {};
export const SyncWithMoonraker: React.FC<React.PropsWithChildren> = ({ children }) => (
    <RecoilSync read={read}>{children}</RecoilSync>
);
"""

def replace(s,old,new):
    if s.count(old)!=1:
        raise RuntimeError(f"Unexpected patch anchor: {old[:80]!r}")
    return s.replace(old,new,1)

def sidebar(s):
    # The suspense hook was evaluated before the modal could even open.
    start=s.index("\t\t\t\t\t\t<Modal\n")
    finish=s.index("\t\t\t\t\t\t</Modal>",start)+len("\t\t\t\t\t\t</Modal>")
    modal=s[start:finish]
    if "trpc.debugFileList.useSuspenseQuery()" not in modal or "/configure/api/debug-zip" not in modal:
        raise RuntimeError("Unexpected Debug ZIP block")
    s=s[:start]+s[finish:]
    for line in (
        "import { Modal } from '@/components/common/modal';\n",
        "import { AnimatedContainer } from '@/components/common/animated-container';\n",
        "import { trpc } from '@/utils/trpc';\n",
        "import { FileClock, FileCode, FileJson } from 'lucide-react';\n",
        "import { Suspense } from 'react';\n",
        "import { Spinner } from '@/components/common/spinner';\n",
        "import { DialogTitle } from '@/components/ui/dialog';\n",
        "import { formatBytes } from '@/helpers/util';\n",
    ):
        s=replace(s,line,"")
    s=replace(s,"import { ArrowTopRightOnSquareIcon, ArrowDownTrayIcon }", "import { ArrowTopRightOnSquareIcon }")
    return s

def debug_api(s):
    # Preserve the exported helper for upstream typing, but never scan or zip live files.
    if "export const getDebugZipFiles = async () => {" not in s or "export default async function handler" not in s:
        raise RuntimeError("Unexpected debug API source")
    # Keep the exported result structurally typed for any remaining callers.
    return """import type { NextApiRequest, NextApiResponse } from 'next';
type PreviewDebugFile = {
    path: string; orgPath: string; name: string; size: number;
    isFile: boolean; dest: string; source: string;
};
export const getDebugZipFiles = async (): Promise<PreviewDebugFile[]> => [];
export default function handler(_req: NextApiRequest, res: NextApiResponse) {
    return res.status(403).json({ result: 'error', message: 'Debug archive disabled in RatOS-Kalico preview' });
}
"""

def moonraker(s):
    s=replace(s,"import { getHost } from '@/helpers/util';\n","")
    start=s.index("const getWsURL = () => {")
    end=s.index("\n};",start)+len("\n};")
    if "ws://" not in s[start:end]:
        raise RuntimeError("Unexpected websocket URL")
    # Keep the type broad enough for the native hook's existing state.
    return s[:start]+"const getWsURL = (): string | null => null; // No live Moonraker socket in preview."+s[end:]

PATCHERS = {
    "src/app/sidebar-nav.tsx": sidebar,
    "src/pages/api/debug-zip.ts": debug_api,
    "src/components/sync-with-moonraker.tsx": lambda s: LOCAL_SYNC,
    "src/moonraker/hooks.tsx": moonraker,
}

def patch(root):
    root=Path(root)
    pending={}
    for rel, sha in BEFORE.items():
        p=root/rel
        if not p.is_file() or p.is_symlink() or hashlib.sha256(p.read_bytes()).hexdigest()!=sha:
            raise RuntimeError(f"Unexpected original source: {rel}; no changes written")
        pending[p]=PATCHERS[rel](p.read_text())
    for p,s in pending.items():
        p.write_text(s)
        print(f"Preview UI patched: {p.relative_to(root)}")

if __name__=="__main__":
    if len(sys.argv)!=2:
        raise SystemExit("usage: patch_ui.py PINNED_CONFIGURATOR_CHECKOUT")
    patch(sys.argv[1])
