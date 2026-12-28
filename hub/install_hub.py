#!/usr/bin/env python3
"""Install Usage Pulse as a private systemd user service on a Linux server."""
import argparse
import ipaddress
import os
from pathlib import Path
import secrets
import subprocess

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--bind',required=True,help='Private LAN address of the collector')
    p.add_argument('--port',type=int,default=8766)
    a=p.parse_args(); addr=ipaddress.ip_address(a.bind)
    if addr.version!=4 or not addr.is_private or addr.is_unspecified:
        p.error('choose a specific private IPv4 LAN address')
    home=Path.home(); app=Path(__file__).resolve().parent
    cfg=home/'.config/usage-pulse'; cfg.mkdir(parents=True,exist_ok=True,mode=0o700)
    env=cfg/'hub.env'
    if not env.exists():
        fd=os.open(env,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'w') as f:
            f.write('USAGE_READ_TOKEN='+secrets.token_urlsafe(32)+'\nUSAGE_WRITE_TOKEN='+secrets.token_urlsafe(32)+'\n')
    env.chmod(0o600)
    services=home/'.config/systemd/user';services.mkdir(parents=True,exist_ok=True)
    unit=services/'usage-pulse.service'
    state=home/'.local/state/usage-pulse/usage.json'
    unit.write_text(f'''[Unit]
Description=Usage Pulse private LAN hub
After=network-online.target

[Service]
Type=simple
WorkingDirectory={app}
EnvironmentFile={env}
ExecStart=/usr/bin/python3 {app}/hub.py --bind {addr} --port {a.port} --state {state}
Restart=on-failure
RestartSec=5
UMask=0077

[Install]
WantedBy=default.target
''')
    subprocess.run(['systemctl','--user','daemon-reload'],check=True)
    subprocess.run(['systemctl','--user','enable','--now','usage-pulse.service'],check=True)
    print(f'Usage Pulse service installed for {addr}:{a.port}. Tokens are stored privately in {env}.')
if __name__=='__main__': main()
