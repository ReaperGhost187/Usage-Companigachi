#!/usr/bin/env python3
"""Install Usage Pulse as a private systemd user service on a Linux server."""
import argparse
import ipaddress
import os
from pathlib import Path
import secrets
import subprocess
import shutil

RFC1918 = tuple(ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
METERS = {"claude-codex": "meters", "grok": "grok", "gemini": "gemini"}

def private_lan(addr):
    return addr.version == 4 and any(addr in net for net in RFC1918)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--bind',required=True,help='Private LAN address of the collector')
    p.add_argument('--port',type=int,default=8766)
    p.add_argument('--meters', nargs='*', choices=METERS, default=[], help='Explicitly install selected meter timers; sign in before enabling')
    a=p.parse_args(); addr=ipaddress.ip_address(a.bind)
    if not private_lan(addr):
        p.error('choose a specific private IPv4 LAN address')
    if not 1 <= a.port <= 65535:
        p.error('choose a valid TCP port')
    home=Path.home(); app=Path(__file__).resolve().parent
    if a.meters and app != home/'usage-pulse/hub':
        p.error('install optional meter units from ~/usage-pulse/hub')
    services=home/'.config/systemd/user'
    unit=services/'usage-pulse.service'
    if unit.is_symlink():
        p.error('unexpected hub unit symlink')
    copies=[]
    for choice in sorted(set(a.meters)):
        name=METERS[choice]
        for suffix in ('service','timer'):
            filename=f'usage-pulse-{name}.{suffix}'
            source,destination=app/filename,services/filename
            if destination.is_symlink():
                p.error('unexpected meter unit symlink')
            if destination.exists() and destination.read_bytes() != source.read_bytes():
                p.error('existing meter unit differs; review it manually')
            copies.append((source,destination))
    cfg=home/'.config/usage-pulse'; cfg.mkdir(parents=True,exist_ok=True,mode=0o700)
    env=cfg/'hub.env'
    if env.is_symlink():
        p.error('unexpected hub environment symlink')
    if not env.exists():
        fd=os.open(env,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'w') as f:
            f.write('USAGE_READ_TOKEN='+secrets.token_urlsafe(32)+'\nUSAGE_WRITE_TOKEN='+secrets.token_urlsafe(32)+'\n')
    env.chmod(0o600)
    services.mkdir(parents=True,exist_ok=True)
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
    for source,destination in copies:
        if not destination.exists():
            shutil.copyfile(source,destination)
    subprocess.run(['systemctl','--user','daemon-reload'],check=True)
    subprocess.run(['systemctl','--user','enable','--now','usage-pulse.service'],check=True)
    print(f'Usage Pulse service installed for {addr}:{a.port}. Tokens are stored privately in {env}.')
    for choice in sorted(set(a.meters)):
        print(f'After verifying sign-in, enable usage-pulse-{METERS[choice]}.timer with systemctl --user.')
if __name__=='__main__': main()
