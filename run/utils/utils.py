import json
import re
import shlex
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
import yaml

from utils.ica import ica, ica_norm

def load_config(path):
    with open(path) as f:
        return yaml.safe_load(f)

def save_config(config, path):
    with open(path, 'w') as f:
        yaml.dump(config, f)

def fastq_regex_for(base: str) -> re.Pattern:
    # ^{base}_S<digits>_L<3 digits>_R1|R2_<3 digits>.fastq.gz$
    return re.compile(rf"^{re.escape(base)}_S\d+_L\d{{3}}_R[12]_\d{{3}}\.fastq\.gz$")

def _ask_required(prompt: str, default: Optional[str] = None) -> str:
    while True:
        msg = f"{prompt}{' ['+default+']' if default else ''}: "
        ans = input(msg).strip()
        if ans:
            return ans
        if default:
            return default
        print("  (required)")


def _param_value_to_cli(v: Any) -> str:
    """Format the value part for --parameters key:value (no shell quotes)."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (list, tuple)):
        # Space-separated list → will be printed as key:'v1 v2' in printer.
        return " ".join(map(str, v))
    return str(v)


def _print_icav2_multiline(cmd: List[str], print_output: bool = True) -> str:
    """
    Pretty-print the icav2 command. For --parameters, if the value has spaces,
    print as: --parameters key:'value with spaces'
    (runtime cmd remains unquoted; quoting is only for human copy/paste).
    """
    lines = ["# ICA Nextflow launch command"]

    # Header (everything before first flag)
    first_flag = next((i for i, t in enumerate(cmd) if t.startswith("-")), len(cmd))
    if first_flag == len(cmd):
        # No flags — just quote whole command safely
        text = " ".join(shlex.quote(x) for x in cmd)
        lines.append(text)
        out = "\n".join(lines)
        if print_output:
            print(out)
        return out

    lines.append(" ".join(shlex.quote(x) for x in cmd[:first_flag]) + " \\")
    i = first_flag
    while i < len(cmd):
        flag = cmd[i]
        if flag in ("--parameters", "--input") and i + 1 < len(cmd):
            kv = cmd[i + 1]
            # Split once on first colon to get key/value
            if ":" in kv:
                k, v = kv.split(":", 1)
            else:
                k, v = kv, ""

            if flag == "--parameters" and any(c.isspace() for c in v):
                # Preferred style: key:'value with spaces'
                vq = "'" + v.replace("'", "'\"'\"'") + "'"  # escape single quotes safely
                line = f"  {flag} {k}:{vq}"
            else:
                # No special quoting needed
                shown = f"{k}:{v}" if v != "" else k
                line = f"  {flag} {shown}"
            i += 2
        else:
            line = "  " + shlex.quote(flag)
            i += 1

        if i < len(cmd):
            line += " \\"
        lines.append(line)

    text = "\n".join(lines)
    if print_output:
        print(text)
    return text

def build_icav2_command_from_template(
    cfg: Dict[str, Any],
    orchestration_cfg: Dict[str, Any],
    template_path: str,
    all_ids_csv: str,
    *,
    config_path: Optional[str] = None,
) -> List[str]:
    """
    Build a single icav2 command
    """

    run_directory_pre = cfg["cloud"]["run_directory_pre"]
    cfg["cloud"]["user_reference"] = Path(run_directory_pre.rstrip("/")).name

    # Check orchestration preferences
    auto_dragen_size = orchestration_cfg["orchestration"]["auto_dragen_size"]

    while True:
        OPTIONS = ("Small", "Medium", "Large", "XLarge", "2XLarge", "3XLarge")
        PROMPT  = f"Enter --storage-size (ex. {'/'.join(OPTIONS)})"

        if auto_dragen_size:
            storagesize_input = orchestration_cfg["orchestration"]["dragen_size"]
        else: 
            storagesize_input = _ask_required(PROMPT)

        for opt in OPTIONS:
            if storagesize_input.lower() == opt.lower(): # tolerate case differences
                storagesize = opt
                break
        else:
            print(f"Invalid storage size entry. Please enter one of: {', '.join(OPTIONS)}.")
            auto_dragen_size = None # If the orchestration config has a bad value, force the user to enter something here.
            continue
        break

    cfg["cloud"]["storage_size"] = storagesize

    cmd: List[str] = [
        "icav2", "projectpipelines", "start", "nextflow", cfg["cloud"]["selected_pipeline_id"],
        "--user-reference",         cfg["cloud"]["user_reference"],
        "--storage-size",           cfg["cloud"]["storage_size"],
        "--project-id",             cfg["config_bssh_to_ica"]["project_id"],
        "--output-parent-folder",   cfg["config_bssh_to_ica"]["parent_dir_id"],
        "--input", f"fastqs:{all_ids_csv}",
    ]

    # Load template
    tpl_text = Path(template_path).read_text()
    data = yaml.safe_load(tpl_text)
    bp = data.get("pipeline_blueprints")[0]

    # Inputs
    for k, v in dict(bp.get("inputs") or {}).items():
        if v in (None, ""):
            continue
        if isinstance(v, (list, tuple)):
            v = ",".join(map(str, v))
        cmd += ["--input", f"{k}:{v}"]

    # Parameters — build argv without quotes; printing handles shell quoting
    for k, v in dict(bp.get("parameters") or {}).items():
        if v in (None, ""):
            continue
        pv = _param_value_to_cli(v)
        cmd += ["--parameters", f"{k}:{pv}"]

    # Pretty print for copy/paste (preferred quoting style applied here)
    _print_icav2_multiline(cmd)
    return cmd, cfg

def parse_run_id(stdout_text: str) -> str | None:
    """
    From icav2 runmetrics stdout, extract the value in the 'id' row.
    Returns the ID string or None if not found.
    """
    for line in stdout_text.splitlines():
        # split only on first whitespace, keep the rest as value
        parts = line.strip().split(None, 1)
        if len(parts) == 2:
            key, value = parts
            if key == "id":
                return value
    return None


def watch_analysis(run_id: str, interval_sec: int = 30, max_minutes: int | None = None):
    """
    Poll every `interval_sec` seconds, printing userReference, status, pipeline.code, startDate.
    Stops when status != IN_PROGRESS or max_minutes is reached.
    """
    start = time.time()
    try:
        while True:
            info = ica(["projectanalyses", "get", run_id, "--output-format", "json"])
            info = json.loads(info)
            user_ref = info.get("userReference") 
            status   = info.get("status")
            start_dt = info.get("startDate")
            pipeline_code = info.get("pipeline").get("code")
            run_id = info.get("id")
            print(f"\n\nAnalysis ID: {run_id}\nUser Reference: {user_ref}\nStatus: {status}\nPipeline: {pipeline_code}  \nStarted: {start_dt}\nCurrent Time: {datetime.now()}\n\n")
            # https://help.ica.illumina.com/project/p-flow/f-analyses
            if status not in {"REQUESTED", "QUEUED", "INITIALIZING","PREPARING_INPUTS", "IN_PROGRESS", "GENERATING_OUTPUTS", "ABORTING"}:
                print("Run finished with status:", status)
                break
            if max_minutes is not None and (time.time() - start) > max_minutes * 60:
                print(f"→ Gave up after {max_minutes} minutes; last status: {status}")
                break
            time.sleep(interval_sec)
    except KeyboardInterrupt:
        print("\nStopped by user.")