# Re-pricing the near-optimal space with batch ORACLE: what we did, what we found

*A readable companion to [near_optimal_batch_report.md](near_optimal_batch_report.md) (technical report) and [near_optimal_batch_learnings.md](near_optimal_batch_learnings.md) (what went wrong and what we learned). All numbers come from the small 5-node test model (1 typical day, climate year 1995). They show how the method behaves; they are **not** results for the North Sea system.*

---

## 1. The question

Our North Sea runs assume that an offshore DAC unit costs the same as an onshore one. Nobody knows if that is true: offshore could be more expensive (platforms, marine O&M) or cheaper (reused platforms, no land). The same uncertainty applies to pipeline costs and to the cost of DAC itself.

Instead of re-running the model for every cost assumption, we explore the **near-optimal space** once: all designs that cost at most a little more than the optimum. We then **re-price** those designs for any cost assumption, with no new model runs.

An earlier round showed that this works, with two weaknesses:

1. **Bounds too coarse.** Exploring a whole range of capture targets at once made the bounds 123–540 M€/yr wide. The onshore/offshore difference we want to resolve is 34 M€/yr.
2. **Fragile numerics.** The exploration method, ORACLE, was numerically fragile: its cuts were wrong in more than 90 % of iterations and had to be repaired with extra solves.

This round tests the two fixes proposed then:

- **one exploration per capture target**, and
- **batch ORACLE**, a different exploration method of the same package that needs no dual values and solves several problems in parallel.

**Short answer:** both work. All three explorations converged in 5–7 minutes. Wherever the method said "exact", the answer matched direct re-optimisation to within 0.15 M€/yr. The bounds are now 2.6–7.7 M€/yr wide, fine enough to resolve the siting question. ORACLE's numerical problems did not occur.

---

## 2. The key idea: a cost change is a straight line

A cost change doesn't change *which* systems are possible, only what they cost. For a design $d$ with system cost $C(d)$ at parity and offshore DAC cost $K_{\text{mark}}(d)$, an offshore markup $\xi$ gives

$$
C_\xi(d) \;=\; C(d) \;+\; (\xi - 1)\, K_{\text{mark}}(d).
$$

Every design's cost is a **straight line in $\xi$**. The same holds for pipelines ($\pi$), all DAC ($\kappa$), or several factors at once:

$$
C_\varphi(d) \;=\; C(d) + \sum_k (\varphi_k - 1)\, K_k(d).
$$

In the model DAC costs are linear in capacity, $K_{\text{mark}} = a\,S_{\text{off}}$, with $a = 841$ €/yr per t/yr at every node.

Take the cheapest system for each amount of offshore DAC $x$: this is the **lower edge** $C_1(x)$. Re-pricing adds $(\xi-1)\,a\,x$, which **tilts** that curve. The optimum is wherever the tilted curve is lowest:

![Tilting the lower edge](near_optimal_batch_figs/explainer/fig_tilt.png)

*Small model at the lowest target (direct runs with offshore capacity fixed), shown relative to the all-onshore system.*

- **At parity** the curve is almost flat: all-offshore is only 34 M€/yr cheaper than all-onshore.
- **A markup of about 10 %** cancels that advantage, so everything moves onshore.
- **Much cheaper offshore** changes nothing at first, because the target only needs about 0.44 Mt of capacity and more would sit idle. Only below $\xi \approx 0.32$ does it pay to oversize offshore DAC.

Break-even points are just slopes of this curve. The first offshore unit is worth building as long as

$$
\xi \;<\; \xi_{\text{first}} \;=\; 1 + \frac{-\,C_1'(0)}{a} \;=\; 1 + \frac{83}{841} \;\approx\; 1.099 .
$$

---

## 3. The near-optimal region and how it is approximated

At one capture target $q$, the **region** is every feasible design with removal at least $q$ and with cost below a cap:

$$
C(d) \;\le\; C_{\text{ref}} + (1+\varepsilon)\,\Delta C^*(q), \qquad \Delta C^*(q) = C^*(q) - C_{\text{ref}} .
$$

In words: *at most a fraction $\varepsilon$ more than the optimum, counting only the cost that DAC adds to the system.*

The region is a convex set in five dimensions: cost, onshore DAC, offshore DAC, pipeline cost and curtailment. Both methods squeeze it from two sides:

![Inner and outer approximation](near_optimal_batch_figs/explainer/fig_oracle.png)

- **Inner approximation:** the convex hull of designs actually found. Each corner is a real system, so its cheapest point under new prices is an **upper bound (UB)**.
- **Outer approximation:** cuts guaranteed to contain the whole region. Its cheapest point is a **lower bound (LB)**.

The true re-priced optimum over the region is always in $[\text{LB}, \text{UB}]$.

### When is re-pricing exact?

Re-optimising can only pick a design that was already feasible. So the question is only whether the new winner is inside the region:

- **Rule 1 (check beforehand).** For a cost increase, the region must contain the feasible design that uses **least** of that cost. For a decrease, the one that uses **most** of it. If so, every change in that direction is exact.
- **Rule 3 (check afterwards).** If the best design in the region doesn't touch the cost cap, the result is exact. If it does, the true optimum may lie outside, and the result is flagged **conservative**.

![Rule 3](near_optimal_batch_figs/explainer/fig_rule3.png)

*Lines of equal re-priced cost have slope $(1-\xi)\,a$. The re-priced cost of a design is where its line meets $x = 0$. Left: at ξ = 1.3 the best design is well below the cap, so the result is exact. Right: at ξ = 0.2 the true optimum lies above the cap, the region's best design is stuck at the cap corner, and the result is flagged conservative. (Drawn with the cap of the earlier ε = 0.286 run.)*

---

## 4. Fix 1: one exploration per capture target

The accuracy of the approximation is a fraction `tol` of each axis's length. Over a range of targets the cost axis spans billions, so 5 % of it is 123–540 M€/yr. *A ruler with a mark every metre can't measure a millimetre.*

At one target the cost axis only runs from the optimum to the cap, so its length is $\varepsilon\,\Delta C^*(q)$:

$$
\delta \;=\; \text{tol}\cdot \varepsilon\,\Delta C^*(q) .
$$

**Choosing ε per target.** It must be large enough to contain the extreme designs that rule 1 needs:

![Gaps of the extreme designs](near_optimal_batch_figs/explainer/fig_gaps.png)

- **All-onshore** costs only 2–6 % more than the optimum, so it is easy to include (needed for $\xi > 1$).
- **Most-offshore** (all platforms full, partly idle) costs **95 %** more at the lowest target, but only 4 % in the middle and nothing at the highest target.
- We therefore set ε = 1.5 × the all-onshore gap at the lowest target (0.091), and 1.5 × the larger of both gaps at the other two (0.059 and 0.035). At the lowest target, cheaper offshore is left to rule 3.

**Result:** cost ranges of 52–86 M€/yr and bounds of **2.6–7.7 M€/yr**, 16–47× tighter than before:

![Bound widths](near_optimal_batch_figs/explainer/fig_delta.png)

*The black bars show what is needed to resolve the onshore/offshore choice (¼ of the gap). The achieved values (diamonds) are below them at all three targets.*

**What we give up:** how the answers change *between* targets. Each target needs its own exploration.

---

## 5. Fix 2: batch ORACLE

The two methods ask different questions in each iteration:

![ORACLE step vs batch step](near_optimal_batch_figs/explainer/fig_two_methods.png)

- **ORACLE** asks a hard question: *"where is the biggest hole between inner and outer approximation, and which design is closest to it?"* It builds the cut from **dual values**. On our model these were wrong in more than 90 % of iterations, and every iteration is one solve after another.
- **Batch ORACLE** asks an easy question, several times at once: *"what is the most extreme design in direction $w$?"* That is an ordinary optimisation:

$$
h(w) \;=\; \max_{z \,\in\, \text{region}} \; w^\top z .
$$

The answer $z$ is a new corner of the inner approximation. The cut $w^\top z \le h(w)$ is valid automatically, because nothing in the region goes further in that direction. No duals are needed, and the $k$ questions of one iteration run **in parallel**: here on 4 worker processes, each holding its own copy of the model.

### Putting our own questions into the batch

A re-pricing question *is* a direction. "Cheapest design under the new prices" means "most extreme design in direction $-(C + (\xi-1)K_{\text{mark}})$". So before the exploration starts, we hand it our questions: ξ ∈ {0.5, 0.8, 1.2, 1.5, 2.0}, π ∈ {0.5, 1.5} and κ ∈ {0.5, 0.8}.

- Each of these is then answered **exactly** over the region.
- Each answer also improves the approximation for every other question.

### One thing to know about when it stops

Batch ORACLE stops when 1000 *randomly drawn* directions all have a gap below `tol`. That is a statistical test, not a guarantee: the worst corner can still be further away.

After each run we computed the true worst-case distance once with ORACLE's exact problem, which took 3–4 s. It was **0.051, 0.090 and 0.086**, up to 1.8× the target of 0.05:

![Convergence](near_optimal_batch_figs/convergence_batch.png)

*Lines: the largest sampled gap per iteration (what batch ORACLE stops on). Diamonds: the certified worst case at the end.*

All bounds in this document use the certified value. **Lesson:** always compute it at the end and report it.

---

## 6. Results

### Offshore capacity against markup, at the three targets

![Offshore capacity vs markup](near_optimal_batch_figs/offshore_vs_xi_batch.png)

*Blue line: re-priced optimum, flagged exact. Red dashed: flagged conservative. Orange dots: direct re-optimisation. Shaded band: designs within 10 M€/yr of the optimum, i.e. how much freedom of choice is left.*

- **Every direct run lies on the re-priced line.**
- **Lowest target:** offshore stays at 0.44 Mt for ξ between about 0.32 and 1.1, then drops to zero. Below 0.32 the true optimum oversizes offshore DAC beyond what the small region contains, and the method flags this as conservative.
- **Middle target:** offshore is at 1.1 Mt, filling up to 1.2 Mt (all three platforms) when offshore is much cheaper. Here the most-offshore design is inside the region, so rule 1 says this is exact. There is no direct run below ξ = 0.4 at this target to confirm it.
- **Highest target:** offshore is full at 1.2 Mt up to ξ ≈ 1.05, and zero above about 1.1.

### Accuracy, question by question, against the earlier ORACLE run

![Accuracy per question](near_optimal_batch_figs/accuracy_batch_vs_oracle.png)

*Error of the upper bound against the direct run, for every question that both methods answered. Smaller is better.*

- **Overall:** 54 comparisons, with no case where the method said "exact" and was wrong. The largest error where it said "exact" is 0.15 M€/yr.
- **Compared with ORACLE:** batch is equal or better on 24 of the 26 shared questions.
- **The two exceptions** are the conservative cases at the lowest target (ξ = 0.2 and 0.3). The smaller region there makes the upper bound worse: 21 against 4 M€/yr at ξ = 0.2. That is the price of the smaller ε, and the method warns about it.

### Break-even and lower edge

![Lower edge](near_optimal_batch_figs/lower_edge_qmin_batch.png)

The inner edge of the one-target exploration lies on the direct runs. It gives $\xi_{\text{first}} = 1.0987$; bisection with direct runs gives 1.0984–1.0992. The earlier range exploration gave 1.093.

### Cheaper DAC

![DAC cost scan](near_optimal_batch_figs/dac_cost_scan_qmin_batch.png)

As before, DAC isn't oversized in the small model until DAC costs fall to about a third: κ* ≈ 0.32, where the direct runs put it between 0.2 and 0.4. Below that the result is flagged conservative, correctly. With one typical day there is little curtailed power to absorb.

### Speed

| | ORACLE, range of targets | Batch, one target each |
|---|---|---|
| explorations | 1 | 3 |
| model solves | 116 | 83 + 107 + 107 |
| exploration time | 961 s | 171 + 266 + 247 s |
| bound width δ | 123 M€/yr | 2.6 / 7.7 / 7.0 M€/yr |

The parallel solves ran 3.2–3.4× faster than one after another on 4 workers. The rest of the time is spent sampling directions (about 5 s per iteration) and in the serial setup. On the full model, where one solve takes minutes or more, the speed-up should get close to the number of workers.

---

## 7. What went wrong on the way

- **Without crossover, the solver was occasionally inaccurate.**
  - One support solve came back slightly below a design already known to be in the region. The package correctly refused the resulting cut and stopped.
  - **Fix:** a support value can never be below the best known design in that direction, so it is raised to that value (37 small corrections across the three runs).
  - A tight rule-1 solve also failed without crossover. With crossover everything worked, at about twice the solve time.
- **The sampled stopping test was optimistic** (section 5).
- **The probabilistic method of the old script had to be removed.** Its function no longer exists in the new version of the package. ORACLE and batch ORACLE both run.

---

## 8. What this means for the full model

| | Recommendation |
|---|---|
| Setup | One exploration per target and climate year: `--cap target --method batch --queue default`. |
| ε | 1.5 × the all-onshore gap. Include the most-offshore design only where it is cheap. |
| Questions | Queue every question the paper needs (ξ grid, π, κ). They are answered exactly, and the exploration adds the freedom of choice around each answer. |
| Accuracy | Compute the certified distance at the end, and report UB − LB per question. |
| Numerics | Keep crossover, or test whether the support-value floor alone suffices. Check `support_corrections`. |
| Speed | 4 workers, plus 1 copy for the main process: check memory. Moving the setup solves into the worker pool is the next easy gain. |
| Offshore much cheaper at low targets | Still needs a few direct runs where rule 3 flags conservative. |

---

## Glossary

| Symbol | Meaning |
|---|---|
| $\xi$, $\pi$, $\kappa$ | cost factors: offshore DAC markup, CO₂ pipelines, all DAC (1 = input data) |
| $C(d)$ | system cost of design $d$ at parity (`var_npv`, €/yr) |
| $K_{\text{mark}}$, $K_{\text{pipe}}$ | cost of offshore DAC and of pipelines in design $d$ |
| $a$ | annualised DAC cost per unit capacity: 841 €/yr per t/yr |
| $q$, $C^*(q)$, $\Delta C^*(q)$ | capture target; optimal cost there; its increase over the no-DAC system |
| $\varepsilon$ | allowed extra cost, relative to $\Delta C^*$ |
| $C_1(x)$ | lower edge: cheapest system with offshore capacity $x$ |
| $h(w)$ | support function: the furthest the region reaches in direction $w$ |
| LB / UB | lower / upper bound on the re-priced optimum (outer / inner approximation) |
| tol, δ | tolerance as a fraction of each axis; the resulting bound width on the cost axis |

*Concept figures: `near_optimal_batch_figs/explainer/make_explainer_figs.py`. Result figures: `main_dac_offshore_repricing_analysis_batch.py`.*
