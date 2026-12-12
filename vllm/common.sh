# Shared helper for start-*.sh and quantize.sh. Source it, don't run it.

# Exits unless Docker can hand GPUs to containers (nvidia-container-toolkit).
require_nvidia_docker() {
  if ! command -v nvidia-ctk >/dev/null || ! docker info 2>/dev/null | grep -q 'Runtimes:.*nvidia'; then
    echo "NVIDIA Container Toolkit not installed/configured for Docker." >&2
    echo "Install: https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html" >&2
    echo "then: sudo nvidia-ctk runtime configure --runtime=docker && sudo systemctl restart docker" >&2
    exit 1
  fi
}

