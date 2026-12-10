#!/usr/bin/env bash
# Downloads Qwen3-1.7B and SmolLM2-1.7B-Instruct and quantizes them with NVIDIA
# TensorRT Model Optimizer (nvidia-modelopt), saving vLLM-ready checkpoints to
# $OUT_ROOT/<name>-<qformat>. start-*.sh pick these up automatically.
#
# QFORMAT (default nvfp4):
#   nvfp4  4-bit weights (~1 GB/model). Native on Blackwell; on Ampere (RTX 3050)
#          vLLM runs it weight-only through Marlin kernels.
#   fp8    8-bit weights (~2 GB/model). Native on Ada/Hopper; weight-only on Ampere.
# Uses its own venv (.venv-quant) so modelopt's torch/transformers pins can't
# break the vLLM install. Calibration needs ~3.5 GB of GPU memory in bf16; if
# the GPU runs out, rerun with DEVICE=cpu (slower).
set -euo pipefail
cd "$(dirname "$0")"

QFORMAT="${QFORMAT:-nvfp4}"
OUT_ROOT="${OUT_ROOT:-$PWD/models}"
VENV="${QUANT_VENV:-$PWD/.venv-quant}"
MODELS=(
  "qwen3:Qwen/Qwen3-1.7B"
  "smollm2:HuggingFaceTB/SmolLM2-1.7B-Instruct"
)

if [ ! -x "$VENV/bin/python" ]; then
  echo ">> creating $VENV"
  python3 -m venv "$VENV"
  "$VENV/bin/pip" install -U pip
  "$VENV/bin/pip" install "nvidia-modelopt[hf]" datasets
fi

for entry in "${MODELS[@]}"; do
  name="${entry%%:*}"; id="${entry#*:}"
  out="$OUT_ROOT/$name-$QFORMAT"
  if [ -f "$out/config.json" ] && [ "${FORCE:-0}" != 1 ]; then
    echo ">> $out exists, skipping (FORCE=1 to redo)"; continue
  fi
  "$VENV/bin/python" quantize.py "$id" "$out" --qformat "$QFORMAT"
done
ls -d "$OUT_ROOT"/*
