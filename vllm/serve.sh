#!/usr/bin/env bash
# Container entrypoint of Dockerfile.qwen3 / Dockerfile.smollm2: serves the
# quantize.sh checkpoint mounted at /model with vLLM's OpenAI API. vLLM reads
# the quantization (NVFP4) from the checkpoint's config, so no --quantization.
set -euo pipefail
if [ ! -f /model/config.json ]; then
  echo "No checkpoint at /model: run quantize.sh and mount models/<name>-nvfp4 there." >&2
  exit 1
fi
# --enable-log-requests logs the X-Request-Id of each request; --max-log-len 0 keeps its text out of the logs.
# exec so vLLM is PID 1 and gets SIGTERM directly. vLLM reads VLLM_API_KEY itself.
exec vllm serve /model \
  --host "$HOST" \
  --port "$PORT" \
  --served-model-name "$SERVED_NAME" \
  --dtype "${DTYPE:-float16}" \
  --gpu-memory-utilization "$GPU_MEM_UTIL" \
  --max-model-len "$MAX_MODEL_LEN" \
  --max-num-seqs "$MAX_NUM_SEQS" \
  --enable-chunked-prefill \
  --enable-prefix-caching \
  --enable-log-requests \
  --max-log-len 0 \
  ${KV_CACHE_MEMORY:+--kv-cache-memory "$KV_CACHE_MEMORY"} \
  ${MAX_NUM_BATCHED_TOKENS:+--max-num-batched-tokens "$MAX_NUM_BATCHED_TOKENS"} \
  ${TOOL_CALL_PARSER:+--enable-auto-tool-choice --tool-call-parser "$TOOL_CALL_PARSER"} \
  ${CHAT_TEMPLATE:+--chat-template "$CHAT_TEMPLATE"}
