"""Helpers about the request, shared by the pre-call steps and the post-call hooks."""

from telconova.configs.settings import GUARD_KEY, META_KEY, UNLOGGED_BODY_KEYS
from telconova.utils import chatlog
from telconova.utils.obs import GUARDRAIL_DECISIONS, log_event


def client_name(user_api_key_dict) -> str:
    return getattr(user_api_key_dict, "key_alias", None) or "unknown"


def body(request: dict, *drop: str) -> dict:
    return {
        k: v
        for k, v in ((request or {}).get("body") or {}).items()
        if k not in UNLOGGED_BODY_KEYS | set(drop)
    }


def recorder(data: dict, client: str, rid: str, stage: str):
    """Logs, counts and remembers (for the response header) guardrail decisions."""
    actions = data.setdefault("metadata", {}).setdefault(GUARD_KEY, [])

    def record(kind: str, action: str, **details) -> None:
        actions.append(f"{stage}:{kind}:{action}")
        GUARDRAIL_DECISIONS.labels(
            client=client, stage=stage, type=kind, action=action
        ).inc()
        log_event(
            "guardrail_decision",
            request_id=rid,
            client=client,
            stage=stage,
            type=kind,
            action=action,
            **details,
        )
        chatlog.step(
            data, "guardrail", stage=stage, type=kind, action=action, **details
        )

    return record


async def log_chat(
    data: dict, rid: str | None, outcome: str, status: int = 200, **returned
) -> None:
    """Last step, then the whole request (summary + steps) goes to the chat's file (chatlog.py)."""
    data = data or {}
    if chatlog.recorded(data):
        return
    metadata = data.get("metadata") or {}
    route = metadata.get(META_KEY) or {}
    chatlog.step(data, "returned", status=status, **returned)
    await chatlog.record(
        data,
        rid,
        outcome=outcome,
        status=status,
        **{
            k: route[k] for k in ("client", "requested", "tier", "reason") if k in route
        },
        guardrails=metadata.get(GUARD_KEY, []),
    )
