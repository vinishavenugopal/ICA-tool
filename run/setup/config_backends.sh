#!/bin/bash

# Configure only, no data sync

set -e

ALLOW_CHOICE="no" # Currently only ICA and Emedgene Configuration will occur. This section is here if, in the future, you want to add more backends.
BACKEND="ica"   # Default backend, includes Emedgene config.

if [[ "$ALLOW_CHOICE" == "yes" ]]; then # Remove this condition to allow choice of backend in the future.

  echo "Select your cloud storage backend:"
  echo "1) Illumina ICA"

  read -p "Enter number (1–n): " choice 
  case $choice in
    1)
      BACKEND="ica"
      echo "Illumina ICA selected."
      ;;
    *)
      echo "Invalid choice. Exiting."
      exit 1
      ;;
  esac

fi




if [[ "$BACKEND" == "ica" ]]; then

# -------- Config files ------- #
  # Run-specific config handled in run.py if mode.fresh_config.
  # cp config_backends/config_run.yaml config.yaml
  
  # ICA Credentials config
  HOST_ICA_CFG_DIR="credentials/icav2"
  HOST_ICA_CFG_FILE="$HOST_ICA_CFG_DIR/config.yaml"
  CONTAINER_ICA_CFG_FILE="/app/$HOST_ICA_CFG_FILE"
  mkdir -p "$HOST_ICA_CFG_DIR"

  # Emedgene Config
  HOST_EMEDGENE_CFG_DIR="credentials/emedgene"
  HOST_EMEDGENE_CFG_FILE="$HOST_EMEDGENE_CFG_DIR/config.yaml"
  CONTAINER_EMEDGENE_CFG_FILE="/app/$HOST_EMEDGENE_CFG_FILE"
  mkdir -p "$HOST_EMEDGENE_CFG_DIR"
  TEMPLATE="config_backends/config_emedgene.yaml" 



  # -------- Check for local ICAV2 ------- #
  if [[ -f "$HOST_ICA_CFG_FILE" ]]; then
      echo -n "Reuse existing ICA config at $HOST_ICA_CFG_FILE (y/n) "
      read REUSE

  elif icav2 config get >/dev/null 2>&1; then
      echo -n "Reuse ICA config from host environment (icav2 config get) (y/n) "
      read REUSE
      if [[ "$REUSE" =~ ^[Yy]$ ]]; then
          icav2 config get > "$HOST_ICA_CFG_FILE"
          chmod 600 "$HOST_ICA_CFG_FILE"
          echo "Copied host icav2 config into $HOST_ICA_CFG_FILE"
      fi
  else
      REUSE="n"
  fi



# -------- Configure ICA CLI if needed ------- #
  if [[ "$REUSE" =~ ^[Yy]$ ]]; then
      echo "Using $HOST_ICA_CFG_FILE"
  else
      echo ""
      echo -e "\n\nGet a key: https://help.ica.illumina.com/get-started/gs-getstarted#api-keys"
      echo "  (1) https://platform.login.illumina.com/platform-services-manager > select domain"
      echo "  (2) > Platform Home > Connected User > User > API Keys: https://pch-cgl.login.illumina.com/platform-home/manage-api-keys"
      echo -e "  (3) Generate an API Key > Download / Paste \n\n"

      docker compose run --rm -e ICAV2_CONFIG_FILE="$CONTAINER_ICA_CFG_FILE" \
      multiqc_runner bash -lc '
        set -euo pipefail
        mkdir -p "$(dirname "$ICAV2_CONFIG_FILE")"
        icav2 config set
      '

      echo "Domain + API Key in $HOST_ICA_CFG_FILE"
  fi



# ----- Configure Emedgene ----- # #
  if [[ -f "$HOST_EMEDGENE_CFG_FILE" ]]; then
    read -r -p "Reuse existing Emedgene config at $HOST_EMEDGENE_CFG_FILE (y/n) " REUSE_EMG
  else
    REUSE_EMG="n"
  fi

  if [[ "$REUSE_EMG" =~ ^[Yy]$ ]]; then
    echo "Using $HOST_EMEDGENE_CFG_FILE"
  else
    echo "Configure Emedgene for uploads."
    
    # Use existing or create template for emedgene config
    if [[ -f "$TEMPLATE" ]]; then
      cp "$TEMPLATE" "$HOST_EMEDGENE_CFG_FILE"
    else
      cat > "$HOST_EMEDGENE_CFG_FILE" <<'YAML'
cloud:
  backend: emedgene
  emedgene_email: POPULATED_LATER
  emedgene_host: POPULATED_LATER
  emedgene_password: POPULATED_LATER
  storage_id: POPULATED_LATER
YAML
    fi
      
# Prompt until confirmed
  while true; do
    # Require non-empty entries
    EMG_HOST=""; EMG_EMAIL=""; EMG_PASSWORD=""; EMG_STORAGE=""
    while [[ -z "${EMG_HOST:-}" ]]; do
      read -r -p "Emedgene host (e.g., https://pch-testing.emg.illumina.com): " EMG_HOST
    done
    while [[ -z "${EMG_EMAIL:-}" ]]; do
      read -r -p "Emedgene email: " EMG_EMAIL
    done
    while [[ -z "${EMG_PASSWORD:-}" ]]; do
      read -s -r -p "Emedgene password (hidden): " EMG_PASSWORD; echo
    done
    while [[ -z "${EMG_STORAGE:-}" ]]; do
      read -r -p "Storage ID: " EMG_STORAGE
    done

    # Show summary (mask password)
    MASKED_PW="$(printf '%*s' "${#EMG_PASSWORD}" '' | tr ' ' '*')"
    echo
    echo "Please confirm the following:"
    echo "  Host:        $EMG_HOST"
    echo "  Email:       $EMG_EMAIL"
    echo "  Password:    $MASKED_PW  (length ${#EMG_PASSWORD})"
    echo "  Storage ID:  $EMG_STORAGE"
    read -r -p "Save to $HOST_EMEDGENE_CFG_FILE ? (y/n) " OK
    if [[ "$OK" =~ ^[Yy]$ ]]; then
      break
    else
      echo "Let's try again."
      echo
    fi
  done


  if ! yq --version 2>/dev/null | grep -qi 'github.com/mikefarah/yq'; then
    echo "ERROR: Need mikefarah yq v4+. 
    
    Install with: sudo snap install yq
    
    Then rerun ONLY this script: bash run/setup/config_backends.sh"
    exit 1
  fi

  export EMG_HOST EMG_EMAIL EMG_PASSWORD EMG_STORAGE
  yq eval -i '
    .cloud.emedgene_host     = env(EMG_HOST)     |
    .cloud.emedgene_email    = env(EMG_EMAIL)    |
    .cloud.emedgene_password = env(EMG_PASSWORD) |
    .cloud.storage_id        = env(EMG_STORAGE)
  ' "$HOST_EMEDGENE_CFG_FILE"

  chmod 600 "$HOST_EMEDGENE_CFG_FILE"
  echo "Wrote $HOST_EMEDGENE_CFG_FILE"
fi


else
  echo "Currently, the only acceptable backend is Illumina ICA + Emedgene."
fi
