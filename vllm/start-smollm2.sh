#!/usr/bin/env bash
# Serves HuggingFaceTB/SmolLM2-1.7B-Instruct with vLLM's OpenAI-compatible API at http://$HOST:$PORT/v1
# (model name in requests: "smollm2-1.7b"). Weights are always quantized to FP8 as they
# load; no pre-quantized checkpoint is needed. FP8 is native on Ada/Hopper/
# Blackwell; on Ampere vLLM falls back to FP8 weight-only (FP16 compute).
# Needs ~2 GB of GPU memory for weights, so both models won't fit on a 4 GB GPU.
#
# Requires: pip install vllm
# The model is pulled from Hugging Face on first run (set HF_TOKEN if needed).
set -euo pipefail

MODEL="${MODEL:-HuggingFaceTB/SmolLM2-1.7B-Instruct}"
SERVED_NAME="${SERVED_NAME:-smollm2-1.7b}"
HOST="${HOST:-0.0.0.0}"
PORT="${PORT:-8002}"
# Share of the WHOLE GPU's memory vLLM reserves. GPU time slicing (e.g. k8s)
# shares compute only, not memory: keep the sum across pods on a GPU < 1.
GPU_MEM_UTIL="${GPU_MEM_UTIL:-0.45}"
MAX_MODEL_LEN="${MAX_MODEL_LEN:-4096}"
MAX_NUM_SEQS="${MAX_NUM_SEQS:-8}"
API_KEY="${VLLM_API_KEY:-EMPTY}"

# Prefer the checkpoint quantize.sh made (vLLM reads its modelopt config itself);
# otherwise quantize the original weights to FP8 on the fly while loading.
QFORMAT="${QFORMAT:-nvfp4}"
QUANT_DIR="${QUANT_DIR:-$(dirname "$0")/models/smollm2-$QFORMAT}"
if [ -f "$QUANT_DIR/config.json" ]; then
  MODEL="$QUANT_DIR"; QUANT_ARGS=()
else
  QUANT_ARGS=(--quantization fp8)
fi

# exec so vLLM becomes PID 1 in a container and receives SIGTERM directly.
exec vllm serve "$MODEL" \
  --host "$HOST" \
  --port "$PORT" \
  --served-model-name "$SERVED_NAME" \
  "${QUANT_ARGS[@]}" \
  --dtype float16 \
  --gpu-memory-utilization "$GPU_MEM_UTIL" \
  --max-model-len "$MAX_MODEL_LEN" \
  --max-num-seqs "$MAX_NUM_SEQS" \
  --enforce-eager \
  --api-key "$API_KEY"
