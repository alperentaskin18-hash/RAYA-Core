"""Render original prompt-driven acceptance films or benchmark installed OCR in a disposable profile."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from raya.core import Profile, decide
from raya.reactor.services import command

PROMPTS = [
    "Create a 60-second stickman video about space",
    "Create a 60-second vertical video about tides",
    "Create a 30-second cinematic video about a storm",
]


def accepted(p, text):
    with p.transaction():
        r = command(p, text)
    with p.transaction():
        result = decide(p, r["id"], r["digest"], True)
    if result["state"] != "completed":
        raise RuntimeError(result.get("error", result["state"]))
    return result["result"]


def run(dest, films, ocr):
    from PIL import Image, ImageDraw
    from raya.motion import font
    from raya.document_ocr import recognize

    dest.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        p = Profile(tmp)
        try:
            if films:
                results = []
                for prompt in PROMPTS:
                    project = accepted(p, prompt)["project"]
                    start = time.monotonic()
                    out = accepted(p, "Render project " + project)
                    path = dest / out["file"]
                    with (
                        path.open("xb") as sink,
                        (p.directory / "exports" / out["file"]).open("rb") as src,
                    ):
                        shutil.copyfileobj(src, sink)
                    streams = json.loads(
                        subprocess.check_output(
                            [
                                "ffprobe",
                                "-v",
                                "error",
                                "-show_entries",
                                "stream=codec_type,width,height,nb_frames,duration",
                                "-of",
                                "json",
                                str(path),
                            ]
                        )
                    )["streams"]
                    assert (
                        len(streams) == 1
                        and int(streams[0]["nb_frames"]) == out["frames"]
                        and float(streams[0]["duration"]) == out["seconds"]
                    )
                    assert [streams[0]["width"], streams[0]["height"]] == list(
                        out["size"]
                    )
                    results.append(
                        dict(
                            prompt=prompt,
                            **out,
                            seconds_to_render=round(time.monotonic() - start, 2),
                            streams=streams,
                        )
                    )
                (dest / "films.json").write_text(json.dumps(results, indent=2))
            if ocr:
                results = []
                for lang, text in (
                    ("eng", "A blue train crosses the bridge."),
                    ("tur", "Çığ düştü. Güneş ışığı köprüyü aştı."),
                ):
                    image = Image.new("RGB", (1000, 160), "white")
                    ImageDraw.Draw(image).text(
                        (30, 45), text, font=font(42), fill="black"
                    )
                    obs = recognize(image, lang, lambda: None)
                    wanted = text.split()
                    got = obs["text"].split()
                    results.append(
                        dict(
                            language=lang,
                            expected=text,
                            observed=obs["text"],
                            exact=got == wanted,
                            matched_positions=sum(a == b for a, b in zip(wanted, got)),
                            expected_words=len(wanted),
                            words=obs["words"],
                        )
                    )
                (dest / "ocr.json").write_text(
                    json.dumps(results, indent=2, ensure_ascii=False), encoding="utf8"
                )
        finally:
            p.db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--films", action="store_true")
    parser.add_argument("--ocr", action="store_true")
    args = parser.parse_args()
    run(args.directory, args.films, args.ocr)
