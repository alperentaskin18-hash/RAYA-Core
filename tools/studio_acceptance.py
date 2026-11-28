"""Exercise optional Studio backends locally, using a disposable profile."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from raya import studio
from raya.core import Profile, decide


def approved(profile, operation, arguments):
    with profile.transaction():
        req = studio.plan(profile, operation, arguments)
    with profile.transaction():
        result = decide(profile, req["id"], req["digest"], True)
    if result["state"] != "completed":
        raise RuntimeError(result)
    return result["result"]


def fixtures():
    import numpy as np
    import cv2
    from raya.camera import analyze
    from raya.gestures import locate

    background = np.zeros((240, 320, 3), dtype="uint8")
    frame = background.copy()
    cv2.rectangle(frame, (80, 100), (140, 160), (0, 255, 0), -1)
    cascade = cv2.CascadeClassifier(
        cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
    )
    before, _ = analyze(background, None, [], None)
    _, result = analyze(frame, before, ["motion", "faces", "brightness"], cascade)
    center = locate(frame, 60)
    assert center == (110, 130, 0) and 0.04 < result["motion_fraction"] < 0.06
    assert result["face_boxes"] == []
    return dict(synthetic_observation=result, calibrated_tracker=center)


def virtual_desktop(profile):
    import tkinter as tk
    from uuid import uuid4
    from PIL import Image, ImageTk, ImageDraw
    from raya.motion import font

    root = tk.Tk()
    try:
        root.title("RAYA acceptance " + uuid4().hex)
        root.geometry("600x220+60+70")
        canvas = tk.Canvas(root, width=600, height=220, highlightthickness=0)
        canvas.pack()
        image = Image.new("RGB", (600, 220), "white")
        ImageDraw.Draw(image).text(
            (35, 55), "RAYA SIGNAL DESK", font=font(42), fill="black"
        )
        photo = ImageTk.PhotoImage(image, master=root)
        canvas.create_image(0, 0, image=photo, anchor="nw")
        received = []
        canvas.bind("<Button-1>", lambda _: received.append("click"))
        root.bind("<Right>", lambda _: received.append("Right"))
        root.update()
        root.focus_force()
        root.update()
        result = approved(profile, "displays", {})
        own = next(
            w for w in result["windows"] if w["title"] == root.title() and w["active"]
        )
        x, y = canvas.winfo_rootx(), canvas.winfo_rooty()
        monitor = next(
            (
                i
                for i, m in enumerate(result["monitors"], 1)
                if m["left"] <= x
                and m["top"] <= y
                and x + 600 <= m["left"] + m["width"]
                and y + 220 <= m["top"] + m["height"]
            ),
            None,
        )
        assert monitor, "test window must fit within a single monitor"
        m = result["monitors"][monitor - 1]
        observation = approved(
            profile,
            "ocr",
            {"monitor": monitor, "box": [x - m["left"], y - m["top"], 600, 220]},
        )
        assert "RAYA SIGNAL DESK" in observation["text"], observation
        for action in ["move", "click", "Right"]:
            approved(
                profile,
                "input",
                dict(
                    window=root.title(),
                    window_id=own["id"],
                    action=action,
                    x=x + 50,
                    y=y + 70,
                ),
            )
            root.update()
        assert received == ["click", "Right"], received
        return dict(ocr=observation["text"].strip(), events=received)
    finally:
        root.destroy()


def media(profile):
    from PIL import Image
    from raya.shorts import STORY

    imports = profile.directory / "imports"
    imports.mkdir()
    source = imports / "original.wav"
    with wave.open(str(source), "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        wav.writeframes(b"\0\0" * 16000)
    output = approved(
        profile,
        "shorts",
        dict(
            name="audio-test",
            seconds=1,
            format="mp4",
            fps=12,
            story=[dict(STORY[0], seconds=1)],
            audio=dict(
                file=source.name, sha256=hashlib.sha256(source.read_bytes()).hexdigest()
            ),
        ),
    )
    path = profile.directory / "exports" / output["file"]
    streams = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "stream=codec_type",
                "-of",
                "json",
                str(path),
            ]
        )
    )["streams"]
    assert {s["codec_type"] for s in streams} == {"audio", "video"}
    gif = approved(
        profile, "stickman", dict(name="gif-test", seconds=1, fps=12, format="gif")
    )
    with Image.open(path.parent / gif["file"]) as image:
        assert image.format == "GIF" and image.n_frames == 12
    return dict(imported_pcm=streams, gif_frames=12)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("fixtures", "virtual-desktop", "media"):
        parser.add_argument("--" + flag, action="store_true")
    args = parser.parse_args()
    if not any(vars(args).values()):
        parser.error("choose at least one check")
    with tempfile.TemporaryDirectory() as tmp:
        profile = Profile(tmp)
        try:
            result = {}
            if args.fixtures:
                result["fixtures"] = fixtures()
            if args.virtual_desktop:
                result["virtual_desktop"] = virtual_desktop(profile)
            if args.media:
                result["ffmpeg"] = media(profile)
            print(json.dumps(result, indent=2, ensure_ascii=False))
        finally:
            profile.db.close()


if __name__ == "__main__":
    main()
