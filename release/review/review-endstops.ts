import { xEndstopOptions, yEndstopOptions } from '@/data/endstops';
import { PrinterAxis } from '@/zods/motion';
import type { PrinterConfiguration } from '@/zods/printer-configuration';

// Endstop option IDs are persistent; badges are derived presentation data.
// Rebuild labels from the same parsed selection that is exported by Review.
export const resolveReviewEndstops = (
	config: PrinterConfiguration,
	toolhead: PrinterConfiguration['toolheads'][number],
) => {
	const current = {
		...toolhead,
		toolNumber: toolhead.axis === PrinterAxis.dual_carriage ? 1 : 0,
	};
	return {
		x: xEndstopOptions(config, current).find((option) => option.id === toolhead.xEndstop.id),
		y: yEndstopOptions(config, current).find((option) => option.id === toolhead.yEndstop.id),
	};
};
