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
    require(
        route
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
