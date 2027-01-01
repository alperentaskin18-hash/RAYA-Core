"""Create an licensed source ZIP with an explicit reviewed file allowlist."""

import argparse
import hashlib
from pathlib import Path
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
FILES = """
SKILL_STUDIO.md
RAYA_Studio.pyw
raya/skill_lab.py
raya/skill_media.py
raya/skill_panel.py
raya/skill_guides.json
tests/test_skill_studio.py
AUTONOMOUS.md
evidence/evolution/autonomous-v1.json
raya/evolution_view.py
.github/workflows/autonomous.yml
raya/evolution_remote.py
tools/autonomy_task.ps1
raya/autonomous.py
raya/evolution_code.py
tests/test_autonomous.py
MEGA03.md
evidence/mega03/live-fixture.json
evidence/mega03/measurements.json
raya/hotkey.py
raya/interaction.py
tests/test_mega03.py
EVOLUTION.md
evidence/evolution/regression.json
evidence/evolution/workflows.json
evidence/evolution/live-dependencies.json
evidence/evolution/live-fixture.json
evidence/evolution/staging.json
tools/evolution_live_fixture.py
evidence/evolution/chart-export.png
evidence/evolution/evolution-health.png
evidence/evolution/metrics.json
evidence/evolution/ocr.json
evidence/evolution/project-save.png
evidence/evolution/schedule.png
evidence/evolution/source.json
evidence/evolution/speech.json
evidence/evolution/spoken.json
evidence/evolution/studio-timing.json
raya/methods.py
raya/worker_health.py
tools/evolution_acceptance.py
evidence/evolution/films.json
evidence/evolution/ilk-isik.mp4
evidence/evolution/kiyi-isareti.mp4
evidence/evolution/sis-gecidi.mp4
raya/calendar_rules.py
raya/charts.py
raya/evolution_support.py
raya/intelligence.py
raya/presentation.py
raya/story_language.py
raya/engineering.py
raya/evolution.py
raya/live_session.py
raya/signal_audio.py
tests/test_evolution.py
evidence/ultimate/4k-cues.json
evidence/ultimate/regression.json
ULTIMATE.md
evidence/ultimate/adapters.json
evidence/ultimate/agents.png
evidence/ultimate/camera-fixture.json
evidence/ultimate/camera.png
evidence/ultimate/dashboard.png
evidence/ultimate/memory-save.png
evidence/ultimate/metrics.json
evidence/ultimate/pdf-ocr.json
evidence/ultimate/project-save.png
evidence/ultimate/speech.json
evidence/ultimate/studio-timing.json
raya/asset_library.py
raya/core_commands.py
raya/portable.py
raya/reminder_output.py
raya/resources.py
raya/reviewed_input.py
raya/transfer_io.py
tools/ultimate_hud.py
raya/documents.py
raya/editing.py
raya/teams.py
evidence/ultimate/films.json
evidence/ultimate/moon-relay.mp4
evidence/ultimate/ocr.json
evidence/ultimate/rain-line.mp4
evidence/ultimate/tidal-clocks.mp4
raya/maintenance.py
tools/ultimate_acceptance.py
raya/film.py
raya/document_ocr.py
raya/context.py
evidence/ultimate/checkpoints.txt
raya/dependencies.py
raya/files.py
raya/intents.py
raya/workbench.py
tests/test_ultimate.py
STUDIO.md
evidence/mega01/01-home.png
evidence/mega01/05-workflows.png
evidence/mega01/acceptance.json
evidence/mega01/measurements.json
evidence/mega01/studio.png
evidence/mega01/workspace.png
raya/dialogs.py
tools/studio_acceptance.py
evidence/mega01/listening-valley.json
evidence/mega01/listening-valley.mp4
raya/cinema.py
evidence/mega01/pocket-atlas.json
evidence/mega01/pocket-atlas.mp4
raya/shorts.py
evidence/mega01/signal-keeper.json
evidence/mega01/signal-keeper.mp4
raya/media_studio.py
raya/motion.py
tools/studio_demo.py
raya/flows.py
raya/scheduler.py
raya/agents.py
raya/gestures.py
raya/camera.py
raya/computer.py
evidence/mega01/checkpoints.txt
raya/studio.py
raya/studio_hud.py
tests/test_studio.py
raya/reactor/__init__.py raya/reactor/live_ui.py raya/reactor/pages.py raya/reactor/operator.py
raya/reactor/raya_hud.py raya/reactor/services.py raya/reactor/weather.py
raya/reactor/reference.png raya/reactor/reactor_art.png raya/reactor/reactor_clean.png
tools/reactor_acceptance.py tests/test_reactor.py
raya/audio_settings.py tests/test_audio_center.py
evidence/day08-1/01-provider-menu.png evidence/day08-1/02-provider-editor.png
evidence/day08-1/03-settings.png evidence/day08-1/04-audio-center.png
evidence/day08/01-home.png evidence/day08/02-skills.png evidence/day08/03-tasks.png
evidence/day08/04-ai.png evidence/day08/05-workflows.png evidence/day08/06-security.png
evidence/day08/07-settings.png evidence/day08/measurements.json
LICENSE NOTICE .gitattributes .github/workflows/ci.yml .gitignore CONTRIBUTING.md PROVIDERS.md CLOUD.md VOICE.md PROVENANCE.md README.md
RELEASE-NOTES.md SECURITY.md pyproject.toml raya/__init__.py
development_targets/percent.py development_targets/distinct.py development_targets/nonempty_lines.py
raya/cloud.py raya/control.py raya/cloud_hud.py raya/chatgpt_auth.py raya/dev_runner.py raya/development.py
raya/__main__.py raya/ai_settings.py raya/ai_protocol.py raya/engine.py raya/core.py raya/dashboard.py raya/desktop.py raya/exports.py raya/goals.py
raya/hud.py raya/index.py raya/learning.py raya/local.py raya/provider.py raya/runtime.py
raya/speech.ps1 raya/speech.py raya/storage.py raya/vault.py raya/visual.py raya/worker.py raya/voice.py raya/voice_audio.py raya/voice_hud.py
sbom.cdx.json tests/local_inference.py tests/test_boundaries.py tests/test_engine.py tests/test_hud.py
tests/test_interface.py tests/test_mvp.py tests/test_outputs.py tests/test_services.py tests/test_voice.py tests/voice_inference.py
tests/test_cloud.py tests/test_development.py tools/day07_acceptance.py tools/package.py tools/verify_package.py
""".split()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    destination = parser.parse_args().destination.resolve()
    if destination.is_relative_to(ROOT):
        parser.error("choose a destination outside the checkout")
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as temp:
        temp.close()
        path = Path(temp.name)
        try:
            with zipfile.ZipFile(path, "w") as output:
                for name in sorted(FILES):
                    source = ROOT / name
                    if source.resolve() != source or not source.is_file():
                        raise ValueError("invalid allowlisted file: " + name)
                    info = zipfile.ZipInfo(name)
                    info.create_system = 3
                    info.external_attr = 0o100644 << 16
                    output.writestr(
                        info, source.read_bytes(), compress_type=zipfile.ZIP_STORED
                    )
            if path.stat().st_size >= 200 * 1024**2:
                raise ValueError("source ZIP exceeds budget")
            # Publish only a complete archive, preserving any existing destination.
            destination.hardlink_to(path)
        finally:
            path.unlink(missing_ok=True)
    print(
        destination.stat().st_size, hashlib.sha256(destination.read_bytes()).hexdigest()
    )


if __name__ == "__main__":
    main()
