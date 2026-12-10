# How NextCode Schedules Problems

NextCode schedules **patterns** (like *Sliding Window*, *1D DP*, or *Shortest Path*) rather than treating every LeetCode problem as an isolated flashcard.

Everything is built around two simple questions:
1. **How strong are you at this pattern?** (tracked with **Glicko-1**)
2. **Is it time to review this pattern so you don't get rusty?** (tracked with **Pass/Fail FSRS**)

---

## 1. What We Track for Each Pattern

Every pattern $c$ stores two independent pieces of state:

### A. Skill — Glicko-1 ($\theta_c, \phi_c$)
- **Rating ($\theta_c$):** Your estimated skill in pattern $c$ on a chess-like Elo scale (roughly $1100\text{–}2600$).
- **Uncertainty ($\phi_c$):** How confident the system is in $\theta_c$, bounded between $\phi_{\min} = 50$ (well-established) and $\phi_0 = 200$ (uncertain / new).

When $\Delta t$ days pass without practicing pattern $c$, your rating $\theta_c$ stays the same, while uncertainty grows:

$$
\phi_c' = \min\!\left(\phi_0,\ \sqrt{\phi_c^2 + c^2 \cdot \Delta t}\right)
$$

Higher uncertainty means your next 1–2 solves will adjust your rating faster to re-locate your current level.

### B. Memory — Pass/Fail FSRS
Each pattern also has a standard **FSRS** spaced-repetition card using only two outcomes: **Pass** (`Good`) or **Fail** (`Again`).

FSRS tracks how likely you are to remember the pattern today—its **retrievability** $R_c(t) \in [0, 1]$—using FSRS's standard default parameters. When $R_c(t)$ drops below your target retention $R^*$ (default `0.88`), the pattern is **due for review**.

---

## 2. How Each Problem Gets a Difficulty Rating ($d_p$)

Every LeetCode problem needs a continuous difficulty score $d_p$ on the same Elo scale as $\theta_c$:

- **Contest problems (~2,650 problems):** Exact Elo rating from **Zerotrac** (derived from live LeetCode contest standings), with low uncertainty $\phi_p = 50$.
- **Non-contest problems (~1,500 classics):** Estimated from the problem's difficulty tier (`Easy / Medium / Hard`), acceptance rate, and total submission count (to account for beginners attempting famous classics more often), with uncertainty $\phi_p = 130$.

---

## 3. How NextCode Picks Your Next Problem

Problem selection happens in **two separate steps** so hard topics (like *Trie* or *Monotonic Stack*) are never crowded out by easy ones.

### Step 1: Pick a Pattern

Patterns live in a small prerequisite graph (for example, `dp-1d` $\to$ `dp-2d`, `bfs-dfs` + `heap` $\to$ `shortest-path`). A pattern unlocks once you have at least 2 passes on its prerequisites (or prior solved history in it).

Among unlocked patterns, NextCode draws from two buckets:

1. **Review Bucket:** Any pattern currently due in FSRS ($R_c(t) < R^*$), ordered by lowest $R_c(t)$.
   - If both a prerequisite and its unlocked child are due, pick the **child**—passing it refreshes both at once.
   - Reviews are capped (default: 2 per session) so reviews never block learning new material.
2. **Growth Bucket:** Unlocked patterns ranked by how far you are from your target Elo $\theta_{\text{target}}$, weighted by topic importance and company focus:

$$
\text{Priority}_c = W_c \cdot \max\!\left(0,\ \theta_{\text{target}} - \theta_c\right)
$$

### Step 2: Pick a Problem Inside That Pattern

1. **Filter out junk:** Remove premium-only problems (unless enabled), heavily disliked problems (like ratio $< 50\%$ with $\ge 50$ votes), and—when Anti-Trap is on—niche contest tags (`game-theory`, `brainteaser`, `geometry`, `combinatorics`, `number-theory`) unless they appear in Blind 75 / NeetCode 150 or high-frequency lists for your target companies.
2. **Choose a target difficulty $d^*$:** Pick a target solve probability $p^*$ (`0.75` for learning, `0.82` for overdue reviews, lower for stretch) and convert it directly to an Elo target:

$$
d^* = \theta_c - 400 \log_{10}\!\left(\frac{p^*}{1 - p^*}\right)
$$

| Mode | Target Solve Rate ($p^*$) | Target Elo ($d^*$) |
| :--- | :---: | :---: |
| Overdue Review / Warmup | $82\%$ | $\theta_c - 263$ |
| Normal Practice | $75\%$ | $\theta_c - 191$ |
| Interview Pace | $65\%$ | $\theta_c - 108$ |
| Stretch | $50\%$ | $\theta_c$ |

3. **Rank problems in the pattern:** Prefer **unsolved** problems (to test transfer rather than memorization), sorted by closeness to $d^*$ (`|d_p - d*|`), using **company frequency** and **curated list membership** (Blind 75 / NeetCode 150 / Grind 75) to break ties.
   - If the pattern has no problems as easy as $d^*$, Step 2 simply picks the easiest good problem in that pattern and labels it **Entry / Stretch**.
   - Pinned problems and top-frequency company staples can re-enter for direct review after a cooldown.

---

## 4. What Happens After You Finish a Problem

Multiple attempts on the same problem within a 2–4 hour window are grouped into a single binary session:
- **Pass ($y = 1$):** You solved it cleanly (`AC`).
- **Fail ($y = 0$):** You didn't solve it or needed the solution.

### A. Update Glicko-1 Skill ($\theta_c, \phi_c$)

Let $q = \frac{\ln 10}{400} \approx 0.005756$. First compute how much the problem's own rating uncertainty softens the update, and your expected solve probability $E$:

$$
g(\phi_p) = \frac{1}{\sqrt{1 + \frac{3 q^2 \phi_p^2}{\pi^2}}}, \qquad E = \frac{1}{1 + 10^{-g(\phi_p)(\theta_c - d_p)/400}}
$$

Then update rating and uncertainty:

$$
v = \frac{1}{q^2 \cdot g(\phi_p)^2 \cdot E(1 - E)}
$$

$$
\theta_c^{\text{new}} = \theta_c + \frac{q}{\frac{1}{(\phi_c')^2} + \frac{1}{v}} \cdot g(\phi_p) \cdot (y - E)
$$

$$
\phi_c^{\text{new}} = \max\!\left(\phi_{\min},\ \sqrt{\left(\frac{1}{(\phi_c')^2} + \frac{1}{v}\right)^{-1}}\right)
$$

- **Passing** ($y = 1$) always moves $\theta_c$ up (a lot on a hard problem, barely on an easy one) and reduces uncertainty $\phi_c$.
- **Failing** ($y = 0$) always moves $\theta_c$ down (faster if you've been away and $\phi_c'$ is wide).

### B. Update FSRS Review Timer
- **On Pass:** Record `Good` on pattern $c$'s FSRS card. Also record `Good` on any **currently due** prerequisite patterns of $c$ (so passing a harder pattern knocks out overdue basics automatically).
- **On Fail:** Record `Again` on pattern $c$'s FSRS card—**unless** the problem was a big stretch ($d_p > \theta_c + 200$), in which case only Glicko-1 updates (failing something way above your level isn't "forgetting"). Failures never cascade to prerequisites.

---

## 5. All 5 Parameters

| Parameter | Default | Role |
| :--- | :---: | :--- |
| Target solve rate $p^*$ | `0.75` (`0.82` for reviews) | Sets target difficulty $d^*$ relative to your rating |
| Target retention $R^*$ | `0.88` | Controls when FSRS marks a pattern due for review |
| Uncertainty bounds $[\phi_{\min}, \phi_0]$ | `[50, 200]` | Controls how fast ratings adapt vs. stabilize |
| Inactivity growth $c$ | `15` Elo / $\sqrt{\text{day}}$ | Controls how fast uncertainty widens during a break |
| Review cap & unlock threshold | `2 / session`, `2 passes` | Prevents review backlogs and gates advanced patterns |

---

## 6. Quick Example

Suppose your `sliding-window` skill is $\theta = 1750$ ($\phi = 55$), and you take **90 days off**:

1. **Before practicing:** Uncertainty widens to $\phi' = \sqrt{55^2 + 15^2 \cdot 90} \approx 153$, and FSRS flags `sliding-window` as due ($R < 0.88$).
2. **Problem picked:** Because it's an overdue review, NextCode uses $p^* = 0.82 \implies d^* = 1750 - 263 \approx 1487$ Elo and picks a ~1500-Elo Sliding Window problem.
3. **If you pass:** Your rating ticks up slightly ($\approx 1765$), uncertainty drops ($\approx 135$), and FSRS schedules the next review far into the future.
4. **If you fail:** Your rating drops noticeably ($\approx 1650$, faster because $\phi'$ was wide), and FSRS schedules a soon-coming refresher around $d^* \approx 1387$ Elo.
