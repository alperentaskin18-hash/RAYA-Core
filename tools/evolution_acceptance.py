"""Execute owner-selected acceptance cases in disposable profiles and repositories."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from raya import development as dev, studio
from raya.core import Profile, decide, digest


def approved(p, op, args, allow=True):
    with p.transaction():
        req = studio.plan(p, op, args)
    with p.transaction():
        return decide(p, req["id"], req["digest"], allow)


def done(p, op, args):
    receipt = approved(p, op, args)
    if receipt["state"] != "completed":
        raise RuntimeError(receipt.get("error", receipt["state"]))
    return receipt["result"]


def source(p, folder):
    repo = folder / "disposable"
    repo.mkdir()
    target = repo / "development_targets" / "percent.py"
    target.parent.mkdir()
    target.write_text(
        "def solve(percent):\n    return max(0, min(99, percent))\n", encoding="utf8"
    )
    for cmd in (
        ["init", "-q"],
        ["add", "."],
        [
            "-c",
            "user.name=Acceptance",
            "-c",
            "user.email=acceptance@localhost.invalid",
            "commit",
            "-qm",
            "Seed bounded percent defect",
        ],
    ):
        subprocess.run(["git", "-C", str(repo), *cmd], check=True)
    base = dev.git(repo, "rev-parse", "HEAD")
    before = hashlib.sha256(target.read_bytes()).hexdigest()
    t = dev.start(p, dict(kind="repair", repository=str(repo)))["id"]
    done(p, "evolution-config", dict(level=3, repair_catalog=False))
    successful = done(p, "engineering-repair", dict(target=t))
    with p.transaction():
        req = dev.commit_proposal(p, t)
    reviewed = {
        "state": req["state"],
        "rationale": successful["plan"],
        "diff": successful["diff"],
        "metrics": successful["metrics"],
    }
    # Subsequent candidate fails a host-owned regression while confined.
    t2 = dev.start(p, dict(kind="repair", repository=str(repo)))["id"]
    task = p.get("dev_tasks", t2)
    try:
        dev.test_candidate(
            p,
            task,
            json.dumps(
                dict(
                    base_digest=digest(task["original"]),
                    replacement="def solve(percent):\n    return 100\n",
                )
            ),
        )
    except ValueError as exc:
        if str(exc) != "acceptance output mismatch":
            raise
        p.put("dev_tasks", t2, task)
        dev.cancel(p, t2, rollback=True)
    else:
        raise AssertionError("Incorrect candidate accepted")
    assert not dev.paths(p, task).exists()
    assert (
        dev.git(repo, "rev-parse", "HEAD") == base
        and hashlib.sha256(target.read_bytes()).hexdigest() == before
        and not dev.git(repo, "status", "--porcelain")
    )
    dev.cancel(p, t, rollback=True)
    return dict(
        review=reviewed,
        failed_candidate="rejected",
        failed_worktree_removed=True,
        stable_source_sha256=before,
        stable_status="clean",
    )


def ocr(p, folder):
    from raya import document_ocr as ocr, dependencies, engine

    empty = folder / "empty-tessdata"
    empty.mkdir()
    old = os.environ.get("TESSDATA_PREFIX")
    os.environ["TESSDATA_PREFIX"] = str(empty)
    try:
        before = ocr.readiness(p)
        assert before["engine"] and not before["tur_available"]
        try:
            ocr.verify_turkish(p, lambda: None)
        except ValueError as exc:
            message = str(exc)
        else:
            raise AssertionError("Expected missing Turkish language")
        with p.transaction():
            engine.configure(p, dict(offline=False))
        denied = approved(p, "install-ocr-tur", dependencies.TURKISH, False)
        assert denied["state"] == "denied" and not ocr.readiness(p)["tur_available"]
        result = done(p, "install-ocr-tur", dependencies.TURKISH)
        after = ocr.readiness(p)
        assert after["tur_available"]
        return dict(
            before=before,
            error=message,
            denied=denied["state"],
            after=after,
            verified=result,
        )
    finally:
        if old is None:
            os.environ.pop("TESSDATA_PREFIX", None)
        else:
            os.environ["TESSDATA_PREFIX"] = old


def speech():
    from urllib.request import urlopen
    from array import array
    from raya import voice, voice_audio
    from raya.signal_audio import InputGain

    url = "https://raw.githubusercontent.com/cmusphinx/pocketsphinx/f20ff1b7a5db64c5e892a798479e20df86e79a35/test/data/goforward.raw"
    with urlopen(url, timeout=12) as response:
        raw = response.read(89161)
    assert (
        hashlib.sha256(raw).hexdigest()
        == "f15c60ec54059d8b66e410d0064945a0b0a04ea56e1ddca1958e493c0cf70e71"
    )
    results = []
    for factor, gain in ((1, 0), (0.12, 0), (0.12, 18), (0.04, 24), (4, 0)):
        cfg = dict(voice.DEFAULT, gain_db=gain)
        events = []
        segment = voice.Segmenter(
            cfg,
            voice_audio.Decoder(cfg),
            lambda k, v: events.append((k, v)) if k in ("activity", "final") else None,
        )
        data = array(
            "h", (max(-32768, min(32767, round(v * factor))) for v in array("h", raw))
        ).tobytes()
        meter = InputGain(cfg)
        levels = []
        clips = 0
        for i in range(0, len(data) - 639, 640):
            pcm = data[i : i + 640]
            _, sample = meter.process(pcm)
            levels.append(sample["dbfs"])
            clips += sample["clipped"]
            segment.feed(pcm)
        segment.finish()
        results.append(
            dict(
                amplitude=factor,
                gain_db=gain,
                peak_frame_dbfs=max(levels),
                clipped_samples=clips,
                speech_detected=("activity", True) in events,
                transcript=[v for k, v in events if k == "final"],
                noise_floor=round(segment.noise_floor, 2),
            )
        )
    return dict(reference="go forward ten meters", language="en", tests=results)


def spoken_task(p):
    from raya import voice, voice_audio
    import threading
    import shutil

    stop = threading.Event()
    cfg = dict(voice.DEFAULT, recognizer="commands-en", language="en", threshold=150)
    trials = []
    for phrase in (
        "create a chart using seven twelve and three",
        "check your system for errors",
        "system health",
        "create a chart using one two and three",
    ):
        blocks = list(voice_audio.local_pcm(cfg, phrase, stop))
        rate = blocks[0][0]
        assert all(r == rate for r, _ in blocks)
        data = subprocess.check_output(
            [
                shutil.which("ffmpeg") or "ffmpeg",
                "-v",
                "error",
                "-f",
                "s16le",
                "-ar",
                str(rate),
                "-ac",
                "1",
                "-i",
                "pipe:0",
                "-ar",
                "16000",
                "-f",
                "s16le",
                "pipe:1",
            ],
            input=b"".join(buf for _, buf in blocks),
        )
        words = []
        detector = voice.Segmenter(
            cfg,
            voice_audio.Decoder(cfg),
            lambda k, v: words.append(v) if k == "final" else None,
        )
        for i in range(0, len(data) - 639, 640):
            detector.feed(data[i : i + 640])
        for _ in range(40):
            detector.feed(bytes(640))
        detector.finish()
        assert len(words) == 1, words
        try:
            with p.transaction():
                req = voice.propose_turn(p, words[0], [])
        except ValueError:
            trials.append(
                dict(
                    reference=phrase,
                    transcript=words[0],
                    operation=None,
                    result="unrecognized",
                )
            )
            continue
        assert req["state"] == "pending"
        with p.transaction():
            result = decide(p, req["id"], req["digest"], words[0] == phrase)
        trials.append(
            dict(
                reference=phrase,
                transcript=words[0],
                operation=req["destination"],
                result=result["state"],
            )
        )
        if words[0] == phrase:
            assert result["state"] == "completed"
    assert any(row["result"] == "completed" for row in trials), trials
    return dict(
        speech_source="local eSpeak NG synthesized English PCM",
        asr="PocketSphinx finite command grammar",
        review="Separate receipt and digest. Only exact transcription approved.",
        trials=trials,
    )


def staging(p, folder):
    from raya import engine

    head = dev.git(ROOT, "rev-parse", "HEAD").decode().strip()
    done(p, "evolution-config", dict(level=4, repair_catalog=False))
    stage = done(p, "update-stage", dict(base=head, commit=head))
    assert p.get("release_preview", "active")["sha256"] == stage["sha256"]
    rollback = done(p, "update-rollback", {})
    assert not p.get("release_preview", "active")
    with p.transaction():
        engine.configure(p, {"offline": False})
    doc = done(p, "official-doc", {"topic": "openai"})
    return dict(
        release_stage=stage,
        rollback=rollback,
        reference={k: doc[k] for k in ("url", "sha256", "bytes", "kind")},
    )


def workflows(p, folder):
    from raya import files, scheduler
    from raya.reactor.services import command

    def submit(text):
        with p.transaction():
            r = command(p, text)
        with p.transaction():
            receipt = decide(p, r["id"], r["digest"], True)
        assert receipt["state"] == "completed", receipt.get("error")
        return receipt["result"]

    missing = approved(p, "backup-export", dict(name="snapshot"))
    assert missing["state"] == "failed" and "Yedek bulunamadı" in missing["error"]
    done(
        p,
        "memory-save",
        dict(name="language", category="preference", text="Türkçe", days=0),
    )
    backup = done(p, "backup-create-export", dict(name="snapshot"))
    body = backup["snapshot"]
    done(p, "restore", dict(name="fresh", source="snapshot", sha256=body["sha256"]))
    recovered = Profile(p.directory / "profiles" / "fresh")
    try:
        assert recovered.get("memory", "language")["text"] == "Türkçe"
    finally:
        recovered.db.close()
    first = done(p, "evolution-repair", {})
    done(p, "evolution-undo", {})
    repeated = done(p, "evolution-repair", {})
    assert (first["previous_successes"], repeated["previous_successes"]) == (0, 1)
    for _ in range(2):
        submit("Sistemi denetle")
    denied = approved(p, "evolution-skill", dict(name="health"), False)
    assert denied["state"] == "denied" and not p.get("evolution_methods", "health")
    method = done(p, "evolution-skill", dict(name="health"))
    rss = done(p, "evolution-use", dict(name="health"))["rss"]
    assert rss > 0
    chart = submit("Pasta grafik png: 7, 12, 3")
    rule = submit("30 saniye sonra bildir: Mola")
    scheduled = p.get("schedules", rule["schedule"])
    notice = scheduler.tick(p, now=scheduled["at"])
    assert [n["message"] for n in notice] == ["Mola"]
    folder = folder / "selected"
    folder.mkdir()
    with p.transaction():
        grant = files.pick_directory(p, folder)
        r = files.proposal(
            p, "file-copy", grant, chart["file"], source_sha256=chart["sha256"]
        )
    with p.transaction():
        transfer = decide(p, r["id"], r["digest"], True)
    assert (
        transfer["state"] == "completed"
        and hashlib.sha256((folder / chart["file"]).read_bytes()).hexdigest()
        == chart["sha256"]
    )
    return dict(
        backup=dict(
            before=missing["error"],
            export=backup["file"],
            snapshot_digest=body["sha256"],
            restored_preference="Türkçe",
        ),
        failure_knowledge=[first, repeated],
        learned_skill=dict(
            name=method["name"],
            observed_rss=rss,
            evidence=method["evidence_count"],
            denial=denied["state"],
        ),
        artifacts=dict(
            chart_sha256=chart["sha256"],
            transfer=transfer["state"],
            notification=notice[0]["message"],
        ),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "case",
        choices=[
            "source",
            "ocr",
            "speech",
            "spoken",
            "films",
            "hud",
            "staging",
            "live-fixture",
            "workflows",
        ],
    )
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    dest = args.destination
    dest.mkdir(parents=True, exist_ok=True)
    if args.case == "films":
        from ultimate_acceptance import run
        import ultimate_acceptance

        ultimate_acceptance.PROMPTS = [
            "18 saniyelik teleskop filmi oluştur",
            "24 saniyelik deniz feneri filmi oluştur",
            "18 saniyelik sis filmi oluştur",
        ]
        return run(dest, True, False)
    if args.case == "hud":
        from ultimate_hud import capture

        return capture(
            dest,
            ("evolution-health", "project-save", "schedule", "chart-export"),
            prepare=lambda p: done(p, "evolution-health", {}),
        )
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        p = Profile(folder / "profile")
        try:
            from evolution_live_fixture import exercise

            cases = {
                "live-fixture": lambda: exercise(p),
                "staging": lambda: staging(p, folder),
                "speech": speech,
                "spoken": lambda: spoken_task(p),
                "source": lambda: source(p, folder),
                "ocr": lambda: ocr(p, folder),
                "workflows": lambda: workflows(p, folder),
            }
            result = cases[args.case]()
        finally:
            p.db.close()
    with (dest / (args.case + ".json")).open("x", encoding="utf8") as out:
        json.dump(result, out, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    main()
