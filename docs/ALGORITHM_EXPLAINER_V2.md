# NextCode v2 — Unified Algorithmic Explainer (Time-Decaying Elo + FIRe)

This is the simplified, zero-redundancy revision of [ALGORITHM_EXPLAINER.md](./ALGORITHM_EXPLAINER.md).

In v1, bolting FSRS and Elo side-by-side created an awkward overlap: two separate probabilities ($\hat{p}$ from Elo and $R$ from FSRS) plus a redundant FSRS card-difficulty parameter $D_c$, all updating from the same solve event.

In **v2**, everything collapses into **one unified probability** driven by **two orthogonal state variables** per pattern:
1. **Peak Elo ($\theta_c$):** how hard a problem you can solve when warmed up (vertical axis).
2. **Stability ($S_c$, in days):** how slowly you lose sharpness when you stop practicing (time axis).

---

## 1. Unified Time-Decaying Elo + FIRe

### 1.1 One Effective Elo, One Solve Probability

Every algorithmic pattern $c$ (out of ~25–30 canonical patterns) tracks just $(\theta_c, S_c, t_{\text{last}, c})$.

As $t = t_{\text{now}} - t_{\text{last}, c}$ days pass since you last exercised pattern $c$, your **retention fraction** $R(t, S_c) \in (0, 1]$ decays along a power-law forgetting curve:

$$
R(t, S_c) = \left(1 + \text{FACTOR} \cdot \frac{t}{S_c}\right)^{-w}, \qquad \text{FACTOR} = 0.9^{-1/w} - 1
$$

*(By construction, $R(0, S_c) = 1.0$ and $R(S_c, S_c) = 0.90$, so $S_c$ is the exact number of days until you lose $10\%$ of your sharpness. Default $w = 0.5 \implies \text{FACTOR} = 19/81$.)*

Instead of treating $R$ as a separate probability, $R$ directly drives **rust** on your Elo rating:

$$
\theta_c^{\text{eff}}(t) = \theta_c - \Delta_{\text{rust}} \cdot \Big(1 - R(t, S_c)\Big)
$$

where $\Delta_{\text{rust}}$ (default $350$ Elo) is the maximum sharpness you can lose from being completely out of practice (you don't forget how arrays work back down to $0$ Elo—you just drop a few hundred Elo until you warm back up).

Now there is **only one probability** in the entire system—the probability that you solve problem $p$ (with calibrated difficulty $d_p$) cleanly **today**:

$$
P(p, t) = \frac{1}{1 + 10^{\left(d_p - \theta_c^{\text{eff}}(t)\right)/400}}
$$

Notice what this eliminates:
- **No duplicate probability:** $P(p, t)$ accounts for *both* problem difficulty and how rusty you are today.
- **No FSRS card-difficulty $D_c$:** Anki needed $D_c$ because flashcards don't have objective difficulty scores. Here, difficulty $d_p$ is already measured directly in Elo.

---

### 1.2 Two Orthogonal Updates When You Finish Problem $p$

Suppose you finish problem $p$ (difficulty $d_p$, primary pattern $c_0$) and grade it $G \in \{\text{Again}=1,\ \text{Hard}=2,\ \text{Good}=3,\ \text{Easy}=4\}$, mapped to an observed score $y \in \{0.0,\ 0.55,\ 0.85,\ 1.0\}$.

Let $R_0 = R(t, S_{c_0})$ and $P_0 = P(p, t)$ be your retention and expected solve probability *right before* solving.

#### Update A: Peak Elo $\theta_{c_0}$ (Driven Purely by Surprise)

$$
\theta_{c_0}^{\text{new}} = \theta_{c_0} + K_{c_0} \cdot \big(y - P_0\big)
$$

- Beating a problem **harder** than your effective Elo ($P_0$ small, $y \approx 1$) gives a big boost to your peak $\theta_{c_0}$.
- Beating an **easy warmup** ($d_p \ll \theta_{c_0}^{\text{eff}} \implies P_0 \approx 0.95$) barely changes $\theta_{c_0}$—it shakes off rust without falsely inflating your ceiling.
- Failing a problem far below your effective Elo drops $\theta_{c_0}$ noticeably.
- $K_{c_0}$ decays gently with solve count (e.g., $K = 48$ when new $\to 20$ once established) so early calibration is fast and mature ratings are steady.

#### Update B: Stability $S_{c_0}$ (Driven Purely by Spacing & Difficulty Leverage)

Define **difficulty leverage** $\alpha_p$—harder problems anchor memory more strongly than trivial ones:

$$
\alpha_p = \operatorname{clip}\!\left(1.0 + \gamma \cdot \frac{d_p - \theta_{c_0}^{\text{eff}}}{400},\ 0.45,\ 1.60\right) \qquad (\text{default } \gamma = 0.5)
$$

- **If you passed ($G \ge 2$):** stability grows via the FSRS spacing multiplier (scaled by $\alpha_p$ and grade factor $m_G \in \{0.65, 1.0, 1.3\}$ for Hard/Good/Easy):

  $$
  \Delta S(S, R, G) = S \cdot \left(c_s \cdot S^{-a} \cdot \left(e^{b(1 - R)} - 1\right) \cdot m_G\right)
  $$

  $$
  S_{c_0}^{\text{new}} = S_{c_0} + \alpha_p \cdot \Delta S(S_{c_0}, R_0, G), \qquad t_{\text{last}, c_0} \leftarrow t_{\text{now}}
  $$

  - Practicing when **rusty** ($R_0$ low) stretches $S_{c_0}$ dramatically (the spacing effect).
  - Cramming 5 problems in one day ($R_0 \approx 1 \implies e^{b(1-R_0)} - 1 \approx 0$) gives **near-zero** stability gain.
  - Because $t_{\text{last}, c_0} \leftarrow t_{\text{now}}$, $R$ resets to $1.0$ and your effective Elo snaps back up to $\theta_{c_0}^{\text{new}}$ (rust cleared!).

- **If you failed ($G = 1$):** stability shrinks (lapse):

  $$
  S_{c_0}^{\text{new}} = \max\!\left(1.0,\ S_{c_0} \cdot c_{\text{lapse}} \cdot R_0^{0.2}\right), \qquad t_{\text{last}, c_0} \leftarrow t_{\text{now}}
  $$

  *(Failing an extreme stretch problem $d_p > \theta_{c_0}^{\text{eff}} + 250$ can optionally dampen the lapse penalty so stretching doesn't punish your memory stability.)*

---

### 1.3 FIRe Implicit Credit Propagation (Skill Graph + Siblings)

LeetCode skills overlap. We maintain a small, inspectable **Encompassing DAG** (~25–30 patterns, ~50 weighted directed edges $i \xrightarrow{w_{ij}} j$), e.g.:
- `shortest-path` $\xrightarrow{0.55}$ `heap-priority-queue`, $\xrightarrow{0.50}$ `graph-traversal`
- `monotonic-stack` $\xrightarrow{0.60}$ `stack-basic`, $\xrightarrow{0.35}$ `array`
- `sliding-window` $\xrightarrow{0.40}$ `two-pointers`, $\xrightarrow{0.35}$ `hash-table`
- `binary-search-on-answer` $\xrightarrow{0.70}$ `binary-search-basic`
- `dp-2d-grid` $\xrightarrow{0.45}$ `dp-1d`

When you **pass** ($G \ge 2$) problem $p$:

1. **Encompassed patterns $j$ receive fractional credit** (taking the max of secondary `topicTags` weight $0.45$ and DAG edge weight $w_{c_0 \to j}$, scaled by user UI slider $\lambda_{\text{transfer}} \in [0, 1]$):

   $$
   w_{\text{eff}} = \min\!\left(1.0,\ \lambda_{\text{transfer}} \cdot w_{p \to j} \cdot \alpha_p\right)
   $$

   - **Fractional stability boost:**
     $$
     S_j^{\text{new}} = S_j + w_{\text{eff}} \cdot \Delta S(S_j, R_j, G)
     $$
   - **Partial rust removal (exact curve inversion):** bump $R_j$ partway toward $1$ and shift $t_{\text{last}, j}$ to match—without falsely pretending you just did a full explicit review of $j$:
     $$
     R_j^{\text{target}} = R_j + w_{\text{eff}} \cdot (1 - R_j)
     $$
     $$
     t_{\text{eff}} = \frac{S_j^{\text{new}}}{\text{FACTOR}} \cdot \left((R_j^{\text{target}})^{-1/w} - 1\right), \qquad t_{\text{last}, j} \leftarrow t_{\text{now}} - t_{\text{eff}}
     $$
   - **Asymmetry:** Failures ($G = 1$) do **not** cascade downward—struggling on a Hard Dijkstra problem doesn't erase your Heap stability.

2. **Easier solved siblings $q$ get one-way cooldown credit:**
   For any already-solved problem $q$ in the same pattern or in LeetCode's `similarQuestions` graph ($w_{\text{rel}} = 0.8$ for similar, $0.4$ for same cluster):

   $$
   c_{p \to q} = w_{\text{rel}} \cdot \frac{1}{1 + \exp\!\left(-\frac{d_p - d_q}{150}\right)}
   $$

   - Acing a $2050$-Elo Hard refreshes easier solved $1550$-Elo siblings ($c \approx 0.77$).
   - Solving a $1250$-Elo Easy gives almost zero credit ($c \approx 0.03$) to a $2050$-Elo Hard.

3. **Fresh Sibling vs. Direct Recall:**
   - By default, when pattern $c$ needs work, NextCode prefers an **unsolved sibling** (tests transfer, not memorization).
   - Only **pinned** problems or **high-frequency target-company staples** also track an individual cooldown/recall timer so you directly rehearse must-know interview questions.

---

## 2. True Problem Difficulty Calibration (Zerotrac + Selection Bias)

Raw `acRate` is distorted by **selection bias**: millions of beginners attempt classic Easy/Mediums like *Two Sum* (depressing `acRate`), while only experienced contest grinders attempt obscure recent Hards (inflating `acRate`).

1. **Ground truth (~2,400+ contest problems):**
   Fetched weekly from [**Zerotrac**](https://github.com/zerotrac/leetcode_problem_rating) (`data.json`), which fits Elo ratings via MLE on live LeetCode contest standings (zero selection bias).

2. **Calibrated Elo (~1,700 non-contest classics):**
   Using features available for **100% of LeetCode problems** from `questionList` (`difficulty`, `acRate`, `total_submitted`, `frontend_id`, `topicTags`, `likes`, `dislikes`), we fit an offline **Ridge Regression** on the ~2,400 Zerotrac overlap:

   $$
   a_p = \ln\!\left(\frac{\tilde{r}_p}{1 - \tilde{r}_p}\right), \qquad v_p = \log_{10}(\text{total\_submitted}_p + 1)
   $$

   Key interaction terms in $\mathbf{x}_p$:
   - $\mathbb{I}(\text{tier}) \times a_p$ (different `acRate` slopes for Easy / Medium / Hard)
   - $a_p \times v_p$ (strips out beginner-pool dilution: $40\%$ AC across $5\text{M}$ attempts $\ll$ $40\%$ AC across $15\text{k}$ attempts)
   - L2-regularized `topicTags` + `frontend_id` + Bayesian like ratio

   $$
   \hat{d}_p = \mathbf{w}^\top \mathbf{x}_p + b
   $$

   - **In Zerotrac:** $d_p = d_p^{\text{zerotrac}},\ \sigma_{d_p} = 50$.
   - **Non-contest:** $d_p = \operatorname{clip}(\hat{d}_p,\ \text{tier\_lo},\ \text{tier\_hi}),\ \sigma_{d_p} = 130$.

---

## 3. Unified 4-Factor Candidate Scoring

Every candidate problem $p$ is scored by four $[0, 1]$ factors combined with floor-protected multiplicative gating:

$$
\text{Score}(p) = \Big(\epsilon + U_{\text{need}}(p)\Big) \cdot Z(p) \cdot V_{\text{rel}}(p) \cdot M_{\text{novel}}(p) \qquad (\epsilon = 0.10)
$$

### 1. Unified Need — $U_{\text{need}}(p)$
Because $\theta_c^{\text{eff}}(t)$ already combines both unlearned gap **and** rust, there is no hacky split between "forgetting urgency" and "weakness gap"—it's a single subtraction plus the FIRe multi-pattern **knockout** bonus:

$$
\text{Deficit}_c(t) = \max\!\left(0,\ \theta_{\text{target}} - \theta_c^{\text{eff}}(t)\right) = \max\!\left(0,\ (\theta_{\text{target}} - \theta_c) + \Delta_{\text{rust}}\big(1 - R(t, S_c)\big)\right)
$$

$$
U_{\text{need}}(p) = \operatorname{clip}\!\left(\frac{\text{Deficit}_{c_0}(t)}{600},\ 0,\ 1\right) + \beta_{\text{ko}} \sum_{j \in \text{Encompassed}(p)} w_{p \to j} \cdot \operatorname{clip}\!\left(\frac{\text{Deficit}_j(t)}{600},\ 0,\ 1\right) \cdot W_j
$$

*(Normalized/clamped to $[0, 1]$; if $p$ is a pinned/company direct-recall staple that is overdue, take the max with its direct-recall urgency.)*

### 2. Automatic ZPD Difficulty Match — $Z(p)$
Targets your **current effective Elo** plus your Comfort $\leftrightarrow$ Stretch slider ($\Delta_{\text{stretch}} \in [-150, +200]$):

$$
Z(p) = \exp\!\left(-\frac{\left(d_p - (\theta_{c_0}^{\text{eff}}(t) + \Delta_{\text{stretch}})\right)^2}{2\left(\sigma_{\text{zpd}}^2 + \sigma_{d_p}^2\right)}\right)
$$

**Automatic warmup bonus:** If your DP peak is $1850$ Elo, and you take 2 months off, $\theta_{\text{dp}}^{\text{eff}}$ drops to $\sim 1620$ Elo—so ZPD naturally picks a $\sim 1680$-Elo refresher instead of throwing you cold into a $1950$-Elo Hard. After one clean solve, your rust clears and $\theta_{\text{dp}}^{\text{eff}}$ snaps right back to $1850$!

### 3. Relevance, Company Frequency & Anti-Trap Filter — $V_{\text{rel}}(p)$
- **Bayesian Quality & Visibility ($Q(p)$):**
  $$
  Q_{\text{like}}(p) = \frac{\text{likes}_p + 50 \cdot 0.78}{\text{likes}_p + \text{dislikes}_p + 50}, \qquad Q(p) = \operatorname{clip}\!\left(\frac{Q_{\text{like}}(p) - 0.45}{0.45},\ 0.15,\ 1.0\right) \cdot \min\!\left(1.0,\ \frac{\log_{10}(\text{total\_submitted}_p + 1)}{4.3}\right)
  $$
- **Company Frequency ($F_{\text{comp}}(p)$):** weighted average across your selected companies and timeframe (`30d / 3m / 6m / all`) from open datasets (`liquidslr/leetcode-company-wise-problems`).
- **Smart Anti-Trap ($T_{\text{trap}}(p)$):** `0.20` for low-interview-ROI tags (`game-theory`, `brainteaser`, `combinatorics`, `number-theory`, `geometry`, `interactive`, `randomized`) **unless** $F_{\text{comp}}(p) \ge 0.35$, curated (Blind 75 / NeetCode 150), or Anti-Trap is toggled off.
- **Combined:**
  $$
  V_{\text{rel}}(p) = T_{\text{trap}}(p) \cdot Q(p) \cdot \Big(w_t W_{\text{topic}}(p) + w_f F_{\text{comp}}(p) + w_c C_{\text{curated}}(p)\Big)
  $$

### 4. Novelty / Exposure Policy — $M_{\text{novel}}(p)$
- Unsolved problem: $1.00$
- Solved past cooldown (or overdue pinned/company staple): $0.75\text{–}1.00$ (tunable via Fresh $\leftrightarrow$ Repeat slider)
- Recently solved / implicitly refreshed sibling inside cooldown: $0.05$

---

## 4. Quick Comparison: v1 vs. v2

| Dimension | v1 (Bolted FSRS + Elo) | **v2 (Unified Time-Decaying Elo)** |
| :--- | :--- | :--- |
| State per pattern | 4 values: $(\theta_c, S_c, D_c, t_{\text{last}})$ | **3 values:** $(\theta_c, S_c, t_{\text{last}})$ |
| Solve probability | Two disconnected numbers ($\hat{p}$ and $R$) | **One unified** $P(p, t)$ via $\theta_c^{\text{eff}}(t)$ |
| Card difficulty $D_c$ | Redundant with calibrated problem Elo | **Eliminated** |
| Urgency + skill gap | Two separate terms to tune ($\beta_{\text{sr}}, \beta_{\text{gap}}$) | **One subtraction:** $\theta_{\text{target}} - \theta_c^{\text{eff}}(t)$ |
| After a long break | Still targets peak $\theta_c$ (too harsh) | **Automatically lowers ZPD** to a warmup, then snaps back |
