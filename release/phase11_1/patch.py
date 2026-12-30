#!/usr/bin/env python3
"""Replace preview Wi-Fi screen with the NetworkManager-specific wizard step."""
from pathlib import Path
import re
import sys
HERE=Path(__file__).resolve().parent

def once(s,old,new):
    if s.count(old)!=1: raise ValueError('Unexpected source anchor: '+old)
    return s.replace(old,new,1)

def patch(repo):
    root=Path(repo)/'src'
    steps=root/'components/setup-steps/index.tsx'
    page=root/'app/wizard/page.tsx'
    wifi=root/'components/setup-steps/wifi-setup.tsx'
    api=root/'pages/api/ratos-network.ts'
    s=once(steps.read_text(),'const defaultStep = props.hasWifiInterface && !props.isConnectedToWifi ? 0 : 1;', 'const defaultStep = 0;')
    s=once(s,'export const SetupSteps: React.FC<WizardProps> = (props) => {','export const SetupSteps: React.FC<WizardProps> = () => {')
    p=page.read_text()
    p=once(p,'const connected = true;','const connected = false;')
    p=once(p,'hasWifiInterface={false}','hasWifiInterface={true}')
    trpc=root/'server/trpc.ts'
    t=once(trpc.read_text(),'RatOS-Kalico preview: printer and system changes are disabled.','This operation is not implemented in RatOS-Kalico. Use the supported configuration controls.')
    if api.exists(): raise ValueError('Network route already exists')
    steps.write_text(s);page.write_text(p);trpc.write_text(t)
    wifi.write_text((HERE/'network.tsx').read_text())
    api.write_text((HERE/'api.ts').read_text())

if __name__=='__main__': patch(sys.argv[1])
