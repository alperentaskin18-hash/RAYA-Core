"""Bounded local OCR with word-level confidence and image-relative boxes."""
import csv
import io
import subprocess
import time
from .core import require
from .dependencies import executable
from .files import directory,filename,stamp

def validate_args(op,a):
    require(set(a)=={"file","language","rotation"} and a["language"] in ("eng","tur","tur+eng"),"Select English or Turkish OCR")
    filename(a["file"])
    require(a["file"].lower().endswith((".png",".jpg",".jpeg")) and a["rotation"] in (0,90,180,270),"Select an image and a quarter-turn rotation")

def recognize(image,language,check,rotation=0,profile=None):
    from PIL import Image,ImageOps,ImageFilter
    exe=executable("tesseract");require(exe,"Install Tesseract and its eng/tur language data")
    image=ImageOps.exif_transpose(image).rotate(rotation,expand=True)
    size=image.size
    scale=2 if image.width*image.height<=2_000_000 else 1
    mono=ImageOps.autocontrast(image.convert("L").filter(ImageFilter.MedianFilter(3)))
    if scale>1:mono=mono.resize((mono.width*scale,mono.height*scale),Image.Resampling.BICUBIC)
    buf=io.BytesIO();mono.save(buf,format="PNG")
    extra=[]
    if profile and language=="tur":
        from .storage import child
        folder=child(profile.directory,"ocr-data",directory=True)
        if child(folder,"tur.traineddata").is_file():extra=["--tessdata-dir",str(folder)]
    process=subprocess.Popen([exe,*extra,"stdin","stdout","-l",language,"--psm","6","-c","tessedit_create_tsv=1"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    try:
        payload=buf.getvalue();deadline=time.monotonic()+20
        while True:
            check();require(time.monotonic()<deadline,"OCR timed out")
            try:output,_=process.communicate(payload,timeout=.2);break
            except subprocess.TimeoutExpired:payload=None
        require(process.returncode==0,"OCR failed. Check tesseract --list-langs for "+language)
    finally:
        if process.poll() is None:process.kill();process.communicate()
    require(output.startswith(b"level\tpage_num"),"Local OCR did not produce word data")
    words=[]
    for row in csv.DictReader(io.StringIO(output.decode("utf-8","replace")),delimiter="\t",quoting=csv.QUOTE_NONE):
        if row.get("level")=="5" and row.get("text","").strip():
            words.append(dict(text=row["text"][:128],confidence=float(row["conf"]),box=[round(int(row[k])/scale) for k in ("left","top","width","height")]))
        if len(words)>=2048:break
    return dict(text=" ".join(w["text"] for w in words),words=words,language=language,oriented_size=size)

def perform(p,op,a,check,emit):
    from PIL import Image
    path=directory(p,"imports")/a["file"];stamp(path)
    with Image.open(path,formats=["PNG","JPEG"]) as image:
        require(image.width*image.height<=8_000_000,"Image exceeds pixel limit")
        return recognize(image,a["language"],check,a["rotation"],p)
