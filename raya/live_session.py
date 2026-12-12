"""An explicitly reviewed, time-limited Gemini Live session on fixed Google origins."""

import asyncio
import contextlib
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
LOCAL_TASKS = {
    "health": "evolution-health",
    "ocr": "ocr-check",
    "chart": "chart-export",
    "remember": "memory-save",
    "storyboard": "project-save",
    "source-impact": "engineering-impact",
}


def binding(p, alias):
    route = engine.config(p)["routes"].get(alias)
    require(
        route and route["provider"] == "gemini", "Yapılandırılmış Gemini rotasını seçin"
    )
    from .interaction import settings

    return digest(
        [
            cloud.binding(route),
            cloud.credential_stamp(p, route),
            voice.settings(p),
            settings(p),
        ]
    )


def shared_context(p):
    from .reactor.services import protected

    name = p.get("chat_settings", "active")
    require(name, "Önce bir sohbet seçin")
    turns = []
    for row in p.get("threads", name, [])[-3:]:
        if (
            row.get("state", "completed") == "completed"
            and row.get("user")
            and row.get("assistant")
        ):
            pair = {k: row[k][:320] for k in ("user", "assistant")}
            require(not protected(p, pair), "Korunan konuşma içeriği")
            turns.append(pair)
    return dict(thread=name, turns=turns)


def save_turn(p, thread, segments, session_id):
    from .reactor.services import protected

    with p.transaction():
        rows = p.get("threads", thread)
        if (
            rows is not None
            and p.get("chat_settings", "active") == thread
            and all(segments.values())
            and not protected(p, segments)
        ):
            rows.append(dict(segments, request=session_id, source="gemini-live"))
            p.put("threads", thread, rows[-40:])


def proposal(p, alias, seconds=30, speaker=None, with_context=False):
    from .studio import plan

    from .interaction import settings

    prefs = settings(p)
    args = dict(
        route=alias,
        seconds=seconds,
        voice=speaker or prefs["speaker"],
        language=prefs["language"],
        input_mode=prefs["key"] if prefs["global_ptt"] else "continuous",
        binding=binding(p, alias),
    )
    if with_context:
        args["conversation"] = shared_context(p)
    return plan(p, "gemini-live", args)


def validate_args(op, a):
    require(
        set(a) - {"conversation", "language", "input_mode"}
        == {"route", "seconds", "voice", "binding"}
        and a["voice"] in VOICES
        and type(a["seconds"]) is int
        and 5 <= a["seconds"] <= 120
        and re.fullmatch("[0-9a-f]{64}", a["binding"]),
        "Review live model, microphone, speaker and duration",
    )
    identifier(a["route"], "route")
    if "conversation" in a:
        ctx = a["conversation"]
        require(
            isinstance(ctx, dict) and set(ctx) == {"thread", "turns"},
            "Review conversation scope",
        )
        identifier(ctx["thread"], "thread")
        require(
            isinstance(ctx["turns"], list)
            and len(ctx["turns"]) <= 3
            and all(
                isinstance(row, dict)
                and set(row) == {"user", "assistant"}
                and all(isinstance(v, str) and 0 < len(v) <= 320 for v in row.values())
                for row in ctx["turns"]
            ),
            "Review exact excerpts",
        )


def model_metadata(p, route):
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
                data.get("name") == "models/" + model,
                "Gemini model kimliği eşleşmiyor.",
            )
            return data
    finally:
        conn.close()


def native_model(p, route):
    data = model_metadata(p, route)
    require(
        METHOD in data.get("supportedGenerationMethods", []),
        "Bu model Live ses çağrısını desteklemiyor",
    )
    return data["name"].removeprefix("models/")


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
            if receipts[args["id"]] == "evolution-health":
                data.update(
                    diagnoses=len(result.get("diagnoses", [])),
                    task_counts=result.get("tasks", {}),
                )
            if receipts[args["id"]] == "engineering-impact":
                data.update(
                    affected_files=len(result.get("dependents", [])),
                    candidate_tests=len(result.get("tests", [])),
                )
            data.update(
                {
                    k: result[k]
                    for k in ("file", "tur_available", "engine", "saved", "project")
                    if k in result
                }
            )
        return data
    require(
        name == "request_local_task"
        and len(receipts) < 4
        and isinstance(args, dict)
        and set(args) <= {"kind", "values", "text"},
        "Unsupported or exhausted tool",
    )
    kind = args.get("kind")
    require(isinstance(kind, str) and kind in LOCAL_TASKS, "Unsupported tool")
    op = LOCAL_TASKS[kind]
    fields = {
        "chart": {"values"},
        "remember": {"text"},
        "storyboard": {"text"},
        "source-impact": {"text"},
    }.get(kind, set())
    require(set(args) == {"kind"} | fields, "Invalid tool arguments")
    a = {}
    if "text" in fields:
        require(
            isinstance(args["text"], str) and 0 < len(args["text"]) <= 512,
            "Bounded text required",
        )
    if kind == "remember":
        a = dict(
            name="voice-" + uuid4().hex[:10],
            text=args["text"],
            category="preference",
            days=0,
        )
    elif kind == "storyboard":
        from .film import parse

        a = parse(args["text"])
        require(a and "scenes" in a, "Use a supported film prompt")
    elif kind == "source-impact":
        a = dict(target=args["text"])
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
    ctx = a.get("conversation")
    if ctx is not None:
        require(ctx == shared_context(p), "Konuşma değişti, yeniden inceleyin")
    route = engine.config(p)["routes"][alias]
    # Same verified credential/project/pool and quota controls as text inference.
    check()
    from . import vault

    require(
        vault.read_secret(p, "google-billing-read")
        or vault.read_secret(p, "google-oauth-refresh"),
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

    from .interaction import settings

    prefs = settings(p)
    require(
        a.get("language", prefs["language"]) == prefs["language"]
        and a.get("input_mode", prefs["key"] if prefs["global_ptt"] else "continuous")
        == (prefs["key"] if prefs["global_ptt"] else "continuous"),
        "Ses ayarları değişti; tekrar inceleyin.",
    )
    cfg = voice.settings(p)
    token = uuid4().hex
    started = time.monotonic()
    amount = (
        a["seconds"] * 128
        + 2048
        + (len(json.dumps(ctx, ensure_ascii=False).encode()) if ctx else 0)
    )
    require(amount <= engine.config(p)["budget"], "Canlı oturum token bütçesini aşıyor")
    cloud.reserve(
        p, alias, route, {"max_output_tokens": 1024}, amount, token, live=True
    )
    state = "failed"
    peak_tokens = 0
    receipts = {}
    counts = {"input_bytes": 0, "output_bytes": 0, "interruptions": 0}

    async def session():
        gain = InputGain(cfg)
        incoming = queue.Queue(10)
        playback = queue.Queue(32)
        muted = False
        meter = getattr(emit, "meter", None)
        last_meter = 0.0

        def level_event(state, pcm=None):
            nonlocal last_meter
            if meter and (pcm is None or time.monotonic() - last_meter >= 0.05):
                from .signal_audio import level

                last_meter = time.monotonic()
                meter(state, level(pcm) if pcm else 0)

        def capture(indata, frames, timing, status):
            if (
                not muted
                and not (getattr(emit, "muted", None) and emit.muted.is_set())
                and not status
                and not incoming.full()
            ):
                incoming.put_nowait(bytes(indata))
                level_event("Listening", bytes(indata))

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
                if remainder:
                    level_event("Speaking", remainder[: len(outdata)])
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
                                        "enum": list(LOCAL_TASKS),
                                    },
                                    "text": {"type": "STRING"},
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
            if prefs["language"] == "tr"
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
                if ctx and ctx["turns"]:
                    turns = [
                        types.Content(role=role, parts=[types.Part(text=row[key])])
                        for row in ctx["turns"]
                        for role, key in (("user", "user"), ("model", "assistant"))
                    ]
                    await live.send_client_content(turns=turns, turn_complete=False)
                segments = {"user": "", "assistant": ""}
                with (
                    audio_client() as sd,
                    contextlib.ExitStack() as devices,
                    sd.RawOutputStream(
                        device=selected_device(cfg, "speaker"),
                        samplerate=24000,
                        channels=1,
                        dtype="int16",
                        callback=play,
                    ),
                ):
                    from .hotkey import SessionKey

                    key_control = None
                    if prefs["global_ptt"]:
                        key_control = SessionKey(prefs["key"], prefs["toggle"])
                        devices.callback(key_control.close)
                    mic = contextlib.ExitStack()
                    devices.callback(mic.close)
                    capturing = False

                    def open_mic():
                        mic.enter_context(
                            sd.RawInputStream(
                                device=selected_device(cfg, "microphone"),
                                samplerate=16000,
                                channels=1,
                                dtype="int16",
                                blocksize=320,
                                callback=capture,
                            )
                        )
                        level_event("Listening")

                    if not key_control and not (
                        getattr(emit, "muted", None) and emit.muted.is_set()
                    ):
                        open_mic()
                        capturing = True
                    if emit:
                        emit(
                            "Gemini Live · "
                            + (
                                prefs["key"] + " ile konuş"
                                if key_control
                                else "Mikrofon açık"
                            )
                            + "\n"
                        )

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
                                    segments.update(user="", assistant="")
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
                                if msg:
                                    for field in (
                                        "input_transcription",
                                        "output_transcription",
                                    ):
                                        t = getattr(msg, field, None)
                                        if t and t.text:
                                            if emit:
                                                emit(t.text[:512])
                                            if ctx:
                                                key = (
                                                    "user"
                                                    if field == "input_transcription"
                                                    else "assistant"
                                                )
                                                segments[key] = (
                                                    segments[key] + t.text[:4096]
                                                )[:4096]
                                    if msg.turn_complete and ctx:
                                        save_turn(p, ctx["thread"], segments, token)
                                        segments.update(user="", assistant="")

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
                            require(
                                not key_control or not key_control.problem,
                                "Global tuş bağlantısı kesildi.",
                            )
                            wanted = not muted and (
                                key_control is None or key_control.held.is_set()
                            )
                            if wanted and not capturing:
                                open_mic()
                                capturing = True
                            elif not wanted and capturing:
                                mic.close()
                                capturing = False
                                while not incoming.empty():
                                    pcm = incoming.get_nowait()
                                    if not muted:
                                        pcm, _ = gain.process(pcm)
                                        await live.send_realtime_input(
                                            audio=types.Blob(
                                                data=pcm,
                                                mime_type="audio/pcm;rate=16000",
                                            )
                                        )
                                await live.send_realtime_input(audio_stream_end=True)
                                level_event("Muted" if muted else "Thinking")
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
        from . import studio

        with p.transaction():
            for ident in receipts:
                if p.get("requests", ident, {}).get("state") == "pending":
                    studio.cancel(p, ident)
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
