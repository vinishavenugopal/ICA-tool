#!/usr/bin/env bash
set -euo pipefail

# Compatibility fix if needed
# dos2unix setup.sh setup/1_install.sh setup/2_check.sh setup/config_backends.sh

# Usage:
#   ./setup.sh            # dev (default): build locally
#   ./setup.sh --dev      # explicit dev
#   ./setup.sh --prod     # prod: pull image from Docker Hub
#   USE_PROD=1 ./setup.sh # env override for prod

MODE="${USE_PROD:-0}"   # 0 = dev, 1 = prod
case "${1:-}" in
  --prod) MODE="1" ;;
  --dev|"") : ;;
  *) echo "Unknown option: $1"; echo "Use --dev or --prod (or set USE_PROD=1)."; exit 1 ;;
esac
export USE_PROD="${MODE}"

echo "=== setup: $([[ "${USE_PROD}" == "1" ]] && echo PROD || echo DEV) mode ==="

# 1) Install tools + PREP image (build or pull; no 'up')
./setup/1_install.sh

# 2) Check dependencies
./setup/2_check.sh

# 3) Configure datasource
./setup/config_backends.sh

# 4) Configure orchestration settings
./setup/orchestration.sh
