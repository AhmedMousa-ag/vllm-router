# TelcoNova gateway: LiteLLM proxy + routing hook + per-client key auth.
# Base image runs as non-root (65532) and keeps LiteLLM in /app.
FROM ghcr.io/berriai/litellm:v1.113.2

COPY config.yaml /opt/telconova/config.yaml
COPY telconova /opt/telconova/telconova
ENV PYTHONPATH=/opt/telconova \
    PYTHONUNBUFFERED=1

EXPOSE 4000
CMD ["--config", "/opt/telconova/config.yaml", "--host", "0.0.0.0", "--port", "4000"]
