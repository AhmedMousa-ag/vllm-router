# TelcoNova gateway: LiteLLM proxy + routing hook + per-client key auth.
# The guardrail and routing rules are a Rust module (core/) that the hook imports.
FROM rust:1.97-slim-bookworm AS core
WORKDIR /core
COPY core/Cargo.toml core/Cargo.lock ./
COPY core/src src
RUN cargo build --release --locked \
    && install -D target/release/libtelconova_core.so /out/telconova_core.abi3.so

# Used by tests/compose.yml only.
FROM python:3.12-slim AS tests
RUN pip install -q --root-user-action=ignore pytest requests
COPY --from=core /out /opt/telconova

# Base image runs as non-root (65532) and keeps LiteLLM in /app.
FROM ghcr.io/berriai/litellm:v1.113.2

COPY config.yaml /opt/telconova/config.yaml
COPY --from=core /out /opt/telconova
COPY telconova /opt/telconova/telconova
ENV PYTHONPATH=/opt/telconova \
    PYTHONUNBUFFERED=1

EXPOSE 4000
CMD ["--config", "/opt/telconova/config.yaml", "--host", "0.0.0.0", "--port", "4000"]
