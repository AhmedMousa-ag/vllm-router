# TelcoNova gateway: LiteLLM proxy + routing hook + per-client key auth.
# The guardrail and routing rules are a Rust module (core/) that the hook imports.
FROM rust:1.97-slim-bookworm AS core
WORKDIR /core
COPY core/Cargo.toml core/Cargo.lock ./
COPY core/src src
RUN cargo build --release --locked \
    && install -D target/release/libtelconova_core.so /out/telconova_core.abi3.so

# Used by tests/compose.yml only, which provides the `ui` build context (the tests run the UI's agent).
FROM python:3.12-slim AS tests
COPY --from=ui requirements.txt /tmp/ui-requirements.txt
RUN pip install -q --root-user-action=ignore pytest -r /tmp/ui-requirements.txt
COPY --from=core /out /opt/telconova

# Base image runs as non-root (65532) and keeps LiteLLM in /app.
FROM ghcr.io/berriai/litellm:v1.113.2

COPY config.yaml /opt/telconova/config.yaml
COPY --from=core /out /opt/telconova
COPY telconova /opt/telconova/telconova
# One JSON file per chat (telconova/utils/chatlog.py). Mount a volume here to keep them.
USER root
RUN mkdir -p /app/logs && chown 65532:65532 /app/logs
USER 65532
ENV PYTHONPATH=/opt/telconova \
    PYTHONUNBUFFERED=1 \
    CHAT_LOG_DIR=/app/logs \
    CHAT_LOG_RAW=false

# 4000: API. 4001: metrics without a key, never publish it outside the cluster.
EXPOSE 4000 4001
CMD ["--config", "/opt/telconova/config.yaml", "--host", "0.0.0.0", "--port", "4000"]
