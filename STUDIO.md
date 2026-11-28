# Çalışma stüdyosu

Open **İş Akışı → Çalışma stüdyosu** in the REACTOR HUD. Choose an operation, edit its example, use **Kuru çalıştır** to inspect its arguments and permissions, then **İşlemi incele** to review the exact request. Approval is single-use. Use the active profile name in the Home header to switch profiles. The default retains its original database and vault. Named profiles have separate files. Switching closes the current HUD and its workers.

| Operation | Scope and controls |
|---|---|
| Workspace | Compose up to 16 panels, charts, text fields and previews of profile PNGs. Open a saved workspace inside İş Akışı. Saving a form goes through review. |
| Desktop | Discover monitors and visible windows. Capture or OCR a bounded monitor-relative rectangle. Each move, click or arrow key requires the exact foreground title, native window ID and physical coordinates. Return focus to that window within five seconds. The receipt records before/after region hashes and whether the region changed. A changed hash alone cannot establish that an application completed its intended task. |
| Camera | Review a bounded probe of device indices, then select a single index, session duration and optional local motion, brightness or frontal-face detection. A small preview opens during HUD capture. Captured camera frames stay in memory. No cloud vision or general-purpose object recognition is configured. |
| Gestures | Select the camera and mappings. Hold the palm inside the calibration rectangle for two seconds. The color-silhouette tracker follows the calibrated region. Map point, palm or horizontal swipes to cursor motion, tab navigation, ignore or end-session. Lighting and similar-colored objects affect tracking. |
| Specialists | The local document graph extracts evidence, counts terms, summarizes source sentences and verifies handoff digests and quotations. Independent jobs share a bounded executor and character budget. Core records the completed goal, tasks and reviewed evidence. No provider credentials are needed. |
| Reminders | Store UTC epoch deadlines, reminder intervals, RAM threshold crossings and verified-task events. The open HUD polls once a second. Restart coalesces missed occurrences of a recurring time rule into one notification. Up to 128 notifications persist. |
| Workflows | Declare up to 12 steps and the exact union of required permissions. Dry-run, create, request the next step, approve, pause, resume or cancel. Each effect has a separate receipt. Ctrl+Shift+Esc while the HUD has focus, or the separate CLI stop command, invalidates outstanding Studio approvals and interrupts active sessions. Rollback covers the latest completed workspace step if its revision still matches. External desktop input cannot be undone. |
| Media | Edit stickman keyframes and camera zoom, short-film scene lengths, captions and transitions, or cinematic grading, wind and camera travel. The CPU renderer streams frames to FFmpeg. Optional H.264 NVENC requires a compatible local build and driver. Dikey kısa film draws at 540×960 and exports 1080×1920. Optional audio accepts checksum-bound PCM WAVs from the active profile's imports directory. Existing exports are protected against overwrite. |

## Windows acceptance

Use a new checkout, a disposable profile and a normal interactive desktop. Install Python with Tcl/Tk. Add FFmpeg with libx264, ffprobe and Tesseract with English language data to PATH for media and OCR checks. The fixture check requires neither a webcam nor a provider key.

```powershell
git clone --branch development/mega-update-01 https://github.com/alperentaskin18-hash/RAYA-Core.git
cd RAYA-Core
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install ".[images,voice,studio]"
.\.venv\Scripts\python -m unittest discover -s tests -v
.\.venv\Scripts\python tools/studio_acceptance.py --fixtures --media
$env:RAYA_PROFILE = Join-Path $env:TEMP ("raya-studio-" + [guid]::NewGuid())
.\.venv\Scripts\python -m raya hud
```

In an isolated desktop session with no confidential windows, run the following explicit input test. It reads window titles, performs OCR on its own test window, moves the pointer, clicks and sends a Right arrow to that window. Leave it focused during the test.

```powershell
.\.venv\Scripts\python tools/studio_acceptance.py --virtual-desktop
```

For physical acceptance, review **Kamera seçimi**, identify your device, then review a short **Kamera analizi** session. Check the live preview and the stop button. Repeat with **El hareketleri**, first using navigation-only mappings and then separately approving cursor motion. Repeat the desktop review on each monitor and scaling setting. Use the same profile path for an emergency stop from a second terminal.

```powershell
.\.venv\Scripts\python -m raya --profile $env:RAYA_PROFILE studio-stop
$films = Join-Path $env:TEMP ("raya-films-" + [guid]::NewGuid())
foreach ($kind in "stickman","shorts","cinema") { .\.venv\Scripts\python tools/studio_demo.py $kind $films }
Get-FileHash "$films\*.mp4" -Algorithm SHA256
```

The demo command authorizes only its bundled local render in a temporary profile. For arbitrary Studio work, use the HUD or pipe a JSON object containing `operation` and `arguments` into `python -m raya studio-plan -`, inspect the returned ID and digest, and use Core's existing approval command. `studio-status` lists operation templates. `flow-list` and `studio-notifications` show persisted state.

## Acceptance evidence

The Linux X11 check delivered a real click and arrow key and recognized “RAYA SIGNAL DESK” with Tesseract. OpenCV tests used a synthetic colored region. No webcam, mixed-DPI hardware, Windows desktop or GPU was exercised in this environment. Native Wayland capture is outside the supported desktop backends. Operating-system pickers, raw diagnostics, provider IDs and JSON field names retain their native spelling. All demonstrations are original procedural animation with local CPU encoding.

The measured HUD timings, actual screenshots, FFmpeg receipts and finished videos are in [evidence/mega01](evidence/mega01). Use `python tools/reactor_acceptance.py OUTPUT_DIRECTORY` on an interactive desktop to measure that machine.
