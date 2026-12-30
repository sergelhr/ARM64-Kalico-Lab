// Restricted file-inspection CLI built with upstream's esbuild toolchain.
// No config/system/extension/firmware commands; no input modification.
import { Command } from 'commander';
import { postprocessor } from '@/cli/commands/postprocessor';
import { loadEnvironment } from '@/cli/util';
import { realpathSync, statSync } from 'node:fs';
import path from 'node:path';

const work = process.env.PHASE4_WORKDIR;
const envFile = process.env.PHASE4_ENV_FILE;
const args = process.argv.slice(2);
if (!work || !envFile || args.length !== 3 || args[0] !== 'postprocess' || args[1] !== '--non-interactive') {
    throw new Error('Offline preview only: set PHASE4_WORKDIR and PHASE4_ENV_FILE; use postprocess --non-interactive <copy.gcode>');
}
const root = realpathSync(work);
const file = realpathSync(args[2]);
if (!file.startsWith(root + path.sep) || !file.endsWith('.gcode') || !statSync(file).isFile()) {
    throw new Error('An isolated local G-code copy is required.');
}
loadEnvironment(envFile);
// Upstream getRealPath requires the CLI working-directory variable even for
// absolute inputs. Set it to the same already-validated isolated workspace.
process.env.RATOS_BIN_CWD = root;
const program = new Command().name('ratos-kalico-postprocess-preview');
postprocessor(program);
await program.parseAsync([process.argv[0], process.argv[1], 'postprocess', '--non-interactive', file]);
