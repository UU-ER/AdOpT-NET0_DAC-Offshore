"""
Near-optimal exploration of the DAC model and re-pricing of the near-optimal space
(offshore_markup_from_near_optimal_space.md). The explorer itself is
adopt_net0.wrappers.NearOptimalExplorer; this package sets it up for the DAC model.

Modules, from the model to the results:

- costs: cost groups of the DAC model (K_on, K_mark, K_pipe, ...), DAC cost coefficients,
  cost changes in the input data
- caps: cost caps of the near-optimal region (rising over a range of targets, flat at one
  target) and the choice of epsilon
- variables: exploration variables, units and re-pricing axes
- model_setup: the DAC model on the baseline typical days, baseline design, emission
  constraints, solves and reference costs
- checks: rule 1 checks (extreme designs in the region)
- methods: ORACLE and batch ORACLE runs, re-pricing questions as support directions
- workers: parallel support-function solves for batch ORACLE
- exploration: the three explorations (fixed, rising, target) used by
  main_dac_offshore_explore_near_optimal.py
- repricing: re-pricing of a saved exploration (no model needed)

Verification on a small model (main_dac_offshore_repricing_experiments.py and
main_dac_offshore_repricing_analysis*.py):

- small_model: the 5-node test model, ground-truth runs, rule 2 check, bisection
- analysis: comparison of re-priced questions with the ground truth
- plots: lower edge, offshore capacity against xi, DAC cost scan
"""
