"""Bounded desktop sequences plus foreground-verified Windows Notepad editing."""

import ctypes
import os
from pathlib import Path
import time
from .core import require, text_field
from . import computer


def validate_args(op, a):
    require(
        set(a) == {"window", "window_id", "steps"}
        and type(a["window_id"]) is int
        and a["window_id"] > 0,
        "Exact window identity required",
    )
    text_field(a["window"], "window title", 256)
    require(
        isinstance(a["steps"], list) and 1 <= len(a["steps"]) <= 8,
        "Choose 1–8 reviewed steps",
    )
    for step in a["steps"]:
        require(isinstance(step, dict) and "action" in step, "Missing action")
        action = step["action"]
        if action in ("type", "select-all", "focus"):
            require(
                set(step) == ({"action", "text"} if action == "type" else {"action"}),
                "Invalid window action",
            )
            if action == "type":
                text_field(step["text"], "plain text", 256)
                require(step["text"].isprintable(), "Printable text only")
            if action in ("type", "select-all"):
                require(len(a["steps"]) == 1, "Review each editor change separately")
        else:
            if action == "click":
                require(len(a["steps"]) == 1, "Review each click separately")
            computer.validate_args(
                "input", dict(step, window=a["window"], window_id=a["window_id"])
            )


def target(a, active=False):
    match = next(
        (
            r
            for r in computer.window_state()
            if r["id"] == a["window_id"]
            and r["title"] == a["window"]
            and (not active or r["active"])
        ),
        None,
    )
    require(match, "Reviewed window missing, moved focus or changed title")
    return match


def focus(a, check):
    token = target(a)["id"]
    if os.name == "nt":
        from ctypes import wintypes as w

        require(
            ctypes.windll.user32.SetForegroundWindow(w.HWND(token)),
            "Windows refused focus; select the window manually",
        )
    else:
        from Xlib import display, X, protocol

        d = display.Display()
        try:
            root = d.screen().root
            event = protocol.event.ClientMessage(
                window=token,
                client_type=d.intern_atom("_NET_ACTIVE_WINDOW"),
                data=(32, [2, X.CurrentTime, 0, 0, 0]),
            )
            root.send_event(
                event, event_mask=X.SubstructureRedirectMask | X.SubstructureNotifyMask
            )
            d.flush()
        finally:
            d.close()
    end = time.monotonic() + 1
    while time.monotonic() < end:
        check()
        if any(
            r["id"] == token and r["active"] and r["title"] == a["window"]
            for r in computer.window_state()
        ):
            return {"active": True}
        time.sleep(0.05)
    raise ValueError("Window manager did not confirm the switch")


def edit(a, step, check):
    require(
        os.name == "nt", "Verified text insertion currently requires Windows Notepad"
    )
    import psutil
    from ctypes import wintypes as w

    user = ctypes.windll.user32
    token = w.HWND(target(a, True)["id"])
    pid = w.DWORD()
    thread = user.GetWindowThreadProcessId(token, ctypes.byref(pid))
    proc = psutil.Process(pid.value)
    exe = Path(proc.exe()).resolve()
    system = Path(os.environ["SystemRoot"]).resolve()
    allowed = {
        system / "notepad.exe",
        system / "System32" / "notepad.exe",
        system / "SysWOW64" / "notepad.exe",
    }
    app_root = Path(os.environ["ProgramFiles"]) / "WindowsApps"
    packaged = (
        exe.is_relative_to(app_root)
        and exe.relative_to(app_root).parts[0].startswith("Microsoft.WindowsNotepad_")
        and exe.name.lower() == "notepad.exe"
    )
    require(exe in allowed or packaged, "Choose Microsoft Notepad")

    class Info(ctypes.Structure):
        _fields_ = [
            ("cbSize", w.DWORD),
            ("flags", w.DWORD),
            *(
                (k, w.HWND)
                for k in ("active", "focus", "capture", "menu", "move", "caret")
            ),
            ("rect", w.RECT),
        ]

    info = Info()
    info.cbSize = ctypes.sizeof(info)
    require(
        user.GetGUIThreadInfo(thread, ctypes.byref(info))
        and info.active == token.value
        and info.focus,
        "Notepad editing control is not focused",
    )
    buf = ctypes.create_unicode_buffer(128)
    hwnd = w.HWND(info.focus)
    user.GetClassNameW(hwnd, buf, 128)
    require(
        buf.value.lower() in ("edit", "richeditd2dpt", "richedit50w")
        and user.IsChild(token, hwnd),
        "Focus the Notepad document itself",
    )

    def send(msg, lparam=0, wparam=0):
        result = ctypes.c_size_t()
        ok = user.SendMessageTimeoutW(
            hwnd,
            msg,
            ctypes.c_size_t(wparam),
            ctypes.c_ssize_t(lparam),
            2,
            500,
            ctypes.byref(result),
        )
        require(ok, "Notepad timed out")
        return result.value

    start = w.DWORD()
    end = w.DWORD()
    before = send(14)
    send(176, ctypes.addressof(end), ctypes.addressof(start))
    check()
    target(a, True)
    if step["action"] == "type":
        data = ctypes.create_unicode_buffer(step["text"])
        send(194, ctypes.addressof(data), 1)
        expected = (
            before
            - (end.value - start.value)
            + len(step["text"].encode("utf-16-le")) // 2
        )
        actual = send(14)
        require(
            actual == expected,
            "Notepad document length did not match the expected edit",
        )
        return {
            "before_length": before,
            "after_length": actual,
            "verified_length": True,
        }
    send(177, -1, 0)
    send(176, ctypes.addressof(end), ctypes.addressof(start))
    require(start.value == 0 and end.value == before, "Selection was not confirmed")
    return {"selected_characters": end.value}


def perform(p, op, a, check, emit):
    results = []
    for s in a["steps"]:
        check()
        if s["action"] == "focus":
            record = focus(a, check)
        elif s["action"] in ("type", "select-all"):
            record = edit(a, s, check)
        else:
            record = computer.perform(
                p,
                "input",
                dict(s, window=a["window"], window_id=a["window_id"]),
                check,
                emit,
            )
        results.append(record)
    return {"completed_steps": results}
