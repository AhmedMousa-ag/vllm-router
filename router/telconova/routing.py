"""LiteLLM proxy hook that applies the guardrails and the routing policy to every request.

One hook does both, so the order is fixed: guardrails (guardrails.py), then
routing. The rules of both are in Rust (router/core). Responses are masked again on their way out.

Registered in config.yaml under litellm_settings.callbacks. It runs after auth
and before the model call; it rewrites data["model"] from the client's alias
to a tier ("trusted" / "external"), which are the model_list names in
config.yaml. Each tier has exactly one deployment and no fallbacks, so a
request routed to trusted can only ever reach the trusted vLLM.
"""

import telconova_core as core
from fastapi import HTTPException
from litellm.exceptions import ModifyResponseException
from litellm.integrations.custom_logger import CustomLogger

from telconova import guardrails
from telconova.headers import set_headers
from telconova.obs import GUARDRAIL_DECISIONS, REJECTIONS, ROUTING_DECISIONS, TIER_ERRORS, log_event

_META_KEY = "telconova_routing"
_GUARD_KEY = "telconova_guardrails"
# The endpoints whose input and output the guardrails understand. Others are refused.
_CALL_TYPES = frozenset({"completion", "acompletion", "text_completion", "atext_completion"})


def _is_unavailable(exc: Exception, status: int) -> bool:
    """The model is down, overloaded or cooled down (as opposed to a bad request)."""
    # A deployment in cooldown after failures surfaces as a 400 "no healthy deployments".
    return status >= 500 or status in (408, 429) or "no healthy deployments" in str(exc).lower()


def _client(user_api_key_dict) -> str:
    return getattr(user_api_key_dict, "key_alias", None) or "unknown"


def _recorder(data: dict, client: str, rid: str, stage: str):
    """Logs, counts and remembers (for the response header) guardrail decisions."""
    actions = data.setdefault("metadata", {}).setdefault(_GUARD_KEY, [])

    def record(kind: str, action: str, **details) -> None:
        actions.append(f"{stage}:{kind}:{action}")
        GUARDRAIL_DECISIONS.labels(client=client, stage=stage, type=kind, action=action).inc()
        log_event("guardrail_decision", request_id=rid, client=client, stage=stage,
                  type=kind, action=action, **details)

    return record


def _output_recorder(data: dict, client: str):
    route = (data.get("metadata") or {}).get(_META_KEY) or {}
    return _recorder(data, client, route.get("request_id", "unknown"), "output")


def _mask_attrs(obj, names: tuple[str, ...], counts: dict) -> None:
    for name in names:
        if isinstance(value := getattr(obj, name, None), str):
            setattr(obj, name, core.redact_tree(value, counts))


_TEXT_FIELDS = ("content", "reasoning_content", "text")


def _mask_stream(chunks: list, counts: dict) -> None:
    """Masks a complete stream in place. A value can span chunks, so each field is joined
    first; if something was masked, the whole text moves to the field's first chunk."""
    parts: dict[tuple, list] = {}
    for chunk in chunks:
        for choice in getattr(chunk, "choices", None) or []:
            delta = getattr(choice, "delta", None)
            for obj in (choice, delta):
                for name in _TEXT_FIELDS:
                    if isinstance(getattr(obj, name, None), str):
                        parts.setdefault((choice.index, name), []).append((obj, name))
            for call in getattr(delta, "tool_calls", None) or []:
                if isinstance(getattr(call.function, "arguments", None), str):
                    parts.setdefault((choice.index, "tool", call.index), []).append((call.function, "arguments"))
    for fields in parts.values():
        text = "".join(getattr(obj, name) for obj, name in fields)
        masked = core.redact_tree(text, counts)
        if masked != text:
            for i, (obj, name) in enumerate(fields):
                setattr(obj, name, masked if i == 0 else "")


class RoutingHook(CustomLogger):
    async def async_pre_call_hook(self, user_api_key_dict, cache, data, call_type):
        client = _client(user_api_key_dict)
        rid = core.request_id(data) or None  # the client's own ID; never made up here
        requested = str(data.get("model", ""))

        if call_type not in _CALL_TYPES:
            REJECTIONS.labels(client=client, reason="unsupported_endpoint").inc()
            log_event("routing_rejected", request_id=rid, client=client,
                      call_type=call_type, reason="unsupported_endpoint")
            raise HTTPException(status_code=400, detail={
                "error": "this gateway only serves /v1/chat/completions and /v1/completions",
                "request_id": rid})

        stripped = core.strip_forbidden(data)

        try:
            flagged = await guardrails.screen_request(data, rid, _recorder(data, client, rid, "input"))
        except guardrails.Blocked as refusal:
            # Becomes a normal 200 answer (finish_reason content_filter); no model is called.
            headers = {"x-telconova-guardrails": ",".join(data["metadata"][_GUARD_KEY])}
            if rid:
                headers["x-request-id"] = rid.encode("ascii", "ignore").decode()
            set_headers(headers)
            raise ModifyResponseException(message=str(refusal), model="guardrail", request_data=data,
                                          guardrail_name="salary") from None
        if flagged:
            data["metadata"][core.GUARDRAIL_FLAG] = True

        try:
            signals = core.detect_signals(data)
        except Exception:  # noqa: BLE001 - never let a parsing bug open the external path
            signals = core.Signals(customer_context=True)

        try:
            decision = core.decide(requested, signals)
        except core.UnknownAlias as e:
            REJECTIONS.labels(client=client, reason="unknown_alias").inc()
            log_event("routing_rejected", request_id=rid, client=client,
                      requested=requested, reason="unknown_alias")
            raise HTTPException(status_code=400, detail={"error": str(e), "request_id": rid})

        data["model"] = decision.tier
        metadata = data.setdefault("metadata", {})
        metadata[_META_KEY] = {
            "request_id": rid,
            "client": client,
            "requested": decision.requested,
            "tier": decision.tier,
            "reason": decision.reason,
        }
        metadata["tags"] = [*metadata.get("tags", []), f"tier:{decision.tier}", f"client:{client}"]
        # Propagate the request ID to vLLM so one ID traces UI -> gateway -> model.
        if rid:
            data["extra_headers"] = {**(data.get("extra_headers") or {}), "X-Request-Id": rid}

        ROUTING_DECISIONS.labels(client=client, requested=decision.requested,
                                 tier=decision.tier, reason=decision.reason).inc()
        log_event("routing_decision", request_id=rid, client=client, call_type=call_type,
                  requested=decision.requested, tier=decision.tier, reason=decision.reason,
                  signals=decision.signals.names(), stripped_params=stripped)
        return data

    async def async_post_call_success_hook(self, data, user_api_key_dict, response):
        counts: dict[str, int] = {}
        for choice in getattr(response, "choices", None) or []:
            message = getattr(choice, "message", None)
            for obj in (choice, message):
                _mask_attrs(obj, _TEXT_FIELDS, counts)
            for call in getattr(message, "tool_calls", None) or []:
                _mask_attrs(call.function, ("arguments",), counts)
        self._record_output(data, user_api_key_dict, counts)
        return response

    async def async_post_call_streaming_iterator_hook(self, user_api_key_dict, response, request_data):
        # Held back until complete: a value is only recognisable once all of it has arrived.
        chunks = [chunk async for chunk in response]
        counts: dict[str, int] = {}
        _mask_stream(chunks, counts)
        self._record_output(request_data, user_api_key_dict, counts)
        for chunk in chunks:
            yield chunk

    @staticmethod
    def _record_output(data, user_api_key_dict, counts):
        if counts:
            record = _output_recorder(data, _client(user_api_key_dict))
            for label, n in counts.items():
                record(label, "redacted", count=n)

    async def async_post_call_failure_hook(self, request_data, original_exception,
                                           user_api_key_dict, traceback_str=None):
        route = ((request_data or {}).get("metadata") or {}).get(_META_KEY)
        if not route:  # rejected before routing (auth / unknown alias): keep original error
            return
        status = getattr(original_exception, "status_code", None) or 500
        TIER_ERRORS.labels(client=route["client"], tier=route["tier"],
                           error=type(original_exception).__name__).inc()
        log_event("model_call_failed", request_id=route["request_id"], client=route["client"],
                  tier=route["tier"], reason=route["reason"], status=status,
                  error=type(original_exception).__name__)
        if route["tier"] == core.TRUSTED and _is_unavailable(original_exception, status):
            # Clear, explicit error. There is deliberately no fallback to external.
            raise HTTPException(status_code=503, detail={
                "error": "trusted model unavailable; this request may only be served by the "
                         "trusted tier and was not sent anywhere else. Retry later.",
                "tier": core.TRUSTED,
                "request_id": route["request_id"],
            })

    async def async_post_call_response_headers_hook(self, data, user_api_key_dict, response,
                                                    request_headers=None, litellm_call_info=None):
        """Runs on success, failure and streaming; these headers override LiteLLM's own."""
        headers = {
            # Clients only ever learn the tier, never the real model or its URL.
            "x-litellm-model-name": "redacted",
            "x-litellm-model-api-base": "redacted",
        }
        metadata = (data or {}).get("metadata") or {}
        if actions := metadata.get(_GUARD_KEY):
            headers["x-telconova-guardrails"] = ",".join(actions)
        route = metadata.get(_META_KEY)
        if route:  # for the UI debug panel
            headers.update({
                "x-telconova-tier": route["tier"],
                "x-telconova-route-reason": route["reason"],
            })
            if route["request_id"]:
                headers["x-request-id"] = route["request_id"]
        return headers


routing_hook = RoutingHook()
