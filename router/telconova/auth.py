"""One API key per client, read from GATEWAY_CLIENT_KEYS ("client=key,client=key").

Wired in config.yaml as general_settings.custom_auth. No database needed: keys
live in an env file / k8s Secret, never in the repo.
"""

import hashlib
import hmac

from fastapi import HTTPException, Request
from litellm.proxy._types import UserAPIKeyAuth

from telconova.configs.settings import GATEWAY_CLIENT_KEYS
from telconova.utils.obs import REJECTIONS, log_event


def _load_keys() -> dict[str, str]:
    keys: dict[str, str] = {}
    for pair in GATEWAY_CLIENT_KEYS.split(","):
        client, sep, key = pair.strip().partition("=")
        if sep and client.strip() and key.strip():
            keys[key.strip()] = client.strip()
    if not keys:
        raise RuntimeError(
            "GATEWAY_CLIENT_KEYS is empty: set at least one client=key pair"
        )
    return keys


_KEYS = _load_keys()


def _client_for(api_key: str) -> str | None:
    for key, client in _KEYS.items():
        if hmac.compare_digest(key.encode(), api_key.encode()):
            return client
    return None


async def user_api_key_auth(request: Request, api_key: str) -> UserAPIKeyAuth:
    token = (api_key or "").removeprefix("Bearer ").strip()
    client = _client_for(token) if token else None
    if client is None:
        REJECTIONS.labels(client="unknown", reason="invalid_api_key").inc()
        log_event("auth_rejected", path=request.url.path, reason="invalid_api_key")
        raise HTTPException(
            status_code=401, detail="invalid or missing gateway API key"
        )
    return UserAPIKeyAuth(
        api_key=hashlib.sha256(token.encode()).hexdigest(),
        key_alias=client,
        user_id=client,
    )
