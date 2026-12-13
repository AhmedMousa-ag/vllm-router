# Setup on Windows

The project runs on Windows through **WSL2** (Windows Subsystem for Linux) with Ubuntu. The scripts are bash scripts
written for Linux, so native Windows shells (cmd, PowerShell, Git Bash) are not supported. Inside WSL2 everything runs
the same way as on Linux, with the steps below.

## Requirements

| | Needed |
|---|---|
| Windows | Windows 11, or Windows 10 version 21H2 or newer (needed for GPU support in WSL) |
| GPU | One NVIDIA GPU with at least 4 GiB of memory |
| RAM | 16 GB or more. WSL only gets part of it, see step 3 |
| Free disk | About 60 GB on the drive that holds WSL (the vLLM image alone is 26 GB) |

## On Windows

### 1. NVIDIA driver

Install the NVIDIA driver for Windows, version **580 or newer**, from the
[NVIDIA driver download page](https://www.nvidia.com/Download/index.aspx). WSL uses this Windows driver.

**Do not install an NVIDIA driver inside WSL.** It replaces the files WSL provides and breaks GPU access.

### 2. WSL2 with Ubuntu

In PowerShell, run as administrator:

```powershell
wsl --install -d Ubuntu-24.04
wsl --update
```

Restart Windows if asked, then open **Ubuntu** from the Start menu and create your Linux user.

### 3. Give WSL enough memory and CPUs

By default WSL gets only part of the machine's memory. Minikube starts with `--memory=max`, so it only sees what WSL
has. Create `C:\Users\<you>\.wslconfig`:

```ini
[wsl2]
memory=14GB      # leave about 2 GB for Windows
processors=8     # or the number of cores you have
swap=8GB
```

Then apply it in PowerShell:

```powershell
wsl --shutdown
```

## Inside Ubuntu (WSL)

Run every step from here on in the Ubuntu terminal.

### 4. Turn on systemd

Docker and the setup steps use `systemctl`. Check that systemd is running:

```bash
ps -p 1 -o comm=     # must print "systemd"
```

If it does not, add this to `/etc/wsl.conf`, then run `wsl --shutdown` in PowerShell and reopen Ubuntu:

```ini
[boot]
systemd=true
```

### 5. Check the GPU

```bash
nvidia-smi           # must show your GPU and driver 580 or newer
```

If the command is missing or shows no GPU, fix step 1 before going on.

### 6. Docker Engine

Install Docker Engine **inside Ubuntu**, not Docker Desktop. The scripts check for the NVIDIA Container Toolkit
(`nvidia-ctk`) and the `nvidia` Docker runtime, which Docker Desktop does not provide in the WSL distribution, so the
scripts would refuse to start.

Follow [Install Docker Engine on Ubuntu](https://docs.docker.com/engine/install/ubuntu/) (it includes the Compose and
Buildx plugins), then let your user run `docker` without `sudo`:

```bash
sudo usermod -aG docker "$USER"
newgrp docker
```

If Docker Desktop is installed, turn off its WSL integration for this Ubuntu distribution
(Settings → Resources → WSL integration), so the two do not fight over `docker`.

### 7. NVIDIA Container Toolkit

Follow the [NVIDIA Container Toolkit install guide](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html)
(the apt steps for Ubuntu), then register it with Docker:

```bash
sudo nvidia-ctk runtime configure --runtime=docker
sudo systemctl restart docker
```

### 8. Helm 4

Install Helm **version 4** with the [Helm install guide](https://helm.sh/docs/intro/install/). `start.sh` installs
Helm 3 only when Helm is missing, and the setup scripts need Helm 4.

### 9. git and curl

```bash
sudo apt update && sudo apt install -y git curl
```

`kubectl` and `minikube` are downloaded by `start.sh` into `~/.local/bin` if they are missing.

### 10. Clone the repository inside WSL

Clone into your Linux home directory, not under `/mnt/c/...`. The Windows drive is much slower from WSL and breaks
file permissions the scripts rely on.

```bash
cd ~
git clone <repository-url>
```

## Check your machine

```bash
nvidia-smi                          # driver 580 or newer
docker compose version
docker info | grep -i runtimes      # must list "nvidia"
docker run --rm --gpus all ubuntu nvidia-smi   # GPU visible inside a container
helm version --short                # v4.x
```

When all of these work, continue with [Start the stack](README.md#start-the-stack) in the README.

## Known limits

- Minikube with `--gpus` is less tested on WSL2 than on bare Linux. If the GPU operator does not see the GPU, the
  vLLM containers started with `vllm/start-*.sh` still work, because they use Docker directly.
- Web pages served from WSL (Streamlit, Grafana, Jenkins) are reachable from Windows at `http://localhost:<port>`.
