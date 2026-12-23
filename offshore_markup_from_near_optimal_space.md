# Re-pricing the near-optimal space: offshore markup, cheaper offshore, and other cost changes

*How a single near-optimal exploration at cost parity can tell us how the optimal DAC system changes when costs change (offshore more expensive **or cheaper** than onshore, pipelines, DAC itself), when the answer is exact, and how to set up the exploration in AdOpT-NET0.*

*All figures use made-up, illustrative numbers to show what the results would look like. They are not model results.*

---

## Contents

1. The question
2. Variable definitions
3. The key idea: cost changes are straight lines
4. A small example (offshore more expensive and cheaper)
5. Why we need the near-optimal space and not just the optimum
6. When is re-pricing exact? The general rules
7. What we can read from one exploration
8. Offshore cheaper than onshore (ξ < 1)
9. Lower DAC costs and curtailment
10. Pipelines and other costs, and what cannot be re-priced
11. Several capture targets in one exploration
12. Conditions for all of this to work
13. Exploration setup (exact dimensions, constraints and settings)
14. Status of the current script and code changes
15. Cross-check
16. Summary

---

## 1. The question

In the North Sea runs we assume **cost parity**: an offshore DAC unit costs the same as an onshore one. In reality, the cost of offshore relative to onshore is uncertain. We describe it with a **markup ξ** (xi):

- ξ = 1.0: offshore costs the same as onshore (parity)
- ξ = 1.3: offshore costs 30 % more
- ξ = 0.8: offshore costs 20 % **less**

ξ > 1 is the usual expectation (platforms, marine O&M, installation at sea). ξ < 1 is not unrealistic either: reuse of existing oil and gas platforms, no land cost, faster permitting, or an onshore premium from grid connection fees, land prices and local opposition.

We want to know:

- **ξ > 1**: up to which markup offshore DAC is still worth building, and how much of it
- **ξ < 1**: how much cheaper offshore must be before it takes over, and where it hits its limits (platform caps, storage)

More generally: **how does the optimal system change when any cost changes**, for example pipeline costs or the DAC cost itself?

The obvious approach is to re-run the model for many values. This note shows that one near-optimal exploration at parity often contains the answer already, explains **exactly when** the answer is exact, and how to check it.

---

## 2. Variable definitions

### Designs and costs

| Symbol | Meaning | Unit / source |
|---|---|---|
| **d** | A **design**: one complete system (all capacities, pipelines, grid lines and the hourly operation) | – |
| **C(d)** | System cost of design d with the **input-data costs** (parity, today's pipeline and DAC costs) | € (model variable `var_npv`) |
| **φ_k** (phi) | General **cost factor** on cost group k. φ_k = 1: input data; φ_k > 1: more expensive; φ_k < 1: cheaper | – |
| **K_k(d)** | Cost of group k in design d, at input-data prices (the part that φ_k multiplies) | € |
| **C_φ(d)** | Cost of design d after changing the cost factors: C(d) + Σ_k (φ_k − 1)·K_k(d) | € |
| **w** | **Direction** of a cost change: the vector of (φ_k − 1). Only its signs and ratios matter for the rules in section 6 | – |
| **d_φ** | The design that is optimal after the cost change | what we want to find |

### The cost groups used in this note

| Factor | Name | Cost group K_k(d) | Note |
|---|---|---|---|
| **ξ** (xi) | Offshore markup | **K_mark(d)**: annualised CAPEX + fixed O&M of offshore DAC (fixed O&M is a share of CAPEX, so it scales too). Optionally also seawater heat pumps, platforms, offshore cables | ξ > 1 or ξ < 1 |
| **η** (eta) | Onshore markup | **K_on(d)**: annualised CAPEX + fixed O&M of onshore DAC | alternative view of ξ < 1 (section 8) |
| **π** (pi) | Pipeline cost factor | **K_pipe(d)**: CAPEX, fixed O&M and flow-dependent costs of all CO₂ pipelines | π < 1: e.g. pipeline reuse |
| **κ** (kappa) | DAC cost factor | **K_DAC(d)** = K_on(d) + K_mark(d): all DAC units, onshore and offshore | κ < 1: cheaper DAC |

Because DAC unit costs are constant, K_on, K_mark and K_DAC are **proportional to capacities**: K_on = a_on·S_on and K_mark = a_off·S_off, with a = annualised unit cost × (1 + fixed O&M share).

### Capacities, removal and operation

| Symbol | Meaning | Unit / source |
|---|---|---|
| **S_on(d)** | Installed onshore DAC capacity (sum over all onshore nodes) | t CO₂/yr nominal (`var_size` of `DAC_Adsorption_onshore`) |
| **S_off(d)** | Installed offshore DAC capacity (sum over all offshore nodes) | t CO₂/yr nominal (`var_size` of `DAC_Adsorption_offshore`) |
| **x** | A chosen value of S_off, used when we ask "what if offshore capacity is x?" | t CO₂/yr |
| **S_off,max(Q)** | Largest offshore capacity any feasible design can have at target Q (platform caps, storage, target) | t CO₂/yr (one LP, section 6) |
| **Q(d)** | Negative emissions (CO₂ removed per year) of design d | t CO₂/yr (`var_emissions_neg`) |
| **Q** (without d) | A **capture target**: we only look at designs with Q(d) ≥ Q | t CO₂/yr |
| **Q_min, Q_max** | Lowest and highest capture target in the exploration (e.g. 5 % and 20 % of the maximum removal) | t CO₂/yr |
| **Cu(d)** | Annual curtailment of renewable electricity in the whole system | MWh/yr |

### Reference costs (from runs we already have)

| Symbol | Meaning | Source |
|---|---|---|
| **C_ref** | Cost of the optimal system **without DAC** | Reference / No_DAC run |
| **C\*(Q)** | Cost of the **optimal** system at target Q (onshore and offshore allowed, parity) | Emission-target runs (Baseline scenario) |
| **ΔC\*(Q)** | DAC-related cost increase at target Q: C\*(Q) − C_ref | computed |
| **C_on(Q)** | Cost of the best **all-onshore** system at target Q | Onshore Only runs |
| **C_offmax(Q)** | Cost of the best system with **as much offshore DAC as possible** at target Q | Offshore Only runs (if the target is reachable offshore), else one extra LP |
| **d_on** | The best all-onshore design (S_off = 0) | Onshore Only runs |
| **d_offmax** | The best design with S_off = S_off,max(Q) | as above |

### Near-optimal region and exploration

| Symbol | Meaning |
|---|---|
| **ε** | Allowed extra cost, **relative to the DAC-related cost increase ΔC\*(Q)**, not to total system cost |
| **L(Q)** | Straight line through ΔC\*(Q_min) and ΔC\*(Q_max), used for the rising cost cap (section 11) |
| **Cost cap** | C_ref + (1 + ε)·L(Q(d)) |
| **Near-optimal region** | All designs with Q_min ≤ Q(d) ≤ Q_max and C(d) ≤ cost cap |
| **Feasible set** | All designs that satisfy the model constraints and the target, **without** the cost cap |
| **C₁(x)** or **C₁(x, Q)** | **Lower edge**: the cheapest design with offshore capacity x (and Q(d) ≥ Q). Includes the best adaptation of everything else (wind, grid, pipelines) |
| **y(d)** | The values of all exploration variables of design d (unscaled) |
| **z** | The same values scaled to [0, 1] by their range: z = (y − lo) / (hi − lo) |
| **lo, hi** | Smallest and largest value of each exploration variable **in the region** (from `compute_bounds`) |
| **tol** | ORACLE tolerance: largest allowed gap between the inner and outer approximation, as a fraction of each variable's range |
| **Inner approximation** | Convex hull of all designs found. Every point in it is a real, near-optimal design (or a mix of them) |
| **Outer approximation** | Set of linear cuts that is guaranteed to contain the whole region |

---

## 3. The key idea: cost changes are straight lines

> **A cost change changes what designs cost, not which designs are possible.**

Making offshore DAC more expensive (or cheaper) does not change any physical constraint. The same designs remain feasible. Only their price tag changes, and it changes in a very simple way:

```
cost after the change  =  cost with input data  +  Σ over cost groups k of (φ_k − 1) × K_k(d)
        C_φ(d)         =          C(d)          +  Σ_k (φ_k − 1) · K_k(d)
```

For the offshore markup alone:

```
C_ξ(d) = C(d) + (ξ − 1) · K_mark(d)
```

So for every design, cost is a **straight line in ξ**, through C(d) at ξ = 1 with slope K_mark(d). This holds on **both sides** of ξ = 1:

- for ξ > 1, designs with much offshore DAC get more expensive
- for ξ < 1, designs with much offshore DAC get cheaper
- designs without offshore DAC (K_mark = 0) do not change at all

---

## 4. A small example

Assume the capture target is fixed and there are only three designs:

| Design | Description | Cost at parity C | Offshore cost K_mark |
|---|---|---|---|
| **A** | all DAC onshore | 4.00 bn €/yr | 0.00 |
| **B** | half offshore | 3.85 bn €/yr | 0.50 |
| **C** | all offshore | 3.80 bn €/yr | 1.00 |

Re-priced at different markups:

| Markup ξ | A | B | C | Cheapest |
|---|---|---|---|---|
| 0.8 | 4.00 | 3.75 | **3.60** | C (all offshore) |
| 1.0 | 4.00 | 3.85 | **3.80** | C (all offshore) |
| 1.2 | 4.00 | **3.95** | 4.00 | B (half offshore) |
| 1.3 | **4.00** | **4.00** | 4.10 | A and B tie |
| 1.5 | **4.00** | 4.10 | 4.30 | A (all onshore) |

What we learn:

- Up to **ξ = 1.1**, all offshore (C) is optimal.
- Between **ξ = 1.1 and 1.3**, half offshore (B) is optimal.
- Above **ξ = 1.3**, everything goes onshore (A).
- Compared with all-onshore alone, C would still be cheaper up to ξ = 1.2, but B is better from ξ = 1.1 on. This is why we need the whole menu of designs, not pairwise comparisons.
- Below ξ = 1, offshore only becomes more attractive. Here C was already optimal, so nothing changes; in the real model, cheaper offshore pushes DAC to **more and more distant offshore nodes**, until every platform is full.

**We never re-ran the model.** We only re-priced designs we already knew. Note which design guarantees each side:

- for ξ > 1, design **A** (no offshore cost) caps how expensive the winner can be
- for ξ < 1, design **C** (most offshore cost) does

This is the general rule of section 6.

![Figure 1: cost of designs A, B and C as straight lines in ξ](Claude%20outputs/figs/fig1_cost_lines.png)

*Figure 1. Each design's cost is a straight line in ξ, with slope K_mark. The optimum at any ξ is the lowest line (grey envelope). Reading the envelope from left to right gives the switch points without any new model runs.*

---

## 5. Why we need the near-optimal space and not just the optimum

If we only had the parity optimum (design C), the best we could do is keep C fixed and add the markup. At ξ = 1.25 this gives:

- C with markup: 3.80 + 0.25 × 1.00 = **4.05**, so "more expensive than all-onshore (4.00), offshore loses"

But design B costs 3.85 + 0.25 × 0.50 = **3.975**, so offshore still wins partly.

Keeping the design fixed **overestimates** the cost after any change, because the system is not allowed to adapt. The thresholds we would read off are therefore conservative.

The near-optimal space fixes this. It contains not just the optimum, but **all designs that are almost as cheap**. That is the menu the system can adapt from.

---

## 6. When is re-pricing exact? The general rules

A natural worry: *"If we re-optimised with the new costs, the whole system would change. Doesn't that make the near-optimal estimate only a bound?"*

Re-optimising can only pick a design that was already feasible, because a cost change does not change the constraints. So the only question is: **is the new winner d_φ inside the region we explored?** If yes, re-pricing the region gives exactly the same answer as re-optimising.

### The basic inequality

The winner is at least as cheap as any other design d after the change:

```
C(d_φ) + Σ_k (φ_k − 1)·K_k(d_φ)  ≤  C(d) + Σ_k (φ_k − 1)·K_k(d)
```

Rearranged, the winner's cost **with the input data** is:

```
C(d_φ)  ≤  C(d) + Σ_k (φ_k − 1) · ( K_k(d) − K_k(d_φ) )
```

If the right-hand side is below the cost cap, the winner is in the region. Three rules follow.

### Rule 1: one cost factor, either direction (check before)

Take one factor φ:

- **Increase (φ > 1)**: pick d = the feasible design with the **smallest** K. Then K(d) − K(d_φ) ≤ 0, so C(d_φ) ≤ C(d).
- **Decrease (φ < 1)**: pick d = the feasible design with the **largest** K. Then (φ − 1) < 0 and K(d) − K(d_φ) ≥ 0, so again C(d_φ) ≤ C(d).

In words:

> For a cost **increase**, the region must contain the feasible design that uses **least** of the cost group.
> For a cost **decrease**, the region must contain the feasible design that uses **most** of it.
> If it does, re-pricing is exact for **every** size of change in that direction.

The reason in plain words: the extreme design is the one whose cost moves "in the winner's favour" the most. The winner must beat it, so the winner cannot have been more expensive than it with the input data.

| Change | Design that must be in the region | In practice |
|---|---|---|
| Offshore more expensive (ξ > 1) | least offshore: d_on (S_off = 0) | likely, since siting hardly matters at parity |
| **Offshore cheaper (ξ < 1)** | **most offshore: d_offmax (S_off = S_off,max)** | **must be checked**, see section 8 |
| Pipelines more expensive (π > 1) | least pipeline (DAC next to storage) | likely |
| Pipelines cheaper (π < 1) | most pipeline (far-away onshore DAC) | unlikely, so use rule 3 |
| DAC more expensive (κ > 1) | least DAC capacity (baseload fleet) | yes, this is close to the optimum |
| DAC cheaper (κ < 1) | most DAC capacity (DAC everywhere at its cap) | no, so use rule 3 (section 9) |

**How to check rule 1** (one cost factor): compare the range of K in the region with its range in the whole feasible set.

- `compute_bounds` already gives lo and hi of each axis **in the region**.
- One extra LP per bound gives the **feasible** min or max (same model, same target, cost cap switched off).
- If they agree within the tolerance, the extreme design is in the region and rule 1 holds.

For the offshore markup this is simply: lo(S_off) = 0 covers ξ > 1, and hi(S_off) = S_off,max(Q) covers ξ < 1.

### Rule 2: several cost factors at once (check before)

For a combined change with direction w = (φ_k − 1), the region must contain the feasible design that **minimises Σ_k w_k·K_k(d)**. This depends only on the **direction** of the change (signs and ratios of the w_k), not its size. So one check per direction covers all magnitudes along it.

How to check: minimise Σ w_k·K_k once over the feasible set (cost cap off) and once over the region (a support-function solve of the explorer). If the values agree within the tolerance, the direction is covered.

### Rule 3: any change (check after)

The simplest test, valid for every change, increases and decreases alike:

> After re-pricing, take the cheapest design in the region. **If the cost cap is not binding at that design, the result is exact.**

Why: the region is convex and the re-priced cost is linear. If the cheapest design inside the region does not touch the cost cap, removing the cap would not give anything cheaper, so it is also the cheapest design overall. On the ORACLE approximations, "not binding" means: the re-priced minimiser has C(d) below the cap by more than the tolerance.

### If none of the rules hold

The true winner may lie outside the region. Re-pricing the region then **overestimates** the cost after the change, and any threshold read from it is **conservative**: the system reacts at least as strongly as the region suggests, possibly more. Either widen ε or use direct runs.

---

## 7. What we can read from one exploration

Project the near-optimal region onto two axes: **offshore DAC capacity x** and **cost**. Take its **lower edge**, the cheapest possible system for each amount of offshore DAC: **C₁(x)**. Call the parity optimum's offshore capacity x\*.

In an LP, this edge is **piecewise linear**: each kink is roughly one more offshore node (or pipeline, or grid link) coming in.

![Figure 2: lower edge, re-priced edge, and offshore capacity against markup](Claude%20outputs/figs/fig2_read_off.png)

*Figure 2. (a) The region in the cost / offshore-capacity plane; its lower edge C₁(x) is all we need. A flat bottom means siting hardly matters at parity. (b) Re-pricing tilts the edge: adding (ξ − 1)·K_mark(x) rotates it upwards for ξ > 1 and downwards for ξ < 1; the optimum (dot) moves accordingly. (c) The result over all ξ: a staircase from the maximum offshore capacity (below ξ_sat) to zero (above ξ_first). The shaded band shows the designs within a small cost margin, i.e. how much freedom of choice is left at each ξ.*

### a) Break-even markup between any two offshore capacities

For two offshore capacities x_a and x_b, both cost the same at

```
ξ_ab = 1 + ( C₁(x_a) − C₁(x_b) ) / ( K_mark(x_b) − K_mark(x_a) )
```

This one formula covers both directions:

- **ξ > 1**: compare x with x = 0 (all onshore): `ξ_max(x) = 1 + (C₁(0) − C₁(x)) / K_mark(x)`. Example: design B gives 1 + 0.15 / 0.50 = 1.30.
- **ξ < 1**: compare a larger x with the parity optimum x\*: `ξ_min(x) = 1 − (C₁(x) − C₁(x*)) / (K_mark(x) − K_mark(x*))`. This is how much cheaper offshore must be before going from x\* to x pays off.

### b) The first and the last offshore unit

```
ξ_first = 1 + (saving per extra unit of offshore capacity at x = 0) / (cost per unit of offshore capacity)
ξ_sat   = 1 − (extra cost per extra unit of offshore capacity just below S_off,max) / (cost per unit of offshore capacity)
```

- **ξ_first**: above this markup, no offshore DAC is built. This is the threshold the manuscript's breakeven table currently estimates indirectly from the stylised two-node system (≈ 200 €/t per unit ξ). Here it comes directly from the full North Sea model.
- **ξ_sat**: below this markup, offshore DAC is built **as much as possible** (all usable platforms full, or the whole target offshore).

### c) How much offshore DAC is optimal at each markup

For each ξ, above or below 1, find the x that minimises C₁(x) + (ξ − 1)·K_mark(x). This gives a **curve of offshore capacity against markup**: zero above ξ_first, the maximum below ξ_sat, and in between a staircase that shows which offshore nodes switch on in which order.

### d) How much freedom remains at each markup

For each ξ, find all x that stay within ε of the cheapest option. This shows whether siting is still a "free choice" at a given markup, which ties back to our main finding that, at parity, location hardly matters.

---

## 8. Offshore cheaper than onshore (ξ < 1)

### Can it be done?

Yes. The formula C_ξ(d) = C(d) + (ξ − 1)·K_mark(d) holds for ξ < 1 as well. What changes is **which design must be in the region** (rule 1): not the all-onshore design, but the design with **as much offshore DAC as possible**, d_offmax.

### Why that design is needed

When offshore gets cheaper, the winner moves to designs with **more** offshore DAC than the parity optimum. Those designs were somewhat more expensive at parity, for example because they use offshore nodes far from storage, need more pipelines between offshore nodes, or need extra transmission to supply remote platforms. If the most offshore-heavy design is in the region, every winner for every ξ < 1 is too.

### How to check it

1. Compute **S_off,max(Q)**: maximise S_off at target Q with the cost cap switched off (one LP). For targets above the total platform capacity (about 13 Mt CO₂/yr with 0.4 Mt per offshore node), this is simply "all usable platforms full, the rest onshore".
2. Compare with **hi(S_off)** from `compute_bounds`. If they agree within the tolerance, rule 1 holds for all ξ < 1 at that target.
3. Do this at Q_min, Q_max and one target in between (the check is per target, see section 11).
4. If hi(S_off) < S_off,max(Q): the extra cost of the most offshore-heavy design is C_offmax(Q) − C\*(Q). Choose ε at least that large (relative to ΔC\*(Q)), or rely on rule 3 for each ξ.

![Figure 3: the most offshore-heavy design inside or outside the region](Claude%20outputs/figs/fig3_rule1_offmax.png)

*Figure 3. (a) With a wide enough ε, both extreme designs (d_on and d_offmax) are inside the region, so re-pricing is exact for every ξ, above and below 1. (b) With a narrow ε, d_offmax lies above the cost cap. For very cheap offshore, the region's best design then sits on the cap, short of the true optimum. Rule 3 catches this: the cap is binding, so the result is flagged as conservative.*

Given that siting hardly matters at parity, d_offmax may well be within a moderate ε. But the most remote offshore nodes can be expensive to connect, so this has to be checked and not assumed.

### What we expect to see

- the order in which offshore nodes switch on as ξ falls (storage nodes first, then nodes next to wind, then remote ones)
- **ξ_sat**: the markup below which all usable platforms are full; below it, nothing changes any more because the platform cap binds
- at targets above total platform capacity, the rest stays onshore whatever ξ is: offshore cannot replace onshore DAC completely

### An alternative view: an onshore markup

"Offshore 20 % cheaper" can also be seen as "onshore more expensive". With an onshore markup η ≥ 1 (cost group K_on), this is a cost **increase**, and rule 1 needs the design with the **least onshore DAC**. At a fixed target, least onshore DAC is the same as most offshore DAC, so **the condition is the same**. There is no shortcut around d_offmax.

The two views are not identical:

- ξ = 0.8 makes offshore DAC cheaper and leaves onshore as is (the whole DAC bill goes down)
- η = 1.25 makes onshore DAC more expensive and leaves offshore as is (the whole DAC bill goes up)

The **ratio** of offshore to onshore cost is the same (0.8). As long as DAC runs at baseload, total DAC capacity is set by the target, so the siting result is nearly the same. Once DAC is cheap enough to oversize (section 9), the absolute level matters as well. For the paper, the ratio is the easier quantity to communicate ("offshore may cost up to X % more / must cost at least Y % less").

---

## 9. Lower DAC costs and curtailment

Question: **at which DAC cost does it pay off to oversize DAC and run it flexibly on otherwise curtailed electricity**, instead of running a minimal DAC fleet at baseload?

This is a cost **decrease** on all DAC:

```
C_κ(d) = C(d) − (1 − κ) · K_DAC(d)
```

Because K_DAC is proportional to S_on and S_off, **no extra cost axis is needed**. What we do need is an axis that shows the change in operation: **curtailment Cu**.

What we read off, for each target Q and DAC cost factor κ:

- **Oversizing**: total DAC capacity S_on + S_off of the re-priced optimum, compared with the minimum capacity needed for Q at baseload. Capacity above that minimum means DAC is no longer run at baseload.
- **Curtailment**: Cu of the re-priced optimum. The optimum may not be unique in Cu, so report its range among designs within a small margin of the re-priced optimum.
- **Threshold κ\***: the highest κ at which DAC capacity starts to exceed the baseload minimum and curtailment starts to fall. This is the DAC cost at which using curtailed electricity becomes cost-efficient.
- **Siting at low DAC cost**: whether cheap DAC moves to onshore or offshore nodes (offshore wind curtailment), combined with ξ if wanted.

![Figure 4: DAC oversizing and curtailment against DAC cost](Claude%20outputs/figs/fig4_dac_cost.png)

*Figure 4. What the DAC cost analysis would show. Above κ\*, DAC runs at baseload and nothing changes. Below κ\*, DAC is oversized (a) and absorbs curtailed electricity (b). In the grey zone, the re-priced optimum touches the cost cap (rule 3 fails), so values there come from direct runs.*

**Which rule applies?** Rule 1 would need the feasible design with the **most** DAC capacity (DAC at its cap everywhere). That design is far too expensive at today's DAC cost to be in any sensible region, so rule 1 does not help here. **Use rule 3** for each κ: it tells you down to which κ the result is exact.

**How large ε must be**: DAC CAPEX is about half of the DAC-related cost, so 30 % oversizing costs roughly 15 % of ΔC\* at κ = 1, minus what it saves elsewhere. To reach κ ≈ 0.5, ε of about 0.2–0.3 is likely needed. That makes the region bigger and ORACLE slower.

If κ\* lies below the range where rule 3 holds, either increase ε or **do a direct sweep in κ** (e.g. κ = 0.9, 0.8, …, 0.4 at one or two targets, ≈ 6 runs per climate year). For a one-parameter question, the sweep is simple and exact; the exploration adds the freedom of choice around each answer.

**Modelling caveat for the paper**: DAC is modelled with a continuous number of modules, load between 0 and 100 % and energy demand proportional to capture. This overstates how flexibly a real TVSA plant can follow curtailed power, so κ\* is an **optimistic** estimate (flexible use appears too early). Typical days also smooth curtailment patterns, which can shift κ\* in either direction.

---

## 10. Pipelines and other costs, and what cannot be re-priced

### Pipelines

For pipelines scaled by a factor π:

```
C_π(d) = C(d) + (π − 1) · K_pipe(d)
```

Track K_pipe as an exploration variable and every explored design can be re-priced.

- **π > 1** (pipelines more expensive): rule 1 needs the design with the least pipeline. Offshore DAC next to storage uses little pipeline and is likely in the region.
- **π < 1** (pipelines cheaper, e.g. **pipeline reuse**): rule 1 needs the design with the most pipeline, which is unlikely to be in the region. Use rule 3, and direct runs beyond.

### Several cost factors together

All of these can be combined, one axis per cost group (or none, where the group is proportional to existing axes):

```
C_φ(d) = C(d) + (ξ − 1)·K_mark(d) + (π − 1)·K_pipe(d) + (κ − 1)·K_DAC(d)
```

Exactness is checked per direction of change with rule 2, or per point with rule 3.

### What cannot be re-priced

Anything that changes **which designs are feasible** needs new runs or a separate exploration:

- platform cap, storage capacity and injection limits, which storage sites exist
- efficiencies, heat pump COP, DAC energy demand
- climate year (one exploration per climate year, then compare the regions)
- pipeline **distance**: it changes the pipeline cost (re-priceable) *and* the electricity for transport (a constraint, not re-priceable), so a distance change is only approximately a cost change

| Change | From one exploration? |
|---|---|
| Offshore more expensive (ξ > 1) | yes, exact if d_on is in the region (rule 1) |
| Offshore cheaper (ξ < 1) | yes, exact if d_offmax is in the region (rule 1); else as far as rule 3 allows |
| Pipelines more expensive (π > 1) | yes, exact if the least-pipeline design is in the region |
| Pipelines cheaper (π < 1), DAC cheaper (κ < 1) | as far as rule 3 allows; beyond that, direct runs |
| Several cost factors together | yes, one axis per cost group; check per direction (rule 2) or per point (rule 3) |
| Capacities, efficiencies, climate year | no |

---

## 11. Several capture targets in one exploration

The capture target is a constraint (Q(d) ≥ Q), not a cost, so it cannot be re-priced. But if **negative emissions Q(d) is an exploration axis**, one exploration contains all targets: the near-optimal designs for target Q are the part of the region with Q(d) ≥ Q.

Three things need care.

**The cost cap must suit every target.** A fixed cap ("ε above one optimum") is far too loose at low targets and may be too tight at high ones. Instead, let the cap rise with the target along a straight line:

```
C(d) ≤ C_ref + (1 + ε) · L(Q(d))

L(Q) = ΔC*(Q_min) + ( ΔC*(Q_max) − ΔC*(Q_min) ) · (Q − Q_min) / (Q_max − Q_min)
```

![Figure 5: rising cost cap over targets](Claude%20outputs/figs/fig5_cost_cap.png)

*Figure 5. The cost cap rises linearly with the target. Because the optimal cost ΔC\*(Q) is convex, the straight line L(Q) lies on or above it, so the window between the optimum and the cap is at least ε at every target, and wider in the middle.*

The optimal cost ΔC\*(Q) grows with the target in a convex way (it gets steeper at higher targets), so the straight line L(Q) lies **on or above** it everywhere. Every target therefore gets a window of at least ε. And because the cap is linear, the region stays convex, which ORACLE needs. (A cap proportional to ΔC\*(Q) itself would not be convex.)

**The rules of section 6 apply per target.** The extreme designs (d_on for ξ > 1, d_offmax for ξ < 1) must be in the region **at each target** you report. Check at Q_min, Q_max and at least one target in between.

**Resolution.** ORACLE's tolerance is a fraction of each axis's range. Across targets, the cost range is large, so 5 % of it may be as big as the onshore/offshore cost difference at the lowest target, which is exactly what we want to resolve. Hence the tolerance rule in section 13.

---

## 12. Conditions for all of this to work

1. **Track exactly the costs that are re-priced.** If ξ applies only to DAC, K_mark is proportional to S_off and no extra axis is needed. If it should also cover seawater heat pumps, platforms or cables, add their summed cost as **one** axis K_mark. The same goes for K_pipe.
2. **The region must contain the right extreme design** for each direction of change you report (rule 1 or 2), or each re-priced result must pass rule 3:
   - ξ > 1: d_on (all onshore)
   - ξ < 1: d_offmax (as much offshore as possible)
3. **ε must be wide enough** for condition 2 at every target (section 13, step 2).
4. **Bound the target range** (Q_min ≤ Q ≤ Q_max), with the rising cost cap. Do not explore from zero removal.
5. **Exploration variables must be linear** in the model variables. Capacities and costs are fine; **shares** (e.g. offshore share = S_off / (S_on + S_off)) are not. Compute shares afterwards.
6. **The changed parameter must only affect costs.** A markup that also changed the platform cap would break the argument.
7. **Report the accuracy.** The inner approximation gives an upper bound and the outer approximation a lower bound, so every threshold comes as a small interval.

---

## 13. Exploration setup

### Exploration dimensions

**Core (6 axes):**

| # | Name | Symbol | Definition in AdOpT | Why |
|---|---|---|---|---|
| 1 | System cost | C | `var_npv` (model level) | cost axis; lower edge C₁(x, Q) |
| 2 | Negative emissions | Q | `var_emissions_neg` (model level) | capture target; slices per target |
| 3 | Onshore DAC capacity | S_on | `var_size` of `DAC_Adsorption_onshore`, all nodes | "where" axis; gives K_on, and with S_off gives K_DAC |
| 4 | Offshore DAC capacity | S_off | `var_size` of `DAC_Adsorption_offshore`, all nodes | "where" axis; gives K_mark if the markup applies to DAC only; its range checks rule 1 for ξ > 1 and ξ < 1 |
| 5 | CO₂ pipeline cost | K_pipe | `var_capex` + fixed and variable O&M of all CO₂ networks | pipeline re-pricing; no-regret pipelines |
| 6 | Curtailment | Cu | generic production profile − generic production + RES curtailment (as in the current script) | flexible DAC operation at lower DAC cost (section 9) |

**Optional (add only if the question needs it; each axis costs iterations):**

| Name | Symbol | Definition | When to add |
|---|---|---|---|
| Marked-up offshore cost | K_mark | annualised CAPEX + fixed O&M of offshore DAC **and** seawater heat pumps (and other offshore components the markup should cover) | if the markup should go beyond DAC |
| Offshore DAC at storage nodes | S_off,st | `var_size` of `DAC_Adsorption_offshore` at nodes with CO₂ storage | to separate "next to storage" from "next to wind"; useful for the switch-on order at ξ < 1 |
| Grid investment cost | K_grid | `var_capex` of new electricity networks | to see whether DAC siting changes the grid |
| New wind capacity | P_wind | `var_size` of new onshore + offshore wind | to see how much extra generation each siting needs |

**Drop** from the current script: battery investment cost. It doesn't help answer the siting or curtailment question and costs iterations. (If flexible DAC at low cost competes with batteries for curtailed power, it can come back as an optional axis.)

### Constraints that define the region

| | Constraint | Note |
|---|---|---|
| R1 | all model constraints, incl. positive emissions ≤ reference | as in the target runs |
| R2 | Q_min ≤ Q(d) ≤ Q_max | replaces the fixed target; e.g. 5 % and 20 % of max. removal |
| R3 | C(d) ≤ C_ref + (1 + ε) · L(Q(d)) | rising cost cap (section 11); replaces `var_npv ≤ f* + ε·|f*|` |

### Settings

| Setting | Value | How to choose |
|---|---|---|
| ε | ≥ 1.5 × the largest of (C_on(Q) − C\*(Q)) / ΔC\*(Q) and (C_offmax(Q) − C\*(Q)) / ΔC\*(Q) over the targets; e.g. 0.10–0.20. For the DAC cost question, likely 0.2–0.3 | must contain d_on (ξ > 1) and d_offmax (ξ < 1) at every target (step 2 below), and the oversized-DAC designs down to the lowest κ of interest |
| tol | 0.02–0.05 | check: tol × (cost range) ≤ ¼ of the smallest onshore/offshore gap C_on(Q_min) − C\*(Q_min). If not, lower tol or weight the cost axis |
| Cost axis weight | 1 (default), 3–5 if needed | finer resolution on cost only; needs a small code change (section 14) |
| Method | ORACLE | guarantees convergence; the probabilistic method does not |
| Max. iterations | 100–200 | with 6 axes; more with optional axes |
| Typical days | same as the target runs | needed so that C_ref, C\*(Q), C_on(Q), C_offmax(Q) are comparable |
| Climate years | one exploration per year | then compare regions and lower edges |

### Steps, per climate year

1. **Collect reference costs** from existing runs: C_ref (No_DAC), C\*(Q) (Baseline), C_on(Q) (Onshore Only), and C_offmax(Q) (Offshore Only where the target is reachable offshore, else one LP that first maximises S_off and then minimises cost at that S_off). At Q_min, Q_max and one target in between, all as `var_npv` with the same typical days.
2. **Choose ε**: compute (C_on(Q) − C\*(Q)) / ΔC\*(Q) and (C_offmax(Q) − C\*(Q)) / ΔC\*(Q) at these targets, take the largest, multiply by 1.5. If only ξ > 1 is of interest, the first ratio is enough.
3. **Build L(Q)** from ΔC\*(Q_min) and ΔC\*(Q_max).
4. **Build the model** with R2 instead of the fixed target, solve the optimum at Q_min as the starting point.
5. **Create the explorer** with the 6 core axes and the cost cap R3; run `compute_bounds` (12 solves).
6. **Check the extreme designs (rule 1)**:
   - lo(S_off) = 0: covers ξ > 1
   - hi(S_off) = S_off,max(Q) (within tol): covers ξ < 1
   - optionally lo(K_pipe) = feasible minimum of K_pipe: covers π > 1
   - since the bounds are over the whole target range, repeat the S_off check per target by fixing Q (one LP each)
7. **Run ORACLE** until the gap between inner and outer approximation is below tol.
8. **Post-process** (no new model runs):
   - for each target Q and each cost change (ξ above or below 1, π, κ): minimise C + Σ_k (φ_k − 1)·K_k over the inner approximation (upper bound) and over the outer approximation (lower bound), restricted to Q(d) ≥ Q
   - mark each result as exact (rule 1, 2 or 3 holds) or conservative (none holds)
   - derive ξ_first(Q), ξ_sat(Q), the optimal S_off over ξ from below to above 1, and the near-optimal S_off range for each ξ
   - for κ: record S_on + S_off and Cu at the minimiser, and find κ\*
   - list infrastructure that appears in **every** design (no-regret pipelines and storage sites)
9. **Cross-check** with direct runs (section 15).

---

## 14. Status of the current script and code changes

`main_dac_offshore_explore_near_optimal.py` already has offshore DAC capacity, NPV and negative emissions as axes, so the main ingredients are there. What needs to change:

- [ ] **Start point**: the optimum at Q_min instead of the No_DAC baseline design
- [ ] **Target range**: add Q_min ≤ Q ≤ Q_max (R2)
- [ ] **Cost cap**: replace the fixed cap `var_npv ≤ f* + ε·|f*|` (here 20 % of total NPV) by the rising cap R3. Total North Sea system cost is so large that even 1 % of it is about the size of the whole DAC bill, so the current setting makes almost everything "near-optimal".
- [ ] **Axes**: replace battery cost by S_on and K_pipe; keep curtailment
- [ ] **Feasible extremes** for rule 1: a small helper that, with the cost cap deactivated, maximises or minimises one axis at a fixed target (e.g. S_off,max(Q)). This can reuse the explorer's solver with `const_cost` deactivated.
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

## 15. Cross-check

A **direct sweep** is cheap and easy to explain: re-optimise at a few cost factors, at one or two targets and one climate year, and record cost and offshore capacity.

- **ξ = 0.6, 0.8, 1.2, 1.4, 1.6**: the re-optimised costs should fall **inside the ORACLE interval** from step 8, on both sides of parity.
- **π = 1.5**, and **π = 0.5** to see how far rule 3 carries for pipeline reuse.
- **κ = 0.9, 0.8, …, 0.4** for the DAC cost question. If κ\* lies below the range where the exploration is exact, this sweep is the main result and the exploration adds the freedom of choice around it.

The sweep only answers "what is optimal at this cost". The exploration answers that **plus** the near-optimal range at each cost, all targets in between, and the infrastructure every good design needs.

---

## 16. Summary

| | Keep parity design fixed | Re-optimise for each value | Near-optimal space at parity |
|---|---|---|---|
| System can adapt to the cost change | ✗ | ✓ | ✓ |
| Offshore more expensive (ξ > 1) | conservative | exact | exact if d_on is in the region |
| Offshore cheaper (ξ < 1) | conservative | exact | exact if d_offmax is in the region |
| Pipelines more expensive (π > 1) | conservative | exact | exact if the least-pipeline design is in the region |
| Pipelines or DAC cheaper (π, κ < 1) | conservative | exact | exact as far as rule 3 allows; needs larger ε |
| Model runs | 1 | 1 per value, per target | 1 exploration per climate year (+ a few LPs for the checks) |
| All targets in a range | ✗ | 1 run per target | ✓ |
| Freedom of choice | ✗ | ✗ | ✓ |
| No-regret infrastructure | ✗ | ✗ | ✓ |
| Capacities, efficiencies, climate year | ✗ | ✓ | ✗ (needs new runs) |

**The one rule to remember:** a cost change can be read from the near-optimal space exactly if the region contains the feasible design that benefits most from the change: for a cost increase, the one using **least** of that cost; for a decrease, the one using **most**. If you are not sure, check that the cost cap is not binding at the re-priced optimum.
