"""Capture only the new Studio panels from an empty profile, and sample idle resources."""

import argparse
import json
from pathlib import Path
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import psutil
from PIL import ImageGrab
from raya.core import Profile
from raya.workbench import open_panel
from raya.reactor.live_ui import LiveApp


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    dest = parser.parse_args().directory
    capture(dest, ("dashboard", "project-save", "camera", "agents", "memory-save"))


def capture(dest, pages, prepare=None):
    dest.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        p = Profile(tmp)
        app = LiveApp(p)
        proc = psutil.Process()
        try:
            app.root.update()
            app.navigate("İş Akışı")
            proc.cpu_percent()
            start = time.monotonic()
            app.root.after(2000, app.root.quit)
            app.root.mainloop()
            metrics = dict(
                idle_page="İş Akışı",
                idle_cpu_percent=proc.cpu_percent(),
                idle_seconds=round(time.monotonic() - start, 2),
                idle_rss_mib=round(proc.memory_info().rss / 1024**2, 2),
            )
            if prepare:
                prepare(p)
            for op in pages:
                start = time.perf_counter()
                open_panel(app, op)
                app.root.update_idletasks()
                metrics[op + "_open_ms"] = round(
                    1000 * (time.perf_counter() - start), 2
                )
                app.root.after(450, app.root.quit)
                app.root.mainloop()
                panel = app.canvas.children["workspace"]
                x, y = panel.winfo_rootx(), panel.winfo_rooty()
                ImageGrab.grab(
                    (x, y, x + panel.winfo_width(), y + panel.winfo_height())
                ).save(dest / (op + ".png"))
            (dest / "studio-timing.json").write_text(
                json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf8"
            )
        finally:
            app.close()
            p.db.close()


if __name__ == "__main__":
    main()
