#!/usr/bin/env bash
# Installs kubectl/minikube/helm if missing, starts minikube + applies k8s
# manifests, installs the NVIDIA GPU operator, Prometheus + Grafana and the
# DCGM exporter, then brings up docker compose (Jenkins).
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

SETUP_DIR="$PWD/k8s/setup"
BIN_DIR="$HOME/.local/bin"
export PATH="$BIN_DIR:$PATH"

"$SETUP_DIR/install-tools.sh"
"$SETUP_DIR/init-minikube.sh"
"$SETUP_DIR/gpu-operator.sh"
"$SETUP_DIR/monitoring.sh"
"$SETUP_DIR/dcgm-exporter.sh"

# Jenkins: workspace shared with the host's Docker, and access to its socket (see docker-compose.yml).
mkdir -p "$HOME/.jenkins-workspace"
DOCKER_GID="$(stat -c %g /var/run/docker.sock)" docker compose up -d --build

IP="$(minikube ip)"
echo ">> Grafana:    http://$IP:30300 (admin/admin)"
echo ">> Prometheus: http://$IP:30090"
echo ">> DCGM:       http://$IP:30400/metrics"
echo ">> Gateway:    http://$IP:30440/v1 (LiteLLM)"
echo ">> UI:         http://$IP:30501"
