"""Quiet project observer. Independent of the quota task and all provider logins.

Only a pet slot, public name, timestamp and event type may cross SSH.
"""
import argparse
from datetime import date, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import time

import activity
import project_git
import project_sources

HOME = Path.home()
LOCAL = Path(os.environ.get("LOCALAPPDATA", HOME/".local/share"))
BASE = LOCAL/"UsagePulse"
DIR = BASE/"project-events"
SLOTS = ("claude1","claude2","gpt","x","gemini")
WINDOW = 900
SKIP = {"node_modules","bin","obj","dist","build","out","outputs","target","vendor",
        "logs","temp","tmp","__pycache__","work","cache","downloads","appdata",
        "windows","program files","programdata","quota-1","quota-2","usagepulse"}
SOURCES = {".py",".ps1",".ino",".h",".cs",".ts",".tsx",".js",".jsx",".c",".cpp",".swift",
           ".rs",".lua",".luau",".mjs",".go",".kt",".java",".csproj",".vue",".html",".css"}
MARKERS = (".git","README.md","package.json","pyproject.toml","Cargo.toml","platformio.ini",
           "go.mod","Package.swift","CMakeLists.txt","src","firmware")


def key(path):
    return hashlib.sha256(os.fsencode(os.path.normcase(str(path)))).hexdigest()[:32]


def safe_folder(path):
    if not path.is_absolute() or str(path).startswith(("//", "\\\\")) or ".." in path.parts:
        return False
    if os.name == "nt":
        import ctypes
        # Avoid removable drives, UNC and mapped network shares.
        if ctypes.windll.kernel32.GetDriveTypeW(str(path.anchor)) != 3:
            return False
    if path in (HOME, HOME/"Documents", HOME/"Desktop", HOME/"Documents/Codex", Path(path.anchor)):
        return False
    if any(p.startswith(".") or p.casefold() in SKIP for p in path.parts[1:]):
        return False
    try:
        return path.resolve(strict=True)==path and path.is_dir()
    except (OSError, RuntimeError, ValueError):
        return False


def display_name(root, aliases):
    """Never display dated chat slugs, generic folders, credentials or arbitrary paths."""
    if key(root) in aliases:
        return activity.alias(aliases[key(root)]) if aliases[key(root)] else None
    label = root.name
    if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._+&-]{0,47}", label)
            or label.casefold() in SKIP | {"src","home","user","users","documents","desktop",
                                          "codex","chatgpt","claude","claude-second","projects","repos","code"}
            or re.search(r"(?i)secret|private|token|passw|medical|credential|confidential|"
                         r"^\d{4}-\d{2}-\d{2}|[0-9a-f]{10}|\d{8}|[a-zA-Z0-9]{30}",label)
            or root.parent.parent==HOME/"Documents/Codex"):
        return None
    label = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", label.replace("_"," ")).strip()
    return activity.alias(re.sub(r" +"," ",label)[:24].rstrip())


def named_root(path):
    if not safe_folder(path):
        return None
    root = project_git.find_root(path)
    if root:
        return root if safe_folder(root) else None
    for candidate in (path,*list(path.parents)[:3]):
        if candidate in (HOME, HOME/"Documents", HOME/"Desktop",Path(path.anchor)):
            break
        if any((candidate/marker).exists() for marker in MARKERS[1:]):
            return candidate
    return path


def code_time(root):
    # Codex Work Mode can have a generated chat folder instead of a linked
    # catalog project. Only look at code mtimes inside a named source tree.
    todo = [(root,0)]
    budget = 800
    latest = 0
    while todo and budget:
        path, depth = todo.pop()
        try:
            with os.scandir(path) as entries:
                for e in entries:
                    budget -= 1
                    if budget <= 0:
                        break
                    if e.name.startswith(".") or e.name.casefold() in SKIP:
                        continue
                    info = e.stat(follow_symlinks=False)
                    if getattr(info,"st_file_attributes",0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                        continue
                    if stat.S_ISDIR(info.st_mode) and depth < 4:
                        todo.append((Path(e.path),depth+1))
                    elif stat.S_ISREG(info.st_mode) and Path(e.name).suffix.lower() in SOURCES:
                        latest = max(latest,int(info.st_mtime))
        except OSError:
            continue
    return latest


def work_mode(home, now):
    for days in range(3):
        base = home/"Documents/Codex"/str(date.fromtimestamp(now)-timedelta(days=days))
        if not safe_folder(base):
            continue
        try:
            dirs = sorted((x for x in base.iterdir() if safe_folder(x)),
                          key=lambda x:x.stat().st_mtime, reverse=True)[:16]
        except OSError:
            continue
        for folder in dirs:
            try:
                for root in list(folder.iterdir())[:32]:
                    if not safe_folder(root) or not any((root/p).exists() for p in MARKERS):
                        continue
                    stamp = code_time(root)
                    if 0 <= now-stamp <= 86400:
                        yield "gpt",root,stamp,"work-mode"
            except OSError:
                continue


def load(path, default):
    try:
        if path.is_symlink() or path.stat().st_size>2_000_000:
            return default
        result = json.loads(path.read_text(encoding="utf-8-sig"))
        return result if type(result) is type(default) else default
    except (OSError,ValueError):
        return default


def save(path, data):
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    f, tmp = tempfile.mkstemp(dir=path.parent, prefix=".saving-")
    try:
        with os.fdopen(f,"w",encoding="ascii") as stream:
            json.dump(data,stream,ensure_ascii=True,separators=(",",":"))
        os.replace(tmp,path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def note(slot, path, at):
    # A brief, local-only handoff. No incoming hook payloads are stored.
    if slot not in SLOTS or not isinstance(path,str) or len(path)>1024:
        return
    cwd = project_sources._workspace(path)
    if cwd is None or cwd==HOME or cwd==HOME/"Documents":
        return
    save(DIR/(slot+".json"),{"cwd":str(cwd),"at":at})


def verified_profile(slot):
    from claude_poll import identity, matches_display, DISPLAY_SLOT
    try:
        cli = next(k for k,v in DISPLAY_SLOT.items() if v==slot)
        return (BASE/"account-pins.json").is_file() and matches_display(slot,identity(cli))
    except Exception:
        return False


def candidates(now):
    for slot in SLOTS:
        item = load(DIR/(slot+".json"),{})
        path = project_sources._workspace(item.get("cwd"))
        stamp = item.get("at")
        if path and type(stamp) is int and 0<=now-stamp<=86400:
            yield slot,path,stamp,"response"
    profiles = {}
    for slot,path,at,source in project_sources.collect(HOME,LOCAL,now):
        if now-at>86400:
            continue
        if source=="claude-cli":
            if slot not in profiles:
                profiles[slot]=verified_profile(slot)
            if not profiles[slot]:
                continue
        yield slot,path,at,source
    yield from work_mode(HOME,now)


def record(state,slot,kind,name,stamp,rid,default_name):
    channel = slot+("-ship" if kind=="shipped" else "-work")
    if stamp<=state["watermark"].get(channel,0):
        return
    state["watermark"][channel]=stamp
    state["pending"][channel]={"slot":slot,"kind":kind,"project":name,"at":stamp}
    state["pending_ids"][channel]={"id":rid,"default":default_name}


def poll(state, rows, aliases, now):
    """Advance the two event clocks independently. Never share a project by default."""
    for field in ("watermark","pending","repos","pending_ids"):
        state.setdefault(field,{})
    groups = {}
    for slot,path,stamp,source in rows:
        if slot not in SLOTS or type(stamp) is not int or not 0<=now-stamp<=86400:
            continue
        try:
            root = named_root(path)
            if not root:
                continue
            if slot == "gemini" and (root.name.casefold() in {
                    "antigravity", "gemini", "scratch", "playground", "workspace", "workspaces"}
                    or not any(project_sources._kind(root/m) in (stat.S_IFDIR, stat.S_IFREG)
                               for m in MARKERS)):
                # A chat launched in a generic folder is not a named code project.
                continue
            name = display_name(root,aliases)
            if not name:
                continue
            group = groups.setdefault(root,{"name":name,"activity":[]})
            group["activity"].append((slot,stamp,source))
        except (ValueError,TypeError,OSError,RuntimeError):
            continue
    active = {}
    for root, group in groups.items():
        name = group["name"]
        rid = key(root)
        default_name = display_name(root,{})
        repo = state["repos"].get(rid,{})
        previous = repo.get("owners",{})
        owners = dict(previous)
        rows = group["activity"]
        # A named Codex folder may also be opened by another coding client.
        # Direct session events always outrank inferred file changes.
        for slot,stamp,source in sorted(rows,key=lambda row:row[1]):
            if source=="work-mode" and (any(k!="gpt" and abs(t-stamp)<=WINDOW for k,t,_ in rows)
                    or any(k!="gpt" and abs(t-stamp)<=WINDOW for k,t in owners.items())):
                continue
            record(state,slot,"coding",name,stamp,rid,default_name)
            owners[slot]=max(owners.get(slot,0),stamp)
        if not owners or now-max(owners.values())>WINDOW+120:
            continue
        cursor, events = project_git.observe(root,repo.get("cursor"),now,
                                              first_since=state.get("last_poll"))
        for at,kind in events:
            # Use the activity known at the previous poll as well as this
            # one. A second consumer in the same window makes attribution unsafe.
            involved = {k for k,t in owners.items() if -90<=at-t<=WINDOW}
            involved |= {k for k,t in previous.items() if 0<=at-t<=WINDOW}
            if len(involved)==1:
                record(state,involved.pop(),"shipped",name,at,rid,default_name)
        active[rid]={"cursor":cursor,"owners":owners}
    state["repos"]=active
    state["last_poll"]=now
    return state


def recheck_pending(state, aliases):
    # Old queued events without provenance cannot safely be rechecked.
    pending = state["pending"]
    ids = state["pending_ids"]
    for channel, payload in list(pending.items()):
        meta = ids.get(channel)
        try:
            rid = meta["id"]
            if not isinstance(rid,str) or not re.fullmatch(r"[0-9a-f]{32}",rid):
                raise ValueError("invalid project id")
            name = aliases.get(rid,meta.get("default"))
            if not name:
                raise ValueError("suppressed project")
            payload["project"] = activity.alias(name)
        except (ValueError,TypeError,KeyError,AttributeError):
            pending.pop(channel,None)
            ids.pop(channel,None)
    for channel in list(ids):
        if channel not in pending:
            del ids[channel]


def send(event):
    # Rebuild an allowlisted envelope before crossing SSH. Private cursor
    # data and workspace paths never go over the network.
    slot,kind,project,at=activity.event(event,int(time.time()))
    if slot not in SLOTS:
        raise ValueError("unexpected slot")
    data=json.dumps(dict(slot=slot,kind=kind,project=project,at=at)).encode("ascii")
    exe=str(Path(os.environ["SystemRoot"])/"System32/OpenSSH/ssh.exe") if os.name=="nt" else "ssh"
    reply=subprocess.run([exe,"-T","-o","BatchMode=yes","-o","StrictHostKeyChecking=yes",
                          "-o","ConnectTimeout=6","usage-pulse-hub","python3 -B ~/usage-pulse/hub/activity.py --stdin"],
                         input=data,capture_output=True,timeout=14,
                         creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    return reply.returncode==0 and b"Activity recorded" in reply.stdout


def tick(dry_run=False):
    now=int(time.time())
    statefile=DIR/"cursor.json"
    aliases=load(DIR/"names.json",{})
    rows=list(candidates(now))
    state=poll(load(statefile,{}),rows,aliases,now)
    recheck_pending(state,aliases)
    if dry_run:
        return {"sources":sorted(set(row[3] for row in rows)), "repos":len(state["repos"]),
                "would_send":list(state["pending"])}
    save(statefile,state)
    for channel,payload in list(state["pending"].items()):
        # Refresh the aliases immediately before each outbound event.
        recheck_pending(state,load(DIR/"names.json",{}))
        if channel not in state["pending"]:
            save(statefile,state)
            continue
        try:
            if not send(payload):
                break
        except (OSError,ValueError,subprocess.SubprocessError):
            break
        del state["pending"][channel]
        state["pending_ids"].pop(channel,None)
        save(statefile,state)
    info={"checked":now,"queued":len(state["pending"]),"seen":state["watermark"],
          "observed":len(state["repos"])}
    save(DIR/"status.json",info)
    return info


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    args=parser.parse_args()
    result=tick(args.dry_run)
    if sys.stdout:
        print(json.dumps(result))
    raise SystemExit(1 if result.get("queued") else 0)
