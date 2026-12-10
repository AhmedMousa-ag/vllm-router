#!/usr/bin/env bash
# Requires minikube and kubectl (see install-tools.sh). Starts minikube,
# builds the UI image into it and applies every yml file in the k8s folder.
set -euo pipefail

K8S_DIR="${K8S_DIR:-/k8s}"
UI_DIR="${UI_DIR:-/ui}"
DRIVER="${MINIKUBE_DRIVER:-docker}"
# Give minikube all host CPUs, RAM and GPUs by default; override via env.
CPUS="${MINIKUBE_CPUS:-max}"
MEMORY="${MINIKUBE_MEMORY:-max}"
GPUS="${MINIKUBE_GPUS:-all}"
DISK="${MINIKUBE_DISK:-50g}"

for bin in minikube kubectl; do
  command -v "$bin" >/dev/null 2>&1 || { echo "!! $bin is not installed" >&2; exit 1; }
done
echo ">> using $(minikube version --short)"

if minikube status >/dev/null 2>&1; then
  echo ">> minikube already running"
else
  echo ">> starting minikube (driver: $DRIVER, cpus: $CPUS, memory: $MEMORY, gpus: $GPUS, disk: $DISK)"
  # --gpus needs the docker driver plus nvidia-container-toolkit on the host.
  minikube start --driver="$DRIVER" --container-runtime=docker \
    --cpus="$CPUS" --memory="$MEMORY" --gpus="$GPUS" --disk-size="$DISK"
fi

if [ -f "$UI_DIR/Dockerfile" ]; then
  echo ">> building telconova-ui image inside minikube"
  minikube image build -t telconova-ui:latest "$UI_DIR"
fi

echo ">> applying manifests from $K8S_DIR"
# Namespaces first so the resources that live in them can be created.
find "$K8S_DIR" -name 'namespace.yml' -exec kubectl apply -f {} \;
kubectl apply -f "$K8S_DIR" --recursive

echo ">> done"
kubectl get pods -n ui-telconova
