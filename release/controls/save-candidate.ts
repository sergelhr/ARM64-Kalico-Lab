import { lstatSync, mkdirSync, mkdtempSync, readdirSync, renameSync, rmSync, writeFileSync } from 'fs';
import path from 'path';

const base = '/var/lib/ratos-kalico-preview/data/saved-configurations';
const safeName = (name: string) => name.length <= 240 && /^(?:[A-Za-z0-9_][A-Za-z0-9_.-]*\/)*[A-Za-z0-9_][A-Za-z0-9_.-]*\.(?:cfg|conf)$/.test(name);

export function saveCandidate(bundle: { files: { fileName: string; content: string }[] }) {
    const names = new Set(bundle.files.map(f => f.fileName));
    if (!names.has('printer.cfg') || !names.has('RatOS.cfg') || names.size !== bundle.files.length ||
        bundle.files.length > 64 || bundle.files.some(f => !safeName(f.fileName) || typeof f.content !== 'string' || f.content.length > 1048576) ||
        Buffer.byteLength(JSON.stringify(bundle)) > 2 * 1024 * 1024) {
        throw new Error('Invalid candidate inventory');
    }
    mkdirSync(base, { recursive: true, mode: 0o700 });
    const stat = lstatSync(base);
    if (!stat.isDirectory() || stat.isSymbolicLink() || stat.uid !== process.getuid?.() ||
        (stat.mode & 0o077) !== 0) throw new Error('Unsafe candidate directory');
    if (readdirSync(base).length >= 100) throw new Error('Saved configuration limit reached; archive old snapshots over SSH.');
    const staging = mkdtempSync(path.join(base, '.pending-'));
    const target = path.join(base, new Date().toISOString().replace(/[:.]/g, '-') + '-' + path.basename(staging).slice(9));
    try {
        for (const f of bundle.files) {
            const destination = path.join(staging, f.fileName);
            mkdirSync(path.dirname(destination), { recursive: true, mode: 0o700 });
            writeFileSync(destination, f.content, { flag: 'wx', mode: 0o600 });
        }
        writeFileSync(path.join(staging, 'review.json'), JSON.stringify(bundle, null, 2) + '\n', { flag: 'wx', mode: 0o600 });
        renameSync(staging, target);
        return target;
    } catch (e) {
        rmSync(staging, { recursive: true, force: true });
        throw e;
    }
}
