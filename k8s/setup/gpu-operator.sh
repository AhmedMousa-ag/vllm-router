#!/usr/bin/env bash
# Installs the NVIDIA GPU Operator into minikube. The host already provides
# the driver and container toolkit (minikube start --gpus all), so the
# operator only manages the device plugin, GPU feature discovery, etc.
# DCGM monitoring is installed separately by dcgm-exporter.sh.
set -euo pipefail

NAMESPACE="gpu-operator"
VERSION="v26.7.3"   # pinned chart version

for bin in kubectl helm minikube; do
  command -v "$bin" >/dev/null 2>&1 || { echo "!! $bin is not installed" >&2; exit 1; }
done

# minikube's own device plugin addon would clash with the operator's.
minikube addons disable nvidia-device-plugin >/dev/null 2>&1 || true

helm repo add nvidia https://helm.ngc.nvidia.com/nvidia >/dev/null 2>&1 || true
helm repo update nvidia

GPU_REPLICAS="4"

# Time slicing: each physical GPU is advertised as $GPU_REPLICAS nvidia.com/gpu,
# so the qwen3 and smollm2 vLLM pods can share one GPU (compute only, not memory).
kubectl create namespace "$NAMESPACE" --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -f - <<YAML
apiVersion: v1
kind: ConfigMap
metadata:
  name: time-slicing-config
  namespace: $NAMESPACE
data:
  any: |-
    version: v1
    sharing:
      timeSlicing:
        renameByDefault: false
        resources:
          - name: nvidia.com/gpu
            replicas: $GPU_REPLICAS
YAML

echo ">> installing gpu-operator into $NAMESPACE"
helm upgrade --install gpu-operator nvidia/gpu-operator \
  --namespace "$NAMESPACE" --create-namespace \
  ${VERSION:+--version "$VERSION"} \
  --set driver.enabled=false \
  --set toolkit.enabled=false \
  --set dcgmExporter.enabled=false \
  --set devicePlugin.config.name=time-slicing-config \
  --set devicePlugin.config.default=any \
  --wait=legacy --timeout 10m

# Helm 4's default (kstatus) waiter can't read ClusterPolicy's status and
# times out even when it's healthy, so wait on its own state field instead.
echo ">> waiting for ClusterPolicy to be ready"
kubectl wait clusterpolicy/cluster-policy --for=jsonpath='{.status.state}'=ready --timeout=10m

kubectl get pods -n "$NAMESPACE"
echo ">> allocatable nvidia.com/gpu (each physical GPU time-sliced into $GPU_REPLICAS):"
kubectl get nodes -o custom-columns='NODE:.metadata.name,GPU:.status.allocatable.nvidia\.com/gpu'
