"""An explicitly reviewed, time-limited Gemini Live session on fixed Google origins."""

import asyncio
import http.client
import json
import queue
import re
import threading
import time
from uuid import uuid4
from . import cloud, engine, voice
from .core import digest, identifier, require

VOICES = ("Aoede", "Kore", "Puck", "Charon", "Fenrir")
METHOD = "bidiGenerateContent"


def binding(p, alias):
    route = engine.config(p)["routes"].get(alias)
    require(
        route and route["provider"] == "gemini", "Yapılandırılmış Gemini rotasını seçin"
    )
    return digest(
        [cloud.binding(route), cloud.credential_stamp(p, route), voice.settings(p)]
    )


def proposal(p, alias, seconds=30, speaker="Aoede"):
    from .studio import plan

    return plan(
        p,
        "gemini-live",
        dict(route=alias, seconds=seconds, voice=speaker, binding=binding(p, alias)),
    )


def validate_args(op, a):
    require(
        set(a) == {"route", "seconds", "voice", "binding"}
        and a["voice"] in VOICES
        and type(a["seconds"]) is int
        and 5 <= a["seconds"] <= 120
        and re.fullmatch("[0-9a-f]{64}", a["binding"]),
        "Review live model, microphone, speaker and duration",
    )
    identifier(a["route"], "route")


def native_model(p, route):
    """Read methods on the exact native model, including Live-only aliases."""
    from urllib.parse import quote

    model = route["model"].removeprefix("models/")
    require(
        re.fullmatch(r"[a-zA-Z0-9._-]{1,200}", model),
        "Geçerli bir yerel Gemini model kimliği gerekli",
    )
    key = engine.credential(p, "gemini", route)
    require(key, "Gemini anahtarı kasada bulunamadı")
    conn = http.client.HTTPSConnection("generativelanguage.googleapis.com", timeout=5)
    try:
        conn.request(
            "GET",
            "/v1beta/models/" + quote(model, safe=""),
            headers={"x-goog-api-key": key},
        )
        with conn.getresponse() as res:
            require(res.status == 200, f"Gemini model erişimi HTTP {res.status}")
            raw = res.read(65537)
            require(len(raw) <= 65536, "Model metadata too large")
            data = json.loads(raw)
            require(
                data.get("name") == "models/" + model
                and METHOD in data.get("supportedGenerationMethods", []),
                "Bu model Live ses çağrısını desteklemiyor",
            )
            return model
    finally:
        conn.close()


def local_tool(p, receipts, name, args):
    from . import studio

    if name == "task_status":
        require(
            set(args) == {"id"} and args["id"] in receipts, "Unknown session request"
        )
        r = p.get("requests", args["id"], {})
        data = dict(state=r.get("state", "unknown"))
        if data["state"] == "completed":
            result = r.get("result", {})
            data.update(
                {
                    k: result[k]
                    for k in ("file", "tur_available", "engine")
                    if k in result
                }
            )
        return data
    require(
        name == "request_local_task"
        and len(receipts) < 4
        and set(args) <= {"kind", "values"},
        "Unsupported or exhausted tool",
    )
    op = {
        "health": "evolution-health",
        "ocr": "ocr-check",
        "chart": "chart-export",
    }.get(args.get("kind"))
    require(op, "Unsupported tool")
    a = {}
    if op == "chart-export":
        vals = args.get("values")
        require(isinstance(vals, list) and 1 <= len(vals) <= 32, "Invalid dataset")
        a = dict(
            studio.example(op),
            name="voice-" + uuid4().hex[:10],
            values=vals,
            labels=[str(i + 1) for i in range(len(vals))],
        )
    with p.transaction():
        req = studio.plan(p, op, a)
    receipts[req["id"]] = op
    return {"request": req["id"], "state": "pending"}


def perform(p, op, a, check, emit):
    from .voice_audio import selected_device, audio_client

    alias = a["route"]
    require(
        not engine.config(p)["offline"] and cloud.strict(p),
        "Canlı ses için doğrulanmış ücretsiz bir çevrimiçi rota gerekir",
    )
    require(
        binding(p, alias) == a["binding"],
        "Rota, anahtar veya aygıt değişti; yeniden inceleyin",
    )
    route = engine.config(p)["routes"][alias]
    # Same verified credential/project/pool and quota controls as text inference.
    check()
    from . import vault

    require(
        vault.read_secret(p, "google-billing-read"),
        "Google billing read credential required",
    )
    model = native_model(p, route)
    with p.transaction():
        p.put(
            "gemini_live_models",
            alias,
            dict(
                binding=cloud.binding(route),
                credential=cloud.credential_stamp(p, route),
                time=int(time.time()),
                models=[model],
            ),
        )
    try:
        from google import genai
        from google.genai import types
    except ImportError as exc:
        raise ValueError("Gemini Live için .[live,voice] kurun") from exc
    from .signal_audio import InputGain

    cfg = voice.settings(p)
    token = uuid4().hex
    started = time.monotonic()
    amount = a["seconds"] * 128 + 2048
    require(amount <= engine.config(p)["budget"], "Canlı oturum token bütçesini aşıyor")
    cloud.reserve(
        p, alias, route, {"max_output_tokens": 1024}, amount, token, live=True
    )
    state = "failed"
    peak_tokens = 0
    counts = {"input_bytes": 0, "output_bytes": 0, "interruptions": 0}

    async def session():
        gain = InputGain(cfg)
        incoming = queue.Queue(10)
        playback = queue.Queue(32)
        receipts = {}
        muted = False

        def capture(indata, frames, timing, status):
            if not muted and not status and not incoming.full():
                incoming.put_nowait(bytes(indata))

        audio_lock = threading.Lock()
        remainder = b""

        def play(outdata, frames, timing, status):
            nonlocal remainder
            with audio_lock:
                while len(remainder) < len(outdata):
                    try:
                        remainder += playback.get_nowait()
                    except queue.Empty:
                        break
                outdata[:] = remainder[: len(outdata)].ljust(len(outdata), b"\0")
                remainder = remainder[len(outdata) :]

        options = types.LiveConnectConfig(
            response_modalities=["AUDIO"],
            max_output_tokens=1024,
            input_audio_transcription={},
            output_audio_transcription={},
            tools=[
                {
                    "function_declarations": [
                        {
                            "name": "request_local_task",
                            "description": "Propose a local task for independent approval",
                            "parameters": {
                                "type": "OBJECT",
                                "properties": {
                                    "kind": {
                                        "type": "STRING",
                                        "enum": ["health", "ocr", "chart"],
                                    },
                                    "values": {
                                        "type": "ARRAY",
                                        "items": {"type": "NUMBER"},
                                    },
                                },
                                "required": ["kind"],
                            },
                        },
                        {
                            "name": "task_status",
                            "description": "Read the real status of this session proposal",
                            "parameters": {
                                "type": "OBJECT",
                                "properties": {"id": {"type": "STRING"}},
                                "required": ["id"],
                            },
                        },
                    ]
                }
            ],
            speech_config={
                "voice_config": {"prebuilt_voice_config": {"voice_name": a["voice"]}}
            },
            system_instruction="Use Turkish."
            if cfg["language"] == "tr"
            else "Use English.",
        )
        key = engine.credential(p, "gemini", route)
        import hashlib

        require(
            hashlib.sha256(key.encode()).hexdigest()
            == p.get("gemini_live_models", alias)["credential"]
            and binding(p, alias) == a["binding"],
            "Live credential or devices changed",
        )
        # Fixed base URL prevents SDK environment variables from redirecting this credential.
        async with genai.Client(
            api_key=key,
            vertexai=False,
            http_options={
                "base_url": "https://generativelanguage.googleapis.com",
                "api_version": "v1beta",
            },
        ).aio as client:
            async with client.live.connect(model=model, config=options) as live:
                check()
                with (
                    audio_client() as sd,
                    sd.RawInputStream(
                        device=selected_device(cfg, "microphone"),
                        samplerate=16000,
                        channels=1,
                        dtype="int16",
                        blocksize=320,
                        callback=capture,
                    ),
                    sd.RawOutputStream(
                        device=selected_device(cfg, "speaker"),
                        samplerate=24000,
                        channels=1,
                        dtype="int16",
                        callback=play,
                    ),
                ):
                    if emit:
                        emit("Mikrofon açık · Gemini Live\n")

                    async def send():
                        while True:
                            check()
                            if muted:
                                await asyncio.sleep(0.02)
                                continue
                            try:
                                pcm = incoming.get_nowait()
                            except queue.Empty:
                                await asyncio.sleep(0.01)
                                continue
                            pcm, _ = gain.process(pcm)
                            if getattr(emit, "muted", None) and emit.muted.is_set():
                                continue
                            await live.send_realtime_input(
                                audio=types.Blob(
                                    data=pcm, mime_type="audio/pcm;rate=16000"
                                )
                            )

                            counts["input_bytes"] += len(pcm)

                    async def receive():
                        nonlocal peak_tokens
                        nonlocal remainder
                        while True:
                            async for event in live.receive():
                                check()
                                usage = getattr(event, "usage_metadata", None)
                                if usage:
                                    count = getattr(usage, "total_token_count", None)
                                    if type(count) is int:
                                        peak_tokens = max(peak_tokens, count)
                                        require(
                                            peak_tokens <= amount,
                                            "Canlı oturum bütçesi doldu",
                                        )
                                if event.tool_call:
                                    responses = []
                                    for call in event.tool_call.function_calls[:4]:
                                        try:
                                            data = local_tool(
                                                p, receipts, call.name, call.args or {}
                                            )
                                            if "request" in data and getattr(
                                                emit, "review_local", None
                                            ):
                                                emit.review_local(data["request"])
                                            if emit and "request" in data:
                                                emit(
                                                    "Onay bekleniyor · "
                                                    + data["request"]
                                                    + "\n"
                                                )
                                        except (ValueError, TypeError, KeyError):
                                            data = {"state": "refused"}
                                        responses.append(
                                            types.FunctionResponse(
                                                id=call.id,
                                                name=call.name,
                                                response=data,
                                            )
                                        )
                                    await live.send_tool_response(
                                        function_responses=responses
                                    )
                                msg = event.server_content
                                if msg and msg.interrupted:
                                    counts["interruptions"] += 1
                                    with audio_lock:
                                        remainder = b""
                                        while not playback.empty():
                                            try:
                                                playback.get_nowait()
                                            except queue.Empty:
                                                break
                                    if emit:
                                        emit("Ses kesildi\n")
                                if event.data:
                                    counts["output_bytes"] += len(event.data)
                                    require(
                                        len(event.data) <= 262144
                                        and not playback.full(),
                                        "Ses oynatma kuyruğu doldu",
                                    )
                                    from .voice_audio import volume_pcm

                                    playback.put_nowait(
                                        next(
                                            volume_pcm(
                                                (
                                                    (24000, chunk)
                                                    for chunk in (event.data,)
                                                ),
                                                cfg["volume"],
                                            )
                                        )[1]
                                    )
                                if msg and emit:
                                    for field in (
                                        "input_transcription",
                                        "output_transcription",
                                    ):
                                        t = getattr(msg, field, None)
                                        if t and t.text:
                                            emit(t.text[:512])

                    tasks = [
                        asyncio.create_task(send()),
                        asyncio.create_task(receive()),
                    ]
                    try:
                        ends = time.monotonic() + a["seconds"]
                        while time.monotonic() < ends:
                            check()
                            muted = bool(
                                getattr(emit, "muted", None) and emit.muted.is_set()
                            )
                            if muted:
                                while not incoming.empty():
                                    try:
                                        incoming.get_nowait()
                                    except queue.Empty:
                                        break
                            for task in tasks:
                                if task.done():
                                    task.result()
                                    raise ValueError("Canlı bağlantı kapandı")
                            await asyncio.sleep(0.04)
                    finally:
                        for task in tasks:
                            task.cancel()
                        await asyncio.gather(*tasks, return_exceptions=True)

    try:
        # Bound connect, session and SDK shutdown; cancellation also applies during connect.
        async def supervised():
            task = asyncio.create_task(session())
            try:
                while not task.done():
                    check()
                    require(
                        time.monotonic() - started < a["seconds"] + 10,
                        "Canlı oturum zaman aşımı",
                    )
                    await asyncio.sleep(0.04)
                return await task
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

        asyncio.run(supervised())
        state = "completed"
    except engine.Cancelled:
        state = "cancelled"
        raise
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(
            "Gemini Live bağlantısı veya ses aygıtı kapandı · " + type(exc).__name__
        ) from None
    finally:
        cloud.settle(
            p,
            token,
            dict(
                usage={},
                state=state,
                latency_ms=round((time.monotonic() - started) * 1000),
            ),
        )
    return dict(
        state=state,
        route=alias,
        raw_audio_saved=False,
        peak_reported_tokens=peak_tokens or None,
        **counts,
    )
