"""Consent-scoped Windows hotkey. Observe only the registered key and modifiers."""

import re
import sys
from .core import require


def chord(value):
    require(isinstance(value, str), "Kısayol geçersiz.")
    parts = value.upper().split("+")
    mods = {"CTRL": 2, "SHIFT": 4, "ALT": 1}
    key = parts[-1]
    require(
        len(set(parts)) == len(parts) and all(k in mods for k in parts[:-1]),
        "Ctrl, Shift veya Alt kullanın.",
    )
    if re.fullmatch(r"F(?:[1-9]|1[0-9]|2[0-4])", key):
        vk = 111 + int(key[1:])
    elif key in ("MOUSE4", "MOUSE5"):
        vk = 5 + (key == "MOUSE5")
    else:
        require(
            len(parts) > 1 and re.fullmatch("[A-Z0-9]", key),
            "F1–F24 veya Ctrl+harf seçin.",
        )
        vk = ord(key)
    return sum(mods[k] for k in parts[:-1]), vk


class Binding:
    def __init__(self, key, toggle):
        import ctypes
        from ctypes import wintypes

        require(sys.platform == "win32", "Global kısayol Windows gerektirir.")
        self.api = ctypes.windll.user32
        import time

        self.next_desktop_check = time.monotonic()
        self.api.OpenInputDesktop.argtypes = [
            wintypes.DWORD,
            wintypes.BOOL,
            wintypes.DWORD,
        ]
        self.api.OpenInputDesktop.restype = wintypes.HANDLE
        self.api.CloseDesktop.argtypes = [wintypes.HANDLE]
        self.msg = wintypes.MSG()
        self.mods, self.vk = chord(key)
        self.ident = 0x5241
        self.toggle = toggle
        self.active = False
        self.closed = False
        require(
            self.api.RegisterHotKey(None, self.ident, self.mods | 0x4000, self.vk),
            "Kısayol kullanımda veya desteklenmiyor; başka tuş seçin.",
        )

    def poll(self):
        import ctypes

        if self.closed:
            return False
        import time

        if time.monotonic() >= self.next_desktop_check:
            desktop = self.api.OpenInputDesktop(0, False, 0x0100)
            require(desktop, "Windows giriş masaüstü kilitlendi; ses oturumu durdu.")
            self.api.CloseDesktop(desktop)
            self.next_desktop_check = time.monotonic() + 0.25
        if (
            self.api.PeekMessageW(ctypes.byref(self.msg), -1, 0x0312, 0x0312, 1)
            and self.msg.wParam == self.ident
        ):
            self.active = not self.active if self.toggle else True
        if not self.toggle and (
            not self.api.GetAsyncKeyState(self.vk) & 0x8000
            or any(
                self.mods & flag and not self.api.GetAsyncKeyState(vk) & 0x8000
                for flag, vk in [(1, 18), (2, 17), (4, 16)]
            )
        ):
            self.active = False
        return self.active

    def close(self):
        if not self.closed:
            self.api.UnregisterHotKey(None, self.ident)
            self.active = False
            self.closed = True


class SessionKey:
    """One registered shortcut belongs to a session and its own Windows message queue."""

    def __init__(self, key, toggle):
        import threading

        self.stop = threading.Event()
        self.held = threading.Event()
        ready = threading.Event()
        self.problem = None

        def run():
            binding = None
            try:
                binding = Binding(key, toggle)
                ready.set()
                while not self.stop.wait(0.018):
                    if binding.poll():
                        self.held.set()
                    else:
                        self.held.clear()
            except (ValueError, OSError) as exc:
                self.problem = str(exc)
            finally:
                self.held.clear()
                if binding:
                    binding.close()
                ready.set()

        self.thread = threading.Thread(target=run, name="raya-consented-hotkey")
        self.thread.start()
        ready.wait()
        if self.problem:
            self.close()
            raise ValueError(self.problem)

    def close(self):
        self.stop.set()
        self.thread.join()
