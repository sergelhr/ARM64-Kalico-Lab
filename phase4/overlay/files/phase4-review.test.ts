// Exercise upstream's real generator, not a mock template.
// All fixtures are synthetic. Do not copy their pins or PID values to a printer.
import { test, expect, vi } from 'vitest';
import fs from 'node:fs/promises';
import path from 'node:path';
import { SerializedPrinterConfiguration } from '@/zods/printer-configuration';
import { getFilesToWrite, deserializePrinterConfiguration, compareSettings } from '@/server/routers/printer';
import { inspectGCode } from '@/server/gcode-processor/gcode-processor';
import { Printability } from '@/server/gcode-processor/Printability';

vi.mock('server-only', () => ({}));

const output = process.env.PHASE4_OUTPUT!;
const readJson = async (name: string) => JSON.parse(await fs.readFile(name, 'utf8'));

test('render and diff actual Voron 350 and V-Core 3.2H 400 candidates', async () => {
    const voron = await readJson('__tests__/fixtures/voron-v24-300.json');
    voron.size = 350;
    voron.performanceMode = false;
    const def = await readJson(path.join(process.env.RATOS_CONFIGURATION_PATH!, 'printers/v-core-3-hybrid/printer-definition.json'));
    const hybrid = {
        printer: 'v-core-3-hybrid',
        size: 400,
        controlboard: def.defaults.board,
        toolheads: [{
            ...def.defaults.toolheads[0],
            probe: 'superpinda',
            thermistor: 'PT1000',
            toolNumber: 0,
            xAccelerometer: 'toolboard',
            yAccelerometer: 'toolboard',
        }],
        controllerFan: '2pin',
        performanceMode: false,
        stealthchop: false,
        standstillStealth: false,
        rails: def.defaults.rails,
    };
    const results = [];
    for (const [label, raw, size, dir] of [
        ['voron-v24-350', voron, 350, 'voron-v24'],
        ['v-core-3-hybrid-400', hybrid, 400, 'v-core-3-hybrid'],
    ] as const) {
        const input = SerializedPrinterConfiguration.parse(raw);
        const resolved = await deserializePrinterConfiguration(input);
        expect(resolved.size.x).toBe(size);
        expect(resolved.size.y).toBe(size);
        const files = await getFilesToWrite(resolved);
        const ratos = files.find(f => f.fileName === 'RatOS.cfg')!;
        const printer = files.find(f => f.fileName === 'printer.cfg')!;
        expect(ratos.content).toContain(`[include RatOS/printers/${dir}/${size}.cfg]`);
        expect(printer.content).toContain('[include RatOS.cfg]');
        expect(ratos.content).toContain(dir === 'voron-v24' ? '[quad_gantry_level]' : '[z_tilt]');
        expect(ratos.content).not.toMatch(/\[include[^\n]*beacon\.cfg\]/i);
        // Same diff function used by the preview UI; a fresh staging directory
        // has no existing generated files. No saveConfiguration call.
        const diffs = await compareSettings(input);
        const diff = diffs.find(f => f.fileName === 'RatOS.cfg');
        expect(diff?.state).toBe('created');
        expect(diff?.diff).toContain(`+[include RatOS/printers/${dir}/${size}.cfg]`);
        const printerDiff = diffs.find(f => f.fileName === 'printer.cfg');
        expect(printerDiff?.state).toBe('created');
        expect(printerDiff?.diff).toContain('+[include RatOS.cfg]');
        results.push({ label, fixture: input, files: files.map(f => ({fileName: f.fileName, content: f.content})), diffCount: diffs.length });
    }
    await fs.writeFile(path.join(output, 'generated-configs.json'), JSON.stringify({ synthetic: true, operational: false, results }, null, 2));
}, 120000);

test('actual non-IDEX postprocessor inspects a pinned PrusaSlicer fixture and rejects unknown input', async () => {
    const fixture = path.resolve('__tests__/server/gcode-processor/fixtures/other/small_PS_2.8.0.gcode');
    const before = await fs.readFile(fixture);
    const result = await inspectGCode(fixture, { idex: false, allowUnknownGenerator: false, allowUnsupportedSlicerVersions: false });
    expect(result.printability).toBe(Printability.READY);
    expect(result.generator).toBeTruthy();
    expect(result.generatorVersion).toMatch(/^2\.8\.0/);
    expect(await fs.readFile(fixture)).toEqual(before);
    const unknown = path.join(output, 'unknown-preview.gcode');
    await fs.writeFile(unknown, '; deliberately unrecognized data for a negative file-only test\n');
    await expect(inspectGCode(unknown, { idex: false, allowUnknownGenerator: false, allowUnsupportedSlicerVersions: false })).rejects.toThrow();
    await fs.unlink(unknown);
    await fs.writeFile(path.join(output, 'postprocessor-inspection.json'), JSON.stringify({ offlineOnly: true, fixture: path.basename(fixture), result, unknownRejected: true }, null, 2));
}, 120000);
