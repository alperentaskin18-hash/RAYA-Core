"""Generate selected bundled original demos in a disposable reviewed Core profile."""

import argparse
import json
from pathlib import Path
import shutil
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from raya import studio
from raya.core import Profile, decide


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["stickman", "shorts", "cinema"])
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    cfg = studio.CATALOG[args.operation][2]
    args.directory.mkdir(parents=True, exist_ok=True)
    dest = args.directory / (cfg["name"] + ".mp4")
    if dest.exists():
        parser.error("choose an empty destination")
    with tempfile.TemporaryDirectory() as tmp:
        p = Profile(tmp)
        try:
            with p.transaction():
                r = studio.plan(p, args.operation, cfg)
            start = time.monotonic()
            # This command approves only the built-in local render in this new profile.
            with p.transaction():
                out = decide(p, r["id"], r["digest"], True)
            if out["state"] != "completed":
                raise RuntimeError(out.get("error", out["state"]))
            report = dict(
                out["result"], render_seconds=round(time.monotonic() - start, 2)
            )
            with (
                (p.directory / "exports" / dest.name).open("rb") as src,
                dest.open("xb") as dst,
            ):
                shutil.copyfileobj(src, dst)
            dest.with_suffix(".json").write_text(json.dumps(report, indent=2) + "\n")
            print(report)
        finally:
            p.db.close()


if __name__ == "__main__":
    main()
