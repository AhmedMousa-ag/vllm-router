#!/usr/bin/env bash
# Installs Prometheus + Grafana (kube-prometheus-stack) into the monitoring
# namespace. Grafana is exposed on NodePort 30300, Prometheus on 30090.
set -euo pipefail

NAMESPACE="monitoring"
VERSION="96.2.1"   # pinned chart version
# Metrics are kept on a persistent volume, so they survive a Prometheus pod restart.
PROMETHEUS_DISK="10Gi"
PROMETHEUS_RETENTION="10d"
PROMETHEUS_RETENTION_SIZE="8GB"   # below the disk size: the oldest data is dropped first
GRAFANA_USER="admin"
GRAFANA_PASSWORD="admin"

for bin in kubectl helm; do
  command -v "$bin" >/dev/null 2>&1 || { echo "!! $bin is not installed" >&2; exit 1; }
done

helm repo add prometheus-community https://prometheus-community.github.io/helm-charts >/dev/null 2>&1 || true
helm repo update prometheus-community

echo ">> installing kube-prometheus-stack into $NAMESPACE (waits up to 30m for images to pull; no output until done)"
# *SelectorNilUsesHelmValues=false: pick up every ServiceMonitor/PodMonitor,
# not only ones labelled for this release (e.g. dcgm-exporter's).
helm upgrade --install kube-prometheus-stack prometheus-community/kube-prometheus-stack \
  --namespace "$NAMESPACE" --create-namespace \
  ${VERSION:+--version "$VERSION"} \
  --set prometheus.prometheusSpec.serviceMonitorSelectorNilUsesHelmValues=false \
  --set prometheus.prometheusSpec.podMonitorSelectorNilUsesHelmValues=false \
  --set prometheus.prometheusSpec.retention="$PROMETHEUS_RETENTION" \
  --set prometheus.prometheusSpec.retentionSize="$PROMETHEUS_RETENTION_SIZE" \
  --set "prometheus.prometheusSpec.storageSpec.volumeClaimTemplate.spec.accessModes[0]=ReadWriteOnce" \
  --set prometheus.prometheusSpec.storageSpec.volumeClaimTemplate.spec.resources.requests.storage="$PROMETHEUS_DISK" \
  --set prometheus.service.type=NodePort \
  --set prometheus.service.nodePort=30090 \
  --set alertmanager.enabled=false \
  --set grafana.adminUser="$GRAFANA_USER" \
  --set grafana.adminPassword="$GRAFANA_PASSWORD" \
  --set grafana.service.type=NodePort \
  --set grafana.service.nodePort=30300 \
  --set grafana.persistence.enabled=true \
  --wait=legacy --timeout 30m
# --wait=legacy: the grafana image is ~1.4GB and can take longer than the
# Deployment's 10m progress deadline to pull; Helm 4's default waiter aborts on
# that "Failed" condition even though the pod recovers once the pull finishes.

# ServiceMonitors (vLLM, ...) need the CRDs the chart just installed.
SM_DIR="$(dirname "$(readlink -f "$0")")/../monitoring/servicemonitors"
echo ">> applying ServiceMonitors from $SM_DIR"
kubectl apply -f "$SM_DIR" --recursive

kubectl get pods,svc -n "$NAMESPACE"
