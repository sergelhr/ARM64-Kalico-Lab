import { execFile } from 'child_process';
import { promisify } from 'util';
import { readFileSync, lstatSync } from 'fs';
import { createHash } from 'crypto';
import { createConnection } from 'net';
import { boardIds, firmwareProfiles, type FirmwareBoard } from '@/helpers/ratos-kalico-catalogue';

export const boards = boardIds;
export type { FirmwareBoard };
const run = promisify(execFile);
const base = '/var/lib/ratos-kalico-preview/data/firmware';
const pin = 'd13618c659f49b1a9235c80a5b16fc4cc6967952';

export async function compileCandidate(board: FirmwareBoard) {
    const info = firmwareProfiles[board];
    await run('/usr/local/share/ratos-kalico-controls/catalogue-compile.py', [board], {
        timeout: 600000, maxBuffer: 128 * 1024, env: { ...process.env, PATH: '/usr/bin:/bin', HOME: '/home/pi' },
    });
    const p = base + '/' + board;
    const manifest = JSON.parse(readFileSync(p + '/candidate.json', 'utf8'));
    const binary = p + '/' + info.binary;
    const st = lstatSync(binary);
    if (manifest.board !== board || manifest.host_commit !== pin || !st.isFile() ||
        st.size < 1024 || st.size > 8 * 1024 * 1024) throw new Error('Invalid candidate');
    const blob = readFileSync(binary);
    const sha = createHash('sha256').update(blob).digest('hex');
    if (manifest.sha256 !== sha) throw new Error('Firmware hash mismatch');
    return { board, sha256: sha, version: String(manifest.firmware_version), address: String(manifest.address),
        bytes: blob.length, binary: blob.toString('base64'), download: info.download,
        dictionarySha256: createHash('sha256').update(readFileSync(p + '/klipper.dict')).digest('hex') };
}

function requestUsb(board: FirmwareBoard, action: 'identify' | 'flash', sha256?: string): Promise<{message: string}> {
    const info = firmwareProfiles[board];
    if (action === 'identify' && !info.native_usb || action === 'flash' && info.method !== 'stm32-auto') {
        return Promise.reject(new Error('This catalogue profile requires its board-specific manual method.'));
    }
    return new Promise((resolve, reject) => {
        const sock = createConnection('/run/ratos-kalico-flash/o2s.sock');
        let response = '';
        const fail = (message: string) => { sock.destroy(); reject(new Error(message)); };
        sock.setTimeout(330000, () => fail('USB operation status timed out. Inspect the controller before retrying.'));
        sock.on('error', () => fail('USB firmware service unavailable or busy. Check ratos-kalico-o2s.socket.'));
        sock.on('connect', () => sock.write(JSON.stringify({
            action, board, confirmed: true, ...(action === 'flash' ? {sha256} : {}),
        }) + '\n'));
        sock.on('data', chunk => {
            response += chunk.toString('utf8');
            if (response.length > 4096) fail('Invalid firmware service response');
        });
        sock.on('end', () => {
            try {
                const result = JSON.parse(response);
                if (result.ok !== true) throw new Error(String(result.message || 'Firmware operation refused'));
                resolve({message: String(result.message)});
            } catch (error) { reject(error); }
        });
    });
}

export function identifyCandidate(board: FirmwareBoard) {
    return requestUsb(board, 'identify');
}
export function flashCandidate(board: FirmwareBoard, sha256: string): Promise<{message: string}> {
    return requestUsb(board, 'flash', sha256);
}

export async function installedFirmware(board: FirmwareBoard) {
    const info = firmwareProfiles[board];
    const object = info.host ? 'mcu rpi' : info.tool == null ? 'mcu' : 'mcu toolboard_t' + info.tool;
    const serialName = 'usb-Klipper_' + info.mcu + '_' + board + '-if00';
    try {
        const response = await fetch('http://127.0.0.1:7125/printer/objects/query?' +
            encodeURIComponent(object) + '&configfile&webhooks', {
                cache: 'no-store', signal: AbortSignal.timeout(3500),
            });
        if (response.ok) {
            const status = (await response.json()).result?.status;
            const mcu = status?.[object];
            const serial = status?.configfile?.settings?.[object]?.serial;
            const exactSerial = info.host ? serial === info.serial_path :
                serial === '/dev/RatOS/' + board || (info.native_usb && serial === '/dev/serial/by-id/' + serialName);
            if (status?.webhooks?.state === 'ready' && exactSerial && mcu?.mcu_constants?.MCU === info.mcu &&
                typeof mcu.mcu_version === 'string' && typeof mcu.app === 'string') {
                return { board, source: 'connected' as const, version: String(mcu.mcu_version),
                    app: String(mcu.app), mcu: info.mcu, dictionarySha256: null, checked_at: new Date().toISOString(),
                    sourceMatches: mcu.app === 'Kalico' && pin.startsWith(String(mcu.mcu_version).match(/-g([0-9a-f]{7,40})$/)?.[1] ?? '!') };
            }
        }
    } catch { /* No connected host; never open serial from the sandbox. */ }
    if (info.native_usb) {
        const path = '/var/lib/ratos-kalico-firmware-review/' + board + '.json';
        try {
            const st = lstatSync(path);
            if (!st.isFile() || st.uid !== 0 || (st.mode & 0o022) !== 0 || st.size > 16384) throw new Error('Invalid report');
            const d = JSON.parse(readFileSync(path, 'utf8'));
            if (d.board === board && d.host_commit === pin && d.status === 'identified' && d.mcu === info.mcu &&
                typeof d.version === 'string' && typeof d.app === 'string' && Number.isFinite(Date.parse(d.checked_at))) {
                return {board, source: 'last-identified' as const, version: String(d.version), app: String(d.app),
                    mcu: info.mcu, checked_at: String(d.checked_at),
                    dictionarySha256: typeof d.dictionary_sha256 === 'string' && /^[0-9a-f]{64}$/.test(d.dictionary_sha256) ? d.dictionary_sha256 : null,
                    sourceMatches: d.app === 'Kalico' && pin.startsWith(String(d.version).match(/-g([0-9a-f]{7,40})$/)?.[1] ?? '!')};
            }
        } catch { /* No qualified identification report. */ }
    }
    return {board, source: 'unavailable' as const, version: null, app: null,
        mcu: info.mcu, checked_at: null, dictionarySha256: null, sourceMatches: false};
}
