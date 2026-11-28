"""Turkish audio device center. Tk owns widgets; workers own PortAudio handles."""

from collections import deque
from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import filedialog, ttk
from . import dialogs

from . import voice, voice_audio

DEFAULT_DEVICE = "Sistem varsayılanı"
CHANNELS = {"microphone": "inputs", "speaker": "outputs"}


def device_choices(rows, key):
    return {
        f"{r['index']} • {r['name']} ({r['host']})": (
            r["index"],
            voice_audio.device_id(r),
        )
        for r in rows
        if r[CHANNELS[key]]
    }


def _work(job, cfg, stop, levels, results):
    try:
        value = (
            voice_audio.devices(refresh=True)
            if job == "refresh"
            else voice_audio.test_audio(job, cfg, stop, levels)
        )
        results.put(("ok", value))
    except Exception as exc:
        hint = "Sistem ses sürücüsünü ve aygıt bağlantısını kontrol edin."
        if job == "microphone":
            hint = (
                "Windows mikrofon iznini ve 16 kHz mono giriş desteğini kontrol edin."
            )
        elif job == "speaker":
            hint = "Çıkış aygıtını ve varsayılan örnekleme hızını kontrol edin."
        results.put(("error", f"{exc} • {hint}"))


class AudioSettings:
    def __init__(self, root, profile, saved):
        self.profile = profile
        self.saved = saved
        self.original = voice.settings(profile)
        self.window = w = tk.Toplevel(root, name="audio_settings")
        w.title("Ses ve Konuşma Ayarları")
        w.transient(root)
        w.columnconfigure(0, weight=1)
        style = ttk.Style(w)
        style.configure("ReactorAudio.TFrame", background="#061824")
        style.configure(
            "ReactorAudio.TLabel", background="#061824", foreground="#d0edf5"
        )
        box = ttk.Frame(w, padding=12, style="ReactorAudio.TFrame")
        box.grid(sticky="nsew")
        box.columnconfigure(1, weight=1)
        self.fields = {}
        self.choices = {}
        self.selectors = {}
        self.devices = {
            k: (self.original[k], self.original[k + "_id"]) for k in CHANNELS
        }
        self.worker = self.timer = None
        self.stop = threading.Event()
        self.results = queue.Queue(maxsize=1)
        self.levels = deque(maxlen=1)
        self.status = tk.StringVar(w)
        self.connection = tk.StringVar(w)
        ttk.Label(
            box,
            style="ReactorAudio.TLabel",
            text="Ses ve Konuşma Ayarları",
            font=("Segoe UI", 15, "bold"),
        ).grid(row=0, columnspan=3, sticky="w")
        for i, (key, label) in enumerate(
            (("microphone", "Mikrofon"), ("speaker", "Hoparlör / kulaklık")), 1
        ):
            self.selectors[key] = self.field(box, i, key, label, ())
            self.selectors[key].bind(
                "<<ComboboxSelected>>", lambda _, k=key: self.pick(k)
            )
        ttk.Label(
            box,
            style="ReactorAudio.TLabel",
            textvariable=self.connection,
            wraplength=570,
        ).grid(row=3, columnspan=3, sticky="w")
        actions = ttk.Frame(box, style="ReactorAudio.TFrame")
        actions.grid(row=4, columnspan=3, sticky="w", pady=4)
        for label, job in (
            ("Aygıtları yenile", "refresh"),
            ("Mikrofonu test et", "microphone"),
            ("Kalibre et", "calibration"),
            ("Hoparlörü test et", "speaker"),
        ):
            ttk.Button(actions, text=label, command=lambda j=job: self.start(j)).pack(
                side="left"
            )
        ttk.Button(actions, text="Testi durdur", command=self.stop.set).pack(
            side="left"
        )
        ttk.Label(box, style="ReactorAudio.TLabel", text="Mikrofon giriş düzeyi").grid(
            row=5, column=0, sticky="w"
        )
        self.meter = ttk.Progressbar(box, maximum=32768)
        self.meter.grid(row=5, column=1, columnspan=2, sticky="ew")
        fields = (
            ("volume", "Çıkış ses düzeyi (%)", None),
            ("gain_db", "Giriş kazancı (−12…+24 dB)", None),
            ("agc", "Otomatik giriş kazancı", ("Açık", "Kapalı")),
            ("threshold", "Mikrofon eşiği (RMS, düşük = hassas)", None),
            ("language", "Konuşma dili", ("Türkçe", "English")),
            ("recognizer", "Konuşma tanıma", ("vosk", "pocketsphinx", "commands-en")),
            ("asr_model", "Vosk model klasörü", None),
            ("synthesis", "Yerel seslendirme", ("espeak", "piper")),
            ("tts_model", "Piper modeli (.onnx)", None),
            ("wake", "Uyandırma sözü", None),
            ("hands_free", "Mikrofon modu", ("Bas-konuş", "Eller serbest")),
        )
        for row, (key, title, choices) in enumerate(fields, 6):
            self.field(box, row, key, title, choices)
            if key in ("asr_model", "tts_model"):
                ttk.Button(box, text="Seç…", command=lambda k=key: self.browse(k)).grid(
                    row=row, column=2
                )
        ttk.Label(
            box,
            style="ReactorAudio.TLabel",
            textvariable=self.status,
            foreground="#4ed5ef",
            wraplength=560,
        ).grid(row=17, columnspan=3, sticky="w", pady=5)
        buttons = ttk.Frame(box, style="ReactorAudio.TFrame")
        buttons.grid(row=18, columnspan=3, sticky="e")
        for label, fn in (
            ("Varsayılanları yükle", self.reset),
            ("Kaydet", self.save),
            ("Kapat", w.destroy),
        ):
            ttk.Button(buttons, text=label, command=fn).pack(side="left")
        w.bind("<Destroy>", self.destroyed)
        self.populate(self.original)
        self.rows = []
        self.list_devices([])
        self.start("refresh")

    def field(self, box, row, key, label, choices):
        ttk.Label(box, style="ReactorAudio.TLabel", text=label).grid(
            row=row, column=0, sticky="w", padx=(0, 12), pady=3
        )
        var = self.fields[key] = tk.StringVar(box)
        widget = (
            ttk.Entry(box, textvariable=var, width=40)
            if choices is None
            else ttk.Combobox(
                box, values=choices, textvariable=var, state="readonly", width=40
            )
        )
        widget.grid(row=row, column=1, sticky="ew")
        return widget

    def populate(self, cfg):
        for key, var in self.fields.items():
            if key not in CHANNELS:
                value = cfg[key]
                if key == "agc":
                    value = "Açık" if value else "Kapalı"
                elif key == "language":
                    value = "Türkçe" if value == "tr" else "English"
                elif key == "hands_free":
                    value = "Eller serbest" if value else "Bas-konuş"
                var.set(value)

    def browse(self, key):
        path = (
            filedialog.askdirectory(parent=self.window)
            if key == "asr_model"
            else filedialog.askopenfilename(
                parent=self.window, filetypes=[("Piper ONNX", "*.onnx")]
            )
        )
        if path:
            self.fields[key].set(path)

    def list_devices(self, rows):
        self.rows = rows
        states = []
        for key, combo in self.selectors.items():
            idx, saved_id = self.devices[key]
            choices = self.choices[key] = device_choices(rows, key)
            label = DEFAULT_DEVICE
            if idx is not None:
                label = next(
                    (k for k, pair in choices.items() if pair == (idx, saved_id)), None
                )
                if label is None:
                    label = f"{idx} • Ayrılmış veya doğrulanmamış; yeniden seçin"
            options = [DEFAULT_DEVICE, *choices]
            combo.configure(values=options)
            self.fields[key].set(label)
            default = "default_input" if key == "microphone" else "default_output"
            system = next((r["name"] for r in rows if r[default]), "kullanılamıyor")
            state = (
                system
                if idx is None
                else ("bağlı" if label in choices else "yeniden seçin")
            )
            states.append(("Giriş: " if key == "microphone" else "Çıkış: ") + state)
        self.connection.set("    •    ".join(states))

    def pick(self, key):
        label = self.fields[key].get()
        self.devices[key] = (
            (None, "") if label == DEFAULT_DEVICE else self.choices[key][label]
        )
        self.list_devices(self.rows)

    def reset(self):
        self.populate(voice.DEFAULT)
        self.devices = {k: (None, "") for k in CHANNELS}
        self.list_devices(self.rows)
        self.status.set("Varsayılanları uygulamak için Kaydet’e basın.")

    def patch(self):
        patch = {k: v.get() for k, v in self.fields.items() if k not in CHANNELS}
        patch["language"] = "tr" if patch["language"] == "Türkçe" else "en"
        patch["agc"] = patch["agc"] == "Açık"
        patch["gain_db"] = int(patch["gain_db"])
        patch["hands_free"] = patch["hands_free"] == "Eller serbest"
        patch["volume"], patch["threshold"] = (
            int(patch["volume"]),
            int(patch["threshold"]),
        )
        for key, (index, identity) in self.devices.items():
            patch[key], patch[key + "_id"] = index, identity
        return patch

    def save(self):
        try:
            patch = self.patch()
            with self.profile.transaction():
                if voice.settings(self.profile) != self.original:
                    raise ValueError(
                        "Ayarlar başka bir pencerede değişti. Kapatıp yeniden açın."
                    )
                self.original = voice.configure(self.profile, patch)
            if self.saved:
                self.saved(self.original)
            self.status.set(
                "Kaydedildi."
                if patch["recognizer"] != "vosk"
                or patch["asr_model"]
                and Path(patch["asr_model"]).is_dir()
                else "Kaydedildi. Tanıma için dile uygun Vosk modelini çıkarıp klasörünü seçin."
            )
        except (ValueError, OSError) as exc:
            self.status.set(str(exc))

    def start(self, job):
        if self.worker:
            self.status.set("Önce etkin test veya taramanın tamamlanmasını bekleyin.")
            return
        cfg = {}
        if job != "refresh":
            channel = "microphone" if job == "calibration" else job
            idx, ident = self.devices[channel]
            if idx is not None and (idx, ident) not in self.choices[channel].values():
                self.status.set(
                    "Seçilen aygıt kullanılamıyor. Aygıtları yenileyip tekrar seçin."
                )
                return
            cfg = {channel: idx, channel + "_id": ident}
            if job == "speaker":
                try:
                    cfg["volume"] = int(self.fields["volume"].get())
                    if not 0 <= cfg["volume"] <= 100:
                        raise ValueError()
                except ValueError:
                    self.status.set("Çıkış düzeyi 0–100 arasında olmalı.")
                    return
            elif not dialogs.askyesno(
                "Mikrofon izni",
                (
                    "İlk saniye sessiz kalın, sonra normal uzaklıktan konuşun. Sekiz saniye ölçülsün mü?"
                    if job == "calibration"
                    else "Seçilen giriş sekiz saniye boyunca ölçülsün mü? Ses kaydedilmez veya gönderilmez."
                ),
                parent=self.window,
            ):
                return
        self.stop.clear()
        self.levels.clear()
        self.job = job
        self.status.set(
            {
                "refresh": "Aygıtlar aranıyor…",
                "calibration": "Önce bir saniye sessizlik, ardından normal sesle konuşun.",
                "microphone": "Mikrofon ölçülüyor…",
                "speaker": "Yerel test tonu çalınıyor…",
            }[job]
        )
        self.worker = threading.Thread(
            target=_work,
            args=(job, cfg, self.stop, self.levels, self.results),
            name="raya-audio-test",
        )
        self.worker.start()
        self.poll()

    def poll(self):
        if self.levels:
            import math

            rms = self.levels.pop()
            self.meter["value"] = rms
            db = 20 * math.log10(max(1, rms) / 32768)
            self.status.set(
                f"{db:.1f} dBFS · Normal uzaklıkta konuşun. "
                + (
                    "Giriş kazancını azaltın."
                    if db > -6
                    else "Kazancı artırıp yeniden deneyin."
                    if db < -40
                    else "Konuşma düzeyi uygun."
                )
            )
        if self.worker.is_alive():
            self.timer = self.window.after(40, self.poll)
            return
        self.worker.join()
        self.worker = self.timer = None
        state, value = self.results.get_nowait()
        self.meter["value"] = 0
        if self.job == "calibration" and state == "ok" and value:
            for k in ("gain_db", "threshold"):
                self.fields[k].set(value[k])
            self.status.set(
                "Kalibrasyon tamamlandı. Önerilen değerleri uygulamak için Kaydet’i seçin."
            )
            return
        if self.job == "refresh":
            self.list_devices(value if state == "ok" else [])
        self.status.set(
            value
            if state == "error"
            else "Durduruldu."
            if self.stop.is_set()
            else "Aygıt listesi güncellendi."
            if self.job == "refresh"
            else "Yerel test tamamlandı."
        )

    def destroyed(self, event):
        if event.widget is self.window:
            self.stop.set()
            if self.timer:
                self.window.after_cancel(self.timer)
            if self.worker:
                self.worker.join()
            self.timer = self.saved = None
            self.fields.clear()
            self.selectors.clear()
            self.status = self.connection = self.meter = self.window = None


def open_audio_settings(root, profile, saved=None):
    if "audio_settings" in root.children:
        root.children["audio_settings"].lift()
        return
    return AudioSettings(root, profile, saved)
