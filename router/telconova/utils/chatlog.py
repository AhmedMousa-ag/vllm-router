"""One JSON file per chat: every request the gateway handled for it, in order, each with every step it took.

    $CHAT_LOG_DIR/<chat id>.json  ->  {"chat_id": "...", "requests": [
        {"request_id": "...", "outcome": "answered", "tier": "trusted", ..., "steps": [
            {"step": "received", "ms": 0, ...}, {"step": "guardrail", ...}, ..., {"step": "returned", ...}]}]}

The chat ID is the client's x-chat-id header; without one, the request ID; without either, "anonymous".

Steps add up during the request (step()) and the whole request is written once at the end (record()).
Two steps hold text the guardrails have not masked yet: "received" (the request as the client sent it)
and "model_answered" (the answer before output masking). That text is written only when CHAT_LOG_RAW
is true, because it can hold raw phone numbers, IBANs and card numbers; otherwise it is left out.
"""

import asyncio
import copy
import fcntl
import hashlib
import json
import os
import re
import time

from telconova.configs.settings import CHAT_ID_HEADER
from telconova.configs.settings import CHAT_LOG_DIR as LOG_DIR
from telconova.configs.settings import CHAT_LOG_RAW as RAW
from telconova.configs.settings import TRACE_KEY as _TRACE_KEY
from telconova.utils.obs import log_event

_SAFE_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
_OMITTED = "omitted: unmasked text, set CHAT_LOG_RAW=true to log it"


def chat_id(data: dict, request_id: str | None) -> str:
    headers = ((data or {}).get("proxy_server_request") or {}).get("headers") or {}
    for key, value in headers.items():
        if key.lower() == CHAT_ID_HEADER and str(value).strip():
            return str(value).strip()
    return request_id or "anonymous"


def path_for(chat: str) -> str:
    """The client picks the ID, so anything that is not a plain name is hashed: no ../ or slashes."""
    name = (
        chat
        if _SAFE_ID.fullmatch(chat)
        else "sha256-" + hashlib.sha256(chat.encode()).hexdigest()
    )
    return os.path.join(LOG_DIR, f"{name}.json")


def snapshot(value):
    """A copy of masked text as it is now; later changes to the request do not alter it."""
    return copy.deepcopy(value)


def raw(value):
    """A copy of text the guardrails have not masked, if CHAT_LOG_RAW allows it."""
    return copy.deepcopy(value) if RAW else _OMITTED


def step(data: dict, name: str, **details) -> None:
    """Adds one step to the request's trace, with the milliseconds since the gateway received it."""
    trace = data.setdefault("metadata", {}).setdefault(
        _TRACE_KEY, {"start": time.monotonic(), "steps": []}
    )
    trace["steps"].append(
        {
            "step": name,
            "ms": round((time.monotonic() - trace["start"]) * 1000, 1),
            **details,
        }
    )


def _append(chat: str, entry: dict) -> None:
    os.makedirs(LOG_DIR, exist_ok=True)
    with open(path_for(chat), "a+", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)  # several workers can write to one chat
        f.seek(0)
        text = f.read()
        log = json.loads(text) if text.strip() else {"chat_id": chat, "requests": []}
        log["requests"].append(entry)
        f.seek(0)
        f.truncate()
        json.dump(log, f, ensure_ascii=False, indent=2, default=str)


def recorded(data: dict) -> bool:
    """True once the request is in its chat's file (a streamed refusal also passes the streaming hook)."""
    return bool(
        (((data or {}).get("metadata") or {}).get(_TRACE_KEY) or {}).get("recorded")
    )


async def record(data: dict, request_id: str | None, **fields) -> None:
    """Writes the request and its steps to its chat's file. Never fails the request: an error is only logged."""
    trace = ((data or {}).get("metadata") or {}).get(_TRACE_KEY) or {}
    if trace:
        trace["recorded"] = True
    entry = {
        "ts": round(time.time(), 3),
        "request_id": request_id,
        **fields,
        "steps": trace.get("steps", []),
    }
    try:
        await asyncio.to_thread(_append, chat_id(data, request_id), entry)
    except Exception as e:  # noqa: BLE001
        log_event("chat_log_failed", request_id=request_id, error=type(e).__name__)
