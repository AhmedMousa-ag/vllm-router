#!/usr/bin/env bash
# Installs NVIDIA DCGM Exporter into the monitoring namespace so Prometheus
# can scrape GPU metrics (port 9400, /metrics; NodePort 30400 via k8s/monitoring). Run after gpu-operator.sh.
set -euo pipefail

NAMESPACE="monitoring"
VERSION="4.10.0"   # pinned: newer charts can rename metrics that dashboards/telconova-gpu.json uses
SERVICE_MONITOR="true"  # true once prometheus-operator CRDs exist

for bin in kubectl helm; do
  command -v "$bin" >/dev/null 2>&1 || { echo "!! $bin is not installed" >&2; exit 1; }
done

helm repo add gpu-helm-charts https://nvidia.github.io/dcgm-exporter/helm-charts >/dev/null 2>&1 || true
helm repo update gpu-helm-charts

echo ">> installing dcgm-exporter into $NAMESPACE"
helm upgrade --install dcgm-exporter gpu-helm-charts/dcgm-exporter \
  --namespace "$NAMESPACE" --create-namespace \
  ${VERSION:+--version "$VERSION"} \
  --set serviceMonitor.enabled="$SERVICE_MONITOR" \
  --wait --timeout 5m

kubectl get pods,svc -n "$NAMESPACE" -l app.kubernetes.io/name=dcgm-exporter
