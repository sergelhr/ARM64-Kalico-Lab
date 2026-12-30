'use client';
import React, { useEffect, useState } from 'react';
import { StepScreenProps } from '@/hooks/useSteps';

interface Device { device:string; type:string; state:string; connection:string }
interface Address { device:string; address:string }
interface Network { ssid:string; security:string; signal:number }
interface Status { devices:Device[]; addresses:Address[]; hostname:string; name:string; pending:boolean; expires:number|null }

const input = 'w-full rounded border border-zinc-500 bg-transparent p-2';
const button = 'rounded bg-zinc-700 px-4 py-2 text-white disabled:opacity-50';

async function request(data: Record<string, unknown>) {
    const response = await fetch('/configure/api/ratos-network', {method:'POST',
        headers:{'Content-Type':'application/json'},cache:'no-store',body:JSON.stringify(data)});
    const result = await response.json();
    if (!response.ok || !result.ok) throw new Error(result.message || 'Network operation failed');
    return result;
}

export const WifiSetup: React.FC<StepScreenProps> = (props) => {
    const [status,setStatus] = useState<Status|null>(null);
    const [networks,setNetworks] = useState<Network[]>([]);
    const [ssid,setSsid] = useState('');
    const [password,setPassword] = useState('');
    const [host,setHost] = useState('');
    const [name,setName] = useState('');
    const [method,setMethod] = useState('auto');
    const [address,setAddress] = useState('');
    const [gateway,setGateway] = useState('');
    const [dns,setDns] = useState('');
    const [error,setError] = useState('');
    const [message,setMessage] = useState('');
    const [busy,setBusy] = useState(false);
    const [wifi,setWifi] = useState('');
    const [ethernet,setEthernet] = useState('');
    const chosen = networks.find(n => n.ssid===ssid);
    const refresh = async (initial=false) => {
        const s:Status = await request({action:'status'});
        setStatus(s);
        if(initial) {
            setHost(s.hostname); setName(s.name || s.hostname);
            setWifi(s.devices.find(d=>d.type==='wifi')?.device || '');
            setEthernet(s.devices.find(d=>d.type==='ethernet')?.device || '');
        }
    };
    useEffect(() => { void refresh(true).catch(e=>setError(String(e.message))); }, []);
    const perform = async (data:Record<string,unknown>) => {
        setBusy(true);setError('');setMessage('');
        try {
            const result = await request(data);
            if(data.action==='scan') { setNetworks(result.networks);setSsid(''); }
            else {
                if(data.action==='wifi') setPassword('');
                if(data.action==='identity') {
                    setMessage('Identity saved. Reopen using the new .local address if required.');
                } else if(result.pending) setMessage('Reconnect if needed, then confirm the new network within 150 seconds.');
                else setMessage('Network configuration updated.');
                await refresh();
            }
        } catch(e) {setError(e instanceof Error ? e.message : 'Network operation failed');}
        finally {setBusy(false);}
    };
    return <div className="space-y-6 p-4">
        <h3 className="text-xl font-semibold">Network connectivity</h3>
        <p>Configure Ethernet, Wi-Fi and the printer identity. You can continue with the existing connection.</p>
        {error && <p role="alert" className="text-red-500">{error}</p>}
        {message && <p role="status" className="text-green-500">{message}</p>}
        <div className="space-y-2">
            {status?.devices.map(d=><div key={d.device}>{d.device} · {d.type} · {d.state}</div>)}
            {status?.addresses.map(a=><div key={a.device+a.address}><a className="underline" href={'http://'+a.address.split('/')[0]+'/configure/wizard?step=0'}>{a.device}: {a.address}</a></div>)}
            <button type="button" className={button} disabled={busy} onClick={()=>void refresh(true).catch(e=>setError(e.message))}>Refresh status</button>
        </div>
        {status?.pending && <div className="space-y-2 rounded border border-amber-500 p-3">
            <p>Confirm the new network before the rollback timer expires. If the browser loses its connection, open the printer using its new IP or .local address.</p>
            <button type="button" className={button} disabled={busy} onClick={()=>void perform({action:'confirm'})}>Confirm network</button>{' '}
            <button type="button" className={button} disabled={busy} onClick={()=>void perform({action:'cancel'})}>Restore previous network</button>
        </div>}
        <section className="space-y-3">
            <h4 className="font-semibold">Ethernet</h4>
            <select className={input} value={ethernet} onChange={e=>setEthernet(e.target.value)}>
                <option value="">Select interface</option>{status?.devices.filter(d=>d.type==='ethernet').map(d=><option key={d.device}>{d.device}</option>)}
            </select>
            <label className="block">IPv4 mode<select className={input} value={method} onChange={e=>setMethod(e.target.value)}>
                <option value="auto">DHCP (automatic)</option><option value="manual">Static IP</option>
            </select></label>
            {method==='manual' && <>
                <label className="block">IP address / prefix<input className={input} placeholder="192.168.1.123/24" value={address} onChange={e=>setAddress(e.target.value)}/></label>
                <label className="block">Gateway<input className={input} value={gateway} onChange={e=>setGateway(e.target.value)}/></label>
                <label className="block">DNS servers (comma separated)<input className={input} value={dns} onChange={e=>setDns(e.target.value)}/></label>
            </>}
            <button type="button" className={button} disabled={busy||!ethernet||status?.pending} onClick={()=>void perform({action:'ethernet',device:ethernet,method,address,gateway,dns})}>Apply Ethernet settings</button>
        </section>
        <section className="space-y-3">
            <h4 className="font-semibold">Wi-Fi</h4>
            <select className={input} value={wifi} onChange={e=>{setWifi(e.target.value);setNetworks([]);setSsid('');}}>
                <option value="">Select interface</option>{status?.devices.filter(d=>d.type==='wifi').map(d=><option key={d.device}>{d.device}</option>)}
            </select>
            <button type="button" className={button} disabled={busy||!wifi} onClick={()=>void perform({action:'scan',device:wifi})}>Scan Wi-Fi networks</button>
            {networks.length>0&&<label className="block">Network<select className={input} value={ssid} onChange={e=>{setSsid(e.target.value);setPassword('');}}>
                <option value="">Select network</option>{networks.map(n=><option key={n.ssid} value={n.ssid}>{n.ssid} · {n.signal}% · {n.security||'Open'}</option>)}
            </select></label>}
            {chosen&&chosen.security&&chosen.security!=='--'&&<label className="block">Wi-Fi password<input className={input} type="password" autoComplete="new-password" value={password} onChange={e=>setPassword(e.target.value)}/></label>}
            <button type="button" className={button} disabled={busy||!wifi||!chosen||status?.pending} onClick={()=>void perform({action:'wifi',device:wifi,ssid,security:chosen?.security,password})}>Connect Wi-Fi</button>
        </section>
        <section className="space-y-3">
            <h4 className="font-semibold">Printer identity</h4>
            <label className="block">Hostname<input className={input} value={host} onChange={e=>setHost(e.target.value)} /></label>
            <p>Local address: {host}.local</p>
            <label className="block">Printer display name<input className={input} value={name} onChange={e=>setName(e.target.value)} /></label>
            <button type="button" className={button} disabled={busy||!host||!name||status?.pending} onClick={()=>void perform({action:'identity',hostname:host,name})}>Save printer identity</button>
        </section>
        <button type="button" className="rounded bg-green-700 px-5 py-2 text-white disabled:opacity-50" disabled={busy||status?.pending} onClick={props.nextScreen}>Continue to printer selection</button>
    </div>;
};
