"""
Run folders Run_1, Run_2, ... in the results folder, documented in <results folder>/runs.csv
(one row per run: run, date, script, git commit and the settings of the run), which opens
in Excel with the columns split. The settings are also written to Run_<n>/run_settings.json.

Each call of a script is one run (results in Run_<n>/<climate year>/<scenario>), the tasks
of a SLURM array job share one run. Runs that need a baseline (emission targets,
near-optimal exploration) take it from --baseline_run, default: the
latest baseline run with the same settings.
"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import pandas as pd

RUNS_CSV = "runs.csv"


def _git_commit():
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True,
            cwd=Path(__file__).resolve().parent,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def new_run(save_path, settings):
    """
    Creates the next run folder save_path/Run_<n> and documents it in save_path/runs.csv

    :param save_path: results folder
    :param dict settings: settings of the run (columns of runs.csv)
    :return: run folder
    """
    save_path = Path(save_path)
    save_path.mkdir(parents=True, exist_ok=True)
    numbers = [int(p.name[4:]) for p in save_path.glob("Run_*") if p.name[4:].isdigit()]
    n = max(numbers, default=0) + 1
    while True:
        run_root = save_path / f"Run_{n}"
        try:
            run_root.mkdir()  # fails if a parallel job took this run
            break
        except FileExistsError:
            n += 1

    row = {
        "run": run_root.name,
        "date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "script": Path(sys.argv[0]).name,
        "commit": _git_commit(),
        **settings,
    }
    (run_root / "run_settings.json").write_text(json.dumps(row, indent=2, default=str))

    runs_path = save_path / RUNS_CSV
    runs = read_runs(save_path) if runs_path.exists() else pd.DataFrame()
    runs = pd.concat([runs, pd.DataFrame([{name: _cell(value) for name, value in row.items()}])],
                     ignore_index=True)
    write_runs(runs, runs_path)
    print(f"Run {run_root.name}, documented in {runs_path}")
    return run_root


def _cell(value):
    """Value of runs.csv: lists as "a, b", dicts as "key: value, ..." """
    if isinstance(value, (list, tuple, set)):
        return ", ".join(str(v) for v in value)
    if isinstance(value, dict):
        return ", ".join(f"{k}: {v}" for k, v in value.items())
    return value


def write_runs(runs, runs_path):
    # "sep=;" in the first line: Excel splits the columns on ";" with any regional setting
    # (with a byte order mark Excel would ignore it, therefore plain utf-8)
    with open(runs_path, "w", encoding="utf-8", newline="") as f:
        f.write("sep=;\n")
        runs.to_csv(f, sep=";", index=False, lineterminator="\r\n")


def read_runs(save_path):
    """runs.csv of the results folder save_path"""
    runs_path = Path(save_path) / RUNS_CSV
    with open(runs_path, encoding="utf-8") as f:
        has_sep_line = f.readline().startswith("sep=")
    # as text, so that the values are written back unchanged (no 1995 -> 1995.0)
    return pd.read_csv(runs_path, sep=";", skiprows=1 if has_sep_line else 0, dtype=str,
                       keep_default_na=False)


def run_settings(args, **settings):
    """Settings of a run in runs.csv: global settings, arguments of the script and settings"""
    from dac_offshore.global_vars import CO2_PRICE, GAS_PRICE, TEST

    return {
        "test": TEST,
        "co2_price": CO2_PRICE,
        "gas_price": GAS_PRICE,
        **{name: value for name, value in vars(args).items() if name not in ("task_id", "run", "run_on")},
        **settings,
    }


def job_run(save_path, settings, run=None):
    """
    Run of a script call: the existing run save_path/<run> if given, the same run for all
    tasks of a SLURM array job (and all scripts of the job), a new run otherwise

    :return: run folder
    """
    save_path = Path(save_path)
    if run is not None:
        run_root = save_path / run
        if not run_root.is_dir():
            raise FileNotFoundError(f"Run {run_root} does not exist")
        return run_root

    job_id = os.environ.get("SLURM_ARRAY_JOB_ID")
    if job_id is None:
        return new_run(save_path, settings)

    # the first task creates the run, the others read its name from the marker file
    marker = save_path / ".slurm_jobs" / job_id
    marker.parent.mkdir(parents=True, exist_ok=True)
    try:
        open(marker, "x").close()
    except FileExistsError:
        for _ in range(600):
            name = marker.read_text().strip()
            if name:
                print(f"Run {name} of SLURM job {job_id}")
                return save_path / name
            time.sleep(1)
        raise TimeoutError(f"No run of SLURM job {job_id} in {marker}")
    run_root = new_run(save_path, {"slurm_job": job_id, **settings})
    marker.write_text(run_root.name)
    return run_root


def baseline_run(save_path, run, script, **settings):
    """
    Folder of the baseline run: save_path/<run> if given, otherwise the latest run of the
    baseline script with these settings in runs.csv
    """
    save_path = Path(save_path)
    if run is not None:
        run_root = save_path / run
        if not run_root.is_dir():
            raise FileNotFoundError(f"Baseline run {run_root} does not exist")
        return run_root

    if not (save_path / RUNS_CSV).exists():
        raise FileNotFoundError(f"No {RUNS_CSV} in {save_path}, run {script} first")
    runs = read_runs(save_path)
    is_baseline = runs["script"] == script
    for name, value in settings.items():
        column = runs[name] if name in runs else pd.Series("", index=runs.index)
        is_baseline &= column == str(_cell(value))
    if not is_baseline.any():
        raise FileNotFoundError(f"No run of {script} with {settings} in {save_path / RUNS_CSV}")
    run_root = save_path / runs.loc[is_baseline, "run"].iloc[-1]
    print(f"Baseline run {run_root.name} ({script}, {settings})")
    return run_root


BASELINE_SCRIPT = "main_dac_offshore_run_baseline_emissions.py"


def find_baseline_run(save_path, run, typical_days, td_method, extreme_periods):
    """Folder of the baseline run (--baseline_run) or the latest one with the same typical days"""
    from dac_offshore.global_vars import TEST

    settings = {"test": TEST, "typical_days": typical_days}
    if typical_days:
        settings.update(td_method=td_method, extreme_periods=extreme_periods)
    return baseline_run(save_path, run, BASELINE_SCRIPT, **settings)


def add_run_arguments(parser, baseline=False):
    parser.add_argument("--run", type=str, default=None,
                        help="add the results to this existing run (e.g. Run_3), default: new run")
    if baseline:
        parser.add_argument("--baseline_run", type=str, default=None,
                            help="run of the baseline (e.g. Run_2), default: the latest baseline "
                                 "run with the same settings in runs.csv")
