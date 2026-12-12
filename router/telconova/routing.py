"""LiteLLM proxy hook that applies the routing policy to every request.

Registered in config.yaml under litellm_settings.callbacks. It runs after auth
and before the model call; it rewrites data["model"] from the client's alias
to a tier ("trusted" / "external"), which are the model_list names in
config.yaml. Each tier has exactly one deployment and no fallbacks, so a
request routed to trusted can only ever reach the trusted vLLM.
"""

import uuid

from fastapi import HTTPException
from litellm.integrations.custom_logger import CustomLogger

from telconova import policy
from telconova.obs import REJECTIONS, ROUTING_DECISIONS, TIER_ERRORS, log_event

_META_KEY = "telconova_routing"


def _is_unavailable(exc: Exception, status: int) -> bool:
    """The model is down, overloaded or cooled down (as opposed to a bad request)."""
    # A deployment in cooldown after failures surfaces as a 400 "no healthy deployments".
    return status >= 500 or status in (408, 429) or "no healthy deployments" in str(exc).lower()


def _client(user_api_key_dict) -> str:
    return getattr(user_api_key_dict, "key_alias", None) or "unknown"


class RoutingHook(CustomLogger):
    async def async_pre_call_hook(self, user_api_key_dict, cache, data, call_type):
        client = _client(user_api_key_dict)
        rid = policy.request_id(data) or uuid.uuid4().hex
        requested = str(data.get("model", ""))

        stripped = [k for k in policy.FORBIDDEN_CLIENT_PARAMS if data.pop(k, None) is not None]

        try:
            signals = policy.detect_signals(data)
        except Exception:  # noqa: BLE001 - never let a parsing bug open the external path
            signals = policy.Signals(customer_context=True)

        try:
            decision = policy.decide(requested, signals)
        except policy.UnknownAlias as e:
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
        data["extra_headers"] = {**(data.get("extra_headers") or {}), "X-Request-Id": rid}

        ROUTING_DECISIONS.labels(client=client, requested=decision.requested,
                                 tier=decision.tier, reason=decision.reason).inc()
        log_event("routing_decision", request_id=rid, client=client, call_type=call_type,
                  requested=decision.requested, tier=decision.tier, reason=decision.reason,
                  signals=decision.signals.names(), stripped_params=stripped)
        return data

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
        if route["tier"] == policy.TRUSTED and _is_unavailable(original_exception, status):
            # Clear, explicit error. There is deliberately no fallback to external.
            raise HTTPException(status_code=503, detail={
                "error": "trusted model unavailable; this request may only be served by the "
                         "trusted tier and was not sent anywhere else. Retry later.",
                "tier": policy.TRUSTED,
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
        route = ((data or {}).get("metadata") or {}).get(_META_KEY)
        if route:  # for the UI debug panel
            headers.update({
                "x-telconova-tier": route["tier"],
                "x-telconova-route-reason": route["reason"],
                "x-request-id": route["request_id"],
            })
        return headers


routing_hook = RoutingHook()
