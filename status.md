# Status

As of 2026-12-23, branch `near-optimal-batch` (rebased onto `main`).

## Runs done

Results of the runs of 26–30 Nov 2026 (old run naming, before `runs.csv`), downloaded to
`A:\ResearchData\DAC offshore\runs\20261127-results\results`:

| Run folder | Time resolution | Baselines | Emission targets |
|---|---|---|---|
| `2040_1` | full year | 3 (1995, 2008, 2009) | 36 (2, 4, 6, 8 Mt × DAC, Onshore_DAC_only, Offshore_DAC_only × 3 climate years) |
| `2040_1_M1_Extreme_10` | 10 typical days, method 1, extreme periods | 3 | 36 |
| `2040_1_M1_Extreme_20` | 20 typical days, method 1, extreme periods | 3 | 36 |
| `2040_1_M1_Extreme_40` | 40 typical days, method 1, extreme periods | 3 | 36 |

**Checks (2026-12-23):**

- **Complete:** every run has 3 baselines and all 36 emission targets (156 solves in total).
- **Solver status:** 151 solves are `optimal`. 5 have status `other`, but each has gap 0
  (lb = ub) and meets its target, so they are usable:
  - Extreme_20, 1995: DAC 2 Mt, Offshore_DAC_only 2 Mt, Offshore_DAC_only 6 Mt
  - Extreme_20, 2008: Onshore_DAC_only 2 Mt
  - Extreme_40, 1995: DAC 2 Mt

  Their solver logs show the reason, probably a numerical warning in barrier.
- **Emission data is up to date:** all 12 files in `dac_offshore/emission_data`
  (`baseline_emissions_test_False_cy<year>[_M1_Extreme_<N>].json`) equal the positive
  emissions of the corresponding baseline in these runs, to rounding (relative difference
  ≤ 2e-16).
- **Code and data since the runs:** the wind data fixes (generic production 1995, power
  curve of the IEA turbine, onshore wind 2008/2009; authored 25–26 Nov, before 12:32 on
  26 Nov) and the offshore wind CAPEX (13 Nov) predate the runs. Later changes do not
  change the model: garbage collector, `THREADS`, run folders, test settings in
  `ModelApi`, near-optimal code.
- **Not checked:** whether the input data on Euler (`dac_offshore/input_data`, not in git)
  was regenerated after the wind fixes before the runs. Check on Euler:
  `find dac_offshore/input_data -name "*.csv" ! -newermt "2026-11-26 12:32" | head` lists
  input files older than the last wind fix (should list none). If it lists files, rerun
  `main_dac_offshore_create_input_data.py` before the new runs. The local
  copy of the input data is older (9 Nov) and was used for the small-model verification
  only.

**So:** the baseline and emission-target runs are complete and consistent with the
emission data, as far as can be checked from the results. They are valid for the current
model code, if the Euler input data had the wind fixes.

## Near-optimal exploration

- **Method:** one exploration per capture target with batch ORACLE (`--cap target
  --method batch`). Verified on a 5-node model against 54 direct runs: no violations,
  error ≤ 0.15 M€/yr where flagged exact (`Claude outputs/near_optimal_batch_report.md`).
- **Code:** in `dac_offshore/near_optimal/`, Euler job `euler/05_near_optimal_target.sh`.
  Settings and reasons: `dac_offshore/near_optimal/README.md`.
- **Not run yet** on the full model.

## Next steps

**Fast start of the near-optimal job (2026-12-23):** with an old baseline run as third argument
of `euler/05_near_optimal_target.sh`, the reference costs come from
`dac_offshore/emission_data/references_cy<year>_2040_1_M1_Extreme_20.json` (written by
`main_dac_offshore_references_from_runs.py` from the old Summary files), the optimum is the first
explorer solve, only the 4 maxima of the bounds are solved and the rule 1 checks are off: 5
serial solves before the batches instead of 34, with all cpus. Note: with the rule `on`, ε is
small for some targets (2009, 2 Mt: all-onshore gap 0.7 % of ΔC*, ε = 0.011; 2008, 2 Mt: 0.03 %).

The 20-typical-day runs (baseline and emission targets) are rerun with the current code
in the new run structure (`runs.csv`); the near-optimal jobs then find the baseline there.
Full resolution, 10 and 40 typical days are not rerun.

1. **Setup on Euler:** `git pull`, then `bash euler/00_setup.sh` (installs pyoNearOpt at
   `fdfc614`; needs SSH access to the private repository).
2. **Input data:** `python main_dac_offshore_create_input_data.py` (in the venv), once, and
   again after any change to the clean data. This also makes sure that the wind fixes are
   in the input data, so the date check above is not needed.
3. **Rerun the 20-typical-day runs.** The old ones took about 6 min per baseline and
   18–43 min per emission target, so less time than the full-resolution defaults is enough:
   ```
   sbatch --time=1:00:00 euler/01_baseline.sh 20
   sbatch --dependency=afterok:<job id> --time=2:00:00 euler/03_emission_target.sh 20
   ```
   Compare with the old runs: the baseline emissions should equal
   `emission_data/baseline_emissions_test_False_cy<year>_M1_Extreme_20.json` and the costs
   the `Summary.xlsx` of `2040_1_M1_Extreme_20` (otherwise code or input data changed).
   `sacct -j <job id> --format=JobID,Elapsed,MaxRSS` of the emission-target tasks gives the
   memory of one model copy, which sets the memory of the near-optimal jobs.
4. **Pilot of the near-optimal exploration, one target:**
   `sbatch --dependency=afterok:<job id of the baseline> --array=0 euler/05_near_optimal_target.sh 2009 20`
   (2 Mt, climate year 2009, 20 typical days, 4 workers). Check time and memory with
   `sacct -j <job id> --format=JobID,Elapsed,MaxRSS`, and the run: `stop_reason`,
   `support_corrections`, `epsilon_gaps` in `exploration_info.json`. The log also says
   whether the baseline design in the DAC model costs the same as the baseline run (warning
   `Baseline cost in the DAC model differs from the baseline run` if not).
5. **The other targets** (4, 6, 8 Mt): `--array=1-3`, with 8 workers
   (`--cpus-per-task=36`) if the memory of the pilot allows.
6. **Analysis:** download, compute the certified distance, re-price (ξ, π, κ).
   Afterwards climate years 1995 and 2008 as a sensitivity.

The typical-day settings of the jobs (method 1, extreme periods on) are those of the old
`M1_Extreme` runs, so the reruns are directly comparable with `2040_1_M1_Extreme_20`. The old
baseline could also be reused without a rerun (third argument of `euler/05_near_optimal_target.sh`:
`sbatch --array=0 euler/05_near_optimal_target.sh 2009 20 2040_1_M1_Extreme_20`).
