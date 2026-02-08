#!/usr/bin/env bash
set -euo pipefail

# Paths
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
TEMPLATE_YAML="${REPO_ROOT}/config_backends/orchestration.yaml"   # read-only defaults
OUTPUT_YAML="${REPO_ROOT}/orchestration.yaml"                     # edited in place

SECTION="orchestration"

# Allow optional custom output path: ./setup/orchestration.sh /path/to/orchestration.yaml
if [[ $# -ge 1 ]]; then
  OUTPUT_YAML="$1"
fi

# --- helpers ---------------------------------------------------------------

yaml_get_in_section() {
  local section="$1" key="$2" file="$3"
  awk -v s="$section" -v k="$key" '
    BEGIN{insec=0}
    $0 ~ "^[[:space:]]*" s "[[:space:]]*:" {insec=1; next}
    insec && $0 ~ "^[^[:space:]]"         {insec=0}
    insec && $0 ~ "^[[:space:]]*"k"[[:space:]]*:" {
      val=$0
      sub(/^[[:space:]]*[^:]+:[[:space:]]*/, "", val)
      gsub(/^[[:space:]]+|[[:space:]]+$/, "", val)
      gsub(/^"|"$/, "", val)
      gsub(/^'\''|'\''$/, "", val)
      print val; exit
    }
  ' "$file" 2>/dev/null || true
}

yaml_set_in_section() {
  local section="$1" key="$2" value="$3" file="$4"
  local tmp; tmp="$(mktemp)"
  awk -v s="$section" -v k="$key" -v v="$value" '
    BEGIN{insec=0;done=0}
    $0 ~ "^[[:space:]]*" s "[[:space:]]*:" {insec=1; print; next}
    insec && $0 ~ "^[^[:space:]]" {insec=0}
    insec && $0 ~ "^[[:space:]]*"k"[[:space:]]*:" {
      print "  " k "  : " v; done=1; next
    }
    {print}
    END{
      if(insec && !done){
        print "  " k "  : " v
      }
    }
  ' "$file" > "$tmp"
  mv "$tmp" "$file"
}

norm_bool() {
  case "${1:-}" in
    [Tt][Rr][Uu][Ee]|[Yy]|1) echo "True" ;;
    [Ff][Aa][Ll][Ss][Ee]|[Nn]|0) echo "False" ;;
    *) echo "$2" ;;
  esac
}

pick_bool() {
  local prompt="$1" current="$2"
  local def_hint; if [[ "$current" == "True" ]]; then def_hint="Y/n"; else def_hint="y/N"; fi
  read -r -p "$prompt [$def_hint] " ans || true
  if [[ -z "${ans:-}" ]]; then echo "$current"; else norm_bool "$ans" "$current"; fi
}

cap_size() {
  # POSIX-friendly lowercase
  local raw="${1:-}"
  # trim leading/trailing spaces
  raw="${raw#"${raw%%[![:space:]]*}"}"
  raw="${raw%"${raw##*[![:space:]]}"}"
  # to lowercase
  local lc
  lc="$(printf '%s' "$raw" | tr '[:upper:]' '[:lower:]')"

  case "$lc" in
    small)  echo "Small" ;;
    medium) echo "Medium" ;;
    large)  echo "Large" ;;
    xlarge|xl)   echo "XLarge" ;;
    2xlarge|2xl) echo "2XLarge" ;;
    3xlarge|3xl) echo "3XLarge" ;;
    *) echo "" ;;
  esac
}


# --- guards & prepare output ----------------------------------------------

[[ -f "$TEMPLATE_YAML" ]] || { echo "ERROR: Template not found: $TEMPLATE_YAML"; exit 1; }

# If OUTPUT_YAML doesn’t exist, seed it from the template (so we never edit the template)
if [[ ! -f "$OUTPUT_YAML" ]]; then
  cp -v "$TEMPLATE_YAML" "$OUTPUT_YAML"
fi

# --- read current values (prefer OUTPUT_YAML; fall back to TEMPLATE for missing keys) ---

get_val() {
  # prefer existing value in OUTPUT_YAML; else take from TEMPLATE; else provided default
  local key="$1" def="$2"
  local v
  v="$(yaml_get_in_section "$SECTION" "$key" "$OUTPUT_YAML")"
  if [[ -z "$v" ]]; then
    v="$(yaml_get_in_section "$SECTION" "$key" "$TEMPLATE_YAML")"
  fi
  echo "${v:-$def}"
}

mr_cur="$(   get_val most_recent_run            True  )"
ae2e_cur="$( get_val auto_end_to_end            True  )"
rev_cur="$(  get_val revisit_config_bssh_to_ica False )"
ads_cur="$(  get_val auto_dragen_size           True  )"
size_cur="$( get_val dragen_size                Large )"
blp_cur="$( get_val borderlines_always_pass     False )"


echo ""
echo "Editing $OUTPUT_YAML → [$SECTION]"
echo "Current values (defaults from template if missing):"
printf "  most_recent_run            : %s\n" "$mr_cur"
printf "  auto_end_to_end            : %s\n" "$ae2e_cur"
printf "  revisit_config_bssh_to_ica : %s\n" "$rev_cur"
printf "  auto_dragen_size           : %s\n" "$ads_cur"
printf "  dragen_size                : %s\n" "$size_cur"
printf "  borderlines_always_pass    : %s\n" "$blp_cur"
echo ""

# --- prompts ---------------------------------------------------------------

mr_new="$(  pick_bool "Most recent run?" "$mr_cur")"
ae2e_new="$(pick_bool "Auto end-to-end?" "$ae2e_cur")"
rev_new="$( pick_bool "Revisit config_bssh_to_ica each run?" "$rev_cur")"
ads_new="$( pick_bool "Auto DRAGEN size?" "$ads_cur")"

if [[ "$ads_new" == "True" ]]; then
  echo "Choose DRAGEN size (Small/Medium/Large/XLarge/2XLarge/3XLarge)."
  read -r -p "Size [${size_cur}]: " size_ans || true
  if [[ -z "${size_ans:-}" ]]; then
    size_new="$size_cur"
  else
    size_new="$(cap_size "$size_ans")"
    while [[ -z "$size_new" ]]; do
      echo "Invalid size. Options: Small, Medium, Large, XLarge, 2XLarge, 3XLarge."
      read -r -p "Size [${size_cur}]: " size_ans || true
      [[ -z "${size_ans:-}" ]] && size_new="$size_cur" && break
      size_new="$(cap_size "$size_ans")"
    done
  fi
else
  size_new="$size_cur"
fi

blp_new="$( pick_bool "Borderlines always pass?" "$blp_cur")"

echo ""
echo "New values to write (to $OUTPUT_YAML):"
printf "  most_recent_run            : %s\n" "$mr_new"
printf "  auto_end_to_end            : %s\n" "$ae2e_new"
printf "  revisit_config_bssh_to_ica : %s\n" "$rev_new"
printf "  auto_dragen_size           : %s\n" "$ads_new"
printf "  dragen_size                : %s\n" "$size_new"
printf "  borderlines_always_pass    : %s\n" "$blp_new"

echo ""

read -r -p "Apply changes? [Y/n] " confirm || true
confirm="${confirm:-Y}"
if [[ ! "$confirm" =~ ^([Yy]|[Yy][Ee][Ss])$ ]]; then
  echo "Aborted. No changes written."
  exit 0
fi

# --- write back to OUTPUT_YAML (template remains untouched) ----------------
yaml_set_in_section "$SECTION" most_recent_run "$mr_new" "$OUTPUT_YAML"
yaml_set_in_section "$SECTION" auto_end_to_end "$ae2e_new" "$OUTPUT_YAML"
yaml_set_in_section "$SECTION" revisit_config_bssh_to_ica "$rev_new" "$OUTPUT_YAML"
yaml_set_in_section "$SECTION" auto_dragen_size "$ads_new" "$OUTPUT_YAML"
yaml_set_in_section "$SECTION" dragen_size "$size_new" "$OUTPUT_YAML"
yaml_set_in_section "$SECTION" borderlines_always_pass "$blp_new" "$OUTPUT_YAML"
yaml_set_in_section "$SECTION" borderlines_always_pass "False" "$OUTPUT_YAML"


echo "Updated $OUTPUT_YAML"
echo "But in case you chose otherwise... borderlines are not being allowed to pass automatically across runs. sorry."
