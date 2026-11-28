"""Local-only discovery of system tools and optional modules."""
import importlib.metadata
import os
from pathlib import Path
import shutil
import subprocess

TOOLS={"ffmpeg":("FFmpeg","-version"),"ffprobe":("FFmpeg","-version"),"tesseract":("Tesseract-OCR","--version")}

def executable(name):
    family,_=TOOLS[name]
    found=shutil.which(name)
    if found:return found
    if os.name=="nt":
        for base in (os.environ.get("ProgramFiles"),os.environ.get("LOCALAPPDATA")):
            if not base:continue
            for prefix in (Path(base)/family,Path(base)/"Programs"/family):
                for directory in (prefix,prefix/"bin"):
                    candidate=directory/(name+".exe")
                    if candidate.is_file():return str(candidate)
    else:
        for base in ("/usr/bin","/usr/local/bin","/opt/homebrew/bin"):
            if (Path(base)/name).is_file():return str(Path(base)/name)
    return None

def report():
    result={}
    for name,(_,flag) in TOOLS.items():
        path=executable(name)
        if not path:
            result[name]={"available":False};continue
        try:
            output=subprocess.check_output([path,flag],timeout=4,stderr=subprocess.STDOUT)
            result[name]={"available":True,"version":output.decode(errors="replace").splitlines()[0][:150],"path":path}
            if name=="tesseract":
                result[name]["languages"]=subprocess.check_output([path,"--list-langs"],timeout=4).decode(errors="replace").splitlines()[1:]
        except (OSError,subprocess.SubprocessError,IndexError):
            result[name]={"available":False,"path":path,"error":"Version probe failed"}
    for name in ("opencv-python-headless","sounddevice","vosk","pocketsphinx","mediapipe"):
        try:result[name]={"version":importlib.metadata.version(name)}
        except importlib.metadata.PackageNotFoundError:result[name]={"available":False}
    return result
