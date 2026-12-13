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
from litellm.integrations.custom_logger import CustomLogger

from telconova import pre_calls_ops as ops
from telconova.configs.settings import GUARD_KEY as _GUARD_KEY
from telconova.configs.settings import META_KEY as _META_KEY
from telconova.configs.settings import TEXT_FIELDS as _TEXT_FIELDS
from telconova.utils import chatlog
from telconova.utils.obs import TIER_ERRORS, log_event
from telconova.utils.request import client_name as _client
from telconova.utils.request import log_chat as _log_chat
from telconova.utils.request import recorder as _recorder
from telconova.utils.response import answer as _answer
from telconova.utils.response import mask_attrs as _mask_attrs
from telconova.utils.response import mask_stream as _mask_stream
from telconova.utils.response import stream_answer as _stream_answer


def _is_unavailable(exc: Exception, status: int) -> bool:
    """The model is down, overloaded or cooled down (as opposed to a bad request)."""
    # A deployment in cooldown after failures surfaces as a 400 "no healthy deployments".
    return (
        status >= 500
        or status in (408, 429)
        or "no healthy deployments" in str(exc).lower()
    )


def _output_recorder(data: dict, client: str):
    route = (data.get("metadata") or {}).get(_META_KEY) or {}
    return _recorder(data, client, route.get("request_id", "unknown"), "output")


class RoutingHook(CustomLogger):
    # TODO Optimize by only checking the last user message.
    async def async_pre_call_hook(self, user_api_key_dict, cache, data, call_type):
        client = _client(user_api_key_dict)
        rid = core.request_id(data) or None  # the client's own ID; never made up here
        requested = str(data.get("model", ""))
        # 1. Log the request exactly as the client sent it.
        ops.receive(data, client, call_type)
        # This request ID already sent to trusted for customer data? Then skip detection below.
        pinned = await ops.pinned_to_trusted(cache, data, rid)
        # 2. Refuse endpoints other than chat/text completions (400).
        await ops.check_call_type(data, client, rid, call_type)
        # 3. Remove parameters clients may not set.
        stripped = ops.strip_params(data)
        # 4. Guardrails on the input: block (200 refusal) or flag.
        await ops.screen_input(data, client, rid)
        # 5. Find routing signals (cached: customer context); a parsing bug counts as customer context.
        signals = (
            core.Signals(customer_context=True) if pinned else ops.detect_signals(data)
        )
        # 6. Pick the tier from alias + signals; unknown alias is a 400. Pin trusted for this request ID.
        decision = await ops.decide(data, client, rid, requested, signals)
        await ops.pin_to_trusted(cache, rid, decision)
        # 7. Point the request at the tier and store the route in metadata.
        ops.apply_route(data, decision, client, rid)
        # 8. Record metrics, logs and chat-log steps for the decision.
        ops.record_route(data, decision, client, rid, call_type, stripped)
        return data

    async def async_post_call_success_hook(self, data, user_api_key_dict, response):
        chatlog.step(data, "model_answered", answer=chatlog.raw(_answer(response)))
        counts: dict[str, int] = {}
        for choice in getattr(response, "choices", None) or []:
            message = getattr(choice, "message", None)
            for obj in (choice, message):
                _mask_attrs(obj, _TEXT_FIELDS, counts)
            for call in getattr(message, "tool_calls", None) or []:
                _mask_attrs(call.function, ("arguments",), counts)
        self._record_output(data, user_api_key_dict, counts)
        chatlog.step(data, "output_screened", masked=counts)
        await _log_chat(data, self._rid(data), "answered", answer=_answer(response))
        return response

    # Output: check model responses for the same three patterns before they reach the user.
    async def async_post_call_streaming_iterator_hook(
        self, user_api_key_dict, response, request_data
    ):
        # Held back until complete: a value is only recognisable once all of it has arrived.
        chunks = [chunk async for chunk in response]
        chatlog.step(
            request_data,
            "model_answered",
            stream=True,
            chunks=len(chunks),
            answer=chatlog.raw([_stream_answer(chunks)]),
        )
        counts: dict[str, int] = {}
        _mask_stream(chunks, counts)
        self._record_output(request_data, user_api_key_dict, counts)
        chatlog.step(request_data, "output_screened", masked=counts)
        await _log_chat(
            request_data,
            self._rid(request_data),
            "answered",
            stream=True,
            answer=[_stream_answer(chunks)],
        )
        for chunk in chunks:
            yield chunk

    @staticmethod
    def _rid(data) -> str | None:
        return (((data or {}).get("metadata") or {}).get(_META_KEY) or {}).get(
            "request_id"
        )

    @staticmethod
    def _record_output(data, user_api_key_dict, counts):
        if counts:
            record = _output_recorder(data, _client(user_api_key_dict))
            for label, n in counts.items():
                record(label, "redacted", count=n)

    async def async_post_call_failure_hook(
        self, request_data, original_exception, user_api_key_dict, traceback_str=None
    ):
        route = ((request_data or {}).get("metadata") or {}).get(_META_KEY)
        if (
            not route
        ):  # rejected before routing (auth / unknown alias): keep original error
            return
        status = getattr(original_exception, "status_code", None) or 500
        chatlog.step(
            request_data,
            "model_failed",
            tier=route["tier"],
            status=status,
            error=type(original_exception).__name__,
        )
        TIER_ERRORS.labels(
            client=route["client"],
            tier=route["tier"],
            error=type(original_exception).__name__,
        ).inc()
        log_event(
            "model_call_failed",
            request_id=route["request_id"],
            client=route["client"],
            tier=route["tier"],
            reason=route["reason"],
            status=status,
            error=type(original_exception).__name__,
        )
        if route["tier"] == core.TRUSTED and _is_unavailable(
            original_exception, status
        ):
            # Clear, explicit error. There is deliberately no fallback to external.
            detail = {
                "error": "trusted model unavailable; this request may only be served by the "
                "trusted tier and was not sent anywhere else. Retry later.",
                "tier": core.TRUSTED,
                "request_id": route["request_id"],
            }
            await _log_chat(
                request_data,
                route["request_id"],
                "failed",
                status=503,
                error=detail["error"],
            )
            raise HTTPException(status_code=503, detail=detail)
        await _log_chat(
            request_data,
            route["request_id"],
            "failed",
            status=status,
            error=type(original_exception).__name__,
        )

    async def async_post_call_response_headers_hook(
        self,
        data,
        user_api_key_dict,
        response,
        request_headers=None,
        litellm_call_info=None,
    ):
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
            headers.update(
                {
                    "x-telconova-tier": route["tier"],
                    "x-telconova-route-reason": route["reason"],
                }
            )
            if route["request_id"]:
                headers["x-request-id"] = route["request_id"]
        return headers


routing_hook = RoutingHook()
