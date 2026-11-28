# Source provenance and inventory

The project-specific Python, PowerShell and Tk code was independently generated for this project with Codex. The tests use original synthetic text, goal records, images and local server responses. The manual inference fixture generates its weights from code. The avatar consists of original Tk canvas geometry.

The Python standard library supplies the headless CLI services. SQLite, Tcl/Tk and Windows services are provided by the platform. Optional image features use Pillow. A local model server and model weights are separately supplied by the operator. Review the terms of the selected server, model and any binary dependencies before redistributing them. sbom.cdx.json inventories direct source-package prerequisites and selected validation components with their observed versions and license identifiers.

The source packager enumerates the distributed files. Original project materials include the application in raya/, synthetic fixtures and acceptance checks in tests/, packaging and verification utilities in tools/, CI configuration and the accompanying documentation. Third-party actions in the CI configuration are referenced by commit. Their code is obtained by the CI runner.

The provider engine and its protocol fixtures were written for this repository. The adapters use Python standard-library HTTP, TLS and JSON support. The loopback fixtures contain synthetic model responses and credentials. No provider SDK, model weights or additional runtime dependency is distributed.

The voice engine, its PCM fixtures and Tk acceptance checks were written for this repository. Offline verification used separately installed PocketSphinx and eSpeak NG. The optional reference benchmark fetches one SHA-256-pinned recording from the upstream PocketSphinx test suite. Dependencies, model weights and that recording are acquired separately from the R.A.Y.A source package. See [voice setup and verification](VOICE.md).

The cloud control center, quota ledger, OAuth fixtures, development harness and three acceptance targets were written for this repository. The targets contain a feature stub, a seeded defect and an optimization baseline. The orchestration tests use synthetic provider evidence and a separate identity-function fixture. Git and Linux libseccomp are operator-supplied system components. Optional WSL provides the Linux environment on Windows. See the [cloud control guide](CLOUD.md) for protocol references.

The owner supplied the REACTOR HUD V6.1 archive for desktop integration (SHA-256 `e3cc9ad5af72882309c1bfa07c9ddb3a45760cabfb7df599d82cf38adc981f8a`). The renderer, live UI, Turkish page layouts and weather client originate from that archive. The three PNG assets are byte-identical copies. The adapter, desktop acceptance harness and screenshots were produced for this integration. The archive supplied no separate license document or asset authorship record. Public redistribution of the supplied artwork and derivative screenshots requires owner-confirmed rights.

### Studio update

The Studio modules, tests, storyboards, rig, scene functions and three demonstration films were developed in this checkout. The films contain procedural graphics and locally rendered text. They use no imported footage, model weights or narration. The HUD screenshots use the existing REACTOR assets and a temporary profile. The optional camera detector loads its cascade from the operator's OpenCV installation.

The Studio extra uses NumPy, MSS, pynput and the headless OpenCV wheel. Linux input also uses python-xlib through pynput. Their binaries and associated notices remain with their respective distributions. FFmpeg and Tesseract are external executables. FFmpeg licensing depends on its build and enabled codecs. See the component inventory for the locally observed configurations.

### Mega Update 01.1

The application changes, acceptance scripts and three new procedural films in evidence/ultimate were made in this checkout. The movies use the independent renderer, locally drawn shapes and captions. Their input prompts, dimensions, durations and SHA-256 digests are recorded in films.json. The five new screenshots capture the integrated Studio panels on a temporary virtual desktop. The earlier qualification about public redistribution of REACTOR artwork still applies.

Optional MediaPipe Tasks uses an operator-supplied hand landmark model. The operator must check its individual license and digest. OpenCV cascade data retains its upstream terms. Optional Poppler renders a selected PDF page through an external process. TkDND is used only if the Tk installation provides it. No new interpreter, native binary, language data, landmark model or third-party media is included in the checkout.

The dependency manager can retrieve the Turkish language file from tesseract-ocr/tessdata_fast revision 87416418657359cb625c412a48b6e1d6d41c29bd (Apache-2.0). Its other supported download is the optional Gyan FFmpeg full build for Windows x64. The SHA-256 corresponds to the Gyan.FFmpeg 8.1.1 Microsoft WinGet manifest. The complete original archive is retained with its build-specific licensing materials. Check the build terms, codecs and corresponding source requirements before redistributing any separately installed binary. Imported stills and audio retain the source and license the operator declares. A declaration provides traceability and requires independent rights review before publication.

Sources: [language data](https://github.com/tesseract-ocr/tessdata_fast/tree/87416418657359cb625c412a48b6e1d6d41c29bd), [binary manifest](https://github.com/microsoft/winget-pkgs/tree/master/manifests/g/Gyan/FFmpeg/8.1.1), [FFmpeg build information](https://www.gyan.dev/ffmpeg/builds/), [MediaPipe](https://github.com/google-ai-edge/mediapipe), [Poppler](https://poppler.freedesktop.org/).

### Mega Update 02

The three films under evidence/evolution were rendered locally from original Turkish prompts, scene motifs and procedural drawings in this repository. The four Studio screen captures use a temporary Linux virtual desktop. Existing artwork clearance remains as recorded above. No model weights or third-party footage were added. The recorded English calibration sample was retrieved for measurement only. The English command trial used local eSpeak NG synthesis. Tesseract language data and external executables remain separate installations.

The optional official Google GenAI Python SDK is Apache-2.0. Version 2.34.0 was exercised locally with its real data types and in-memory devices and transport. Its separately distributed dependencies retain their own notices. The minimum Core installation has no new mandatory third-party library. [SDK source and license](https://github.com/googleapis/python-genai) · [Installed optional dependency metadata](evidence/evolution/live-dependencies.json) · [Verification and limitations](EVOLUTION.md)
