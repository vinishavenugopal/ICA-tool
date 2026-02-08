#!/bin/bash
# Quick install of Docker, ICA CLI, Homebrew / Chocolatey, and build the docker image.

set -euo pipefail

OS=$(uname -s)
need_cmd() { command -v "$1" >/dev/null 2>&1; }
die() { echo "ERROR: $*" >&2; exit 1; }

install_mac() {
  
  # Homebrew
  if ! need_cmd brew; then
    echo "Installing Homebrew…"
    /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
    eval "$(/opt/homebrew/bin/brew shellenv 2>/dev/null || true)"
    eval "$(/usr/local/bin/brew shellenv 2>/dev/null || true)"
  fi

  # Core tools
  for tool in git unzip curl yq jq; do
    if ! need_cmd "$tool"; then
      echo "Installing $tool…"
      brew install "$tool"
    fi
  done

  # Docker (provides `docker` + `docker compose`)
  if ! need_cmd docker; then
    echo "Installing Docker Desktop…"
    brew install --cask docker
    echo "Start Docker.app once to finish setup."
  fi
}

install_linux() {
  # Debian/Ubuntu example; adapt if needed
  if need_cmd apt-get; then
    apt-get update
    apt-get install -y git unzip curl jq yq wget ca-certificates

    # Docker Engine + compose plugin (preferred)
    if ! need_cmd docker; then
      echo "Installing Docker Engine…"
      curl -fsSL https://get.docker.com | sh
      usermod -aG docker "$USER" || true
      echo "➡️  Log out/in so your user can run docker without sudo."
    fi
  else
    die "Uh oh Linux user ... no apt-get )."
  fi
}

install_windows() {
  echo "Windows detected. This tool requires Docker Desktop and WSL2."
  echo ""
  echo "Setup steps for Windows:"
  echo "1. Install Docker Desktop from: https://www.docker.com/products/docker-desktop/"
  echo "2. Install WSL2 with Ubuntu: wsl --install -d Ubuntu"
  echo "3. Enable WSL2 integration in Docker Desktop settings"
  echo "4. Run this setup script from within WSL2 Ubuntu terminal"
  echo ""
  echo "For detailed instructions, see the Windows Setup section in README.md"
  echo ""
  echo "If you're already running this in WSL2, please ensure:"
  echo "- Docker Desktop is running"
  echo "- WSL2 integration is enabled for your distribution"
  exit 1
}

case "$OS" in
  Darwin) echo "Detected macOS"; install_mac ;;
  Linux)  echo "Detected Linux"; install_linux ;;
  MINGW*|MSYS*|CYGWIN*) install_windows ;;
  *) die "Unsupported OS: $OS" ;;
esac

# Check Docker is running
echo "Checking Docker is running"
for i in {1..30}; do
  if docker info >/dev/null 2>&1; then
    echo "Docker is running."
    break
  fi
  if (( i == 30 )); then
    die "Docker daemon not available. Start Docker (Desktop) and rerun."
  fi
  sleep 2
done

# Make some directories
for d in Synced_data Results credentials; do
  [[ -d $d ]] || { mkdir "$d"; echo "Created $d/"; }
done


# Build the image
# echo "Building Docker image…"
# docker compose build --pull --no-cache

if [[ "${USE_PROD:-0}" == "1" ]]; then
  echo "Pulling Docker Hub image (prod)…"
  docker compose -f docker-compose.prod.yaml pull
  echo "(prod) Image pulled. To start later:"
  echo "  docker compose -f docker-compose.prod.yaml run --rm multiqc_runner"
else
  echo "Building Docker image locally (dev)…"
  docker compose -f docker-compose.yaml build --pull --no-cache
  echo "(dev) Build complete. To start later:"
  echo "  docker compose run --rm multiqc_runner"
fi






cat <<'MSG'

Docker Image built.

Next steps:
  
  
  If you've only run 1_install.sh. Next: 2_check.sh & config_backends.sh. THEN

        docker compose run --rm multiqc_runner

  If you're running setup.sh (which calls 1_install.sh, 2_check.sh, and config_backends.sh) THEN 
  
  interactively run bash in the container then python run.py:
       docker compose run --rm multiqc_runner bash
       python run.py

MSG