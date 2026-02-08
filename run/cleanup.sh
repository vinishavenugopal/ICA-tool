#!/usr/bin/env bash
# Cleanup
# Usage:
#   ./cleanup.sh            # run-only cleanup (default)
#   ./cleanup.sh fresh      # full reset (includes docker bits)
#   ./cleanup.sh -h|--help  # help

set -euo pipefail

usage() {
  sed -n '2,6p' "$0"
  exit 0
}

# Remove contents but keep directory.
empty_dir() {
  local d="$1"
  if [[ -d "$d" ]]; then
    find "$d" -mindepth 1 -maxdepth 1 -exec rm -rf {} +
  fi
}

FRESH=0
if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  usage
elif [[ "${1:-}" == "fresh" || "${1:-}" == "--fresh" ]]; then
  FRESH=1
elif [[ $# -gt 0 ]]; then
  echo "Unknown option: $1" >&2
  usage
fi

# --- Run-only cleanup (default) ---
# Keep dirs; just clear run artifacts and drop config.yaml
empty_dir "Results"
empty_dir "Synced_data"
rm -rf "thresholds/__pycache__"
rm -rf "utils/__pycache__"


if [[ "$FRESH" -eq 1 ]]; then
  # --- Full restart, requires rerunning setup.sh ---
  rm -rf "credentials" "Results" "Synced_data" #"monitor"
  rm -f "config.yaml" "config_bssh_to_ica.yaml" 
  cp config_backends/orchestration.yaml orchestration.yaml
  cp config_backends/config_run.yaml config.yaml
  cp config_backends/config_bssh_to_ica.yaml config_bssh_to_ica.yaml
  echo "Cleanup complete. Fresh mode."

fi


