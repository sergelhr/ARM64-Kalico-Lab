import { createConnection } from 'net';
import path from 'path';

export function applyCandidate(saved: string): Promise<{message: string; activated: boolean}> {
    const base = '/var/lib/ratos-kalico-preview/data/saved-configurations';
    const snapshot = path.basename(saved);
    if (path.dirname(saved) !== base || !/^\d{4}-\d{2}-\d{2}T[0-9Z-]+-[A-Za-z0-9]{6}$/.test(snapshot)) {
        return Promise.reject(new Error('Invalid saved configuration ID'));
    }
    return new Promise((resolve, reject) => {
        const sock = createConnection('/run/ratos-kalico-apply/control.sock');
        let response = '';
        const fail = (message: string) => { sock.destroy(); reject(new Error(message)); };
        sock.setTimeout(155000, () => fail('Activation status timed out. Inspect Klipper and the activation journal before retrying.'));
        sock.on('error', () => fail('Save & Apply service unavailable or busy. Candidate remains saved.'));
        sock.on('connect', () => sock.write(JSON.stringify({snapshot, isolated: true}) + '\n'));
        sock.on('data', chunk => {
            response += chunk.toString('utf8');
            if (response.length > 4096) fail('Invalid activation response');
        });
        sock.on('end', () => {
            try {
                const r = JSON.parse(response);
                if (r.ok !== true || r.activated !== true) throw new Error(String(r.message || 'Activation failed'));
                resolve({message: String(r.message), activated: true});
            } catch (e) { reject(e); }
        });
    });
}
