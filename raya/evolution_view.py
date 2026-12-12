"""Owner controls and read-only public Actions telemetry for REACTOR."""

from datetime import datetime
import os
import re
import subprocess
import sys
import threading

from . import autonomous as auto, engine
from .core import Profile


def synchronize(p):
    from .evolution_remote import github
    if not p.get("autonomy", "sync") or engine.config(p)["offline"]:
        return
    data = p.get("autonomy", "remote", {})
    if auto.now() - data.get("at", 0) < 600:
        return
    try:
        runs = github("/actions/workflows/autonomous.yml/runs?per_page=10", public=True)
        pulls = github("/pulls?state=all&per_page=50", public=True)
        rows = []
        for r in runs["workflow_runs"]:
            state = r["conclusion"] or r["status"]
            if type(r["id"]) is int and re.fullmatch("[a-z_]{1,32}", state):
                rows.append(dict(id=r["id"], state=state, at=r["created_at"][:20]))
        proposals = []
        for pr in pulls:
            if (pr["user"]["login"] == "github-actions[bot]" and
                    re.fullmatch("proposals/[0-9a-f]{32}", pr["head"]["ref"])
                    and re.fullmatch("[0-9a-f]{40}", pr["head"]["sha"])):
                proposals.append(dict(number=pr["number"], state=pr["state"], commit=pr["head"]["sha"]))
        data = dict(state=rows[0]["state"] if rows else "idle", runs=rows, pulls=proposals)
    except Exception:
        data.update(state="BLOCKED")
    if p.get("autonomy", "sync"):
        p.put("autonomy", "remote", dict(data, at=auto.now()))


def sync_async(p):
    directory = p.directory
    def worker():
        profile = Profile(directory)
        try:
            synchronize(profile)
        finally:
            profile.db.close()

    if p.get("autonomy", "sync") and not engine.config(p)["offline"]:
        threading.Thread(target=worker, daemon=True).start()


def panel(app, parent):
    import tkinter as tk
    from tkinter import ttk

    p = app.profile
    win = tk.Toplevel(parent)
    win.title("R.A.Y.A  ·  Otonom geliştirme")
    win.geometry("830x480")
    win.configure(bg="#092735")
    cfg = auto.config(p)
    level = tk.IntVar(win, value=cfg["level"])
    scope = tk.StringVar(win, value=" ".join(cfg.get("targets", ["weather"])))
    sync = tk.BooleanVar(win, value=bool(p.get("autonomy", "sync")))
    message = tk.StringVar(win)
    bar = ttk.Frame(win)
    bar.pack(fill="x", padx=10, pady=10)
    ttk.Label(bar, text="Kod düzeyi").pack(side="left")
    ttk.Combobox(bar, values=list(range(5)), width=3, textvariable=level, state="readonly").pack(side="left")
    ttk.Combobox(bar, values=("weather", "percent", "lines", "weather percent", "weather percent lines"),
                 width=23, textvariable=scope, state="readonly").pack(side="left", padx=5)

    def act(action):
        try:
            if action == "start":
                old = auto.config(p)
                limits = {k: old.get(k, v) for k, v in auto.DEFAULT.items()}
                auto.control(p, action, level.get(), scope.get().split(), **limits)
                if level.get():
                    subprocess.Popen([sys.executable, "-B", "-m", "raya.autonomous", "wait",
                                      "--profile", str(p.directory)], cwd=auto.code.ROOT,
                                     creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            else:
                auto.control(p, action)
            message.set("Yerel ayar kaydedildi. Sürekli çalışma için Zamanlayıcı kurulumu gerekir.")
        except (OSError, ValueError):
            message.set("Düzeyi, hedef yetkisini ve kurulum dizinini kontrol edin.")

    for title, action in (("Başlat", "start"), ("Duraklat", "pause"), ("Durdur", "stop")):
        ttk.Button(bar, text=title, command=lambda key=action: act(key)).pack(side="left")

    def toggle():
        p.put("autonomy", "sync", sync.get())
        sync_async(p)

    ttk.Checkbutton(win, text="GitHub sonuçlarını eşitle · Yerel denetimler Actions zamanlamasını değiştirmez",
                    command=toggle, variable=sync).pack(anchor="w", padx=10)
    ttk.Label(win, textvariable=message).pack(fill="x", padx=10)
    summary = ttk.Label(win)
    summary.pack(fill="x", padx=10, pady=6)
    tree = ttk.Treeview(win, columns=("state", "tests", "usage", "git"), style="Evolution.Treeview", height=9)
    for key, title, width in zip(("#0", "state", "tests", "usage", "git"),
                                  ("Görev", "Durum", "Geçen test", "Token / USD", "Commit veya PR"),
                                  (185, 120, 90, 110, 170)):
        tree.heading(key, text=title)
        tree.column(key, width=width)
    tree.pack(fill="both", expand=True, padx=10)
    details = {}
    tree.bind("<Double-1>", lambda e: app.operator.show(details[tree.focus()]) if tree.focus() in details else None)
    ttk.Label(win, text="Ayrıntılar için çift tıklayın. 0 Kapalı · 1 Analiz · 2 Test · 3 Commit · 4 PR taslağı").pack(
        fill="x", padx=10, pady=8)

    def refresh():
        data = auto.status(p)
        cfg = data["config"]
        jobs = sorted(data["jobs"], key=lambda j: j["updated"], reverse=True)
        remote = p.get("autonomy", "remote", {})
        due = datetime.fromtimestamp(cfg["due"]).strftime("%d.%m %H:%M") if cfg.get("due") else "ilk boşta"
        if cfg["state"] != "running":
            due = "—"
        state = remote.get("state", "—") if sync.get() and not engine.config(p)["offline"] else "çevrimdışı"
        last = next((j["resources"] for j in jobs if "resources" in j), {})
        stats = f"CPU %{last.get('cpu_percent', '—')} · İşçi RAM {last.get('ram_mb', '—')} MiB · Boş disk {last.get('disk_free_mb', '—')} MiB"
        summary.configure(text=f"Yerel {cfg['state']} · L{cfg['level']}     GitHub {state}     Sonraki kontrol {due}\n"
                          + stats + f"     Toplam {sum(j['tokens'] for j in jobs)} token / 0 USD")
        selected = tree.focus()
        tree.delete(*tree.get_children())
        details.clear()
        for job in jobs:
            key = job["id"]
            result = job.get("result") or job.get("baseline", {})
            passed = f"{result['total'] - result['failed']}/{result['total']}" if result else "—"
            kind = "Özellik" if job["kind"] == "feature" else "Onarım"
            tree.insert("", "end", iid=key, text=kind + " · " + job["target"],
                        values=(job["phase"], passed, f"{job['tokens']} / 0", job.get("commit", "")[:12]))
            details[key] = job
        for item in remote.get("pulls", []) + remote.get("runs", []):
            label = "PR #" + str(item["number"]) if "number" in item else "Actions " + str(item["id"])
            node = tree.insert("", "end", text=label, values=(item["state"], "—", "—", item.get("commit", "")[:12]))
            details[node] = item
        if selected in details:
            tree.focus(selected)
            tree.selection_set(selected)
        win.after(2500, refresh)

    refresh()
    sync_async(p)
