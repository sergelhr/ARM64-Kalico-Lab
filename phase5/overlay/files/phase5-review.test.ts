import { test, expect, vi } from 'vitest';
import fs from 'node:fs/promises';
import path from 'node:path';
import { SerializedPrinterConfiguration } from '@/zods/printer-configuration';
import { getFilesToWrite, deserializePrinterConfiguration, compareSettings } from '@/server/routers/printer';

vi.mock('server-only', () => ({}));

test('actual configurator review for the single-tool V-Core 3.2H 400 hardware', async () => {
    const input = SerializedPrinterConfiguration.parse(JSON.parse(await fs.readFile(process.env.PHASE5_PROFILE!, 'utf8')));
    const resolved = await deserializePrinterConfiguration(input);
    expect(resolved.printer.id).toBe('v-core-3-hybrid');
    expect(resolved.size).toMatchObject({x: 400, y: 400, z: 400});
    expect(resolved.toolheads).toHaveLength(1);
    expect(resolved.toolheads[0].toolboard?.id).toBe('ldo-orbitool-o2s');
    expect(resolved.toolheads[0].filamentSensor?.id).toBe('orbiter-smart-sensor');
    expect(resolved.rails.find(r => r.axis === 'extruder')?.driver.type).toBe('TMC2240');
    const files = await getFilesToWrite(resolved);
    const ratos = files.find(f => f.fileName === 'RatOS.cfg')!;
    expect(ratos.content).toContain('[include RatOS/printers/v-core-3-hybrid/400.cfg]');
    expect(ratos.content).toContain('[include RatOS/z-probe/beacon.cfg]');
    expect(ratos.content).toContain('[tmc2240 extruder]');
    expect(ratos.content).toContain('rref: 12000');
    expect(ratos.content).toContain('[filament_switch_sensor toolhead_filament_sensor_t0]');
    expect(ratos.content).toContain('[gcode_button filament_sensor_button]');
    const diffs = await compareSettings(input);
    expect(diffs.find(f => f.fileName === 'RatOS.cfg')?.state).toBe('created');
    expect(diffs.find(f => f.fileName === 'printer.cfg')?.diff).toContain('+[include RatOS.cfg]');
    await fs.writeFile(path.join(process.env.PHASE5_OUTPUT!, 'generated-configs.json'), JSON.stringify({
        operational: false, hardwareTested: false,
        results: [{label: 'ratrig-vcore32h-400-review', fixture: input,
            files: files.map(f => ({fileName: f.fileName, content: f.content})), diffCount: diffs.length}]
    }, null, 2));
}, 120000);
