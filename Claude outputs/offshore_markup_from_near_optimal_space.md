# Getting the allowed offshore markup from the near-optimal space

*How a single near-optimal exploration at cost parity can tell us how much more expensive offshore DAC may be, why the answer is exact rather than an estimate, and how to set up the exploration in AdOpT-NET0.*

---

## Contents

1. The question
2. Variable definitions
3. The key idea in one sentence
4. A small example
5. Why we need the near-optimal space and not just the optimum
6. Why the result is exact and not an upper bound
7. What we can read from one exploration
8. Other cost parameters, and what cannot be re-priced
9. Several capture targets in one exploration
10. Conditions for all of this to work
11. Exploration setup (exact dimensions, constraints and settings)
12. Status of the current script and code changes
13. Cross-check
14. Summary

---

## 1. The question

In the North Sea runs we assume **cost parity**: an offshore DAC unit costs the same as an onshore one. In reality, offshore will be more expensive. We describe this with a **markup ξ** (xi):

- ξ = 1.0 means offshore costs the same as onshore
- ξ = 1.3 means offshore costs 30 % more
- ξ = 2.0 means offshore costs twice as much

We want to know **up to which markup offshore DAC is still worth building**, and how much of it.

The obvious approach is to re-run the model for many values of ξ. This note shows that one near-optimal exploration at ξ = 1 already contains the answer for **every** ξ ≥ 1, and also for other cost changes and several capture targets.

---

## 2. Variable definitions

### Designs and costs

| Symbol | Meaning | Unit / source |
|---|---|---|
| **d** | A **design**: one complete system (all capacities, pipelines, grid lines and the hourly operation) | – |
| **C(d)** | System cost of design d **at parity** (ξ = 1, today's pipeline costs). Same as C₁(d). | € (model variable `var_npv`) |
| **ξ** | **Offshore markup**: factor on the cost of offshore components | – (ξ = 1: parity) |
| **π** | **Pipeline cost factor**: factor on all CO₂ pipeline costs | – (π = 1: input data) |
| **C_ξ,π(d)** | Cost of design d at markup ξ and pipeline factor π | € |
| **K_mark(d)** | Annualised cost of the offshore parts the markup applies to: offshore DAC CAPEX plus its fixed O&M (fixed O&M is a fixed share of CAPEX, so it scales too). Optionally also seawater heat pumps, platforms, offshore cables. | € |
| **K_pipe(d)** | Total cost of CO₂ pipelines: CAPEX, fixed O&M and flow-dependent costs | € |
| **K_grid(d)** | Investment cost of new electricity transmission (optional axis) | € |
| **κ** (kappa) | **DAC cost factor**: factor on the CAPEX (and fixed O&M) of all DAC units, onshore and offshore | – (κ = 1: baseline assumption; κ = 0.5: half the cost) |
| **K_DAC(d)** | Annualised CAPEX + fixed O&M of **all** DAC units. Proportional to the capacities: K_DAC = a_on·S_on + a_off·S_off, with a = annualised unit cost × (1 + fixed O&M share) | € |
| **Cu(d)** | Annual curtailment of renewable electricity in the whole system | MWh/yr |

### Capacities and removal

| Symbol | Meaning | Unit / source |
|---|---|---|
| **S_on(d)** | Installed onshore DAC capacity (sum over all onshore nodes) | t CO₂/yr nominal (`var_size` of `DAC_Adsorption_onshore`) |
| **S_off(d)** | Installed offshore DAC capacity (sum over all offshore nodes) | t CO₂/yr nominal (`var_size` of `DAC_Adsorption_offshore`) |
| **x** | A chosen value of S_off, used when we ask "what if offshore capacity is x?" | t CO₂/yr |
| **Q(d)** | Negative emissions (CO₂ removed per year) of design d | t CO₂/yr (`var_emissions_neg`) |
| **Q** (without d) | A **capture target**: we only look at designs with Q(d) ≥ Q | t CO₂/yr |
| **Q_min, Q_max** | Lowest and highest capture target in the exploration (e.g. 5 % and 20 % of the maximum removal) | t CO₂/yr |

### Reference costs (from runs we already have)

| Symbol | Meaning | Source |
|---|---|---|
| **C_ref** | Cost of the optimal system **without DAC** | Reference / No_DAC run |
| **C\*(Q)** | Cost of the **optimal** system at target Q (onshore and offshore allowed, parity) | Emission-target runs (Baseline scenario) |
| **ΔC\*(Q)** | DAC-related cost increase at target Q: C\*(Q) − C_ref | computed |
| **C_on(Q)** | Cost of the best **all-onshore** system at target Q | Onshore Only runs |
| **d_on** | The best all-onshore design (S_off = 0) | Onshore Only runs |
| **d_ξ** | The design that is optimal at markup ξ | what we want to find |

### Near-optimal region and exploration

| Symbol | Meaning |
|---|---|
| **ε** | Allowed extra cost, **relative to the DAC-related cost increase ΔC\*(Q)**, not to total system cost |
| **L(Q)** | Straight line through ΔC\*(Q_min) and ΔC\*(Q_max), used for the rising cost cap (section 9) |
| **Near-optimal region** | All designs with Q_min ≤ Q(d) ≤ Q_max and C(d) ≤ C_ref + (1 + ε)·L(Q(d)) |
| **C₁(x)** or **C₁(x, Q)** | **Lower edge**: the cheapest design with offshore capacity x (and Q(d) ≥ Q). Includes the best adaptation of everything else (wind, grid, pipelines). |
| **y(d)** | The values of all exploration variables of design d (unscaled) |
| **z** | The same values scaled to [0, 1] by their range: z = (y − lo) / (hi − lo) |
| **lo, hi** | Smallest and largest value of each exploration variable in the region (from `compute_bounds`) |
| **tol** | ORACLE tolerance: largest allowed gap between the inner and outer approximation, as a fraction of each variable's range |
| **Inner approximation** | Convex hull of all designs found. Every point in it is a real, near-optimal design (or a mix of them). |
| **Outer approximation** | Set of linear cuts that is guaranteed to contain the whole region. |

---

## 3. The key idea in one sentence

> **The markup changes what designs cost, not which designs are possible.**

Making offshore DAC more expensive does not change any physical constraint. The same designs remain feasible. Only their price tag changes, and it changes in a very simple way:

```
cost of design d at markup ξ  =  its cost at parity  +  (ξ − 1) × its offshore cost
         C_ξ(d)               =        C(d)          +  (ξ − 1) × K_mark(d)
```

So for every design, cost is a **straight line in ξ**. The line starts at C(d) at ξ = 1, and its slope is K_mark(d). Designs with no offshore DAC have a flat line (K_mark = 0). Designs with a lot of offshore DAC have a steep one.

---

## 4. A small example

Assume the capture target is fixed and there are only three designs:

| Design | Description | Cost at parity C | Offshore cost K_mark |
|---|---|---|---|
| **A** | all DAC onshore | 4.00 bn €/yr | 0.00 |
| **B** | half offshore | 3.85 bn €/yr | 0.50 |
| **C** | all offshore | 3.80 bn €/yr | 1.00 |

At parity, C is cheapest because it saves the most pipeline. Now add a markup:

| Markup ξ | A | B | C | Cheapest |
|---|---|---|---|---|
| 1.0 | 4.00 | 3.85 | **3.80** | C (all offshore) |
| 1.2 | 4.00 | **3.95** | 4.00 | B (half offshore) |
| 1.3 | **4.00** | **4.00** | 4.10 | A and B tie |
| 1.5 | **4.00** | 4.10 | 4.30 | A (all onshore) |

What we learn:

- Up to **ξ = 1.2**, going fully offshore is worth it.
- Up to **ξ = 1.3**, some offshore is still worth it.
- Above **ξ = 1.3**, everything goes onshore.

**We never re-ran the model.** We only re-priced designs we already knew. As the markup rises, the best choice moves from C to B to A. This is exactly the "whole system changes" effect, and it is captured automatically because B and A are already in our list.

---

## 5. Why we need the near-optimal space and not just the optimum

If we only had the parity optimum (design C), the best we could do is keep C fixed and add the markup. At ξ = 1.25 this gives:

- C with markup: 3.80 + 0.25 × 1.00 = **4.05** → "more expensive than all-onshore (4.00), so offshore loses"

But design B costs 3.85 + 0.25 × 0.50 = **3.975**, so offshore still wins partly.

Keeping the design fixed **overestimates** the cost, because the system is not allowed to adapt. The allowed markup we would read off is therefore **too low**, i.e. a conservative lower bound.

The near-optimal space fixes this. It contains not just the optimum, but **all designs that are almost as cheap**, including A and B. That is the menu the system can adapt from.

---

## 6. Why the result is exact and not an upper bound

A natural worry: *"If we re-optimised with the markup, the whole system would change. Doesn't that make the near-optimal estimate only a bound?"*

No. Re-optimising at a higher markup can only pick a design that was already feasible, because the markup does not change the constraints. The only question is whether that design is **inside the region we explored**. It always is, as long as the region contains the best all-onshore design d_on. Here is why, in three steps:

1. d_on has no offshore DAC, so **the markup does not affect its cost**.
2. The design that wins at markup ξ must therefore cost **no more** than d_on at that markup.
3. The markup only ever adds cost, so the winning design was **even cheaper at parity**. It is therefore at least as cheap as d_on at parity, and so lies inside the near-optimal region.

In formulas:

```
C(d_ξ)  ≤  C_ξ(d_ξ)  ≤  C_ξ(d_on)  =  C(d_on)  ≤  near-optimal cost limit
```

So **every design that could ever become optimal at any markup is already in the explored region.** Re-pricing that region is the same as re-optimising.

### What if d_on is not in the region?

The same argument works with any design d we did explore:

```
C(d_ξ)  ≤  C_ξ(d)    for every explored design d
```

So the result is still exact **as long as at least one explored design, re-priced at ξ, stays below the cost limit**. Above that markup, the true winner may lie outside the region; re-pricing then overestimates the cost and the allowed markup becomes a conservative lower bound. This can be checked for each ξ afterwards.

In practice: if d_on is outside the region, forcing all DAC onshore costs more than ε above the optimum, i.e. offshore is clearly preferred at parity. Given our finding that location hardly matters at parity, this should not happen, but it must be checked (section 11, step 2).

### A simple check that works for every cost change

There is an even simpler test, which works for cost increases **and** decreases:

> After re-pricing, find the cheapest design in the region. **If the cost cap is not binding at that design, the result is exact.**

Why: the region is convex and the re-priced cost is linear. If the cheapest design inside the region does not touch the region's cost limit, removing that limit would not give anything cheaper, so it is also the cheapest design overall. If it does touch the limit, the true optimum may lie outside, and the result is only a conservative bound.

On the ORACLE approximations, "not binding" means: the re-priced minimiser has C(d) below the cap by more than the tolerance.

---

## 7. What we can read from one exploration

Project the near-optimal region onto two axes: **offshore DAC capacity x** and **cost**. Take its **lower edge**, the cheapest possible system for each amount of offshore DAC: **C₁(x)**.

From this one curve we get four results.

**a) Allowed markup for a given offshore capacity**

```
ξ_max(x) = 1 + ( C₁(0) − C₁(x) ) / K_mark(x)
```

In words: *the saving from going offshore, divided by the offshore cost*. (Example: design B gives 1 + 0.15 / 0.50 = 1.30.)

**b) Allowed markup for the very first offshore unit**

```
ξ* = 1 + (saving per extra unit of offshore capacity, at x = 0) / (cost per unit of offshore capacity)
```

This is the single threshold that the manuscript's breakeven table currently estimates indirectly from the stylised two-node system (≈ 200 €/t per unit ξ). Here it comes directly from the full North Sea model.

**c) How much offshore DAC is optimal at each markup**

For each ξ, find the x that minimises C₁(x) + (ξ − 1) × K_mark(x). This gives a **curve of offshore capacity against markup**.

**d) How much freedom remains at each markup**

For each ξ, find all x that stay within ε of the cheapest option. This shows whether siting is still a "free choice" at a given markup, which ties back to our main finding that, at parity, location hardly matters.

---

## 8. Other cost parameters, and what cannot be re-priced

### Cost increases work exactly like the markup

The same trick works for any cost that enters the objective linearly. For pipelines scaled by a factor π:

```
C_π(d) = C(d) + (π − 1) × K_pipe(d)
```

Track K_pipe as an exploration variable and every explored design can be re-priced for any π ≥ 1. Designs that use little pipeline (offshore DAC next to storage) now play the role d_on played for the markup.

Several cost factors can be combined, one axis each:

```
C_ξ,π(d) = C(d) + (ξ − 1) × K_mark(d) + (π − 1) × K_pipe(d)
```

### Cost decreases are trickier

If a cost goes **down** (e.g. π < 1, which is the case for **pipeline reuse**), the winner may be a design that was more than ε too expensive at today's costs and therefore not in the region. Re-pricing then only gives an upper bound on cost. Use the check from section 6 (cost cap not binding) to see how far down the result stays exact; beyond that, use direct runs.

### Lower DAC costs and curtailment

Question: **at which DAC cost does it pay off to oversize DAC and run it flexibly on otherwise curtailed electricity**, instead of running a minimal DAC fleet at baseload?

This is a cost **decrease** on all DAC:

```
C_κ(d) = C(d) − (1 − κ) × K_DAC(d)
```

Because K_DAC is proportional to S_on and S_off (the unit cost is constant), **no extra cost axis is needed**. What we do need is an axis that shows the change in operation: **curtailment Cu**.

What we read off, for each target Q and DAC cost factor κ:

- **Oversizing**: total DAC capacity S_on + S_off of the re-priced optimum, compared with the minimum capacity needed for Q at baseload. Capacity above that minimum means DAC is no longer run at baseload.
- **Curtailment**: Cu of the re-priced optimum. The optimum may not be unique in Cu, so report its range among designs within a small margin of the re-priced optimum.
- **Threshold κ\***: the highest κ at which DAC capacity starts to exceed the baseload minimum and curtailment starts to fall. This is the DAC cost at which using curtailed electricity becomes cost-efficient.
- **Siting at low DAC cost**: whether cheap DAC moves to onshore or offshore nodes (offshore wind curtailment), combined with the markup ξ if wanted.

**The catch: designs with oversized DAC are expensive at today's DAC cost.** They may lie outside the region unless ε is large. Rough size: DAC CAPEX is about half of the DAC-related cost, so 30 % oversizing costs roughly 15 % of ΔC\* at κ = 1, minus what it saves elsewhere. To reach κ ≈ 0.5, ε of about 0.2–0.3 is likely needed. That makes the region bigger and ORACLE slower.

How to handle it:

1. Use the check from section 6 for each κ. It tells you down to which κ the result is exact.
2. If the threshold κ\* lies below that limit, either increase ε or **do a direct sweep in κ** (e.g. κ = 0.9, 0.8, …, 0.4 at one or two targets, ≈ 6 runs per climate year). For a one-parameter question like this, the sweep is simple and exact; the exploration adds the freedom of choice around each answer.

**Modelling caveat for the paper**: DAC is modelled with a continuous number of modules, load between 0 and 100 % and energy demand proportional to capture. This overstates how flexibly a real TVSA plant can follow curtailed power. The threshold κ\* is therefore an **optimistic** estimate (flexible use appears too early). Typical days also smooth curtailment patterns, which can shift κ\* in either direction.

### What cannot be re-priced

Anything that changes **which designs are feasible** needs new runs or a separate exploration:

- platform cap, storage capacity and injection limits, which storage sites exist
- efficiencies, heat pump COP, DAC energy demand
- climate year (one exploration per climate year, then compare the regions)
- pipeline **distance**: it changes the pipeline cost (re-priceable) *and* the electricity for transport (a constraint, not re-priceable), so a distance change is only approximately a cost change

| Change | From one exploration? |
|---|---|
| Offshore markup ξ ≥ 1 | yes, exact |
| Pipeline or other cost increase | yes, exact (if tracked as an axis) |
| Cost decrease (pipeline reuse, cheaper DAC) | as far as the check in section 6 allows; beyond that, direct runs |
| Several cost factors together | yes, one axis each |
| Capacities, efficiencies, climate year | no |

---

## 9. Several capture targets in one exploration

The capture target is a constraint (Q(d) ≥ Q), not a cost, so it cannot be re-priced. But if **negative emissions Q(d) is an exploration axis**, one exploration contains all targets: the near-optimal designs for target Q are the part of the region with Q(d) ≥ Q.

Two things need care.

**The cost cap must suit every target.** A fixed cap ("ε above one optimum") is far too loose at low targets and may be too tight at high ones. Instead, let the cap rise with the target along a straight line:

```
C(d) ≤ C_ref + (1 + ε) · L(Q(d))

L(Q) = ΔC*(Q_min) + ( ΔC*(Q_max) − ΔC*(Q_min) ) · (Q − Q_min) / (Q_max − Q_min)
```

The optimal cost ΔC\*(Q) grows with the target in a convex way (it gets steeper at higher targets), so the straight line L(Q) lies **on or above** it everywhere. Every target therefore gets a window of at least ε. And because the cap is linear, the region stays convex, which ORACLE needs. (A cap proportional to ΔC\*(Q) itself would not be convex.)

**Resolution.** ORACLE's tolerance is a fraction of each axis's range. Across targets, the cost range is large, so 5 % of it may be as big as the onshore/offshore cost difference at the lowest target, which is exactly what we want to resolve. Hence the tolerance rule in section 11.

---

## 10. Conditions for all of this to work

1. **Track exactly the costs that are re-priced.** If ξ applies only to DAC, K_mark is proportional to S_off and no extra axis is needed. If it should also cover seawater heat pumps, platforms or cables, add their summed cost as **one** axis K_mark. The same goes for K_pipe.
2. **ε must be wide enough** to contain the best all-onshore design at every target (section 11, step 2).
3. **Bound the target range** (Q_min ≤ Q ≤ Q_max), with the rising cost cap. Do not explore from zero removal.
4. **Exploration variables must be linear** in the model variables. Capacities and costs are fine; **shares** (e.g. offshore share = S_off / (S_on + S_off)) are not. Compute shares afterwards.
5. **The changed parameter must only affect costs.** A markup that also shrank the platform cap would break the argument.
6. **Report the accuracy.** The inner approximation gives an upper bound and the outer approximation a lower bound, so ξ_max comes as a small interval.
7. **Check every re-priced result**: the cost cap must not be binding at the re-priced optimum (section 6). This is the general test, for increases and decreases alike.

---

## 11. Exploration setup

### Exploration dimensions

**Core (6 axes):**

| # | Name | Symbol | Definition in AdOpT | Why |
|---|---|---|---|---|
| 1 | System cost | C | `var_npv` (model level) | cost axis; lower edge C₁(x, Q) |
| 2 | Negative emissions | Q | `var_emissions_neg` (model level) | capture target; slices per target |
| 3 | Onshore DAC capacity | S_on | `var_size` of `DAC_Adsorption_onshore`, all nodes | "where" axis; with S_off gives K_DAC for the DAC cost factor κ |
| 4 | Offshore DAC capacity | S_off | `var_size` of `DAC_Adsorption_offshore`, all nodes | "where" axis; gives K_mark if the markup applies to DAC only |
| 5 | CO₂ pipeline cost | K_pipe | `var_capex` + fixed and variable O&M of all CO₂ networks | pipeline re-pricing; no-regret pipelines |
| 6 | Curtailment | Cu | generic production profile − generic production + RES curtailment (as in the current script) | flexible DAC operation at lower DAC cost (section 8) |

**Optional (add only if the question needs it; each axis costs iterations):**

| Name | Symbol | Definition | When to add |
|---|---|---|---|
| Marked-up offshore cost | K_mark | annualised CAPEX + fixed O&M of offshore DAC **and** seawater heat pumps (and other offshore components the markup should cover) | if the markup should go beyond DAC |
| Offshore DAC at storage nodes | S_off,st | `var_size` of `DAC_Adsorption_offshore` at nodes with CO₂ storage | to separate "next to storage" from "next to wind" |
| Grid investment cost | K_grid | `var_capex` of new electricity networks | to see whether DAC siting changes the grid |
| New wind capacity | P_wind | `var_size` of new onshore + offshore wind | to see how much extra generation each siting needs |

**Drop** from the current script: battery investment cost. It doesn't help answer the siting or curtailment question and costs iterations. (If flexible DAC at low cost competes with batteries for curtailed power, it can come back as an optional axis.)

### Constraints that define the region

| | Constraint | Note |
|---|---|---|
| R1 | all model constraints, incl. positive emissions ≤ reference | as in the target runs |
| R2 | Q_min ≤ Q(d) ≤ Q_max | replaces the fixed target; e.g. 5 % and 20 % of max. removal |
| R3 | C(d) ≤ C_ref + (1 + ε) · L(Q(d)) | rising cost cap (section 9); replaces `var_npv ≤ f* + ε·|f*|` |

### Settings

| Setting | Value | How to choose |
|---|---|---|
| ε | ≥ 1.5 × max over targets of (C_on(Q) − C\*(Q)) / ΔC\*(Q); e.g. 0.10–0.20. For the DAC cost question, likely 0.2–0.3 | must contain the all-onshore design at every target (step 2 below), and the oversized-DAC designs down to the lowest κ of interest |
| tol | 0.02–0.05 | check: tol × (cost range) ≤ ¼ of the smallest onshore/offshore gap C_on(Q_min) − C\*(Q_min). If not, lower tol or weight the cost axis. |
| Cost axis weight | 1 (default), 3–5 if needed | finer resolution on cost only; needs a small code change (section 12) |
| Method | ORACLE | guarantees convergence; the probabilistic method does not |
| Max. iterations | 100–200 | with 5 axes; more with optional axes |
| Typical days | same as the target runs | needed so that C_ref, C\*(Q), C_on(Q) are comparable |
| Climate years | one exploration per year | then compare regions and lower edges |

### Steps, per climate year

1. **Collect reference costs** from existing runs: C_ref (No_DAC), C\*(Q_min) and C\*(Q_max) (Baseline), C_on(Q_min) and C_on(Q_max) (Onshore Only). All as `var_npv` with the same typical days.
2. **Choose ε**: compute (C_on(Q) − C\*(Q)) / ΔC\*(Q) at Q_min and Q_max (and in between if available), take the maximum, multiply by 1.5.
3. **Build L(Q)** from ΔC\*(Q_min) and ΔC\*(Q_max).
4. **Build the model** with R2 instead of the fixed target, solve the optimum at Q_min as the starting point.
5. **Create the explorer** with the 5 core axes and the cost cap R3; run `compute_bounds` (10 solves). Check that the lower bound of S_off is 0 (the all-onshore design is in the region).
6. **Run ORACLE** until the gap between inner and outer approximation is below tol.
7. **Post-process** (no new model runs):
   - for each target Q, markup ξ, pipeline factor π and DAC cost factor κ: minimise C + (ξ − 1)·K_mark + (π − 1)·K_pipe − (1 − κ)·K_DAC over the inner approximation (upper bound) and over the outer approximation (lower bound), restricted to Q(d) ≥ Q
   - validity check: the cost cap must **not** be binding at the minimiser (section 6); otherwise mark the result as a conservative bound
   - for κ: record S_on + S_off and Cu at the minimiser, and find the threshold κ\* where DAC capacity starts to exceed the baseload minimum
   - derive ξ_max(x, Q), ξ\*(Q), the optimal S_off over ξ, and the near-optimal S_off range for each ξ
   - list infrastructure that appears in **every** design (no-regret pipelines and storage sites)
8. **Cross-check** with direct runs (section 13).

---

## 12. Status of the current script and code changes

`main_dac_offshore_explore_near_optimal.py` already has offshore DAC capacity, NPV and negative emissions as axes, so the main ingredients are there. What needs to change:

- [ ] **Start point**: the optimum at Q_min instead of the No_DAC baseline design
- [ ] **Target range**: add Q_min ≤ Q ≤ Q_max (R2)
- [ ] **Cost cap**: replace the fixed cap `var_npv ≤ f* + ε·|f*|` (here 20 % of total NPV) by the rising cap R3. Total North Sea system cost is so large that even 1 % of it is about the size of the whole DAC bill, so the current setting makes almost everything "near-optimal".
- [ ] **Axes**: replace battery cost by S_on and K_pipe; keep curtailment
- [ ] **NearOptimalExplorer** (`adopt_net0/wrappers/near_optimal.py`):
  - accept a custom cost limit as a linear expression (e.g. a `cost_limit` argument that takes a function of the model), used in `const_cost` instead of `f* + ε·|f*|`
  - optionally accept per-axis weights (divide the scaled width of an axis by its weight) to tighten the tolerance on the cost axis only

Sketch of the exploration variables, in the style of the current script (**network and O&M component names need to be checked against the model**):

```python
F_OM_DAC = ...  # fixed O&M of DAC as a fraction of annualised CAPEX (from the input data)

EXPLORATION_VARIABLES = {
    "NPV": ev.model_level("var_npv"),
    "Negative emissions": ev.model_level("var_emissions_neg"),
    "DAC onshore capacity": ev.technology("var_size", technologies="DAC_Adsorption_onshore"),
    "DAC offshore capacity": ev.technology("var_size", technologies="DAC_Adsorption_offshore"),
    "CO2 pipeline cost": ev.network("var_capex", networks="CO2*")           # check name
        + ev.network("var_opex_fixed", networks="CO2*")                      # check name
        + ev.network("var_opex_variable", networks="CO2*"),                  # check name
    "Curtailment": ev.node_level("para_production_profile", index="electricity")
        - ev.node_level("var_generic_production", index="electricity")
        + ev.res_curtailment(),                                              # as in the current script
    # optional, if the markup should also cover seawater heat pumps:
    # "Marked-up offshore cost": (1 + F_OM_DAC) * ev.technology("var_capex", technologies="DAC_Adsorption_offshore")
    #     + ev.technology("var_capex", technologies="HeatPump_Seawater*"),   # check name
}
COST_VARIABLE = "NPV"
```

Rising cost cap (R3), conceptually:

```python
# C_REF, DC_MIN = C*(Q_min) - C_REF, DC_MAX = C*(Q_max) - C_REF, Q_MIN, Q_MAX from existing runs
slope = (DC_MAX - DC_MIN) / (Q_MAX - Q_MIN)
model.const_cost_cap = pyo.Constraint(
    expr=model.var_npv <= C_REF + (1 + EPSILON) * (DC_MIN + slope * (model.var_emissions_neg - Q_MIN))
)
model.const_q_min = pyo.Constraint(expr=model.var_emissions_neg >= Q_MIN)
model.const_q_max = pyo.Constraint(expr=model.var_emissions_neg <= Q_MAX)
```

(In the explorer, this replaces `const_cost`; since the explorer uses `gurobi_persistent`, the constraint has to be in place before `set_instance` or added with `solver.add_constraint`.)

---

## 13. Cross-check

A **direct sweep** is cheap and easy to explain: set ξ = 1.2, 1.4, 1.6, re-optimise at one or two targets and one climate year, and record cost and offshore capacity.

- The re-optimised costs should fall **inside the ORACLE interval** from step 7.
- Do the same for one pipeline factor (e.g. π = 1.5).
- For the DAC cost question, run κ = 0.9, 0.8, …, 0.4 directly at one or two targets. If the threshold κ\* lies below the range where the exploration is exact, this sweep is the main result and the exploration adds the freedom of choice around it.

The sweep only answers "what is optimal at ξ". The exploration answers that **plus** the near-optimal range at each ξ, all targets in between, and the infrastructure every good design needs.

---

## 14. Summary

| | Keep parity design fixed | Re-optimise for each ξ | Near-optimal space at ξ = 1 |
|---|---|---|---|
| System can adapt to the markup | ✗ | ✓ | ✓ |
| Allowed markup | too low (conservative) | exact | exact (within tolerance) |
| Model runs | 1 | 1 per ξ, per target | 1 exploration per climate year |
| Other cost increases (pipelines) | ✗ | 1 run per value | ✓ (one axis each) |
| Lower DAC cost (curtailment use) | ✗ | 1 run per value | ✓ down to where the cost cap binds; needs larger ε |
| All targets in a range | ✗ | 1 run per target | ✓ |
| Freedom of choice | ✗ | ✗ | ✓ |
| No-regret infrastructure | ✗ | ✗ | ✓ |
| Capacities, efficiencies, climate year | ✗ | ✓ | ✗ (needs new runs) |
