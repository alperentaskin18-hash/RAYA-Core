"""Declarative studio controls inside the active REACTOR profile."""
import json
import tkinter as tk
from tkinter import simpledialog, ttk, messagebox
from . import studio
from .core import Profile,identifier
from .storage import child


def theme(root):
    style=ttk.Style(root)
    style.theme_use("clam")
    style.configure(".",background="#061824",foreground="#d0edf5",fieldbackground="#092735")
    style.map(".", background=[("active","#115167"),("selected","#145368")],
              foreground=[("disabled","#78919a"),("selected","#e8ffff")])
    for pattern,value in (("*background","#061824"),("*foreground","#d0edf5"),("*insertBackground","#54d6ed")):
        root.option_add(pattern,value)


def run_profiles(base):
    from .reactor.live_ui import LiveApp
    while True:
        name=base.get("hud","active_profile","default")
        identifier(name,"profile")
        if name=="default":
            p=base
        else:
            parent=child(base.directory,"profiles",directory=True)
            parent.mkdir(mode=0o700,exist_ok=True)
            p=Profile(child(parent,name,directory=True))
        try:
            app=LiveApp(p)
            app.profile_name=name
            app.run()
            name=app.next_profile
        finally:
            if p is not base:
                p.db.close()
        if name is None:
            return
        with base.transaction():
            base.put("hud","active_profile",name)


def switch(app):
    name=simpledialog.askstring("Profil değiştir","Profil adı (ana profil: default)",parent=app.root)
    if name:
        try:
            identifier(name,"profile")
            if messagebox.askyesno("Profil değiştir",f"Açık oturumlar kapatılıp {name} profili açılsın mı?",parent=app.root):
                app.next_profile=name
                app.close()
        except ValueError as e:
            app.toast(str(e))


def show_workspace(app,spec):
    from PIL import Image,ImageTk
    from .visual import image_path
    studio.validate_workspace(spec)
    w=tk.Toplevel(app.root)
    w.title(spec["name"])
    fields=[]
    for item in spec["components"]:
        ttk.Label(w,text=item["label"]).pack(anchor="w")
        v=item["value"]
        if item["kind"]=="form":
            field=ttk.Entry(w);field.insert(0,v);field.pack(fill="x")
            fields.append((item,field))
        elif item["kind"]=="chart":
            c=tk.Canvas(w,width=340,height=90);c.pack()
            lo,hi=min(0,min(v)),max(0,max(v))
            y=lambda n: 84-78*(n-lo)/(hi-lo or 1)
            for i,n in enumerate(v):
                c.create_rectangle(4+332*i/len(v),y(0),4+332*(i+1)/len(v),y(n),fill="#27c8df")
        elif item["kind"]=="preview":
            try:
                with Image.open(image_path(app.profile,v),formats=["PNG"]) as im:
                    if im.width*im.height>8_000_000:raise ValueError("Önizleme çok büyük")
                    im.thumbnail((480,240));photo=ImageTk.PhotoImage(im,master=w)
                lab=ttk.Label(w,image=photo);lab.image=photo;lab.pack()
            except (ValueError,OSError) as e:
                ttk.Label(w,text=str(e)).pack()
        else:
            ttk.Label(w,text=v,wraplength=480).pack(anchor="w")
    def save():
        updated=dict(spec,components=[dict(item) for item in spec["components"]])
        for item,field in fields:
            updated["components"][next(i for i,x in enumerate(spec["components"]) if x is item)]["value"]=field.get()
        review(app,"workspace",updated)
    if fields:ttk.Button(w,text="Değişiklikleri incele",command=save).pack()


def review(app,op,args):
    try:
        with app.profile.transaction(): req=studio.plan(app.profile,op,args)
        app.operator.track(req);app.operator.inspect(req["id"])
    except (ValueError,TypeError,KeyError,OSError) as e:
        app.operator.error(e)


def open_studio(app):
    if "studio" in app.root.children:
        app.root.children["studio"].lift();return
    w=tk.Toplevel(app.root,name="studio");w.title("Çalışma stüdyosu")
    op=tk.StringVar(w,value="workspace")
    select=ttk.Combobox(w,textvariable=op,values=list(studio.CATALOG),state="readonly");select.pack(fill="x")
    editor=tk.Text(w,height=16,width=68);editor.pack(fill="both",expand=True)
    def example(*_):
        editor.delete("1.0","end");editor.insert("1.0",json.dumps(studio.CATALOG[op.get()][2],ensure_ascii=False,indent=2))
    select.bind("<<ComboboxSelected>>",example);example()
    def submit():
        try: review(app,op.get(),json.loads(editor.get("1.0","end")))
        except ValueError as e: app.operator.error(e)
    ttk.Button(w,text="İşlemi incele",command=submit).pack(fill="x")
    def opened():
        specs=app.profile.all("workspaces")
        app.operator.choose("Çalışma alanı",[(k,k) for k in specs],lambda k:show_workspace(app,specs[k]))
    ttk.Button(w,text="Kayıtlı çalışma alanları",command=opened).pack(fill="x")
    ttk.Button(w,text="Bildirim geçmişi",command=lambda:app.operator.show(studio.command(app.profile,"studio-notifications",{}))).pack(fill="x")
    def flow(command):
        from .flows import control
        def choose(name):
            try:
                with app.profile.transaction(): result=control(app.profile,command,{"name":name})
                r=result.get("approval")
                if r and r["state"]=="pending":
                    app.operator.inspect(r["request_id"])
                else:app.operator.show(result["workflow"])
            except ValueError as exc:app.operator.error(exc)
        app.operator.choose("İş akışı",[(k,k) for k in app.profile.all("flows")],choose)
    row=ttk.Frame(w);row.pack()
    for label,cmd in (("Sonraki adım","flow-next"),("Duraklat","flow-pause"),("Sürdür","flow-resume"),("İptal","flow-cancel")):
        ttk.Button(row,text=label,command=lambda c=cmd:flow(c)).pack(side="left")
    def halt():
        with app.profile.transaction(): studio.halt(app.profile)
        app.toast("Stüdyo işlemleri durduruldu")
    ttk.Button(w,text="Acil durdur",command=halt).pack(fill="x")
