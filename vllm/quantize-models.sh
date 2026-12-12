#!/usr/bin/env bash
# Runs inside the quantize image (see Dockerfile / quantize.sh).
# Quantizes every model in MODELS into $OUT_ROOT/<name>-<qformat>.
set -euo pipefail

QFORMAT="nvfp4"
OUT_ROOT="/models"
FORCE=0   # 1 = re-quantize even if the output exists
MODELS=(
  "qwen3:Qwen/Qwen3-1.7B"
  "smollm2:HuggingFaceTB/SmolLM2-1.7B-Instruct"
)

for entry in "${MODELS[@]}"; do
  name="${entry%%:*}"; id="${entry#*:}"
  out="$OUT_ROOT/$name-$QFORMAT"
  if [ -f "$out/config.json" ] && [ "$FORCE" != 1 ]; then
    echo ">> $out exists, skipping (set FORCE=1 in quantize-models.sh to redo)"; continue
  fi
  python quantize.py "$id" "$out" --qformat "$QFORMAT"
done
ls -d "$OUT_ROOT"/*
