"""Read-only provider evidence and explicitly reviewed image disclosures."""

import base64
import hashlib
import io
from urllib.parse import urlencode
from . import cloud, engine, files
from .core import identifier, require


def validate_args(op, a):
    require(set(a) == {"route"}, "Choose a configured route")
    identifier(a["route"], "route")


def perform(p, op, a, check, emit):
    route = engine.config(p)["routes"].get(a["route"])
    if op == "gemini-live-catalog":
        import http.client, json, time

        require(
            route and route["provider"] == "gemini" and not engine.config(p)["offline"],
            "Choose an online Gemini route",
        )
        key = engine.credential(p, "gemini", route)
        require(key, "Gemini credential required")
        conn = http.client.HTTPSConnection(
            "generativelanguage.googleapis.com", timeout=5
        )
        models = []
        page = ""
        try:
            for _ in range(8):
                check()
                conn.request(
                    "GET",
                    "/v1beta/models?" + urlencode(dict(pageSize=100, pageToken=page)),
                    headers={"x-goog-api-key": key},
                )
                with conn.getresponse() as response:
                    require(
                        response.status == 200,
                        f"Gemini Live catalog HTTP {response.status}",
                    )
                    raw = response.read(1048577)
                    require(len(raw) <= 1048576, "Catalog page too large")
                    data = json.loads(raw)
                models.extend(
                    m["name"][7:]
                    for m in data.get("models", [])
                    if isinstance(m, dict)
                    and isinstance(m.get("name"), str)
                    and m["name"].startswith("models/")
                    and "bidiGenerateContent" in m.get("supportedGenerationMethods", [])
                )
                page = data.get("nextPageToken", "")
                if not page:
                    break
                require(
                    isinstance(page, str) and len(page) <= 2048, "Invalid catalog token"
                )
        finally:
            conn.close()
        with p.transaction():
            p.put(
                "gemini_live_models",
                a["route"],
                dict(
                    binding=cloud.binding(route),
                    credential=cloud.credential_stamp(p, route),
                    time=int(time.time()),
                    models=models,
                ),
            )
        return dict(
            models=models,
            complete=not bool(page),
            billing="requires account-specific verification",
        )
    require(
        route
        and not engine.config(p)["offline"]
        and route["provider"] == "omniroute"
        and route.get("account")
        and route.get("upstream"),
        "Choose a specific upstream and account in OmniRoute",
    )
    check()
    query = urlencode({"provider": route["upstream"], "accountId": route["account"]})
    obj, _ = cloud.get_json(p, route, "/v1/quotas/check?" + query)
    require(
        isinstance(obj, dict)
        and type(obj.get("allowed")) is bool
        and obj.get("provider") == route["upstream"]
        and obj.get("accountId") == route["account"],
        "Quota response did not match requested account",
    )
    import time

    record = dict(
        issuance_allowed=obj["allowed"],
        source="/v1/quotas/check",
        observed=int(time.time()),
        upstream_price="unknown",
        fallback="unverified",
        model=route["model"],
    )
    with p.transaction():
        check()
        p.put("omni_quota", cloud.binding(route), record)
    return record


def image_content(p, ref):
    from PIL import Image, ImageOps

    name = files.filename(ref["file"])
    path = files.directory(p, "imports") / name
    require(
        name.lower().endswith((".jpeg", ".jpg", ".png"))
        and files.stamp(path)[2] <= 4 * 1024**2,
        "Choose an image up to 4 MiB",
    )
    with path.open("rb") as src:
        raw = src.read(4 * 1024**2 + 1)
    require(hashlib.sha256(raw).hexdigest() == ref["sha256"], "Reviewed image changed")
    with Image.open(io.BytesIO(raw), formats=["PNG", "JPEG"]) as im:
        require(im.width * im.height <= 8_000_000, "Image exceeds pixel limit")
        im = ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((512, 512))
        out = io.BytesIO()
        im.save(out, format="JPEG", quality=80)
    return {
        "type": "image_url",
        "image_url": {
            "url": "data:image/jpeg;base64,"
            + base64.b64encode(out.getvalue()).decode("ascii")
        },
    }
