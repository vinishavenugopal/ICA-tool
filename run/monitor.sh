#!/usr/bin/env bash
set -euo pipefail

# --- Layout ---
# run/
#   monitor.sh              # this script
#   monitor/                # outputs go here
#   config_bssh_to_ica.yaml # Needs this to know where to look for new data

# - If latest ID not recorded as launched, run multiqc_runner and record the launch


# ---- Paths
RUN_DIR=$PWD
MONITOR_DIR="${RUN_DIR}/monitor"
CONFIG_BSSH_TO_ICA="${RUN_DIR}/config_bssh_to_ica.yaml"

LOG_FILE="${MONITOR_DIR}/monitor_wgs.log"
LAUNCHED_IDS_FILE="${MONITOR_DIR}/launched_ids.txt"
JSON_SNAPSHOT="${MONITOR_DIR}/latest_icav2.json"

# ---- Settings
POLL_SECONDS="${POLL_SECONDS:-3600}"  # default: 1 hour
MAX_ITEMS=1

# ---- Setup
mkdir -p "$MONITOR_DIR"
touch "$LOG_FILE" "$LAUNCHED_IDS_FILE"

ts(){ date +"%Y-%m-%d %H:%M:%S%z"; }
log(){ echo "[$(ts)] $*" | tee -a "$LOG_FILE"; }


yaml_get_in_section() {
  local section="$1" key="$2" file="$3"
  awk -v s="$section" -v k="$key" '
    BEGIN { insec=0 }
    # Enter section when we hit "section:"
    $0 ~ "^[[:space:]]*" s "[[:space:]]*:" { insec=1; next }
    # Leave section when a new top-level key starts (no leading space)
    insec && $0 ~ "^[^[:space:]]"         { insec=0 }
    # While in section, look for "  key: value" with any indentation >0
    insec && $0 ~ "^[[:space:]]+" k "[[:space:]]*:" {
      # strip "....key:" and leading/trailing spaces/quotes on value
      sub(/^[[:space:]]*[^:]+:[[:space:]]*/, "")
      gsub(/^[[:space:]]+|[[:space:]]+$/, "")
      gsub(/^"|"$/, "")
      gsub(/^'\''|'\''$/, "")
      print; exit
    }
  ' "$file" 2>/dev/null || true
}

require_cfg() {
  [[ -f "$CONFIG_BSSH_TO_ICA" ]] || { echo "ERROR: Missing $CONFIG_BSSH_TO_ICA" >&2; exit 1; }

  local pid pfname
  pid="$(yaml_get_in_section config_bssh_to_ica bssh_project_id "$CONFIG_BSSH_TO_ICA")"
  pfname="$(yaml_get_in_section config_bssh_to_ica bssh_parent_dir_name "$CONFIG_BSSH_TO_ICA")"

  if [[ -z "${pid:-}" || "$pid" == "POPULATED_LATER" ]]; then
    echo "ERROR: bssh_project_id is required and cannot be 'POPULATED_LATER'." >&2
    exit 1
  fi
  if [[ -z "${pfname:-}" || "$pfname" == "POPULATED_LATER" ]]; then
    echo "ERROR: bssh_parent_dir_name is required and cannot be 'POPULATED_LATER'." >&2
    exit 1
  fi

  # Output as pid|parent; caller splits with IFS='|'
  echo "$pid|$pfname"
}


fetch_latest_triplet() {
  local project_id="$1" parent_dir_id="$2"
  local -a cmd=(icav2 projectdata list
    --project-id "$project_id"
    --data-type FOLDER
    --parent-folder "$parent_dir_id"
    --sort-by "timeModified Desc"
    --file-name WGS_
    --match-mode FUZZY
    --max-items "$MAX_ITEMS"
    --output-format json
  )


  set +e
  local out; out="$("${cmd[@]}" 2>&1)"
  local st=$?
  set -e
  printf "%s\n" "$out" > "$JSON_SNAPSHOT"
  if [[ $st -ne 0 ]]; then
    echo "|||" # id|name|timeModified (empty indicates failure/no items)
    return $st
  fi

  python3 - <<'PY' "$JSON_SNAPSHOT" || true
import sys, json
p=sys.argv[1]
try:
    data=json.loads(open(p).read())
    items=data.get("items", [])
    if not items: print("|||"); raise SystemExit
    it=items[0]; det=it.get("details", {}) or {}
    _id=it.get("id","") or ""; name=det.get("name","") or ""
    tm=det.get("timeModified","") or det.get("timeCreated","") or ""
    print(f"{_id}|{name}|{tm}")
except Exception:
    print("|||")
PY
}

already_launched() {
  local id="$1"
  grep -Fxq "$id" "$LAUNCHED_IDS_FILE"
}

record_launch() {
  local id="$1" name="$2"
  echo "$id" >> "$LAUNCHED_IDS_FILE"
  log "monitor.sh: Recorded launch: $name ($id)"
}

run_once() {
  IFS='|' read -r PROJECT_ID PARENT_DIR_ID < <(require_cfg)

  triplet="$(fetch_latest_triplet "$PROJECT_ID" "$PARENT_DIR_ID" || true)"
  LATEST_ID="$(echo "$triplet" | cut -d'|' -f1)"
  LATEST_NAME="$(echo "$triplet" | cut -d'|' -f2)"

  if [[ -z "$LATEST_ID" || -z "$LATEST_NAME" ]]; then
    log "monitor.sh: No WGS folders found (or icav2 error)."
    return 0
  fi

  # Skip ws_WGS*
  if [[ "$LATEST_NAME" == ws_WGS* ]]; then
    log "monitor.sh: Skipping excluded folder: $LATEST_NAME"
    return 0
  fi

  if already_launched "$LATEST_ID"; then
    log "monitor.sh: Latest already launched: $LATEST_NAME ($LATEST_ID)."
    return 0
  fi

  # New folder that hasn't been launched yet → start the job
  log "monitor.sh: Launching multiqc_runner for: $LATEST_NAME ($LATEST_ID)"
  set +e
  
  docker compose run --rm multiqc_runner
  
  status=$?
  set -e
  if [[ $status -eq 0 ]]; then
    record_launch "$LATEST_ID" "$LATEST_NAME"
  else
    log "monitor.sh: multiqc_runner exited with status $status (will try again later; not recording launch)."
  fi
}

log "monitor.sh: Starting simple continuous monitor (poll every ${POLL_SECONDS}s). Press Ctrl+C to stop."
trap 'log "Stopping."; exit 0' INT TERM

while true; do
  run_once
  # Immediately look again (your step 2), then sleep between cycles
  run_once
  sleep "$POLL_SECONDS"
done
