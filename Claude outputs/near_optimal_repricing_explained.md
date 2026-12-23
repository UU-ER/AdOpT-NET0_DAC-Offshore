# Re-pricing the near-optimal space: what we did, what we found

*A readable companion to [near_optimal_repricing_report.md](near_optimal_repricing_report.md) (the full technical report) and [near_optimal_repricing_learnings.md](near_optimal_repricing_learnings.md) (the log of everything that went wrong). All numbers come from the small 5-node test model (1 typical day, climate year 1995). They show how the method behaves; they are **not** results for the North Sea system.*

---

## 1. The question in one paragraph

Our North Sea runs assume that an offshore DAC unit costs the same as an onshore one. Nobody knows if that is true. Offshore could be more expensive (platforms, marine O&M) or cheaper (reused platforms, no land cost). The same goes for pipeline costs and the cost of DAC itself. The obvious way to study this is to re-run the model for every cost assumption. The idea we tested is cheaper: **run one near-optimal exploration at parity, then "re-price" the designs it found for any cost assumption, with no new model runs.** The question was whether that works, and when the answer is exact rather than an approximation.

**Short answer:** it works on the small model. Wherever the method said "exact", the result matched direct re-optimisation to within 0.2 M€/yr. Wherever it said "conservative", it was right to warn. Getting there took four fixes to the method. The spec note was also wrong in a few places, and the optimiser (ORACLE) is numerically fragile on the unscaled model.

---

## 2. The key idea: a cost change is a straight line

A cost change does not change **which** systems are possible. It only changes what they cost. If offshore DAC becomes 30 % more expensive, every design that was feasible before is still feasible; it just has a different price tag.

The price tag changes in a very simple way. Let

- $d$ be a design (all capacities, pipelines and the hourly operation),
- $C(d)$ its system cost at today's (parity) prices,
- $K_{\text{mark}}(d)$ the part of that cost that is offshore DAC (annualised CAPEX + fixed O&M),
- $\xi$ the offshore markup: $\xi = 1.3$ means offshore costs 30 % more, $\xi = 0.8$ means 20 % less.

Then the cost of the same design after the change is

$$
C_\xi(d) \;=\; C(d) \;+\; (\xi - 1)\, K_{\text{mark}}(d).
$$

For every design this is a **straight line in $\xi$**: it passes through $C(d)$ at parity, and its slope is how much offshore DAC the design contains. Designs without offshore DAC don't move at all.

The same works for any group of costs, each with its own factor: pipelines ($\pi$), all DAC ($\kappa$), or several at once:

$$
C_\varphi(d) \;=\; C(d) \;+\; \sum_k (\varphi_k - 1)\, K_k(d).
$$

In our model DAC costs are exactly linear in capacity: $K_{\text{mark}} = a \cdot S_{\text{off}}$ and $K_{\text{on}} = a \cdot S_{\text{on}}$, with $a = 841$ €/yr per t/yr of capacity, the same at every node. So "how much offshore DAC" and "how much offshore cost" are the same axis.

### What this looks like on real numbers

Take the cheapest possible system for each amount of offshore DAC $x$. This curve is the **lower edge** $C_1(x)$. Re-pricing adds $(\xi - 1)\,a\,x$ to it, which **tilts** the curve: upwards for $\xi > 1$, downwards for $\xi < 1$. The optimum is wherever the tilted curve is lowest.

![Tilting the lower edge](near_optimal_repricing_figs/explainer/fig_tilt.png)

*Each line is the small model's lower edge at the lowest target, re-priced for one value of ξ and shown relative to the all-onshore system. Dots mark the cheapest point.*

How to read it:

- **At parity (grey dashed)** the curve is almost flat up to 0.44 Mt. That is the "siting hardly matters" finding: all-offshore is only 34 M€/yr cheaper than all-onshore, about 6 % of the DAC bill.
- **At ξ = 1.1** the tilt has cancelled that 34 M€/yr advantage: 0 and 0.4 Mt now cost almost the same. A little more markup and everything goes onshore.
- **At ξ = 0.6** offshore is much cheaper, but the optimum **doesn't move** from 0.44 Mt. The target only needs about 0.44 Mt of capacity. More capacity would sit partly idle, and paying even 60 % for idle hardware doesn't pay off.
- **At ξ = 0.2** idle capacity is cheap enough, so the optimum moves to 0.8 Mt. DAC is oversized and runs flexibly.

**The break-even formulas are just slopes of this curve.** The first offshore unit is worth building as long as the saving it brings is larger than its markup:

$$
\xi_{\text{first}} \;=\; 1 + \frac{-\,\text{slope of } C_1 \text{ at } x = 0}{a}
\;=\; 1 + \frac{83 \text{ €/t}}{841 \text{ €/t}} \;\approx\; 1.099 .
$$

Bisection with direct runs gives 1.0984–1.0992. Similarly, going beyond 0.44 Mt costs 572 €/t per year at parity, so it pays only for $\xi < 1 - 572/841 \approx 0.32$, which is what the direct runs show.

---

## 3. Why we need the near-optimal space, not just the optimum

If we only had the parity optimum, we could keep its design fixed and add the markup. That always **overestimates** the cost, because the system isn't allowed to adapt (move DAC onshore, add a pipeline, change the grid). The near-optimal space is the **menu of alternatives**: every design that costs at most a little more than the optimum. Re-pricing picks the cheapest item on the menu under the new prices.

### The region

The menu is the **near-optimal region**: all feasible designs with removal between $Q_{\min}$ and $Q_{\max}$ and with cost below a cap. Because the optimal cost grows with the removal target, the cap rises with it:

$$
C(d) \;\le\; C_{\text{ref}} + (1 + \varepsilon)\, L\big(Q(d)\big),
$$

where $C_{\text{ref}}$ is the cost without DAC and $L(Q)$ is the straight line through the DAC-related cost increase $\Delta C^*(Q) = C^*(Q) - C_{\text{ref}}$ at $Q_{\min}$ and $Q_{\max}$. In words: **a design is "near-optimal" if its DAC-related cost is at most $(1+\varepsilon)$ times the optimal one.** With $\varepsilon = 0.286$, that means "at most 28.6 % more expensive than the optimum, counting only what DAC adds to the system".

### How ORACLE approximates it

The region is a convex set in six dimensions (cost, removal, onshore DAC, offshore DAC, pipeline cost, curtailment). We can't write it down, so ORACLE squeezes it from two sides:

![Inner and outer approximation](near_optimal_repricing_figs/explainer/fig_oracle.png)

- **Inner approximation (blue):** the convex hull of the designs actually found. Each corner is a real, near-optimal system, so the cheapest point of the inner hull under new prices is a cost we **can achieve**. That gives an **upper bound (UB)** on the true re-priced optimum.
- **Outer approximation (orange):** a set of linear cuts that is guaranteed to contain the whole region. Its cheapest point is **at least as cheap** as anything in the region, so it gives a **lower bound (LB)**.
- ORACLE adds designs and cuts until the two are within a tolerance `tol` of each other, measured as a fraction of each axis's range.

So every re-priced number comes as a bracket $[\text{LB}, \text{UB}]$, and the true re-priced minimum over the region lies inside it.

---

## 4. When is re-pricing exact?

The worry: "if we re-optimised with the new costs, the system would change completely. Isn't re-pricing only an approximation?"

No. A cost change doesn't change the constraints, so re-optimising can only pick a design that was **already feasible**. The only question is whether the new winner $d_\xi$ is **inside the region we explored**. If it is, re-pricing gives the same answer as re-optimising. If it isn't, re-pricing overestimates the cost and the answer is conservative.

### Rule 1 (check beforehand): the extreme design must be in the region

The winner is at least as cheap as any other design $d$ after the change. Rearranged, its cost **at parity** is

$$
C(d_\xi) \;\le\; C(d) + (\xi - 1)\big(K(d) - K(d_\xi)\big).
$$

Now choose $d$ cleverly:

- **Cost increase ($\xi > 1$):** take $d$ = the design with the **least** of that cost (for offshore: all-onshore, $d_{\text{on}}$). Then $K(d) - K(d_\xi) \le 0$, so $C(d_\xi) \le C(d_{\text{on}})$.
- **Cost decrease ($\xi < 1$):** take $d$ = the design with the **most** of it (for offshore: as much offshore as possible, $d_{\text{offmax}}$). Again $C(d_\xi) \le C(d)$.

In both cases the winner was no more expensive at parity than the extreme design. So **if the extreme design is in the region, the winner is too, for every size of change in that direction.**

*Intuition:* the extreme design is the one that profits most from the price change. The winner has to beat it, so it can't have been more expensive than it to begin with.

### Rule 3 (check afterwards): is the cap binding?

This one works for any change. After re-pricing, look at the best design in the region. **If it doesn't touch the cost cap, the result is exact.** The region is convex and the re-priced cost is linear, so if the best point isn't pressed against the cap, removing the cap wouldn't let you find anything cheaper.

The picture makes this concrete. Lines of equal re-priced cost are straight lines with slope $(1-\xi)\,a$ in the (offshore capacity, parity cost) plane. The re-priced cost of a design is where its line hits $x = 0$. The re-priced optimum is the lowest such line that still touches a feasible design:

![Rule 3 on the small model](near_optimal_repricing_figs/explainer/fig_rule3.png)

*Small model at the lowest target, ε = 0.286. Dark blue: the near-optimal region. Light blue: feasible designs above the cap.*

- **Left, ξ = 1.3:** the best design is all-onshore, well below the cap. Cap not binding, so the result is exact: 4613 M€/yr, the same as the direct run.
- **Right, ξ = 0.2:** the line now slopes steeply upward, and the true optimum (0.79 Mt offshore) sits **above** the cap. The region's best design is stuck at the cap corner (0.72 Mt). Cap binding, so it is flagged conservative: 4259 against a true 4253 M€/yr. The flag was right.

### If no rule holds

Re-pricing then gives an upper bound: the system reacts *at least* as strongly as the region suggests, possibly more. Widen ε, or do a few direct runs.

---

## 5. What we tested

### The small model

Five nodes chosen to keep a real siting decision:

| Node | Role |
|---|---|
| NL_F | offshore, CO₂ storage + wind: cheapest DAC site |
| NL_D | offshore, CO₂ storage, no wind |
| NL_A | offshore, no storage: needs a pipeline |
| NL2 | onshore, 74 km pipeline to NL_D |
| NL1 | onshore, needs NL1 → NL2 → NL_D |

At parity DAC fills the sites in the order NL_F → NL_D → NL_A → onshore, and each platform takes at most 0.4 Mt/yr. Maximum removal is 9.3 Mt/yr. We explored between **$Q_{\min}$ = 0.47 Mt/yr** (all offshore, platforms not full) and **$Q_{\max}$ = 1.86 Mt/yr** (offshore full, rest onshore). Above about 1.2 Mt the platforms are full anyway, so "cheaper offshore" can't change anything there.

### Two explorations

| | Main run | E7: "force a failure" |
|---|---|---|
| ε | 1.43 (from the spec's rule) | 0.286 (one fifth) |
| converged? | no: stalled at tol 0.105 after 400 iterations | yes: tol 0.049 after 116 solves |
| bound width δ = tol × cost range | 540 M€/yr | 123 M€/yr |

### The test against reality

For 67 combinations of $\xi$ (0.2–2.0), $\pi$ (0.25–2), $\kappa$ (0.2–1) and target, we re-optimised the model directly ("ground truth") and compared.

**Result: zero violations.** No result flagged exact fell outside its bounds, no upper bound was below the truth, and rule 3 never failed.

---

## 6. Results in pictures

### Offshore capacity against markup (E7)

![E7: offshore capacity vs markup](near_optimal_repricing_figs/e7_offshore_vs_xi_small_eps.png)

*Blue line: re-priced optimum, flagged exact. Red dashed: flagged conservative. Orange dots: direct re-optimisation. Shaded band: designs within 10 M€/yr of the optimum, i.e. how much freedom of choice is left.*

- **At the lowest target (left):** offshore stays at 0.44 Mt from ξ ≈ 0.32 up to ξ ≈ 1.1, then drops to zero in one step. Below ξ ≈ 0.3 offshore DAC gets oversized. The method flags that region conservative, correctly: the true optimum is just outside the explored region.
- **At the highest target (right):** offshore is full (1.2 Mt) for every ξ below about 1.05 and zero above. It is a sharp switch.
- **The band is wide near the switch.** Around ξ ≈ 1.0–1.1, almost any split between onshore and offshore costs within 10 M€/yr of the optimum. That is the "siting doesn't matter much" finding, and the band shows how far it holds.

### The lower edge, inner vs outer

![Lower edge at Q_min, E7](near_optimal_repricing_figs/lower_edge_qmin_small_eps.png)

Up to 0.6 Mt the direct runs (dots) lie on the inner edge (solid), with the outer edge (dashed) just below. Above the cap (beyond about 0.72 Mt) the direct runs lie **below** the edge, because those designs are outside the region. The edge of the region there is the cap, not the true lower edge.

### Cheaper DAC: does it get oversized?

![DAC cost scan](near_optimal_repricing_figs/dac_cost_scan_qmin_small_eps.png)

Not in the small model, down to κ = 0.4. DAC only gets oversized (and starts to absorb curtailed power) below κ ≈ 0.3. With one typical day there is little curtailment to absorb. This question needs the full model with more typical days.

---

## 7. What the spec note got wrong

These are the surprises. None of them breaks the method, but each changes how we should set it up.

### 7.1 "Most offshore" is not "least onshore"

The spec said that for cheaper offshore ($\xi < 1$) we need the all-offshore design, and that this is the same as the least-onshore design. **It isn't.** Capacity can be built and left idle. At the lowest target the all-offshore design *is* the optimum (0.44 Mt), but the design with the *most* offshore capacity fills all three platforms (1.2 Mt), and 0.76 Mt of that sits idle. It costs almost a second DAC fleet:

![Gaps of the extreme designs](near_optimal_repricing_figs/explainer/fig_gaps.png)

*How much more expensive the extreme designs are than the optimum, as a share of the DAC-related cost. ε must be above a point for that design to be in the region.*

- **All-onshore** costs 2–6 % more than the optimum, so any sensible ε contains it. Rule 1 holds for $\xi > 1$ without effort.
- **Most-offshore** costs **95 %** more at the lowest target. The spec's rule (ε = 1.5 × largest gap) then gives **ε = 1.43**: a huge region, very coarse bounds, and an exploration that didn't converge.

**Lesson:** choose ε from the all-onshore gap, and answer $\xi < 1$ with rule 3, plus direct runs where it flags conservative.

### 7.2 With a rising cap, check rule 1 at the target itself

Our first rule-1 check looked for the extreme design anywhere at removal ≥ Q. It found the 1.2 Mt design in the region, but only at higher removal, where the cap is looser. At $\xi = 0.2$ the result was then wrongly flagged "exact": 4259.5 against a true 4252.6 M€/yr.

The proof of rule 1 needs $C(d_{\text{ext}}) \le \text{cap}(Q)$ at the winner's own target. A design that fits under the cap at a *higher* target can be above the cap at the lower one. **Fix:** check at $Q(d) = Q$.

### 7.3 "Exact" is a property of the region, not of what ORACLE found

Rule 1 guarantees that the winner is *in the region*. It doesn't guarantee that ORACLE found it. In an early version the re-priced upper bound was off by up to 620 M€/yr while rule 1 said "exact". The cheapest all-onshore design simply wasn't among the inner points.

**Fix:** add the cheapest design at each extreme as an inner point (one extra solve each). After that, the error dropped to ≤ 0.2 M€/yr.

### 7.4 For cost decreases, rule 1 almost never holds

For cheaper pipelines ($\pi < 1$) the design with the most pipeline cost is "every arc at its maximum size, all idle": 110 bn €/yr. For cheaper DAC it is "DAC at its size limit everywhere". No sensible region contains these. **Rule 1 is unattainable for decreases, not just "unlikely".** Use rule 3.

### 7.5 Break-even points are not bracketed by inner and outer

LB and UB bracket a *minimum cost*. But $\xi_{\text{first}}$ and $\xi_{\text{sat}}$ are *slopes* of the lower edge, and the outer bound of a curve says nothing about the bound of its slope. In practice the inner edge got $\xi_{\text{first}}$ right to 0.6 %, while the outer edge was off.

### 7.6 The tolerance is too coarse for siting questions

ORACLE's accuracy is `tol` × (range of each axis). Over a wide target range the cost axis spans billions, so even with tol = 0.05:

$$
\delta \;=\; \text{tol} \times \text{range}(C) \;\approx\; 123 \text{ to } 540 \text{ M€/yr}
\quad\gg\quad C_{\text{on}} - C^* \;=\; 34 \text{ M€/yr}.
$$

The bounds alone can't resolve the onshore/offshore difference at the lowest target. The re-priced points were accurate anyway, because the right designs were among the inner points. Still, for the full model use a narrower target range, one exploration per target, or a higher weight on the cost axis.

---

## 8. The numerical problem

On the unscaled model, costs are around $10^{10}$ € while some coefficients are around $10^{-10}$. ORACLE builds its cuts from dual values, which need to be accurate, and they weren't:

- **Dual cuts were invalid in more than 90 % of iterations.** A wrong cut slices off part of the region, after which every bound is wrong. Fix: check each cut with one extra solve, and push it back if needed.
- **The nearest-point solve sometimes returned a wrong "optimum".** Fix: compare it with the distance to the known designs (a cheap, rigorous check), and fall back to that if it is worse.
- **The large region (ε = 1.43) stalled** on one vertex that is probably inside the region but couldn't be certified.

With these safeguards every result is correct, but each iteration costs 2–3 solves. On the full model, with minutes to an hour per solve, 100–200 iterations means days per climate year.

**The first thing to try on the full model:** run the explorer on the scaled model, which the hub already builds, and check whether the duals become usable.

---

## 9. Two alternatives we haven't tried yet

Neither of these was run. The numbers below are worked out from the reference runs and from the code of the near-optimal package. Technical details are in §8 of the [report](near_optimal_repricing_report.md).

### 9.1 Exploring one capture target at a time

**The problem it solves.** ORACLE measures accuracy as a fraction of each axis's length. When we explore a whole range of targets, the cost axis is long: from the cheapest system at the lowest target to the cap at the highest, about 2.5–5 bn €/yr. Five percent of that is 123–540 M€/yr. We want to resolve a 34 M€/yr difference between onshore and offshore. *It is like measuring a millimetre with a ruler that only has a mark every metre.*

**The change.** Fix the target and cap the cost at a flat $C_{\text{ref}} + (1+\varepsilon)\,\Delta C^*(q)$. The cost axis then runs only from the optimum to the cap:

$$
\text{range}(C) \;=\; \varepsilon\, \Delta C^*(q)
\qquad\Rightarrow\qquad
\delta \;=\; \text{tol}\cdot\varepsilon\,\Delta C^*(q).
$$

With ε set from the all-onshore gap, that is 52–82 M€/yr instead of billions, and δ drops to **2.6–4.1 M€/yr**:

![Bound width: one target vs a range](near_optimal_repricing_figs/explainer/fig_delta.png)

*Black bars: what is needed to resolve the onshore/offshore choice (¼ of the gap). One-target explorations reach it at every target. Only covering the most-offshore design at the lowest target (orange, 40.6) is still too coarse.*

**What else gets better:**

- The cap is flat, so the subtle "check rule 1 at the target itself" problem (§7.2) disappears.
- There is no slicing of the region by target, so ORACLE's accuracy guarantee applies directly to every number we report (§7.3 becomes less critical).
- ε can be chosen per target: about 0.09 at the lowest target, 0.05 in the middle, 0.035 at the highest. A smaller region should also stall ORACLE less often.

**What doesn't change:**

- At the lowest target the most-offshore design is still 95 % more expensive than the optimum. Cheaper offshore ($\xi < 1$) there still needs rule 3 and a few direct runs.
- The dual-value problem stays. It comes from the scaling of the model, not the size of the region.

**What we lose:** how the answers change *between* targets. Each target needs its own exploration (with its own ~30 setup solves). For two or three targets that is a good trade. For a smooth curve over many targets it isn't.

### 9.2 Batch ORACLE: many simple questions at once, in parallel

**How standard ORACLE works.** Each iteration asks a hard question: "where is the biggest hole between the inner and outer approximation, and which real design is closest to it?" The answer needs dual values to build the next cut, and on our model those were wrong in more than 90 % of iterations (§8).

**How batch ORACLE works.** It asks only an easy question: "what is the most extreme near-optimal design in direction $w$?" That is an ordinary optimisation, and it needs no duals. Every answer gives

- a real design (a new inner point), and
- a cut that is automatically valid: no design in the region goes further in direction $w$ than the one we just found.

It asks 4 (or $k$) such questions per iteration and hands them over in one batch, so they **can be solved in parallel** on $k$ cores.

**What it gains:**

- **The numerical failures go away.** Bad duals, wrong nearest points and stalls all came from the "hard question". So does the machinery we built to catch them, which cost one or two extra solves per iteration.
- **Wall-clock time.** With $k$ workers, an iteration takes about as long as one solve. Today an iteration is 2–3 solves one after another. On the full model, where one solve takes minutes to an hour, this is the difference between days and hours.

**What it costs:**

- **Memory.** Parallel solving needs $k$ copies of the model in memory. The current wrapper solves the batch one direction after another, so as it stands it brings no speed-up.
- **A weaker guarantee.** ORACLE promises that inner and outer are within tol *in every direction*. Batch ORACLE stops when about 90 % of *randomly drawn* directions are within tol. The bounds stay valid, but the gap is no longer guaranteed for the particular directions we care about.

**Why the weaker guarantee need not hurt.** A re-pricing question *is* a direction: "cheapest design under the new prices" means "most extreme design in direction $-(C + (\xi-1)K_{\text{mark}})$". So we can simply **put our questions into the batch**: a grid of ξ, π and κ values, plus the rule-1 checks.

- Each one is answered exactly over the region, and rule 3 then says whether it is the true optimum.
- Each answer also adds a point and a cut that improve all the other answers.
- In effect we get the direct runs and the exploration at the same time, in parallel.

This needs a small extension of the package: a user-supplied list of directions, read like the bounding-box directions it already starts with.

### 9.3 The combination

**One target per exploration + batch ORACLE, with our questions queued and several parallel workers.**

- The single target makes the bounds fine enough to resolve siting.
- Batch ORACLE removes the numerical trouble and makes the run time manageable.
- Queuing the questions makes sure the answers we need are exact.

The first test would be on the small model: repeat E7 at the lowest target this way and compare accuracy and number of solves with the ORACLE run.

---

## 10. What this means for the full model

| | Recommendation |
|---|---|
| Offshore dearer ($\xi > 1$) | Works well. Rule 1 holds with small ε. Exploration is a good tool here. |
| Offshore cheaper ($\xi < 1$) | Use small ε, rule 3, plus direct runs where flagged conservative. Don't size ε from $d_{\text{offmax}}$. |
| Cheaper pipelines / DAC ($\pi, \kappa < 1$) | Rule 3 only. A direct sweep (≈ 6 runs per question per target) is cheaper and exact for one-parameter questions. |
| ε | 1.5 × the all-onshore gap (≈ 0.1 here), not from the most-offshore design. |
| Target range | Prefer one exploration per target (§9.1): δ 2.6–4.1 instead of 123–540 M€/yr. Use a range only if the Q-dependence itself is the result. |
| Inner points | Always include the cheapest design at each extreme and the optimum at each target (now automatic). |
| Numerics | With ORACLE: test the scaled model first, keep cut validation on. Alternative: batch ORACLE with the questions queued and parallel workers (§9.2). Test it on the small model first. |
| Reporting | Give UB − LB for every number, not δ. Report break-evens from the inner edge, checked with direct runs. |

**Where the exploration earns its cost:** it answers all cost questions at once, for all targets in a range, and shows how much freedom of choice is left at each answer (the shaded bands). A direct sweep answers one question at one target, with no information about alternatives.

---

## Glossary

| Symbol | Meaning |
|---|---|
| $\xi$ | offshore markup (1 = parity, > 1 dearer, < 1 cheaper) |
| $\pi$, $\kappa$ | cost factor on CO₂ pipelines, on all DAC |
| $C(d)$ | system cost of design $d$ at parity (`var_npv`, €/yr) |
| $K_{\text{mark}}, K_{\text{on}}, K_{\text{pipe}}$ | cost of offshore DAC, onshore DAC, pipelines in design $d$ |
| $a$ | annualised DAC cost per unit capacity: 841 €/yr per t/yr |
| $S_{\text{on}}, S_{\text{off}}$ | installed onshore / offshore DAC capacity (t CO₂/yr) |
| $Q$ | negative emissions (removal target), t CO₂/yr |
| $C^*(Q)$, $\Delta C^*(Q)$ | optimal cost at target $Q$; its increase over the no-DAC system |
| $\varepsilon$ | allowed extra cost, relative to $\Delta C^*$ |
| $C_1(x)$ | lower edge: cheapest system with offshore capacity $x$ |
| $d_{\text{on}}$, $d_{\text{offmax}}$ | cheapest all-onshore design; cheapest design with maximum offshore capacity |
| LB / UB | lower / upper bound on the re-priced optimum (outer / inner approximation) |
| tol, δ | ORACLE tolerance; the resulting bound width on the cost axis |

*Figures in `near_optimal_repricing_figs/explainer/` are made by `make_explainer_figs.py` in that folder from `dac_offshore/results/near_optimal_repricing/Run_1`.*
