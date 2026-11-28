# Mega Update 01.1 acceptance

Base e757606d7018a37865480f7bd6128b0f07f54e3c. Home uses the existing REACTOR renderer. Open İş Akışı and Studio for the embedded dashboard. Select a capability, inspect its inputs, preview the effect and review the request. Expense eligibility, review digests, vault and profile isolation apply across voice, text and Studio.

## Windows setup and acceptance

Run in PowerShell from a directory where a fresh clone can be created. Use Python with Tk installed. The temporary profile keeps the acceptance run separate from personal routes, conversations and files.

```powershell
git clone --branch development/mega-update-01-1 https://github.com/alperentaskin18-hash/RAYA-Core.git
cd RAYA-Core
py -3.12 -m venv .venv
$p = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $p -m pip install ".[images,voice,studio]"
$env:RAYA_PROFILE = Join-Path $env:TEMP ("raya-ultimate-" + [guid]::NewGuid())
& $p -m unittest discover -s tests -v
& $p -m raya hud
```

For the production and OCR benchmarks put ffmpeg, ffprobe and Tesseract on PATH. Install English and Turkish traineddata for this Tesseract installation. The benchmark creates a disposable profile and writes new files to the specified directory. The Studio dependency panel can install the listed portable tools for interactive use in an individual profile.

```powershell
$out = Join-Path $env:TEMP ("raya-evidence-" + [guid]::NewGuid())
& $p tools/ultimate_acceptance.py $out --films --ocr
& $p tools/ultimate_hud.py $out
& $p tools/verify_package.py
```

## Requests to try

| HUD command | Inspect after approval |
|---|---|
| Grafik çiz: 7, 12, 3 | Saved chart with these three values |
| Yarın saat 10:15 hatırlat: Faturalar | Local due time, title and pending reminder |
| Belgeyi analiz et: sample.txt | First import a text file via the attachment button. Review its digest and open the resulting analysis |
| Create a 60-second stickman video about space | Editable moon-relay project. Open its timeline and preview the scenes |
| Projeyi üret moon-relay | Separate render request and playable output |
| Son çıktıyı masaüstüne kaydet | Review the resolved destination and file identity |
| Hatırla: Çalışma dili Türkçe | Inspect the proposed memory before saving. Search with Hafıza ara Türkçe |
| Sonuçları karşılaştır workspace | Compare counts and median observed runtime between consecutive batches of workspace operations |
| Sohbet aç ekip | Select this profile's conversation |

For a different story, the offline parser can request clarification. With a separately admitted structured-output route, use **Film planla:** followed by a story, then **Film planını incele** followed by the completed request ID. The proposed scene graph and eventual render have separate review steps. A discovered model requires account-specific billing and fallback evidence before inference. This update made zero paid or authenticated provider calls.

## Physical acceptance still needed

1. Pick a Windows monitor/window in Studio. Target a disposable Notepad document, review the action and verify focus, text length or selection and recorded effects. Switch focus during review to exercise refusal. Keep the capture indicator visible. Test cancel.
2. Start the selected webcam with consent. Check requested mode and stop. For gestures, complete calibration, release to neutral, then use a deliberate hold. The cursor has a separate activation. Check that disconnect releases capture and leaves approval decisions to the user.
3. In Ses ve Konuşma Ayarları select actual input/output devices and a licensed Turkish model. Test the meter and local tone, speak, interrupt and stop. Inspect the reviewed Studio request. Quality depends on the device and chosen model.
4. Schedule a near-term reminder in a disposable profile and verify the bell, native notification if enabled, quiet hours and restart handling. Scheduling runs while the HUD is active.
5. Save a memory and workspace, preview a backup and restore to a fresh named profile. Check the restored content and original profile independently. Vault secrets, provider grants, receipts, imported assets and actual export media are outside the backup.

## Evidence and limits

Local Linux Python 3.11 and 3.12 acceptance covers 107 tests including all 81 baseline cases. X11 virtual-window OCR and reviewed click/key events exercised real desktop adapters. English and Turkish synthetic OCR each matched six of six reference words; PDF rendering recovered a complete English sentence. Offline PocketSphinx transcribed “go forward ten meters” as “go forward ten years.” Camera tracking and QR detection used fixtures. No physical Windows hardware, Turkish voice-quality trial or authenticated cloud model was available for this run.

| Capability | Verified behavior | Remaining coverage |
|---|---|---|
| 01–05 command, files, Studio, dependencies, dynamic UI | Bilingual anchored intents, exact-byte reviewed transfers, embedded forms, tool discovery, digest-pinned optional downloads, validated charts and forms | Open-ended understanding, arbitrary destinations, native Windows installer acceptance, and specialized visual editors for every nested field |
| 06–10 routing, memory, conversations, agents, learning | Receipt-based routing observations, budgets, editable/expiring memory, interchange, conversation history, reviewed team dependencies, reversible experience templates | Live provider performance, image-pixel inference and causal evaluation of recommendations. Outcome comparisons use two equally sized windows of matched receipts, with observed elapsed times when available |
| 11–15 desktop, camera, gesture, speech, OCR | Scoped desktop events, camera mode selection and local detection, post-calibration gate, local voice path, bilingual OCR boxes/confidences and PDF page reading | Physical Windows focus/device behavior, optional landmarks, Turkish recognition and synthesis quality |
| 16–20 production | Three original silent procedural films, constrained bilingual planning, editable scene graph, playback, captions, transitions, local licensed media registry and separate render approval | General story generation depends on an eligible route. The CPU renderer produced and probed a 3840×2160 scaled 4-second H.264 sequence with optional local AAC scene cues. Native GPU rendering remains unverified. The editor supports clickable scene thumbnails, first/last zoom keyframes and asset search by name, source or license. Multi-track editing remains incomplete |
| 21–25 platform | Reviewed bounded workflows, effect checks, interrupted-state recovery, unread/quiet-hour handling, integrity-checked versioned skills, pressure-aware render scheduling, consistent new-profile restore | Native Windows notifications, supported executable skill isolation on Windows, physical low-memory GPU tests and full-profile migration |

| Linux virtual desktop, 1672 × 941, Python 3.12 | Previous Mega Update | This run |
|---|---:|---:|
| First draw | 576.43 ms | 412.05 ms |
| Peak RSS | 96.08 MiB | 97.68 MiB |
| FPS at 30 / 60 setting | 30.24 / 60.05 | 29.61 / 59.52 |
| Frame p50 at 30 / 60 | 33.21 / 16.44 ms | 33.47 / 16.80 ms |
| Frame p95 at 30 / 60 | 35.89 / 19.32 ms | 38.00 / 18.84 ms |
| Process CPU at 30 / 60 | 38.4 / 71.1% | 38.5 / 68.0% |
| Tab interaction | 13.81–30.24 ms | 16.60–31.57 ms |

Studio at rest on İş Akışı used 63.36 MiB and 1.5% CPU over 2.01 seconds. Five Studio pages opened in 24.63–32.61 ms. These are single runs on a virtual display. The three movies total 8,464,272 bytes. Their render times include completed file generation. See films.json for dimensions, frame counts, hashes and run times.

[Five Studio screenshots, media and measurements](evidence/ultimate/) · [Previous measurements](evidence/mega01/measurements.json) · [Dependency inventory](sbom.cdx.json) · [Source and artwork rights](PROVENANCE.md)
