"""Publish supported quota readings from the signed-in PC to the user's private hub.
No prompts, raw status payloads, account identifiers or access keys cross SSH.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
from codex_collector import read_limits

HOME=Path.home()
LOCAL=Path(os.environ.get('LOCALAPPDATA',HOME/'.local/share'))
STATE=LOCAL/'UsagePulse'/'readings'
ACCOUNTS=('claude1','claude2','gpt','x')
NO_UI=getattr(subprocess,'CREATE_NO_WINDOW',0)

def check_record(report):
    if not isinstance(report,dict) or not isinstance(report.get('observed_at'),int):
        raise ValueError('Missing timestamp')
    allowed={'codex-app-server','claude-statusline','claude-cli','claude-usage','grok-usage','manual'}
    if report.get('source') not in allowed:
        raise ValueError('Unknown source')
    clean={'observed_at':report['observed_at'],'source':report['source']}
    for k in ('session','weekly'):
        w=report.get(k) or {}
        n=w.get('used')
        r=w.get('reset_at')
        if n is None:
            clean[k]=None
        elif type(n) is int and 0<=n<=100 and (r is None or type(r) is int and 0<=r<=4102444800):
            clean[k]={'used':n,'reset_at':r}
        else: raise ValueError('Invalid quota')
    if not (clean['session'] or clean['weekly']):
        raise ValueError('No quota')
    return clean

def cache(account,record,explicit=False):
    if account not in ACCOUNTS:raise ValueError('Unknown account')
    clean=check_record(record)
    STATE.mkdir(exist_ok=True,parents=True)
    path=STATE/(account+'.json')
    try:
        prev=json.loads(path.read_text(encoding='utf-8'))
        if prev['observed_at']>clean['observed_at']:return
        # Repainting a status line with the same quota is not a fresh observation.
        if not explicit and all(prev.get(k)==clean[k] for k in ('weekly','session')):return
        # A tab left open must not erase a newer Claude Code event.
        if not explicit and clean['source']=='claude-usage' and prev.get('source') in ('claude-statusline','claude-cli') and clean['observed_at']-prev['observed_at']<1800:return
    except (FileNotFoundError,ValueError,KeyError):pass
    tmp=path.with_suffix('.%d.tmp'%os.getpid())
    tmp.write_text(json.dumps(clean),encoding='utf-8')
    os.replace(tmp,path)

def exchange(records):
    outgoing={a:check_record(r) for a,r in records.items() if a in ACCOUNTS}
    process=subprocess.run(['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=6','usage-pulse-hub',
                      'python3','usage-pulse/hub/ingest.py'],
                     input=json.dumps(outgoing).encode(),capture_output=True,timeout=25,creationflags=NO_UI)
    if process.returncode:
        raise RuntimeError('No hub reply')
    snap=json.loads(process.stdout)
    # The PC can read a fifth meter from the hub. Only usage-pulse-hub polls it.
    keys=set(snap.get('accounts',{}))
    if snap.get('schema')!=1 or snap.get('demo') is not False or not set(ACCOUNTS)<=keys<=set(ACCOUNTS)|{'gemini'}:
        raise RuntimeError('Hub did not return live schema')
    return snap

def collect():
    records={}
    try:
        from desktop_usage import observe
        for name,record in observe().items():cache(name,record)
    except Exception: pass  # A closed app must never stop the other sources.
    try:
        exe=shutil.which('codex.exe') or str(LOCAL/'Programs/OpenAI/Codex/bin/codex.exe')
        records['gpt']=check_record(read_limits(exe))
    except Exception as e:
        print('Codex unavailable:',type(e).__name__)
    for account in ('claude1','claude2','x'):
        try:
            cached=check_record(json.loads((STATE/(account+'.json')).read_text(encoding='utf-8')))
            if cached['observed_at']<=time.time()+30:records[account]=cached
        except FileNotFoundError: pass
        except Exception:print(account,'cache could not be used')
    return records

def brief(snap):
    for name in ACCOUNTS+('gemini',):
        if name not in snap['accounts']:continue
        r=snap['accounts'][name]
        numbers=[k+'='+str(r[k]['used'])+'%' for k in ('weekly','session') if r[k].get('used') is not None]
        print(name,', '.join(numbers) if numbers else 'pending')

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--check',action='store_true',help='only read the hub')
    parser.add_argument('--snapshot',action='store_true',help='only print the display message')
    a=parser.parse_args()
    try:
        s=exchange({} if a.check else collect())
        if a.snapshot: print(json.dumps(s,separators=(',',':')))
        else: brief(s)
    except Exception as e:
        print('Usage Pulse sync failed:',type(e).__name__)
        raise SystemExit(1)
