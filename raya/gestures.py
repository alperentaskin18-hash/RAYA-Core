"""Calibrated local silhouette tracking, with bounded gesture-to-action mappings."""

from contextlib import closing, ExitStack
import hashlib
import math
import re
import time
from . import camera
from .core import require


def validate_args(op, a):
    required = {"device", "seconds", "mapping", "mirror"}
    require(
        required
        <= a.keys()
        <= required
        | {"backend", "confidence", "model_sha256", "cursor_enabled", "hold_ms"}
        and type(a["mirror"]) is bool
        and isinstance(a["mapping"], dict),
        "Invalid gesture fields",
    )
    backend = a.get("backend", "silhouette")
    require(
        backend in ("silhouette", "landmarks")
        and type(a.get("confidence", 0.65)) in (int, float)
        and 0.4 <= a.get("confidence", 0.65) <= 0.95,
        "Invalid tracking backend or confidence",
    )
    require(
        type(a.get("hold_ms", 1200)) is int and 700 <= a.get("hold_ms", 1200) <= 3500,
        "Invalid hold duration",
    )
    require(
        "cursor" not in a["mapping"].values() or a.get("cursor_enabled") is True,
        "Activate cursor control separately",
    )
    if backend == "landmarks":
        require(
            re.fullmatch(r"[0-9a-f]{64}", a.get("model_sha256", "")),
            "Review the SHA-256 of models/hand_landmarker.task",
        )
    else:
        require("pinch" not in a["mapping"], "Pinch requires a local landmark model")
    camera.validate_args(
        "camera", dict(device=a["device"], seconds=a["seconds"], analysis=[])
    )
    require(
        isinstance(a["mapping"], dict)
        and a["mapping"].keys() <= {"point", "left", "right", "palm", "pinch"}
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


class PalmGate:
    def __init__(self, hold):
        self.hold = hold
        self.armed = False
        self.neutral = None
        self.open_since = None

    def update(self, now, gaps):
        if gaps is None:
            self.armed = False
            self.neutral = self.open_since = None
        elif gaps < 3:
            self.open_since = None
            if self.neutral is None:
                self.neutral = now
            if now - self.neutral >= 0.4:
                self.armed = True
        else:
            self.neutral = None
            if self.armed:
                if self.open_since is None:
                    self.open_since = now
                if now - self.open_since >= self.hold:
                    self.armed = False
                    self.open_since = None
                    return True
        return False


def landmark_detector(p, a):
    import mediapipe as mp
    from mediapipe.tasks import python
    from mediapipe.tasks.python import vision
    from .storage import child

    path = child(child(p.directory, "models", directory=True), "hand_landmarker.task")
    require(
        path.is_file() and path.stat().st_size <= 32 * 1024**2,
        "Place a licensed hand_landmarker.task in profile/models",
    )
    raw = path.read_bytes()
    require(
        hashlib.sha256(raw).hexdigest() == a["model_sha256"], "Landmark model changed"
    )
    confidence = a.get("confidence", 0.65)
    options = vision.HandLandmarkerOptions(
        base_options=python.BaseOptions(model_asset_buffer=raw),
        num_hands=1,
        min_hand_detection_confidence=confidence,
        min_hand_presence_confidence=confidence,
    )
    return vision.HandLandmarker.create_from_options(options)


def landmarks(detector, frame):
    import mediapipe as mp
    import cv2

    result = detector.detect(
        mp.Image(
            image_format=mp.ImageFormat.SRGB,
            data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB),
        )
    )
    if not result.hand_landmarks:
        return None, False
    points = [(round(v.x * 319), round(v.y * 239)) for v in result.hand_landmarks[0]]
    for base in (1, 5, 9, 13, 17):
        ids = [0, *range(base, base + 4)]
        for left, right in zip(ids, ids[1:]):
            cv2.line(frame, points[left], points[right], (70, 220, 200), 1)
    span = max(1, math.dist(points[0], points[9]))
    extended = sum(
        math.dist(points[0], points[n]) > math.dist(points[0], points[n - 2]) * 1.15
        for n in (8, 12, 16, 20)
    )
    return (*points[8], 3 if extended == 4 else 0), math.dist(
        points[4], points[8]
    ) < span * 0.34


def perform(p, op, a, check, emit):
    import cv2
    import numpy as np

    start = time.monotonic()
    hues = []
    anchor = None
    last = 0
    count = 0
    tracked = 0
    gate = PalmGate(a.get("hold_ms", 1200) / 1000)
    smooth = None
    monitor = pointer = None
    if "cursor" in a["mapping"].values():
        from mss import mss
        from pynput.mouse import Controller

        with mss() as s:
            monitor = s.monitors[1]
        pointer = Controller()
    with ExitStack() as stack:
        detector = (
            stack.enter_context(closing(landmark_detector(p, a)))
            if a.get("backend") == "landmarks"
            else None
        )
        stream = stack.enter_context(
            closing(camera.frames(a["device"], a["seconds"], check))
        )
        pinch_since = None
        for frame in stream:
            now = time.monotonic()
            if a["mirror"]:
                frame = cv2.flip(frame, 1)
            found, pinch = landmarks(detector, frame) if detector else (None, False)
            if now - start < 2 or len(hues) < 5:
                hsv = cv2.cvtColor(frame[104:136, 144:176], cv2.COLOR_BGR2HSV)
                valid = hsv[:, :, 0][hsv[:, :, 1] > 40]
                if detector and found:
                    hues.append(0)
                elif not detector and valid.size > 128:
                    hues.append(float(np.median(valid)))
                cv2.rectangle(frame, (144, 104), (176, 136), (0, 245, 255), 2)
                cv2.putText(
                    frame,
                    "CALIBRATION",
                    (8, 22),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.5,
                    (0, 255, 255),
                    1,
                )
                camera.preview(emit, frame)
                continue
            if not detector:
                found = locate(frame, np.median(hues))
            pinch_since = (pinch_since or now) if pinch else None
            if found:
                x, y, gaps = found
                smooth = (
                    (x, y)
                    if smooth is None
                    else tuple(
                        round(0.6 * prev + 0.4 * cur)
                        for prev, cur in zip(smooth, (x, y))
                    )
                )
                x, y = smooth
                tracked += 1
                cv2.circle(frame, (x, y), 8, (0, 255, 255), 2)
                if anchor is None or now - anchor[2] > 0.6:
                    anchor = (x, y, now)
                dx = x - anchor[0]
                stop_gesture = gate.update(now, gaps)
                gesture = (
                    "palm"
                    if stop_gesture
                    else "pinch"
                    if pinch_since and now - pinch_since > 0.3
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
                anchor = smooth = None
                gate.update(now, None)
            cv2.putText(
                frame,
                "ACTIVE" if found else "SEARCH",
                (8, 22),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (0, 255, 255),
                1,
            )
            camera.preview(emit, frame)
    require(len(hues) >= 5, "No calibration sample; place palm inside the rectangle")
    return {"tracked": tracked, "actions": count, "ended": "timeout"}
