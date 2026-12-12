#!/usr/bin/env bash
# Downloads Qwen3-1.7B and SmolLM2-1.7B-Instruct and quantizes them with NVIDIA
# TensorRT Model Optimizer (nvidia-modelopt) inside a Docker container, saving
# vLLM-ready checkpoints to $OUT_ROOT/<name>-<qformat> on the host (bind mount).
# start-*.sh pick these up automatically.
#
# QFORMAT (set in quantize-models.sh, default nvfp4):
#   nvfp4  4-bit weights (~1 GB/model). Native on Blackwell; on Ampere (RTX 3050)
#          vLLM runs it weight-only through Marlin kernels.
#   fp8    8-bit weights (~2 GB/model). Native on Ada/Hopper; weight-only on Ampere.
# Needs Docker + nvidia-container-toolkit. Calibration needs ~3.5 GB of GPU
# memory in bf16; if the GPU runs out, set DEVICE=cpu below (slower).
# Optional env passed through: HF_TOKEN, CALIB_SIZE, CALIB_LEN.
set -euo pipefail
cd "$(dirname "$0")"

MODELOPT_VERSION="0.49.0"   # nvidia-modelopt (TensorRT Model Optimizer)
BUILD_IMAGE="nvidia-modelopt:$MODELOPT_VERSION"
OUT_ROOT="$PWD/models"
HF_CACHE="$HOME/.cache/huggingface"
DEVICE="gpu"      # gpu | cpu
mkdir -p "$OUT_ROOT" "$HF_CACHE"

source ./common.sh
GPU_ARGS=(--gpus all)
if [ "$DEVICE" = cpu ]; then
  GPU_ARGS=(-e DEVICE=cpu)
else
  require_nvidia_docker   # or set DEVICE=cpu above
fi

docker build --build-arg MODELOPT_VERSION="$MODELOPT_VERSION" -t "$BUILD_IMAGE" .

# Run as the host user so the checkpoints aren't owned by root.
docker run --rm "${GPU_ARGS[@]}" \
  --user "$(id -u):$(id -g)" \
  -v "$OUT_ROOT:/models" \
  -v "$HF_CACHE:/hf-cache" \
  -e HOME=/tmp \
  ${CALIB_SIZE:+-e CALIB_SIZE="$CALIB_SIZE"} \
  ${CALIB_LEN:+-e CALIB_LEN="$CALIB_LEN"} \
  ${HF_TOKEN:+-e HF_TOKEN="$HF_TOKEN"} \
  "$BUILD_IMAGE"
