# Image for quantize.py: NVIDIA TensorRT Model Optimizer on a pinned Python.
# The torch wheels pulled in by nvidia-modelopt bundle CUDA, so a slim base is
# enough; the host only needs the NVIDIA driver + nvidia-container-toolkit.
FROM python:3.12-slim

ARG MODELOPT_VERSION=0.49.0

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/hf-cache

RUN pip install "nvidia-modelopt[hf]==${MODELOPT_VERSION}" datasets

WORKDIR /app
COPY quantize.py quantize-models.sh ./
RUN chmod +x quantize-models.sh

# /models: output checkpoints (bind-mounted), /hf-cache: Hugging Face downloads.
VOLUME ["/models", "/hf-cache"]
ENTRYPOINT ["./quantize-models.sh"]
