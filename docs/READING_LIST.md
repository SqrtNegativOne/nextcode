# Adaptive Practice & Scheduling — Modeling Reading List

A focused reading list for designing a scheduling and skill-modeling algorithm for algorithmic coding problems (LeetCode). Excludes UI/scraping/implementation libraries; every entry represents a distinct modeling idea or data signal on the Pareto frontier.

---

## 1. Spaced Repetition & Memory Modeling
- **SSP-MMC / FSRS Paper (Ye et al., KDD 2022)** — https://doi.org/10.1145/3534678.3539081 — Derives the Difficulty–Stability–Retrievability (DSR) memory model and optimal review scheduling via stochastic shortest paths.
- **FSRS4Anki Algorithm Wiki** — https://github.com/open-spaced-repetition/fsrs4anki/wiki — Concise equations and mechanics for modern FSRS (power-law forgetting curve, stability updates, fuzzing).
- **SRS-Benchmark (`open-spaced-repetition/srs-benchmark`)** — https://github.com/open-spaced-repetition/srs-benchmark — Large-scale empirical benchmark comparing memory models (including 2-button Pass/Fail vs. 4-button FSRS) on real review logs.
- **py-fsrs** — https://github.com/open-spaced-repetition/py-fsrs — Reference implementation and empirically trained default weights for FSRS.
- **MEMORIZE (Tabibian et al., PNAS 2019)** — https://arxiv.org/abs/1712.01856 — Formulates spaced-repetition scheduling as a marked temporal point process / optimal control problem rather than heuristic intervals.

---

## 2. Learner Modeling, Skill Rating & Adaptive Selection
- **Improving Learning Environments: Avoiding Stupidity Perspective (Pelánek & Effenberger, IEEE TLT 2022)** — https://www.fi.muni.cz/~xpelanek/publications/avoiding-stupidity-tlt-revision.pdf — Argues adaptive systems should eliminate obvious UX/model defects with simple, auditable models rather than chasing over-parameterized "optimal" fits.
- **Bayesian Knowledge Tracing, Logistic Models, and Beyond (Pelánek, UMUAI 2017)** — https://doi.org/10.1007/s11257-017-9193-2 — Best comparative survey of learner models (BKT, IRT, Elo, PFA, PFAE, and time-decay extensions) and when simple models win.
- **Applications of the Elo Rating System in Adaptive Educational Systems (Pelánek, Computers & Education 2016)** — https://doi.org/10.1016/j.compedu.2016.03.017 — Demonstrates how lightweight online Elo tracks learner skill and item difficulty competitively against heavier psychometric models.
- **proso-apps (`adaptive-learning/proso-apps`)** — https://github.com/adaptive-learning/proso-apps — Reference adaptive practice design combining Elo estimation, target success rates (~75%), and decoupled concept/item selection.
- **The Eighty Five Percent Rule for Optimal Learning (Wilson et al., Nature Communications 2019)** — https://www.nature.com/articles/s41467-019-12552-4 — Theoretical derivation of the optimal error rate (~15–30%) for maximizing learning speed.
- **Glicko & Glicko-2 Rating Systems (Mark Glickman)** — https://www.glicko.net/glicko/glicko2.pdf — Extends Elo with Rating Deviation ($\phi$) that widens during inactivity so ratings re-calibrate fast on return without fake decay penalties.
- **TrueSkill (Herbrich, Minka & Graepel, NeurIPS 2006)** — https://www.microsoft.com/en-us/research/publication/trueskilltm-a-bayesian-skill-rating-system/ — Bayesian factor-graph rating model supporting multi-skill credit assignment (directly relevant to multi-tag coding problems).
- **Whole-History Rating / WHR (Rémi Coulom, 2008)** — https://www.remi-coulom.fr/WHR/ — Models skill as a continuous-time random walk solved globally over the entire submission history rather than greedy sequential updates.

---

## 3. Hierarchical Graphs, Knowledge Tracing & Mastery Schedulers
- **Fractional Implicit Repetition / FIRe (Justin Skycak / Math Academy)** — https://justinmath.com/hierarchical-spaced-repetition-hsrs-spaced-repetition-compression-and-fractional-implicit-repetition-fire/ — Propagates fractional spaced-repetition credit downward through an encompassing skill DAG when advanced tasks are solved.
- **Trane (`trane-project/trane`)** — https://github.com/trane-project/trane — Deliberate-practice scheduler using a strict prerequisite DAG, mastery gating, and discrete mastery buckets without forgetting curves.
- **MathUA (`chuma-beep/mathua`)** — https://github.com/chuma-beep/mathua — Open-source engine combining prerequisite DAG gating, stock FSRS, and implicit repetition credit.
- **plcourse (`moaaz-ae/plcourse`)** — https://github.com/moaaz-ae/plcourse — Adaptive logic curriculum combining binary-search placement on a prerequisite DAG, stock FSRS, and child-over-parent task compression.
- **Knowledge Space Theory (Doignon & Falmagne — behind ALEKS)** — https://en.wikipedia.org/wiki/Knowledge_space — Combinatorial alternative to numeric ratings that tracks feasible knowledge states and schedules from the "outer fringe" of ready-to-learn concepts.
- **DAS3H (Choffin et al., EDM 2019)** — https://arxiv.org/abs/1905.06873 — Combines IRT, a multi-skill Q-matrix, and multi-window time decay to model multi-skill learning and forgetting jointly.
- **DASH (Lindsey, Shroyer, Pashler & Mozer, Psychological Science 2014)** — https://www.cs.colorado.edu/~mozer/papers/2014LindseyShroyerPashlerMozer.pdf — Psychological memory model unifying learner ability, item difficulty, and multi-timescale practice history.
- **Performance Factors Analysis / PFA (Pavlik, Cen & Koedinger, AIED 2009)** — https://pact.cs.cmu.edu/pubs/Pavlik%20Cen%20Koedinger%202009.pdf — Simple, interpretable logistic model counting prior successes and failures per skill.
- **Bayesian Knowledge Tracing / BKT (Corbett & Anderson, 1994)** — https://doi.org/10.1007/BF01099821 — Classic 4-parameter Hidden Markov Model for binary latent skill mastery (learn, slip, guess, prior).

---

## 4. Exploration, Adaptive Testing & Selection Paradigms
- **Item Response Theory (IRT / Rasch Model)** — https://en.wikipedia.org/wiki/Item_response_theory — Statistical foundation (1PL/2PL/3PL) relating latent skill to item difficulty, discrimination, and guessing.
- **Computerized Adaptive Testing (CAT)** — https://en.wikipedia.org/wiki/Computerized_adaptive_testing — Item-selection framework choosing the next problem to maximize Fisher information about the learner's latent ability.
- **Tutorial on Thompson Sampling (Russo et al., 2018)** — https://arxiv.org/abs/1707.02038 — Clean Bayesian bandit framework for balancing exploration (probing uncertain topics) vs. exploitation (drilling known high-value weaknesses).

---

## 5. Available Domain Data Signals (What Inputs Exist)
- **Zerotrac LeetCode Problem Ratings** — https://github.com/zerotrac/leetcode_problem_rating — Elo/MLE difficulty ratings (~2,650+ contest problems) computed from live LeetCode contest standings (ground-truth difficulty anchor).
- **Company-Wise LeetCode Problems (`liquidslr`)** — https://github.com/liquidslr/leetcode-company-wise-problems — Per-company LeetCode frequency tables across 30-day, 3-month, 6-month, and all-time windows.
- **Sean Prashad LeetCode Patterns** — https://github.com/seanprashad/leetcode-patterns — Fine-grained algorithmic pattern taxonomy grouping problems more cleanly than raw LeetCode tags.
- **Nan-Do/leetcode_contests (HuggingFace)** — https://huggingface.co/datasets/Nan-Do/leetcode_contests — Historical LeetCode contest standings useful for cross-sectional difficulty calibration.
- **Codeforces API** — https://codeforces.com/apiHelp — Closest public proxy with longitudinal multi-attempt user histories + Elo-rated problems for offline algorithm backtesting.


---

Hello Gemini.
I want an algorithm that helps you select the next best leetcode problem to solve.
Assume you have... the following data.

---

1. Your Personal History (from Authenticated LeetCode Sync + UI)

• Every historical submission (submissions table):
    • id, title_slug, timestamp (exact UTC second of each submit)
    • status_display / is_accepted (Accepted, Wrong Answer, Time Limit Exceeded, Runtime Error, Compile Error, etc.)
    • lang, runtime, memory
• Per-problem summary (user_progress table):
    • title_slug, status (AC or ATTEMPTED), num_submitted, last_submitted_at
• Explicit NextCode UI actions (going forward only):
    • reviews: (slug, grade, reviewed_at) when you manually grade a problem in the UI
    • pins: slugs you pin for direct review


2. Problem & External Metadata (~4,138 Problems)

• LeetCode catalog (problems table):
    • slug, frontend_id, title, difficulty (Easy / Medium / Hard), paid_only
    • ac_rate, total_accepted, total_submitted
    • likes, dislikes
    • topic_tags (e.g. ["array", "sliding-window", "hash-table"])
    • similar_questions (LeetCode's linked sibling problems)
• Zerotrac (zerotrac_ratings table): [optional]
    • Exact contest Elo rating, contest_slug, problem_index (Q1–Q4) for ~2,656 contest problems
• Company frequencies (company_frequencies table): [optional]
    • (company, window ∈ {30d, 3m, 6m, all}, slug, frequency ∈ [0, 1])
• Curated flags: [optional]
    • Membership in Blind 75, NeetCode 150, Grind 75


3. Live User Controls (UserConfig)

• Selected companies + per-company weights + recency window (30d / 3m / 6m / all)
• Per-pattern importance multipliers
• Target Elo & comfort/stretch preference, Fresh vs. Repeat slider, Anti-Trap toggle
──────
4. What We Do Not Have (Key Modeling Constraints)

5. No think-time / solve duration on first-try ACs (we only have submit timestamps, not when you opened the problem—a 5-minute breeze and a 2-hour struggle look identical if both submitted once).
6. No editorial / hint flag on past solves (LeetCode's API doesn't record whether you looked up the answer before submitting AC).
7. No past Again / Hard / Good / Easy ratings—only timestamped AC and non-AC attempts.

---

I have given you some starting points for your research in your quest to find an algorithm that can help me find the next best leetcode agent to solve.

Think for as long as you want, use subagents if you want, whenever. Construct an algorithm that can work.

You do not need to build an actual entire application! Just the algorithm, and a good explanation of that algorithm. And it shouldn't be stupid, that's all.

This folder is completely empty because I wanted to get an unbiased opinion.