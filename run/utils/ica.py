#!/usr/bin/env python3
"""
When ICA is the configured backend, run.py uses these functions to configure the run, sync files, and check FASTQ lists for correct pairs.
"""


from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import json
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
import yaml


from utils.runmodemenu import prompt_for_mode, RunPlan, MENU
from utils.bssh_to_ica import find_latest_bssh_data, project_project_link

def ica(cmd: List[str]) -> str:
    """Run icav2"""
    return subprocess.check_output(["icav2"] + cmd, text=True)

def ica_norm(path: str) -> str:
    """Normalize a path to have exactly one leading slash and a trailing slash."""
    p = "/" + path.strip("/")
    return p if p.endswith("/") else p + "/"

def dget(it: Dict, key: str, default=None):
    """Get from details.* first, then top-level."""
    det = it.get("details") or {}
    return det.get(key, it.get(key, default))


def check_run_id(run_id: str, timeout: int = 30) -> bool:
    """
    Validate a run ID using `icav2 projectanalyses get <run_id>`.
    
    A run is considered valid if:
      - The command runs successfully, AND
      - The output contains a 'status' line.
    Invalid if:
      - Output contains '404 Not Found' or 'Could not find'.
    
    Returns True if valid, False otherwise.
    """
    try:
        result = subprocess.run(
            ["icav2", "projectanalyses", "get", run_id],
            text=True,
            capture_output=True,
            timeout=timeout
        )
    except Exception as e:
        raise RuntimeError(f"Failed to execute icav2: {e}")

    out = result.stdout + result.stderr

    if "404 Not Found" in out or "Could not find" in out:
        return False

    if "status" in out:
        return True

    return False

def extract_run_id_xml(xml_path_or_text: str) -> str:
    """
    Return the Run Id (e.g., '250718_A00912_0124_BHY3VLDRX5') from RunInfo XML.
    Accepts either a path to the XML file or the XML content as a string.
    """
    text: str
    p = Path(xml_path_or_text)
    if p.exists():
        text = p.read_text(encoding="utf-8", errors="ignore")
    else:
        text = xml_path_or_text
    # Try XML parse first
    try:
        root = ET.fromstring(text)
        run_elem = root.find(".//Run")
        if run_elem is not None:
            run_id = run_elem.attrib.get("Id")
            if run_id:
                return run_id
    except ET.ParseError:
        pass  # fall back to regex
    # Fallback: tolerant regex (handles attributes in any order/whitespace)
    m = re.search(r'<\s*Run\b[^>]*\bId="([^"]+)"', text)
    if m:
        return m.group(1)
    raise ValueError("Run Id not found in provided RunInfo XML.")

def extract_file_ids(resp: dict, names: set[str] | None = None) -> list[str]:
    """Extract file IDs ("fil." prefix) from JSON output of ICA CLI."""
    out = []
    for it in resp.get("items", []):
        name = (it.get("details") or {}).get("name") or it.get("name")
        fid  = it.get("id") or (it.get("details") or {}).get("id")
        if fid and (names is None or name in names):
            out.append(fid)
    return out

def sync(cfg: Dict, stage: str = "pre") -> Dict:
    """
    stage='pre'  : Demultiplex_Stats.csv + Quality_Metrics.csv
    stage='post' : *_coverage_metrics.csv
    """
    if stage not in {"pre", "post"}:
        raise ValueError("stage must be 'pre' or 'post'")

    # Project context
    proj   = cfg["config_bssh_to_ica"]["project_id"]
    ica(["projects", "enter", proj]) 
    
    # Destination of downloads
    dst = Path(cfg["local"]["local_sync_dir"]) # local_sync_dir
    dst.mkdir(parents=True, exist_ok=True)


    # Retrieval path
    if stage == "pre":
        run_path = cfg["cloud"].get("run_directory_pre")
    else:  # stage == "post"
        rdp = cfg["cloud"].get("run_directory_post")
        if rdp == "POPULATED_LATER":
            sys.exit("Need to figure out where DRAGEN outputs are... run_directory_post is not set")
        run_path = rdp

    if not run_path:
        sys.exit(
            f"Missing cloud run directory for stage='{stage}'. "
            "cloud.run_directory_pre (pre) or cloud.run_directory_post (post) needs to be set, "
            "depending on whether you're pre- or post-alignment & variant calling with DRAGEN."
        )

    run_path = ica_norm(run_path)
    

    if stage == "pre":

        reports = f"{run_path}output/Reports/"

        # Demultiplex_Stats.csv
        files_json_demux = json.loads(
            ica(["projectdata", "list", reports,
                "--data-type", "FILE",
                "--parent-folder",
                "--file-name", "Demultiplex_Stats.csv", 
                "--match-mode", "FUZZY",
                "--output-format", "json"])
        )

        # Quality_Metrics.csv
        files_json_quality = json.loads(
            ica(["projectdata", "list", reports,
                "--data-type", "FILE",
                "--parent-folder",
                "--file-name", "Quality_Metrics.csv", 
                "--output-format", "json"])
        ) 

        # Interop (Pt. 1 of 2): RunInfo.xml json reveals path to bin files
        files_json_interop = json.loads(
            ica(["projectdata", "list", reports,
                "--data-type", "FILE",
                "--parent-folder",
                "--file-name", "RunInfo.xml", 
                "--output-format", "json"])
        )

        # IDs
        wanted = {"Demultiplex_Stats.csv", "Quality_Metrics.csv", "RunInfo.xml"}
        files_json = list(dict.fromkeys(
            extract_file_ids(files_json_demux, wanted) +
            extract_file_ids(files_json_quality, wanted) +
            extract_file_ids(files_json_interop, wanted)
        ))
    
    else:

        #reports = f"{run_path}"

        files_json_cov = json.loads(ica([
            "projectdata", "list",
            "--data-type", "FILE",
            "--file-name", "qc-coverage-region-1_coverage_metrics.csv",
            "--match-mode", "FUZZY",
            "--max-items", "100000",
            "--output-format", "json"
        ]))

        all_items = files_json_cov.get("items", [])
        coverage_items = [
            {
                "id": it.get("id"),
                "name": dget(it, "name"),
                "path": dget(it, "path")
            }
            for it in all_items
            if (dget(it, "path") or "").startswith(run_path)
            and (dget(it, "name") or "").endswith("qc-coverage-region-1_coverage_metrics.csv")
        ]
        #  print(json.dumps(coverage_items, indent = 2))

        coverage_ids = list(dict.fromkeys(it.get("id") for it in coverage_items if it.get("id")))

        files_json = coverage_ids

    if not files_json:
        sys.exit(f"No {stage} QC CSVs found in {run_path}")

    for fid in files_json:
        print(f"Downloading {fid}...")
        ica(["projectdata", "download", fid, str(dst) ])

    print(f"Downloaded {len(files_json)} file(s) into {dst}")
    

    # Interop (Pt. 2 of 2): Get bin files (~/runID/InterOp/ from RunInfo.xml
    if stage == "pre":
        
        # Parse RunInfo.xml to get the run Id
        runinfo_path = dst / "RunInfo.xml"
        rid = extract_run_id_xml(runinfo_path)

        # Find which project contains run ID (rid), owningProjectId, and the bssh.run.id technical tag
        reports = f"{run_path}output/Reports/"
        files_json_interop = json.loads(
            ica(["projectdata", "list", reports,
                "--data-type", "FILE",
                "--parent-folder",
                "--file-name", "RunInfo.xml", 
                "--output-format", "json"])
        )
        if(len(files_json_interop) == 1):
            interop_project = files_json_interop["items"][0]["details"]["owningProjectId"]
            bssh_id = next((t.split(":", 1)[1]
                    for it in files_json_interop.get("items", [])
                    for t in (it.get("details", {}).get("tags", {}).get("technicalTags", []))
                    if t.startswith("bssh.run.id:")), None)

            
            # Enter project context
            ica(["projects", "enter", interop_project])

            # Find bin file dir ()
            interop_parent = f"{rid}_{bssh_id}"
            files_json_interop = json.loads(
                ica(["projectdata", "list",
                    "--data-type", "FOLDER",
                    "--file-name",  interop_parent,
                    "--match-mode", "FUZZY",
                    "--output-format", "json"])
            )
            interop_path = files_json_interop["items"][0]["details"]["path"] + "InterOp/"

             # List ALL files in InterOp and pick *.bin
            interop_listing = json.loads(
                ica(["projectdata", "list", interop_path,
                    "--data-type", "FILE",
                    "--parent-folder",
                    "--output-format", "json"])
            )

            bin_items = [
                it for it in interop_listing.get("items", [])
                if it.get("details", {}).get("name", "").endswith(".bin")
            ]
            file_ids = list({it.get("id") or it.get("data", {}).get("id") for it in bin_items if it})
            file_ids = [fid for fid in file_ids if fid]  # drop Nones

            # Ensure local subdirectory "InterOp" exists inside dst
            dst_interop = Path(dst) / "InterOp"
            dst_interop.mkdir(parents=True, exist_ok=True)

            # Download
            for fid in file_ids:
                print(f"Downloading {fid} -> {dst_interop} ...")
                ica(["projectdata", "download", fid, str(dst_interop)])

            print(f"Downloaded {len(file_ids)} InterOp .bin file(s) into {dst_interop}")


            # Exit project context
            proj   = cfg["config_bssh_to_ica"]["project_id"]
            ica(["projects", "enter", proj]) 
    
    
        else:
            sys.exit("Could not determine owningProjectId from RunInfo.xml, so can't retrieve the InterOp bin files.")
        

    return {"synced_path": str(dst), "downloaded": [f for f in files_json]}


def configure_run(cfg: Dict, stage: str = "pre", mode: RunPlan = None) -> Dict:
    """Interactive configuration for ICA backend.
    Project and parent directory selection is handled by bssh_to_ica.py > configure_projects() in run.py
    """
    
    # Mode
    if not isinstance(mode, RunPlan):
        raise TypeError("configure_run: 'mode' must be a RunPlan with run_qc_pre/run_dragen/run_qc_post/run_emedgene.")

    # FASTQs
    if stage == "pre" and mode.run_qc_pre:
        
        # Find and select latest sequencing run in BSSH context
        fq_inproject, fq_runid, fq_dirname, fq_dirpath, fq_timecreated = find_latest_bssh_data(project_cfg = "config_bssh_to_ica.yaml")
        if fq_inproject and fq_runid and fq_dirname and fq_dirpath and fq_timecreated:
            cfg["cloud"]["run_directory_pre_id"] = fq_runid
            cfg["cloud"]["run_directory_pre"] = ica_norm(fq_dirpath)
        
        else:
            # Manual entry
            # fq_dirpath = input(f"Enter the correct path to FASTQ + associated QC files in Project {cfg['config_bssh_to_ica']['bssh_project_name']}: ").strip()
            # cfg["cloud"]["run_directory_pre"] = ica_norm(fq_dirpath)
            sys.exit("Manual entry for FASTQ directory not fully implemented. Exiting.")

        # Link to ICA-managed project
        link = project_project_link(project_cfg = "config_bssh_to_ica.yaml", fq_runid = fq_runid, fq_dirpath = fq_dirpath)
        if not link:
            sys.exit("Could not link Basespace project data to ICA project and confirm link was successful. Exiting.")


    # Pipelines
    if stage == "pre" and mode.run_dragen:

        no_choice_pipeline = True
        if no_choice_pipeline:
            # print("No choice for you!")
            cfg["cloud"]["selected_pipeline_id"] = "71b23bcf-82fe-4da1-8a5e-614096c4c488".strip() 
            cfg["cloud"]["selected_pipeline_name"] = "DRAGEN_Germline_Whole_Genome_4-3-13".strip() 
        else:
            try:
                pipelines_out = ica(["projectpipelines", "list", "--output-format", "json"])
                pipelines = json.loads(pipelines_out).get("items", [])

                if not pipelines:
                    print("No pipelines returned. Revisit your project context and ICA CLI configuration, which must contain valid entries for server-url and x-api-key. access-token can be empty, colormode can be 'none' and output-format should be left as default, 'table'. Exiting.")
                    sys.exit(1)

                print("\nAvailable pipelines:")
                for i, pipeline in enumerate(pipelines):
                    name = pipeline.get("pipeline").get("name")
                    pipeline_id = pipeline.get("pipeline").get("id")
                    pipeline_code = pipeline.get("pipeline").get("code")
                    print(f"  {i+1}. {pipeline_id} ({pipeline_code})")

                while True:
                    try:
                        choice = input(f"\nSelect pipeline to launch (1-{len(pipelines)}) or enter '0' to input manually. This tool currently supports ID: 71b23bcf-82fe-4da1-8a5e-614096c4c488, Name: DRAGEN_Germline_Whole_Genome_4-3-13: ").strip()
                        

                        if choice == '0':
                            print("This tool currently only supports DRAGEN_Germline_Whole_Genome_4-3-13 "
                                "(ID: 71b23bcf-82fe-4da1-8a5e-614096c4c488). Please enter that exact ID.")
                            cfg["cloud"]["selected_pipeline_id"] = input("Enter pipeline ID manually (ex. 71b23bcf-82fe-4da1-8a5e-614096c4c488): ").strip()
                            cfg["cloud"]["selected_pipeline_name"] = input("Enter pipeline name manually (ex. DRAGEN_Germline_Whole_Genome_4-3-13): ").strip()

                            print(f"Selected: {cfg['cloud']['selected_pipeline_name']}, ID: {cfg['cloud']['selected_pipeline_id']}")

                            # Current version only tolerates DRAGEN_Germline_Whole_Genome_4-3-13
                            manual_pid = cfg["cloud"]["selected_pipeline_id"]
                            if manual_pid == "71b23bcf-82fe-4da1-8a5e-614096c4c488":
                                break
                            else:
                                print(f"This is not an acceptable manual entry. Please try again.")
                                continue
                        else:
                            idx = int(choice) - 1
                            if 0 <= idx < len(pipelines):
                                selected_pipeline = pipelines[idx]
                                cfg["cloud"]["selected_pipeline_name"] = selected_pipeline.get("pipeline").get("code")
                                cfg["cloud"]["selected_pipeline_id"] = selected_pipeline.get("pipeline").get("id")
                                print(f"Selected: {cfg['cloud']['selected_pipeline_name']}, ID: {cfg['cloud']['selected_pipeline_id']}")
                                confirm = input("Is this correct? (y/n): ").strip().lower()
                                if confirm.lower() in ["y", "yes"]:
                                    break
                                elif confirm.lower() in ["n", "no"]:
                                    continue
                                else:
                                    print(f"Invalid input. Please enter 'y' or 'n' if the pipeline you selected is correct. You entered: {confirm}")
                                    continue
                            else:
                                print("Invalid input. Please enter a valid number corresponding to the above list of pipelines.")
                                continue
                    except (ValueError, KeyError):
                        print("Invalid input. Please enter a valid number corresponding to the above list of pipelines.")
                        continue
            
            except Exception as e:
                print(
                    "Unexpected output from ICA. "
                    "Check that the ICA CLI is installed and working in the container "
                    "(try: icav2 --help). "
                    f"Error: {e}"
                )


    # DRAGEN Outputs
    if stage == "post" and mode.run_qc_post:
        if cfg["cloud"]["DRAGEN_run_id"]:
            run_id = cfg["cloud"]["DRAGEN_run_id"]
            print(f"Your DRAGEN run ID is: {run_id}")
            
            # Get folder ID from run ID
            folder_id = ica(["projectanalyses", "output", run_id, "--output-format", "table"])
            folder_id = re.sub(r"\x1b\[[0-9;]*m", "", folder_id)
                            
            lines = [l for l in folder_id.splitlines() if l.startswith("Output")]
            if not lines:
                print("Couldn’t retrieve DRAGEN output folder from the run ID. Verify the run ID.")
                sys.exit(1)

            folder_id = lines[0].split("\t")[-2]
            cfg["cloud"]["run_fol_id"] = folder_id.strip()

            # Get folder path (details.path) from folder ID
            folder_path = ica(["projectdata", "get", cfg["cloud"]["run_fol_id"], "--output-format", "json"])
            folder_path = json.loads(folder_path).get("details").get("path")
            cfg["cloud"]["run_directory_post"] = folder_path.strip()
            print(f"Folder path: {cfg['cloud']['run_directory_post']}\nFolder ID: {cfg['cloud']['run_fol_id']}")

        else:
            print("Need to figure out where your DRAGEN outputs are...")
            try:
                # Get a list of runs
                recent_runs = ica(["projectanalyses", "list", "--output-format", "json", "--sort-by", "startDate"])
                recent_runs = json.loads(recent_runs).get("items", [])

                if not recent_runs:
                    print("No recent runs returned. Revisit your project context and ICA CLI configuration, which must contain valid entries for server-url and x-api-key. access-token can be empty, colormode can be 'none' and output-format should be left as default, 'table'. Exiting.")
                    sys.exit(1)

                print(f"\nLatest 10 runs (ID: User Reference):")
                for i, run in enumerate(recent_runs[-10:]):
                    print(f"  {i+1}. {run['id']}: {run['reference']} ")
            
                while True:
                    try:
                        # Choose among runs or manual entry
                        choice = input(f"\nSelect a DRAGEN run by number. If you don't see your run, enter '0'. You'll be prompted to manually enter an ID: ").strip()

                        if choice == '0':
                            manual_runid = input("Enter ICA DRAGEN Run ID manually: ").strip()
                            print(f"You entered: {manual_runid}")

                            # Check ID validity
                            if check_run_id(manual_runid):
                                print(f"Run ID {manual_runid} appears to be valid.")
                                cfg["cloud"]["DRAGEN_run_id"] = manual_runid
                                run_id = cfg["cloud"]["DRAGEN_run_id"]
                                break

                            else:
                                print(f"Run ID {manual_runid} does not appear to be valid. Please try again.")
                                continue
                        
                        else:
                            idx = int(choice) - 1
                            if 0 <= idx < len(recent_runs[-10:]):
                                selected_run = recent_runs[-10:][idx]
                                cfg["cloud"]["DRAGEN_run_id"] = selected_run.get("id")
                                run_id = cfg["cloud"]["DRAGEN_run_id"]

                                cfg["cloud"]["selected_run_reference"] = selected_run.get("reference")
                                print(f"Selected: {cfg['cloud']['selected_run_reference']}, ID: {cfg['cloud']['DRAGEN_run_id']}")
                                break
                            else:
                                print("Invalid selection. Please try again.")
                                continue
                    
                    except ValueError:
                        print("Invalid input. Please enter a number from the list or '0'.")
                        continue
                        
                # By here, run_id known!           
                # Get folder ID from run ID
                folder_id = ica(["projectanalyses", "output", run_id, "--output-format", "table"])
                folder_id = re.sub(r"\x1b\[[0-9;]*m", "", folder_id)
                                
                lines = [l for l in folder_id.splitlines() if l.startswith("Output")]
                if not lines:
                    print("Couldn’t retrieve DRAGEN output folder from the run ID. Verify the run ID.")
                    sys.exit(1)

                folder_id = lines[0].split("\t")[-2]
                cfg["cloud"]["run_fol_id"] = folder_id.strip()

                # Get folder path (details.path) from folder ID
                folder_path = ica(["projectdata", "get", cfg["cloud"]["run_fol_id"], "--output-format", "json"])
                folder_path = json.loads(folder_path).get("details").get("path")
                cfg["cloud"]["run_directory_post"] = folder_path.strip()
                print(f"Folder path: {cfg['cloud']['run_directory_post']}\nFolder ID: {cfg['cloud']['run_fol_id']}")

            except KeyError:
                print(
                    "Unexpected output from ICA. "
                    "Check that the ICA CLI is installed and working in the container "
                    "(try: icav2 --help)."
                )
                sys.exit(1)
                
            
    # Emedgene configuration
    if stage == "post" and mode.run_emedgene:
        pass  # No ICA-specific config needed here. Emedgene config handled elsewhere.

       

    return cfg

def group_fastqs_by_sample_with_pairs(
    fastqs_run: List[Dict[str, str]],
    strict: bool = False, 
    FQ_RE: Optional[re.Pattern] = None
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """
    Group FASTQs by sample and verify proper R1/R2 pairing per lane.

    Args:
      fastqs_run: list of dicts with keys: name (filename), id (ICA data id), file (path)
      strict: if True, raise ValueError on any issue; otherwise collect issues and continue

    Returns:
      samples: [
        {
          "sample_id": str,
          "fastq_ids": [id, id, ...],              # R1/R2 interleaved by lane order
          "fastq_pairs": [                        # explicit pairs per lane
            {
              "lane": "L001",
              "r1_id": str, "r2_id": str,
              "r1_name": str, "r2_name": str
            },
            ...
          ],
        },
        ...
      ]
      issues: [str, ...]  # human-readable warnings/errors
    """
    # Bucket by (sample -> lane -> read -> list of entries (to detect duplicates))
    buckets: Dict[str, Dict[str, Dict[str, List[Dict[str, str]]]]] = defaultdict(
        lambda: defaultdict(lambda: {"R1": [], "R2": []})
    )
    issues: List[str] = []

    if FQ_RE is None:
        raise ValueError("FQ_RE (compiled regex) must be provided to group_fastqs_by_sample_with_pairs().")

    for fq in sorted(fastqs_run, key=lambda x: x["name"]):
        name = fq["name"]
        m = FQ_RE.match(name)
        if not m:
            issues.append(f"Unrecognized filename format: {name}")
            continue
        sample = m.group("sample")
        lane   = m.group("lane")
        read   = m.group("read")  # R1 or R2
        buckets[sample][lane][read].append(fq)

    samples: List[Dict[str, Any]] = []
    lane_order_key = lambda ln: int(ln[1:]) if ln.startswith("L") and ln[1:].isdigit() else 999

    for sample_id, lanes in sorted(buckets.items(), key=lambda kv: kv[0]):
        fastq_pairs = []
        # iterate lanes in numeric order (L001, L002, ...)
        for lane, reads in sorted(lanes.items(), key=lambda kv: lane_order_key(kv[0])):
            r1_list = reads["R1"]
            r2_list = reads["R2"]

            # Detect duplicates (more than one R1 or R2 in same lane)
            if len(r1_list) > 1:
                ids = ", ".join(x["id"] for x in r1_list)
                issues.append(f"[{sample_id} {lane}] Multiple R1 files detected: {ids}")
            if len(r2_list) > 1:
                ids = ", ".join(x["id"] for x in r2_list)
                issues.append(f"[{sample_id} {lane}] Multiple R2 files detected: {ids}")

            if len(r1_list) == 0 and len(r2_list) == 0:
                # No files for this (shouldn't happen since lane exists in dict), skip
                continue

            if len(r1_list) == 0 or len(r2_list) == 0:
                # Missing one mate
                have = "R1" if len(r1_list) else "R2"
                miss = "R2" if have == "R1" else "R1"
                present_ids = ", ".join(x["id"] for x in (r1_list if r1_list else r2_list))
                issues.append(
                    f"[{sample_id} {lane}] Missing {miss} mate (present {have} id(s): {present_ids})"
                )
                # In strict mode, error out immediately
                if strict:
                    raise ValueError(issues[-1])
                # If not strict, skip forming a pair for this lane
                continue

            # Use the first R1 and first R2 if duplicates exist (already warned)
            r1 = r1_list[0]
            r2 = r2_list[0]
            fastq_pairs.append({
                "lane": lane,
                "r1_id": r1["id"], "r2_id": r2["id"],
                "r1_name": r1["name"], "r2_name": r2["name"],
            })

        # Flatten IDs in lane order as R1,R2 per lane (common for templates that want a CSV)
        flat_ids = []
        for p in fastq_pairs:
            flat_ids.extend([p["r1_id"], p["r2_id"]])

        samples.append({
            "sample_id": sample_id,
            "fastq_ids": flat_ids,
            "fastq_pairs": fastq_pairs,
        })

    return samples, issues
