"""User-reviewed read-only documentation retrieval and release candidate staging."""

import hashlib
import re
import tempfile
import urllib.request
from pathlib import Path
from .core import require
from .storage import child
from .learning import NoRedirect

DOCS = {
    "python-strings": "https://raw.githubusercontent.com/python/cpython/3.12/Doc/library/stdtypes.rst",
    "weather": "https://open-meteo.com/en/docs",
    "gemini-live": "https://raw.githubusercontent.com/googleapis/python-genai/main/google/genai/live.py",
    "tesseract": "https://raw.githubusercontent.com/tesseract-ocr/tesseract/main/README.md",
    "omniroute": "https://raw.githubusercontent.com/diegosouzapw/OmniRoute/v3.8.48/docs/reference/API_REFERENCE.md",
    "openai": "https://raw.githubusercontent.com/openai/openai-python/main/README.md",
}


def validate_args(op, a):
    if op == "official-doc":
        require(
            set(a) == {"topic"} and a["topic"] in DOCS,
            "Choose a supported official source",
        )
    elif op == "update-stage":
        require(
            set(a) == {"commit", "base"}
            and all(re.fullmatch("[0-9a-f]{40}", v) for v in a.values()),
            "Review exact revisions",
        )
    else:
        require(not a, "No arguments accepted")


def perform(p, op, a, check, emit):
    from . import engine, evolution
    from .development import git
    import zipfile

    check()
    if op == "official-doc":
        require(not engine.config(p)["offline"], "Enable reviewed network access")
        url = DOCS[a["topic"]]
        with urllib.request.build_opener(NoRedirect()).open(url, timeout=6) as stream:
            buf = bytearray()
            while block := stream.read(32768):
                check()
                buf.extend(block)
                require(len(buf) <= 512 * 1024, "Document exceeds research limit")
        txt = buf.decode("utf8")
        headings = [
            s.strip("# ")[:150]
            for s in txt.splitlines()
            if s.startswith("# ") or s.startswith("## ")
        ][:30]
        terms = [word for word in ("splitlines", "strip", "weather_code", "thunderstorm")
                 if word in txt.casefold()]
        data = dict(
            terms=terms,
            url=url,
            sha256=hashlib.sha256(buf).hexdigest(),
            headings=headings,
            bytes=len(buf),
            kind="untrusted reference",
        )
        with p.transaction():
            check()
            p.put("research_sources", a["topic"], data)
        return data
    repo = Path(__file__).resolve().parents[1]
    directory = child(p.directory, "update-stages", directory=True)
    directory.mkdir(mode=0o700, exist_ok=True)
    if op == "update-rollback":
        with p.transaction():
            check()
            stage = p.get("release_preview", "active")
            require(stage, "No staged release")
            p.drop("release_preview", "active")
            if stage.get("previous"):
                p.put("release_preview", "active", dict(commit=stage["previous"]))
            evolution.event(p, "release-preview", dict(state="rolled_back"))
        return dict(state="rolled_back")
    from .studio import epoch

    cfg = p.get("evolution", "config", {})
    require(
        cfg.get("level", 1) >= 4 and cfg.get("epoch") == epoch(p),
        "Release preparation requires reviewed level 4",
    )
    head = git(repo, "rev-parse", "HEAD").decode().strip()
    require(head == a["base"], "Running checkout changed")
    git(repo, "merge-base", "--is-ancestor", head, a["commit"])
    paths = git(repo, "diff", "--name-only", head, a["commit"]).decode().splitlines()
    # Only reviewed non-policy development targets may advance through this engine.
    require(
        all(
            path
            in (
                "development_targets/percent.py",
                "development_targets/nonempty_lines.py",
                "development_targets/distinct.py",
            )
            for path in paths
        ),
        "Protected production or policy file changed",
    )
    target = child(directory, a["commit"] + ".zip")
    entries = git(repo, "ls-tree", "-r", a["commit"]).decode().splitlines()
    require(len(entries) < 1500, "Unexpected release size")
    if not target.exists():
        import os

        with tempfile.TemporaryDirectory(dir=directory) as tmp:
            path = Path(tmp) / "release.zip"
            size = 0
            with zipfile.ZipFile(path, "x") as archive:
                for entry in entries:
                    check()
                    meta, name = entry.split("\t", 1)
                    mode, kind, sha = meta.split()
                    require(
                        mode in ("100644", "100755")
                        and kind == "blob"
                        and not Path(name).is_absolute()
                        and ".." not in Path(name).parts,
                        "Unsafe release entry",
                    )
                    length = int(git(repo, "cat-file", "-s", sha))
                    require(
                        length <= 32 * 1024**2 and size + length <= 150 * 1024**2,
                        "Release object size limit",
                    )
                    raw = git(repo, "cat-file", "blob", sha)
                    size += len(raw)
                    require(size < 150 * 1024**2, "Release staging limit")
                    require(
                        hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()
                        == sha,
                        "Git object digest mismatch",
                    )
                    archive.writestr(zipfile.ZipInfo(name), raw)
            with zipfile.ZipFile(path) as archive:
                require(not archive.testzip(), "Archive failed verification")
            require(len(list(directory.glob("*.zip"))) < 3, "Staging limit reached")
            check()
            os.link(path, target)
    # Re-verify existing archives against committed blobs on every preview.
    with zipfile.ZipFile(target) as archive:
        expected = {line.split("\t", 1)[1]: line.split()[2] for line in entries}
        require(
            len(archive.infolist()) == len(expected)
            and set(archive.namelist()) == set(expected),
            "Staged inventory mismatch",
        )
        for info in archive.infolist():
            check()
            require(info.file_size <= 32 * 1024**2, "Unexpected stage entry size")
            raw = archive.read(info)
            require(
                hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest()
                == expected[info.filename],
                "Staged content changed",
            )
    with target.open("rb") as f:
        checksum = hashlib.file_digest(f, "sha256").hexdigest()
    with p.transaction():
        check()
        old = p.get("release_preview", "active", {})
        p.put(
            "release_preview",
            "active",
            dict(commit=a["commit"], previous=old.get("commit"), sha256=checksum),
        )
        evolution.event(
            p,
            "release-preview",
            dict(state="staged", commit=a["commit"], sha256=checksum),
        )
    return dict(
        staged=a["commit"],
        sha256=checksum,
        changed=paths,
        profile_migration="none for allowed changes",
        production_install="manual",
    )
