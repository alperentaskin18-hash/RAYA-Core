"""Reviewed, single-target desktop observations and individual input events."""
import ctypes
import hashlib
import os
import subprocess
from .core import require,text_field


def validate_args(op,a):
    if op=="displays":
        require(not a,"unexpected arguments")
        return
    if op in ("screen","ocr"):
        require(a.keys()=={"monitor","box"} and type(a["monitor"]) is int and 1<=a["monitor"]<=32,"monitor required")
        box=a["box"]
        require(isinstance(box,list) and len(box)==4 and all(type(i) is int for i in box),"invalid region")
        x,y,w,h=box
        require(min(x,y)>=0 and min(w,h)>0 and w*h<=4_000_000,"invalid capture area")
        return
    require(a.keys()=={"window","action","x","y"} and a["action"] in ("move","click","Left","Right","Up","Down"),"unsupported input")
    text_field(a["window"],"exact window title",256)
    require(all(type(a[i]) is int and abs(a[i])<=65535 for i in ("x","y")),"invalid physical coordinates")


def window_state():
    if os.name=="nt":
        from ctypes import wintypes as t
        user=ctypes.windll.user32
        user.GetForegroundWindow.restype=t.HWND
        active=user.GetForegroundWindow()
        windows=[]
        @ctypes.WINFUNCTYPE(t.BOOL,t.HWND,t.LPARAM)
        def visit(hwnd,_):
            title=ctypes.create_unicode_buffer(257)
            user.GetWindowTextW(t.HWND(hwnd),title,257)
            rect=t.RECT()
            if title.value and user.IsWindowVisible(t.HWND(hwnd)) and user.GetWindowRect(t.HWND(hwnd),ctypes.byref(rect)):
                windows.append(dict(id=hwnd,title=title.value,active=hwnd==active,box=[rect.left,rect.top,rect.right,rect.bottom]))
            return len(windows)<256
        user.EnumWindows(visit,0)
        return windows
    from Xlib import display,error
    d=display.Display()
    try:
        root=d.screen().root
        clients=root.get_full_property(d.intern_atom("_NET_CLIENT_LIST"),0)
        wins=([d.create_resource_object("window",int(i)) for i in clients.value[:256]] if clients else root.query_tree().children[:256])
        focus=d.get_input_focus().focus
        active=set()
        while hasattr(focus,"query_tree") and focus.id!=root.id and focus.id not in active:
            active.add(focus.id)
            focus=focus.query_tree().parent
        rows=[]
        for w in wins:
            try:
                title=w.get_wm_name()
                if not title or w.get_attributes().map_state!=2:continue
                pos=root.translate_coords(w,0,0);g=w.get_geometry()
                rows.append(dict(id=w.id,title=str(title)[:256],active=w.id in active,box=[pos.x,pos.y,pos.x+g.width,pos.y+g.height]))
            except error.XError:continue
        return rows
    finally:d.close()


def perform(p,op,a,check,emit):
    from mss import mss
    from PIL import Image
    if os.name=="nt":
        # mss and pynput must use the same physical coordinates on mixed-DPI monitors.
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    check()
    with mss() as screen:
        monitors=screen.monitors[1:]
        if op=="displays":
            return {"monitors":monitors,"windows":window_state()}
        if op in ("screen","ocr"):
            require(a["monitor"]<=len(monitors),"monitor disconnected")
            m=monitors[a["monitor"]-1];x,y,w,h=a["box"]
            require(x+w<=m["width"] and y+h<=m["height"],"region outside monitor")
            shot=screen.grab(dict(left=m["left"]+x,top=m["top"]+y,width=w,height=h))
            im=Image.frombytes("RGB",(w,h),shot.rgb)
            result={"size":[w,h],"sha256":hashlib.sha256(shot.rgb).hexdigest()}
            if op=="ocr":
                import io
                buf=io.BytesIO();im.save(buf,format="PNG")
                try:
                    res=subprocess.run(["tesseract","stdin","stdout"],input=buf.getvalue(),stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=15,check=True)
                except subprocess.SubprocessError as exc:raise ValueError("local OCR failed") from exc
                result["text"]=res.stdout.decode("utf-8","replace")[:8192]
            elif emit and hasattr(emit,"preview"): emit.preview(im)
            check()
            return result
        from pynput import keyboard,mouse
        x,y=a["x"],a["y"]
        def target():
            rows=[r for r in window_state() if r["active"] and r["title"]==a["window"]]
            require(len(rows)==1,"focus the reviewed window before executing")
            l,t,r,b=rows[0]["box"]
            require(l<=x<r and t<=y<b,"point outside reviewed window")
            return rows[0]["id"]
        def sample():
            return hashlib.sha256(screen.grab(dict(left=x,top=y,width=1,height=1)).rgb).hexdigest()
        token=target();before=sample();check()
        pointer=mouse.Controller()
        if a["action"] in ("move","click"):
            pointer.position=(x,y)
            require(tuple(pointer.position)==(x,y) and target()==token,"target changed")
            if a["action"]=="click":
                check();pointer.click(mouse.Button.left)
        else:
            check()
            keyboard.Controller().tap(getattr(keyboard.Key,a["action"].lower()))
        return {"before_pixel":before,"after_pixel":sample(),"pointer":list(pointer.position),"target_still_active":any(r["id"]==token and r["active"] for r in window_state())}
