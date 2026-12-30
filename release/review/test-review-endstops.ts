import assert from 'node:assert/strict';
import { resolveReviewEndstops } from '@/data/ratos-kalico-review-endstops';
import { PrinterAxis } from '@/zods/motion';
import type { PrinterConfiguration } from '@/zods/printer-configuration';

type Tool = PrinterConfiguration['toolheads'][number];
const stale = (id: string, board: string) => ({
	id,
	title: 'Physical Endstop',
	badge: [{ color: 'purple', children: board }],
});
const selected = {
	axis: PrinterAxis.x,
	toolNumber: 0,
	toolboard: { name: 'Orbitool O2s' },
	xEndstop: stale('endstop-toolboard', 'EBB42 v1.2'),
	yEndstop: stale('endstop', 'Octopus V1.1 F446'),
};
const current = (name: string) => ({ controlboard: { name } }) as PrinterConfiguration;
const review = (th: unknown, board = 'Manta M8P v2.0') => resolveReviewEndstops(current(board), th as Tool);
const label = (option: ReturnType<typeof review>['x']) => option?.badge?.[0]?.children;

const before = JSON.stringify(selected);
const actual = review(selected);
assert.equal(label(actual.x), 'Orbitool O2s T0');
assert.equal(label(actual.y), 'Manta M8P v2.0');
assert.equal(JSON.stringify(selected), before, 'must not mutate selected hardware or endstop IDs');
assert.equal(label(review({ ...selected, toolboard: { name: 'Other toolboard' } }).x), 'Other toolboard T0');
assert.equal(label(review(selected, 'Other mainboard').y), 'Other mainboard');
const sensorless = review({
	...selected,
	toolboard: null,
	xEndstop: stale('sensorless', 'Old board'),
	yEndstop: stale('sensorless', 'Old board'),
}, 'Voron controlboard');
assert.equal(sensorless.x?.title, 'Sensorless Homing');
assert.equal(label(sensorless.x), 'Voron controlboard');
assert.equal(label(sensorless.y), 'Voron controlboard');
const mainboard = review({ ...selected, toolboard: null, xEndstop: stale('endstop', 'Old board') });
assert.equal(label(mainboard.x), 'Manta M8P v2.0');
assert.equal(review({ ...selected, toolboard: null }).x, undefined, 'no invented toolboard badge');
assert.equal(label(review({ ...selected, axis: PrinterAxis.dual_carriage, toolboard: { name: 'T1 board' } }).x), 'T1 board T1');
console.log('Review endstop labels: selected board changes, T0/T1, physical and sensorless, invalid toolboard, and no mutations passed');
