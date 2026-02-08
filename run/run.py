"""
This script orchestrates the QC evaluation, DRAGEN launch, and emedgene upload.
"""

from collections import defaultdict
from datetime import datetime
import glob
from jinja2 import Environment, StrictUndefined
from pathlib import Path
from typing import Any, Dict, List, Tuple
import argparse
import importlib
import json
import os
import pandas as pd
import pprint
import re
import shutil
import subprocess
import sys
import yaml

from thresholds.thresholds import evaluate_qc, save_qc_json, save_qc_txt, review_samples, write_pass_list
from utils.utils import load_config, save_config, build_icav2_command_from_template, parse_run_id, watch_analysis, _print_icav2_multiline, fastq_regex_for
from utils.ica import ica, ica_norm, configure_run, sync, group_fastqs_by_sample_with_pairs, check_run_id
from utils.emedgene import make_batch_upload
from utils.runmodemenu import prompt_for_mode, RunPlan, MENU
from utils.bssh_to_ica import configure_projects




def main():
    
    # Check orchestration preferences 
    orchestration_cfg = load_config("orchestration.yaml")
    auto_end_to_end = orchestration_cfg["orchestration"]["auto_end_to_end"]
    if not auto_end_to_end:
        mode = prompt_for_mode()
        print("Plan chosen:", mode)
    else:
        mode = prompt_for_mode(mymode=0)
        print("Run plan automatically chosen:", mode)



    # stages to run
    stages_to_run = mode.stages

    # use fresh config?
    if mode.fresh_config:
        print("Using fresh config.yaml")
        cfg = load_config("config_backends/config_run.yaml") 

        # Check for, set, or update project defaults
        PLACEHOLDER = "POPULATED_LATER"
        try:
            project_cfg_path = Path("config_bssh_to_ica.yaml")
            if not project_cfg_path.exists():
                #print("config_bssh_to_ica config doesn't exist! Config projects and directories!")
                project_cfg = configure_projects(project_cfg = "config_backends/config_bssh_to_ica.yaml", update_defaults = True)
            else:
                #print("config_bssh_to_ica exists! Load Config!")
                project_cfg = load_config(str(project_cfg_path)) 
                fields = ["bssh_parent_dir_id", "bssh_parent_dir_name", 
                          "bssh_project_id", "bssh_project_name", 
                          "parent_dir_id", "parent_dir_name",
                          "project_id", "project_name"]

                project_cfg_check = project_cfg["config_bssh_to_ica"]
                values = [project_cfg_check.get(k) for k in fields]

                if any(v in (None, PLACEHOLDER) for v in values):
                    print("Some project or working directory defaults are missing or incomplete.")
                    print("Reconfiguring defaults.")
                    project_cfg = configure_projects(project_cfg = "config_backends/config_bssh_to_ica.yaml", update_defaults = True)
                

            # Check orchestration preferences    
            revisit_config_bssh_to_ica = orchestration_cfg["orchestration"]["revisit_config_bssh_to_ica"]
            if revisit_config_bssh_to_ica:
                updateproject = input(f"\nRevise your BSSH/ICA project and directory defaults? (y/n): ").strip()
                # pprint.pprint(project_cfg)
                while True:
                    if updateproject.lower() in ("y", "yes"):
                        project_cfg = configure_projects(project_cfg = "config_backends/config_bssh_to_ica.yaml", update_defaults = True)
                        break
                    elif updateproject.lower() in ("n", "no", ""):
                        break
            else:
                print("Moving forward with existing projects & directories defined in config_bssh_to_ica.yaml")

            
            #print("Using default project IDs from config_bssh_to_ica.yaml")
            cfg['config_bssh_to_ica']['bssh_parent_dir_id'] = project_cfg['config_bssh_to_ica']['bssh_parent_dir_id']
            cfg['config_bssh_to_ica']['bssh_parent_dir_name'] = project_cfg['config_bssh_to_ica']['bssh_parent_dir_name']
            cfg['config_bssh_to_ica']['bssh_project_id'] = project_cfg['config_bssh_to_ica']['bssh_project_id']
            cfg['config_bssh_to_ica']['bssh_project_name'] = project_cfg['config_bssh_to_ica']['bssh_project_name']
            cfg['config_bssh_to_ica']['parent_dir_id'] = project_cfg['config_bssh_to_ica']['parent_dir_id']
            cfg['config_bssh_to_ica']['parent_dir_name'] = project_cfg['config_bssh_to_ica']['parent_dir_name']
            cfg['config_bssh_to_ica']['project_id'] = project_cfg['config_bssh_to_ica']['project_id']
            cfg['config_bssh_to_ica']['project_name'] = project_cfg['config_bssh_to_ica']['project_name']

        except Exception:
            print("Error loading, setting, or updating project and run directory defaults.")
            exit(1)


        # run-specific results directory, Results/Results_<timestamp>
        ts_tag = datetime.now().strftime("Results_%Y%m%d_%H%M%S")
        results_root_base = cfg["local"].get("local_results_root")
        results_root = os.path.join(results_root_base, ts_tag)
        os.makedirs(results_root, exist_ok=True)

        # Update config
        cfg["local"]["qc-results-path"] = results_root
        #pprint.pprint(cfg)
        save_config(cfg, "config.yaml")
        
    else:
        print("Using existing config.yaml")
        cfg = load_config("config.yaml")

        
    # *+*+*+*+*+*+*+*+*+*+*+*+*+*+*+*+*+*+*+*+*+*+*+ #
    # Sync --> QC --> Review --> Launch --> Repeat   #
    # *+*+*+*+*+*+*+*+*+*+*+*+*+*+*+*+*+*+*+*+*+*+*+ #    

    final_pass_list = None

    for round in stages_to_run:
        
        # set round
        cfg["local"]["round"] = round
        save_config(cfg, "config.yaml")

        # interactive configuration
        cfg = configure_run(cfg, stage = round, mode = mode)
        save_config(cfg, "config.yaml")


        # Round-specific sync for QC
        if mode.run_qc_pre or mode.run_qc_post:

            sync_res   = sync(cfg = cfg, stage = round)
            sys.stdout.flush()
            
            # Round-specific QC evaluation       
            prf_lists = os.path.join(f"{cfg['local']['qc-results-path']}", "pass-review-fail-lists", round)
            os.makedirs(prf_lists, exist_ok=True)

            prf_lists_j =  os.path.join(prf_lists, "qc_results.json") 
            prf_lists_t =  os.path.join(prf_lists, "qc_results.txt")
            prf_lists_tr = os.path.join(prf_lists, "qc_pass.txt")
            
            prev_json = None 
            if round == "post": # If post, use JSON from pre-stage
                prev_json = os.path.join(f"{cfg['local']['qc-results-path']}", "pass-review-fail-lists", "pre", "qc_results.json")
            
            eval_results = evaluate_qc(sync_res["synced_path"], stage = round, prev_json = prev_json)
            save_qc_json(eval_results, prf_lists_j) # JSON of Sample QC info
            save_qc_txt(eval_results, prf_lists_t)  # Pass - Fail - Review List
                
            # Review borderline samples #
            review_samples(json_path = prf_lists_j, orchestration_cfg=orchestration_cfg)
            while True:
                data = json.loads(Path(prf_lists_j).read_text())
                def _post_cov_needs_review(r: dict) -> bool:
                    """Coverage flags that require human review (only matters if sample is still in Review)."""
                    if r.get("Review_Status", r.get("Auto_Status", "Pass")) != "Review":
                        return False
                    cov = r.get("CoverageMetrics", {}) or {}
                    for k in ("Average_Coverage", "Uniformity", "Pct_20x"):
                        m = cov.get(k) or {}
                        if m.get("status") == "Review":
                            return True
                    return False
                
                todo = [r for r in data
                    if r.get("Review_Status", r.get("Auto_Status", "Pass")) == "Review"
                    or _post_cov_needs_review(r)]


                if not todo:
                    print("All samples have been Reviewed.\n")
                    break
                print(f"\n{len(todo)} sample(s) still need Review\n")
                review_samples(json_path = prf_lists_j, orchestration_cfg=orchestration_cfg)

            # Passing samples #
            final_pass_list = write_pass_list(json_path=prf_lists_j, out_path=prf_lists_tr)
            
            if round == "pre":
                cfg["qc_lists"]["final_pass_list_pre"] = prf_lists_tr
            else:
                cfg["qc_lists"]["final_pass_list_post"] = prf_lists_tr
            save_config(cfg, "config.yaml")

            # Cleanup
            shutil.rmtree(sync_res["synced_path"], ignore_errors=True)

             # Save config
            save_config(cfg, os.path.join(cfg["local"]["qc-results-path"], "config.yaml"))
            save_config(cfg, "config.yaml")


        # Run Nextflow Pipeline on ICA #
        if round == "pre" and cfg["qc_lists"]["final_pass_list_pre"]:

            if mode.run_dragen:
            
                # Import final_pass_list
                with open(cfg["qc_lists"]["final_pass_list_pre"], "r") as f:
                    final_pass_list = [line.strip() for line in f if line.strip()]

                if not final_pass_list:
                    raise SystemExit("no passing samples. cannot proceed. done!")

                print(f"Prepping launch of {cfg['cloud']['selected_pipeline_name']} for {len(final_pass_list)} passing samples")

                run_path = ica_norm(cfg["cloud"]["run_directory_pre"])

                # Get FQs based on run_directory_pre & final_pass_list
                fastqs = []
                for base in final_pass_list:
                    pat = fastq_regex_for(base)
                    hits = json.loads(ica([
                        "projectdata", "list",
                        "--data-type", "FILE",
                        "--file-name", base,
                        "--match-mode", "FUZZY",
                        "--sort-by", "path",
                        "--output-format", "json",
                    ]))
                    items = hits.get("items", [])
                    seen_any, seen_inpath = set(), set()
                    matches_for_base = []
                    for it in items:
                        det  = it.get("details") or {}
                        name = det.get("name") or it.get("name") or ""
                        path = det.get("path") or ""
                        fid  = it.get("id")
                        if fid and pat.fullmatch(name):
                            seen_any.add(fid)  # counts regex matches anywhere (unique by id)
                            if path.startswith(run_path):
                                if fid not in seen_inpath:
                                    matches_for_base.append({"id": fid, "name": name, "path": path})
                                    seen_inpath.add(fid)
                    fastqs.extend(matches_for_base)  # optional overall aggregate
                    print(f"{base}: {len(seen_inpath)} FQs in run path.")
                    if len(seen_any) > len(seen_inpath):
                        print(f"  (Note: some FQs with this sample name are present in an older run. {len(seen_any)} total matches in ICA project)")


                fastqs_run = []
                for fq in fastqs:
                    fastqs_run.append({'file': fq['path'], 'id': fq['id'], 'name': fq['name']})

                # Sort FQs
                fastqs_sorted = sorted(fastqs_run, key=lambda x: x["name"])
        
                # Group Samples, Check for R1/R2 pairs
                # FQ_RE = re.compile(r"^(?P<sample>.+?)_S\d+_(?P<lane>L\d{3})_(?P<read>R[12])_001\.fastq\.gz$") # Old
                FQ_RE = re.compile(r"^(?P<sample>.+?)_S\d+_(?P<lane>L\d{3})_(?P<read>R[12])_\d{3}\.fastq\.gz$")

                if FQ_RE is None:
                    raise ValueError("FQ_RE (compiled regex) is None.")

                samples, issues = group_fastqs_by_sample_with_pairs(fastqs_sorted, strict=False, FQ_RE=FQ_RE)
                
                if issues:
                    print("WARNING: Issues found with FASTQ pairing:")
                    for issue in issues:
                        print(f"  {issue}")
                    print("\nExiting...")
                    sys.exit(1)
                
                print(f"All {len(samples)} samples have correct FASTQ pairs")
                # all_ids_csv = ",".join(f["id"] for f in fastqs_sorted) # gets fed to command-building function, OLD
                all_ids_csv = ",".join(fid for s in samples for fid in s["fastq_ids"])
                # sum(1 for x in all_ids_csv.split(",") if x.strip())
            

                # Build ICA Nextflow command
                cmd, cfg = build_icav2_command_from_template(
                    cfg,
                    orchestration_cfg = orchestration_cfg,
                    template_path="nextflow/nextflow-pipeline.yaml.template",
                    all_ids_csv=all_ids_csv,
                    config_path="config.yaml")
                save_config(cfg, "config.yaml")

                # Save command to file 
                print("Saving Nextflow command to: cfg['local']['qc-results-path']/nextflow_command.txt")
                nfc_text = _print_icav2_multiline(cmd, print_output = False)
                with open(f"{cfg['local']['qc-results-path']}/nextflow_command.txt", "w") as f:
                    f.write(nfc_text + "\n")

                # Save config
                save_config(cfg, os.path.join(cfg["local"]["qc-results-path"], "config.yaml"))
                save_config(cfg, "config.yaml")

                # Test mode - do not launch ICA Nextflow run #
                donotlaunchimtesting = False
                if donotlaunchimtesting:
                    print("Not launching ICA Nextflow run - testing mode")
                    sys.exit(0)
                    
                # Launch Nextflow pipeline #
                runinfo = subprocess.run(
                    cmd,
                    check=True,
                    capture_output=True,
                    text=True)

                print(runinfo.stdout)
                DRAGEN_run_id = parse_run_id(runinfo.stdout)
                cfg["cloud"]["DRAGEN_run_id"] = DRAGEN_run_id

                # Save config
                save_config(cfg, os.path.join(cfg["local"]["qc-results-path"], "config.yaml"))
                save_config(cfg, "config.yaml")

                # Monitor run #
                print(f"Monitoring run ID: {DRAGEN_run_id}")
                watch_analysis(run_id = DRAGEN_run_id, interval_sec = 30)

                # Did the run complete successfully? #
                info = ica(["projectanalyses", "get", DRAGEN_run_id, "--output-format", "json"])
                info = json.loads(info)
                if info.get("status") == "SUCCEEDED":
                        print(f"Run {DRAGEN_run_id} completed successfully.")
                else:
                    print(f"Run {DRAGEN_run_id} status: {info.get('status')}")
                    print("Please see ICA for ongoing updates.")
                    print("Exiting...")
                    sys.exit(1)

        elif round == "post" and cfg["qc_lists"]["final_pass_list_post"]:
            
            if mode.run_emedgene:

                # Import final_pass_list
                with open(cfg["qc_lists"]["final_pass_list_post"], "r") as f:
                    final_pass_list = [line.strip() for line in f if line.strip()]

                if not final_pass_list:
                    raise SystemExit("no passing samples. done!")
            
                # Emedgene Upload List #
                run_directory_post = cfg["cloud"]["run_directory_post"]
                df = pd.DataFrame([
                    [item, run_directory_post] for item in final_pass_list
                ])
                emedgene_dir = os.path.join(f"{cfg['local']['qc-results-path']}", "emedgene")
                os.makedirs(emedgene_dir, exist_ok=True)
                df.to_excel(f"{emedgene_dir}/emedgene_upload_list.xlsx", index=False, header=False)

                # Emedgene credentials
                emedgene_cfg = load_config("credentials/emedgene/config.yaml")
                
                # Emedgene storage ID
                storage_id = emedgene_cfg["cloud"]["storage_id"]
                if not storage_id or storage_id == "POPULATED_LATER":
                    raise ValueError("Emedgene config missing a valid cloud.storage_id.")

                # CSV for Emedgene Upload, sets storage provider ID #
                make_batch_upload(
                    xlsx_path=f"{emedgene_dir}/emedgene_upload_list.xlsx",
                    out_csv=f"{emedgene_dir}/emedgene_upload.csv",
                    prompt_for_storage_provider=False,
                    storage_id=storage_id,
                )

                
                # Launch Emedgene Upload #
                node_bin = shutil.which("node") or "/usr/local/bin/node"
                emg_cmd = [
                    node_bin,
                    "utils/batchCasesCreator.js",
                    "create",
                    "-h", emedgene_cfg["cloud"]["emedgene_host"],
                    "-c", f"{emedgene_dir}/emedgene_upload.csv",
                    "-u", emedgene_cfg["cloud"]["emedgene_email"],
                    "-p", emedgene_cfg["cloud"]["emedgene_password"],
                    "-l",
                ]
                subprocess.run( emg_cmd, check=True)
                
                # Move emedgene logs to emedgene_dir
                shutil.move("emedgene_upload_results.csv", 
                            f"{emedgene_dir}/emedgene_upload_results.csv")
                
                matches = glob.glob("emedgene_upload-*.log")
                for log_file in matches:
                    log_file = Path(log_file)
                    moved_log_file = Path(emedgene_dir) / log_file.name
                    shutil.move(str(log_file), str(moved_log_file))

                # Emedgene upload complete #
                cfg["cloud"]["emedgene_done"] = True
                save_config(cfg, "config.yaml")

                # Print #
                print("Emedgene upload process complete.")

        else:
            print("No passing samples and/or no discernible stage (pre/post)...")
            exit(1)

    # Save config
    save_config(cfg, os.path.join(cfg["local"]["qc-results-path"], "config.yaml"))
    save_config(cfg, "config.yaml")


if __name__ == "__main__":
    main()
