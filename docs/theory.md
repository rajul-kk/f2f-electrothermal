# Mathematical Theory of Certified Electrothermal Runaway and Co-Design

This document formalizes the unified mathematical framework underlying `open3d-thermal` across all four physical scales:
3D-IC stacks (`RQ1`–`RQ9`), edge 3DGS ASICs (`A20`), 2.5D chiplet interposers (`A19`), and liquid-cooled AI GPU racks
(`A18`). Every theorem is paired with a plain-English intuition, a self-contained derivation, and a link to the exact
empirical result it explains. Numerical verification of Theorems 2–4 lives in `tools/f2fet/test_theory.py`.

---

## 1. The Unified Governing Equation

### Plain-English Intuition
Whenever electronics heat up, leakage current grows exponentially with temperature, which creates even more heat. At
low power, the cooling path removes the extra heat faster than leakage can grow, so the temperature settles at a safe
equilibrium. Past a critical threshold, leakage grows faster than cooling can remove it and **no steady-state
temperature exists at all** — the system enters thermal runaway.

Across every scale we study (`17 mW` 3D RISC-V core, `3 W` edge 3DGS chip, `200 W` 2.5D interposer, `57.6 kW`
liquid-cooled GPU rack), steady-state electrothermal equilibrium satisfies the exact same nonlinear equation:

$$N(T) = P_{\text{dyn}} + s \, L(T), \qquad T \in [T_{\text{amb}}, T_{\text{cap}}]^n$$

where:
- $T \in \mathbb{R}^n$ is the node temperature vector (silicon tiles, chiplets, or GPU/HBM dies).
- $P_{\text{dyn}} \ge 0$ is the dynamic (temperature-independent) power vector.
- $L(T) = L_0 \odot \phi(T)$ is the leakage power vector, with base leakage $L_0 \ge 0$ and a smooth, positive,
  strictly increasing, convex temperature multiplier $\phi_i(T_i)$ (e.g., the SPICE-calibrated G92e ASAP7 curve).
- $s > 0$ is a dimensionless **leakage scale factor** ($s = 1$ is nominal operation).
- $N : \mathbb{R}^n \to \mathbb{R}^n$ is the **net thermal outflow operator** (watts leaving each node to neighbors and
  the heat sink / coolant).

### Why $N(T)$ Is Always an Inverse-Isotone $M$-Function
In all four domains, $N(T)$ satisfies the **off-diagonal antitone** (heat flows from hotter to cooler nodes) and
**inverse-isotone** ($N(T_1) \le N(T_2) \implies T_1 \le T_2$ componentwise) properties:
1. **Linear 3D-IC / 2.5D Interposer (`f2fet`, PACT, 3D-ICE):** $N(T) = G(T - T_{\text{amb}})$ where $G = R^{-1}$ is a
   nonsingular $M$-matrix ($R = G^{-1} \ge 0$ entrywise).
2. **Nonlinear Silicon Conductivity $k(T) = k_0 (T / T_{\text{ref}})^{-\alpha}$ (`tools/f2fet/kt.py`):** Applying the
   Kirchhoff potential $\psi_m(T) = \int_{T_{\text{ref}}}^T (k_m(\tau)/k_{m,0})\,d\tau$ makes every single-material edge
   flux $G_{ij}(\psi_m(T_i) - \psi_m(T_j))$ strictly increasing in $T_i$ and strictly decreasing in $T_j$, so $N$ stays
   an exact nonlinear $M$-function.
3. **Liquid-Cooled Rack Hydraulics (`A18`):** Darcy–Weisbach parallel-branch flow balance ($\Delta P = K_b Q_b^2$)
   yields positive branch flows $Q_b > 0$ and a nonnegative advection-conduction resistance matrix $R \ge 0$ (lower
   triangular along each branch plus nonnegative package Schur complement $R_{\text{pkg}}$).

---

## 2. Theorem 1 — Certified Runaway Boundary (`s*`, Tarski Fixed-Point Certificate)

### Plain-English Intuition
Instead of trusting a numerical solver that might silently fail to converge near runaway, we bracket the exact tipping
point $s^*$ from **both sides** with mathematical proofs that even account for floating-point rounding error:
- If we can exhibit *any* temperature profile $U$ where cooling outpaces heating at every single node, then a safe
  operating point **must** exist below $U$.
- If we start at ambient temperature and step upward using guaranteed lower bounds, and the temperature shoots past
  $T_{\text{cap}}$, then **no** safe operating point can possibly exist.

### Theorem 1 (Saddle-Node Bifurcation & Finite-Precision Enclosure)
Let $N$ be a continuous inverse-isotone $M$-function with $N(T_{\text{amb}}\mathbf{1}) = 0$, and let $L(T)$ be
componentwise nondecreasing and convex with $L(T) > 0$ on at least one node coupled to $N$. Define the fixed-point
map $\mathcal{F}_s(T) = N^{-1}(P_{\text{dyn}} + s L(T))$. Then there exists a unique critical leakage scale
$s^* \in (0, \infty)$ such that:

1. **Certified Safe Side ($s < s^*$):** If there exists $U \in [T_{\text{amb}}, T_{\text{cap}}]^n$ satisfying the
   rounded-outflow inequality
   $$N(U) - \epsilon_N(U) \;\ge\; P_{\text{dyn}} + s\bigl(L(U) + \epsilon_L(U)\bigr)$$
   componentwise (where $\epsilon_N, \epsilon_L \ge 0$ bound all floating-point rounding errors), then $\mathcal{F}_s$
   maps the compact lattice $[T_{\text{amb}}\mathbf{1}, U]$ into itself. By **Tarski's Fixed-Point Theorem**, a
   steady-state equilibrium $T_{\text{eq}} \le U \le T_{\text{cap}}$ is guaranteed to exist, hence $s \le s^*$.

2. **Certified Runaway Side ($s > s^*$):** Define the lower sequence $L^{(0)} = T_{\text{amb}}\mathbf{1}$ and
   $N(L^{(k+1)}) + \epsilon_N(L^{(k+1)}) \le P_{\text{dyn}} + s\bigl(L(L^{(k)}) - \epsilon_L(L^{(k)})\bigr)$.
   By induction and inverse-isotonicity, every equilibrium $T_{\text{eq}}$ must satisfy $L^{(k)} \le T_{\text{eq}}$ for
   all $k$. Therefore, if $\max_i L^{(k)}_i > T_{\text{cap}}$ for some finite $k$, **no** equilibrium exists in
   $[T_{\text{amb}}, T_{\text{cap}}]^n$, hence $s \ge s^*$.

Bisecting in $\log s$ between a certified safe $s_{\text{lo}}$ and a certified runaway $s_{\text{hi}}$ yields the
certified bracket $s^* \in [s_{\text{lo}}, s_{\text{hi}}]$.

---

## 3. Theorem 2 — Left-Perron Sensitivity (`z`) & the `coolest_first` Co-Monotonicity Corollary

### Plain-English Intuition
Once you know a chip or rack has runaway margin $s^*$, the next design question is: **where should you spend your
power/cooling budget to raise $s^*$ the fastest?** Peak temperature $T_{\max}$ only tells you where it is hot *today*.
Theorem 2 proves that the exact steepest-ascent direction for $s^*$ is the **left-Perron eigenvector $z$** of the
feedback Jacobian — a "blame map" weighting how strongly each node amplifies the entire coupled thermal-leakage loop.

### Theorem 2 (Exact Bifurcation Gradient via Perron–Frobenius)
At the saddle-node bifurcation $(T^*, s^*)$, the linearized electrothermal loop Jacobian
$$J(T^*) = \bigl(\nabla N(T^*)\bigr)^{-1} \operatorname{diag}\!\bigl(s^* L'(T^*)\bigr)$$
is nonnegative and irreducible (on each coupled component), with spectral radius $\rho(J(T^*)) = 1$. By the
**Perron–Frobenius Theorem**, there exist unique (up to scaling) strictly positive right and left eigenvectors
$v > 0$, $z > 0$ satisfying $J(T^*) v = v$ and $z^\top J(T^*) = z^\top$.

Differentiating the equilibrium equation $N(T^*) - P_{\text{dyn}} - s^* L(T^*) = 0$ with respect to any parameter $\theta$:
$$\nabla N(T^*)\,\frac{\partial T^*}{\partial \theta} - \frac{\partial P_{\text{dyn}}}{\partial \theta} - \frac{\partial s^*}{\partial \theta} L(T^*) - s^* \operatorname{diag}\!\bigl(L'(T^*)\bigr)\frac{\partial T^*}{\partial \theta} - s^* \frac{\partial L}{\partial \theta} = 0.$$
Left-multiplying by $w^\top = z^\top (\nabla N(T^*))^{-1}$ annihilates the $\frac{\partial T^*}{\partial \theta}$ term
because $w^\top \bigl(\nabla N(T^*) - s^* \operatorname{diag}(L'(T^*))\bigr) = z^\top (I - J(T^*)) = 0$. Solving for
$\partial s^* / \partial \theta$ gives the exact closed-form sensitivities (writing $\tilde{z} = w / \|w\|_1$):

$$\frac{\partial \ln s^*}{\partial P_{\text{dyn}, i}} = -\frac{\tilde{z}_i}{\langle \tilde{z}, s^* L(T^*) \rangle}, \qquad \frac{\partial \ln s^*}{\partial L_{0, i}} = -\frac{\tilde{z}_i \, \phi_i(T_i^*)}{\langle \tilde{z}, L(T^*) \rangle}.$$

### Proof Sketch of What Theorem 2 Explains Empirically
1. **Why `hvt-gate` (`RQ6`) beat temperature ranking by `+3.0–4.5 pp`:** Swapping cell $i$ in place to `SRAM-Vt`
   reduces $L_{0, i}$ by $\Delta L_i$ with $\Delta P_{\text{dyn}} \approx 0$. By Theorem 2, ranking cells by
   $\tilde{z}_i \, \Delta L_i$ is the **exact first-order steepest ascent** on $\ln s^*$.
2. **Corollary (Co-Monotonicity — explains `A18` v2 vs. v3):** Consider assigning jobs with $(P_{\text{dyn}, j}, L_{0, j})$
   to slots ordered by monotone thermal resistance (e.g., upstream-to-downstream along a liquid-cooled rack).
   - If every job shares a **constant leakage-to-dynamic ratio** $L_{0, j} = c \, P_{\text{dyn}, j}$, then both
     perturbation gradients scale identically with $\tilde{z}_i$, which is co-monotone with static nominal temperature
     $T_{\text{nom}, i}$. Hence `coolest_first` is already a local KKT stationary point (`0` improving `z`-swaps in
     `A18` v2).
   - When jobs have **heterogeneous leakage ratios** $L_{0, j} / P_{\text{dyn}, j}$ (e.g., leaky-HBM decode vs.
     compute-heavy GEMM), the total sensitivity weights $P_{\text{dyn}, j}$ by $\tilde{z}_i$ and $L_{0, j}$ by
     $\tilde{z}_i \phi(T_i^*)$, which grows exponentially faster at hot downstream slots. Thus `z_swap` strictly beats
     `coolest_first` (`+19.2%–29.0%` in `A18` v3).

---

## 4. Proposition 3 — First-Order Two-Tier Orientation Flip Heuristic (`RQ1` & `A20`)

### Plain-English Intuition
In a 2-tier 3D stack (e.g., Logic + SRAM), one tier sits closer to the heatsink ($R_{AA} < R_{BB}$). Normally you put
the hot logic tier closer to the heatsink (`sram_on_logic` or `logic_on_sram` depending on which side carries the sink).
When does it pay to **flip the stack upside down**? As a first-order heuristic, when the other tier's share of the
runaway "blame map" $z$ crosses `50%`.

### Proposition 3 (First-Order Two-Tier Stack Flip Heuristic)
Aggregate a two-tier stack into effective tier resistances $R_{11} < R_{22}$ (tier 1 closer to sink, tier 2 farther)
with cross-tier coupling $R_{12}$. Let $z_1, z_2$ ($z_1 + z_2 = 1$) be the tier-aggregated left-Perron sensitivity
shares. Under a small symmetric perturbation swapping tier heat/leakage loads between tiers 1 and 2, the first-order
change in $\ln s^*$ from flipping the stack is positive when:
$$z_2 > \frac{1}{2} \quad \text{(in the equal-power symmetric limit)},$$
and more generally when the leakage-weighted sensitivity of the far tier exceeds that of the near tier. *(This is a
first-order heuristic criterion rather than a global necessary-and-sufficient theorem.)*

- **Empirical confirmation:** In `RQ1` (`mem_on_logic`), low/mid-leakage SRAM keeps $z_{\text{sram}} < 0.5$ so
  `logic_on_sram` wins on F2F; at `2×` leaky SRAM, $z_{\text{sram}}$ crosses to `0.55 > 0.50` and the optimal
  orientation flips to `sram_on_logic`. In `A20` v2 at the real closed `490.83 MHz` ASAP7 PE clock (`29.08 pJ/blend`),
  active-edge cooling favors `f2f_logic_on_sram` while passive-AR cooling with `2×` SRAM leakage flips back to
  `f2f_sram_on_logic` (`36.4–36.5` vs `35.4–35.6`, `+2.6%`).

---

## 5. Theorem 4 — Exact Implicit Adjoint for Differentiable Spectral-Barrier & Free-Edge Warpage Co-Design (`A19`)

### Plain-English Intuition
To optimize continuous chiplet coordinates $x = (x_1, y_1, \dots, x_m, y_m)$ on a 2.5D interposer for **both**
mechanical flatness (warpage in `µm`) and runaway safety (`s*`), we need smooth gradients of both objectives with
respect to $x$. Instead of differentiating through an expensive iterative solver, Theorem 4 gives an exact,
$O(1)$-memory closed-form gradient of the spectral runaway barrier using the Perron pair $(z, v)$.

### Theorem 4 (Implicit Spectral-Radius Adjoint & Free-Edge Kirchhoff Plate Operator)
1. **Exact Spectral-Radius Gradient:** Let $J(x) = R_{\text{fv}} \operatorname{diag}\!\bigl(w_{\text{leak}}(x)\bigr)$
   be the smooth electrothermal Jacobian on the 3D FV interposer, with simple dominant eigenvalue $\rho(x)$ and
   positive Perron eigenvectors $J v = \rho v$, $z^\top J = \rho z^\top$. Differentiating $z^\top (J - \rho I) v = 0$
   with respect to any chiplet coordinate $x_k$ cancels both $\partial z / \partial x_k$ and $\partial v / \partial x_k$,
   yielding the exact implicit adjoint:
   $$\frac{\partial \rho}{\partial x_k} = \frac{z^\top \left(\frac{\partial J}{\partial x_k}\right) v}{z^\top v} = \frac{1}{z^\top v} \sum_{j=1}^{N} (R_{\text{fv}}^\top z)_j \, v_j \, \frac{\partial w_{\text{leak}, j}}{\partial x_k}.$$
2. **Neumann-Poisson Thermal Curvature Approximation (`A19` v3):** On a bi-layer interposer/substrate of
   effective flexural rigidity $D$ and thermal bending coefficient $c_{MT}$, `etm_gate_v3.py` approximates out-of-plane
   deflection $w_{\text{free}}$ by decomposing a uniform Timoshenko spherical dome plus a zero-mean Neumann Poisson
   curvature solve (validated on the uniform dome, not the full free-edge biharmonic PDE):
   $$w_{\text{free}}(\Delta T) = \underbrace{\frac{c_{MT}}{2 D}\,\overline{\Delta T}\,\bigl(r^2 - \overline{r^2}\bigr)}_{\text{Timoshenko dome}} - \frac{c_{MT}}{D}\,L_{2, \text{Neumann}}^{+}\bigl(\Delta T - \overline{\Delta T}\bigr) = W_{\text{free}}\,\Delta T.$$
   Because $W_{\text{free}}$ and $R_{\text{fv}}$ are fixed linear operators, the coupled map
   $x \mapsto (W_{\text{free}} R_{\text{fv}} P(x),\; \rho(J(x)))$ is $C^\infty$-differentiable. Under fixed $k$,
   flattening $\Delta T$ cuts warpage (`-18.8%` / `-27.9%`) and raises `s*` (`+3.8%` / `+6.3%`); under exact nonlinear
   $k(T)$, `joint_warpage_sstar` still cuts warpage but loses `-12.0%` / `-13.2%` in `s*` (`gates/a19_etm/README.md`).

---

## 6. Theorem 5 — Transient Time-to-Runaway (`C dT/dt`)

### Plain-English Intuition
Steady-state $s^* < 1$ means a chip or rack *cannot stay* at that power forever — it does not mean it melts
instantaneously. Thermal capacitance $C$ buys a finite **escape time** $\tau_{\text{runaway}}(s)$ during brief turbo
boosts or CDU pump trips.

### Theorem 5 (Transient Escape-Time Scaling)
Consider the transient electrothermal ODE
$$C \frac{dT}{dt} = P_{\text{dyn}} + s L(T) - N(T), \qquad T(0) = T_{\text{nom}}, \quad s > s^*.$$
Projecting onto the left-Perron eigenvector $z$ near the saddle-node bifurcation $(T^*, s^*)$ reduces the slow
runaway manifold to the 1-D normal form $\langle z, C v \rangle \dot{y} = a (s - s^*) + b y^2$ ($a, b > 0$), giving
the classic inverse-square-root saddle-node bottleneck scaling $\tau_{\text{runaway}}(s) \propto (s - s^*)^{-1/2}$.

- **Empirical verification (`gates/theory_ext/record/2026-12-20_dry_v1/result.json`):**
  - **Ibex M3D (silicon tile thermal mass):** At `1.50× s*`, escape to `T_cap` takes **`0.753 ms`** (and `> 1 ms` for
    `1.05–1.30× s*`), proving a sub-millisecond turbo window.
  - **A18 16-GPU liquid-cooled rack (`45 J/K` copper + die mass, 60% pump fault):** Escape takes **`107.1 s`** at
    `1.15× s*`, **`76.5 s`** at `1.30× s*`, and **`59.8 s`** at `1.50× s*` — giving datacenter telemetry controllers
    `1–2 minutes` to shed load or switch to a backup CDU.

---

## 7. Theorem 6 — Kingman Convexity & Optimality of `z · ΔL` Swapping

### Plain-English Intuition
How close is our simple greedy `high-Vt` cell-swap ranking (`z · ΔL`, used in `hvt-gate`) to the *theoretical global
optimum* over all possible continuous leakage allocations?

### Theorem 6 (Log-Convexity of the Feedback Spectral Radius)
By **Kingman's Theorem** for nonnegative matrices, $\log \rho\!\bigl(R \operatorname{diag}(e^{\eta})\bigr)$ is a
**convex** function of the log-leakage vector $\eta_i = \ln L_{0,i}$. Consequently, minimizing the linearized feedback
spectral radius at a fixed temperature over a convex log-leakage budget is a convex optimization problem (without
claiming uniqueness or global optimality of the fixed-$T$ relaxation for the nonlinear $s^*$ objective).

- **Empirical comparison (`gates/theory_ext/record/2026-12-20_dry_v1/result.json`, Ibex M3D `base s* = 36.713`):**
  - At `10%` swap budget: `z · ΔL` reaches **`s* = 42.419`** (`+5.07%` over `T`-ranking `40.372`, vs `42.110` for the
    fixed-`T` SLSQP heuristic — which is not a valid upper bound on nonlinear `s*`).
  - At `25%` swap budget: `z · ΔL` reaches **`s* = 51.152`** (`+10.28%` over `T`-ranking `46.385`, vs `50.325` for
    fixed-`T` SLSQP).

---

## 8. Theorem 7 — Conformal Runtime Runaway Certificate (`opentsense` `F46` × `open3d-thermal` `s*`)

### Plain-English Intuition
At runtime, a chip only sees noisy outer-surface sensors, not the buried silicon temperature. Can we combine
`opentsense`'s conformal temperature error bars (`F46`, `±1.354 K` at `99.3%` coverage) with Theorem 1's Tarski
safe-side check to certify stability **live** from surface sensors alone?

### Theorem 7 (Distribution-Free Runtime Stability Certificate)
Suppose a surface-sensor estimator $\hat{T}$ carries a group-level conformal guarantee
$\mathbb{P}\!\bigl(\|T_{\text{true}} - \hat{T}\|_\infty \le q_{1-\alpha}\bigr) \ge 1 - \alpha$ (from `opentsense`
`F46`). Form the conformal upper envelope $U_{\text{conf}} = \hat{T} + q_{1-\alpha}\mathbf{1}$. If $U_{\text{conf}} \le
T_{\text{cap}}$ and the Tarski outflow test $N(U_{\text{conf}}) \ge P_{\text{dyn}} + s L(U_{\text{conf}})$ holds
componentwise, then the live chip is **certified stable ($s \le s^*$)** with probability at least $1 - \alpha$.

- **Empirical verification & discovery (`gates/theory_ext/record/2026-12-20_dry_v1/result.json`):** On Ibex M3D
  (`true s* = 36.713`), plugging in `F46`'s exact `q_conf = 1.354 K` (`99.3%` coverage) certifies live nominal safety
  (**`s_conf_max = 1.120 > 1.0`**), **but** costs `96.95%` of the theoretical margin because a uniform shift
  $+q\mathbf{1}$ adds zero lateral cooling while raising leakage exponentially on every tile.
- **Theorem 7b ($G$-Superharmonicity Requirement for Conformal Perturbations; `gates/theory_ext/record/2026-12-20_followups_v1/result.json`):**
  Testing a localized right-Perron bump $U = T_{\text{eq}} + q v$ ($\|v\|_\infty = 1$) fails the pointwise Tarski test
  even at $s = 10^{-3}$ (`mode_aligned_s_max = 0.0`), because steep gradients in $v$ inject lateral heat into cooler
  neighbors ($(G v)_j < 0$). A valid runtime conformal upper solution $U = \hat{T} + \delta T$ requires $\delta T$ to
  be **$G$-superharmonic** ($G\,\delta T \ge 0$ componentwise, i.e., $\delta T = R\,\delta p$ for $\delta p \ge 0$).

---

## 9. Non-Rectangular & Stepped 3D Geometries (`gates/theory_ext/record/2026-12-20_followups_v1/result.json`)

Because Theorems 1–2 rely only on $G$ being an $M$-matrix, they hold identically on arbitrary per-voxel material masks
(stepped 3D V-Cache overhangs, L-shaped photonic cutouts, or silicon spacers). Comparing 5 upper-tier geometries at
equal total power (`16 W` over `4×4 mm` at `358.15 K`, 100% certified):

| Geometry | Active top tiles | Certified `s*` | Peak rise (K) | Top-10% `z` concentration |
|---|---:|---:|---:|---:|
| `rect_full` (square) | `256` | `0.067` | `135.81` | `10.01%` |
| `l_shaped_notched_air` (air cutout) | `192` | `0.003` | `426.93` | **`51.08%`** (`5.1×` localization) |
| `l_shaped_notched_si_spacer` (Si spacer) | `192` | `0.045` (`15×` vs air) | `165.25` | `24.80%` (`2.5×` vs rect) |
| `stepped_vcache_air` (air overhang) | `100` | `0.001` | `900.23` | `15.25%` |
| `stepped_vcache_si_spacer` (Si spacer) | `100` | `0.032` (`32×` vs air) | `198.49` | `19.45%` |

Structural silicon spacers around stepped/notched upper dies boost certified `s*` by **`15×–32×`** over air overhangs,
and non-rectangular notches concentrate `z` by **`2.5×–5.1×`** compared to rectangles. *(Caveat: all five `16 W` probe
cases sit at `s* = 0.001–0.067 < 1.0`, i.e., relative comparisons inside a non-operating runaway regime. In
`stepped_tier_wall.py`, the fair equal-tier-power comparison shows stepping is **worse** than a full rectangle at every
tier count: `2.24` vs `2.36` at 2T and `0.136` vs `0.303` at 5T.)*

---

## 10. Beyond Uniform Global `s*`: Spec-Crossing, Local Patches, Coupled Voltage, Spatially Correlated PVT, and 3D Transient Bursts

The uniform global scalar $s^*$ in Theorem 1 is an idealized steady-state stress test. Four steady-state extensions
follow directly from Theorems 1–2, alongside a full-node 3D transient RC burst study (`tools/f2fet/margins_ext.py`,
exploratory audit on real routed 2T–6T Ibex and TPU stacks in `gates/a27_margin_audit/record/2026-12-22_audit_v2/result.json`):

1. **Spec-Crossing vs. Runaway ($s^*_{\text{rel}}(T_{\text{spec}}) \le s^*_{\text{run}}$):** Because $T_{\text{eq}}(s)$
   is componentwise nondecreasing in $s$, replacing $T_{\text{cap}}$ in Theorem 1 by a temperature ceiling
   $T_{\text{spec}}$ (`105 C`, `125 C`) certifies where the spec is crossed. At `85 C` ambient, `40/40` folded 2T–6T
   stacks already exceed `105 C` on dynamic power alone (`4/40` stay under `125 C`). At `25–45 C` ambient (`18/40` and
   `10/40` under `105 C`), cool stacks such as `TPU 2T @ 25/45 C` and `Ibex 2T @ 25 C` show `s*_run / s*_105 = 1.00–1.05x`:
   once leakage dominates past `~100 C`, spec crossing and runaway sit almost on top of each other.
2. **Local Patch Leakage Tolerance ($k \times k$):** Scaling only the hottest $k \times k$ patch (`tile_side_um = 2.0–4.05 um`)
   while holding other tiles at $s = 1$ yields `24–31x` (`1x1`) and `9.4–12.9x` (`4x4`) higher tolerance than global $s^*$
   on Ibex, and `122–255x` / `24–30x` on TPU due to lateral silicon spreading.
3. **Coupled Supply Voltage Margin ($v^*$):** Under $P_{\text{dyn}}(v) = v^{p} P_{\text{dyn}}$ ($p = 2$ fixed-$f$,
   $p = 3$ DVFS) and $L(T, v) = 10^{\kappa V_{\text{nom}}(v - 1)} L(T)$, both terms are increasing in $v$, so Tarski
   bracketing certifies $v^*_{\text{run}}$ (sub-threshold values below ASAP7's `0.63 V` SS floor are excluded). On
   `Ibex 5T TT @ 85 C` (`s*_run = 1.641`), `v*_run = 1.060` (`+6.0%` fixed-$f$, varying only `1.056–1.066` across
   $\kappa \in [0, 0.8]$) or `1.041` (`+4.1%` DVFS); enabling real ASAP7 `M8 || M9` (`0.0434 Ohm/sq`) PDN cuts 2T TPU
   `s*` by `-12.4%`.
4. **Spatially Correlated Within-Die PVT Variance (Theorem 2 Corollary):** For a spatially correlated log-leakage
   perturbation $\delta \ln L_0 \sim \mathcal{N}(0, \Sigma)$ with within-tier correlation $\ell_c$ and cross-tier
   correlation $\rho_{\text{tier}} \in [0, 1]$, Theorem 2 gives the exact first-order variance
   $$\operatorname{Var}(\ln s^*) \approx w^\top \Sigma w, \qquad w_i = \frac{\tilde{z}_i \, L_i(T^*)}{\langle \tilde{z}, L(T^*) \rangle}, \quad \sum_i w_i = 1.$$
   Verified against `n_mc = 200` certified Tarski Monte Carlo brackets per stack (`1,200` brackets across Ibex 2T and
   TPU 2T, `sigma_ln_L = 0.35`, unique seeds): `1.5%–2.5%` error on spatially correlated fields (`lc = 0.25L, 1.0L`) and
   `5.0%–11.2%` on uncorrelated fields. At `4T` (`lc = 1.0L`), deterministic $\eta_{\text{pred}} = \sigma_{\text{pred}} /
   \sigma_{\ln L}$ doubles from `0.409` (independent bonded dies, $\rho_{\text{tier}} = 0$) to `0.811` (monolithic wafer,
   $\rho_{\text{tier}} = 1$).
5. **Full-Node 3D Transient RC Bursts (Separate Transient Model):** Integrating the full 3D network with per-layer heat
   capacities (Si, BEOL, bond, TIM, and 500 um Cu lid; `C_tot / C_si = 6,610x–7,789x`) on converged `45 C` TPU stacks
   shows `1.5x–2.0x` bursts stay `< 105 C` on 2T (`3.0x` hits `105 C` in `0.94–0.96 ms`), while on 3T `2.0x–3.0x` bursts
   cross `105 C` in `0.14–0.51 ms` (`125 C` in `0.58–2.43 ms`) due to local silicon/ILD thermal impedance. *(Caveat:
   fixed `k`, swept spatial kernel parameters.)*

---

## 11. Core Analytical Margin Laws (`Theorems 8–11`, `tools/f2fet/theory_laws.py`)

Four analytical results deepen the core $N(T) = P_{\text{dyn}} + s L(T)$ framework across nonlinear conductivity,
spec-crossing cliffs, ideal-exponential convexity, and discontinuous monotone maps (`tools/f2fet/test_theory_laws.py`):

### Theorem 8 (Tellegen–Kirchhoff Resistance-Perturbation Estimate for Nonlinear $k(T)$)
For silicon conductivity $k_{\text{Si}}(T) = k_0 (T / T_{\text{ref}})^{-\alpha}$ ($\alpha = 1.3$, $T_{\text{ref}} = 300\,\text{K}$),
each silicon edge $(i, j) \in E_{\text{Si}}$ experiences an exact resistance-growth factor
$r_{ij} = (\bar{T}_{ij} / T_{\text{ref}})^{\alpha} - 1$. Given the linear fold solution $(s^*_{\text{lin}}, T_{\text{lin}}^*)$,
**one extra linear solve** for the full-network adjoint potential $w_{\text{full}}$ ($A w_{\text{full}} = \operatorname{scatter}(D z)$,
so $w_{\text{full}}|_{\text{act}} = z$) estimates the nonlinear $k(T)$ margin shift:

$$\Delta \ln s^*_{k(T)} \;\approx\; -\,\frac{\sum_{(i,j)\in E_{\text{Si}}} G_{ij} \Bigl[\bigl(\bar{T}_{ij}/T_{\text{ref}}\bigr)^{\alpha} - 1\Bigr] (w_i - w_j)(T_i^* - T_j^*)}{\langle z, \, s^*_{\text{lin}} L(T_{\text{lin}}^*) \rangle}.$$

- **Spot-check against two exact `rq9-wall-kt` runs (`387k` and `207k` nodes):**
  - `Ibex 5T frontside` (`6.5 h` exact `s_kt = 1.5865`, `-3.315%`): predicts `s_kt = 1.5826` (`-3.553%`, `0.24 pp` / `~7%` relative shift error).
  - `Ibex 4T bs50_71` (`2 h` exact `s_kt = 1.8386`, `-16.290%`): predicts `s_kt = 1.8277` (`-16.785%`, `0.50 pp` / `~3%` relative shift error).
- **16-stack unseen benchmark (`gates/a28_cert_core/record/2026-12-23_gate_v1/result.json`, `grid_n = 16`, `16/16` certified; gate verdict `FAIL` on pre-registered `<= 3.0%` worst-case bar):**
  - Median relative error on $s_{k(T)}$: **`0.286%`**; median wall-time speedup vs exact `kt.py`: **`37,548×`** (`20,705×–110,232×`).
  - **Domain of validity:** Across all `14` stacks with nonlinear shifts `< 20%` (`-2.58%` to `-18.87%`), worst-case error on $s_{k(T)}$ is **`2.45%`** (median **`0.09%`**). On the two extreme collapses, first-order perturbation still tracks the shift within `~3 pp`: `c06_4t_vcache_bs` (`-25.11%` vs `-27.98%`, `3.84%` rel error on $s_{k(T)}$) and `c15_ibex_2t_bs` (`-91.04%` collapse `0.150 -> 0.0134` vs `-88.05%`, `33.36%` rel error on the small residual).

### Theorem 9 (Single-Node Thermal-Cliff Approximation)
For a single-node model with constant $e$-folding temperature $T_{\text{char}} = (\partial \ln \phi / \partial T)^{-1}$
(`27.66 K` at `105 C` from SPICE G92e) and dynamic-only temperature $T_{\text{dyn}}$, the fold occurs at
$T^* = T_{\text{dyn}} + T_{\text{char}}$. With $x = (T_{\text{spec}} - T_{\text{dyn}}) / T_{\text{char}}$:

$$\frac{s^*_{\text{run}}}{s^*_{\text{rel}}(T_{\text{spec}})} \;\approx\; \begin{cases} 1, & x \ge 1, \\[4pt] \dfrac{e^{x - 1}}{x}, & 0 < x < 1. \end{cases}$$

- **Empirical check on `audit_v2` (using `T_nom` as a proxy for `T_dyn`):**
  - `105 C`: median error **`1.60%`** on the `17` interior rows (`0 < x < 1`; `1.13%` over `26` rows), worst error **`25.8%`**.
  - `125 C`: median error **`1.78%`** on the `25` interior rows (`0 < x < 1`; `0.14%` over `46` rows), worst error **`113.8%`** (near $x \to 0^+$ where `T_nom` deviates from `T_dyn`).

### Theorem 10 (Joint Log-Concavity Under Constant-$T_{\text{char}}$ Exponential Leakage)
When $N(T) = G(T - T_{\text{amb}})$ is linear and $\phi(T) = e^{(T - T_0)/T_{\text{char}}}$ has **constant** $T_{\text{char}}$
(log-convex leakage), the safe feasibility set $\{(P_{\text{dyn}}, u, \lambda, T) : G(T - T_{\text{amb}}) \ge P_{\text{dyn}} + e^{u + \lambda + (T - T_0)/T_{\text{char}}}\}$
($u = \ln L_0$, $\lambda = \ln s$) is convex, so **$\ln s^*(P_{\text{dyn}}, \ln L_0)$ is jointly concave** (`0/50` midpoint
violations on constant-$T_{\text{char}}$ tests, vs `10/50` for raw $s^*$).
- **Important limit on real silicon:** In the measured SPICE G92e curve, $T_{\text{char}}(T)$ *rises* with temperature
  (`22.4 -> 29.0 K`), making $\phi(T)$ log-concave rather than log-convex; on G92e, $\ln s^*$ violates midpoint
  concavity in `292/500` single-node tests (worst gap `0.068`). For general convex $L(T)$ at fixed leakage, only the
  weaker property — **quasi-concavity of $s^*(P_{\text{dyn}})$** — survives.

### Theorem 11 (Discontinuous Monotone Tarski Fixed-Point Bounds)
Tarski's fixed-point theorem requires only monotonicity, not continuity or convexity. For piecewise-monotone maps with
step jumps (e.g., discrete DRAM refresh trips), any upper solution $U \ge F(U)$ yields monotone upward iterates from
$T_{\text{amb}}$ toward $T_{\text{lo}}$ and downward iterates from $U$ toward $T_{\text{hi}} \le U$ (exact fixed
points under one-sided continuity; note `tarski_hysteresis_bounds` is an unrounded numerical check, not an outward-rounded
certificate). The gap $T_{\text{hi}} - T_{\text{lo}}$ measures coexisting equilibria at one fixed load.


