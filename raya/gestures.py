"""Calibrated local silhouette tracking, with bounded gesture-to-action mappings."""

from contextlib import closing
import time
from . import camera
from .core import require


def validate_args(op, a):
    require(
        a.keys() == {"device", "seconds", "mapping", "mirror"}
        and type(a["mirror"]) is bool,
        "invalid gesture session",
    )
    camera.validate_args(
        "camera", dict(device=a["device"], seconds=a["seconds"], analysis=[])
    )
    require(
        isinstance(a["mapping"], dict)
        and a["mapping"].keys() <= {"point", "left", "right", "palm"}
        and all(
            v in ("cursor", "next", "previous", "cancel", "ignore")
            for v in a["mapping"].values()
        ),
        "invalid gesture mapping",
    )


def locate(frame, hue):
    import cv2
    import numpy as np

    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    h = hsv[:, :, 0].astype("int16")
    diff = abs(h - int(hue))
    mask = (
        (np.minimum(diff, 180 - diff) < 12) & (hsv[:, :, 1] > 40) & (hsv[:, :, 2] > 45)
    ).astype("uint8") * 255
    contours, _ = cv2.findContours(
        cv2.medianBlur(mask, 5), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
    )
    if not contours:
        return None
    shape = max(contours, key=cv2.contourArea)
    area = cv2.contourArea(shape)
    if not 450 <= area <= frame.shape[0] * frame.shape[1] * 0.6:
        return None
    m = cv2.moments(shape)
    hull = cv2.convexHull(shape, returnPoints=False)
    defects = cv2.convexityDefects(shape, hull) if len(hull) >= 4 else None
    gaps = (
        sum(int(d) > 9 * 256 for _, _, _, d in defects[:, 0])
        if defects is not None
        else 0
    )
    return int(m["m10"] / m["m00"]), int(m["m01"] / m["m00"]), gaps


def perform(p, op, a, check, emit):
    import cv2
    import numpy as np

    start = time.monotonic()
    hues = []
    anchor = None
    last = 0
    count = 0
    tracked = 0
    palm_since = None
    monitor = pointer = None
    if "cursor" in a["mapping"].values():
        from mss import mss
        from pynput.mouse import Controller

        with mss() as s:
            monitor = s.monitors[1]
        pointer = Controller()
    with closing(camera.frames(a["device"], a["seconds"], check)) as stream:
        for frame in stream:
            now = time.monotonic()
            if a["mirror"]:
                frame = cv2.flip(frame, 1)
            if now - start < 2 or not hues:
                hsv = cv2.cvtColor(frame[104:136, 144:176], cv2.COLOR_BGR2HSV)
                valid = hsv[:, :, 0][hsv[:, :, 1] > 40]
                if valid.size > 128:
                    hues.append(float(np.median(valid)))
                cv2.rectangle(frame, (144, 104), (176, 136), (0, 245, 255), 2)
                camera.preview(emit, frame)
                continue
            found = locate(frame, np.median(hues))
            if found:
                x, y, gaps = found
                tracked += 1
                cv2.circle(frame, (x, y), 8, (0, 255, 255), 2)
                if anchor is None or now - anchor[2] > 0.6:
                    anchor = (x, y, now)
                dx = x - anchor[0]
                palm_since = (palm_since or now) if gaps >= 3 else None
                gesture = (
                    "palm"
                    if palm_since and now - palm_since > 0.6
                    else "right"
                    if dx > 55
                    else "left"
                    if dx < -55
                    else "point"
                )
                action = a["mapping"].get(gesture, "ignore")
                check()
                if action == "cancel":
                    return {"tracked": tracked, "ended": "gesture", "actions": count}
                if action == "cursor":
                    pointer.position = (
                        monitor["left"] + int(x / 320 * monitor["width"]),
                        monitor["top"] + int(y / 240 * monitor["height"]),
                    )
                    count += 1
                if (
                    action in ("next", "previous")
                    and now - last > 0.7
                    and emit
                    and hasattr(emit, "navigate")
                ):
                    emit.navigate(action)
                    last = now
                    anchor = None
                    count += 1
            else:
                anchor = palm_since = None
            camera.preview(emit, frame)
    require(hues, "No calibration sample; place palm inside the rectangle")
    return {"tracked": tracked, "actions": count, "ended": "timeout"}
