"""Skill Studio desktop controller. Tk is only touched on the GUI thread."""
import json
from queue import Empty, Queue
from threading import Event, Thread
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from tkinter.scrolledtext import ScrolledText

from . import skill_lab as lab, skill_media as media, studio, vault
from .core import Profile, require

SITE = {"title":"Atölye", "intro":"Fikirden çalışan prototipe.",
        "items":["Tasarım", "Üretim", "Test"], "theme":"deniz"}
SCENES = {"scenes":["Bir fikirle başla", "Dene, ölç ve geliştir"], "seconds":8, "size":[540,960]}

EXAMPLES = {
 "quality": ("İzinli girdi, eski ve yeni çıktı. Tam kapsam yoksa sonuç kısmi.",
             {"target":"percent","cases":[{"input":-1,"before":-1,"after":0},
              {"input":101,"before":101,"after":100}]}),
 "memory": ("Not eklemek için note alanını doldur. Boşsa yalnızca arar.",
            {"project":"RAYA-Core","branch":"main","note":"","query":""}),
 "improve": ("Önceden yetkilendirilmiş hedefler. Bir tur, süre sınırı ve mevcut çalışma kilidi.",
             {"seconds":300}),
 "map": ("Paket içindeki Python tanımları, içe aktarımlar ve olası çağrılar.", "condition"),
 "check": ("Yerel yönlendirici. Beklenen hedef yoksa [] kullan.",
           [{"task":"Video üret", "expected":["video"]},{"task":"Sıcaklık kaç?", "expected":[]}]),
 "eval": ("Eşlenmiş, önceden alınan sonuçlar. Örnek veriyi gerçek deney sonuçlarıyla değiştir.",
          [{"id":"test-1","expected":100,"without":107,"with":100}]),
 "delta": ("Önceki ve yeni vaka durumları. İki unittest raporunu da seçebilirsin.",
           {"before":{"a":"ok","b":"FAIL"},"after":{"a":"FAIL","b":"ok"}}),
 "video": ("Her sahneye bir başlık. Sessiz MP4, 30 fps. En çok 120 saniye.", SCENES),
 "voice": ("Ses süresine göre sözcük ağırlıklı sahne dağılımı. Çalıştırınca PCM WAV seç.",
           {"scenes":SCENES["scenes"],"size":[540,960]}),
 "web": ("Bağımsız HTML üretir. Tema seçenekleri deniz, bakir, gece.", SITE),
 "design": ("Üç tema üretir. Önce görebilmek için bir tema seçip HTML olarak kaydet.",
            dict(SITE,theme="gece")),
 "qa": ("Yapıştırılan veya seçilen HTML için bağlantı, başlık ve erişilebilirlik denetimi.",
        media.designs(SITE)["deniz"])
}


def run(p, key, data, cancel, report, dest=None, wav=None, browser=False):
    current = studio.epoch(p)
    def check():
        require(not cancel.is_set() and studio.epoch(p) == current, "Durduruldu")
    check()
    require(not any(vault.contains(data, v) for v in vault.values(p)), "Gizli değer")
    if key == "quality":
        return lab.quality(data)
    if key == "memory":
        result = lab.note(p, data)
        if data["project"] == "RAYA-Core" and data["branch"] == "main":
            result["verified_history_by_revision"] = p.all("lab_verified")
        return result
    if key == "improve":
        return lab.improve(p, data["seconds"], cancel, report)
    if key == "map":
        return lab.mapping(data)
    if key == "check":
        return lab.check(data)
    if key == "eval":
        if isinstance(data,dict) and "ollama" in data:
            return lab.experiment(p,data["ollama"],cancel,report)
        return lab.evaluate(data)
    if key == "delta":
        return lab.delta(data["before"], data["after"])
    if key == "qa":
        return media.audit(data, browser)
    require(key in ("web","design","video","voice"), "Geçersiz araç")
    return media.export(key, data, dest, wav, check, report)


def open_lab(app, parent):
    win = tk.Toplevel(parent)
    win.title("R.A.Y.A.  ·  Yetenek atölyesi")
    win.geometry("1000x685")
    win.minsize(720, 490)
    win.columnconfigure(1, weight=1)
    win.rowconfigure(0, weight=1)
    nav = ttk.Frame(win, padding=12)
    nav.grid(row=0, column=0, sticky="ns")
    ttk.Label(nav, text="YETENEK ATÖLYESİ", font=("Segoe UI",11,"bold")).pack(pady=8)
    menu = tk.Listbox(nav, exportselection=False, width=23, height=15,
                      bg="#102336", fg="#eefaff", selectbackground="#00766e", font=("Segoe UI",11))
    menu.pack(fill="both",expand=True)
    keys = list(lab.catalog())
    for i, key in enumerate(keys):
        menu.insert("end", f'{i+1:02}  {lab.catalog()[key]["name"]}')
    right = ttk.Frame(win,padding=(0,12,14,12))
    right.grid(row=0,column=1,sticky="nsew")
    right.columnconfigure(0, weight=1)
    right.rowconfigure(3,weight=2)
    right.rowconfigure(6,weight=3)
    title = ttk.Label(right, font=("Segoe UI",15,"bold"))
    title.grid(row=0,column=0,sticky="w")
    hint = ttk.Label(right, wraplength=560)
    hint.grid(row=1,column=0,sticky="we",pady=5)
    options = ttk.Frame(right)
    options.grid(row=2,column=0,sticky="w")
    editor = ScrolledText(right, font=("Consolas",10), width=42, height=8,wrap="word",undo=True)
    editor.grid(row=3,column=0,sticky="nsew")
    actions = ttk.Frame(right)
    actions.grid(row=4,column=0,sticky="ew",pady=6)
    status = tk.StringVar(win, "Yerel çalışma")
    ttk.Label(right,textvariable=status).grid(row=5,column=0,sticky="w")
    output = ScrolledText(right, width=42, height=10, wrap="word",
                          bg="#0c2030",fg="#dcf9f0",font=("Consolas",10))
    output.grid(row=6,column=0,sticky="nsew")
    browser = tk.BooleanVar(win, False)
    theme = tk.StringVar(win, "deniz")
    drafts, tasks = {}, Queue()
    stop = Event()
    selected = []
    directory = app.profile.directory

    def show(text):
        output.config(state="normal")
        output.delete("1.0","end")
        output.insert("1.0",text if isinstance(text,str) else json.dumps(text,indent=2,ensure_ascii=False))
        output.config(state="disabled")

    def edit(value):
        editor.delete("1.0","end")
        editor.insert("1.0", value if isinstance(value, str) else json.dumps(value,indent=2,ensure_ascii=False))

    def read_files():
        try:
            key = selected[0]
            values = {}
            for label in (("before","after") if key=="delta" else ("html",)):
                path = filedialog.askopenfilename(parent=win,title={"before":"Önceki test raporu","after":"Yeni test raporu","html":"HTML seç"}[label])
                if not path:
                    return
                with open(path, encoding="utf-8-sig") as stream:
                    values[label] = stream.read(500001)
                require(len(values[label])<=500000,"Dosya çok büyük")
            edit(values if key=="delta" else values["html"])
        except Exception as exc:
            show(str(exc))

    def select(event=None):
        if not menu.curselection():
            return
        key = keys[menu.curselection()[0]]
        if selected:
            if selected[0]==key:
                return
            drafts[selected.pop()] = editor.get("1.0","end-1c")
        selected.append(key)
        item = lab.catalog()[key]
        title.config(text=item["name"])
        hint.config(text=EXAMPLES[key][0])
        edit(drafts.get(key, EXAMPLES[key][1]))
        for child in options.winfo_children():
            child.destroy()
        if key in ("qa","delta"):
            ttk.Button(options,text="HTML aç" if key=="qa" else "İki rapor aç",command=read_files).pack(side="left")
        if key=="eval":
            def load_trial():
                edit({"ollama":[{"id":"sınır-1","skill":"quality","task":
                    "Yüzde değeri 0 ile 100 arasına sınırlanırsa 107 ne olur? Sadece JSON sayısı döndür.",
                    "expected":100}]})
            ttk.Button(options,text="Yerel A/B örneği yükle",command=load_trial).pack(side="left")
        if key=="qa":
            ttk.Checkbutton(options,text="Tarayıcıda da ölç (Playwright)",variable=browser).pack(side="left")
        if key=="improve":
            from . import evolution_view
            ttk.Button(options,text="Hedef ve yetki ayarları",command=lambda:evolution_view.panel(app,win)).pack()
        if key in ("web","design"):
            theme.set(EXAMPLES[key][1]["theme"])
            ttk.Combobox(options,values=list(media.PALETTES),state="readonly",textvariable=theme,width=12).pack(side="left")
            ttk.Label(options,text="  Seçilen tema kullanılır").pack(side="left")
        status.set("Hazır · Yerel işlem · Model çağrısı yok")
        show("Örnek girdiyi düzenleyip çalıştırın.\n"+item["repository"]+"\n"+item["revision"][:12])

    def ask():
        from tkinter.simpledialog import askstring
        task = askstring("Yerel model", "Bu yetenekle ilgili sorunuzu yazın. Yalnızca soru ve kısa kılavuz özeti kullanılır.",parent=win)
        if task:
            try:
                with app.profile.transaction():
                    prompt = lab.question(app.profile,selected[0],task)
                show(prompt)
                if messagebox.askyesno("Ollama", "Çıktı alanındaki metin yerel modele gönderilsin mi? "
                                       "Yanıt yalnız metin olarak gösterilecek.",parent=win):
                    begin(prompt)
            except Exception as exc:
                show(str(exc))

    def poll():
        try:
            while True:
                kind, value = tasks.get_nowait()
                if kind == "progress":
                    status.set(str(value))
                else:
                    menu.config(state="normal")
                    start.config(state="normal")
                    advice.config(state="normal")
                    status.set("Tamamlandı" if kind=="done" else "Tamamlanamadı")
                    show(value)
                    return
        except Empty:
            win.after(120,poll)

    def begin(prompt=None):
        key = selected[0]
        raw = editor.get("1.0","end-1c").strip()
        dest = wav = None
        use_browser = browser.get()
        try:
            if prompt is not None:
                data = None
            else:
                data = raw if key in ("qa","map") else json.loads(raw)
                if key=="eval" and isinstance(data,dict) and "ollama" in data:
                    n = len(data["ollama"])
                    require(1 <= n <= 5, "1–5 görev gerekli")
                    if not messagebox.askyesno("Yerel Ollama",
                        f"{n} görev için toplam {2*n} model çağrısı yapılsın mı? "
                        "Görevler kılavuzlu ve kılavuzsuz olarak karşılaştırılır. Beklenen cevap gönderilmez.",
                        parent=win):
                        return
                if key=="voice":
                    wav = filedialog.askopenfilename(parent=win,filetypes=[("PCM WAV","*.wav")])
                    if not wav:
                        return
                if key in ("design","web","voice","video"):
                    ext = ".html" if key in ("design","web") else ".mp4"
                    if ext==".html":
                        data["theme"] = theme.get()
                    dest = filedialog.asksaveasfilename(parent=win,defaultextension=ext,filetypes=[(ext,"*"+ext)])
                    if not dest:
                        return
                if key=="improve" and not messagebox.askyesno("Onay",
                    "Mevcut yetki ve hedeflerle yerel geliştirme turu başlatılsın mı? Model ve cihaz kaynakları kullanılabilir.", parent=win):
                    return
                if key=="memory" and data.get("note") and not messagebox.askyesno("Onay","Not yerel profile kaydedilsin mi?",parent=win):
                    return
        except Exception as exc:
            show(str(exc))
            return

        def work():
            try:
                p = Profile(directory)
                try:
                    if prompt is not None:
                        result = lab.consult(p,prompt,stop)
                    else:
                        result = run(p,key,data,stop,lambda s:tasks.put(("progress",s)),dest,wav,use_browser)
                finally:
                    p.db.close()
                tasks.put(("done",result))
            except ImportError as exc:
                tasks.put(("error",f"Eksik bileşen: {exc}. Video için studio, tarayıcı için webqa kurulumu gerekir."))
            except Exception as exc:
                tasks.put(("error",f"{type(exc).__name__} · {exc}"))

        menu.config(state="disabled")
        start.config(state="disabled")
        advice.config(state="disabled")
        stop.clear()
        status.set("Çalışıyor…")
        Thread(target=work, daemon=True).start()
        win.after(120,poll)

    start = ttk.Button(actions,text="Çalıştır",command=begin)
    start.pack(side="left")
    ttk.Button(actions,text="Durdur",command=stop.set).pack(side="left",padx=4)
    ttk.Button(actions,text="Örneği yükle",command=lambda:edit(EXAMPLES[selected[0]][1])).pack(side="left")
    advice = ttk.Button(actions,text="Modelden görüş al",command=ask)
    advice.pack(side="right")
    ttk.Button(nav,text="Kaynak ve lisans",command=lambda:show(lab.guide(selected[0]))).pack(fill="x",pady=6)
    menu.bind("<<ListboxSelect>>",select)
    menu.selection_set(0)
    select()
    win.protocol("WM_DELETE_WINDOW",lambda:(stop.set(),win.destroy()))
    return win
