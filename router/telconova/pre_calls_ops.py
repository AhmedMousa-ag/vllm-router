"""The steps of RoutingHook.async_pre_call_hook (routing.py), one function each, in the order they run.

Each step either changes the request in place or raises to end it before any model is called.
"""

import telconova_core as core
from fastapi import HTTPException
from litellm.exceptions import ModifyResponseException

from telconova import guardrails
from telconova.configs.settings import (
    CALL_TYPES,
    ECHOED_HEADERS,
    GUARD_KEY,
    META_KEY,
    TRUSTED_CHAT_TTL,
)
from telconova.utils import chatlog
from telconova.utils.headers import set_headers
from telconova.utils.obs import REJECTIONS, ROUTING_DECISIONS, log_event
from telconova.utils.request import body, log_chat, recorder


async def _reject(
    data: dict, rid: str | None, client: str, reason: str, error: str, **details
) -> None:
    """Counts, logs and records a 400 rejection, then raises it."""
    REJECTIONS.labels(client=client, reason=reason).inc()
    log_event(
        "routing_rejected", request_id=rid, client=client, reason=reason, **details
    )
    chatlog.step(data, "rejected", reason=reason, **details)
    await log_chat(data, rid, "rejected", status=400, error=error)
    raise HTTPException(status_code=400, detail={"error": error, "request_id": rid})


# --- the steps ---


def receive(data: dict, client: str, call_type: str) -> None:
    """1. The request exactly as the client sent it, before the gateway changes anything."""
    request = data.get("proxy_server_request") or {}
    headers = {
        k.lower(): v
        for k, v in (request.get("headers") or {}).items()
        if k.lower() in ECHOED_HEADERS
    }
    chatlog.step(
        data,
        "received",
        client=client,
        call_type=call_type,
        url=request.get("url"),
        headers=chatlog.raw(headers),
        body=chatlog.raw(body(request)),
    )


async def check_call_type(
    data: dict, client: str, rid: str | None, call_type: str
) -> None:
    """2. Only chat and text completions are served; anything else is a 400."""
    if call_type not in CALL_TYPES:
        await _reject(
            data,
            rid,
            client,
            "unsupported_endpoint",
            "this gateway only serves /v1/chat/completions and /v1/completions",
            call_type=call_type,
        )


def strip_params(data: dict) -> list:
    """3. Removes the parameters clients may not set; returns what was removed."""
    stripped = core.strip_forbidden(data)
    chatlog.step(data, "params_checked", removed=stripped)
    return stripped


async def screen_input(data: dict, client: str, rid: str | None) -> None:
    """4. Guardrails on the input. A block becomes a normal 200 answer and no model is called."""
    try:
        flagged = await guardrails.screen_request(
            data, rid, recorder(data, client, rid, "input")
        )
    except guardrails.Blocked as refusal:
        headers = {"x-telconova-guardrails": ",".join(data["metadata"][GUARD_KEY])}
        if rid:
            headers["x-request-id"] = rid.encode("ascii", "ignore").decode()
        set_headers(headers)
        chatlog.step(
            data,
            "blocked",
            reason="salary",
            messages=chatlog.snapshot(data.get("messages")),
        )
        await log_chat(data, rid, "blocked", answer=str(refusal))
        raise ModifyResponseException(
            message=str(refusal),
            model="guardrail",
            request_data=data,
            guardrail_name="salary",
        ) from None
    if flagged:
        data["metadata"][core.GUARDRAIL_FLAG] = True
    chatlog.step(
        data,
        "input_screened",
        flagged=bool(flagged),
        messages=chatlog.snapshot(data.get("messages")),
    )


async def pinned_to_trusted(cache, data: dict, rid: str | None) -> bool:
    """True if an earlier call with this request ID already carried customer data."""
    pinned = bool(rid and await cache.async_get_cache(f"telconova:trusted:{rid}"))
    chatlog.step(data, "trusted_cache", hit=pinned)
    return pinned


async def pin_to_trusted(cache, rid: str | None, decision) -> None:
    """Pins the request ID to trusted once customer data was seen. Only ever pins to trusted:
    remembering "external" would let a later call with customer data skip detection."""
    if rid and decision.tier == core.TRUSTED and decision.signals.names():
        await cache.async_set_cache(
            f"telconova:trusted:{rid}", True, ttl=TRUSTED_CHAT_TTL
        )


def detect_signals(data: dict):
    """5. What in the request affects routing. Fails closed: a parsing bug means customer context."""
    try:
        signals = core.detect_signals(data)
    except Exception:  # noqa: BLE001 - never let a parsing bug open the external path
        signals = core.Signals(customer_context=True)
    chatlog.step(data, "signals", found=signals.names())
    return signals


async def decide(data: dict, client: str, rid: str | None, requested: str, signals):
    """6. Maps the alias and signals to a tier; an unknown alias is a 400."""
    try:
        return core.decide(requested, signals)
    except core.UnknownAlias as e:
        await _reject(data, rid, client, "unknown_alias", str(e), requested=requested)


def apply_route(data: dict, decision, client: str, rid: str | None) -> None:
    """7. Points the request at the tier and leaves the route in metadata for later hooks."""
    data["model"] = decision.tier
    metadata = data.setdefault("metadata", {})
    metadata[META_KEY] = {
        "request_id": rid,
        "client": client,
        "requested": decision.requested,
        "tier": decision.tier,
        "reason": decision.reason,
    }
    metadata["tags"] = [
        *metadata.get("tags", []),
        f"tier:{decision.tier}",
        f"client:{client}",
    ]
    # Propagate the request ID to vLLM so one ID traces UI -> gateway -> model.
    if rid:
        data["extra_headers"] = {
            **(data.get("extra_headers") or {}),
            "X-Request-Id": rid,
        }


def record_route(
    data: dict, decision, client: str, rid: str | None, call_type: str, stripped
) -> None:
    """8. Metrics, structured log and chat-log steps for the decision."""
    ROUTING_DECISIONS.labels(
        client=client,
        requested=decision.requested,
        tier=decision.tier,
        reason=decision.reason,
    ).inc()
    log_event(
        "routing_decision",
        request_id=rid,
        client=client,
        call_type=call_type,
        requested=decision.requested,
        tier=decision.tier,
        reason=decision.reason,
        signals=decision.signals.names(),
        stripped_params=stripped,
    )
    chatlog.step(
        data,
        "routed",
        requested=decision.requested,
        tier=decision.tier,
        reason=decision.reason,
    )
    chatlog.step(
        data,
        "sent_to_model",
        tier=decision.tier,
        messages=chatlog.snapshot(data.get("messages")),
        params=body(data.get("proxy_server_request"), "messages"),
    )
