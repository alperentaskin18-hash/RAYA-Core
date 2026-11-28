"""Reviewed file transfers between the profile and explicit user document locations."""
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
from .core import require
from .storage import child

EXTENSIONS = {".txt", ".png", ".jpg", ".jpeg", ".wav", ".mp4", ".gif", ".csv"}
LIMIT = 128 * 1024 * 1024
LOCATIONS = {"desktop":"Desktop", "documents":"Documents", "downloads":"Downloads"}

def filename(name):
    require(isinstance(name,str) and re.fullmatch(r"[\w -]{1,80}\.[a-zA-Z0-9]{1,5}",name) and Path(name).suffix.lower() in EXTENSIONS,"Choose a supported document, image, video or PCM file")
    return name

def directory(p,location):
    if location in ("imports","exports"):
        path = child(p.directory,location,directory=True)
        path.mkdir(mode=0o700,exist_ok=True)
    else:
        require(location in LOCATIONS,"Select Desktop, Documents or Downloads")
        path = Path.home() / LOCATIONS[location]
        require(path.is_dir(),"Selected system folder is unavailable")
    for part in (path,*path.parents):
        info=part.lstat()
        require(not stat.S_ISLNK(info.st_mode) and not getattr(info,"st_file_attributes",0)&stat.FILE_ATTRIBUTE_REPARSE_POINT,"Linked or redirected location is unavailable")
    return path

def stamp(path):
    info=path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink==1 and info.st_size<=LIMIT and not getattr(info,"st_file_attributes",0)&stat.FILE_ATTRIBUTE_REPARSE_POINT,"Unsupported, linked or oversized file")
    return [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns]

def validate_args(op,a):
    require(set(a)=={"location","source","name","version"} and a["location"] in LOCATIONS,"Invalid transfer")
    filename(a["source"]);filename(a["name"])
    require(Path(a["name"]).suffix.lower()==Path(a["source"]).suffix.lower(),"Keep the original file format")
    require(isinstance(a["version"],list) and len(a["version"])==4 and all(type(x) is int for x in a["version"]),"Missing source identity")

def proposal(p,op,location,name,target=None):
    from .studio import plan
    src=directory(p,location if op=="file-import" else "exports")/filename(name)
    return plan(p,op,dict(location=location,source=name,name=target or name,version=stamp(src)))

def perform(p,op,a,check,emit):
    importing=op=="file-import"
    src=directory(p,a["location"] if importing else "exports")/a["source"]
    folder=directory(p,"imports" if importing else a["location"])
    target=folder/a["name"]
    require(not os.path.lexists(target),"Destination occupied. Choose a new name.")
    require(stamp(src)==a["version"],"Source changed; review again")
    require(shutil.disk_usage(folder).free>a["version"][2]+1024*1024,"Insufficient disk space")
    h=hashlib.sha256()
    with tempfile.NamedTemporaryFile(dir=folder,delete=False) as tmp:
        draft=Path(tmp.name)
        try:
            with src.open("rb") as f:
                info=os.fstat(f.fileno())
                require([info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns]==a["version"],"Source changed")
                remaining=info.st_size
                while remaining:
                    check()
                    chunk=f.read(min(remaining,131072));require(chunk,"Source truncated")
                    tmp.write(chunk);h.update(chunk);remaining-=len(chunk)
                require(not f.read(1) and stamp(src)==a["version"],"Source changed")
            tmp.flush();os.fsync(tmp.fileno());tmp.close()
            check();os.link(draft,target)
        finally:
            tmp.close();draft.unlink(missing_ok=True)
    receipt=dict(name=target.name,location="imports" if importing else a["location"],sha256=h.hexdigest(),bytes=a["version"][2])
    with p.transaction():
        p.put("file_history",receipt["location"]+"/"+target.name,receipt)
    return receipt

def recent(p,query=""):
    rows=[]
    for root in ("exports","imports"):
        folder=directory(p,root)
        for item in folder.iterdir():
            if len(rows)>=1024:break
            if item.suffix.lower() not in EXTENSIONS or query.casefold() not in item.name.casefold():continue
            try:identity=stamp(item);filename(item.name)
            except (ValueError,OSError):continue
            rows.append(dict(location=root,name=item.name,bytes=identity[2],modified_ns=identity[3]))
    return sorted(rows,key=lambda r:r["modified_ns"],reverse=True)[:100]

def publish(p,name,data,check):
    folder=directory(p,"exports");target=folder/filename(name)
    require(len(data)<=LIMIT and shutil.disk_usage(folder).free>len(data)+1024**2,"Insufficient storage")
    with tempfile.NamedTemporaryFile(dir=folder,delete=False) as f:
        tmp=Path(f.name)
        try:
            f.write(data);f.flush();os.fsync(f.fileno());f.close()
            check();os.link(tmp,target)
        finally:f.close();tmp.unlink(missing_ok=True)
    return dict(file=name,sha256=hashlib.sha256(data).hexdigest(),bytes=len(data))

def import_text(p,name,expected):
    path=directory(p,"imports")/filename(name)
    require(name.endswith(".txt") and stamp(path)[2]<=65536,"Choose a UTF-8 text file of at most 64 KiB")
    raw=path.read_bytes()
    require(hashlib.sha256(raw).hexdigest()==expected,"Attachment changed")
    return raw.decode("utf-8")

def imported_digest(p,name):
    path=directory(p,"imports")/filename(name)
    require(stamp(path)[2]<=65536,"Select a small text attachment")
    return hashlib.sha256(path.read_bytes()).hexdigest()
