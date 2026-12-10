#!/usr/bin/env bash
# Installs kubectl, minikube and helm (latest stable) into $BIN_DIR if missing.
set -euo pipefail

BIN_DIR="${BIN_DIR:-$HOME/.local/bin}"
mkdir -p "$BIN_DIR"
case ":$PATH:" in *":$BIN_DIR:"*) ;; *) export PATH="$BIN_DIR:$PATH";; esac

OS="$(uname -s | tr '[:upper:]' '[:lower:]')"
case "$(uname -m)" in
  x86_64) ARCH=amd64 ;;
  aarch64|arm64) ARCH=arm64 ;;
  *) echo "!! unsupported arch $(uname -m)" >&2; exit 1 ;;
esac

if ! command -v kubectl >/dev/null 2>&1; then
  ver="$(curl -fsSL https://dl.k8s.io/release/stable.txt)"
  echo ">> installing kubectl $ver"
  curl -fsSLo "$BIN_DIR/kubectl" "https://dl.k8s.io/release/$ver/bin/$OS/$ARCH/kubectl"
  chmod +x "$BIN_DIR/kubectl"
fi

if ! command -v minikube >/dev/null 2>&1; then
  echo ">> installing minikube"
  curl -fsSLo "$BIN_DIR/minikube" "https://storage.googleapis.com/minikube/releases/latest/minikube-$OS-$ARCH"
  chmod +x "$BIN_DIR/minikube"
fi

if ! command -v helm >/dev/null 2>&1; then
  echo ">> installing helm"
  curl -fsSL https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 \
    | HELM_INSTALL_DIR="$BIN_DIR" USE_SUDO=false bash
fi

echo ">> kubectl $(kubectl version --client -o yaml | grep gitVersion | awk '{print $2}'), $(minikube version --short), helm $(helm version --short)"
