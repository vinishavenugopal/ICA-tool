from dataclasses import dataclass
from typing import List
import sys

@dataclass
class RunPlan:
    stages: List[str]
    run_qc_pre: bool
    run_dragen: bool
    run_qc_post: bool
    run_emedgene: bool
    fresh_config: bool
    note: str = ""

MENU = {
    "0": ("Full run (QC --> DRAGEN --> QC --> Emedgene)",   RunPlan(["pre", "post"],    True,  True,  True,  True, True, note="End-to-end run!")),
    
    "1": ("Initial QC Only",                                RunPlan(["pre"],            True,  False, False, False, True, note="")),
    "2": ("DRAGEN Only",                                    RunPlan(["pre"],            False, True,  False, False, False, note="This will skip initial QC, but still requires that the initial QC was completed.")),
    "3": ("Initial QC + DRAGEN Only",                       RunPlan(["pre"],            True,  True,  False, False, True, note="")),
    
    "4": ("Second QC Only (Post-DRAGEN)",                   RunPlan(["post"],           False,  False, True, False, False, note="You will be prompted to provide information about your DRAGEN run in order for this to occur. Previous steps must have been completed.")),
    "5": ("Emedgene Only",                                  RunPlan(["post"],           False, False, False, True, False, note="This will skip prior steps, but still requires that they were completed previously.")),
    "6": ("Resume after DRAGEN (Second QC + Emedgene)",     RunPlan(["post"],           False,  False, True, True, False, note="You will be prompted to provide information about your DRAGEN run in order for this to occur. Previous steps must have been completed.")),
}

def prompt_for_mode(default: str | int | None = None, *, mymode: str | int | None = None) -> RunPlan:
    # If a default is provided (via `mymode` or `default`), use it.
    chosen = mymode if mymode is not None else default
    if chosen is not None:
        key = str(chosen)
        if key not in MENU:
            raise ValueError(f"Invalid mode '{chosen}'. Valid options are: {', '.join(MENU.keys())}.")
        return MENU[key][1]

    if not sys.stdin.isatty():
        raise RuntimeError("Interactive mode requires a TTY. Run with -it in Docker and/or check the docker-compose.yml.")

    print("\n| -*-*-*- Modes available -*-*-*- |")
    for k, (label, _) in MENU.items():
        print(f"  {k}) {label}")

    while True:
        choice = input("Enter number: ").strip()
        if choice in MENU:
            plan = MENU[choice][1]
            print(f"\nSelected: {MENU[choice][0]}\n")
            return plan
        print("Invalid selection. Please choose a number above.")

# Example
def testtesttest():
    mode = prompt_for_mode()

    if mode.run_qc_pre:
        print("Running initial QC...")

    if mode.run_dragen:
        print("Running DRAGEN...")

