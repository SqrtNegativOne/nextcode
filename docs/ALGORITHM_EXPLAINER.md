# NextCode v2 — Algorithmic Explainer

This document explains the three core algorithmic pillars behind NextCode v2 from first principles—no prior background in spaced repetition, psychometrics, or skill graphs assumed:

1. **FIRe-FSRS + Elo** — Scheduling *patterns* (not isolated flashcards) with difficulty-weighted implicit credit.
2. **Zerotrac + Selection-Bias Difficulty Calibration** — Replacing broken `acRate` and coarse `Easy / Medium / Hard` tags with a continuous Elo difficulty scale.
3. **4-Factor Relevance, Quality & Anti-Trap Scoring** — Picking the highest-ROI next problem while avoiding obscure math/brainteaser traps.

---

## 1. FIRe-FSRS + Elo (Pattern-Level Spaced Repetition)

### Why Plain Anki / FSRS per Question Breaks on LeetCode

Classic spaced repetition (like Anki) assumes every card is an **independent atomic fact** (e.g., *"What is the Japanese word for 'water'?"*). LeetCode problems violate this in three ways:

1. **Skill transfer exists:** If you solve 5 Sliding Window problems, they are not 5 unrelated memories. Solving a hard Sliding Window problem today refreshes your grasp of Sliding Window as a whole.
2. **Harder problems contain simpler ones:** Solving a Hard problem like *Minimum Window Substring* actively exercises the same mental muscles as easier Sliding Window and Hash Table problems.
3. **You want generalization, not verbatim memorization:** If your Sliding Window skill is getting rusty, solving a *fresh* Sliding Window problem usually teaches you more than re-typing a problem you memorized word-for-word—*unless* it's a top-frequency staple at your target company.

To solve this, we combine three well-tested ideas: **FSRS** (memory decay), **Elo** (skill ceiling), and **FIRe** (implicit credit transfer across a skill graph).

---

### Piece 1A: FSRS (Free Spaced Repetition Scheduler)

FSRS is the modern, open-source successor to Anki's old SM-2 algorithm. It models any memory with three numbers (the **DSR model**):

- **Difficulty ($D \in [1, 10]$):** How inherently sticky/hard this skill is for *you*.
- **Stability ($S > 0$, in days):** How strong the memory is—specifically, the number of days until your recall probability drops from $100\%$ to $90\%$.
- **Retrievability ($R(t, S) \in [0, 1]$):** The probability that you can successfully recall/apply the skill right now, after $t$ days since your last practice.

FSRS models forgetting with a **power-law curve** (controlled by decay parameter $w_{20}$):

$$
R(t, S) = \left(1 + \text{FACTOR} \cdot \frac{t}{S}\right)^{-w_{20}}, \qquad \text{FACTOR} = 0.9^{-1/w_{20}} - 1
$$

Notice that plugging in $t = S$ always gives $R(S, S) = 0.90$ ($90\%$ recall).

When you successfully recall a skill after $t$ days (when its retrievability has decayed to $R$), FSRS updates its stability:

$$
S'_r(D, S, R) = S \cdot \left(1 + e^{w_8} (11 - D) S^{-w_9} \left(e^{w_{10}(1 - R)} - 1\right) \cdot m_{\text{grade}}\right)
$$

**Intuition for the key term $\left(e^{w_{10}(1 - R)} - 1\right)$:**
- If you practiced a skill **yesterday**, $R \approx 0.99$, so $1 - R \approx 0$, and stability barely increases (cramming doesn't build long-term memory).
- If you practiced a skill **3 weeks ago**, $R \approx 0.75$, so successfully recalling it now gives a **huge** stability boost (the *spacing effect*).

---

### Piece 1B: Elo (Separating "Rustiness" from "Skill Ceiling")

FSRS alone cannot tell the difference between:
- *"I'm great at DP, I just haven't touched it in 40 days"* (high capability, low retrievability $R$), vs.
- *"I practiced DP yesterday, but I've only ever solved Climbing Stairs"* (low capability, high retrievability $R$).

So every pattern $c$ also gets an **Elo rating $\theta_c$** (just like chess or Codeforces), while every problem $p$ has a calibrated difficulty rating $d_p$ (from Section 2).

The expected probability that you solve problem $p$ cleanly is the standard logistic Elo formula:

$$
\hat{p} = \frac{1}{1 + 10^{(d_p - \theta_c)/400}}
$$

- If $d_p = \theta_c$, expected solve probability is $50\%$.
- If $d_p = \theta_c + 400$ (much harder than your level), expected probability is $\approx 9\%$.
- If $d_p = \theta_c - 400$ (much easier than your level), expected probability is $\approx 91\%$.

When you finish a problem and rate it $G \in \{\text{Again}, \text{Hard}, \text{Good}, \text{Easy}\}$ (mapped to outcome $y \in \{0.0,\ 0.55,\ 0.85,\ 1.0\}$):

$$
\theta_c \leftarrow \theta_c + K \cdot (y - \hat{p})
$$

- Beating a problem **harder** than your Elo ($\hat{p}$ small, $y \approx 1$) gives a big Elo jump.
- Beating a trivial problem ($\hat{p} \approx 0.95$, $y \approx 1$) barely moves your Elo.
- Failing a problem far below your Elo drops your Elo noticeably.

---

### Piece 1C: FIRe (Fractional Implicit Repetition) — Skill Graph Credit Transfer

**FIRe** was created by Math Academy for mathematics, where advanced topics naturally exercise simpler ones. Instead of putting 3,500 individual LeetCode problems into an FSRS queue, we build a **2-layer model**:

#### Layer 1: Pattern Graph (~25–30 Patterns, ~50 Directed Encompassing Edges)
We split overly coarse LeetCode tags into real algorithmic patterns (e.g., `dp-1d`, `dp-2d-grid`, `dp-knapsack`, `monotonic-stack`, `binary-search-on-answer`, `shortest-path`, `topo-sort-union-find`, `sliding-window`, etc.) and define weighted **encompassing edges** $i \xrightarrow{w_{ij}} j$ where $w_{ij} \in (0, 1]$ means *"solving pattern $i$ implicitly exercises pattern $j$ by fraction $w_{ij}$"*:

- `shortest-path` $\xrightarrow{0.55}$ `heap-priority-queue`, $\xrightarrow{0.50}$ `graph-traversal`
- `monotonic-stack` $\xrightarrow{0.60}$ `stack-basic`, $\xrightarrow{0.35}$ `array`
- `sliding-window` $\xrightarrow{0.40}$ `two-pointers`, $\xrightarrow{0.35}$ `hash-table`
- `binary-search-on-answer` $\xrightarrow{0.70}$ `binary-search-basic`
- `dp-2d-grid` $\xrightarrow{0.45}$ `dp-1d`

#### How Solving One Problem Updates the Whole Graph

Suppose you solve problem $p$ (calibrated Elo $d_p$, primary pattern $c_0$, secondary tags/patterns $\mathcal{S}(p)$) with grade $G$:

1. **Difficulty Leverage ($\alpha_p$):** Harder problems apply *more* memory-strengthening weight than trivial ones:

   $$
   \alpha_p = \operatorname{clip}\!\left(1.0 + \gamma \cdot \frac{d_p - \theta_{c_0}}{400},\ 0.50,\ 1.60\right) \qquad (\text{default } \gamma = 0.5)
   $$

   - Problem at your level ($d_p = \theta_{c_0}$) $\implies \alpha_p = 1.0$.
   - Problem $+400$ Elo above your level $\implies \alpha_p = 1.5$ ($50\%$ stronger stability gain).
   - Problem $-400$ Elo below your level $\implies \alpha_p = 0.5$ (half credit).

2. **Primary Pattern $c_0$ Update:**
   - If you **passed** ($G \ge 2$): compute standard FSRS new stability $S'_r$, then scale the *gain* by difficulty leverage:

     $$
     S_{c_0}^{\text{new}} = S_{c_0} + \alpha_p \cdot \left(S'_r(D_{c_0}, S_{c_0}, R_{c_0}) - S_{c_0}\right), \qquad t_{\text{last}, c_0} \leftarrow t_{\text{now}}
     $$

   - If you **failed** ($G = 1$): standard FSRS lapse on $c_0$. Crucially, **failures do NOT cascade downward**—failing a Hard DP problem doesn't mean you suddenly forgot Hash Tables.

3. **Implicit Credit Propagation to Encompassed Patterns (Pass-Only):**
   For every pattern $j$ encompassed by $p$ (either via $p$'s secondary `topicTags` with $w = 0.45$ or an encompassing edge $w_{c_0 \to j}$, taking the max, scaled by a user UI slider $\lambda_{\text{transfer}} \in [0, 1]$):

   $$
   w_{\text{eff}} = \min\!\left(1.0,\ \lambda_{\text{transfer}} \cdot w_{p \to j} \cdot \alpha_p\right)
   $$

   - **Fractional stability gain:**

     $$
     S_j^{\text{new}} = S_j + w_{\text{eff}} \cdot \left(S'_r(D_j, S_j, R_j) - S_j\right)
     $$

   - **Partial retrievability refresh (exact curve inversion):**
     Instead of resetting $t_{\text{last}, j} = t_{\text{now}}$ (which would falsely claim you just did a full explicit review of $j$), we bump $j$'s retrievability partway toward $1$:

     $$
     R_j^{\text{target}} = R_j + w_{\text{eff}} \cdot (1 - R_j)
     $$

     Then we invert the FSRS forgetting curve to compute the equivalent elapsed time $t_{\text{eff}}$ that produces $R_j^{\text{target}}$:

     $$
     t_{\text{eff}} = \frac{S_j^{\text{new}}}{\text{FACTOR}} \cdot \left((R_j^{\text{target}})^{-1/w_{20}} - 1\right), \qquad t_{\text{last}, j} \leftarrow t_{\text{now}} - t_{\text{eff}}
     $$

   *Concrete example:* Your `heap-priority-queue` retrievability has decayed to $R = 0.70$. You solve a Hard Dijkstra (`shortest-path`) problem with $w_{\text{eff}} = 0.50$. Your Heap retrievability smoothly jumps from $0.70 \to 0.85$ and its stability grows partway—without resetting it to $100\%$.

#### Layer 2: Within-Cluster Sibling Credit & Direct-Recall Cards
What about *individual* problems you've already solved?
- If you solve problem $p$ (Elo $d_p$) and you previously solved a related problem $q$ (Elo $d_q$) in the same cluster (or linked via LeetCode's `similarQuestions`), $p$ transfers sibling freshness to $q$ via a **one-way sigmoid**:

  $$
  c_{p \to q} = w_{\text{rel}} \cdot \frac{1}{1 + \exp\!\left(-\frac{d_p - d_q}{150}\right)}
  $$

  - Acing *Minimum Window Substring* ($2050$ Elo) transfers strong credit ($c \approx 0.77$) to easier solved Sliding Window siblings ($1550$ Elo), pushing their review back.
  - Solving an Easy sibling ($1250$ Elo) transfers almost zero credit ($c \approx 0.03$) to a Hard sibling ($2050$ Elo).
- **Fresh Sibling vs. Exact Recall:** When a pattern is due for review, the engine normally prefers an **unsolved sibling** in that pattern (to test real generalization). Only problems you **pin** or that sit above a **top company-frequency threshold** maintain an explicit problem-level direct-recall FSRS card.

#### Spaced Repetition Compression ("Knockout" Bonus)
When choosing the next problem, we also reward problems that **kill multiple birds with one stone** (refreshing multiple decaying patterns simultaneously):

$$
U_{\text{knockout}}(p) = \sum_{j \in \text{Encompassed}(p)} w_{p \to j} \cdot \max\!\left(0,\ R^* - R_j(t)\right) \cdot W_j
$$

where $R^*$ is your target retention (e.g. $0.90$) and $W_j$ is pattern $j$'s importance weight.

---

## 2. Zerotrac Elo + Selection-Bias Difficulty Calibration

### Why Raw `acRate` and `Easy / Medium / Hard` Are Broken

Two concrete failure modes happen constantly on LeetCode:
1. **Selection bias in `acRate`:**
   - Famous early classics (`two-sum`, `longest-substring-without-repeating-characters`, `median-of-two-sorted-arrays`) are attempted by millions of beginners, dragging their acceptance rate way down.
   - Obscure recent Hards (`#3100+`, $<30\text{k}$ attempts) are mostly attempted by experienced contest participants, inflating their acceptance rate. As a result, a brutal Hard can literally have a higher `acRate` than *Two Sum*.
2. **Coarse difficulty tags:**
   - A LeetCode "Medium" spans everything from trivial $1300$ Elo loops to brutal $2200$ Elo DP/graph problems.

### Step 2A: Ground Truth from Zerotrac (~2,400+ Contest Problems)

The open-source project [**Zerotrac**](https://github.com/zerotrac/leetcode_problem_rating) computes continuous **Elo ratings** (roughly $1100\text{–}3100$) for every LeetCode Weekly and Biweekly Contest problem from live contest standings using Maximum Likelihood Estimation (MLE) on the Elo model:

$$
P(\text{contestant } u \text{ solves problem } p) = \frac{1}{1 + 10^{(d_p - r_u)/400}}
$$

Because thousands of contestants with known ratings $r_u$ attempt each contest problem under identical time pressure, **selection bias completely disappears**. A problem's Zerotrac rating $d_p$ means: *"a contestant rated $d_p$ has a $50\%$ chance of solving this problem in a contest."*

### Step 2B: Calibrating the ~1,700 Non-Contest Classics

Zerotrac only covers contest problems—it has no rating for ~1,700 non-contest problems (including many Blind 75 / NeetCode 150 classics like *Two Sum*, *LRU Cache*, *Word Ladder*, *Merge K Sorted Lists*).

However, LeetCode's public `questionList` GraphQL endpoint (already wired into `backend/nextcode/api.py`!) gives us the exact features needed to **model and strip out selection bias** for 100% of problems:

- **Difficulty tier:** $\mathbb{I}(\text{Easy}),\ \mathbb{I}(\text{Medium}),\ \mathbb{I}(\text{Hard})$ (strong baseline anchor around $\sim 1250 / 1650 / 2150$ Elo)
- **Logit acceptance rate:** stretches percentages near $0\%$ and $100\%$ onto an unbounded linear scale:

  $$
  a_p = \ln\!\left(\frac{\tilde{r}_p}{1 - \tilde{r}_p}\right), \qquad \tilde{r}_p = \operatorname{clip}(\text{acRate}_p,\ 0.02,\ 0.98)
  $$

- **Log submission volume** (proxy for beginner-pool dilution):

  $$
  v_p = \log_{10}(\text{total\_submitted}_p + 1)
  $$

- **Problem era / age:** $\text{id\_norm}_p = \text{frontend\_id}_p / 4000$
- **Interaction terms** (the mathematical core of selection-bias correction):
  - $a_p \times v_p$: teaches the model that a $40\%$ acceptance rate on a problem with $5{,}000{,}000$ submissions is **much easier** than a $40\%$ acceptance rate on a problem with $15{,}000$ submissions!
  - $\mathbb{I}(\text{tier}) \times a_p$ and $\mathbb{I}(\text{tier}) \times v_p$: lets the slope differ cleanly across Easy, Medium, and Hard.
- **Topic tags** ($\mathbf{t}_p$, multi-hot vector) & **Bayesian like ratio** (confusingly worded problems lose `acRate` without actually being algorithmically harder).

We fit a regularized **Ridge Regression** offline on the ~2,400 Zerotrac-labeled problems:

$$
\hat{d}_p = \mathbf{w}^\top \mathbf{x}_p + b, \qquad \min_{\mathbf{w}, b} \sum_{p \in \text{Zerotrac}} \left(d_p^{\text{zerotrac}} - \hat{d}_p\right)^2 + \lambda \|\mathbf{w}\|_2^2
$$

At runtime, the prediction is just a tiny dot product (zero ML dependencies, works identically in Python or TypeScript!):

- If $p$ is in Zerotrac $\implies$ use $d_p = d_p^{\text{zerotrac}}$ with low uncertainty ($\sigma_{d_p} = 50$ Elo).
- Otherwise $\implies$ use $\operatorname{clip}(\hat{d}_p,\ \text{tier\_lo},\ \text{tier\_hi})$ with slightly higher uncertainty ($\sigma_{d_p} = 130$ Elo).

---

## 3. 4-Factor Composite Scoring & Anti-Trap Relevance

Once we have pattern states $(R_c, \theta_c)$ and calibrated Elo $d_p$ for every problem, how do we rank all ~4,100 problems to pick the single best next one—without falling into obscure tricky math/brainteaser traps?

Every candidate problem $p$ gets four normalized scores, each cleanly in $[0, 1]$:

### Factor 1: Need / Urgency — $U_{\text{need}}(p)$
Combines forgetting urgency, Elo gap to your goal, and FIRe knockout value:

$$
U_{\text{need}}(p) = \underbrace{\beta_{\text{sr}} \cdot \max\!\left(0,\ \frac{R^* - R_{c_0}(t)}{R^*}\right)}_{\text{Pattern Getting Rusty}} + \underbrace{\beta_{\text{gap}} \cdot \operatorname{clip}\!\left(\frac{\theta_{\text{target}} - \theta_{c_0}}{600},\ 0,\ 1\right)}_{\text{Skill Gap vs. Target Elo}} + \underbrace{\beta_{\text{ko}} \cdot U_{\text{knockout}}(p)}_{\text{FIRe Multi-Skill Compression}}
$$

*(If problem $p$ has an active direct-recall card that is overdue, its card urgency takes the max with the pattern urgency.)*

### Factor 2: Zone of Proximal Development (ZPD) — $Z(p)$
Instead of picking a rigid Easy/Medium/Hard bucket, we target a sweet-spot Elo around your current pattern skill $\theta_c + \Delta_{\text{stretch}}$ using a Gaussian bell curve:

$$
Z(p) = \exp\!\left(-\frac{\left(d_p - (\theta_{c_0} + \Delta_{\text{stretch}})\right)^2}{2 \left(\sigma_{\text{zpd}}^2 + \sigma_{d_p}^2\right)}\right)
$$

- $\Delta_{\text{stretch}}$ is a single slider from **Comfort / Fluency** ($-150$ Elo, $\sim 70\text{–}85\%$ solve rate) to **Growth / Stretch** ($+150$ Elo, $\sim 30\%$ solve rate). Default: $+60$ Elo for new learning, $-40$ Elo for review.
- Including $\sigma_{d_p}^2$ automatically widens the tolerance slightly for estimated non-contest problems so we don't over-penalize estimation noise.

### Factor 3: Interview Relevance, Quality & Anti-Trap — $V_{\text{rel}}(p)$
This is what keeps obscure tricky math / contest-only problems out of your queue:

1. **Bayesian-Smoothed Quality & Visibility Floor ($Q(p)$):**
   Raw like ratios get fooled by tiny vote counts (e.g., 9 likes / 1 dislike = $90\%$). Bayesian smoothing pulls low-vote problems toward the global average $\mu_0 \approx 0.78$ with prior weight $m = 50$:

   $$
   Q_{\text{like}}(p) = \frac{\text{likes}_p + m \cdot \mu_0}{\text{likes}_p + \text{dislikes}_p + m}
   $$

   Combined with a gentle visibility floor that saturates at $1.0$ around $20{,}000$ submissions ($\log_{10}(20000) \approx 4.3$):

   $$
   Q(p) = \operatorname{clip}\!\left(\frac{Q_{\text{like}}(p) - 0.45}{0.45},\ 0.15,\ 1.0\right) \cdot \min\!\left(1.0,\ \frac{\log_{10}(\text{total\_submitted}_p + 1)}{4.3}\right)
   $$

2. **Company Frequency & Recency ($F_{\text{comp}}(p)$):**
   Weighted average across the user's selected companies $\mathcal{C}$ (weights $\omega_k$) and chosen timeframe (`30d`, `3m`, `6m`, `all`) from open datasets like `liquidslr/leetcode-company-wise-problems`:

   $$
   F_{\text{comp}}(p) = \frac{\sum_{k \in \mathcal{C}} \omega_k \cdot \text{freq}_{k,\text{window}}(p)}{\sum_{k \in \mathcal{C}} \omega_k}
   $$

3. **Smart Anti-Trap Multiplier ($T_{\text{trap}}(p)$):**
   Tags with notoriously low interview ROI (`game-theory`, `brainteaser`, `combinatorics`, `number-theory`, `geometry`, `interactive`, `randomized`, `reservoir-sampling`, `eulerian-circuit`) receive $T_{\text{trap}}(p) = 0.20$ **UNLESS**:
   - The problem has high frequency at your target companies ($F_{\text{comp}}(p) \ge 0.35$), OR
   - It appears in Blind 75 / NeetCode 150, OR
   - You toggle off Anti-Trap mode (e.g., for competitive programming prep).

4. **Combined Relevance:**

   $$
   V_{\text{rel}}(p) = T_{\text{trap}}(p) \cdot Q(p) \cdot \Big(w_t W_{\text{topic}}(p) + w_f F_{\text{comp}}(p) + w_c C_{\text{curated}}(p)\Big)
   $$

   where $w_t + w_f + w_c = 1$ (default `0.45 / 0.35 / 0.20` with companies selected; `0.70 / 0.0 / 0.30` without).

### Factor 4: Novelty / Exposure Policy — $M_{\text{novel}}(p)$
- Unsolved problem: $1.00$
- Solved problem past cooldown (or overdue direct-recall staple): $0.75\text{–}1.00$ (adjustable via **Fresh vs. Repeat** slider)
- Recently solved / implicitly refreshed sibling still inside cooldown: $0.05$

---

### Final Composite Score (Floor-Protected Multiplicative Gating)

$$
\text{Score}(p) = \Big(\epsilon + U_{\text{need}}(p)\Big) \cdot Z(p) \cdot V_{\text{rel}}(p) \cdot M_{\text{novel}}(p) \qquad (\epsilon = 0.10)
$$

**Why multiplicative instead of a weighted sum?**
In a weighted sum, a terrible score on one dimension (e.g., an obscure $2600$ Elo `game-theory` problem when your Elo is $1500$) can still sneak to the top if another dimension is high. Multiplicative gating acts like a soft logical **AND**: a great recommendation must simultaneously be **needed**, **at the right difficulty**, **interview-relevant & high-quality**, and **not freshly done**. The small floor $\epsilon = 0.10$ ensures that even if nothing is overdue yet, the system still picks the highest-value growth problem.

---

### Worked Example: Comparing Two Candidates

Suppose your `sliding-window` Elo is $\theta = 1620$ ($R = 0.68$, rusty), `hash-table` is $R = 0.78$, target company is Meta (`3m` window), and stretch is $\Delta = +60$ (target Elo $1680$):

| Candidate | Calibrated Elo | Need ($\epsilon + U$) | ZPD ($Z$) | Relevance ($V_{\text{rel}}$) | Novelty ($M$) | **Final Score** |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Candidate A:** *Subarrays with K Different Integers* (Sliding Window + Hash Table, Meta frequent, $92\%$ likes, unsolved) | $1740$ | $0.88$ *(rusty + knocks out Hash Table)* | $0.96$ *(only $+60$ off target)* | $0.86$ *(high topic + Meta freq + clean)* | $1.00$ | **$0.73$** |
| **Candidate B:** *Obscure Contest Brainteaser* (Sliding Window + Game Theory, $1200$ submissions, $61\%$ likes, unsolved) | $2180$ | $0.72$ | $0.05$ *(too hard)* | $0.08$ *(trap tag + low likes + low volume)* | $1.00$ | **$0.003$** |

Every single number is transparent and directly inspectable in a compact 4-bar breakdown in the UI.
