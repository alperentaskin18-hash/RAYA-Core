"""Approval-scoped AI routing, accounting and bounded HTTP generation."""

import contextlib
import http.client
import io
import json
import socket
import threading
import time

from . import ai_protocol as wire
from . import cloud, vault
from .core import Profile, digest, encode, identifier, propose, require, text_field

DEFAULT = {
    "offline": True,
    "routes": {},
    "preferred": "auto",
    "max_output_tokens": 256,
    "budget": 65536,
    "retries": 0,
}
FEATURES = {"stream", "structured", "tools", "vision"}


def integer(value, low, high, field):
    require(type(value) is int and low <= value <= high, "invalid " + field)
    return value


def config(profile):
    return profile.settings().get("ai", DEFAULT)


def configure(profile, patch):
    require(
        isinstance(patch, dict) and patch.keys() <= DEFAULT.keys(), "unknown AI setting"
    )
    cfg = dict(config(profile), **patch)
    require(type(cfg["offline"]) is bool, "invalid offline mode")
    integer(cfg["max_output_tokens"], 1, 32768, "output limit")
    integer(cfg["budget"], 1, 2000000, "budget")
    integer(cfg["retries"], 0, 2, "retries")
    routes = cfg["routes"]
    require(isinstance(routes, dict) and len(routes) <= 32, "invalid routes")
    for alias, route in routes.items():
        identifier(alias, "route alias")
        require(
            alias != "auto"
            and isinstance(route, dict)
            and route.keys()
            <= {
                "provider",
                "model",
                "features",
                "context_tokens",
                "port",
                "account",
                "project",
                "pool",
                "credential",
                "upstream",
                "responses_url",
            },
            "invalid route",
        )
        provider = route.get("provider")
        require(provider in wire.HOSTS, "unknown provider")
        for field in ("account", "project", "pool", "credential"):
            if field in route:
                identifier(route[field], field)
        if "upstream" in route:
            require(
                provider == "omniroute"
                and route["upstream"] in wire.HOSTS
                and route["upstream"] != "omniroute",
                "invalid upstream mapping",
            )
        if provider == "chatgpt":
            registration = profile.get("oauth", "registration", {})
            require(
                registration.get("responses_url")
                and registration["responses_url"] == route.get("responses_url"),
                "registered Responses destination required",
            )
        cloud.address(route)
        if provider in cloud.NEW:
            cloud.enable(profile)
        model = text_field(route.get("model"), "model", 256)
        require(model.isprintable(), "invalid model")
        features = route.get("features", [])
        require(
            isinstance(features, list) and set(features) <= FEATURES, "invalid features"
        )
        integer(route.get("context_tokens", 32768), 1, 2000000, "model context limit")
        if "port" in route:
            require(
                provider in wire.LOCAL or provider == "omniroute",
                "cloud destination is fixed",
            )
            integer(route["port"], 1, 65535, "local port")
    cloud.check_pools(routes)
    require(
        cfg["preferred"] == "auto" or cfg["preferred"] in routes,
        "unknown preferred route",
    )
    profile.put(
        "profile", "preferences", dict(profile.settings(), provider="engine", ai=cfg)
    )
    return cfg


def port(route):
    return route.get(
        "port",
        {"ollama": 11434, "llama.cpp": 8080, "omniroute": 20128}.get(
            route["provider"], 443
        ),
    )


def endpoint(route):
    host, path = cloud.address(route)
    if route["provider"] in wire.LOCAL or route["provider"] == "omniroute":
        return f"http://{host}:{port(route)}{path}"
    return f"https://{host}{path}"


def credential(profile, provider, route=None):
    if provider == "chatgpt":
        from .chatgpt_auth import slot

        alias = profile.get("oauth", "active")
        return vault.read_secret(profile, slot(alias, "access")) if alias else None
    return (
        vault.read_secret(profile, cloud.key_name(route or {"provider": provider}))
        if provider not in wire.LOCAL
        else None
    )


def status(profile):
    cfg = config(profile)
    observed = profile.all("ai_health")
    routes = {}
    for name, route in cfg["routes"].items():
        provider = route["provider"]
        state = "configured"
        if provider not in wire.LOCAL:
            if cfg["offline"]:
                state = "offline"
            elif not credential(profile, provider, route):
                state = "missing_key"
        routes[name] = {
            "model": route["model"],
            "provider": provider,
            "destination": endpoint(route),
            "state": state,
            "last_attempt": observed.get(digest(route)),
        }
    return {"providers": list(wire.HOSTS), "offline": cfg["offline"], "routes": routes}


def headers_for(profile, provider, route=None):
    headers = {"Content-Type": "application/json"}
    if provider == "chatgpt":
        from .chatgpt_auth import account

        alias = profile.get("oauth", "active")
        record = profile.get("oauth_accounts", alias)
        cfg = profile.get("oauth", "registration")
        require(
            record
            and cfg
            and cfg["distribution"] == "open-source"
            and cfg["responses_url"] == route.get("responses_url")
            and record["registration"] == digest(cfg),
            "eligible registered account required",
        )
        if record["expires"] < time.time() + 60:
            account(profile, "refresh", alias)
    if provider not in wire.LOCAL:
        key = credential(profile, provider, route)
        require(
            key and key.isascii() and key.isprintable(),
            "provider credential unavailable",
        )
        if provider == "anthropic":
            headers.update({"x-api-key": key, "anthropic-version": "2023-06-01"})
        else:
            headers["Authorization"] = "Bearer " + key
    return headers


def probe(profile, alias):
    cfg = config(profile)
    require(alias in cfg["routes"], "unknown route")
    route = cfg["routes"][alias]
    provider = route["provider"]
    require(
        provider in wire.LOCAL or not cfg["offline"],
        "offline mode blocks cloud health probes",
    )
    if provider in cloud.NEW:
        catalog = cloud.discover(profile, alias)
        return {
            "state": catalog["state"],
            **({"reason": catalog["reason"]} if "reason" in catalog else {}),
            "model_listed": any(m["id"] == route["model"] for m in catalog["models"]),
            "time": catalog["time"],
        }
    headers = headers_for(profile, provider, route)
    host, path = wire.HOSTS[provider]
    # Use the same fixed origin and credential as inference. A model-list probe
    # does not generate tokens; successful access does not establish quota.
    path = (
        path.rsplit("/chat/completions", 1)[0] + "/models"
        if provider != "anthropic"
        else "/v1/models"
    )
    factory = (
        http.client.HTTPConnection
        if provider in wire.LOCAL
        else http.client.HTTPSConnection
    )
    conn = factory(host, port(route), timeout=3)
    state = "failed"
    models = None
    try:
        conn.request("GET", path, headers=headers)
        with conn.getresponse() as response:
            if response.status == 200:
                raw = response.read(1048577)
                require(len(raw) <= 1048576, "model listing too large")
                data = json.loads(raw)["data"]
                if isinstance(data, list):
                    models = any(
                        isinstance(m, dict) and m.get("id") == route["model"]
                        for m in data
                    )
                    state = "ready"
    except (OSError, http.client.HTTPException, TypeError, KeyError, ValueError):
        pass
    finally:
        conn.close()
    record = {"state": state, "time": int(time.time()), "model_listed": models}
    profile.put("ai_health", digest(route), record)
    return record


def prepare(profile, args):
    cfg = config(profile)
    require(
        profile.settings().get("provider") == "engine",
        "unified provider engine disabled",
    )
    require(
        args.keys()
        <= {
            "prompt",
            "route",
            "fallback",
            "stream",
            "schema",
            "tools",
            "tool_results",
            "max_output_tokens",
            "budget",
            "task_kind",
            "reasoning_effort",
            "image",
        },
        "unknown generation option",
    )
    prompt = text_field(args.get("prompt"), "prompt", 65536)
    stream = args.get("stream", False)
    require(type(stream) is bool, "invalid stream")
    spec = args.get("schema")
    if spec is not None:
        wire.schema(spec)
        require(spec["type"] == "object", "structured output must use an object schema")
    tools = args.get("tools", [])
    contracts = wire.tool_map(tools)
    require(not (contracts and spec), "request tools or structured output per turn")
    previous = args.get("tool_results", [])
    require(isinstance(previous, list) and len(previous) <= 16, "invalid tool results")
    ids = set()
    for item in previous:
        require(
            isinstance(item, dict)
            and item.keys() == {"id", "name", "arguments", "result"}
            and item["name"] in contracts,
            "invalid tool result",
        )
        text_field(item["id"], "tool call id", 256)
        require(item["id"] not in ids, "duplicate tool result")
        ids.add(item["id"])
        wire.validate(item["arguments"], contracts[item["name"]]["parameters"])
        text_field(item["result"], "tool result", 16384)
    limit = integer(
        args.get("max_output_tokens", cfg["max_output_tokens"]),
        1,
        cfg["max_output_tokens"],
        "output limit",
    )
    budget = integer(args.get("budget", cfg["budget"]), 1, cfg["budget"], "budget")
    required = {
        k for k, v in (("stream", stream), ("structured", spec), ("tools", tools)) if v
    }
    content = dict(
        prompt=prompt,
        stream=stream,
        schema=spec,
        tools=tools,
        tool_results=previous,
        max_output_tokens=limit,
        budget=budget,
        retries=cfg["retries"],
    )
    if "image" in args:
        from . import files

        require(cloud.strict(profile), "Image disclosure requires strict admission")
        ref = args["image"]
        require(
            isinstance(ref, dict)
            and set(ref) == {"file", "sha256"}
            and files.imported_digest(profile, ref["file"]) == ref["sha256"]
            and ref["file"].lower().endswith((".png", ".jpeg", ".jpg")),
            "Review exact imported image",
        )
        require(
            not args.get("fallback")
            and args.get("route") in cfg["routes"]
            and cfg["routes"][args["route"]]["provider"] in ("openai", "gemini"),
            "Select one image-capable route",
        )
        required.add("vision")
        content["image"] = dict(ref)
    if cloud.strict(profile):
        content["zero_cost"] = True
    if "reasoning_effort" in args:
        require(
            args["reasoning_effort"] in ("low", "medium", "high")
            and cloud.strict(profile),
            "Geçersiz düşünme bütçesi",
        )
        content["reasoning_effort"] = args["reasoning_effort"]
    if (
        cloud.strict(profile)
        and not tools
        and spec is None
        and not previous
        and "image" not in args
    ):
        content["gemini_continuations"] = 1
    task_kind = args.get("task_kind", "general")
    require(
        task_kind in {"general", "feature", "repair", "optimize", "reasoning", "tools"},
        "unknown task kind",
    )
    states = status(profile)["routes"]
    from .interaction import text_route

    named = args.get("route", text_route(profile, cfg))
    fallbacks = args.get("fallback", [])
    require(isinstance(named, str), "invalid primary route")
    require(
        isinstance(fallbacks, list)
        and len(fallbacks) <= 3
        and all(isinstance(n, str) for n in fallbacks)
        and len(set(fallbacks)) == len(fallbacks),
        "invalid fallback list",
    )

    def details(name):
        route = cfg["routes"].get(name)
        if (
            not route
            or name == profile.get("hud_routes", "voice", "gemini-live")
            or (
                route["provider"] == "gemini"
                and (
                    "native-audio" in route["model"].lower()
                    or "live" in route["model"].lower().split("-")
                )
            )
            or states[name]["state"] != "configured"
            or not required <= set(route.get("features", []))
        ):
            return None
        if content.get("zero_cost") and not cloud.eligible(
            profile, name, route, content
        ):
            return None
        reservation = (
            limit
            + len(encode(wire.payload(route, content)).encode())
            + 32
            + (4096 if "image" in content else 0)
        )
        if content.get("zero_cost") and not cloud.capacity(profile, route, reservation):
            return None
        if content.get("zero_cost"):
            model = next(
                (
                    m
                    for m in profile.get("cloud_catalog", name, {}).get("models", [])
                    if m["id"] == route["model"]
                ),
                {},
            )
            if content.get("reasoning_effort") and (
                route["provider"] != "gemini"
                or "reasoning_effort" not in model.get("parameters", [])
            ):
                return None
            if reservation > model.get(
                "context_length", model.get("max_model_len", 2**31)
            ):
                return None
        if reservation > min(route.get("context_tokens", 32768), budget):
            return None
        return dict(
            **{
                k: route[k]
                for k in (
                    "pool",
                    "account",
                    "project",
                    "credential",
                    "upstream",
                    "responses_url",
                )
                if k in route
            },
            alias=name,
            provider=route["provider"],
            model=route["model"],
            endpoint=endpoint(route),
            port=port(route),
            reservation=reservation,
        )

    if named == "auto":

        def rank(name):
            route = cfg["routes"][name]
            last = states[name]["last_attempt"] or {}
            return (
                last.get("state") == "failed"
                and time.time() - last.get("time", 0) < 60,
                cloud.rank(profile, route, task_kind)
                if content.get("zero_cost")
                else (),
                route["provider"] not in wire.LOCAL,
                last.get("failures", 0) / max(1, last.get("samples", 0)),
                last.get("latency_ms", float("inf")),
                route.get("context_tokens", 32768),
                name,
            )

        named = next(
            (n for n in sorted(states, key=rank) if n not in fallbacks and details(n)),
            None,
        )
    require(named and named not in fallbacks, "no eligible primary route")
    plans = [details(n) for n in [named, *fallbacks]]
    require(all(plans), "route unavailable, incompatible, or over budget")
    content["routes"] = plans
    permissions = [
        "loopback.http"
        if p["provider"] in wire.LOCAL
        else "external.ai." + p["provider"]
        for p in plans
    ]
    return propose(
        profile,
        "ai-generate",
        plans[0]["endpoint"],
        content,
        digest(profile.settings()),
        list(dict.fromkeys(permissions)),
    )


class Cancelled(RuntimeError):
    pass


class Rejected(RuntimeError):
    def __init__(self, status, retry_after=None):
        self.status = status
        self.retry_after = retry_after
        super().__init__(f"provider returned HTTP {status}")


def cancel(profile, token):
    request = profile.get("requests", token)
    require(request and request["operation"] == "ai-generate", "unknown AI request")
    require(request["state"] in {"pending", "in_progress"}, "request already closed")
    if request["state"] == "pending":
        request["state"] = "cancelled"
        profile.put("requests", token, request)
    else:
        profile.put("ai_cancel", token, True)
    return {
        "id": token,
        "state": "cancel_requested"
        if request["state"] == "in_progress"
        else "cancelled",
    }


class _ResponseReader(io.RawIOBase):
    """Poll cancellation between socket reads, including partial HTTP/SSE lines."""

    def __init__(self, sock, socket_file, is_interrupted):
        self.sock = sock
        # HTTPConnection can close its copy once it sees Connection: close.
        # Keep HTTPResponse's socket file alive until its new buffer closes.
        self.socket_file = socket_file
        self.is_interrupted = is_interrupted
        self.idle_timeout = sock.gettimeout()
        sock.settimeout(0.1)

    def readable(self):
        return True

    def readinto(self, buffer):
        deadline = time.monotonic() + self.idle_timeout
        while not self.is_interrupted():
            try:
                # A timeout on socket.makefile() poisons subsequent reads.
                # Read the socket directly; BufferedReader retains partial lines.
                return self.sock.recv_into(buffer)
            except TimeoutError:
                if time.monotonic() >= deadline:
                    raise
        raise RuntimeError("provider interrupted")

    def close(self):
        try:
            self.socket_file.close()
        finally:
            super().close()


@contextlib.contextmanager
def connection(profile, token, route):
    host, _ = cloud.address(route)
    factory = (
        http.client.HTTPConnection
        if route["provider"] in wire.LOCAL or route["provider"] == "omniroute"
        else http.client.HTTPSConnection
    )
    conn = factory(host, route["port"], timeout=15)
    done = threading.Event()
    interrupted = threading.Event()
    deadline = time.monotonic() + 60

    def check_cancel(p):
        if p.get("ai_cancel", token) or time.monotonic() >= deadline:
            interrupted.set()

    def response_factory(sock, *args, **kwargs):
        # The sending thread can block in connect/write. Once reading begins,
        # the reader itself can observe cancellation on its own profile handle.
        done.set()
        next_check = 0.0

        def is_interrupted():
            nonlocal next_check
            now = time.monotonic()
            if now >= next_check:
                check_cancel(profile)
                next_check = now + 0.1
            return interrupted.is_set()

        response = http.client.HTTPResponse(sock, *args, **kwargs)
        response.fp = io.BufferedReader(
            _ResponseReader(sock, response.fp, is_interrupted)
        )
        return response

    conn.response_class = response_factory

    def watch():
        p = Profile(profile.directory, read_only=True)
        try:
            while not done.wait(0.1):
                check_cancel(p)
                if interrupted.is_set():
                    sock = conn.sock
                    if sock is not None:
                        with contextlib.suppress(OSError):
                            sock.shutdown(socket.SHUT_RDWR)
                    return
        finally:
            p.db.close()

    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    try:
        yield conn, interrupted
    finally:
        done.set()
        watcher.join()
        conn.close()
        if profile.get("ai_cancel", token):
            raise Cancelled("generation cancelled")
        if interrupted.is_set():
            raise RuntimeError("generation deadline exceeded")


def frames(response):
    """Bounded SSE parser. A blank line dispatches all data lines in the event."""
    lines = []
    total = 0
    while True:
        raw = response.readline(262145)
        if not raw:
            return
        total += len(raw)
        require(total <= 2**21 and len(raw) <= 262144, "provider stream too large")
        line = raw.decode().rstrip("\r\n")
        if line.startswith("data:"):
            lines.append(line[5:].removeprefix(" "))
        elif not line and lines:
            yield "\n".join(lines)
            lines = []


def exchange(profile, token, route, content, reply):
    provider = route["provider"]
    anthropic = provider == "anthropic"
    headers = headers_for(profile, provider, route)
    if content.get("zero_cost"):
        import hashlib

        key = headers.get("Authorization", "").removeprefix("Bearer ")
        require(
            profile.get("cloud_catalog", route["alias"], {}).get("key_binding")
            == hashlib.sha256(key.encode()).hexdigest(),
            "credential changed after quota reservation",
        )
    headers["Accept"] = "text/event-stream" if content["stream"] else "application/json"
    _, path = cloud.address(route)
    with connection(profile, token, route) as (conn, interrupted):
        conn.connect()
        require(
            not interrupted.is_set() and not profile.get("ai_cancel", token),
            "provider interrupted",
        )
        body = wire.payload(route, content)
        if "image" in content:
            from .intelligence import image_content

            body["messages"][0]["content"] = [
                {"type": "text", "text": content["prompt"]},
                image_content(profile, content["image"]),
            ]
        conn.request("POST", path, encode(body).encode(), headers)
        with conn.getresponse() as response:
            cloud.observe(profile, route, response)
            if response.status != 200:
                raise Rejected(response.status, response.getheader("Retry-After"))
            accept = (
                reply.responses
                if provider == "chatgpt"
                else reply.anthropic
                if anthropic
                else reply.chat
            )
            if content["stream"]:
                for frame in frames(response):
                    require(not interrupted.is_set(), "provider interrupted")
                    if frame == "[DONE]" and not anthropic:
                        break
                    event = json.loads(frame)
                    require(
                        isinstance(event, dict) and "error" not in event,
                        "provider stream error",
                    )
                    if anthropic and event.get("type") == "message_stop":
                        break
                    accept(event, True)
                else:
                    raise ValueError("provider stream ended early")
            else:
                raw = response.read(2**20 + 1)
                require(len(raw) <= 2**20, "provider response too large")
                accept(json.loads(raw), False)
    return reply.result(content)


def stream_filter(emit, secrets):
    """Retain possible credential prefixes until subsequent text disambiguates them."""
    pending = ""

    def send(text, final=False):
        nonlocal pending
        pending += text
        for secret in secrets:
            pending = pending.replace(secret, "[redacted]")
        hold = 0
        if not final:
            for secret in secrets:
                for length in range(min(len(secret) - 1, len(pending)), hold, -1):
                    if pending.endswith(secret[:length]):
                        hold = length
                        break
        cut = len(pending) - hold
        if cut and emit:
            emit(pending[:cut])
        pending = pending[cut:]

    return send


def execute(profile, token, content, approved_settings, emit=None):
    remaining = content["budget"]
    attempts = 0
    last_error = "no route available"
    deferred = set()
    for route in content["routes"]:
        provider = route["provider"]
        if (provider, route["port"]) in deferred:
            continue
        route_key = digest(approved_settings["ai"]["routes"][route["alias"]])
        continuation = ""
        send = stream_filter(
            emit if content["stream"] else None, tuple(vault.values(profile))
        )
        turn = content
        reservation = route["reservation"]
        for retry in range(content["retries"] + 2):
            if retry > content["retries"] and not continuation:
                break
            if profile.get("ai_cancel", token):
                raise Cancelled("generation cancelled")
            require(
                profile.settings() == approved_settings, "provider settings changed"
            )
            require(
                remaining >= reservation,
                "approved token reservation exhausted",
            )
            metered = cloud.strict(profile) or provider in cloud.NEW
            started = time.monotonic()
            if metered:
                require(content.get("zero_cost"), "fresh zero-cost approval required")
                try:
                    cloud.reserve(
                        profile,
                        route["alias"],
                        approved_settings["ai"]["routes"][route["alias"]],
                        turn,
                        reservation,
                        f"{token}/{attempts + 1}",
                    )
                except ValueError as exc:
                    if continuation:
                        raise ValueError(
                            "Kesilmiş yanıt için kullanılabilir kota yok."
                        ) from None
                    last_error = str(exc)
                    break
            remaining -= reservation
            attempts += 1
            attempt_id = f"{token}/{attempts}"
            record = dict(
                request_id=token,
                route=route["alias"],
                provider=provider,
                model=route["model"],
                started_at=int(time.time()),
                reserved_tokens=reservation,
                state="in_progress",
                usage={},
            )
            if not metered:
                profile.put(
                    "cloud_reservations",
                    attempt_id,
                    dict(
                        cloud.identity(route),
                        binding=cloud.binding(route),
                        time=time.time(),
                        tokens=route["reservation"],
                        reserved=route["reservation"],
                        state="reserved",
                        policy="legacy",
                    ),
                )
            profile.put("ai_attempts", attempt_id, record)

            reply = wire.Reply(send)
            retryable = False
            delay = 0.25 * (retry + 1)
            try:
                output = exchange(profile, token, route, turn, reply)
                if continuation:
                    if (
                        not output["text"].strip()
                        or output["text"].strip() == continuation.strip()
                    ):
                        raise wire.IncompleteReply("Devam isteği yeni içerik üretmedi.")
                    output["text"] = continuation + output["text"]
                    require(
                        not any(
                            vault.contains(output["text"], secret)
                            for secret in vault.values(profile)
                        ),
                        "Sensitive response",
                    )
                send("", final=True)
                record["state"] = "completed"
                return dict(
                    output,
                    provider=provider,
                    model=route["model"],
                    route=route["alias"],
                    attempts=attempts,
                )
            except wire.IncompleteReply:
                record["state"] = "incomplete"
                require(
                    not continuation
                    and provider == "gemini"
                    and content.get("gemini_continuations") == 1
                    and reply.text
                    and not any(
                        vault.contains(reply.text, s) for s in vault.values(profile)
                    ),
                    "Yanıt kesildi. Çıktı bütçesini kontrol edin.",
                )
                continuation = reply.text
                turn = dict(content, continuation=continuation)
                reservation = (
                    len(encode(wire.payload(route, turn)).encode())
                    + turn["max_output_tokens"]
                    + 32
                )
                current = approved_settings["ai"]["routes"][route["alias"]]
                model = next(
                    (
                        m
                        for m in profile.get("cloud_catalog", route["alias"], {}).get(
                            "models", []
                        )
                        if m["id"] == route["model"]
                    ),
                    {},
                )
                require(
                    reservation
                    <= min(
                        remaining,
                        current.get("context_tokens", 32768),
                        model.get("context_length", 2**31),
                    ),
                    "Yanıt kesildi; devam için onaylı bütçe yetersiz.",
                )
                continue
            except Cancelled:
                record["state"] = "cancelled"
                raise
            except KeyboardInterrupt:
                record["state"] = "cancelled"
                raise Cancelled("generation interrupted") from None
            except Rejected as exc:
                if continuation:
                    raise ValueError(
                        f"Devam isteği reddedildi (HTTP {exc.status}); yanıt eksik."
                    ) from None
                last_error = str(exc)
                retryable = exc.status in {429, 503}
                if retryable and exc.retry_after is not None:
                    if (
                        exc.retry_after.isdecimal()
                        and len(exc.retry_after) <= 3
                        and int(exc.retry_after) <= 3
                    ):
                        delay = max(delay, int(exc.retry_after))
                    else:
                        # Defer other aliases of the same endpoint as well.
                        deferred.add((provider, route["port"]))
                        break
            except ConnectionRefusedError:
                last_error = "provider connection refused"
                retryable = True
            except (
                OSError,
                http.client.HTTPException,
                ValueError,
                TypeError,
                KeyError,
                AttributeError,
                OverflowError,
                RecursionError,
                RuntimeError,
            ):
                raise ValueError(
                    "provider response incomplete, invalid, or unavailable"
                ) from None
            finally:
                if record["state"] == "in_progress":
                    record["state"] = "failed"
                record["usage"] = reply.usage
                record["latency_ms"] = round(1000 * (time.monotonic() - started))
                if provider == "openrouter":
                    record["reported_cost_usd"] = reply.reported_cost_usd
                cloud.settle(profile, attempt_id, record)
                profile.put("ai_attempts", attempt_id, record)
                previous = profile.get("ai_health", route_key, {})
                profile.put(
                    "ai_health",
                    route_key,
                    {
                        "state": record["state"],
                        "time": int(time.time()),
                        "latency_ms": round(
                            0.75 * previous.get("latency_ms", record["latency_ms"])
                            + 0.25 * record["latency_ms"]
                        ),
                        "samples": previous.get("samples", 0) + 1,
                        "tested_inference": record["state"] == "completed"
                        or previous.get("tested_inference", False),
                        "failures": previous.get("failures", 0)
                        + int(record["state"] == "failed"),
                    },
                )
            if continuation:
                raise ValueError("Kesilmiş yanıt tamamlanamadı.")
            if not retryable:
                raise ValueError(last_error)
            if retry < content["retries"]:
                time.sleep(delay)
    raise ValueError(last_error)


def usage(profile):
    totals = {}
    for record in profile.all("ai_attempts").values():
        group = totals.setdefault(
            record["provider"],
            {"attempts": 0, "unreported_attempts": 0, "reported_tokens": {}},
        )
        group["attempts"] += 1
        if not record["usage"]:
            group["unreported_attempts"] += 1
        for key, count in record["usage"].items():
            group["reported_tokens"][key] = group["reported_tokens"].get(key, 0) + count
    return totals
