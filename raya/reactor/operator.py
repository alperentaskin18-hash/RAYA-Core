"""Tk-owned review windows. Background workers receive data only."""

import json
import queue
from pathlib import Path
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import ttk
from .. import dialogs

from .. import engine
from ..core import Profile
from . import services


def execute(
    directory, ident, fingerprint, allow, out, stopping, muted=None, auto=False
):
    p = Profile(directory)
    try:

        def emit(delta):
            while not stopping.is_set():
                try:
                    out.put(("delta", delta), timeout=0.1)
                    break
                except queue.Full:
                    continue

        def preview(image):
            image = image.copy()
            image.thumbnail((480, 320))
            if not stopping.is_set() and out.qsize() < 2:
                out.put_nowait(("frame", image))

        emit.navigate = (
            lambda direction: out.put_nowait(("navigate", direction))
            if out.qsize() < 2
            else None
        )
        emit.review_local = lambda request: out.put(
            ("local-review", (ident, request)), timeout=1
        )

        def meter(state, level):
            if not stopping.is_set() and out.qsize() < 2:
                try:
                    out.put_nowait(("meter", (state, level)))
                except queue.Full:
                    pass

        emit.meter = meter
        emit.preview = preview
        emit.muted = muted
        with p.transaction():
            if auto:
                from ..interaction import automatic

                if not automatic(p, p.get("requests", ident)):
                    raise ValueError("Ön izin değişti; isteği yeniden inceleyin.")
            result = services.review(
                p,
                ident,
                fingerprint,
                allow and not stopping.is_set(),
                emit,
                stop=stopping,
            )
        value = services.visible(
            p, {k: result[k] for k in ("state", "result", "error") if k in result}
        )
        if not stopping.is_set():
            out.put(("result", value), timeout=2)
    except Exception as exc:
        if not stopping.is_set():
            out.put(("error", services.visible(p, str(exc))), timeout=2)
    finally:
        p.db.close()


class Operator:
    def __init__(self, app):
        self.a = app
        self.p = app.profile
        if self.p.get("autonomy", "sync"):
            from ..evolution_view import sync_async
            sync_async(self.p)
        self.window = None
        self.thread = None
        self.proc = None
        self.nested = None
        self.output = queue.Queue(maxsize=64)
        self.stopping = threading.Event()
        self.muted = threading.Event()
        self.active = None
        from collections import deque

        self.presented = deque(maxlen=128)
        self.receipt_cursor = self.p.db.execute(
            "SELECT coalesce(max(rowid),0) FROM objects WHERE kind='requests'"
        ).fetchone()[0]
        self.capture_indicator = None
        self.hidden_preview = None
        self.owned = set()
        self.log = ""
        self.details = ""
        self.timer = None
        self.done = None
        self.existing_request = None
        self.control_command = None

    def show(self, value, append=False):
        from ..presentation import describe

        if not isinstance(value, str):
            if self.window is not None and self.window.winfo_exists():
                for name in ("artifact", "retrylive"):
                    previous = self.window.children.get(name)
                    if previous is not None:
                        previous.destroy()
            self.details = json.dumps(
                services.visible(self.p, value), ensure_ascii=False, indent=2
            )[:65536]
        text = value if isinstance(value, str) else describe(value)
        if isinstance(value, dict) and value.get("error"):
            from ..presentation import explain

            text = explain(str(value["error"]))
        self.log = services.visible(
            self.p, (self.log + ("" if append else "\n") + text)[-65536:]
        )
        if self.window is None or not self.window.winfo_exists():
            self.window = ttk.Frame(self.a.root, name="results", padding=6)
            self.window.place(
                relx=0.5, rely=0.08, relwidth=0.70, relheight=0.5, anchor="n"
            )
            header = ttk.Frame(self.window)
            header.pack(fill="x")
            ttk.Label(header, text="Konuşma ve işlem sonuçları").pack(side="left")
            ttk.Button(header, text="Gizle", command=self.window.place_forget).pack(
                side="right"
            )
            self.box = tk.Text(self.window, wrap="word", width=80, height=5)
            self.box.pack(fill="both", expand=True)

            def details():
                raw = tk.Toplevel(self.window)
                raw.title("Teknik ayrıntılar")
                area = tk.Text(raw, wrap="word")
                area.pack(fill="both", expand=True)
                area.insert("1.0", self.details)
                area.configure(state="disabled")

            ttk.Button(self.window, text="Teknik ayrıntılar", command=details).pack()

            def mute():
                if self.muted.is_set():
                    self.muted.clear()
                    self.mute_button.configure(text="Canlı mikrofonu sustur")
                else:
                    self.muted.set()
                    self.mute_button.configure(text="Mikrofonu aç")

            self.mute_button = ttk.Button(
                self.window, text="Canlı mikrofonu sustur", command=mute
            )
            self.mute_button.pack()
            self.progress = ttk.Label(self.window, text="")
            self.progress.pack()
            ttk.Button(
                self.window, text="İsteği iptal et", command=self.cancel_active
            ).pack()
        if not self.window.winfo_manager():
            self.window.place(
                relx=0.5, rely=0.08, relwidth=0.70, relheight=0.5, anchor="n"
            )
        self.window.lift()
        self.box.configure(state="normal")
        self.box.delete("1.0", "end")
        self.box.insert("1.0", self.log)
        self.box.see("end")
        self.box.configure(state="disabled")

    def error(self, exc):
        from ..presentation import explain

        raw = str(services.visible(self.p, str(exc)))
        self.show({"error": raw})
        self.a.toast(explain(raw))

    def submit(self, text):
        if self.active and text.strip().casefold() in (
            "son çıktıyı masaüstüne kaydet",
            "save last output to my desktop",
        ):
            self.error("Etkin işlem tamamlandığında ilgili çıktıyı seçin.")
            return
        try:
            with self.p.transaction():
                result = services.command(self.p, text)
            if isinstance(result, dict) and result.get("state") == "pending":
                self.track(result)
                self.show("Siz: " + text)
                self.offer(result)
            else:
                self.show(services.visible(self.p, result))
        except (ValueError, OSError, RuntimeError) as e:
            self.error(e)

    def offer(self, req):
        from ..interaction import automatic

        if not self.thread and not self.proc and automatic(self.p, req):
            self.active = req["id"]
            self.thread = threading.Thread(
                target=execute,
                args=(
                    self.p.directory,
                    req["id"],
                    req["digest"],
                    True,
                    self.output,
                    self.stopping,
                    self.muted,
                    True,
                ),
                name="reactor-scoped",
            )
            self.thread.start()
            self.schedule()
        else:
            self.inspect(req["id"])

    def track(self, result):
        if isinstance(result, dict):
            for r in (result, result.get("approval")):
                if isinstance(r, dict) and r.get("id") and r.get("state") == "pending":
                    if r["id"] != self.existing_request:
                        self.owned.add(r["id"])

    def inspect(self, ident, parent_session=None):
        req = self.p.get("requests", ident)
        if not req:
            return
        if services.protected(self.p, req):
            self.a.toast("Korunan içerik: inceleme engellendi.")
            return
        dlg = tk.Toplevel(self.a.root)
        dlg.title("İstek incelemesi")
        view = tk.Text(dlg, width=86, height=24, wrap="word")
        view.pack(fill="both", expand=True)
        from ..presentation import describe

        # Keep the exact reviewed payload and digest available in both views.
        view.insert(
            "1.0",
            describe(
                {
                    k: req[k]
                    for k in (
                        "operation",
                        "destination",
                        "permissions",
                        "request_id",
                        "digest",
                    )
                }
            )
            + "\n\n"
            + json.dumps(req["content"], ensure_ascii=False, indent=2),
        )

        def raw():
            view.configure(state="normal")
            view.delete("1.0", "end")
            view.insert("1.0", json.dumps(req, ensure_ascii=False, indent=2))
            view.configure(state="disabled")

        ttk.Button(dlg, text="Teknik ayrıntılar", command=raw).pack()
        view.configure(state="disabled")

        from ..interaction import repeatable, chat_scope, settings
        from ..studio import epoch

        repeat = tk.BooleanVar(dlg, value=False)
        if (
            req["state"] == "pending"
            and settings(self.p)["mode"] != "MANUEL"
            and repeatable(req)
        ):
            ttk.Checkbutton(
                dlg, text="Aynı metin, rota ve bütçeye tekrar izin ver", variable=repeat
            ).pack()

        def choose(allow):
            if parent_session is not None:
                from ..live_session import LOCAL_TASKS

                parent = self.p.get("requests", parent_session, {})
                if (
                    self.active != parent_session
                    or parent.get("state") != "in_progress"
                    or parent.get("destination") != "gemini-live"
                    or self.nested is not None
                    or req["operation"] != "studio"
                    or req["destination"] not in LOCAL_TASKS.values()
                ):
                    return self.a.toast(
                        "Canlı oturum etkin değil veya başka bir inceleme sürüyor."
                    )
                dlg.destroy()
                self.nested = threading.Thread(
                    target=review_local,
                    args=(
                        self.p.directory,
                        ident,
                        req["digest"],
                        allow,
                        self.output,
                        self.stopping,
                    ),
                    name="reactor-live-local",
                )
                self.nested.start()
                return
            if self.thread or self.proc:
                return self.a.toast("Önce çalışan işlemi tamamlayın.")
            if allow and repeat.get() and repeatable(req):
                with self.p.transaction():
                    from ..evolution import trim

                    trim(self.p, "chat_grants", 63)
                    self.p.put("chat_grants", chat_scope(self.p, req), epoch(self.p))
            dlg.destroy()
            self.active = ident
            if (
                allow
                and req["operation"] == "studio"
                and req["destination"] in ("screen", "ocr")
                and req["content"].get("hide_hud")
            ):
                indicator = tk.Toplevel(self.a.root)
                indicator.title("R.A.Y.A · Ekran yakalama")
                indicator.attributes("-topmost", True)
                ttk.Button(
                    indicator,
                    text="Ekran yakalama · Durdur",
                    command=self.cancel_active,
                ).pack()
                indicator.protocol("WM_DELETE_WINDOW", self.cancel_active)
                self.capture_indicator = indicator
                self.a.root.withdraw()
                indicator.deiconify()
                indicator.update_idletasks()
            self.thread = threading.Thread(
                target=execute,
                args=(
                    self.p.directory,
                    ident,
                    req["digest"],
                    allow,
                    self.output,
                    self.stopping,
                    self.muted,
                ),
                name="reactor-approval",
            )
            self.thread.start()
            self.schedule()

        if req["state"] == "pending":
            ttk.Button(dlg, text="Onayla", command=lambda: choose(True)).pack(
                side="left"
            )
            ttk.Button(dlg, text="Reddet", command=lambda: choose(False)).pack(
                side="left"
            )
        if req["state"] == "in_progress" and req["operation"] in (
            "studio",
            "ai-generate",
        ):

            def interrupt():
                with self.p.transaction():
                    result = services.cancel(self.p, ident)
                dlg.destroy()
                self.show(result["state"])

            ttk.Button(dlg, text="Üretimi iptal et", command=interrupt).pack(
                side="left"
            )
        ttk.Button(dlg, text="Kapat", command=dlg.destroy).pack(side="right")

    def cancel_active(self):
        if self.active:
            try:
                with self.p.transaction():
                    result = services.cancel(self.p, self.active)
                self.show(result["state"])
            except ValueError as e:
                self.error(e)

    def control(self, cmd, params, done=None):
        if self.proc or self.thread:
            return self.a.toast("Önce çalışan işlemi tamamlayın.")
        if services.protected(self.p, params):
            return self.a.toast("Korunan veri")
        # Core CLI owns a separate profile connection and never touches this Tk interpreter.
        self.control_command = cmd
        self.existing_request = (
            self.p.get("dev_tasks", params.get("id", ""), {}).get("request")
            if cmd == "dev-step"
            else None
        )
        package_root = Path(__file__).resolve().parents[2]
        self.proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "raya",
                "--profile",
                str(self.p.directory),
                cmd,
                "-",
            ],
            cwd=package_root,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self.done = done
        self.thread = threading.Thread(
            target=collect,
            args=(self.proc, params, self.output),
            name="reactor-control",
        )
        self.thread.start()
        self.schedule()

    def completed_elsewhere(self):
        from ..presentation import preview

        rows = self.p.db.execute(
            "SELECT rowid,name,value FROM objects WHERE kind='requests' AND rowid>? ORDER BY rowid LIMIT 16",
            (self.receipt_cursor,),
        ).fetchall()
        for rowid, ident, value in rows:
            self.receipt_cursor = rowid
            if ident == self.active or ident in self.owned or ident in self.presented:
                continue
            req = json.loads(value)
            if req["state"] not in {"completed", "failed", "denied", "cancelled"}:
                continue
            self.show(
                services.visible(
                    self.p,
                    {
                        k: req[k]
                        for k in ("state", "destination", "result", "error")
                        if k in req
                    },
                )
            )
            try:
                preview(self.a, req)
            except (ValueError, OSError) as exc:
                self.error(exc)

    def schedule(self):
        self.timer = self.a.root.after(30, self.poll)

    def poll(self):
        self.timer = None
        for _ in range(32):
            try:
                kind, value = self.output.get_nowait()
            except queue.Empty:
                break
            if kind == "meter":
                self.a.voice_changed(value[0])
                self.a.draw_ring(value[1])
            elif kind == "local-review":
                parent, receipt = value
                self.owned.add(receipt)
                if self.active == parent:
                    self.inspect(receipt, parent_session=parent)
            elif kind == "local-result":
                receipt, outcome = value
                self.presented.append(receipt)
                self.show(outcome)
                self.owned.discard(receipt)
                from ..presentation import preview

                try:
                    preview(self.a, self.p.get("requests", receipt, {}))
                except (ValueError, OSError) as exc:
                    self.error(exc)
            elif kind == "navigate":
                from .raya_hud import NAV

                names = [row[0] for row in NAV]
                self.a.navigate(
                    names[
                        (names.index(self.a.selected) + (1 if value == "next" else -1))
                        % len(names)
                    ]
                )
            elif kind == "frame":
                from PIL import ImageTk

                panel = self.a.root.children.get("studio_preview")
                request_id = self.active
                if request_id is None or request_id == self.hidden_preview:
                    continue
                if panel is not None and panel.request_id != request_id:
                    panel.destroy()
                    panel = None
                if panel is None:
                    panel = tk.Toplevel(self.a.root, name="studio_preview")
                    panel.request_id = request_id
                    panel.title("Yerel önizleme")
                    ttk.Label(panel, name="image").pack()

                    def dismiss(token=request_id, window=panel):
                        self.hidden_preview = token
                        if (
                            self.active == token
                            and self.p.get("requests", token, {}).get("state")
                            == "in_progress"
                        ):
                            self.cancel_active()
                        window.destroy()

                    ttk.Button(panel, text="Önizlemeyi kapat", command=dismiss).pack()
                    panel.protocol("WM_DELETE_WINDOW", dismiss)
                label = panel.children["image"]
                label.image = ImageTk.PhotoImage(value, master=panel)
                label.configure(image=label.image)
            elif kind == "delta":
                import re

                match = re.fullmatch(r"(\d+) / (\d+) s\s*", str(value))
                if match and self.window and self.window.winfo_exists():
                    progress, total = map(int, match.groups())
                    self.progress.configure(
                        text=f"Üretim · {progress}/{total} s · %{round(progress * 100 / max(1, total))}"
                    )
                else:
                    self.show(value, True)
            elif kind == "error":
                self.error(value)
            else:
                if self.active:
                    self.presented.append(self.active)
                self.track(value)
                value = services.visible(self.p, value)
                if self.done:
                    self.show(value)
                    self.done(value)
                else:
                    self.show(value)
                    if self.active:
                        from ..presentation import preview

                        try:
                            preview(self.a, self.p.get("requests", self.active, {}))
                        except (OSError, ValueError) as exc:
                            self.error(exc)
                    if (
                        self.active
                        and isinstance(value, dict)
                        and value.get("state") == "completed"
                        and isinstance(value.get("result"), dict)
                        and value["result"].get("file")
                    ):
                        req = self.p.get("requests", self.active)
                        if req and req["operation"] == "studio":
                            preference = self.p.get(
                                "output_locations",
                                req["destination"],
                                self.p.get("output_locations", "default", "exports"),
                            )
                            destination = req["content"].get("destination", "exports")
                            if destination == "exports":
                                destination = preference
                            if destination != "exports":
                                from ..files import proposal

                                try:
                                    with self.p.transaction():
                                        transfer = proposal(
                                            self.p,
                                            "file-copy",
                                            destination,
                                            value["result"]["file"],
                                            source_sha256=value["result"].get("sha256"),
                                        )
                                    self.track(transfer)
                                    self.inspect(transfer["id"])
                                except (ValueError, OSError) as exc:
                                    self.error(exc)
        if self.nested and not self.nested.is_alive():
            self.nested.join()
            self.nested = None
        if self.nested or (
            self.thread and (self.thread.is_alive() or not self.output.empty())
        ):
            self.schedule()
        else:
            if (
                self.active
                and self.p.get("requests", self.active, {}).get("state") != "pending"
            ):
                self.owned.discard(self.active)
            if self.capture_indicator:
                self.capture_indicator.destroy()
                self.capture_indicator = None
                self.a.root.deiconify()
            if self.active:
                r = self.p.get("requests", self.active, {})
                if r.get("destination") == "gemini-live":
                    self.a.voice_changed("Error" if r["state"] == "failed" else "Idle")
                    self.a.draw_ring(0)
            self.thread = self.proc = self.active = self.done = (
                self.existing_request
            ) = None
            self.a.refresh_data(force=True)

    def choose(self, title, entries, callback):
        if not entries:
            return self.a.toast("Kayıt bulunmuyor.")
        dlg = tk.Toplevel(self.a.root)
        dlg.title(title)
        listing = tk.Listbox(dlg, width=84, height=14, exportselection=False)
        listing.pack(fill="both", expand=True)
        for key, label in entries:
            listing.insert("end", label)

        def select(*_):
            picked = listing.curselection()
            if picked:
                key = entries[picked[0]][0]
                dlg.destroy()
                callback(key)

        listing.bind("<Double-1>", select)
        ttk.Button(dlg, text="Seç", command=select).pack()

    def skill(self, key):
        arg = dialogs.askstring("Yetenek girdisi", key, parent=self.a.root)
        if arg is not None:
            self.submit("/çalıştır " + key + " " + arg)

    def manage(self, kind, ident):
        if kind == "requests":
            return self.inspect(ident)
        dlg = tk.Toplevel(self.a.root)
        dlg.title("Görev • " + ident)
        record = self.p.get(kind, ident)
        ttk.Label(
            dlg,
            text=services.visible(
                self.p, record.get("title") or record.get("reason") or ident
            ),
            wraplength=500,
        ).pack()

        def run(cmd):
            if cmd in (
                "dev-rollback",
                "dev-cancel",
                "goal-state",
            ) and not dialogs.askyesno("İşlem onayı", cmd + " • " + ident, parent=dlg):
                return
            dlg.destroy()
            self.control(
                cmd,
                {"goal": ident, "state": "cancelled"}
                if cmd == "goal-state"
                else {"id": ident},
            )

        buttons = []
        if kind == "goals":
            if record["state"] != "cancelled":
                buttons.append(("İptal", "goal-state"))
        else:
            phase = record["phase"]
            if phase in (
                "planning",
                "paused",
                "repair",
                "plan_approval",
                "patch_approval",
            ):
                buttons.append(("İlerle", "dev-step"))
            if phase == "review":
                buttons.append(("İncele", "dev-review"))
            if phase not in ("rolled_back", "cancelled", "proposed"):
                buttons.append(("İptal", "dev-cancel"))
            if phase != "rolled_back":
                buttons.append(("Geri al", "dev-rollback"))
        for label, cmd in buttons:
            ttk.Button(dlg, text=label, command=lambda c=cmd: run(c)).pack(side="left")

    def close(self):
        self.stopping.set()
        if self.timer:
            self.a.root.after_cancel(self.timer)
        # Let local transactions finish and collect their exact proposal IDs.
        # Interrupt long discovery/authorization waits without touching other requests.
        if (
            self.proc
            and self.proc.poll() is None
            and self.control_command
            in {"cloud-discover", "cloud-quota", "cloud-login", "cloud-google-login"}
        ):
            self.proc.terminate()
        if self.active:
            with self.p.transaction():
                r = self.p.get("requests", self.active)
                if (
                    r
                    and r["operation"] == "ai-generate"
                    and r["state"] in ("pending", "in_progress")
                ):
                    engine.cancel(self.p, self.active)
        if self.thread:
            self.thread.join()
        if self.nested:
            self.nested.join()
        while not self.output.empty():
            kind, value = self.output.get_nowait()
            if kind == "result":
                self.track(value)
            elif kind == "local-review":
                self.owned.add(value[1])
        with self.p.transaction():
            for i in self.owned:
                r = self.p.get("requests", i)
                if r and r["state"] == "pending":
                    services.cancel(self.p, i)


def review_local(directory, ident, fingerprint, allow, out, stop):
    """The separately approved host operation has its own connection and no Tk objects."""
    p = Profile(directory)
    try:
        with p.transaction():
            r = services.review(
                p, ident, fingerprint, allow and not stop.is_set(), None, stop=stop
            )
        outcome = services.visible(
            p, {k: r[k] for k in ("state", "result", "error") if k in r}
        )
    except Exception as exc:
        outcome = {"error": services.visible(p, str(exc))}
    finally:
        p.db.close()
    while not stop.is_set():
        try:
            out.put(("local-result", (ident, outcome)), timeout=0.1)
            break
        except queue.Full:
            continue


def collect(proc, params, out):
    try:
        stdout, stderr = proc.communicate(json.dumps(params).encode())
        if proc.returncode:
            out.put(("error", stderr.decode("utf8", "replace")[:1000]))
        else:
            out.put(("result", json.loads(stdout)))
    except (ValueError, OSError) as e:
        out.put(("error", str(e)))
