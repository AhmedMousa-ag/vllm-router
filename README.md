# TelcoNova AI gateway

A small, self-hosted AI platform. Two open models run on vLLM behind one gateway that applies the guardrails and decides
which model may see a request. A customer chat app sits on top, with monitoring across everything.

The stack runs on a local Kubernetes cluster (minikube) with one NVIDIA GPU. Jenkins runs next to it in Docker Compose.

| Folder | What it holds |
|---|---|
| [ui/](ui/) | Streamlit chat app and the LangGraph agent with its mock tools |
| [router/](router/README.md) | LiteLLM gateway: API keys, guardrails, routing rules, and their tests |
| [vllm/](vllm/README.md) | Model quantization and serving, with the GPU memory math |
| `k8s/` | Kubernetes manifests, Grafana dashboards, and the setup scripts in `k8s/setup/` |
| `jenkins/` | Jenkins image and the steps shared by the pipelines |
| [architecture.dio](architecture.dio) | Architecture diagram (open it with draw.io or its VS Code extension) |

## Prerequisites

### Hardware

> **macOS is not supported.** The stack needs an NVIDIA GPU and the NVIDIA Container Toolkit, which macOS does not have.
>
> **Windows:** supported through WSL2 only. See [Setup.md](Setup.md) for everything to install.

| | Needed | Developed on |
|---|---|---|
| OS | Linux | Ubuntu 24.04, x86_64 |
| GPU | One NVIDIA GPU with at least 4 GiB of memory | RTX 3050 Laptop, 4 GiB |
| RAM | 16 GB | 16 GB, nearly full with everything running |
| Free disk | About 60 GB (the vLLM image alone is 26 GB) | |

### Install these first

| Tool | Version used | Why |
|---|---|---|
| NVIDIA driver | 580 | The pinned vLLM image needs CUDA 13.0, which driver 580 or newer provides |
| [Docker Engine](https://docs.docker.com/engine/install/) with the Compose and Buildx plugins | 28.4, Compose 2.39 | Runs minikube, Jenkins and every build. Your user must be able to run `docker` without `sudo` |
| [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html) | 1.20 | Lets containers use the GPU |
| [Helm](https://helm.sh/docs/intro/install/) | **4.x** (4.3.3) | Installs the GPU operator and monitoring. See the note below |
| `git`, `curl` | any | Clone the repo, download tools |

The scripts do not install the NVIDIA driver. On Ubuntu, install it once and reboot:

```bash
sudo ubuntu-drivers list               # shows the driver versions available
sudo ubuntu-drivers install nvidia:580 # or any version from 580 up
sudo reboot
```

For other distributions, see the [NVIDIA driver installation guide](https://docs.nvidia.com/datacenter/tesla/driver-installation-guide/).

After installing the NVIDIA Container Toolkit, register it with Docker:

```bash
sudo nvidia-ctk runtime configure --runtime=docker
sudo systemctl restart docker
```

> **Helm:** install version 4 yourself. `start.sh` only installs Helm when it is missing, and then it installs Helm 3,
> while the setup scripts use an option written for Helm 4 (`--wait=legacy`).

### Installed for you

`start.sh` downloads `kubectl` and `minikube` into `~/.local/bin` if they are missing. It was developed with kubectl
1.35.0 and minikube 1.38.0.

### Not needed on your machine

These run inside Docker images:

| Tool | Where it runs |
|---|---|
| Python 3.12 | The UI and quantization images. The gateway uses the Python in the LiteLLM image |
| Rust 1.97 | The first build stage of the gateway image, which compiles the guardrail and routing rules |
| CUDA toolkit, PyTorch, vLLM | The vLLM and quantization images. The host only needs the driver |
| Java | The Jenkins image |

### Check your machine

```bash
nvidia-smi                          # driver 580 or newer
docker compose version
docker info | grep -i runtimes      # must list "nvidia"
helm version --short                # v4.x
```

## Start the stack

### 1. Quantize the models (once)

```bash
./vllm/quantize.sh
```

This downloads Qwen3-1.7B and SmolLM2-1.7B-Instruct from Hugging Face and writes 4-bit versions to `vllm/models/`
(2.4 GB in total). Models that are already there are skipped. Both models are public, so no Hugging Face token is needed.

It needs about 3.5 GB of free GPU memory, so run it before the stack is up. If the GPU runs out of memory, set
`DEVICE="cpu"` in the script; that is slower.

Run this before `start.sh`. Without these files, `start.sh` prints a warning and the model pods do not start.

### 2. Run `start.sh`

```bash
./start.sh
```

The first run downloads tens of GB, so its duration depends mostly on your connection.

## What `start.sh` does

It runs the scripts in `k8s/setup/` in this order, and stops at the first error:

| Step | Script | What it does |
|---|---|---|
| 1 | `install-tools.sh` | Installs `kubectl`, `minikube` and `helm` into `~/.local/bin` if they are missing |
| 2 | `init-minikube.sh` | Checks the NVIDIA Container Toolkit and starts minikube with all CPUs, memory and GPUs. Copies the quantized models into it, builds the UI and gateway images, and applies the manifests and Grafana dashboards |
| 3 | `gpu-operator.sh` | Installs the NVIDIA GPU operator and turns on time slicing, so both models can share one GPU |
| 4 | `monitoring.sh` | Installs Prometheus and Grafana, then tells Prometheus to scrape the gateway and the models |
| 5 | `dcgm-exporter.sh` | Installs the exporter for GPU metrics (usage, memory, temperature, power) |
| 6 | `docker compose up` | Builds and starts Jenkins, with access to the host's Docker and to minikube |

Steps 3 to 5 install these Helm charts. Everything else in the cluster is plain manifests from `k8s/`.

| Chart | Version | Namespace |
|---|---|---|
| `gpu-operator` | v26.7.3 | `gpu-operator` |
| `kube-prometheus-stack` | 96.2.1 | `monitoring` |
| `dcgm-exporter` | 4.10.0 | `monitoring` |

The versions are pinned by `VERSION` at the top of each script, so every machine gets the same charts. `helm list -A`
shows what is installed.

At the end it prints the addresses. `<ip>` is the output of `minikube ip`:

| Service | Address | Login |
|---|---|---|
| Chat UI | `http://<ip>:30501` | |
| Gateway (OpenAI API) | `http://<ip>:30440/v1` | Client API key |
| Grafana | `http://<ip>:30300` | `admin` / `admin` |
| Prometheus | `http://<ip>:30090` | |
| GPU metrics | `http://<ip>:30400/metrics` | |
| Jenkins | `http://localhost:8080` | Set on first use |

**The models are ready later than the script.** vLLM has to load each model, and SmolLM2 waits until Qwen3 is healthy.
Follow them with:

```bash
kubectl get pods -n vllm-telconova -w
```

### Good to know

- **Running it again is safe, except for secrets.** It reuses the running cluster, rebuilds the images and restarts the
  gateway. It also applies the `secret.yml` files again, which replaces your own keys with the placeholders.
- **The keys in the repo are placeholders.** Each `k8s/*/secret.yml` shows the command that sets a real one. The UI's key
  must match the `chat-ui` key of the gateway.
- **minikube keeps its first settings.** To change its CPUs, memory or GPUs, run `minikube delete` and then `start.sh`.
- **Jenkins starts without jobs.** On a new machine, create one pipeline job per Jenkinsfile: `ui/Jenkinsfile`,
  `router/Jenkinsfile`, `vllm/Jenkinsfile` and `k8s/monitoring/Jenkinsfile`.
- **Jenkins can control your machine's Docker**, which is equal to root access. Only run code you trust.

### Stop it

```bash
docker compose down   # Jenkins
minikube stop         # the cluster; start.sh brings it back
```

`minikube delete` removes the cluster and everything in it.

## Run the leak tests

One command, from the repo root. It only needs Docker: no GPU, no cluster, and the stack does not have to be running.

```bash
docker compose -f router/tests/compose.yml up --build --abort-on-container-exit --exit-code-from tests
```

It exits with 0 when every test passes. [test_leaks.py](router/tests/test_leaks.py) sends prompts the way the chat UI
does (an OpenAI chat completion with the UI's system prompt and headers) to the real gateway, in front of two mock
models that record everything they receive. A second gateway, `gateway-trusted-down`, has its trusted model
unreachable. The tests prove R7:

| Guarantee | Test |
|---|---|
| A phone number, IBAN or card number never reaches any model unmasked, nor the answer | `test_sensitive_value_never_reaches_a_model_the_answer_or_the_log` (one case each) |
| Customer data never reaches the external model, even when `external` is asked for by name | `test_customer_data_never_reaches_external` (`auto`, `trusted`, `external`) |
| ...including when trusted is down: a clear 503, no fallback to external | `test_trusted_down_fails_clearly_and_never_falls_back_to_external` |
| A salary request is refused before any model call, streamed or not (rules only: no model screens messages) | `test_salary_request_is_blocked_before_any_model_call` |
| A tool always uses the session's customer ID, even when the model asks for another customer | `test_tool_uses_the_session_customer_when_another_is_asked_for` (each customer tool), `test_no_tool_offers_the_model_a_customer_id` |

Each test also checks the chat log: every router step is logged in order, and only the first step holds a raw value.

At the end it prints where the logs are: `router/tests/logs/`, one `<chat id>.json` per chat, for human review. Each
request in a file lists every step the gateway took, from the request as sent to the response as returned; see
[router/README.md](router/README.md#chat-logs). Remove the test containers afterwards with
`docker compose -f router/tests/compose.yml down -v`.
