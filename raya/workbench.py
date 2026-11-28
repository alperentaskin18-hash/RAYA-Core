"""Embedded capability forms on the existing workflow canvas."""
import json
import tkinter as tk
from tkinter import ttk,filedialog
from pathlib import Path
from . import studio
from .studio_hud import review,advanced_studio,show_workspace

LABELS={"workspace":"Çalışma alanı","displays":"Pencereler","screen":"Ekran görüntüsü","input":"Masaüstü girdisi","ocr":"Ekrandan oku","camera-devices":"Kamera seçimi","camera":"Kamera analizi","gesture":"El hareketleri","agents":"Uzmanlar","schedule":"Hatırlatıcı","flow-create":"İş akışı","stickman":"Karakter filmi","shorts":"Kısa film","cinema":"Sinematik film","file-copy":"Dosyayı aktar","file-import":"Dosya ekle"}
FIELDS={"name":"Ad","seconds":"Süre (s)","fps":"Kare/sn","format":"Biçim","device":"Aygıt numarası","message":"Bildirim metni","text":"Metin","budget":"Karakter bütçesi","at":"Başlangıç (Unix)","scene":"Sahne","title":"Başlık","caption":"Altyazı","components":"Bileşenler","analysis":"Analizler","kind":"Tür","interval":"Tekrar (s)","threshold":"Eşik","monitor":"Monitör","steps":"Adımlar","scope":"İzinler"}

def transfer(app,importing):
    from . import files
    folders={Path.home()/dirname:key for key,dirname in files.LOCATIONS.items()}
    if importing:
        selected=filedialog.askopenfilename(parent=app.root)
        if not selected:return
        path=Path(selected);where=folders.get(path.parent)
        name=target=path.name
    else:
        selected=filedialog.askopenfilename(parent=app.root,initialdir=files.directory(app.profile,"exports"))
        if not selected:return
        path=Path(selected)
        if path.parent!=files.directory(app.profile,"exports"):return app.toast("Profil çıktısı seçin")
        dest=filedialog.asksaveasfilename(parent=app.root,initialfile=path.name)
        if not dest:return
        where=folders.get(Path(dest).parent);name=path.name;target=Path(dest).name
    try:
        with app.profile.transaction():
            req=files.proposal(app.profile,"file-import" if importing else "file-copy",where,name,target)
        app.operator.track(req);app.operator.inspect(req["id"])
    except (ValueError,OSError) as e:app.operator.error(e)

def open_panel(app,initial):
    app.navigate("İş Akışı")
    old=app.canvas.children.get("workspace")
    if old:old.destroy()
    panel=ttk.Frame(app.canvas,name="workspace",padding=8)
    app.place_workspace()
    nav=ttk.Frame(panel);nav.pack(side="left",fill="y",padx=(0,10))
    ttk.Label(nav,text="Üretim stüdyosu").pack(anchor="w")
    listing=tk.Listbox(nav,exportselection=False,width=25,height=12)
    listing.pack(fill="both",expand=True)
    choices=["project-save",*[op for op in studio.CATALOG if op!="project-save"]]
    for op in choices:listing.insert("end",LABELS.get(op,op))
    body=ttk.Frame(panel);body.pack(fill="both",expand=True)
    def draw(op):
        for widget in body.winfo_children():widget.destroy()
        ttk.Label(body,text=LABELS.get(op,op),font=("Segoe UI",14,"bold")).pack(anchor="w")
        ttk.Label(body,text="İzinler · "+", ".join(studio.CATALOG[op][1])).pack(anchor="w")
        if op in ("project-save","project-render"):
            from . import editing,film
            source=ttk.Frame(body);source.pack(fill="x")
            stored=app.profile.all("film_projects")
            names={"Uzay · çöp adam":"space","Gelgit · kısa film":"tides","Fırtına · sinema":"storm"}
            pick=ttk.Combobox(source,values=[*names,*stored],state="readonly");pick.current(0);pick.pack(side="left")
            main=ttk.Frame(body);main.pack(fill="both",expand=True)
            def load(*_):
                for child in main.winfo_children():child.destroy()
                key=pick.get();editing.timeline(app,main,film.template(names[key]) if key in names else stored[key])
            pick.bind("<<ComboboxSelected>>",load);load();return
        if op in ("file-import","file-copy"):
            ttk.Button(body,text="Dosya seç ve incele",command=lambda:transfer(app,op=="file-import")).pack();return
        defaults=studio.example(op);inputs={}
        actions=ttk.Frame(body);actions.pack(side="bottom",fill="x")
        canvas=tk.Canvas(body,highlightthickness=0);bar=ttk.Scrollbar(body,command=canvas.yview)
        bar.pack(side="right",fill="y");canvas.pack(fill="both",expand=True)
        canvas.configure(yscrollcommand=bar.set);form=ttk.Frame(canvas)
        slot=canvas.create_window(0,0,anchor="nw",window=form)
        canvas.bind("<Configure>",lambda e:canvas.itemconfigure(slot,width=e.width))
        form.bind("<Configure>",lambda e:canvas.configure(scrollregion=canvas.bbox("all")))
        for k,v in defaults.items():
            line=ttk.Frame(form);line.pack(fill="x",pady=2)
            ttk.Label(line,text=FIELDS.get(k,k),width=18).pack(side="left")
            if isinstance(v,bool):
                var=tk.BooleanVar(line,value=v);widget=ttk.Checkbutton(line,variable=var)
            else:
                var=tk.StringVar(line,value=v if isinstance(v,str) else json.dumps(v,ensure_ascii=False))
                widget=ttk.Entry(line,textvariable=var)
            widget.pack(fill="x",expand=True);inputs[k]=var
        def arguments():
            return {k:(inputs[k].get() if isinstance(v,(bool,str)) else json.loads(inputs[k].get())) for k,v in defaults.items()}
        def submit():
            try:review(app,op,arguments())
            except ValueError as e:app.operator.error(e)
        ttk.Button(actions,text="İncele",command=submit).pack(side="left")
        if op=="workspace":
            def saved():
                rows=app.profile.all("workspaces");app.operator.choose("Çalışma alanları",[(k,k) for k in rows],lambda k:show_workspace(app,rows[k]))
            ttk.Button(actions,text="Kayıtlı alanlar",command=saved).pack(side="left")
        ttk.Button(actions,text="İptal",command=app.operator.cancel_active).pack(side="right")
    listing.bind("<<ListboxSelect>>",lambda e:draw(choices[listing.curselection()[0]]) if listing.curselection() else None)
    ttk.Button(nav,text="Konuşmalar",command=lambda:conversation(app)).pack(fill="x")
    ttk.Button(nav,text="Geçmiş",command=lambda:app.operator.show(app.data["requests"])).pack(fill="x")
    ttk.Button(nav,text="Gelişmiş JSON",command=lambda:advanced_studio(app)).pack(fill="x")
    ttk.Button(nav,text="Kapat",command=panel.destroy).pack(fill="x")
    listing.selection_set(choices.index(initial));listing.see(choices.index(initial));draw(initial)

def notification_center(app):
    from .reactor.services import visible
    w=app.root.children.get("notifications")
    if w:w.lift();return
    w=tk.Toplevel(app.root,name="notifications");w.title("Bildirim merkezi")
    group=tk.StringVar(w,value="tümü")
    filt=ttk.Combobox(w,textvariable=group,values=("tümü","okunmamış","reminder","deadline","ram","task-verified"),state="readonly");filt.pack(fill="x")
    box=tk.Listbox(w,width=72,height=14);box.pack(fill="both",expand=True);keys=[]
    def refresh(*_):
        keys.clear();box.delete(0,"end")
        rows=app.profile.all("notifications")
        for key,item in sorted(rows.items(),key=lambda pair:-pair[1]["time"]):
            cat=item.get("category","reminder")
            if group.get()=="okunmamış" and item.get("read") or group.get() not in ("tümü","okunmamış",cat):continue
            keys.append(key);box.insert("end",("   " if item.get("read") else "• ")+cat+"   "+str(visible(app.profile,item["message"])))
        w.title("Bildirim merkezi · "+str(sum(not r.get("read") for r in rows.values()))+" okunmamış")
    def mark():
        if box.curselection():
            key=keys[box.curselection()[0]]
            review(app,"notification-state",dict(name=key,read=not app.profile.get("notifications",key).get("read")))
    filt.bind("<<ComboboxSelected>>",refresh);refresh()
    ttk.Button(w,text="Okundu durumunu değiştir",command=mark).pack(side="left")
    ttk.Button(w,text="Yenile",command=refresh).pack(side="left")

def conversation(app):
    from . import context
    from .reactor.services import visible
    w=app.root.children.get("conversations")
    if w:w.lift();return
    w=tk.Toplevel(app.root,name="conversations");w.title("Konuşmalar")
    name=tk.StringVar(w,value=app.profile.get("chat_settings","active","general"));query=tk.StringVar(w)
    row=ttk.Frame(w);row.pack(fill="x")
    pick=ttk.Combobox(row,textvariable=name,values=list(app.profile.all("threads")));pick.pack(side="left")
    ttk.Button(row,text="Oturumu seç",command=lambda:review(app,"conversation-select",{"name":name.get()})).pack(side="left")
    ttk.Entry(row,textvariable=query).pack(side="left")
    transcript=tk.Text(w,width=80,height=18,wrap="word");transcript.pack(fill="both",expand=True)
    def refresh(*_):
        turns=context.history(app.profile,query.get()).get(name.get(),[])
        transcript.configure(state="normal");transcript.delete("1.0","end")
        for t in turns:transcript.insert("end",str(visible(app.profile,t["user"]))+"\n"+str(visible(app.profile,t["assistant"]))+"\n\n")
        transcript.configure(state="disabled")
    ttk.Button(row,text="Ara / yenile",command=refresh).pack(side="left")
    pick.bind("<<ComboboxSelected>>",refresh);refresh()
    msg=ttk.Entry(w);msg.pack(fill="x")
    def submit():
        if name.get()!=app.profile.get("chat_settings","active"):return app.toast("Önce oturumu seçip onaylayın")
        app.operator.submit("/akış "+msg.get())
    ttk.Button(w,text="Gönderimi incele",command=submit).pack(side="left")
    ttk.Button(w,text="Durdur",command=app.operator.cancel_active).pack(side="left")
