"""Explicit bilingual grammars. Unmatched input is never converted into a demo."""
import datetime as dt
import re
from uuid import uuid4
from . import studio

def interpret(p,text,now=None):
    raw=text.strip()
    lower=raw.lower().replace("i\u0307","i")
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
