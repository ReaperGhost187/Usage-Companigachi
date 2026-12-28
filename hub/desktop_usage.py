"""Read desktop plan bars, using Windows' local clock for localized weekday labels."""
from datetime import datetime,timedelta
from pathlib import Path
import argparse
import json
import os
import re
import subprocess
import time

HERE=Path(__file__).resolve().parent

def reset_epoch(label, now):
    match=re.fullmatch(r'Resets? ([a-z]{3,9}) (\d{1,2}):(\d\d) ([AP]M)',label or '',re.I)
    if not match:return None
    name,h,m,period=match.groups()
    days=['mon','tue','wed','thu','fri','sat','sun']
    weekday=name[:3].lower()
    if weekday not in days or not 1<=int(h)<=12 or not 0<=int(m)<60:return None
    hour=int(h)%12+(12 if period.upper()=='PM' else 0)
    base=datetime.fromtimestamp(now)
    dt=base.replace(hour=hour,minute=int(m),second=0,microsecond=0)
    dt+=timedelta(days=(days.index(weekday)-dt.weekday())%7)
    if dt<=base:dt+=timedelta(days=7)
    return int(dt.timestamp())

def normalize(slot, data, timestamp):
    result={'source':'grok-usage' if slot=='x' else 'claude-usage','observed_at':timestamp}
    for window in ('weekly','session'):
        w=data.get(window) or {}
        n=w.get('used')
        if type(n) not in (int,float) or not 0<=n<=100:continue
        reset=reset_epoch(w.get('reset'),timestamp)
        if reset and reset>timestamp+(18100 if window=='session' else 608400):reset=None
        result[window]={'used':int(n+.5),'reset_at':reset}
    return result

def observe(open_panes=False):
    cmd=[str(Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'),
         '-NoProfile','-NonInteractive','-File',str(HERE/'read_desktop.ps1')]
    if open_panes:cmd.append('-Open')
    p=subprocess.run(cmd,timeout=65 if open_panes else 15,capture_output=True,
                     creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    if p.returncode:raise RuntimeError('Desktop availability check failed')
    snapshot=json.loads(p.stdout)
    return {slot:normalize(slot,item,int(time.time())) for slot,item in snapshot.items()
            if slot in ('claude1','claude2','x')}

if __name__=='__main__':
    from pc_feed import cache
    p=argparse.ArgumentParser()
    p.add_argument('--open',action='store_true')
    options=p.parse_args()
    for k,v in observe(options.open).items():
        cache(k,v,explicit=options.open)
        print(k, {w:v[w]['used'] for w in ('session','weekly') if v.get(w)})
