"""Response headers for refused requests.

LiteLLM runs its response-headers hook for normal answers only, so a guardrail refusal
would reach the client without them. This wraps the proxy app: the hook calls
set_headers() while it handles a request, and the wrapper adds them to that response.
"""

from contextvars import ContextVar

from litellm.proxy.proxy_server import app

_headers: ContextVar[dict[str, str] | None] = ContextVar(
    "telconova_headers", default=None
)


def set_headers(headers: dict[str, str]) -> None:
    if (current := _headers.get()) is not None:
        current.update(headers)


class _HeadersMiddleware:
    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.inner(scope, receive, send)
        headers: dict[str, str] = {}
        _headers.set(
            headers
        )  # one dict per request; tasks started for it share the dict

        async def send_with_headers(message):
            if message["type"] == "http.response.start" and headers:
                extra = [(k.encode(), v.encode()) for k, v in headers.items()]
                message = {**message, "headers": [*message.get("headers", []), *extra]}
            await send(message)

        await self.inner(scope, receive, send_with_headers)


# LiteLLM loads its callbacks during startup, when add_middleware() is no longer allowed.
if app.middleware_stack is None:
    app.add_middleware(_HeadersMiddleware)
else:
    app.middleware_stack = _HeadersMiddleware(app.middleware_stack)
