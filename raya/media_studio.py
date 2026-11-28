"""Bounded, cancellable CPU renders using trusted scene functions and FFmpeg."""

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from .core import identifier, require
from .storage import child


def validate_args(op, a):
    require(
        {"name", "seconds", "fps", "format"}
        <= a.keys()
        <= {"name", "seconds", "fps", "format", "keyframes", "zoom", "encoder"},
        "invalid render fields",
    )
    identifier(a["name"], "export name")
    require(
        type(a["seconds"]) is int
        and 1 <= a["seconds"] <= 60
        and a["fps"] in (12, 24, 30)
        and type(a["fps"]) is int,
        "invalid duration or FPS",
    )
    require(a["format"] in ("mp4", "gif"), "invalid export format")
    require(
        type(a.get("zoom", 0)) in (int, float) and 0 <= a.get("zoom", 0) <= 0.35,
        "invalid camera zoom",
    )
    require(
        a.get("encoder", "cpu") in ("cpu", "nvenc")
        and (a.get("encoder", "cpu") == "cpu" or a["format"] == "mp4"),
        "unsupported encoder",
    )
    if "keyframes" in a:
        path = a["keyframes"]
        require(
            isinstance(path, list)
            and 2 <= len(path) <= 16
            and all(
                isinstance(pair, list)
                and len(pair) == 2
                and all(type(n) in (int, float) and 0 <= n <= 1 for n in pair)
                for pair in path
            ),
            "invalid keyframes",
        )
        require(
            path[0][0] == 0
            and path[-1][0] == 1
            and all(b[0] > v[0] for v, b in zip(path, path[1:])),
            "invalid timeline",
        )


def render(p, op, a, check, frame, size, output_size=None, audio=None):
    from .resources import slot

    with slot(p, check):
        return _render(p, op, a, check, frame, size, output_size, audio)


def _render(p, op, a, check, frame, size, output_size, audio):
    from .dependencies import executable

    exe = executable("ffmpeg", p)
    require(exe, "Install FFmpeg with libx264 on PATH")
    exports = child(p.directory, "exports", directory=True)
    exports.mkdir(mode=0o700, exist_ok=True)
    target = child(exports, a["name"] + "." + a["format"])
    require(not target.exists(), "export already exists")
    import psutil

    mode = p.get("resource_policy", "active", {}).get("mode", "balanced")
    require(
        shutil.disk_usage(exports).free > 32 * 1024**2,
        "Free at least 32 MiB before rendering",
    )
    fps = a["fps"]
    n = fps * a["seconds"]
    with tempfile.TemporaryDirectory(dir=exports) as tmp:
        path = Path(tmp) / target.name
        args = [
            exe,
            "-nostdin",
            "-loglevel",
            "error",
            "-f",
            "rawvideo",
            "-pixel_format",
            "rgb24",
            "-video_size",
            f"{size[0]}x{size[1]}",
            "-framerate",
            str(fps),
            "-i",
            "pipe:0",
        ]
        if audio:
            args += audio(Path(tmp))
        else:
            args += ["-an"]
        if output_size:
            args += ["-vf", f"scale={output_size[0]}:{output_size[1]}:flags=bicubic"]
        if a["format"] == "mp4":
            args += (
                ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "21"]
                if a.get("encoder") == "nvenc"
                else [
                    "-c:v",
                    "libx264",
                    "-threads",
                    "1" if mode == "low" else "2",
                    "-preset",
                    "veryfast",
                    "-crf",
                    "21",
                ]
            )
            args += ["-pix_fmt", "yuv420p", "-movflags", "+faststart"]
        else:
            args += ["-loop", "0"]
        proc = subprocess.Popen(
            [*args, "-t", str(a["seconds"]), str(path)],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        import queue
        import threading
        import time

        frames = queue.Queue(maxsize=1)
        closed = threading.Event()
        errors = []

        def write_frames():
            try:
                with proc.stdin:
                    while not closed.is_set():
                        try:
                            raw = frames.get(timeout=0.1)
                        except queue.Empty:
                            continue
                        if raw is None:
                            break
                        proc.stdin.write(raw)
            except OSError as exc:
                errors.append(exc)

        worker = threading.Thread(target=write_frames, name="raya-encoder")
        worker.start()

        def enqueue(raw):
            until = time.monotonic() + 20
            while True:
                check()
                require(
                    worker.is_alive() and not errors and time.monotonic() < until,
                    "Encoder stopped accepting frames",
                )
                try:
                    frames.put(raw, timeout=0.1)
                    return
                except queue.Full:
                    pass

        try:
            for i in range(n):
                check()
                if i % fps == 0:
                    import time

                    if psutil.cpu_percent() > 92:
                        check()
                        time.sleep(0.04 if mode == "low" else 0.015)
                    deadline = time.monotonic() + 8
                    while psutil.virtual_memory().available < 128 * 1024**2:
                        check()
                        require(
                            time.monotonic() < deadline,
                            "Render paused: insufficient free RAM",
                        )
                        time.sleep(0.1)
                im = frame(i / fps, i / max(1, n - 1), a)
                enqueue(im.tobytes())
            enqueue(None)
            until = time.monotonic() + 30
            while proc.poll() is None:
                check()
                require(time.monotonic() < until, "Encoder finalization timeout")
                time.sleep(0.05)
            require(proc.returncode == 0 and not errors, "FFmpeg encoding failed")
            with p.transaction():
                check()
                os.link(path, target)
        except BrokenPipeError as exc:
            raise ValueError(
                "FFmpeg stopped; check the selected encoder and local driver"
            ) from exc
        finally:
            closed.set()
            if proc.poll() is None:
                proc.kill()
            proc.wait()
            worker.join()
    with target.open("rb") as f:
        checksum = hashlib.file_digest(f, "sha256").hexdigest()
    return {
        "file": target.name,
        "frames": n,
        "fps": fps,
        "seconds": a["seconds"],
        "size": output_size or size,
        "sha256": checksum,
        "bytes": target.stat().st_size,
    }


def perform(p, op, a, check, emit):
    from .motion import stick_frame

    return render(p, op, a, check, stick_frame, (960, 540))
