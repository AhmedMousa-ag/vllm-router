# Gateway (guardrails and routing)

LiteLLM proxy (`ghcr.io/berriai/litellm:v1.113.2`) plus our hook. The guardrail and routing rules are written in Rust
and loaded into LiteLLM's Python process as a normal module (PyO3):

| File | Role |
|---|---|
| `config.yaml` | Two tiers, one vLLM each: `trusted` = Qwen3-1.7B, `external` = SmolLM2-1.7B. No fallbacks. |
| `core/` (Rust, module `telconova_core`) | All the rules: redaction, salary words, the judge's question and scoring, alias + signals -> tier and reason. |
| `core/src/countries/` | One folder per Arab country: `mod.rs` has what differs there, `cases.json` the sample messages to test. |
| `telconova/guardrails.py` | Runs the guardrails in order and makes the HTTP call to the judge (decision model). |
| `telconova/routing.py` | LiteLLM hook: runs the guardrails, then the policy; masks responses; logs every decision, maps a trusted outage to 503. |
| `telconova/auth.py` | One API key per client (`GATEWAY_CLIENT_KEYS`), no database. |
| `telconova/obs.py` | JSON logs + Prometheus counters. |

Python keeps what must use LiteLLM's own objects: the hook, auth, metrics and response headers. The module is built for
Python's stable ABI, so a LiteLLM image with a newer Python needs no code change. `docker build` compiles it; no Rust
is needed on the machine. Its regex engine runs in linear time, so no input can make a guardrail hang, and requests
nested more than 200 levels deep are refused.

## Guardrails

They run inside the routing hook, before any routing decision, in this order:

1. **Redact.** Phone numbers, IBANs and cards become `[PHONE]`, `[IBAN]` and `[CARD]` in every part of the request
   (all messages, tool calls, tool results). The request is also flagged, so it goes to trusted only.
2. **Block by rule.** A user message with a salary word (salary, payroll, wages, sueldo, راتب, ...) is refused before any model call.
3. **Block by judge.** Paraphrases such as "what does the CEO earn?" are caught by a decision model, on the masked text.
4. **Output.** Responses are masked the same way. Streams are held back until complete, because a value can span chunks.

A refusal is a normal 200 answer with a polite message and `finish_reason: content_filter`.

**Countries.** Each of the 22 Arab countries has a folder in `core/src/countries/`:

- `mod.rs`: IBAN length, local phone formats of 7 or 8 digits (`5512 3456` in Qatar), and salary words used only there (مرتب in Egypt).
- `cases.json`: an IBAN, phones, salary words, paraphrases and harmless messages. The tests and the judge evaluation read it.

Rules that hold everywhere (cards, phones of 9 or more digits, راتب, salaire) are not repeated there. A word with a second,
harmless meaning is left to the judge, for example معاش (also pension) or شهرية (also monthly). To add a country, create its
folder and add its name to the list in `countries/mod.rs`.

**The judge** is the trusted vLLM we already run (Qwen3-1.7B), through its decisions API `/v1/systemone`. It returns
probabilities, not text, so there is nothing to parse. It is never SmolLM2: that is the external tier, and the judge reads
customer messages. A small model favours some answer positions, so the gateway asks with three option orders in one
request and averages them. If the judge is down or slow, the request counts as flagged: trusted only, never external.

Settings (optional): `GUARDRAIL_JUDGE_THRESHOLD` (0.5), `GUARDRAIL_JUDGE_TIMEOUT` (5 seconds), `GUARDRAIL_JUDGE_MODEL`.

Known limits:
- A paraphrased salary request does reach the trusted model, as the judge's input. Only requests with a salary word are refused with no model call at all.
- The rule also refuses harmless uses of those words ("can I pay when my salary arrives?").
- Numbers written as words, split over several messages, or shorter than 8 digits are not masked (except `321 23 45`, the format of Comoros). 8-digit numbers are masked when written together, or grouped as in one of the countries. Other runs of 9 or more digits are masked, even if they are not phone numbers.
- Two ordinary numbers can look like a short phone (`5000 6000`) and are then masked.
- The judge misses some dialect paraphrases, and Somali ones. `tests/judge_eval.py` lists them.
- Streaming clients get the whole answer at once.
- Only `/v1/chat/completions` and `/v1/completions` are served; other endpoints are refused because their content is not screened.

## Routing rules

Clients send `model` = `auto`, `trusted` or `external`. Real model names are rejected (400).

| Signal (any of them = customer data) | Where it comes from |
|---|---|
| `customer_context` | `x-customer-id` request header (the logged-in customer) |
| `tool_results` | a `tool` message or an assistant `tool_calls` message in the conversation |
| `guardrail_flagged` | the guardrails masked something, or the judge did not answer |

- Customer data → **trusted**, whatever the alias (`external` is overridden, reason `external_denied_customer_data:...`).
- No customer data: `auto` → external, `trusted` → trusted, `external` → external.
- Trusted down → `503 trusted model unavailable ...` with the request ID. External is never tried: the config has no fallbacks, and the hook strips `fallbacks`, `api_base` and similar fields that clients send.
- If reading the signals raises an error, the request goes to trusted.

Responses carry `x-telconova-tier`, `x-telconova-route-reason`, `x-telconova-guardrails` (for example `input:PHONE:redacted`) and `x-request-id`. LiteLLM's `x-litellm-model-name` / `x-litellm-model-api-base` are masked.

## Request ID and logs

The client sends `x-request-id` and the gateway forwards it to vLLM as `X-Request-Id`. The gateway never makes one up: without the header, `request_id` is `null` in its logs. There is one JSON line per decision, for example:

```json
{"event": "routing_decision", "request_id": "...", "client": "chat-ui", "requested": "auto",
 "tier": "trusted", "reason": "customer_data:customer_context", "signals": ["customer_context"]}
```

Guardrails log `guardrail_decision` (stage, type, action, request ID, never the value). Other events: `routing_rejected`, `auth_rejected`, `model_call_failed`. Logs never contain customer values or prompts (`turn_off_message_logging: true`).

### Trace one message

The UI logs `chat_started` and `chat_finished` (or `chat_failed`) with the request ID. The same ID is in the logs of the
gateway and of the model. vLLM adds a prefix and suffix to it, and never logs message text (`--max-log-len 0`).

```bash
kubectl -n ui-telconova logs deploy/telconova-ui | grep chat_ | tail -5     # pick a request_id
ID=<request_id>
kubectl -n ui-telconova logs deploy/telconova-ui | grep "$ID"
kubectl -n router-telconova logs deploy/litellm-gateway | grep "$ID"
kubectl -n vllm-telconova logs deploy/vllm-qwen3 | grep "$ID"               # or deploy/vllm-smollm2 for external
```

## Metrics (`GET /metrics`)

Prometheus reads them without a key on port 4001, which only exists inside the cluster. On the public port 4000,
`/metrics` needs a client key, because the metrics name the real models.

These are LiteLLM's own metrics (requests, tokens and latency per model, by key alias), plus:
`telconova_routing_decisions_total{client,requested,tier,reason}`,
`telconova_guardrail_decisions_total{client,stage,type,action}`,
`telconova_gateway_rejections_total{client,reason}` and `telconova_tier_errors_total{client,tier,error}`.
Prometheus scrapes them through `k8s/monitoring/servicemonitors/gateway.yml`.

## Run

Kubernetes: `./start.sh` builds `telconova-router` into minikube and applies `k8s/router/`. The gateway is at
`http://litellm-gateway.router-telconova.svc.cluster.local:4000/v1` inside the cluster and at `http://$(minikube ip):30440/v1` from the host.
The UI can run anywhere, so `k8s/router/networkpolicy.yml` allows traffic from and to any address. Only the client API keys
control access, so replace the placeholder keys before exposing the gateway.
Set real keys as `k8s/router/secret.yml` describes. The `chat-ui` key must equal `ui-secrets/gateway-api-key`.

Docker, local vLLMs on :8001/:8002:

```bash
cp router/.env.example router/.env   # then set keys
docker build -t telconova-router router
docker run --rm --network host --env-file router/.env telconova-router
```

## Tests (no GPU needed)

The real gateway image runs in front of two mock vLLMs that record what they receive. A second gateway has its trusted
backend down. The UI's real agent and tools run against the gateway too.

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
- One request ID links the UI log, the gateway and the model; the gateway never makes one up.
- `/metrics` needs a key on the public port.
- Responses never reveal the real model or its URL.
- Phones, IBANs and cards never reach any model unmasked, and are masked in answers, streamed or not.
- A salary request is refused with no model call; a paraphrase is refused by the judge.
- The UI's tools always use the session's customer ID, even when the model calls them with another customer's.

The mock judge only recognises the word "earn". To measure the real one, with a port-forward to vLLM:

```bash
kubectl -n vllm-telconova port-forward svc/vllm-qwen3 8001:8001 &
docker run --rm --network host --entrypoint python -v "$PWD/router:/src:ro" -e PYTHONPATH=/src:/opt/telconova \
  -e TRUSTED_API_BASE=http://localhost:8001/v1 -e TRUSTED_API_KEY=<vllm api key> \
  telconova-router /src/tests/judge_eval.py
```
