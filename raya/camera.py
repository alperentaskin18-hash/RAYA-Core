"""Explicit, time-limited local camera sessions. Each camera driver has a killable owner."""

import multiprocessing as mp
import queue
import time
from .core import require


def validate_args(op, a):
    if op == "camera-devices":
        require(
            a.keys() == {"first", "count"}
            and type(a["first"]) is int
            and type(a["count"]) is int
            and 0 <= a["first"] < 32
            and 1 <= a["count"] <= 8
            and a["first"] + a["count"] <= 32,
            "invalid probe range",
        )
        return
    require(
        {"device", "seconds", "analysis"}
        <= a.keys()
        <= {"device", "seconds", "analysis", "resolution", "fps"}
        and a.get("resolution", "640x480") in ("320x240", "640x480", "1280x720")
        and a.get("fps", 15) in (10, 15, 24, 30),
        "expected device, seconds and analysis",
    )
    require(type(a["device"]) is int and 0 <= a["device"] <= 31, "invalid camera index")
    require(
        type(a["seconds"]) is int and 1 <= a["seconds"] <= 60,
        "invalid capture duration",
    )
    require(
        isinstance(a["analysis"], list)
        and set(a["analysis"]) <= {"motion", "faces", "brightness", "people", "qr"},
        "unknown local analysis",
    )


def _reader(index, out, done, resolution, fps):
    import cv2

    cam = cv2.VideoCapture(index)
    try:
        if not cam.isOpened():
            raise ValueError(f"Kamera {index} açılamadı; aygıt ve izinleri denetleyin")
        width, height = map(int, resolution.split("x"))
        cam.set(cv2.CAP_PROP_FPS, fps)
        cam.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        cam.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        while not done.is_set():
            ok, frame = cam.read()
            if not ok:
                raise ValueError("Camera disconnected")
            frame = cv2.resize(frame, (320, 240))
            try:
                out.put(("frame", frame), timeout=0.1)
            except queue.Full:
                pass
    except Exception as exc:
        try:
            out.put(("error", str(exc)), timeout=0.5)
        except queue.Full:
            pass
    finally:
        cam.release()
        out.cancel_join_thread()


def _probe(index, send):
    import cv2

    cam = cv2.VideoCapture(index)
    try:
        send.send(
            {
                "device": index,
                "available": cam.isOpened(),
                "backend": cam.getBackendName() if cam.isOpened() else None,
            }
        )
    finally:
        cam.release()
        send.close()


def inventory(a, check):
    ctx = mp.get_context("spawn")
    results = []
    for i in range(a["first"], a["first"] + a["count"]):
        check()
        receive, send = ctx.Pipe(False)
        proc = ctx.Process(target=_probe, args=(i, send), daemon=True)
        proc.start()
        send.close()
        try:
            deadline = time.monotonic() + 3
            while (
                not receive.poll(0.1)
                and proc.is_alive()
                and time.monotonic() < deadline
            ):
                check()
            try:
                row = (
                    receive.recv()
                    if receive.poll()
                    else {"device": i, "error": "driver timeout"}
                )
            except EOFError:
                row = {"device": i, "error": "driver exited"}
            results.append(row)
        finally:
            receive.close()
            proc.join(0.3)
            if proc.is_alive():
                proc.terminate()
                proc.join()
    return {"devices": results}


def frames(index, seconds, check, resolution="640x480", fps=15):
    import cv2  # Check installation before starting a device process.

    ctx = mp.get_context("spawn")
    out = ctx.Queue(2)
    done = ctx.Event()
    proc = ctx.Process(
        target=_reader, args=(index, out, done, resolution, fps), daemon=True
    )
    deadline = time.monotonic() + seconds
    proc.start()
    try:
        seen = False
        while time.monotonic() < deadline:
            check()
            try:
                kind, data = out.get(timeout=0.12)
            except queue.Empty:
                require(proc.is_alive(), "Camera driver ended")
                continue
            require(kind == "frame", data if kind == "error" else "invalid frame")
            seen = True
            yield data
        require(seen, "No frames before timeout; check device permissions")
    finally:
        done.set()
        proc.join(0.4)
        if proc.is_alive():
            proc.terminate()
            proc.join()
        out.close()


def analyze(frame, previous, modes, cascade, people=None, qr=None):
    import cv2

    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    data = {}
    if "brightness" in modes:
        data["mean_luma"] = round(float(gray.mean()), 1)
    if "motion" in modes:
        data["motion_fraction"] = (
            None
            if previous is None
            else round(float((cv2.absdiff(gray, previous) > 20).mean()), 4)
        )
    if "faces" in modes:
        faces = cascade.detectMultiScale(gray, 1.15, 5, minSize=(30, 30))
        data["face_boxes"] = [[int(v) for v in box] for box in faces[:16]]
        for x, y, w, h in data["face_boxes"]:
            cv2.rectangle(frame, (x, y), (x + w, y + h), (245, 205, 25), 2)
    if "people" in modes:
        boxes = people.detectMultiScale(gray, 1.12, 4, minSize=(18, 40))
        data["person_boxes"] = [[int(v) for v in row] for row in boxes[:12]]
        for x, y, w, h in data["person_boxes"]:
            cv2.rectangle(frame, (x, y), (x + w, y + h), (80, 220, 80), 2)
    if "qr" in modes:
        success, corners = qr.detect(gray)
        data["qr_corners"] = corners.astype(int).tolist() if success else []
        if success:
            cv2.polylines(frame, corners.astype("int32"), True, (200, 120, 30), 2)
    return gray, data


def preview(emit, frame):
    if emit and hasattr(emit, "preview"):
        from PIL import Image

        emit.preview(Image.fromarray(frame[:, :, ::-1]))


def perform(p, op, a, check, emit):
    import cv2
    from contextlib import closing

    if op == "camera-devices":
        return inventory(a, check)
    cascade = None
    if "faces" in a["analysis"]:
        cascade = cv2.CascadeClassifier(
            cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        )
        require(not cascade.empty(), "OpenCV face cascade unavailable")
    people = None
    qr = None
    if "people" in a["analysis"]:
        people = cv2.CascadeClassifier(
            cv2.data.haarcascades + "haarcascade_fullbody.xml"
        )
        require(not people.empty(), "OpenCV full-body cascade unavailable")
    if "qr" in a["analysis"]:
        qr = cv2.QRCodeDetector()
    gray = None
    seen = 0
    with closing(
        frames(
            a["device"],
            a["seconds"],
            check,
            a.get("resolution", "640x480"),
            a.get("fps", 15),
        )
    ) as stream:
        for frame in stream:
            gray, result = analyze(frame, gray, a["analysis"], cascade, people, qr)
            seen += 1
            preview(emit, frame)
    return {"frames": seen, "last_observation": result, "device": a["device"]}
