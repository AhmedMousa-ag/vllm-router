#!/usr/bin/env bash
# Installs kubectl/minikube/helm if missing, starts minikube + applies k8s
# manifests, installs the NVIDIA GPU operator, Prometheus + Grafana and the
# DCGM exporter, then brings up docker compose (UI, Jenkins).
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

SETUP_DIR="$PWD/k8s/setup"
export BIN_DIR="${BIN_DIR:-$HOME/.local/bin}"
export PATH="$BIN_DIR:$PATH"

"$SETUP_DIR/install-tools.sh"
K8S_DIR="$PWD/k8s" UI_DIR="$PWD/ui" "$SETUP_DIR/init-minikube.sh"
"$SETUP_DIR/gpu-operator.sh"
"$SETUP_DIR/monitoring.sh"
DCGM_SERVICE_MONITOR=true "$SETUP_DIR/dcgm-exporter.sh"

docker compose up -d --build "$@"

IP="$(minikube ip)"
echo ">> Grafana:    http://$IP:30300 (admin/admin)"
echo ">> Prometheus: http://$IP:30090"
