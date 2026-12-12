#!/usr/bin/env bash
# Builds Dockerfile.smollm2 and runs it: SmolLM2-1.7B-Instruct served by vLLM's OpenAI API at
# http://localhost:8002/v1 (model name "smollm2-1.7b"). Serves the quantize.sh
# checkpoint models/smollm2-nvfp4, mounted read-only at /model.
# Runs in the foreground: Ctrl-C stops and removes the container.
# Optional overrides passed through if set: DTYPE, GPU_MEM_UTIL, KV_CACHE_MEMORY (bytes), MAX_MODEL_LEN,
# MAX_NUM_SEQS, HF_TOKEN, VLLM_API_KEY (default "EMPTY"). Defaults live in Dockerfile.smollm2.
set -euo pipefail
cd "$(dirname "$0")"
source ./common.sh

VLLM_TAG="v0.34.0"   # vllm/vllm-openai base image, pinned: newest needing only CUDA 13.0 (driver 580; v0.35.0 needs 13.2)
IMAGE="vllm-smollm2:$VLLM_TAG"
CONTAINER="vllm-smollm2"
PORT="8002"
QUANT_DIR="$PWD/models/smollm2-nvfp4"
HF_CACHE="$HOME/.cache/huggingface"
export VLLM_API_KEY="${VLLM_API_KEY:-EMPTY}"

if [ ! -f "$QUANT_DIR/config.json" ]; then
  echo "$QUANT_DIR not found: run quantize.sh first." >&2
  exit 1
fi
require_nvidia_docker
mkdir -p "$HF_CACHE"

# .dockerignore keeps the context to serve.sh (models/ is not sent).
docker build --build-arg VLLM_TAG="$VLLM_TAG" -t "$IMAGE" -f Dockerfile.smollm2 .

docker rm -f "$CONTAINER" >/dev/null 2>&1 || true
echo ">> http://localhost:$PORT/v1"
# --ipc=host: vLLM/PyTorch need more shared memory than Docker's 64 MB default.
# -e VAR (no value) copies VAR from this env, so unset overrides keep the image default.
exec docker run --rm --name "$CONTAINER" \
  --gpus all \
  --ipc=host \
  -p "$PORT:$PORT" \
  -v "$HF_CACHE:/hf-cache" \
  -v "$QUANT_DIR:/model:ro" \
  ${DTYPE:+-e DTYPE} \
  ${GPU_MEM_UTIL:+-e GPU_MEM_UTIL} \
  ${KV_CACHE_MEMORY:+-e KV_CACHE_MEMORY} \
  ${MAX_MODEL_LEN:+-e MAX_MODEL_LEN} \
  ${MAX_NUM_SEQS:+-e MAX_NUM_SEQS} \
  ${HF_TOKEN:+-e HF_TOKEN} \
  -e VLLM_API_KEY \
  "$IMAGE"
