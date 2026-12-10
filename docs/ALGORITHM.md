# NextCode Algorithm

This document describes the live recommendation and scheduling engine implemented in [`backend/nextcode/engine.py`](../backend/nextcode/engine.py).

At a high level, NextCode tracks **two separate things** for each of 20 canonical algorithmic patterns:
1. **Skill** — via **Hierarchical Glicko-1** (global skill + per-pattern residuals + uncertainty that grows during breaks).
2. **Memory / Review Timing** — via stock **Pass/Fail FSRS** (`py-fsrs`).

It then selects problems using **Two-Stage Deterministic Selection** with anti-flooding repeat rules, company frequency smoothing, and clamped difficulty targeting.

---

## 1. Problem Representation

### 1.1 Difficulty Rating ($d_p, \phi_p$)
Every problem gets a continuous Elo rating $d_p$ and rating uncertainty $\phi_p$:
- **Contest problems (Zerotrac):** Exact contest Elo from `zerotrac_ratings`, with $\phi_p = 50$.
- **Non-contest classics:** Calibrated from `difficulty` tier (`Easy: 1280`, `Medium: 1640`, `Hard: 2120`) adjusted by acceptance rate and $\log_{10}(\text{total\_submitted})$ (clamped to tier bounds), with $\phi_p = 120$.

### 1.2 3-Tier Pattern Specificity Q-Matrix ($q_{p,k}$)
Raw LeetCode tags are mapped onto **20 canonical patterns** and weighted so generic container tags (`array`, `string`) never drown out the real algorithmic pattern:

- **Tier 1 (Algorithmic Patterns — weight `1.0`):** `dynamic-programming`, `shortest-path`, `graph`, `tree`, `binary-search`, `backtracking`, `monotonic-stack`, `sliding-window`, `heap-priority-queue`, `union-find`, `trie`, `two-pointers`, `stack`, `greedy`, `linked-list`, `bit-manipulation`.
- **Tier 2 (Supporting — weight `0.35` if any Tier 1 tag is present, else `1.0`):** `hash-table`, `math`.
- **Tier 3 (Containers — weight `0.05` if any Tier 1 or Tier 2 tag is present, else `1.0`):** `array`, `string`.

Weights are normalized so $\sum_k q_{p,k} = 1$, and $\text{primary\_pattern}(p) = \arg\max_k q_{p,k}$.

---

## 2. Turning Raw Submissions Into Clean Episodes

Raw LeetCode submission logs are noisy (syntax typos, refactors, overnight debugging). Before updating skill or memory, submissions for each problem are grouped into **Solve Episodes**:

- **Typo forgiveness:** `Compile Error`, `Testing`, and `Skipped` verdicts are ignored when counting failures; episodes containing *only* compile errors are skipped.
- **Asymmetric session boundaries:** A new episode starts when:
  - the current episode **already has an `AC`** and the gap is $\ge 12\text{ hours}$ (merges same-session refactors), or
  - the current episode **has no `AC` yet** and the gap is $\ge 24\text{ hours}$ (merges overnight struggles).
- **Binary outcomes:** Historical episodes are scored strictly as **Pass** ($y = 1$, `Good`) if any `AC` occurred in the episode, or **Fail** ($y = 0$, `Again`) otherwise.
- **Manual UI reviews:** Logged chronologically as **Fail** ($y = 0$, `Again`) or **Pass** ($y = 1$, `Good`). *(The API also remains backward-compatible with `Hard`/`Easy` grades, keeping `Good` and `Easy` strictly monotonic so clean solves never lower Elo.)*

---

## 3. Skill Model: Hierarchical Glicko-1

Instead of rating every pattern in isolation, your skill on a problem is decomposed into a **global skill** plus **per-pattern residuals**:

$$
\theta_p = \theta_0 + \sum_k q_{p,k}\,\delta_k
$$

- **Global state:** $\theta_0$ (initialized at `1450`, clamped `[600, 3200]`), uncertainty $\phi_0 \in [50, 200]$.
- **Pattern residual state:** $\delta_k$ (initialized at `0`, clamped `[-500, 500]`), uncertainty $\phi_k \in [35, 150]$.

New or untouched patterns automatically inherit your global rating $\theta_0$ rather than starting from scratch.

### 3.1 Inactivity Uncertainty Growth
After $\Delta t$ days without practice, skill means $(\theta_0, \delta_k)$ stay unchanged while uncertainty widens ($c = 15\text{ Elo}/\sqrt{\text{day}}$):

$$
\phi' = \min\!\left(\phi_{\max},\ \sqrt{\phi^2 + c^2 \cdot \Delta t}\right)
$$

When you return from a break, wider uncertainty lets your next 1–2 solves recalibrate quickly—without any fake rust penalty that could behave weirdly on failure.

### 3.2 Update With Tiny Editorial Guard ($\eta$)
Let $q = \frac{\ln 10}{400}$, $g(\phi_p) = \left(1 + \frac{3 q^2 \phi_p^2}{\pi^2}\right)^{-1/2}$, and expected unaided solve probability:

$$
e = \frac{1}{1 + 10^{-g(\phi_p)(\theta_p - d_p)/400}}
$$

To guard against silent editorial copy-pasting in historical logs without biasing honest solves:
- Clean historical 1-shot `AC`s use a tiny editorial prior **$\eta = 0.03$**.
- **Burst-copy guard:** Clean 1-shot `AC`s on problems $\ge 1500$ Elo occurring $< 4\text{ minutes}$ after another $\ge 1500$ clean 1-shot `AC` raise $\eta = 0.65$.
- Multi-attempt `AC`s and manual UI reviews use $\eta = 0$.

Under the 3PL contaminated observation probability $p_{\text{obs}} = \eta + (1 - \eta)e$:

$$
\text{score} = q\,g(\phi_p)\,\frac{e}{p_{\text{obs}}}\,(y - p_{\text{obs}}), \qquad
\tau_{\text{obs}} = q^2 g(\phi_p)^2\,\frac{(1 - \eta)\,e^2(1 - e)}{p_{\text{obs}}}
$$

*(When $\eta = 0$, this reduces directly to standard logistic score $q\,g(\phi_p)(y - e)$ and Fisher info $q^2 g(\phi_p)^2 e(1-e)$.)*

With total skill variance $V_{\text{skill}} = (\phi_0')^2 + \sum_k q_{p,k}^2 (\phi_k')^2$ and denominator $D = 1 + \tau_{\text{obs}} V_{\text{skill}}$, the exact rank-1 Gaussian update routes credit in proportion to each component's variance:

$$
\theta_0 \leftarrow \theta_0 + \frac{(\phi_0')^2}{D}\,\text{score}, \qquad
\delta_k \leftarrow \delta_k + \frac{q_{p,k}(\phi_k')^2}{D}\,\text{score}
$$

$$
(\phi_0^{\text{new}})^2 = (\phi_0')^2\!\left(1 - \frac{\tau_{\text{obs}}(\phi_0')^2}{D}\right), \qquad
(\phi_k^{\text{new}})^2 = (\phi_k')^2\!\left(1 - \frac{\tau_{\text{obs}} q_{p,k}^2 (\phi_k')^2}{D}\right)
$$

Whenever $\ge 3$ patterns have been observed, the precision-weighted mean residual $\bar{\delta}$ (damped by $\frac{n}{n+3}$) is shifted into $\theta_0$ and subtracted from every $\delta_k$ so residuals stay centered around $0$.

---

## 4. Memory Model: Stock Pass/Fail FSRS + Guardrails

Each pattern maintains a stock **`py-fsrs`** card (default empirically trained weights, target retention $R^* = 0.88$) tracking retrievability $R_k(t) \in [0, 1]$ and stability $S_k$ (days):

- **Stretch-Fail Guard:** If you fail ($y = 0$) a problem far above your current skill ($d_p > \theta_p + 200$), only Hierarchical Glicko-1 updates—no FSRS memory lapse is logged, since struggling on an extreme stretch isn't "forgetting."
- **Pass-Only Prerequisite Compression:** On a clean non-burst pass (when `fireTransfer > 0`), any prerequisite pattern $j$ encompassed by the primary pattern whose retention is currently below $0.90$ receives a gentle fractional stability and recency refresh. Failures never cascade downward.

---

## 5. Two-Stage Deterministic Problem Selection

### 5.1 Company Signal Smoothing & Pattern Demand
To avoid sparsity cliffs on short company windows, company frequencies back off smoothly to wider windows:
- `30d`: $0.75\,f_{30\text{d}} + 0.20\,f_{3\text{m}} + 0.05\,f_{6\text{m}}$
- `3m`: $0.80\,f_{3\text{m}} + 0.20\,f_{6\text{m}}$
- `6m`: $0.85\,f_{6\text{m}} + 0.15\,f_{\text{all}}$
- `all`: $f_{\text{all}}$

When target companies are selected, each pattern's effective weight $W_k \in [0.6, 2.0]$ is tilted toward patterns heavily asked by those companies.

### 5.2 Stage 1 — Pattern Priority
Each pattern $k$ is scored deterministically from its skill gap, uncertainty (UCB exploration), overdue FSRS urgency, and session interleaving:

$$
\text{Priority}_k = W_k \cdot m_{\text{interleave}}(k) \cdot \left(\frac{\max(0,\ \theta_{\text{target}} - \theta_k) + 0.25\,\phi_k}{600} + 0.85 \cdot \max\!\left(0,\ \frac{R^* - R_k}{R^*}\right)\right)
$$

- **Interleaving ($m_{\text{interleave}}$):** Multiplies by `0.55` if $k$ was the primary pattern of your last completed problem (`0.80` for the second-to-last), preventing monotonous tag streaks (disabled when filtering to a single pattern).

### 5.3 Anti-Flooding Repeat Rules
Previously seen problems are classified cleanly before ranking:
- **Anti-rote cooldowns:** `1 day` for pinned or failed problems, `4 days` for `Hard`, `14 days` for clean passes.
- **Mastery dominance retirement:** Cleanly solved problems more than `250 Elo` below your pattern rating ($\theta_k - d_p > 250$) automatically retire from `due` repeats unless pinned or a top target-company staple ($F_{\text{comp}} \ge 0.40$).
- **Reachability guard:** Previously failed (`attempted`) problems more than `250 Elo` above your pattern rating (and unpinned) are damped until your skill catches up.

### 5.4 Stage 2 — Clamped ZPD & 4 Transparent Score Factors
For every eligible free problem in pattern $k$:
1. **Target Elo ($d^*$):**
   - Overdue reviews target a gentler warmup: $d_{\text{raw}}^* = \theta_k - 120$.
   - New / growth problems target: $d_{\text{raw}}^* = \theta_k + \Delta_{\text{stretch}}$.
   - **Clamped to pattern range:** $d^* = \operatorname{clip}(d_{\text{raw}}^*,\ \min_{q \in k} d_q,\ \max_{q \in k} d_q)$ so hard-only patterns (like *Trie* or *Shortest Path*) surface their most approachable problems instead of starving.
2. **Four normalized `[0, 1]` factors** (displayed directly in the UI's inline score bar & Inspector):
   - **`pattern`:** Normalized Stage-1 pattern priority + pass-only FIRe knockout bonus + pin boost.
   - **`fit`:** Gaussian Elo match around $d^*$:
     $$f_{\text{fit}}(p) = \exp\!\left(-\frac{(d_p - d^*)^2}{2(\sigma_{\text{zpd}}^2 + \phi_p^2)}\right) \qquad (\sigma_{\text{zpd}} = 175)$$
   - **`relevance`:** Topic weight + smoothed company frequency + curated list boost (Blind 75 / NeetCode 150 / Grind 75) + Bayesian-smoothed like ratio, with an optional **Anti-Trap** multiplier (`0.25`) on niche contest tags (`game-theory`, `brainteaser`, `combinatorics`, `number-theory`, etc.) unless curated or high-frequency at target companies.
   - **`freshness`:** Balances unsolved problems vs. overdue repeats using the user's `Fresh ↔ Repeat` slider, applying cooldown and reachability damping.

The final queue score combines these multiplicatively with a light deterministic rank diversification across patterns so the top of your queue stays varied and immediately actionable.
