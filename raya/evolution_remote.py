"""Public, standard hosted runners only. No local vault, artifacts or paid fallback."""

import base64
from datetime import datetime, timezone
import http.client
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.parse import urlencode

from . import autonomous as auto, cloud, evolution_code as code
from .core import Profile, digest, require

REPOSITORY = "alperentaskin18-hash/RAYA-Core"


def api(host, path, headers, body=None, timeout=10):
    conn = http.client.HTTPSConnection(host, timeout=timeout)
    try:
        conn.request("GET" if body is None else "POST", path,
                     None if body is None else json.dumps(body),
                     dict(headers, **{"Content-Type": "application/json", "User-Agent": "raya-evolution"}))
        response = conn.getresponse()
        require(response.status in (200, 201), "remote admission or request failed")
        data = response.read(2000001)
        require(len(data) < 2000001, "response too large")
        return json.loads(data)
    finally:
        conn.close()


def github(path, body=None, *, public=False):
    headers = {} if public else {"Authorization": "Bearer " + os.environ["GH_TOKEN"]}
    return api("api.github.com", "/repos/" + REPOSITORY + path, headers, body)


def gate():
    e = os.environ
    require(e.get("GITHUB_ACTIONS") == "true" and e.get("RUNNER_ENVIRONMENT") == "github-hosted"
            and e.get("RUNNER_OS") == "Linux" and e.get("GITHUB_REPOSITORY") == REPOSITORY
            and e.get("GITHUB_EVENT_NAME") in ("schedule", "workflow_dispatch"), "untrusted runner")
    info = github("")
    require(info["private"] is False and info["visibility"] == "public"
            and info["full_name"] == REPOSITORY and e["GITHUB_REF"] == "refs/heads/" + info["default_branch"]
            and e["GITHUB_SHA"] == auto.head(code.ROOT), "unknown public compute eligibility")
    date = datetime.now(timezone.utc).date().isoformat()
    runs = github("/actions/workflows/autonomous.yml/runs?" + urlencode({"created": ">=" + date, "per_page": 10}))
    require(1 <= runs["total_count"] <= 6 and e["GITHUB_RUN_ATTEMPT"] == "1"
            and any(str(r["id"]) == e["GITHUB_RUN_ID"] for r in runs["workflow_runs"]), "daily cap")
    return info["default_branch"]


class Gemini:
    model = "gemini-3.1-flash-lite"

    def generate(self, text, timeout):
        key = os.environ["GEMINI_KEY"]
        route = dict(provider="gemini", project=os.environ["RAYA_PROJECT"])
        evidence = cloud.google_unbilled(None, route, federated=(os.environ["GOOGLE_READ"], key))
        require(evidence and evidence.get("unbilled") is True, "billing not verified")
        host = "generativelanguage.googleapis.com"
        path = "/v1beta/models/" + self.model
        headers = {"x-goog-api-key": key}
        info = api(host, path, headers)
        require(info["name"] == "models/" + self.model and "generateContent" in info["supportedGenerationMethods"]
                and info["inputTokenLimit"] >= 4096 and info["outputTokenLimit"] >= 768, "model unavailable")
        result = api(host, path + ":generateContent", headers, {
            "contents": [{"parts": [{"text": text}]}],
            "generationConfig": {"maxOutputTokens": 768, "temperature": 0},
        }, timeout=min(timeout, 60))
        candidate = result["candidates"][0]
        require(candidate["finishReason"] == "STOP", "incomplete result")
        return candidate["content"]["parts"][0]["text"], result["usageMetadata"]["totalTokenCount"]


def publish(job, base):
    require(job["phase"] == "proposed" and auto.head(code.ROOT) == job["base"], "unverified change")
    token = base64.b64encode(("x-access-token:" + os.environ["GH_TOKEN"]).encode()).decode()
    env = dict(PATH=os.environ["PATH"], GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_TERMINAL_PROMPT="0", GIT_CONFIG_COUNT="1",
               GIT_CONFIG_KEY_0="http.https://github.com/.extraheader",
               GIT_CONFIG_VALUE_0="Authorization: Basic " + token)
    subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "-c", "http.followRedirects=false",
                    "push", "https://github.com/" + REPOSITORY + ".git",
                    job["commit"] + ":refs/heads/" + job["branch"]],
                   cwd=code.ROOT, env=env, check=True, capture_output=True, timeout=30)
    data = job["draft"]
    result = github("/pulls", dict(data, base=base, draft=True,
                    body=data["body"] + f"\nTests {job['result']['total']} · Tokens {job['tokens']} · USD 0"))
    return result["number"]


def run():
    base = gate()
    targets = (os.environ.get("RAYA_TARGETS") or "weather").split()
    require(set(targets) <= code.TARGETS.keys(), "unknown scope")
    # Never reissue the same target on an unchanged revision with a published branch.
    remaining = []
    for name in targets:
        branch = "proposals/" + digest([os.environ["GITHUB_SHA"], name])[:32]
        if not github("/git/matching-refs/heads/" + branch):
            remaining.append(name)
    if not remaining:
        return dict(state="idle")
    with tempfile.TemporaryDirectory() as folder:
        p = Profile(folder)
        auto.control(p, "start", 4, remaining)
        for _ in remaining:
            result = auto.cycle(p, remote=Gemini())
            if result.get("phase") != "clean":
                break
        if result.get("phase") == "proposed":
            result["pull_request"] = publish(result, base)
        p.db.close()
        return result


def main():
    try:
        result = dict(state="eligible", base=gate()) if sys.argv[1:] == ["gate"] else run()
    except Exception as exc:
        result = dict(state="BLOCKED", error=type(exc).__name__)
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf8") as out:
        out.write("### RAYA Evolution\n\n```json\n" + json.dumps(result, indent=2) + "\n```\n")
    if result.get("phase", result.get("state")) not in ("clean", "idle", "eligible", "proposed"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
