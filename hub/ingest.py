"""Server-side quota importer over SSH. Both hub keys stay on the server."""
import ipaddress
import json
import re
import sys
import urllib.request as http
from pathlib import Path

def config():
    home=Path.home()
    unit=(home/'.config/systemd/user/usage-pulse.service').read_text()
    addr,port=re.search(r'--bind ([0-9.]+) --port ([0-9]+)',unit).groups()
    if not ipaddress.ip_address(addr).is_private:
        raise ValueError("expected a LAN address")
    keys=dict(line.split('=',1) for line in (home/'.config/usage-pulse/hub.env').read_text().splitlines() if '=' in line)
    return f'http://{addr}:{port}',keys

def exchange(reports):
    if not isinstance(reports,dict) or not set(reports)<={'gpt','claude1','claude2','x','gemini'}:
        raise ValueError("unrecognized account")
    base,keys=config()
    opener=http.build_opener(http.ProxyHandler({}))
    def call(path,key,body=None):
        data=json.dumps(body).encode() if body is not None else None
        req=http.Request(base+path,data,{'Authorization':'Bearer '+keys[key],'Content-Type':'application/json'})
        with opener.open(req,timeout=5) as r:
            return json.load(r)
    current=call('/v1/usage','USAGE_READ_TOKEN')
    if current.get('demo'):
        raise ValueError('hub is in demonstration mode')
    for account,record in reports.items():
        accounts=current['accounts']
        prior=accounts.get(account, {}) if account=='gemini' else accounts[account]
        prev=prior.get('observed_at') or 0
        if record['observed_at']<=prev:continue
        call('/v1/account','USAGE_WRITE_TOKEN',{'account':account,'record':record})
    return call('/v1/usage','USAGE_READ_TOKEN') if reports else current

if __name__=='__main__':
    print(json.dumps(exchange(json.loads(sys.stdin.read(8193))),separators=(',',':')))
