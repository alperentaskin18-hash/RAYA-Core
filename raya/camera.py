"""Explicit, time-limited local camera sessions. Each camera driver has a killable owner."""
import multiprocessing as mp
import queue
import time
from .core import require


def validate_args(op,a):
    require(a.keys()=={"device","seconds","analysis"},"expected device, seconds and analysis")
    require(type(a["device"]) is int and 0<=a["device"]<=31,"invalid camera index")
    require(type(a["seconds"]) is int and 1<=a["seconds"]<=60,"invalid capture duration")
    require(isinstance(a["analysis"],list) and set(a["analysis"])<={"motion","faces","brightness"},"unknown local analysis")


def _reader(index,out,done):
    import cv2
    cam=cv2.VideoCapture(index)
    try:
        if not cam.isOpened():raise ValueError(f"Kamera {index} açılamadı; aygıt ve izinleri denetleyin")
        cam.set(cv2.CAP_PROP_FRAME_WIDTH,640);cam.set(cv2.CAP_PROP_FRAME_HEIGHT,480)
        while not done.is_set():
            ok,frame=cam.read()
            if not ok:raise ValueError("Camera disconnected")
            frame=cv2.resize(frame,(320,240))
            try:out.put(("frame",frame),timeout=.1)
            except queue.Full:pass
    except Exception as exc:
        try:out.put(("error",str(exc)),timeout=.5)
        except queue.Full:pass
    finally:
        cam.release()
        out.cancel_join_thread()


def frames(index,seconds,check):
    import cv2  # Check installation before starting a device process.
    ctx=mp.get_context("spawn")
    out=ctx.Queue(2);done=ctx.Event()
    proc=ctx.Process(target=_reader,args=(index,out,done),daemon=True)
    deadline=time.monotonic()+seconds
    proc.start()
    try:
        seen=False
        while time.monotonic()<deadline:
            check()
            try:kind,data=out.get(timeout=.12)
            except queue.Empty:
                require(proc.is_alive(),"Camera driver ended");continue
            require(kind=="frame",data if kind=="error" else "invalid frame")
            seen=True
            yield data
        require(seen,"No frames before timeout; check device permissions")
    finally:
        done.set();proc.join(.4)
        if proc.is_alive():proc.terminate();proc.join()
        out.close()


def analyze(frame, previous, modes, cascade):
    import cv2
    gray=cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY)
    data={}
    if "brightness" in modes:data["mean_luma"]=round(float(gray.mean()),1)
    if "motion" in modes:
        data["motion_fraction"]=None if previous is None else round(float((cv2.absdiff(gray,previous)>20).mean()),4)
    if "faces" in modes:
        faces=cascade.detectMultiScale(gray,1.15,5,minSize=(30,30))
        data["face_boxes"]=[[int(v) for v in box] for box in faces[:16]]
        for x,y,w,h in data["face_boxes"]:cv2.rectangle(frame,(x,y),(x+w,y+h),(245,205,25),2)
    return gray,data


def preview(emit,frame):
    if emit and hasattr(emit,"preview"):
        from PIL import Image
        emit.preview(Image.fromarray(frame[:,:,::-1]))


def perform(p,op,a,check,emit):
    import cv2
    from contextlib import closing
    cascade=None
    if "faces" in a["analysis"]:
        cascade=cv2.CascadeClassifier(cv2.data.haarcascades+"haarcascade_frontalface_default.xml")
        require(not cascade.empty(),"OpenCV face cascade unavailable")
    gray=None;seen=0
    with closing(frames(a["device"],a["seconds"],check)) as stream:
        for frame in stream:
            gray,result=analyze(frame,gray,a["analysis"],cascade);seen+=1
            preview(emit,frame)
    return {"frames":seen,"last_observation":result,"device":a["device"]}
