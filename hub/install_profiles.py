"""Install the quota-only status line on the two separate profiles on Windows."""
import os
import json
import sys
from pathlib import Path
import shutil
import time

def configure(profile,account):
    script=Path(__file__).resolve().parent/'claude_statusline.py'
    command=f'"{Path(sys.executable).as_posix()}" "{script.as_posix()}" {account} --cache'
    settings=profile/'settings.json'
    if not settings.is_file():return 'missing profile'
    original=settings.read_bytes()
    obj=json.loads(original.decode('utf-8-sig'))
    if obj.get('statusLine',{}).get('command')==command:return 'already installed'
    if 'statusLine' in obj:return 'existing status line kept'
    # Preserve every pre-existing preference. Back up only on this PC.
    backup=profile/('settings.pre-usage-pulse-'+str(time.time_ns())+'.bak')
    shutil.copy2(settings,backup)
    if backup.read_bytes()!=original:raise OSError('Backup could not be verified')
    obj['statusLine']={'type':'command','command':command}
    tmp=profile/('pulse-settings-%s.tmp'%os.getpid())
    tmp.write_text(json.dumps(obj,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    if settings.read_bytes()!=original:raise OSError('Settings changed')
    os.replace(tmp,settings)
    assert json.loads(settings.read_text(encoding='utf-8'))==obj
    return 'quota display installed and prior preferences backed up'

if __name__=='__main__':
    print('Claude 1',configure(Path.home()/'.claude','claude1'))
    print('Claude 2',configure(Path(os.environ['LOCALAPPDATA'])/'ClaudeCode-Account2','claude2'))
