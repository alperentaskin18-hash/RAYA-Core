"""Windows GUI entry point. No command interpreter or model in the setup path."""
import os
from pathlib import Path
import subprocess
import sys
import tkinter as tk
from tkinter import messagebox, ttk

HERE = Path(__file__).resolve().parent
READY = "--studio-environment"
PACKAGES = ("Pillow>=10", "psutil>=5.9", "av>=14,<19", "playwright>=1.49,<2",
            "numpy>=1.26,<3", "mss>=10,<11", "pynput>=1.7,<2", "opencv-python-headless>=4.10,<5")


def missing():
    import importlib.metadata as md
    result = []
    for spec in PACKAGES:
        name, limits = spec.split(">=")
        try:
            version = tuple(int(n) for n in md.version(name).split(".")[:2])
            low, _, high = limits.partition(",<")
            if version >= tuple(map(int,low.split("."))) and (not high or version[0] < int(high)):
                continue
        except (md.PackageNotFoundError, ValueError):
            pass
        result.append(spec)
    return result


def launch():
    from raya.core import Profile
    from raya.studio_hud import run_profiles
    base = Profile(os.environ.get("RAYA_PROFILE",str(Path.home()/".raya")))
    try:
        run_profiles(base, open_tools=True)
    finally:
        base.db.close()


def prepare():
    if sys.version_info < (3,11):
        raise RuntimeError("Python 3.11 veya üstü gerekiyor.")
    needs = missing()
    if not needs:
        launch()
        return
    if os.name != "nt":
        raise RuntimeError("Eksik paketler\n" + "\n".join(needs))
    env = Path(os.environ["LOCALAPPDATA"])/"RAYA"/("Studio-"+sys.implementation.cache_tag)
    exe = env/"Scripts"/"pythonw.exe"

    def restart():
        subprocess.Popen([str(exe),str(HERE/"RAYA_Studio.pyw"),READY],cwd=HERE,
                         creationflags=subprocess.CREATE_NO_WINDOW)

    if READY not in sys.argv and exe.is_file():
        restart()
        return
    root = tk.Tk()
    root.withdraw()
    if not messagebox.askyesno("R.A.Y.A. Studio",
            "Eksik veya uyumsuz paketler\n" + ", ".join(needs) +
            "\n\nAyrı Python ortamına PyPI üzerinden aşağıdaki paketler ve bağımlılıkları kurulsun mu?\n" +
            "\n".join(PACKAGES) + "\n\n" + str(env) + "\nModel indirilmeyecek.",parent=root):
        root.destroy()
        return
    from threading import Thread
    from queue import Queue, Empty
    result = Queue()
    root.title("R.A.Y.A. Studio")
    ttk.Label(root,text="Studio hazırlanıyor. İlk kurulum birkaç dakika sürebilir.",padding=18).pack()
    progress = ttk.Progressbar(root,mode="indeterminate")
    progress.pack(fill="x",padx=18,pady=12)
    progress.start()
    root.protocol("WM_DELETE_WINDOW",lambda:None)
    root.deiconify()

    def setup():
        try:
            import venv
            if not (env/"pyvenv.cfg").exists() or not exe.is_file():
                venv.EnvBuilder(with_pip=True).create(env)
            proc = subprocess.run([str(exe),"-I","-m","pip","--isolated","--disable-pip-version-check",
                                   "install","--no-input","--only-binary=:all:","--index-url",
                                   "https://pypi.org/simple",*PACKAGES], cwd=env, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=900,
                                  creationflags=subprocess.CREATE_NO_WINDOW)
            if proc.returncode:
                raise RuntimeError(proc.stdout.decode("utf-8","replace")[-1000:] or "Kurulum başarısız")
            result.put(None)
        except Exception as exc:
            result.put(str(exc))

    def poll():
        try:
            error = result.get_nowait()
        except Empty:
            root.after(180,poll)
            return
        if error is not None:
            messagebox.showerror("Kurulum tamamlanamadı",error,parent=root)
        else:
            try:
                restart()
            except OSError as exc:
                messagebox.showerror("Studio",str(exc),parent=root)
        root.destroy()

    Thread(target=setup).start()
    root.after(180,poll)
    root.mainloop()


if __name__ == "__main__":
    try:
        prepare()
    except Exception as exc:
        messagebox.showerror("R.A.Y.A. Studio",str(exc))
