"""Read /usage in its own Windows pseudoconsole. No changes to the interactive
desktop, no input to other processes and no transcript files or model prompts.
"""
import ctypes as C
from ctypes import wintypes as W
import subprocess
from pathlib import Path
import re
import threading
import time
import unicodedata

WIDTH, HEIGHT = 132, 50
BLOCK = re.compile(
    r"\b(?:trust (?:the |this |these )?(?:folder|project|director|workspac|file)|"
    r"do you trust|yes,? i trust|is this a project you|permission required|"
    r"grant (?:access|permission)|do you (?:allow|approve|want to)|"
    r"would you like to|are you sure|accept (?:terms|the terms)|approve this|"
    r"login required|not logged in|not signed in|log in (?:to|with)|"
    r"sign in (?:to|with)|please (?:log|sign) in|choose (?:a )?login|"
    r"authenticate (?:to|with)|enter (?:the |your )?(?:code|api key)|"
    r"open (?:the |your )?browser|press enter to|confirm (?:your|this)|"
    r"allow once|allow always|yes,? allow|esc to cancel|security notice|"
    r"select (?:a |the )?(?:theme|color|option|account|model))", re.I)
PROMPT = re.compile(r"^\s*(?:\u276f|\u203a|\u25b6|>)\s*(?:$|Try |Ask |Type )", re.M)
TYPED = re.compile(r"^\s*(?:\u276f|\u203a|\u25b6|>)\s*/usage\s*$", re.M)
CSI = re.compile(r"\x1b\[([0-9;:<?=>! ]*)([@-~])")
CONTROL = re.compile(r"\x1b(?:\][^\x07\x1b]*(?:\x07|\x1b\\)|"
                     r"[PX^_][\s\S]*?\x1b\\|[()][0-9A-Z]|[=>78])")


def screen(raw):
    """Small VT text surface for cursor-positioned progress and reset labels."""
    source = CONTROL.sub("", raw.decode("utf-8", "replace"))
    buf = [[" "]*WIDTH for _ in range(HEIGHT)]
    i = row = col = 0
    while i < len(source):
        c = source[i]
        if c == "\x1b":
            match = CSI.match(source, i)
            if not match:
                i += 1
                continue
            i = match.end()
            args, action = match.groups()
            # A color change between a full-width rule and the prompt must
            # preserve pending autowrap. Only cursor operations can cancel it.
            if action=="m" or args.startswith(("?", ">", "<")):
                continue
            nums = [int(s) if s.isdigit() and len(s)<6 else 0 for s in args.split(";")]
            n = nums[0] or 1
            if action in "Hf":
                row, col = n-1, max(0, (nums+[1])[1]-1)
            elif action == "G": col = n-1
            elif action == "d": row = n-1
            elif action == "A": row -= n
            elif action == "B": row += n
            elif action == "C": col += n
            elif action == "D": col -= n
            elif action == "S":
                for _ in range(min(n,HEIGHT)):
                    buf.pop(0)
                    buf.append([" "]*WIDTH)
            elif action == "J":
                if nums[0] in (2,3):
                    buf = [[" "]*WIDTH for _ in range(HEIGHT)]
                elif nums[0] == 0:
                    buf[row][col:] = [" "]*(WIDTH-col)
                    for r in range(row+1, HEIGHT): buf[r] = [" "]*WIDTH
            elif action in "KX":
                start = 0 if action=="K" and nums[0] in (1,2) else col
                end = min(WIDTH,col+n) if action=="X" else col+1 if nums[0]==1 else WIDTH
                buf[row][start:end] = [" "]*(end-start)
            row, col = max(0,min(row,HEIGHT-1)),max(0,min(col,WIDTH-1))
            continue
        i += 1
        if c == "\r": col=0
        elif c == "\n":
            row += 1
            if row == HEIGHT:
                buf.pop(0)
                buf.append([" "]*WIDTH)
                row -= 1
        elif c == "\b": col=max(0,col-1)
        elif c >= " " and not unicodedata.combining(c):
            if col>=WIDTH:
                col=0
                row+=1
                if row==HEIGHT:
                    buf.pop(0)
                    buf.append([" "]*WIDTH)
                    row-=1
            if col < WIDTH: buf[row][col]=c
            col=min(WIDTH,col+(2 if unicodedata.east_asian_width(c) in "WF" else 1))
    return "\n".join("".join(line).rstrip() for line in buf)


WINDOW = re.compile(r'^\s*(current session|(?:current|this) week(?:\s*\(all models\))?|weekly usage|5[- ]hour(?: limit)?|7[- ]day(?: limit)?)(?=\s|$|:)',re.I)
PERCENT = re.compile(r'(?<![\d.-])(\d{1,3}(?:\.\d+)?)\s*%\s*(used|remaining|left|consumed)\b',re.I)
RESET = re.compile(r'\bresets?\s+(?:at\s+)?((?:[a-z]{3,9}\s+(?:\d{1,2},\s+(?:20\d\d,\s+)?)?)?\d{1,2}(?::\d\d)?\s*[ap]m)\b',re.I)

def parse_usage(text):
    """Match meter-specific labels, never context usage, per-model or cost."""
    if re.search(r'unable to load|failed to (fetch|load)|error loading|login required|not logged in', text, re.I):
        return None
    lines=[line.strip(' \t│┃╭╰') for line in text.splitlines() if line.strip()]
    windows={}
    for index,line in enumerate(lines):
        head=WINDOW.match(line)
        if not head or re.search(r'sonnet|opus|haiku|extra usage|credits',line,re.I):
            continue
        name='session' if 'session' in head[1].lower() or head[1].startswith('5') else 'weekly'
        group=[]
        for n in lines[index:index+5]:
            if group and (WINDOW.match(n) or re.match(r'(?:current week|extra|sonnet|opus|credits|usage breakdown)',n,re.I)):
                break
            group.append(n)
            if re.search(r'\bresets?\b',n,re.I):break
        body=' '.join(group)
        values=PERCENT.findall(body)
        if len(values)!=1 or name in windows or float(values[0][0])>100:continue
        amount,unit=values[0]
        used=float(amount)
        if unit.lower() in ('remaining','left'):used=100-used
        reset=RESET.search(body)
        windows[name]={'used':int(used+.5),'reset':reset[1] if reset else ''}
    return windows if 'weekly' in windows and 'session' in windows else None

class Startup(C.Structure):
    _fields_=[("cb",W.DWORD),("r",W.LPWSTR),("desk",W.LPWSTR),("title",W.LPWSTR),
              ("fields",W.DWORD*8),("size",W.WORD*2),("reserved",C.c_void_p),
              ("handles",W.HANDLE*3),("attrs",C.c_void_p)]


class Proc(C.Structure):
    _fields_=[("process",W.HANDLE),("thread",W.HANDLE),("pid",W.DWORD),("tid",W.DWORD)]


def read_usage(exe,cwd,env,timeout=16):
    k=C.WinDLL('kernel32',use_last_error=True)
    H, D, P = W.HANDLE, W.DWORD, C.c_void_p
    def bind(fn,result,*args):
        fn.argtypes=args
        fn.restype=result
    bind(k.CreatePipe,W.BOOL,P,P,P,D)
    bind(k.CreatePseudoConsole,C.c_long,D,H,H,D,P)
    bind(k.ClosePseudoConsole,None,H)
    bind(k.InitializeProcThreadAttributeList,W.BOOL,P,D,D,P)
    bind(k.UpdateProcThreadAttribute,W.BOOL,P,D,C.c_size_t,P,C.c_size_t,P,P)
    bind(k.DeleteProcThreadAttributeList,None,P)
    bind(k.CreateProcessW,W.BOOL,W.LPCWSTR,W.LPWSTR,P,P,W.BOOL,D,P,W.LPCWSTR,P,P)
    bind(k.GetStdHandle,H,D)
    bind(k.SetStdHandle,W.BOOL,D,H)
    bind(k.CloseHandle,W.BOOL,H)
    bind(k.ReadFile,W.BOOL,H,P,D,P,P)
    bind(k.WriteFile,W.BOOL,H,P,D,P,P)
    bind(k.WaitForSingleObject,D,H,D)
    bind(k.TerminateProcess,W.BOOL,H,W.UINT)
    def check(ok):
        if not ok: raise C.WinError(C.get_last_error())
    ir,iw,orr,ow,pc=H(),H(),H(),H(),H()
    info,proc=Startup(),Proc()
    reader=None
    def close(h):
        if h.value:
            k.CloseHandle(h)
            h.value=None
    def send(data):
        n=D()
        check(k.WriteFile(iw,data,len(data),C.byref(n),None) and n.value==len(data))
    output=bytearray()
    def drain():
        buf=C.create_string_buffer(8192)
        n=D()
        while k.ReadFile(orr,buf,len(buf),C.byref(n),None) and n.value:
            if len(output)<512000:output.extend(buf.raw[:n.value])
    try:
        check(k.CreatePipe(C.byref(ir),C.byref(iw),None,0))
        check(k.CreatePipe(C.byref(orr),C.byref(ow),None,0))
        check(k.CreatePseudoConsole((HEIGHT<<16)|WIDTH,ir,ow,0,C.byref(pc))==0)
        close(ir)
        close(ow)
        reader=threading.Thread(target=drain,daemon=True)
        reader.start()
        n=C.c_size_t()
        k.InitializeProcThreadAttributeList(None,1,0,C.byref(n))
        mem=C.create_string_buffer(n.value)
        check(k.InitializeProcThreadAttributeList(mem,1,0,C.byref(n)))
        info.cb=C.sizeof(info)
        info.attrs=C.addressof(mem)
        check(k.UpdateProcThreadAttribute(info.attrs,0,0x20016,pc,C.sizeof(H),None,None))
        block=None
        if env is not None:
            block=C.create_unicode_buffer("".join(f"{key}={value}\0" for key,value in sorted(env.items()))+"\0")
        cmd=C.create_unicode_buffer(subprocess.list2cmdline([str(exe), '--strict-mcp-config',
            '--no-chrome','--setting-sources','user','--tools=']))
        # A parent launched via pipes can pass those redirected handles even
        # into a pseudoconsole session. Reserve the child's streams for ConPTY.
        original=[(s,k.GetStdHandle(s)) for s in (-10,-11,-12)]
        try:
            for s,_ in original:check(k.SetStdHandle(s,None))
            check(k.CreateProcessW(str(exe),cmd,None,None,False,0x80400,block,str(cwd),C.byref(info),C.byref(proc)))
        finally:
            for s,h in original:k.SetStdHandle(s,h)
        end=time.monotonic()+timeout
        sent=ready=found=0
        reset_labels={}
        text=""
        size=0
        while time.monotonic()<end and k.WaitForSingleObject(proc.process,120)==258:
            now=time.monotonic()
            if len(output)>=512000:return "overflow",None
            if size!=len(output):
                size=len(output)
                text=screen(bytes(output))
            if not sent:
                if BLOCK.search(text):return "needs-review",None
                if PROMPT.search(text) and 'claude code' in text.lower():
                    if not ready:ready=now
                    if now-ready>.9:
                        send(b"/usage")
                        time.sleep(.48)
                        draft=screen(bytes(output))
                        if BLOCK.search(draft) or not TYPED.search(draft):
                            return "command-unavailable",None
                        send(b"\r")
                        sent=now
                else:ready=0
            else:
                data=parse_usage(text)
                if data:
                    # A redraw can clear one line of the terminal when the
                    # usage view grows. Reuse labels only from this invocation.
                    for name,window in data.items():
                        if window['reset']:reset_labels[name]=window['reset']
                        elif name in reset_labels:window['reset']=reset_labels[name]
                    if not found:found=now
                    if now-found>1.6:return "ok",data
                if now-sent>10:break
        return ("no-quota" if sent else "not-ready"),None
    finally:
        if proc.process:
            if k.WaitForSingleObject(proc.process,0)==258:
                try:send(b"\x03")
                except OSError:pass
                if k.WaitForSingleObject(proc.process,750)==258:k.TerminateProcess(proc.process,1)
            k.CloseHandle(proc.thread)
            k.CloseHandle(proc.process)
        if info.attrs:k.DeleteProcThreadAttributeList(info.attrs)
        close(iw)
        if pc.value:k.ClosePseudoConsole(pc)
        if reader:reader.join(.4)
        for h in (ir,orr,ow):close(h)
