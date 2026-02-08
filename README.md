# Whole Genome Sequencing QC and Pipeline Launch (!)

This repository's code automates QC over Whole Genome Sequencing data before and after alignment and variant calling by DRAGEN on Illumina ICA. It can launch the DRAGEN Germline Whole Genome Sequencing 4-3-13 pipeline on Illumina ICA and upload cases to Emedgene, using samples that pass QC.

## Overview 

This tool performs two-stage quality control on sequencing data and launches pipelines for passing samples. This includes:

1. **Sync FASTQ-associated QC files** from Illumina ICA
2. **Evaluate samples** against predefined QC thresholds
3. **Interactive review** of borderline samples  
4. **Launch pipeline** on ICA using only passing samples
5. **Sync post-alignment-associated QC files** from Illumina ICA
6. **Interactive review** of borderline samples
7. **Upload cases passing QC** to Emedgene

### QC Stages

**Pre-Alignment QC**
- Files: `Demultiplex_Stats.csv`, `Quality_Metrics.csv`, `Interop/*.bin`
- Metrics: Per sample = Read counts, % Perfect Index, % Bases Phred > Q30, Mean Phred; Run-level = Error rate, % clusters PF, % > Q30

**Post-Alignment QC**  
- Files: `*_coverage_metrics.csv` (per sample)
- Metrics: Average coverage, uniformity, % Bases ≥20X

## Quick start

0. If Windows, install and configure Docker Desktop and WSL2; run the setup in WSL2 Ubuntu terminal. If you intend to use the monitor.sh script to automatically find new data in the cloud, you must also install the ICA CLI locally.

1. **Setup**: Install dependencies, configure Illumina's CLI (icav2), setup Docker container.
   ```bash
   git clone https://github.com/amvondras/blackhawk_PCH_QC.git # or Azure equivalent
   
   cd blackhawk_PCH_QC/run # Important. 

   bash setup.sh --prod # pulls the published Docker Hub image
   # OR 
   bash setup.sh --dev # from scratch
   ```

**setup.sh** runs four scripts housed within `setup/` and that can be run individually.

- *1_install.sh* installs tools and prepares the image
  
- *2_check.sh* checks dependencies are installed

- *config_backends.sh* sets your login credentials for Illumina ICA and Emedgene, housed in `credentials/`

- *orchestration.sh* sets how much interactivity you want during your runs of the tool and outputs *orchestration.yaml*. If you are utilizing the *monitor.sh* script to automatically launch the tool when new data is available, you'll likely want fewer instances of being forced-to-stop-and-make-a-call. If for some reason you want or need to start the tool after DRAGEN, you may need to update the orchestration file first by running this script.


2. **Run**: Execute QC workflow 

- If you ran `./setup --prod` to pull the docker image from docker hub, 
   ```
  docker compose -f docker-compose.prod.yaml run --rm multiqc_runner
   ```

- If you built the image yourself `./setup.sh --dev` or `./setup.sh`
   ```
  docker compose run --rm multiqc_runner
   ```

3. **Special considerations**
   
- If you want to automatically start the tool _when new data appears in the configured project and directory_, run `monitor.sh`. **Important** This information (source+target projects+directories) isn't configured before you use the tool for the first time. Therefore, monitor.sh will not work for your first run of the tool, but _will_ work after config_bssh_to_ica.yaml is populated interactively during your first use of the tool.

- During **setup**, orchestration.sh (which is called by setup.sh) populates this YAML file (below) with instructions regarding how to proceed when the tool runs. It can be updated by running `bash orchestration.sh` alone, which is handy if you need to restart the tool after DRAGEN, for example. It affects whether the tool will pause for inputs from the user during a run of the tool. If auto_end_to_end is False, for example, the user will be asked whether they want to run all possible steps or only a subset every time the tool runs. If auto_end_to_end is True, the user will not be asked and the tool will run all possible steps (QC --> DRAGEN --> QC --> Emedgene).

```
  orchestration:
     most_recent_run     : POPULATED_LATER # False, presents user with latest N runs. True, automatically selects last run
     auto_end_to_end     : POPULATED_LATER # False, presents user with stages (QC --> DRAGEN --> QC --> Emedgene) to run. True, automatically run all steps. 
     revisit_config_bssh_to_ica  : POPULATED_LATER # If False, will use the current contents of config_bssh_to_ica.yaml. If true, will always ask the user to confirm the BSSH and ICA projects and directories they're using.
     auto_dragen_size    : POPULATED_LATER # If False, asks user for size before launch (ex. Small/Medium etc.). If true, will use the size set below
     dragen_size         : POPULATED_LATER # Options: "Small", "Medium", "Large", "XLarge", "2XLarge", "3XLarge". Is ignored if auto_dragen_size is False
     borderlines_always_pass : False # Currently not settable to True. If you try, orchestration.sh will reject it.

```

- **Do not** manually edit the files in config_backends/. These are templates that are populated *outside of* the directory for individual runs and across runs.


### Docker container usage 
This tool is designed to run interactively within a Docker container. When you run ```docker compose run --rm multiqc_runner```, the container will start and run `python run.py`. The tool will prompt you interactively for mode and review decisions, for example, based on the configuration in orchestration.yaml created during setup.

### Docker Hub
A pre-built Docker image for this tool is available on Docker Hub: https://hub.docker.com/r/amvondras/blackhawk_pch_qc

```
amvondras/blackhawk_pch_qc:latest
```




## Windows

### Recommended Setup: Docker Desktop with WSL2

1. **Install Docker Desktop**:
   ```powershell
   # Download and run Docker Desktop installer from:
   # https://www.docker.com/products/docker-desktop/
   ```
   - Ensure WSL2 integration is enabled (this is the default for new installations) during installation- "Use WSL 2 instead of Hyper-V".
   - After installation, start Docker Desktop
   - Go to Resources --> WSL Integration
   - Enable integration with your Ubuntu distribution
   - Apply & Restart

2. **Set up WSL2 with Ubuntu**:
   ```powershell
   # Enable WSL2 (run in PowerShell as Administrator)
   wsl --install -d Ubuntu
   
   # Or if WSL is already installed:
   wsl --install Ubuntu
   ```

3. **Clone and setup in WSL2**:
   - Open Ubuntu terminal (from Start menu or run 'wsl' in PowerShell)
   - See quick start, above




## What to expect

During setup, ```bash setup.sh``` and when running the tool, you will encounter several interactive prompts when you run ```docker compose run --rm multiqc_runner```, based on *orchestration.yaml*.

### Setup
- Installation
- Configuration of ICA and Emedgene credentials. These are stored in `credentials` and are re-used across runs.
- Orchestration defines how you want runs to be handled and can be re-used across runs.

### Startup
The tool may prompt you to select a run mode:
- Full run (QC → DRAGEN → QC → Emedgene)
- Individual stages (Initial QC only, DRAGEN only, etc.)
- Resume operations (Second QC + Emedgene after DRAGEN)

### Initial QC
- If this is the first time you're using the tool, you will set default Basespace and ICA project and data directories. These can be re-used across runs or updated. You will only be prompted to update this information again if, in orchestration.yaml, you've indicated you want to be prompted to do this every run.
- You may be prompted to choose from among the latest FQ-containing data in the project and parent directory you selected prior.
- The tool downloads QC files (Demultiplex_Stats.csv, Quality_Metrics.csv, InterOp data)
- Samples are evaluated against thresholds (see "About QC Thresholds" below)
- Borderline samples are flagged for manual review. These samples can all be marked 'Pass' or reviewed individually. But, manual review of borderline samples is required. Samples can be skipped temporarily, but the next step will not start until borderline samples are judged. The outcome of QC and review is logged in `Results/`

### DRAGEN launch
- Passing samples are prepared for the DRAGEN Germline pipeline
- The tool builds and displays the ICA command
- Pipeline launches on Illumina ICA
- Progress is monitored until completion

### Post-DRAGEN QC
- Coverage metrics are downloaded and evaluated
- Samples are re-assessed with post-alignment metrics
- Borderline samples are flagged for manual review, as above.

### Emedgene upload
- Final passing samples are prepared for Emedgene upload
- Batch upload CSV is generated with sample paths and metadata
- Cases are uploaded to Emedgene for analysis


## About QC Thresholds

Thresholds are defined in `run/thresholds/thresholds.config`. Example below DOES NOT necessarily mirror what is present in thresholds.config. Look there if you want to know what the cutoffs actually are:

```
[Demultiplex_Stats]
Reads_fail   = 107710000      # Fail if < 107.7M reads
Reads_review = 320000000      # Review if < 320M reads
Pct_Perfect_Index_fail   = 0.95
Pct_Perfect_Index_review = 0.98

[Quality_Metrics]  
Pct_Q30_fail   = 0.80         # Fail if < 80% Q30
Pct_Q30_review = 0.85         # Review if < 85% Q30
Mean_Quality_Score_fail   = 30
Mean_Quality_Score_review = 32

[InterOp_Metrics]
Error_Rate_fail   = 0.015     # Fail if > 1.5% error rate
Error_Rate_review = 0.010     # Review if > 1.0% error rate
Clusters_PF_fail   = 0.60
Clusters_PF_review = 0.70

[Coverage_Metrics]
average_coverage_fail   = 25.0    # Fail if < 25× coverage
average_coverage_review = 30.0    # Review if < 30× coverage
uniformity_fail   = 70            # Fail if < 70% uniformity
uniformity_review = 80            # Review if < 80% uniformity
pct_20x_fail   = 70               # Fail if < 70% bases ≥20×
pct_20x_review = 80               # Review if < 80% bases ≥20×
```

## About Sample Review

When samples need review, an interactive interface appears. The user will see that the sample was automatically marked review ("Auto: Review") and its current status is "Review". The metrics that were flagged, causing the review, are marked. The user will only be prompted with samples flagged for review.

```
Sample : SAMPLE_001
Auto   : Review   Current: Review
Reads  : 115,000,000 (Pass)
Cov    : avg=28.5 (Review) unif=0.875 (Review) 20x=0.923 (Pass)
InterOp: PF=0.7234 (Pass)  Err=0.0089 (Pass)  Q30run=0.8834 (Pass)

Lane  Reads(×10⁶) PerfIdx >Q30:R1/R2  MeanQ:R1/R2  Lane-Stat
----------------------------------------------------------------
 1        28.7       0.97   0.88/0.82   34.2/32.1   Pass
 2        29.1       0.98   0.89/0.83   34.5/32.4   Pass
 3        28.5       0.97   0.87/0.81   34.0/31.9   Pass
 4        28.9       0.98   0.88/0.82   34.3/32.2   Pass

[F]ail  [P]ass  [S]kip  [B]ack  [A]pprove-all  [Q]uit :
```




## Repository Table of Contents
```
run
├── config_backends              # Do not alter. These templates are saved elsewhere when populated.
│   ├── config_bssh_to_ica.yaml  # Template, basespace and ica projects and parent directories, where new FQs will be and and where DRAGEN outputs will be sent
│   ├── config_emedgene.yaml     # Template, emedgene credential storage
│   ├── config_run.yaml          # Template, run-specific info storage, later config.yaml in run/
│   └── orchestration.yaml       # Template, cross-run settings for interactivity and decision making
├── credentials
│   ├── emedgene
│   │   └── config.yaml          # Created by setup.sh: config_backends.sh. Actual credentials. Don't sync to cloud.
│   └── icav2
│       └── config.yaml          # Created by setup.sh: config_backends.sh. Actual credentials. Don't sync to cloud.
├── monitor                      # Logs created by monitor.sh, related to automated retrieval of latest data to analyze. A log has been pushed to this repo so that when you use monitor.sh for the first time, it knows that the logged data was already analyzed before this tool was released.
├── nextflow
│   └── nextflow-pipeline.yaml   # Template defining DRAGEN_Germline_Whole_Genome_4-3-13 pipeline parameters. Later used by utils > utils.py > build_icav2_command_from_template(), called during run.py in preparation for DRAGEN launch on ICA.
├── Results/Results_YYYYMMDD_HHMMSS/
│   ├── pass-review-fail-lists/
│   │   ├── pre/
│   │   │   ├── qc_results.json     # Detailed QC metrics
│   │   │   ├── qc_results.txt      # Pass/Review/Fail lists
│   │   │   └── qc_pass.txt         # Passing samples only
│   │   └── post/
│   │       ├── qc_results.json     # Combined metrics
│   │       └── qc_pass.txt         # Final passing list
│   ├── config.yaml                 # Run configuration
│   └── nextflow_command.txt        # DRAGEN command launched on ICA
├── setup                           # Initial installation, configuration, & container setup- called by setup.sh
│   ├── 1_install.sh                # Install + build docker image
│   ├── 2_check.sh                  # Check installation
│   ├── config_backends.sh          # ICA & Emedgene credentials setup for reuse across runs
│   └── orchestration.sh            # Interactivity settings for reuse across runs. makes orchestration.yaml.
├── Synced_data                     # Temporarily syncs QC files from ICA
├── thresholds
│   ├── thresholds.config           # Defines the cutoffs for passing, borderline, and failing samples. 
│   └── thresholds.py               # QC-specific functions
├── utils                           # Python functions, roughly organized
│   ├── bassh_to_ica.py             # Populates config_bssh_to_ica.yaml, finds latest data, links new data across projects
│   ├── emedgene.py                 # For preparation of Emedgene upload
│   ├── ica.py                      # Related to interacting with & syncing from ICA
│   ├── interop.py                  # Related to parsing InterOp files
│   ├── runmodemenu.py              # Defines the menu for selecting which steps to run (QC1-->DRAGEN-->QC2-->Emedgene)
│   └── utils.py                    # Other functions- loading config yamls, watching run progress, defining FASTQ naming convention (regex), printing icav2 command to terminal nicely, building icav2 command from template.
├── .dockerignore                   # do not sync!
├── cleanup.sh                      # Deletes! Default, deletes run-specific data. With 'fresh', you'll need to re-run setup.sh.
├── config_bssh_to_ica.yaml         # Populated, basespace and ica projects and parent directories. Is appended to config.yaml.
├── config.yaml                     # Populated, current run configuration. 
├── docker-compose.prod.yaml        # Defines the docker image to use, --prod, docker hub
├── docker-compose.yaml             # Defines the docker image to use, --dev
├── Dockerfile                      # For building the docker image
├── monitor.sh                      # Automatically check for new data and launch the tool. You must have ICA CLI installed locally for this to work.
├── orchestration.yaml              # Populated
├── run.py                          # main script that orchestrates the QC and Launch (!). Pulls in utils.
├── setup.sh                        # runs scripts in setup/ directory
├── .gitignore                      # do not sync!
└── README.md                       # README, documentation


```




## Development Notes

Several features are implementable with minor code changes. Others were kept in mind when this was built to hopefully ease future development if desired. My notes on current limitations and about how I'd update the tool, below. 

### Configuration
- **Additional Backend support**: To implement, (1) create a new backend-specific, empty template and save in config_backends/, (2) update ALLOW_CHOICE in config_backends.sh to enable selection, and (3) write if ```[[ "$BACKEND" == "newbackend"]]; then``` block, modeled after the ```if... ica``` block. Write credentials to private credentials/ directory to maintain repo organization and retain credentials across runs. (4) The current config.yaml "cloud" field = 'ica'. Take advantage of this to write newbackend into the run.py flow. 

### Initial QC
- **Borderline Sample Quarantine**: Currently, manual review of borderline samples permits either individual pass, fail, or pass all. The flow does not currently permit the user to launch what passes, then restart with quarantined, "I don't want to review these right now, but want to come back to these later", samples. Write code that uses the pass-review-fail lists and config.yaml containing run information to "revisit" these independently of the passing samples.
- **Threshold modification**: If you want to change the QC standards, these are contained entirely within thresholds/thresholds.config. They can be manually updated without any other code modifications if you build your own docker image; the command to do this is provided above. However, the latest published image pulled from docker hub will not (should not) allow these to be edited. If you want to create new metrics to evaluate, this would require adding to thresholds.config AND additional code in thresholds.py to retrieve and evaluate those metrics.
- **Always pass borderline samples**: This is currently configurable but disabled in setup/orchestration.sh. This would mean that if a sample is marked for Review, it would automatically be marked pass, and the user would never be forced to manually evaluate it. This is disabled because if this is desirable, why have a borderline category of samples at all? But! If for some reason this has to be done sometimes, just enable this by editing orchestration.sh, then re-run it to update orchestration.yaml.

### DRAGEN
- **Pipeline selection**: The initial release of this tool is intended to be run with minimal inputs following configuration. It does not allow pipeline selection; it will automatically use DRAGEN_Germline_Whole_Genome_4-3-13. All of the code to enable selection is present. ```no_choice_pipeline = True``` in ica.py disables pipeline selection. 
- **Pipeline parameters**: These are contained entirely within nextflow/nextflow-pipeline.yaml.template. If you want to update run parameters, just edit this template. Like thresholds, this is possible if you build your own image, but not if you pull the lastest published image.
- **Additional pipelines**: If you want to permit additional pipelines to be run, I'd rename the current single template, nextflow/nextflow-pipeline.yaml.template, to match the pipeline, enable pipeline selection (notes above), create additional templates for other pipelines using the same naming convention, then write code to automatically select a pipeline-specific template by name when it's time to populate it and launch (!) on ICA. Maybe the best places- (a) config_bssh_to_ica.yaml would define which pipeline to use and (b) orchestration.yaml would define `no_choice_pipeline`- "T/F: don't ask the user what pipeline they want every time the use the tool".
