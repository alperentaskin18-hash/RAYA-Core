"""REACTOR modal dialogs. Closing a review always declines it."""

import tkinter as tk
from tkinter import ttk


def _exists(widget):
    try:
        return bool(widget and widget.winfo_exists())
    except tk.TclError:
        return False


def _dialog(parent, title, prompt, mode, initialvalue="", show=""):
    window = tk.Toplevel(parent)
    window.title(title)
    window.transient(parent.winfo_toplevel())
    body = ttk.Frame(window, padding=14)
    body.pack(fill="both", expand=True)
    if len(prompt) > 420 or "\n" in prompt:
        text = tk.Text(
            body, width=76, height=min(24, prompt.count("\n") + 4), wrap="word"
        )
        text.insert("1.0", prompt)
        text.configure(state="disabled")
        text.pack(fill="both", expand=True)
    else:
        ttk.Label(body, text=prompt, wraplength=540).pack(anchor="w", pady=5)
    entry = None
    if mode == "input":
        entry = ttk.Entry(body, show=show, width=54)
        entry.insert(0, initialvalue)
        entry.pack(fill="x")
    result = None

    def accept():
        nonlocal result
        result = entry.get() if entry is not None else True
        window.destroy()

    buttons = ttk.Frame(body)
    buttons.pack(anchor="e", pady=6)
    if mode != "notice":
        ttk.Button(buttons, text="Vazgeç", command=window.destroy).pack(side="left")
    ttk.Button(
        buttons, text="Onayla" if mode == "review" else "Tamam", command=accept
    ).pack(side="left")
    window.bind("<Escape>", lambda _: window.destroy())
    previous = parent.grab_current()
    try:
        window.wait_visibility()
        window.grab_set()
        if entry:
            entry.focus_set()
        window.wait_window()
    except tk.TclError:
        if _exists(window):
            raise
    finally:
        if _exists(previous):
            previous.grab_set()
    return result


def askyesno(title, prompt, *, parent):
    return _dialog(parent, title, prompt, "review") is True


def askstring(title, prompt, *, parent, initialvalue="", show=""):
    return _dialog(parent, title, prompt, "input", initialvalue, show)


def showinfo(title, prompt, *, parent):
    _dialog(parent, title, prompt, "notice")


showerror = showinfo
