#!/usr/bin/env bash
# Requires minikube and kubectl (see install-tools.sh). Starts minikube,
# builds the UI and gateway images into it and applies every yml file in the k8s folder.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$(readlink -f "$0")")/../.." && pwd)"
K8S_DIR="$ROOT_DIR/k8s"
UI_DIR="$ROOT_DIR/ui"
ROUTER_DIR="$ROOT_DIR/router"
# Quantized checkpoints from vllm/quantize.sh, served by the vLLM pods.
MODELS_DIR="$ROOT_DIR/vllm/models"
DRIVER="docker"
# Fixed minikube size: 8 CPUs, 14 GB RAM, all GPUs.
CPUS=8
MEMORY="14g"
GPUS="all"
DISK="50g"

for bin in minikube kubectl; do
  command -v "$bin" >/dev/null 2>&1 || { echo "!! $bin is not installed" >&2; exit 1; }
done
echo ">> using $(minikube version --short)"

# --gpus needs the NVIDIA Container Toolkit registered as a docker runtime.
if [ "$GPUS" != "none" ] && { ! command -v nvidia-ctk >/dev/null 2>&1 \
    || ! docker info 2>/dev/null | grep -q 'Runtimes:.*nvidia'; }; then
  echo "!! NVIDIA Container Toolkit not installed/configured for Docker." >&2
  echo "   Install: https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html" >&2
  echo "   then: sudo nvidia-ctk runtime configure --runtime=docker && sudo systemctl restart docker" >&2
  echo "   (or set GPUS=\"none\" in this script to start without GPUs)" >&2
  exit 1
fi
echo ">> NVIDIA Container Toolkit: $(nvidia-ctk --version 2>/dev/null | head -1)"

if minikube status >/dev/null 2>&1; then
  echo ">> minikube already running: start flags (cpus, gpus, parallel image pulls) not re-applied; run minikube delete to recreate"
else
  echo ">> starting minikube (driver: $DRIVER, cpus: $CPUS, memory: $MEMORY, gpus: $GPUS, disk: $DISK)"
  # --gpus needs the docker driver plus nvidia-container-toolkit on the host.
  minikube start --driver="$DRIVER" --container-runtime=docker \
    --cpus="$CPUS" --memory="$MEMORY" --gpus="$GPUS" --disk-size="$DISK" \
    --extra-config=kubelet.serialize-image-pulls=false
  # Parallel pulls: otherwise the multi-GB vLLM image blocks every other pull
  # (e.g. kube-prometheus-stack's admission job) until it finishes.
fi

# The vLLM pods mount /mnt/vllm-models from the node (hostPath).
if ls "$MODELS_DIR"/*/config.json >/dev/null 2>&1; then
  echo ">> copying quantized models from $MODELS_DIR into minikube"
  minikube ssh -- sudo mkdir -p /mnt/vllm-models
  docker cp "$MODELS_DIR/." minikube:/mnt/vllm-models/
else
  echo "!! no quantized models in $MODELS_DIR: run vllm/quantize.sh first, vLLM pods won't start" >&2
fi

if [ -f "$UI_DIR/Dockerfile" ]; then
  echo ">> building telconova-ui image inside minikube"
  minikube image build -t telconova-ui:latest "$UI_DIR"
fi

if [ -f "$ROUTER_DIR/Dockerfile" ]; then
  echo ">> building telconova-router (LiteLLM gateway) image inside minikube"
  minikube image build -t telconova-router:latest "$ROUTER_DIR"
fi

echo ">> applying manifests from $K8S_DIR"
# Namespaces first so the resources that live in them can be created.
find "$K8S_DIR" -name 'namespace.yml' -exec kubectl apply -f {} \;
# SmolLM2's tool-aware chat template, mounted by k8s/vllm/smollm2.yml.
kubectl create configmap smollm2-chat-template -n vllm-telconova \
  --from-file="$ROOT_DIR/vllm/smollm2-chat-template.jinja" --dry-run=client -o yaml | kubectl apply -f -
# servicemonitors/ needs the prometheus-operator CRDs: monitoring.sh applies it.
find "$K8S_DIR" -name '*.yml' -not -path '*/servicemonitors/*' -not -path '*/dashboards/*' -print0 \
  | xargs -0 -n1 kubectl apply -f
# Kustomize builds the Grafana dashboards ConfigMap from the JSON files.
kubectl apply -k "$K8S_DIR/monitoring/dashboards"
# The image tag is always :latest, so a rebuilt gateway only goes live with a restart.
kubectl -n router-telconova rollout restart deployment/litellm-gateway

echo ">> done"
kubectl get pods -n ui-telconova
