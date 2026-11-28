"""Reviewed, single-target desktop observations and individual input events."""

import ctypes
import hashlib
import os
import subprocess
import time
from .core import require, text_field


def validate_args(op, a):
    if op == "displays":
        require(not a, "unexpected arguments")
        return
    if op in ("screen", "ocr"):
        require(
            {"monitor", "box"}
            <= a.keys()
            <= {"monitor", "box", "target", "hide_hud", "language"}
            and type(a.get("hide_hud", False)) is bool
            and a.get("language", "eng") in ("tur", "eng", "tur+eng")
            and type(a["monitor"]) is int
            and 1 <= a["monitor"] <= 32,
            "monitor required",
        )
        if "target" in a:
            target = a["target"]
            require(
                isinstance(target, dict)
                and set(target) == {"id", "title"}
                and type(target["id"]) is int
                and target["id"] > 0,
                "Invalid target ID",
            )
            text_field(target["title"], "window title", 256)
        box = a["box"]
        require(
            isinstance(box, list)
            and len(box) == 4
            and all(type(i) is int for i in box),
            "invalid region",
        )
        x, y, w, h = box
        require(
            min(x, y) >= 0 and min(w, h) > 0 and w * h <= 4_000_000,
            "invalid capture area",
        )
        return
    require(
        a.keys() == {"window", "window_id", "action", "x", "y"}
        and a["action"]
        in ("move", "click", "scroll-up", "scroll-down", "Left", "Right", "Up", "Down"),
        "unsupported input",
    )
    require(
        type(a["window_id"]) is int and a["window_id"] > 0,
        "select an observed window ID",
    )
    text_field(a["window"], "exact window title", 256)
    require(
        all(type(a[i]) is int and abs(a[i]) <= 65535 for i in ("x", "y")),
        "invalid physical coordinates",
    )


def window_state():
    if os.name == "nt":
        from ctypes import wintypes as t

        user = ctypes.windll.user32
        user.GetForegroundWindow.restype = t.HWND
        active = user.GetForegroundWindow()
        windows = []

        @ctypes.WINFUNCTYPE(t.BOOL, t.HWND, t.LPARAM)
        def visit(hwnd, _):
            title = ctypes.create_unicode_buffer(257)
            user.GetWindowTextW(t.HWND(hwnd), title, 257)
            rect = t.RECT()
            if (
                title.value
                and user.IsWindowVisible(t.HWND(hwnd))
                and user.GetWindowRect(t.HWND(hwnd), ctypes.byref(rect))
            ):
                windows.append(
                    dict(
                        id=hwnd,
                        title=title.value,
                        active=hwnd == active,
                        box=[rect.left, rect.top, rect.right, rect.bottom],
                    )
                )
            return len(windows) < 256

        user.EnumWindows(visit, 0)
        return windows
    from Xlib import display, error

    d = display.Display()
    try:
        root = d.screen().root
        clients = root.get_full_property(d.intern_atom("_NET_CLIENT_LIST"), 0)
        wins = (
            [d.create_resource_object("window", int(i)) for i in clients.value[:256]]
            if clients
            else root.query_tree().children[:256]
        )
        focus = d.get_input_focus().focus
        active = set()
        while (
            hasattr(focus, "query_tree")
            and focus.id != root.id
            and focus.id not in active
        ):
            active.add(focus.id)
            focus = focus.query_tree().parent
        rows = []
        for w in wins:
            try:
                title = w.get_wm_name()
                if not title or w.get_attributes().map_state != 2:
                    continue
                pos = root.translate_coords(w, 0, 0)
                g = w.get_geometry()
                rows.append(
                    dict(
                        id=w.id,
                        title=str(title)[:256],
                        active=w.id in active,
                        box=[pos.x, pos.y, pos.x + g.width, pos.y + g.height],
                    )
                )
            except error.XError:
                continue
        return rows
    finally:
        d.close()


def under_pointer(token, x, y):
    if os.name == "nt":
        from ctypes import wintypes as wt

        user = ctypes.windll.user32
        user.WindowFromPoint.argtypes = [wt.POINT]
        user.WindowFromPoint.restype = wt.HWND
        user.GetAncestor.argtypes = [wt.HWND, wt.UINT]
        user.GetAncestor.restype = wt.HWND
        return user.GetAncestor(user.WindowFromPoint(wt.POINT(x, y)), 2) == token
    from Xlib import display

    d = display.Display()
    try:
        window = d.screen().root
        for _ in range(32):
            if window.id == token:
                return True
            window = window.query_pointer().child
            if not hasattr(window, "id"):
                break
        return False
    finally:
        d.close()


def perform(p, op, a, check, emit):
    from mss import mss
    from PIL import Image

    if os.name == "nt":
        # mss and pynput must use the same physical coordinates on mixed-DPI monitors.
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    check()
    with mss() as screen:
        monitors = screen.monitors[1:]
        if op == "displays":
            return {"monitors": monitors, "windows": window_state()}
        if op in ("screen", "ocr"):
            require(a["monitor"] <= len(monitors), "monitor disconnected")
            m = monitors[a["monitor"] - 1]
            x, y, w, h = a["box"]
            require(
                x + w <= m["width"] and y + h <= m["height"], "region outside monitor"
            )

            def selected():
                if "target" not in a:
                    return True
                t = a["target"]
                left = m["left"] + x
                top = m["top"] + y
                return any(
                    row["active"]
                    and row["id"] == t["id"]
                    and row["title"] == t["title"]
                    and row["box"][0] <= left
                    and row["box"][1] <= top
                    and row["box"][2] >= left + w
                    and row["box"][3] >= top + h
                    for row in window_state()
                )

            deadline = time.monotonic() + 5
            while not selected():
                check()
                require(
                    time.monotonic() < deadline,
                    "Focus the selected window in its reviewed region",
                )
                time.sleep(0.05)
            check()
            shot = screen.grab(
                dict(left=m["left"] + x, top=m["top"] + y, width=w, height=h)
            )
            require(selected(), "Target changed during capture")
            im = Image.frombytes("RGB", (w, h), shot.rgb)
            result = {"size": [w, h], "sha256": hashlib.sha256(shot.rgb).hexdigest()}
            if op == "ocr":
                from .document_ocr import recognize

                result.update(recognize(im, a.get("language", "eng"), check, profile=p))
                from .reactor.services import protected

                require(
                    not protected(p, result["text"]), "Protected text in OCR result"
                )
            elif emit and hasattr(emit, "preview"):
                emit.preview(im)
            check()
            return result
        from pynput import keyboard, mouse

        x, y = a["x"], a["y"]
        deadline = time.monotonic() + 5
        while not any(
            r["active"] and r["id"] == a["window_id"] and r["title"] == a["window"]
            for r in window_state()
        ):
            check()
            require(
                time.monotonic() < deadline,
                "reviewed window did not receive focus within five seconds",
            )
            time.sleep(0.08)

        def target():
            rows = [
                r
                for r in window_state()
                if r["active"]
                and r["id"] == a["window_id"]
                and r["title"] == a["window"]
            ]
            require(len(rows) == 1, "focus the reviewed window before executing")
            l, t, r, b = rows[0]["box"]
            require(l <= x < r and t <= y < b, "point outside reviewed window")
            return rows[0]["id"]

        display = next(
            (
                m
                for m in monitors
                if m["left"] <= x < m["left"] + m["width"]
                and m["top"] <= y < m["top"] + m["height"]
            ),
            None,
        )
        require(display, "point is outside connected displays")
        left = max(display["left"], x - 24)
        top = max(display["top"], y - 24)
        region = dict(
            left=left,
            top=top,
            width=min(48, display["left"] + display["width"] - left),
            height=min(48, display["top"] + display["height"] - top),
        )

        def sample():
            return hashlib.sha256(screen.grab(region).rgb).hexdigest()

        token = target()
        before = sample()
        check()
        pointer = mouse.Controller()
        if a["action"] in ("move", "click", "scroll-up", "scroll-down"):
            pointer.position = (x, y)
            require(
                tuple(pointer.position) == (x, y) and target() == token,
                "target changed",
            )
            if a["action"] != "move":
                require(
                    under_pointer(token, x, y),
                    "another window covers the reviewed point",
                )
                check()
                if a["action"] == "click":
                    pointer.click(mouse.Button.left)
                else:
                    pointer.scroll(0, 1 if a["action"] == "scroll-up" else -1)
        else:
            check()
            keyboard.Controller().tap(getattr(keyboard.Key, a["action"].lower()))
        after = sample()
        return {
            "region": region,
            "before_sha256": before,
            "after_sha256": after,
            "visible_change": after != before,
            "pointer": list(pointer.position),
            "target_still_active": any(
                r["id"] == token and r["active"] for r in window_state()
            ),
        }


def selected_region(inventory, window_id):
    """Bind a whole visible window to one monitor in observation coordinates."""
    row = next((r for r in inventory["windows"] if r["id"] == window_id), None)
    require(row, "Window missing from observation")
    x, y, right, bottom = row["box"]
    for index, m in enumerate(inventory["monitors"], 1):
        if (
            m["left"] <= x
            and m["top"] <= y
            and right <= m["left"] + m["width"]
            and bottom <= m["top"] + m["height"]
        ):
            return dict(
                monitor=index,
                box=[x - m["left"], y - m["top"], right - x, bottom - y],
                target={"id": row["id"], "title": row["title"]},
            )
    raise ValueError("Window spans monitors; select a bounded region instead")
