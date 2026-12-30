#!/usr/bin/env python3
"""Apply fail-closed preview patches to the pinned RatOS Configurator source."""
import json
import pathlib
import sys

# Explicit procedures, not blanket query access: upstream "kill" is a query.
READ_ONLY = (
    "version", "klipperVersion", "osVersion", "ipAddress",
    "printer.getSavedConfig", "printer.getSavedPrinterName",
    "printer.printers", "printer.printer", "printer.hotends", "printer.extruders",
    "printer.probes", "printer.thermistors", "printer.xEndstops",
    "printer.yEndstops", "printer.partFanOptions", "printer.hotendFanOptions",
    "printer.controllerFanOptions", "printer.chamberLightingOptions",
    "printer.toolheadAlignmentSystemOptions", "printer.chamberAirFilterOptions",
    "printer.xAccelerometerOptions", "printer.yAccelerometerOptions",
    "printer.filamentSensorOptions", "printer.deserializeToolheadConfiguration",
    "printer.printercfgStatus", "mcu.boards", "mcu.detect",
    "mcu.unidentifiedDevices", "mcu.reversePinLookup", "mcu.dfuDetect",
)
# getFilesToWrite computes a diff and uses temporary files, not a live config save.
PREVIEW_MUTATIONS = ("printer.getFilesToWrite", "clientLog")


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Upstream patch anchor changed: {old[:100]!r}")
    return text.replace(old, new, 1)


def apply(root):
    root = pathlib.Path(root)
    trpc = root / "src/server/trpc.ts"
    instrumentation = root / "src/instrumentation.ts"
    router = root / "src/server/routers/index.ts"
    next_config = root / "src/next.config.mjs"
    wizard = root / "src/app/wizard/page.tsx"
    fonts = root / "src/app/fonts.tsx"
    css = root / "src/styles/globals.css"
    src = trpc.read_text()
    src = replace_once(src, "import { initTRPC } from '@trpc/server';",
                       "import { initTRPC, TRPCError } from '@trpc/server';")
    guard = """
// RatOS-Kalico Phase 2: the upstream UI is a preview, not machine control.
const previewQueries = new Set<string>(%s);
const previewMutations = new Set<string>(%s);
export const publicProcedure = t.procedure.use(t.middleware(({ path, type, next }) => {
    const allowed = type === 'query' ? previewQueries.has(path)
        : type === 'mutation' && previewMutations.has(path);
    if (!allowed) {
        throw new TRPCError({ code: 'FORBIDDEN',
            message: 'RatOS-Kalico preview: printer and system changes are disabled.' });
    }
    return next();
}));
""" % (json.dumps(READ_ONLY), json.dumps(PREVIEW_MUTATIONS))
    src = replace_once(src, "export const publicProcedure = t.procedure;", guard.strip())
    original = instrumentation.read_text()
    for anchor in ("symlinkKlippyExtensions()", "symlinkMoonrakerExtensions()", "regenerateKlipperConfiguration()"):
        if original.count(anchor) != 1:
            raise ValueError(f"Instrumentation anchor changed: {anchor}")
    # Prevent auto-registration, auto-regeneration, and service restarts at Next startup.
    new_instrumentation = """// RatOS-Kalico Phase 2: no upstream startup maintenance in preview mode.
export const register = async () => {
    if (process.env.NEXT_RUNTIME === 'nodejs') {
        const dns = await import('dns');
        dns.setDefaultResultOrder('ipv4first');
    }
};
"""
    root_router = router.read_text()
    root_router = replace_once(root_router, "import { statSync } from 'fs';\n", "")
    start = root_router.index("\tosVersion: publicProcedure.query(async () => {")
    end = root_router.index("\tipAddress: publicProcedure.query", start)
    old = root_router[start:end]
    if "/etc/ratos-release" not in old:
        raise ValueError("OS version anchor changed")
    root_router = root_router[:start] + "\tosVersion: publicProcedure.query(() => 'MainsailOS 3.0.2 / RatOS-Kalico preview'),\n" + root_router[end:]
    cfg = replace_once(next_config.read_text(), "experimental: {", "experimental: {\n\t\tcpus: 2,")
    page = wizard.read_text()
    page = replace_once(page, "import React, { use } from 'react';", "import React from 'react';")
    page = replace_once(page, "import { isConnectedToWifi } from '@/server/helpers/wpa-cli';\n", "")
    page = replace_once(page, "import { getWirelessInterface } from '@/server/helpers/iw';\n", "")
    page = replace_once(page, "const connected = use(isConnectedToWifi());", "const connected = true;")
    page = replace_once(page, "\tconst wifiInterface = use(getWirelessInterface());\n", "")
    page = replace_once(page, "hasWifiInterface={wifiInterface != null && wifiInterface.trim() != ''}",
                        "hasWifiInterface={false}")
    page = replace_once(page, "<NoSSR>", """<NoSSR>
            <div role="status" className="border-b border-amber-500 p-3 text-center text-amber-400">
                RatOS-Kalico preview: configuration review only. Saving, firmware flashing and system changes are disabled.
            </div>""")
    # Avoid a Google Fonts request at image-build time. Use the OS/browser sans serif.
    font = fonts.read_text()
    if "from 'next/font/google'" not in font or "--inter-font" not in font:
        raise ValueError("Font anchor changed")
    # Match the NextFontWithVariable shape used by layout and SciChart.
    new_font = "export const inter = { variable: '', className: '', style: { fontFamily: 'system-ui, sans-serif' } };\n"
    stylesheet = css.read_text() + "\n:root { --inter-font: system-ui, sans-serif; }\n"
    for path, content in ((trpc, src), (instrumentation, new_instrumentation),
                          (router, root_router), (next_config, cfg), (wizard, page),
                          (fonts, new_font), (css, stylesheet)):
        path.write_text(content)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: patch_configurator.py <pinned checkout>")
    apply(sys.argv[1])
