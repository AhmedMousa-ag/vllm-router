# Gateway (guardrails and routing)

LiteLLM proxy (`ghcr.io/berriai/litellm:v1.113.2`) plus our hook. The guardrail and routing rules are written in Rust
and loaded into LiteLLM's Python process as a normal module (PyO3):

| File | Role |
|---|---|
| `config.yaml` | Two tiers, one vLLM each: `trusted` = Qwen3-1.7B, `external` = SmolLM2-1.7B. No fallbacks. |
| `core/` (Rust, module `telconova_core`) | All the rules: redaction, salary words, alias + signals -> tier and reason. |
| `core/src/countries/` | One folder per Arab country: `mod.rs` has what differs there, `cases.json` the sample messages to test. |
| `telconova/guardrails.py` | Runs the guardrails in order (rules only, no network call). |
| `telconova/routing.py` | LiteLLM hook: runs the guardrails, then the policy; masks responses; logs every decision, maps a trusted outage to 503. |
| `telconova/auth.py` | One API key per client (`GATEWAY_CLIENT_KEYS`), no database. |
| `telconova/pre_calls_ops.py` | The pre-call steps of the routing hook, one function each. |
| `telconova/configs/settings.py` | Every env var and constant of the gateway. |
| `telconova/utils/obs.py` | JSON logs + Prometheus counters. |
| `telconova/utils/chatlog.py` | Chat logs: one JSON file per chat, with every step of every request. |
| `telconova/utils/headers.py` | Response headers for refused requests. |
| `telconova/utils/request.py`, `utils/response.py` | Shared request helpers; output masking. |

Python keeps what must use LiteLLM's own objects: the hook, auth, metrics and response headers. The module is built for
Python's stable ABI, so a LiteLLM image with a newer Python needs no code change. `docker build` compiles it; no Rust
is needed on the machine. Its regex engine runs in linear time, so no input can make a guardrail hang, and requests
nested more than 200 levels deep are refused.

## Guardrails

They run inside the routing hook, before any routing decision, in this order:

1. **Redact.** Phone numbers, IBANs and cards become `[PHONE]`, `[IBAN]` and `[CARD]` in every part of the request
   (all messages, tool calls, tool results). The request is also flagged, so it goes to trusted only.
2. **Block by rule.** A user message asking about pay (salary, payroll, wages, earn, income, compensation, "get paid",
   "how much does ... make", sueldo, cuánto gana, rémunération, combien gagne, راتب, بيقبض كام, ...) is refused before
   any model call.
3. **Output.** Responses are masked the same way. Streams are held back until complete, because a value can span chunks.

A refusal is a normal 200 answer with a polite message and `finish_reason: content_filter`.

**Rules only, no model judge (assumption).** The spec says a salary request "never reaches a model" and that guardrails
are rule-based. A model judge would catch more rephrasings, but only by sending the message to a model first, so the
salary block is a word rule only and no message is sent to a model to be screened.

**Countries.** Each of the 22 Arab countries has a folder in `core/src/countries/`:

- `mod.rs`: IBAN length, local phone formats of 7 or 8 digits (`5512 3456` in Qatar), and salary words used only there (مرتب in Egypt).
- `cases.json`: an IBAN, phones, salary words, harmless messages, and paraphrases the word rule does not catch (known misses).

Rules that hold everywhere (cards, phones of 9 or more digits, راتب, salaire) are not repeated there. A word with a second,
harmless meaning is not listed, because it would refuse harmless messages, for example معاش (also pension) or شهرية (also monthly). To add a country, create its
folder and add its name to the list in `countries/mod.rs`.

Known limits:
- A salary request that avoids every listed word ("what does the boss take home?", most dialect and Somali rephrasings)
  is not refused. It is still screened for phone numbers, IBANs and cards, and routed like any other message.
- The rule also refuses harmless uses of those words ("can I pay when my salary arrives?", "how do I earn loyalty points?").
- Numbers written as words, split over several messages, or shorter than 8 digits are not masked (except `321 23 45`, the format of Comoros). 8-digit numbers are masked when written together, or grouped as in one of the countries. Other runs of 9 or more digits are masked, even if they are not phone numbers.
- Two ordinary numbers can look like a short phone (`5000 6000`) and are then masked.
- Streaming clients get the whole answer at once.
- Only `/v1/chat/completions` and `/v1/completions` are served; other endpoints are refused because their content is not screened.

## Routing rules

Clients send `model` = `auto`, `trusted` or `external`. Real model names are rejected (400).

| Signal (any of them = customer data) | Where it comes from |
|---|---|
| `customer_context` | `x-customer-id` request header (the logged-in customer) |
| `tool_results` | a `tool` message or an assistant `tool_calls` message in the conversation |
| `guardrail_flagged` | the guardrails masked something |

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

Guardrails log `guardrail_decision` (stage, type, action, request ID, never the value). Other events: `routing_rejected`, `auth_rejected`, `model_call_failed`. These stdout logs never contain customer values or prompts (`turn_off_message_logging: true`); the chat logs below do hold the masked messages.

### Chat logs

The gateway writes one file per chat to `CHAT_LOG_DIR` (`/app/logs` in the image): `<chat id>.json`. The chat ID is the
`x-chat-id` header, which the UI sends once per conversation; without it, the request ID names the file. A chat ID that
is not a plain name (letters, digits, `-`, `_`) is replaced by its SHA-256, so it cannot write outside the folder.

Each file lists the chat's requests in order. Each request has a summary (`outcome`, `status`, `tier`, `reason`,
`guardrails`) and `steps`, every step the gateway took, with `ms` since the request arrived:

| Step | Holds |
|---|---|
| `received` | URL, headers and body exactly as the client sent them, **before redaction** |
| `params_checked` | parameters removed (fallbacks, `api_base`, ...) |
| `guardrail` | one per decision: type, action and what decided it (`by: rule`) |
| `input_screened` | the messages after redaction, and whether the input was flagged |
| `signals` | what routing found (`customer_context`, `tool_results`, `guardrail_flagged`) |
| `routed` | requested alias, tier and reason |
| `sent_to_model` | the messages and parameters sent to the model |
| `model_answered` | the model's answer **before output masking** |
| `output_screened` | what output masking replaced |
| `blocked` / `rejected` / `model_failed` | why the request stopped, when it did |
| `returned` | the status and answer the client got |

`received` and `model_answered` can hold raw phone numbers, IBANs and card numbers, so their text is only written
when `CHAT_LOG_RAW=true`; otherwise it reads "omitted". The image sets `CHAT_LOG_RAW=false`; the tests set it to true when run from the command line, and Jenkins runs them with false.
Turning it on in production puts customer data on disk. In Kubernetes the folder is inside the pod, so the files are
lost when it restarts; mount a volume at `/app/logs` to keep them.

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

The real gateway image runs in front of two mock vLLMs (`tests/mock_vllm.py`) that record what they receive.

```bash
docker compose -f router/tests/compose.yml up --build --abort-on-container-exit --exit-code-from tests
docker compose -f router/tests/compose.yml down -v
```

`tests/test_leaks.py` has one helper, `chat(prompt, model=..., customer_id=..., chat_id=..., **params)`, that sends a
prompt the way the chat UI does: an OpenAI chat completion with the UI's system prompt, model alias and headers. Any
other chat-completions parameter the gateway takes (`stream`, `temperature`, `max_tokens`, `tools`, ...) passes through.
`chat(..., base_url=TRUSTED_DOWN_URL)` sends to a second gateway, `gateway-trusted-down`, whose trusted model is
unreachable. The tests cover R7:

- a phone number, an IBAN and a card number (one case each) reach no model, answer or log step after `received` unmasked;
- customer data goes to trusted only, for `auto`, `trusted` and `external`, and with trusted down the gateway answers
  503 and calls nothing else;
- a salary request (streamed or not) is refused with no model call (four phrasings, English, Arabic and Spanish), and logged as `blocked`;
- the UI's real LangGraph agent, with a mock model that asks each customer tool for another customer, still gets the
  session customer's data, and no tool offers the model a customer ID.

Run by hand, the gateway runs with `CHAT_LOG_RAW=true` (full prompts logged); Jenkins sets `CHAT_LOG_RAW=false`. When the tests end, `tests/conftest.py` copies the chat logs to
`router/tests/logs/` (owned by `HOST_UID`/`HOST_GID`, default 1000) and prints that path.
