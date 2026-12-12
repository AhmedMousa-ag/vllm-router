# Gateway (routing layer)

LiteLLM proxy (`ghcr.io/berriai/litellm:v1.113.2`) plus two small extensions:

| File | Role |
|---|---|
| `config.yaml` | Two tiers, one vLLM each: `trusted` = Qwen3-1.7B, `external` = SmolLM2-1.7B. No fallbacks. |
| `telconova/policy.py` | Pure routing rules (alias + signals -> tier, reason). Unit-tested. |
| `telconova/routing.py` | LiteLLM hook: applies the policy, logs every decision, maps a trusted outage to 503. |
| `telconova/auth.py` | One API key per client (`GATEWAY_CLIENT_KEYS`), no database. |
| `telconova/obs.py` | JSON logs + Prometheus counters. |

## Routing rules

Clients send `model` = `auto`, `trusted` or `external`. Real model names are rejected (400).

| Signal (any of them = customer data) | Where it comes from |
|---|---|
| `customer_context` | `x-customer-id` request header (the logged-in customer) |
| `tool_results` | a `tool` message or an assistant `tool_calls` message in the conversation |
| `guardrail_flagged` | `metadata.guardrail_flagged`, set by the guardrail hook |

- Customer data → **trusted**, whatever the alias (`external` is overridden, reason `external_denied_customer_data:...`).
- No customer data: `auto` → external, `trusted` → trusted, `external` → external.
- Trusted down → `503 trusted model unavailable ...` with the request ID. External is never tried: the config has no fallbacks, and the hook strips `fallbacks`, `api_base` and similar fields that clients send.
- If reading the signals raises an error, the request goes to trusted.

Responses carry `x-telconova-tier`, `x-telconova-route-reason` and `x-request-id`. LiteLLM's `x-litellm-model-name` / `x-litellm-model-api-base` are masked.

## Request ID and logs

The client sends `x-request-id` (the gateway makes one up if it is missing). The gateway forwards it to vLLM as `X-Request-Id`. There is one JSON line per decision, for example:

```json
{"event": "routing_decision", "request_id": "...", "client": "chat-ui", "requested": "auto",
 "tier": "trusted", "reason": "customer_data:customer_context", "signals": ["customer_context"]}
```

Other events: `routing_rejected`, `auth_rejected`, `model_call_failed`. Logs never contain customer values or prompts (`turn_off_message_logging: true`).

## Metrics (`GET /metrics`)

These are LiteLLM's own metrics (requests, tokens and latency per model, by key alias), plus:
`telconova_routing_decisions_total{client,requested,tier,reason}`,
`telconova_gateway_rejections_total{client,reason}` and `telconova_tier_errors_total{client,tier,error}`.
Prometheus scrapes them through `k8s/monitoring/servicemonitors/gateway.yml`.

## Run

Kubernetes: `./start.sh` builds `telconova-router` into minikube and applies `k8s/router/`. The gateway is at
`http://litellm-gateway.router-telconova.svc.cluster.local:4000/v1` inside the cluster and at `http://$(minikube ip):30440/v1` from the host.
Set real keys as `k8s/router/secret.yml` describes. The `chat-ui` key must equal `ui-secrets/gateway-api-key`.

Docker, local vLLMs on :8001/:8002:

```bash
cp router/.env.example router/.env   # then set keys
docker build -t telconova-router router
docker run --rm --network host --env-file router/.env telconova-router
```

## Tests (no GPU needed)

The real gateway image runs in front of two mock vLLMs that record what they receive. A second gateway has its trusted
backend down.

```bash
docker compose -f router/tests/compose.yml up --build --abort-on-container-exit --exit-code-from tests
docker compose -f router/tests/compose.yml down
```

What the tests cover:
- Customer data and tool results reach only trusted.
- `external` with customer data is forced to trusted.
- When trusted is down: a 503, and nothing reaches external.
- Bad keys and real model names are rejected.
- Clients cannot inject fallbacks or an `api_base`.
- The request ID reaches the model.
- Responses never reveal the real model or its URL.
