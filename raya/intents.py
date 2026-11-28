"""Explicit bilingual grammars. Unmatched input is never converted into a demo."""
import datetime as dt
import re
from uuid import uuid4
from . import studio
from .core import require

def interpret(p,text,now=None):
    raw=text.strip()
    lower=raw.lower().replace("i\u0307","i")
    if any(w in lower for w in ("video","film","animation","animasyon")):
        from .film import parse
        cfg=parse(raw)
        if cfg:return studio.plan(p,"project-save",cfg)
        if lower.startswith(("create ","oluştur ","make ")) or "oluştur" in lower:
            return {"clarification":"Çevrimdışı konular: uzay / çöp adam, gelgit / dikey, fırtına / sinematik. Konuyu ve süreyi seçin."}
    if lower.startswith(("render project ","projeyi üret ")):
        project=p.get("film_projects",raw.split()[-1])
        if not project:return {"clarification":"Kayıtlı proje adı gerekli"}
        return studio.plan(p,"project-render",project)
    if lower.startswith(("belgeyi analiz et","analyze this document","anı içe aktar","import memories")):
        from . import files
        op="memory-import" if lower.startswith(("anı içe","import memories")) else "analyze-document"
        name=raw.partition(":")[2].strip() if ":" in raw else ""
        if not name:
            docs=[r["name"] for r in files.recent(p) if r["location"]=="imports" and r["name"].endswith(".txt")]
            if len(docs)!=1:return {"clarification":"İçe aktarılan metni seçin: belgeyi analiz et: dosya.txt","files":docs}
            name=docs[0]
        return studio.plan(p,op,dict(file=name,sha256=files.imported_digest(p,name),name="analysis-"+uuid4().hex[:8]))
    if lower.startswith(("çıktıları göster","recent outputs")):
        from .files import recent
        return recent(p,raw.partition(":")[2].strip())
    if lower in ("son çıktıyı masaüstüne kaydet","save last output to my desktop"):
        from .files import recent,proposal
        row=next((r for r in recent(p) if r["location"]=="exports"),None)
        require(row,"No profile output to transfer")
        return proposal(p,"file-copy","desktop",row["name"])
    from . import context
    for prefix,fn in (("hafıza ara",context.search),("search memory",context.search),("sohbet ara",context.history),("model ara",context.catalogue)):
        if lower==prefix or lower.startswith(prefix+" "):return fn(p,raw[len(prefix):].strip())
    if lower.startswith(("ekip adım ","team step ")):
        from .teams import propose
        parts=raw.split();require(len(parts)==4,"Ekip ve adım adını girin")
        return propose(p,parts[2],parts[3])
    if lower.startswith(("ekip durumu ","team status ")):
        from .teams import status
        return status(p,raw.split()[-1])
    if lower.startswith("yedek incele "):
        from .maintenance import preview
        return preview(p,raw.split()[-1])
    if lower.startswith("yetenek ara "):
        term=lower[12:];return {k:v for k,v in p.all("skill_cards").items() if term in str(v).lower()}
    if lower in ("işlem geçmişi","operation history"):return context.outcomes(p)
    if lower in ("öğrenilenler","saved approaches"):return p.all("experience")
    if lower.startswith(("hatırla:","remember:")):
        fact=raw.split(":",1)[1].strip()
        return studio.plan(p,"memory-save",dict(name="fact-"+uuid4().hex[:8],text=fact,category="fact",days=0))
    if lower.startswith(("sohbet aç ","open conversation ")):
        return studio.plan(p,"conversation-select",dict(name=raw.split()[-1]))
    if lower.startswith(("uzman ","specialist ")):
        role,sep,ask=raw.split(maxsplit=1)[1].partition(":")
        if not sep:return {"clarification":"Uzman ve soru belirtin","roles":context.ROLES}
        return context.prepare(p,ask.strip(),role=role.strip())
    chart=re.fullmatch(r"(?:grafik(?: oluştur| çiz)?|(?:create (?:a )?)?chart(?: from these numbers)?)\s*[: ]\s*([-+\d.,;\s]+)",lower)
    if chart:
        values=[float(n) for n in re.split(r"[,;\s]+",chart[1].strip()) if n]
        return studio.plan(p,"workspace",dict(name="chart-"+uuid4().hex[:8],components=[dict(kind="chart",label="Grafik",value=values)]))
    reminder=re.fullmatch(r"(?:remind me tomorrow at|yarın saat)\s+(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm)?(?:\s+hatırlat)?(?:\s*[:,-]\s*(.+))?[.!]?",lower)
    if reminder:
        hour=int(reminder[1]);minute=int(reminder[2] or 0)
        if reminder[3]:
            if not 1<=hour<=12:raise ValueError("Saat 1–12 arasında olmalı")
            hour=hour%12+(12 if reminder[3]=="pm" else 0)
        if hour>23 or minute>59:raise ValueError("Geçerli bir saat seçin")
        date=((now or dt.datetime.now()).date()+dt.timedelta(days=1))
        at=dt.datetime.combine(date,dt.time(hour,minute))
        return studio.plan(p,"schedule",dict(studio.example("schedule"),name="reminder-"+uuid4().hex[:8],at=int(at.timestamp()),message=reminder[4] or "Hatırlatma"))
    capture=re.fullmatch(r"(?:kamerayı analiz et|analyze camera)(?: (\d+))?",lower)
    if capture:return studio.plan(p,"camera",dict(studio.example("camera"),device=int(capture[1] or 0)))
    ocr=re.fullmatch(r"(?:resmi oku|read image) (.+) (tur|eng)",raw,re.I)
    if ocr:return studio.plan(p,"document-ocr",dict(file=ocr[1],language=ocr[2].lower(),rotation=0))
    if lower in ("kameraları listele","list cameras","kameraları göster"):return studio.plan(p,"camera-devices",studio.example("camera-devices"))
    if lower in ("list windows","pencereleri listele","ekranları listele"):return studio.plan(p,"displays",{})
    if lower in ("seçili pencereyi oku","read the text inside the selected window"):
        return {"clarification":"Önce pencereyi ve sınırlarını seçin. Masaüstü aracında OCR alanını inceleyin.","operation":"ocr"}
    if lower.startswith(("/studio ","/stüdyo ")):
        import json
        parts=raw.split(maxsplit=2)
        if len(parts)==2:return {"operation":parts[1],"template":studio.example(parts[1])} if parts[1] in studio.CATALOG else {"clarification":"Bilinmeyen işlem"}
        return studio.plan(p,parts[1],json.loads(parts[2]))
    return None
