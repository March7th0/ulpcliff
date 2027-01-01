"""Strict zero-fallback mcode exec runner (Windows-safe shutil.which, stateless stdin)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from typing import Any


class RunnerError(RuntimeError):
    """Raised on any failed, timed-out, replaced, or drifted model call."""


MODELS: dict[str, tuple[str, ...]] = {
    "minimax/MiniMax-M4": ("max", "high", "low"),
    "minimax/MiniMax-M3.1-Flash": (),
}


@dataclass(frozen=True)
class ModelCall:
    model: str
    effort: str | None
    prompt: str
    timeout_s: int = 300

    def validate(self) -> None:
        if self.model not in MODELS:
            raise RunnerError(f"model not allowed: {self.model!r}")
        efforts = MODELS[self.model]
        if self.effort is None:
            if efforts:
                raise RunnerError(f"{self.model} requires effort in {efforts}")
        elif self.effort not in efforts:
            raise RunnerError(f"effort {self.effort!r} not allowed for {self.model}")
        if self.timeout_s <= 0 or not self.prompt.strip():
            raise RunnerError("invalid timeout or empty prompt")


@dataclass(frozen=True)
class ModelResponse:
    requested_model: str
    actual_model: str
    effort: str | None
    text: str
    tokens: dict[str, int] = field(default_factory=dict)
    session_id: str | None = None


def build_argv(call: ModelCall) -> list[str]:
    call.validate()
    argv = [
        "mcode",
        "exec",
        "--input",
        "-",
        "--mode",
        "lightweight",
        "--permission",
        "off",
        "--output-format",
        "json",
        "--timeout",
        f"{int(call.timeout_s)}s",
        "--model",
        call.model,
    ]
    if call.effort is not None:
        argv += ["--effort", call.effort]
    return argv


def _flatten_model(val: Any) -> str | None:
    if isinstance(val, dict):
        p = val.get("providerId") or val.get("provider_id")
        m = val.get("modelId") or val.get("model_id")
        if isinstance(p, str) and isinstance(m, str) and p and m:
            return f"{p}/{m}"
        return None
    if isinstance(val, str) and "/" in val.strip():
        return val.strip()
    return None


def parse_payload(stdout: str, requested_model: str, effort: str | None) -> ModelResponse:
    objs: list[dict[str, Any]] = []
    text = (stdout or "").strip()
    if text:
        try:
            whole = json.loads(text)
            if isinstance(whole, dict):
                objs = [whole]
        except json.JSONDecodeError:
            for line in text.splitlines():
                s = line.strip()
                if s.startswith("{"):
                    try:
                        parsed = json.loads(s)
                        if isinstance(parsed, dict):
                            objs.append(parsed)
                    except json.JSONDecodeError:
                        continue
    if not objs:
        raise RunnerError("no JSON payload in mcode output")
    for obj in objs:
        scopes = [obj] + ([obj["data"]] if isinstance(obj.get("data"), dict) else [])
        for sc in scopes:
            if sc.get("modelReplacement"):
                raise RunnerError("modelReplacement rejected")
            if sc.get("isError") or sc.get("error"):
                raise RunnerError(f"mcode reported error: {str(sc.get('error'))[:200]}")
    payload = objs[-1]
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    actual = None
    for sc in (data, payload):
        actual = _flatten_model(sc.get("model"))
        if actual:
            break
    if not actual:
        for sc in (payload, data):
            v = sc.get("actual_model") or sc.get("actualModel")
            if isinstance(v, str) and v.strip():
                actual = v.strip()
                break
    if not actual:
        raise RunnerError("payload missing actual_model")
    if actual != requested_model:
        raise RunnerError(f"model mismatch: requested={requested_model!r} actual={actual!r}")

    body = ""
    for key in ("finalMessage", "lastMessage", "text", "output", "message", "content"):
        for sc in (payload, data):
            val = sc.get(key)
            if isinstance(val, str) and val.strip():
                body = val
                break
        if body:
            break

    usage = data.get("usage") or payload.get("usage") or {}
    tin = int(usage.get("inputTokens") or usage.get("input_tokens") or 0)
    tout = int(usage.get("outputTokens") or usage.get("output_tokens") or 0)
    tcache = int(usage.get("cacheReadTokens") or usage.get("cache_read_tokens") or 0)
    ttot = int(usage.get("totalTokens") or usage.get("total_tokens") or (tin + tout + tcache))
    if ttot != tin + tout + tcache:
        ttot = tin + tout + tcache
    sid = payload.get("sessionId") or data.get("sessionId")
    return ModelResponse(
        requested_model=requested_model,
        actual_model=actual,
        effort=effort,
        text=body,
        tokens={"input_tokens": tin, "output_tokens": tout, "cache_read_tokens": tcache, "total_tokens": ttot},
        session_id=str(sid) if sid else None,
    )


def run_model(call: ModelCall) -> ModelResponse:
    argv = build_argv(call)
    mcode_bin = shutil.which("mcode") or shutil.which("mcode.cmd")
    if not mcode_bin:
        raise RunnerError("mcode CLI not found on PATH")
    argv[0] = mcode_bin
    try:
        proc = subprocess.run(  # noqa: S603
            argv,
            input=call.prompt,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=call.timeout_s + 60,
            check=False,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
    except subprocess.TimeoutExpired as exc:
        raise RunnerError(f"mcode exec timed out after {call.timeout_s}s") from exc
    if proc.returncode != 0:
        raise RunnerError(f"mcode exec exited {proc.returncode}: {(proc.stderr or proc.stdout)[-400:]}")
    return parse_payload(proc.stdout or "", call.model, call.effort)
