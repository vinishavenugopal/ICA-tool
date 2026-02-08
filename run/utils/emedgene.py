# emg_batch.py
# Build EMG batch-upload CSV

from typing import List, Tuple, Optional
import pandas as pd

DEFAULTS = {
    "Case Type": "Whole Genome",
    "Sample Type": "VCF",
    "Storage Provider Id": "Visit Emedgene > Settings > Management > Storage Ids",
    "Default Project": "",
    "Execute Now": "TRUE",
    "Relation": "proband",
    "Sex": "U",
    "Phenotypes": "no-hpo",
    "Phenotypes Id": "",
    "Date Of Birth": "",
    "Boost Genes": "",
    "Gene List Id": "",
    "Kit Id": "2003",  # GRCh38_ManeSelect_coding per note
    "Intersect Bed Id": "",
    "Selected Preset": "Default",
    "Label Id": "",
    "Clinical Notes": "",
    "Due Date": "",
    "Opt In": "FALSE",
}

def confirm_storage_provider(default_id: Optional[str] = None) -> str:
    """
    Prompt the user to confirm or override the Storage Provider Id.
    """
    default_id = (default_id or "").strip()
    prompt = f"Storage Provider Id [{default_id}]: " if default_id else "Storage Provider Id: "
    while True:
        response = input(prompt).strip()
        value = default_id if (response == "" and default_id) else response
        if value and value != "POPULATED_LATER":
            return value
        print("A non-empty Storage Provider Id is required (and cannot be 'POPULATED_LATER').")



def _join_unix(*parts: str) -> str:
    """Join path parts with '/', ensuring a single leading '/' and no duplicate slashes."""
    cleaned = []
    for p in parts:
        if p is None:
            continue
        s = str(p).strip().strip("/")
        if s:
            cleaned.append(s)
    return "/" + "/".join(cleaned) if cleaned else "/"


def build_files_field(sample_id: str, run_folder: str) -> str:
    """Construct the semicolon-separated 'Files Names' field."""
    return ";".join([
        _join_unix(run_folder, sample_id, f"{sample_id}.hard-filtered.vcf.gz"),
        _join_unix(run_folder, sample_id, f"{sample_id}.cnv.vcf.gz"),
        _join_unix(run_folder, sample_id, f"{sample_id}.sv.vcf.gz"),
        _join_unix(run_folder, sample_id, f"{sample_id}.mrjd.hard-filtered.vcf.gz"),
        _join_unix(run_folder, sample_id, f"{sample_id}.repeats.vcf.gz"),
    ])


def build_visualization_field(sample_id: str, run_folder: str) -> str:
    """Construct the semicolon-separated 'Visualization Files' field."""
    return ";".join([
        _join_unix(run_folder, sample_id, f"{sample_id}.bam"),
        _join_unix(run_folder, sample_id, f"{sample_id}.tn.bw"),
        _join_unix(run_folder, sample_id, f"{sample_id}.roh.bed"),
    ])


def build_row(sample_id: str, run_folder: str, storage_id: str) -> dict:
    """Return a single EMG batch upload row as a dict."""
    return {
        "Family Id": sample_id,
        "Case Type": DEFAULTS["Case Type"],
        "Files Names": build_files_field(sample_id, run_folder),
        "Sample Type": DEFAULTS["Sample Type"],
        "BioSample Name": sample_id,
        "Visualization Files": build_visualization_field(sample_id, run_folder),
        "Storage Provider Id": storage_id,
        "Default Project": DEFAULTS["Default Project"],
        "Execute Now": DEFAULTS["Execute Now"],
        "Relation": DEFAULTS["Relation"],
        "Sex": DEFAULTS["Sex"],
        "Phenotypes": DEFAULTS["Phenotypes"],
        "Phenotypes Id": DEFAULTS["Phenotypes Id"],
        "Date Of Birth": DEFAULTS["Date Of Birth"],
        "Boost Genes": DEFAULTS["Boost Genes"],
        "Gene List Id": DEFAULTS["Gene List Id"],
        "Kit Id": DEFAULTS["Kit Id"],
        "Intersect Bed Id": DEFAULTS["Intersect Bed Id"],
        "Selected Preset": DEFAULTS["Selected Preset"],
        "Label Id": DEFAULTS["Label Id"],
        "Clinical Notes": DEFAULTS["Clinical Notes"],
        "Due Date": DEFAULTS["Due Date"],
        "Opt In": DEFAULTS["Opt In"],
    }


def build_dataframe_from_excel(xlsx_path: str, storage_id: str) -> pd.DataFrame:
    """
    Read the two-column Excel (no header) and build the EMG upload DataFrame.
    Column 0: sample_id, Column 1: run_folder
    """
    df_in = pd.read_excel(xlsx_path, header=None)
    sample_names = df_in[0].astype(str).str.strip()
    run_names = df_in[1].astype(str).str.strip()
    rows = [build_row(sample, run, storage_id) for sample, run in zip(sample_names, run_names)]
    return pd.DataFrame(rows)


def write_emg_csv(
    df: pd.DataFrame,
    out_csv: str = "emedgene_upload.csv",
    include_section_header: bool = True,
) -> str:
    """
    Write the DataFrame to CSV, optionally prefixed with a [Data] line.
    Returns the output path.
    """
    if include_section_header:
        with open(out_csv, "w", newline="") as f:
            f.write("[Data]\n")
            df.to_csv(f, index=False)
    else:
        df.to_csv(out_csv, index=False)
    return out_csv


def make_batch_upload(
    xlsx_path: str,
    out_csv: str = "emedgene_upload.csv",
    include_section_header: bool = True,
    prompt_for_storage_provider: bool = True,
    storage_id: Optional[str] = None, 
) -> str:
    """
    High-level entry point: read Excel -> build DataFrame -> write CSV.
    If `storage_id` is provided, it is used as-is. Otherwise:
      - if prompt_for_storage_provider=True, prompt once and use the response (or default)
      - else, fall back to DEFAULTS["Storage Provider Id"]
    """
    if storage_id:
        sid = storage_id
    elif prompt_for_storage_provider:
        sid = confirm_storage_provider(DEFAULTS.get("Storage Provider Id"))
    else:
        sid = DEFAULTS.get("Storage Provider Id", "")

    if not sid or sid == "POPULATED_LATER":
        raise ValueError("Storage Provider Id is required and cannot be 'POPULATED_LATER'.")

    df = build_dataframe_from_excel(xlsx_path, sid)
    return write_emg_csv(df, out_csv=out_csv, include_section_header=include_section_header)
