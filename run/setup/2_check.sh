#!/usr/bin/env bash
# check dependencies (host-level + in-container)

set -euo pipefail

missing=0

ok()   { printf " %s\n" "$*\n"; }
warn() { printf "  %s\n" "$*\n"; }
err()  { printf " %s\n" "$*\n"; missing=$((missing+1)); }
have() { command -v "$1" >/dev/null 2>&1; }

echo "*+*+*+*+*+*+*+*+*+*+**+*+*+*+*+*+*+*+*+*+*+*+*+*+**+*+*+*+*+*+*+*+*+*"
echo "*+*+*+*+*+*+*+*+*+*+* Checking host dependencies *+*+*+*+*+*+*+*+*+*+*"
echo "*+*+*+*+*+*+*+*+*+*+**+*+*+*+*+*+*+*+*+*+*+*+*+*+**+*+*+*+*+*+*+*+*+*"


# --- Docker CLI (mandatory) ---
if have docker; then
  ok "Docker CLI: $(docker --version | head -n1)"
else
  err "Docker CLI not found."
fi

# --- Docker Compose (v2 OR v1 ok) ---
if docker compose version >/dev/null 2>&1; then
  ok "Docker Compose v2: $(docker compose version | head -n1)"
elif have docker-compose; then
  ok "Docker Compose v1: $(docker-compose version | head -n1)"
else
  err "Docker Compose not found (neither v2 plugin nor v1 binary)."
fi

# --- Docker daemon running? (mandatory) ---
if have docker; then
  if docker info >/dev/null 2>&1; then
    ok "Docker daemon is running."
  else
    err "Docker daemon is NOT running."
  fi
fi

# --- Optional host tools
#have rclone && ok "rclone found." || warn "rclone not found (optional)."
#have aws    && ok "AWS CLI found." || warn "AWS CLI not found (optional)."
#have yq     && ok "yq found."      || warn "yq not found (optional)."
#have bs     && ok "BaseSpace CLI (bs) found." || warn "BaseSpace CLI (bs) not found (optional)."

echo "*+*+*+*+*+*+*+*+*+*+**+*+*+*+*+*+*+*+*+*+*+*+*+*+**+*+*+*+*+*+*+*+*+*"
if [ "$missing" -gt 0 ]; then
  echo "Some required host items are missing (count: $missing). Fix those and rerun."
  exit 1
else
  echo "All mandatory host dependencies are satisfied."
fi
echo "*+*+*+*+*+*+*+*+*+*+**+**+*+*+*+*+*+*+*+*+*+**+*+*++*+*+*+*+*+*+*+*+*"
echo "*+*+*+*+*+*+*+*+*+*+* In-container quick checks *+*+*+*+*+*+*+*+*+*+*"
echo "*+*+*+*+*+*+*+*+*+*+**+*+*+*+*+*+*+*+*+*+*+*+*+*+**+*+*+*+*+*+*+*+*+*"

docker compose run --rm multiqc_runner bash -lc '
  set -e
  echo "User: $(whoami)  WD: $(pwd)"
  printf "PATH: %s\n" "$PATH"
  
  # ICA CLI
  if command -v icav2 >/dev/null 2>&1; then
    icav2 --version || true
  else
    echo "icav2 not found in image (expected at /usr/local/bin/icav2)"; exit 1
  fi
  
  # Node.js and npm
  if command -v node >/dev/null 2>&1; then
    echo "Node.js: $(node --version)"
  else
    echo "Node.js not found in image"; exit 1
  fi
  
  if command -v npm >/dev/null 2>&1; then
    echo "npm: $(npm --version)"
  else
    echo "npm not found in image"; exit 1
  fi
  
  # Python and core Python packages
  python - <<PY
import sys
import jinja2, pandas, yaml, openpyxl, numpy, watchdog
try:
    from interop import py_interop_run_metrics
    interop_available = True
except ImportError:
    interop_available = False


def pkg_version_or_reason(dist_name, module_name=None):
    # Try importlib.metadata first (works even if module lacks __version__)
    try:
        import importlib.metadata as md
        return md.version(dist_name)
    except Exception:
        pass
    # Fallback to module attribute if available
    try:
        mod = __import__(module_name or dist_name)
        v = getattr(mod, "__version__", None)
        if v:
            return v
        return "unknown (no __version__ on module)"
    except Exception as e:
        return f"error importing module: {e}"



print("Python:", sys.version.split()[0])
print("jinja2:", pkg_version_or_reason("Jinja2", "jinja2"))
print("pandas:", pkg_version_or_reason("pandas"))
print("yaml:",   pkg_version_or_reason("PyYAML", "yaml"))
print("openpyxl:", pkg_version_or_reason("openpyxl"))
print("numpy:", pkg_version_or_reason("numpy"))
print("watchdog:", pkg_version_or_reason("watchdog"))

# Optional: show where watchdog is coming from to catch shadowing
try:
    import watchdog
    print("watchdog module path:", getattr(watchdog, "__file__", "(built-in/namespace)"))
except Exception:
    pass


if interop_available:
    print("interop: installed")
else:
    print("WARNING: interop not found (required for InterOp QC metrics)")
    sys.exit(1)
PY
  
  # Mounted dirs
  ls -ld /app/run/Synced_data /app/run/Results /app/run/credentials /app/run/orchestration.yaml /app/run/config.yaml /app/run/config_bssh_to_ica.yaml || true
  # Write test to Results (should succeed)
  echo "write test" > /app/run/Results/_write_test && rm /app/run/Results/_write_test
  echo "In-container checks OK."
'
