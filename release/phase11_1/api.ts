import type { NextApiRequest, NextApiResponse } from 'next';
import { createConnection } from 'net';

export const config = { api: { bodyParser: { sizeLimit: '16kb' } } };

export default async function handler(req: NextApiRequest, res: NextApiResponse) {
    res.setHeader('Cache-Control', 'no-store');
    if (req.method !== 'POST' || !req.body || typeof req.body !== 'object' ||
        !['status','scan','wifi','ethernet','identity','confirm','cancel'].includes(req.body.action)) {
        res.status(400).json({ok:false,message:'Invalid network request'}); return;
    }
    return new Promise<void>(resolve => {
    const socket = createConnection('/run/ratos-kalico-network/control.sock');
    let body = '', done = false;
    const finish = (code: number, result: unknown) => {
        if (done) return; done = true; socket.destroy(); res.status(code).json(result); resolve();
    };
    socket.setTimeout(110000, () => finish(504,{ok:false,message:'Network operation timed out; reconnect and check status'}));
    socket.on('error', () => finish(503,{ok:false,message:'Network service unavailable or busy'}));
    socket.on('connect', () => socket.write(JSON.stringify(req.body)+'\n'));
    socket.on('data', chunk => {
        body += chunk.toString('utf8');
        if (body.length > 65536) finish(502,{ok:false,message:'Invalid network service response'});
    });
    socket.on('end', () => {
        try { const result = JSON.parse(body); finish(result.ok ? 200 : 400,result); }
        catch { finish(502,{ok:false,message:'Invalid network service response'}); }
    });
    });
}
