#!/usr/bin/env python3
"""Add a bounded, download-only review export to the exact Phase 7G UI."""
import hashlib
from pathlib import Path
import sys

BEFORE = {
    "src/server/trpc.ts": "5e930654a87b2933362139560e6fc8a6645793da6b3905b1b5135767b862e8f2",
    "src/server/routers/printer.ts": "939c2526f8842edd0df028ffb207efe3869c8b96848bb8ea8d042d33c38f1e7c",
    "src/components/setup-steps/wizard-complete.tsx": "01d23cacdd97101c9d7a99544a4578348beef16830d62fdee806c1c7079e9a56",
}
API = """	// Transport a configuration snapshot to the browser. Never save settings or files.
	exportReviewBundle: publicProcedure
		.input(z.object({ config: SerializedPrinterConfiguration }))
		.mutation(async ({ input }) => {
			const c = input.config;
			const size400 = c.size === 400 || c.size === '400' ||
				(typeof c.size === 'object' && c.size !== null &&
					c.size.x === 400 && c.size.y === 400 && c.size.z === 400);
			if (c.printer !== 'v-core-3-hybrid' || !size400 ||
				c.controlboard !== 'btt-manta-m8p-20' || c.toolheads.length !== 1 ||
				c.toolheads[0].toolboard !== 'ldo-orbitool-o2s') {
				throw new Error('Phase 7H export needs V-Core 3.2H 400, Manta M8P v2 and one Orbitool O2s. Received: ' +
					JSON.stringify({ printer: c.printer, size: c.size, controlboard: c.controlboard,
						toolboards: c.toolheads.map((t) => t.toolboard) }));
			}
			const env = serverSchema.parse(process.env);
			if (env.KLIPPER_CONFIG_PATH !== '/var/lib/ratos-kalico-preview/config' ||
				existsSync(path.join(env.KLIPPER_CONFIG_PATH, 'printer.cfg')) ||
				existsSync(path.join(env.KLIPPER_CONFIG_PATH, 'RatOS.cfg'))) {
				throw new Error('Expected inactive preview configuration.');
			}
			const files = (await getFilesToWrite(await deserializePrinterConfiguration(c)))
				.map(({ fileName, content }) => ({ fileName, content }));
			const allowed = new Set(['RatOS.cfg', 'printer.cfg', 'ratos-variables.cfg',
				'sensorless-homing-x.cfg', 'sensorless-homing-y.cfg']);
			const names = new Set(files.map((f) => f.fileName));
			if (!names.has('printer.cfg') || !names.has('RatOS.cfg') ||
				names.size !== files.length || files.length > allowed.size ||
				files.some((f) => !allowed.has(f.fileName) || typeof f.content !== 'string' || f.content.length > 262144) ||
				JSON.stringify(files).length > 1048576) {
				throw new Error('Unexpected candidate file inventory; nothing exported.');
			}
			return {
				schema: 'ratos-kalico-phase7h-review-v1',
				exported_at: new Date().toISOString(),
				host_commit: 'd13618c659f49b1a9235c80a5b16fc4cc6967952',
				configurator_commit: '9a820c035a4f112a5c78087ab343b5523be62831',
				operational: false as const,
				printer_config_activated: false as const,
				configuration: c,
				files,
			};
		}),
"""

HOOK = """	const exportReview = trpc.printer.exportReviewBundle.useMutation();

	const downloadReview = async () => {
		if (serializedPrinterConfiguration == null) return;
		try {
			const bundle = await exportReview.mutateAsync({ config: serializedPrinterConfiguration });
			const blob = new Blob([JSON.stringify(bundle, null, 2) + '\\n'], { type: 'application/json' });
			const url = URL.createObjectURL(blob);
			const link = document.createElement('a');
			link.href = url;
			link.download = 'ratos-kalico-phase7h-review.json';
			document.body.appendChild(link);
			link.click();
			link.remove();
			window.setTimeout(() => URL.revokeObjectURL(url), 1000);
		} catch {
			// tRPC exposes the error to the inline status below.
		}
	};

"""
BUTTON = """								<div className="space-y-2 rounded border border-zinc-500 p-4">
									<h4 className="font-medium">Download actual candidate configuration</h4>
									<p>For the V-Core 3.2H 400 with Manta M8P v2 and one Orbitool O2s.
										The JSON includes your selections and generated file contents, not a live configuration.
										Custom fan and power settings from the previous printer configuration are not automatically merged.</p>
									<button type="button" className="rounded border border-zinc-500 px-4 py-2"
										disabled={serializedPrinterConfiguration == null || exportReview.isLoading}
										onClick={() => { void downloadReview(); }}>
										{exportReview.isLoading ? 'Generating review…' : 'Download review JSON'}
									</button>
									{exportReview.error && <p role="alert" className="text-red-500">{exportReview.error.message}</p>}
								</div>
"""

def replace(s, old, new):
    if s.count(old) != 1:
        raise RuntimeError("Unexpected patch anchor: " + repr(old[:90]))
    return s.replace(old, new, 1)


def review_board_reports(s):
    """Use only the historical 7G report; never expose or probe live devices."""
    for board in ("toolboard", "controlboard"):
        s = replace(s, f"const {board}Detected = trpc.mcu.detect.useQuery(",
                    f"const {board}Report = trpc.mcu.firmwareReview.useQuery(")
        start = s.index(f"const {board}Report =")
        end = s.index("\n\t);", start) + len("\n\t);")
        s = s[:end] + f"""
\tconst {board}BenchPassed =
\t\t{board}Report.data?.status === 'identified' &&
\t\t{board}Report.data?.app_is_kalico === true &&
\t\t{board}Report.data?.mcu_matches === true &&
\t\t{board}Report.data?.source_commit_matches === true &&
\t\t{board}Report.data?.dictionary_matches === true &&
\t\t{board}Report.data?.bench_protocol_compatible === true;""" + s[end:]
        s = replace(s, f"{board}Detected.data === true ? 'green' : 'red'",
                    f"{board}BenchPassed ? 'green' : 'yellow'")
        s = replace(s, f"{board}Detected.data === true ? 'Detected' : 'Not detected'",
                    f"{board}BenchPassed ? 'Bench passed (last check)' : 'Bench report unverified'")
        s = s.replace(f"!{board}Detected.data", f"!{board}BenchPassed")
        s = replace(s,
                    f"The selected {board} is not detected. Firmware and physical connectivity remain unverified.",
                    f"No passing read-only bench report is available for this {board}. Live USB detection is disabled in preview.")
        if f"{board}Detected" in s:
            raise RuntimeError("Unexpected remaining live detection reference")
    return replace(s, "The JSON includes your selections and generated file contents, not a live configuration.",
                   "Board badges reflect the saved read-only bench report, not current USB connectivity. "
                   "The JSON includes your selections and generated file contents, not a live configuration.")


DIRECT_HOOK = """	// A download is read-only. Do not run tRPC's global mutation onSuccess
	// callback, which waits for every cached query to be invalidated.
	const [reviewLoading, setReviewLoading] = useState(false);
	const [reviewError, setReviewError] = useState<string | null>(null);
	const [reviewMessage, setReviewMessage] = useState<string | null>(null);

	const downloadReview = async () => {
		if (serializedPrinterConfiguration == null || reviewLoading) return;
		setReviewLoading(true);
		setReviewError(null);
		setReviewMessage(null);
		const controller = new AbortController();
		const timeout = window.setTimeout(() => controller.abort(), 30000);
		try {
			const response = await fetch('/configure/api/trpc/printer.exportReviewBundle', {
				method: 'POST',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify({ config: serializedPrinterConfiguration }),
				signal: controller.signal,
				cache: 'no-store',
			});
			const payload = await response.json();
			if (!response.ok || payload.error) {
				throw new Error(payload.error?.message ?? `Export failed (HTTP ${response.status})`);
			}
			const bundle = payload.result?.data;
			if (bundle?.schema !== 'ratos-kalico-phase7h-review-v1' ||
				bundle.operational !== false || bundle.printer_config_activated !== false ||
				!Array.isArray(bundle.files)) {
				throw new Error('Unexpected review response; no file downloaded.');
			}
			const blob = new Blob([JSON.stringify(bundle, null, 2) + '\\n'], { type: 'application/json' });
			const url = URL.createObjectURL(blob);
			const link = document.createElement('a');
			link.href = url;
			link.download = 'ratos-kalico-phase7h-review.json';
			document.body.appendChild(link);
			link.click();
			link.remove();
			window.setTimeout(() => URL.revokeObjectURL(url), 1000);
			setReviewMessage('Review download requested. Check your browser Downloads (Ctrl+J).');
		} catch (error) {
			setReviewError(controller.signal.aborted
				? 'Export timed out after 30 seconds. Retry or check the Configurator log.'
				: error instanceof Error ? error.message : 'Export failed.');
		} finally {
			window.clearTimeout(timeout);
			setReviewLoading(false);
		}
	};

"""


def direct_download(s):
    s = replace(s, HOOK, DIRECT_HOOK)
    if s.count("exportReview.isLoading") != 2:
        raise RuntimeError("Unexpected download loading state")
    s = s.replace("exportReview.isLoading", "reviewLoading")
    return replace(s,
        '{exportReview.error && <p role="alert" className="text-red-500">{exportReview.error.message}</p>}',
        '{reviewError && <p role="alert" className="text-red-500">{reviewError}</p>}\n'
        '\t\t\t\t\t\t\t\t\t{reviewMessage && <p role="status">{reviewMessage}</p>}')


def patch(root):
    root = Path(root)
    pending = {}
    for rel, sha in BEFORE.items():
        p = root / rel
        if not p.is_file() or p.is_symlink() or hashlib.sha256(p.read_bytes()).hexdigest() != sha:
            raise RuntimeError("Unexpected Phase 7G source: " + rel)
        s = p.read_text()
        if rel.endswith("/trpc.ts"):
            s = replace(s, '["printer.getFilesToWrite", "clientLog"]',
                        '["printer.getFilesToWrite", "clientLog", "printer.exportReviewBundle"]')
        elif rel.endswith("/printer.ts"):
            s = replace(s, "\tsaveConfiguration: publicProcedure", API + "\tsaveConfiguration: publicProcedure")
        else:
            # Add hooks before any conditional return and the control after
            # the original FileChanges block on the review screen.
            s = replace(s, "\tconst errors: React.ReactNode[] = [];",
                        HOOK + "\tconst errors: React.ReactNode[] = [];")
            anchor = '\t\t\t\t\t\t\t\t<dl className="grid grid-cols-1 gap-x-4 gap-y-4 border-zinc-100 dark:border-zinc-700 sm:grid-cols-2">'
            s = direct_download(review_board_reports(replace(s, anchor, BUTTON + anchor)))
        pending[p] = s
    for p, s in pending.items():
        p.write_text(s)


if __name__ == "__main__":
    patch(sys.argv[1])
