#!/usr/bin/env python3
"""Patch the current persistent-save UI. No generic mutation routes enabled."""
from pathlib import Path
import sys

HERE=Path(__file__).parent
PATHS=('src/server/routers/printer.ts','src/components/setup-steps/wizard-complete.tsx',
       'src/components/setup-steps/index.tsx','src/app/wizard/page.tsx')
HELPER='src/server/helpers/ratos-kalico-apply.ts'
def once(s,old,new):
    if s.count(old)!=1:raise ValueError('Unexpected source anchor: '+repr(old[:110]))
    return s.replace(old,new,1)
def patch(root, integrated=False):
    root=Path(root);pending={}
    for rel in PATHS:
        p=root/rel
        if not p.is_file() or p.is_symlink():raise ValueError('Invalid source: '+rel)
        s=p.read_text()
        if rel==PATHS[0]:
            s=once(s,"import { saveCandidate } from '@/server/helpers/ratos-kalico-save';",
                      "import { saveCandidate } from '@/server/helpers/ratos-kalico-save';\nimport { applyCandidate } from '@/server/helpers/ratos-kalico-apply';")
            s=once(s,'config: SerializedPrinterConfiguration, persist: z.boolean().optional()',
                      'config: SerializedPrinterConfiguration, persist: z.boolean().optional(), apply: z.literal(true).optional(), isolated: z.literal(true).optional()')
            s=once(s,'return { ...bundle, saved_path: input.persist === true ? saveCandidate(bundle) : null };',
                      '''if (input.apply === true && (input.persist !== true || input.isolated !== true)) {
                throw new Error('Save & Apply requires explicit isolation confirmation.');
            }
            const saved_path = input.persist === true ? saveCandidate(bundle) : null;
            const applied = input.apply === true && saved_path != null ? await applyCandidate(saved_path) : null;
            return { ...bundle, saved_path, applied };''')
        elif rel==PATHS[1]:
            s=once(s,'const downloadReview = async (persist = false) => {','''const downloadReview = async (persist = false, apply = false) => {
        if (apply && !window.confirm('Start the qualified RatOS configuration? Klipper must be stopped; all heater and motor outputs and the relay control signal must remain electrically isolated, with stable independent protection and cooling. No homing or printing.')) return;''')
            s=once(s,'JSON.stringify({ config: serializedPrinterConfiguration, persist })',
                       'JSON.stringify({ config: serializedPrinterConfiguration, persist, ...(apply ? {apply: true, isolated: true} : {}) })')
            s=once(s,'controller.abort(), 30000','controller.abort(), apply ? 170000 : 30000')
            s=once(s,"setReviewMessage('Configuration saved on Pi: ' + bundle.saved_path + ' (not activated)');",
                       """if (apply && bundle.applied?.activated !== true) throw new Error('Activation not confirmed');
                setReviewMessage(apply ? bundle.applied.message : 'Configuration saved on Pi: ' + bundle.saved_path + ' (not activated)');""")
            s=once(s,"'Export timed out after 30 seconds. Retry or check the Configurator log.'",
                       "'Request timed out. Check Configurator and Klipper status before retrying.'")
            label="{reviewLoading ? 'Working…' : 'Save configuration on Pi'}\n                                </button>"
            s=once(s,label,label+'''
                                <button type="button" className="rounded border border-green-500 bg-green-700 px-4 py-2 text-white disabled:opacity-50"
                                    disabled={serializedPrinterConfiguration == null || reviewLoading}
                                    onClick={() => { void downloadReview(true, true); }}>
                                    {reviewLoading ? 'Working…' : 'Save & Apply'}
                                </button>
                                <p>Save &amp; Apply starts only the exact cold-start-qualified V-Core configuration. Different selections are saved but require requalification. First activation only, with outputs isolated.</p>''')
            s=s.replace('Save creates a persistent candidate snapshot. The running printer configuration is not changed.',
                        'Save creates a candidate snapshot. Save & Apply installs the qualified configuration and starts Kalico.')
        elif rel==PATHS[2]:
            s=once(s,'Save or download candidate configuration files; no printer activation','Save or apply the qualified printer configuration')
        else:
            import re
            s,n=re.subn(r'RatOS-Kalico commissioning: save configurations without applying them;[^\n<]*?No automatic printer activation\.', 'RatOS-Kalico commissioning: Save & Apply is available for the qualified V-Core configuration. No automatic homing or printing.',s)
            if n!=1:raise ValueError('Unexpected wizard banner')
        if integrated:
            s=s.replace('Start the qualified RatOS configuration?', 'Qualify and activate this RatOS configuration?')
            s=s.replace('apply ? 170000 : 30000', 'apply ? 640000 : 30000')
            s=s.replace('Save &amp; Apply starts only the exact cold-start-qualified V-Core configuration. Different selections are saved but require requalification. First activation only, with outputs isolated.',
                        'All RatOS catalogue selections can be downloaded or saved. Automatic activation currently uses the hardware-specific V-Core 3.2H 400 / Manta M8P v2 / Orbitool O2s T0 cold qualification. Other configurations are saved for manual commissioning.')
            s=s.replace('Save & Apply is available for the qualified V-Core configuration.', 'All catalogue printers can be configured and saved. Only the Rat Rig V-Core 3.2H has been hardware tested with RatOS-Kalico.')
            s=s.replace('Save & Apply installs the qualified configuration and starts Kalico.', 'Save & Apply qualifies the selected configuration and starts Kalico only on success.')
        pending[p]=s
    helper=root/HELPER
    if helper.exists() or helper.is_symlink():raise ValueError('Existing apply helper')
    helper_text=(HERE/'apply.ts').read_text()
    if integrated:
        helper_text=once(helper_text,'sock.setTimeout(155000,','sock.setTimeout(625000,')
    pending[helper]=helper_text
    for p,s in pending.items():p.write_text(s)
if __name__=='__main__':patch(sys.argv[1], '--integrated' in sys.argv[2:])
