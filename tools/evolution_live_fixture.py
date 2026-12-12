"""Exercise the installed Google SDK types and local lifecycle using in-memory devices and transport."""

import asyncio
from contextlib import asynccontextmanager, contextmanager
from types import SimpleNamespace
from unittest.mock import patch


def exercise(p):
    from google import genai
    from google.genai import types
    from raya import engine, cloud, vault, live_session, voice_audio

    route = dict(
        provider="gemini", model="fixture-native", project="123", account="fixture"
    )
    with p.transaction():
        p.put("threads", "trial", [dict(user="Dün", assistant="Tamam")])
        p.put("chat_settings", "active", "trial")
        cloud.enable(p)
        engine.configure(p, dict(routes={"fixture": route}, offline=False, budget=8192))
    outcomes = []
    for reason in ("cancel", "disconnect"):
        opened = set()
        transitions = []
        sends = []
        callbacks = {}
        history_sent = []

        @contextmanager
        def device(kind, callback):
            opened.add(kind)
            callbacks[kind] = callback
            try:
                if kind == "input":
                    callback(bytes(640), 320, None, None)
                yield
            finally:
                opened.remove(kind)
                transitions.append(kind + " closed")

        sd = SimpleNamespace(
            RawInputStream=lambda **k: device("input", k["callback"]),
            RawOutputStream=lambda **k: device("output", k["callback"]),
        )

        @asynccontextmanager
        async def connect(model, config):
            assert (
                isinstance(config, types.LiveConnectConfig) and model == route["model"]
            )

            assert config.system_instruction == "Use Turkish."
            assert (
                config.speech_config.voice_config.prebuilt_voice_config.voice_name
                == "Charon"
            )

            async def receive():
                while not sends:
                    await asyncio.sleep(0.005)
                yield types.LiveServerMessage(
                    server_content=types.LiveServerContent(
                        model_turn=types.Content(
                            role="model",
                            parts=[
                                types.Part.from_bytes(
                                    data=b"\1\1" * 480, mime_type="audio/pcm;rate=24000"
                                )
                            ],
                        ),
                        input_transcription=types.Transcription(text="merhaba"),
                        output_transcription=types.Transcription(text="selam"),
                        turn_complete=True,
                    )
                )
                out = bytearray(96)
                callbacks["output"](out, 48, None, None)
                assert any(out), "missing PCM playback"
                yield types.LiveServerMessage(
                    server_content=types.LiveServerContent(interrupted=True)
                )
                out = bytearray(96)
                callbacks["output"](out, 48, None, None)
                assert not any(out), "interrupted PCM remained buffered"
                if reason == "disconnect":
                    raise ConnectionError("fixture disconnected")
                await asyncio.sleep(30)

            async def send_client_content(turns, turn_complete):
                assert [t.role for t in turns] == [
                    "user",
                    "model",
                ] and not turn_complete
                history_sent.extend(t.parts[0].text for t in turns)

            async def send_realtime_input(audio):
                assert isinstance(audio, types.Blob) and len(audio.data) == 640
                sends.append(len(audio.data))

            try:
                yield SimpleNamespace(
                    receive=receive,
                    send_realtime_input=send_realtime_input,
                    send_client_content=send_client_content,
                )
            finally:
                transitions.append("transport closed")

        @asynccontextmanager
        async def client():
            try:
                yield SimpleNamespace(live=SimpleNamespace(connect=connect))
            finally:
                transitions.append("client closed")

        @contextmanager
        def audio():
            yield sd

        def check():
            if reason == "cancel" and "interrupted" in transitions:
                raise engine.Cancelled()

        def emit(s):
            if "kesildi" in s:
                transitions.append("interrupted")

        with (
            patch.object(vault, "read_secret", return_value="nonsecret-fixture"),
            patch.object(cloud, "google_unbilled", return_value={"unbilled": True}),
            patch.object(live_session, "native_model", return_value=route["model"]),
            patch.object(
                genai, "Client", side_effect=lambda **k: SimpleNamespace(aio=client())
            ),
            patch.object(voice_audio, "audio_client", audio),
        ):
            args = live_session.proposal(p, "fixture", 5)["content"]
            if reason == "disconnect":
                args["conversation"] = live_session.shared_context(p)
            try:
                live_session.perform(p, "gemini-live", args, check, emit)
            except engine.Cancelled:
                assert reason == "cancel"
            except ValueError as exc:
                assert reason == "disconnect" and "ConnectionError" in str(exc), str(
                    exc
                )
            else:
                raise AssertionError("expected terminal fault")
        assert (
            not opened
            and sends == [640]
            and set(transitions)
            == {
                "interrupted",
                "input closed",
                "output closed",
                "transport closed",
                "client closed",
            }
        ), transitions
        assert history_sent == (["Dün", "Tamam"] if reason == "disconnect" else [])
        rows = p.get("threads", "trial")
        assert len(rows) == (2 if reason == "disconnect" else 1)
        if reason == "disconnect":
            assert rows[-1]["user"] == "merhaba" and rows[-1]["assistant"] == "selam"
        outcomes.append(
            dict(
                case=reason,
                transitions=transitions,
                input_bytes=sends[0],
                playback_verified=True,
                prior_turns_disclosed=len(history_sent) // 2,
                transcript_saved=reason == "disconnect",
            )
        )
    states = sorted(r["state"] for r in p.all("cloud_reservations").values())
    assert states == ["cancelled", "failed"], states
    return dict(
        verification="in-memory devices and transport, real installed Google GenAI SDK schemas",
        scenarios=outcomes,
        quota_states=states,
        authenticated=False,
    )
