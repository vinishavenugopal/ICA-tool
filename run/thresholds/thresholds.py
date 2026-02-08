"""thresholds.py, QC file evaluation functions."""

import configparser
import json
import os
import re
from pathlib import Path
from typing import Dict, List, Optional, Union
import pandas as pd


# configuration
_MODULE_DIR = Path(__file__).resolve().parent
_DEFAULT_CFG = _MODULE_DIR / "thresholds.config"

# status of samples
def _status(val: float, fail: float, review: float) -> str:
    if val < fail:
        return "Fail"
    if val < review:
        return "Review"
    return "Pass"

def _combine(stat_list: List[str]) -> str:
    if "Fail" in stat_list:
        return "Fail"
    if "Review" in stat_list:
        return "Review"
    return "Pass"

def _as_fraction(x: Optional[float]) -> Optional[float]:
    if x is None:
        return None
    x = float(x)
    return x / 100.0 if 1.0 < x <= 100.0 else x

def _get(obj, *names):
    for n in names:
        if hasattr(obj, n):
            v = getattr(obj, n)
            try:
                return v() if callable(v) else v
            except TypeError:
                # some accessors are properties, some are callables with no args
                try:
                    return v()
                except Exception:
                    pass
    return None


# thresholds for QC metrics
def load_thresholds(path: str | os.PathLike | None = None) -> Dict[str, Dict[str, float]]:
    """Load thresholds.config.
    If path is NONE, search in:
      1. current working directory
      2. same directory as this script
    """
    if path is not None:
        cfg_path = Path(path)
    else:
        cwd_cfg = Path.cwd() / "thresholds.config"
        cfg_path = cwd_cfg if cwd_cfg.exists() else _DEFAULT_CFG
    if not cfg_path.exists():
        raise FileNotFoundError(f"Missing thresholds.config at {cfg_path}")
    cp = configparser.ConfigParser()
    cp.read(cfg_path)
    return {
        s.lower(): {k.lower(): float(v) for k, v in cp.items(s)}
        for s in cp.sections()
    }

# load QC files
def _load_demux(data_dir: Path) -> pd.DataFrame:
    """Return Demultiplex stats."""
    files = list(data_dir.rglob("*Demultiplex_Stats.csv"))
    if len(files) != 1:
        raise FileNotFoundError("Need exactly one Demultiplex_Stats.csv under " + str(data_dir))
    
    df = pd.read_csv(files[0]).rename(columns={"# Reads": "Reads", 
                                               # "% Reads": "Pct_Reads", 
                                               "% Perfect Index Reads": "Pct_Perfect_Index"})
    return df[["SampleID", "Lane", 
               "Reads", 
               # "Pct_Reads", 
               "Pct_Perfect_Index"]]

def _load_quality(data_dir: Path) -> pd.DataFrame:
    """Return Quality stats."""
    files = list(data_dir.rglob("*Quality_Metrics.csv"))
    if len(files) != 1:
        raise FileNotFoundError("Need exactly one Quality_Metrics.csv under " + str(data_dir))
    df = pd.read_csv(files[0]).rename(columns={"% Q30": "Pct_Q30", "Mean Quality Score (PF)": "Mean_Quality_Score"})
    return df[["SampleID", "Lane", "ReadNumber", "Pct_Q30", "Mean_Quality_Score"]]

def _load_coverage(data_dir: Path) -> pd.DataFrame:
    """Robust parser for Illumina *_coverage_metrics.csv* files (one per sample).

    Each line is comma‑separated:  <section>,<metric label>,<value>[,<pct>]
    We ignore the first field, read *label* and *value* only when *value* is
    numeric, and then extract three metrics per sample.
    """
    # for testing
    # data_dir = Path("sample_data") 
    # test = _load_coverage(data_dir = Path("sample_data"))

    files = list(data_dir.rglob("*_coverage_metrics.csv"))
    if not files:
        raise FileNotFoundError(f"No *_coverage_metrics.csv files under {data_dir}")

    recs = []
    for p in files:
        # read ALL columns, no header – pandas handles embedded commas & quotes
        df = pd.read_csv(p, header=None, names=["section","gap", "label", "value", "extra"], dtype=str)
        df["label"] = df["label"].str.lower().str.strip()
        df["value"] = pd.to_numeric(df["value"], errors="coerce")          # NaN for non‑numeric

        sample_id = p.name.split(".qc-")[0]

        def grab(substring: str) -> float:
            row = df.loc[df["label"].str.contains(substring, na=False)]
            if row.empty or row["value"].isna().all():
                raise ValueError(f"{p.name} missing metric → {substring}")
            return float(row["value"].dropna().iloc[0])

        recs.append({
            "SampleID":          sample_id,
            "Average_Coverage":  grab("average alignment coverage"),
            "Uniformity":        grab("uniformity of coverage"),
            "Pct_20x":           grab("20x: inf"),
        })

    return pd.DataFrame.from_records(recs)

def _load_interop(data_dir: Path) -> Dict[str, float]:
    """
    Read InterOp/*Out.bin from `data_dir` (or `data_dir/InterOp`).
    Returns a dict with any of:
      - "Clusters_PF": fraction in [0,1]
      - "Error_Rate":  fraction in [0,1]
      - "Pct_Q30_Run": fraction in [0,1]
    """
    data_dir = Path(data_dir)

    # Define InterOp directory
    interop_dir = (data_dir / "InterOp" if (data_dir / "InterOp").exists() else data_dir)
    if not (interop_dir / "ErrorMetricsOut.bin").exists() and (data_dir.parent / "InterOp").exists():
        interop_dir = data_dir.parent / "InterOp"

    # Check for InterOp bins
    err_bin = interop_dir / "ErrorMetricsOut.bin"
    tile_bin = interop_dir / "TileMetricsOut.bin"
    if not err_bin.exists() or not tile_bin.exists():
        raise FileNotFoundError(f"Missing InterOp binaries at:\n  {err_bin}\n  {tile_bin}")

    # If pointed at InterOp/, InterOp reader wants the parent run directory
    run_dir = interop_dir.parent if interop_dir.name == "InterOp" else interop_dir

    try:
        from interop import py_interop_run_metrics as rm
        from interop import py_interop_summary as summary

        m = rm.run_metrics()
        m.read(str(run_dir))
        rs = summary.run_summary()
        summary.summarize_run_metrics(m, rs)

        # Prefer non-index summaries (typical for run-level quality), else total
        base = rs.nonindex_summary() if hasattr(rs, "nonindex_summary") else None
        if base is None:
            base = rs.total_summary()

        out: Dict[str, float] = {}

        # Clusters PF = reads_pf / reads
        reads    = getattr(base, "reads", None)
        reads_pf = getattr(base, "reads_pf", None)
        reads    = reads() if callable(reads) else reads
        reads_pf = reads_pf() if callable(reads_pf) else reads_pf
        if isinstance(reads, (int, float)) and reads and isinstance(reads_pf, (int, float)):
            out["Clusters_PF"] = float(reads_pf) / float(reads)

        # Error rate; InterOp reports as percent (e.g., 0.276)
        err = getattr(base, "error_rate", None)
        err = err() if callable(err) else err
        if isinstance(err, (int, float)):
            x = float(err)
            # X is reported as a percent. Convert to fraction / rate.
            out["Error_Rate"] = x / 100.0


        # %≥Q30 (run-level) — normalize percent→fraction
        q30 = getattr(base, "percent_gt_q30", None)
        q30 = q30() if callable(q30) else q30
        if isinstance(q30, (int, float)):
            out["Pct_Q30_Run"] = float(q30) / 100.0

        if not out:
            raise RuntimeError("Could not find any usable InterOp metrics (no PF, no error rate, no Q30)")

        return out

    except Exception as e:
        raise RuntimeError(f"Could not read InterOp metrics from {run_dir}: {e}") from e



# evaluate individual metrics files
def _eval_demux(df: pd.DataFrame, thr: Dict[str, float]) -> Dict[str, Dict[str, dict]]:
    out: Dict[str, Dict[str, dict]] = {}
    for _, r in df.iterrows():
        
        sid, lane = r["SampleID"], str(r["Lane"])
        v = _as_fraction(r["Pct_Perfect_Index"])

        m = {
            "Reads": {"value": int(r["Reads"]), 
                      "status": _status(int(r["Reads"]), 
                                        thr["reads_fail"], 
                                        thr["reads_review"])},

            "Pct_Perfect_Index": {"value": round(v, 4), 
                                  "status": _status(round(v, 4),  
                                                    thr["pct_perfect_index_fail"], 
                                                    thr["pct_perfect_index_review"])},
            
            #"Pct_Reads": {"value": round(r["Pct_Reads"], 4), 
            #              "status": _status(round(r["Pct_Reads"], 4), 
            #                                thr["pct_reads_fail"], 
            #                                thr["pct_reads_review"])},
        }

        out.setdefault(sid, {})[lane] = m
    
    return out


def _eval_total_reads(df: pd.DataFrame, thr: Dict[str, float]) -> Dict[str, Dict[str, dict]]:
    """
    Sum Reads across lanes per SampleID and evaluate against *total* thresholds.
    Returns:
      { SampleID: { "Total_Reads": {"value": int, "status": "Pass|Review|Fail"} } }
    """
    totals = df.groupby("SampleID")["Reads"].sum()
    # thresholds.config is lower-cased by load_thresholds(); use 'reads_total_*' if present,
    # otherwise fall back to per-lane reads_* thresholds.
    fail_thr   = thr.get("reads_total_fail",   thr["reads_fail"])
    review_thr = thr.get("reads_total_review", thr["reads_review"])
    out: Dict[str, Dict[str, dict]] = {}
    for sid, total in totals.items():
        total_i = int(total)
        out[sid] = {
            "Total_Reads": {
                "value": total_i,
                "status": _status(total_i, fail_thr, review_thr),
            }
        }
    return out





def _eval_quality(df: pd.DataFrame, thr: Dict[str, float]) -> Dict[str, Dict[str, Dict[str, dict]]]:
    out: Dict[str, Dict[str, Dict[str, dict]]] = {}
    for _, r in df.iterrows():
        sid, lane, read = r["SampleID"], str(r["Lane"]), str(int(r["ReadNumber"]))
        m = {
            "Pct_Q30": {"value": round(r["Pct_Q30"], 4), "status": _status(r["Pct_Q30"], thr["pct_q30_fail"], thr["pct_q30_review"])},
            "Mean_Quality_Score": {"value": round(r["Mean_Quality_Score"], 2), "status": _status(r["Mean_Quality_Score"], thr["mean_quality_score_fail"], thr["mean_quality_score_review"])},
        }
        out.setdefault(sid, {}).setdefault(lane, {})[read] = m
    return out

def _eval_coverage(df: pd.DataFrame, thr: Dict[str, float]) -> Dict[str, Dict[str, dict]]:
    """Evaluate coverage metrics per sample.

    Returns {SampleID: metrics_dict} where metrics_dict mirrors other evaluators:
        {
          "Average_Coverage": {"value": x, "status": Pass|Review|Fail},
          "Uniformity":      {"value": y, "status": ...},
          "Pct_20x":         {"value": z, "status": ...}
        }
    """
    out: Dict[str, Dict[str, dict]] = {}
    for _, r in df.iterrows():
        sid = r["SampleID"]
        out[sid] = {
            "Average_Coverage": {
                "value": round(r["Average_Coverage"], 2),
                "status": _status(r["Average_Coverage"], thr["average_coverage_fail"], thr["average_coverage_review"]),
            },
            "Uniformity": {
                "value": round(r["Uniformity"], 4),
                "status": _status(r["Uniformity"], thr["uniformity_fail"], thr["uniformity_review"]),
            },
            "Pct_20x": {
                "value": round(r["Pct_20x"], 4),
                "status": _status(r["Pct_20x"], thr["pct_20x_fail"], thr["pct_20x_review"]),
            },
        }
    return out

def _eval_interop(vals: Dict[str, float], thr: Dict[str, float]) -> Dict[str, dict]:
    """
    Evaluate InterOp metrics using your existing comparator rules.
    - Clusters_PF: higher is better
    - Error_Rate:  lower is better (compare 1 - value against 1 - thresholds)
    - Pct_Q30_Run: higher is better
    """
    out: Dict[str, dict] = {}
    # Clusters PF
    if "Clusters_PF" in vals and "clusters_pf_fail" in thr and "clusters_pf_review" in thr:
        v = float(vals["Clusters_PF"])
        out["Clusters_PF"] = {
            "value": round(v, 4),
            "status": _status(v, thr["clusters_pf_fail"], thr["clusters_pf_review"]),
        }
    # Error Rate (lower is better → invert)
    if "Error_Rate" in vals and "error_rate_fail" in thr and "error_rate_review" in thr:
        v_err = float(vals["Error_Rate"])
        v_eff = 1.0 - v_err
        fail_eff   = 1.0 - thr["error_rate_fail"]
        review_eff = 1.0 - thr["error_rate_review"]
        out["Error_Rate"] = {
            "value": round(v_err, 4),
            "status": _status(v_eff, fail_eff, review_eff),
        }
    # Run-level %≥Q30 (portable across runs)
    # thresholds.config keys: pct_q30_run_fail, pct_q30_run_review (as fractions)
    if "Pct_Q30_Run" in vals and "pct_q30_run_fail" in thr and "pct_q30_run_review" in thr:
        v = float(vals["Pct_Q30_Run"])
        out["Pct_Q30_Run"] = {
            "value": round(v, 4),
            "status": _status(v, thr["pct_q30_run_fail"], thr["pct_q30_run_review"]),
        }
    return out


# combined qc evaluation

def evaluate_qc(
    data_dir: str | os.PathLike,
    stage: str,
    *,
    prev_json: str | os.PathLike | None = None,
    config_path: str | os.PathLike | None = None,
) -> List[dict]:
    """Master QC evaluator.

    Parameters
    ----------
    data_dir
        Folder that contains the run‑level CSVs.
    stage
        "pre" → evaluate Demux + Quality + Interop (before alignment)
        "post" → evaluate Coverage (after alignment) and merge with existing JSON.
    prev_json
        Path to the previous JSON (only used when *stage == 'post'*).
    config_path
        Optional thresholds.config override.
    """
    if stage not in {"pre", "post"}:
        raise ValueError("stage must be 'pre' or 'post'")

    thr = load_thresholds(config_path) # thr=load_thresholds()
    path = Path(data_dir) 

    # Pre‑alignment metrics
    if stage == "pre":
        # Sample Level
        demux = _eval_demux(_load_demux(path), thr["demultiplex_stats"])
        demux_tot = _eval_total_reads(_load_demux(path), thr["demultiplex_stats"])
        qual  = _eval_quality(_load_quality(path), thr["quality_metrics"])
        samples = set(demux) | set(qual) | set(demux_tot)

        # Run Level
        interop = _eval_interop(_load_interop(path), thr["interop_metrics"])
        
    
    else:  # Post-alignment metrics
        cov = _eval_coverage(_load_coverage(path), thr["coverage_metrics"]) 
        samples = set(cov)
        
        # load previous JSON if available
        prev_dict: Dict[str, dict] | None = None
        if prev_json and Path(prev_json).exists():
            prev_results = json.loads(Path(prev_json).read_text())
            prev_dict = {r["SampleID"]: r for r in prev_results}
            if not samples.issubset(set(prev_dict)):
                raise ValueError("Sample ID for which there is coverage information is missing from pre-alignment QC JSON. You are probably evaluating the wrong DRAGEN run outputs.")
        else:
            print("Pre-alignment QC file was not found; starting new QC record with coverage metrics only")

    # ------------- build / merge sample records -------------
    results: List[dict] = []
    for sid in sorted(samples):
        
        # Pre-alignment
        if stage == "pre": 
            # total_reads = 0
            lane_metrics = {}
            for lane in sorted(set(demux[sid]) | set(qual[sid])):
                sm = demux[sid].get(lane, {})
                rm = qual[sid].get(lane, {})
                #if "Reads" in sm:
                #    total_reads += sm["Reads"]["value"]
                lane_st = [m["status"] for m in sm.values()] + [m["status"] for r in rm.values() for m in r.values()]
                lane_metrics[lane] = {
                    "Lane_Status": _combine(lane_st) if lane_st else "Pass",
                    "SampleMetrics": sm,
                    "ReadMetrics": rm,
                }

            # Total Reads across lanes
            tot_metric = demux_tot.get(sid, {}).get("Total_Reads", {"value": 0, "status": "Pass"})
            total_reads_int = int(tot_metric.get("value", 0))
            
            rec = {
                "SampleID": sid,
                #"Total_Reads": total_reads,
                "Total_Reads": total_reads_int,
                "LaneMetrics": lane_metrics,
                "InterOp_Metrics": interop, 
            }
            # New
            rec.setdefault("Demux_Summary", {})["Total_Reads"] = tot_metric

        
        # Post-alignment
        else:
            if prev_dict and sid in prev_dict:
                rec = prev_dict[sid]
            else:
                rec = {"SampleID": sid}
            cov_metrics = cov[sid]
            rec["CoverageMetrics"] = cov_metrics

        # recompute Auto_Status
        statuses = []
        def _collect(d):
            for v in d.values():
                if isinstance(v, dict) and "status" in v:
                    statuses.append(v["status"])
                elif isinstance(v, dict):
                    _collect(v)
        _collect(rec)
        rec["Auto_Status"] = _combine(statuses)

       # --- Post-only: normalize Review_Status based on Auto rollup ---
        if stage == "post":
            if rec["Auto_Status"] == "Fail":
                rec["Review_Status"] = "Fail" # Never let a pre-stage "Pass" survive a post Fail
            elif rec["Auto_Status"] == "Review": # Queue queue for review if not already failed
                if rec.get("Review_Status") != "Fail":
                    rec["Review_Status"] = "Review"
            else:  # Auto == "Pass"
                # Clear stale human statuses from pre so they don't confuse downstream logic
                if rec.get("Review_Status") in {"Pass", "Review"}:
                    rec.pop("Review_Status", None)

        
        results.append(rec)

    return results

def save_qc_json(res: List[dict], out_path: str | os.PathLike) -> None:
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(res, indent=2))

def save_qc_txt(res: List[dict], out_path: str | os.PathLike) -> None:
    """Write FAIL / REVIEW / PASS summary with one line per SampleID."""
    worst: Dict[str, str] = {}
    for r in res:
        worst[r["SampleID"]] = _combine([worst.get(r["SampleID"], "Pass"), r["Auto_Status"]])

    fail   = sorted(s for s, st in worst.items() if st == "Fail")
    review = sorted(s for s, st in worst.items() if st == "Review")
    passed = sorted(s for s, st in worst.items() if st == "Pass")

    lines: List[str] = []
    if fail:
        lines += ["# FAIL #", *fail]
    if review:
        if lines:
            lines.append("")
        lines += ["# REVIEW #", *review]
    if passed:
        if lines:
            lines.append("")
        lines += ["# PASS #", *passed]

    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(lines) + ("\n" if lines else ""))

def review_samples(json_path: str | os.PathLike, orchestration_cfg: dict | None = None) -> None:
    jpath = Path(json_path)
    if not jpath.exists():
        raise FileNotFoundError(jpath)
    data: List[dict] = json.loads(jpath.read_text())

    # Consult orchestration config for auto-pass of borderlines
    # Hasn't been tested yet...
    borderlines_always_pass = orchestration_cfg["orchestration"]["borderlines_always_pass"]
    if borderlines_always_pass:
        changed = 0
        for rec in data:
            if rec.get("Auto_Status") == "Review":
                rec["Review_Status"] = "Pass"
                changed += 1
        if changed:
            jpath.write_text(json.dumps(data, indent=2))
        print(f'Borderline auto-pass enabled. Marked {changed} sample(s) as Review_Status="Pass".')
        return


    # review loop
    def _has_cov_review(rec: dict) -> bool:
        """Return True iff any coverage metric is 'Review' AND none are 'Fail'."""
        cov = rec.get("CoverageMetrics", {}) or {}
        if not isinstance(cov, dict):
            return False
        statuses = []
        for k in ("Average_Coverage", "Uniformity", "Pct_20x"):
            m = cov.get(k)
            if isinstance(m, dict):
                st = m.get("status")
                if st:
                    statuses.append(st)
        if not statuses:
            return False
        return ("Review" in statuses) and ("Fail" not in statuses)

    review_idx = [
        i for i, r in enumerate(data)
        if r.get("Review_Status", r.get("Auto_Status", "Pass")) == "Review"
        or _has_cov_review(r)   # include post-round coverage flags
    ]


    if not review_idx:
        auto_review_idx = [
            i for i, r in enumerate(data)
            if r.get("Auto_Status") == "Review" or _has_cov_review(r)
        ]
        if auto_review_idx:
            ans = input(
                "No samples left to Review.\n"
                "Re-review all samples initially flagged for 'Review'? [y/N] "
            ).strip().lower()
            if ans == "y":
                review_idx = auto_review_idx
            else:
                print("Nothing left to review. Moving on.")
                return
        else:
            print("No samples with Review status.")
            return

    def _fmt_metric(block: dict, key: str, prec: int = 4) -> str:
        """Safely format metric from {'value': x, 'status': '...'} or return '-'."""
        m = block.get(key)
        if isinstance(m, dict) and "value" in m:
            v = m["value"]
            try:
                return f"{float(v):.{prec}f}"
            except Exception:
                return str(v)
        return "-"
    
    def _get_status(block: dict, key: str) -> str:
        m = block.get(key)
        if isinstance(m, dict):
            return m.get("status", "-")
        return "-"

    idx = 0
    while 0 <= idx < len(review_idx):
        rec = data[review_idx[idx]]
        sid = rec["SampleID"]
        auto = rec.get("Auto_Status", "Pass")
        cur  = rec.get("Review_Status", auto)

        # --- coverage summary (sample-level) ---------------------
        cov = rec.get("CoverageMetrics", {}) or {}
        avg_v = _fmt_metric(cov, "Average_Coverage", prec=1)
        uni_v = _fmt_metric(cov, "Uniformity", prec=3)
        p20_v = _fmt_metric(cov, "Pct_20x", prec=3)

        avg_s = _get_status(cov, "Average_Coverage")
        uni_s = _get_status(cov, "Uniformity")
        p20_s = _get_status(cov, "Pct_20x")

        cov_sum = (
            f"avg={avg_v} ({avg_s})  "
            f"unif={uni_v} ({uni_s})  "
            f"20x={p20_v} ({p20_s})"
        ) if cov else "-"

        # --- InterOp summary (run-level) -------------------------
        interop = rec.get("InterOp_Metrics", {})  # injected earlier
        err_v = _fmt_metric(interop, "Error_Rate", prec=4)
        pf_v  = _fmt_metric(interop, "Clusters_PF", prec=4)
        q30_v = _fmt_metric(interop, "Pct_Q30_Run", prec=4)

        # also show their statuses (if present)
        err_s = interop.get("Error_Rate", {}).get("status", "-")
        pf_s  = interop.get("Clusters_PF", {}).get("status", "-")
        q30_s = interop.get("Pct_Q30_Run", {}).get("status", "-")

        print("\n" + "=" * 64)
        print(f"Sample : {sid}")
        print(f"Auto   : {auto:<6}   Current: {cur}")
        
        # print(f"Reads  : {rec.get('Total_Reads', '-'):,}")
        # Show total reads with Pass/Review/Fail if available
        demux_summary = rec.get("Demux_Summary", {}) or {}
        tot_s = _get_status(demux_summary, "Total_Reads")
        _raw_reads = rec.get("Total_Reads", "-")
        reads_num = f"{_raw_reads:,}" if isinstance(_raw_reads, int) else str(_raw_reads)
        print(f"Reads  : {reads_num}" + (f" ({tot_s})" if tot_s != "-" else ""))

        
        print(f"Cov    : {cov_sum}")
        print(f"InterOp: PF={pf_v} ({pf_s})  Err={err_v} ({err_s})"
              + (f"  Q30run={q30_v} ({q30_s})" if q30_v != "-" else ""))
        
        
        print("\nLane  Reads(×10⁶) PerfIdx >Q30:R1/R2  MeanQ:R1/R2  Lane-Stat")
        print("-" * 64)
        lane_metrics = rec.get("LaneMetrics", {}) or {}
        for lane, lm in sorted(lane_metrics.items(), key=lambda x: int(x[0])):
            sm = lm.get("SampleMetrics", {})
            rm = lm.get("ReadMetrics", {})
            
            reads_val = (sm.get("Reads", {}) or {}).get("value", 0) or 0
            reads_m   = reads_val / 1_000_000
            ppi    = sm.get("Pct_Perfect_Index", {}).get("value", 0.0)
            q30_r1 = rm.get("1", {}).get("Pct_Q30", {}).get("value", 0.0)
            q30_r2 = rm.get("2", {}).get("Pct_Q30", {}).get("value", 0.0)
            mqs_r1 = rm.get("1", {}).get("Mean_Quality_Score", {}).get("value", 0.0)
            mqs_r2 = rm.get("2", {}).get("Mean_Quality_Score", {}).get("value", 0.0)

            stat   = lm.get("Lane_Status", "-")

            def _fmt(x, fmt, missing="-"):
                try:
                    return fmt.format(float(x))
                except Exception:
                    return missing

            print(
                f"{lane:>2}   "
                f"{_fmt(reads_m, '{:10.1f}')}   "
                f"{_fmt(ppi,  '{:5.2f}')}   "
                f"{_fmt(q30_r1,  '{:4.2f}')}/{_fmt(q30_r2, '{:4.2f}')}   "
                f"{_fmt(mqs_r1,  '{:4.2f}')}/{_fmt(mqs_r2, '{:4.2f}')}   "
                f"{stat}"
            )

        # --- prompt ---------------------------------------------------
        print("=" * 64)
        cmd = input(
            "[F]ail  [P]ass  [S]kip  [B]ack  [A]pprove-all  [Q]uit : "
        ).strip().lower() or "s"

        if cmd == "f":
            rec["Review_Status"] = "Fail"
            idx += 1
        elif cmd == "p":
            rec["Review_Status"] = "Pass"
            idx += 1
        elif cmd == "a":                          # Pass all remaining
            for j in review_idx[idx:]:
                data[j]["Review_Status"] = "Pass"
            break
        elif cmd == "b":
            idx = max(idx - 1, 0)                # move back one
        elif cmd == "q":
            break                                 # quit early
        else:                                     # skip, leave as Review
            rec["Review_Status"] = "Review"
            idx += 1


    # save JSON
    jpath.write_text(json.dumps(data, indent=2))

    # ─── summary ──────────────────────────────────────────────────────
    reviewed = [r for r in data if r.get("Auto_Status") == "Review" or _has_cov_review(r)]
    passed   = [r["SampleID"] for r in reviewed if r.get("Review_Status") == "Pass"]
    failed   = [r["SampleID"] for r in reviewed if r.get("Review_Status") == "Fail"]
    skipped  = [r["SampleID"] for r in reviewed if r.get("Review_Status", "Review") == "Review"]

    print(f"\nReview summary:")
    if passed:
        print(" PASS :", ", ".join(passed))
    if failed:
        print(" FAIL :", ", ".join(failed))
    if skipped:
        print(" SKIP :", ", ".join(skipped))
        print("‼  Some samples were skipped and still require review.  ‼")

    print(f"Updated JSON saved to {jpath}")

def write_pass_list(json_path: str | os.PathLike, out_path: str | os.PathLike) -> List[str]:
    """
    Create list of samples that Pass automatic QC evaluation or manual review.
    """
    data = json.loads(Path(json_path).read_text())
    pass_list = sorted(
        r["SampleID"]
        for r in data
        if (
            r.get("Review_Status") == "Pass"
            or (r.get("Review_Status") is None and r.get("Auto_Status") == "Pass")
            and r.get("SampleID") != "Undetermined"
        )
    )
    Path(out_path).write_text("\n".join(pass_list) + ("\n" if pass_list else ""))
    print(f"PASS sample list written to {out_path} ({len(pass_list)} samples)")
    return pass_list
