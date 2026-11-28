"""Explicit HUD-session delivery adapters. Spoken notifications only use local voices."""

import os
import queue
import threading
from contextlib import closing


class ReminderOutput:
    def __init__(self):
        self.stop = threading.Event()
        self.worker = None
        self.errors = queue.Queue(maxsize=1)
        self.tray = None

    def notify(self, root, message, options, voice):
        if options.get("native") and os.name == "nt":
            self._balloon(root.winfo_id(), message)
        if options.get("sound") and os.name == "nt":
            import winsound

            winsound.PlaySound(
                "SystemNotification",
                winsound.SND_ALIAS | winsound.SND_ASYNC | winsound.SND_NODEFAULT,
            )
        if (
            options.get("spoken")
            and voice["synthesis"] in ("espeak", "piper")
            and (not self.worker or not self.worker.is_alive())
        ):
            if "voice" not in root.children:
                self.worker = threading.Thread(
                    target=self._speak,
                    args=(voice, message),
                    name="raya-reminder-speech",
                )
                self.worker.start()

    def _speak(self, cfg, message):
        from .voice_audio import local_pcm, playback

        try:
            with closing(local_pcm(cfg, message, self.stop)) as chunks:
                playback(chunks, cfg, self.stop)
        except Exception:
            if not self.stop.is_set() and self.errors.empty():
                self.errors.put_nowait("Yerel bildirim sesi kullanılamıyor")

    def _balloon(self, hwnd, message):
        import ctypes as c
        from ctypes import wintypes as w

        # NOTIFYICONDATAW V2 ends after dwInfoFlags. cbSize selects this layout.
        class Data(c.Structure):
            _fields_ = [
                ("cbSize", w.DWORD),
                ("hWnd", w.HWND),
                ("uID", w.UINT),
                ("uFlags", w.UINT),
                ("uCallbackMessage", w.UINT),
                ("hIcon", w.HICON),
                ("szTip", w.WCHAR * 128),
                ("dwState", w.DWORD),
                ("dwStateMask", w.DWORD),
                ("szInfo", w.WCHAR * 256),
                ("uTimeout", w.UINT),
                ("szInfoTitle", w.WCHAR * 64),
                ("dwInfoFlags", w.DWORD),
            ]

        if self.tray is None:
            item = Data()
            item.cbSize = c.sizeof(item)
            item.hWnd = hwnd
            item.uID = 1
            item.uFlags = 4
            item.szTip = "R.A.Y.A"
            if not c.windll.shell32.Shell_NotifyIconW(0, c.byref(item)):
                raise OSError("Windows bildirim alanı kullanılamıyor")
            self.tray = item
        item = self.tray
        item.uFlags = 16
        item.szInfoTitle = "R.A.Y.A"
        item.szInfo = message[:200]
        item.dwInfoFlags = 1
        if not c.windll.shell32.Shell_NotifyIconW(1, c.byref(item)):
            raise OSError("Windows bildirimi gönderilemedi")

    def close(self):
        self.stop.set()
        if self.worker:
            self.worker.join()
        if self.tray is not None:
            import ctypes

            ctypes.windll.shell32.Shell_NotifyIconW(2, ctypes.byref(self.tray))
            self.tray = None
