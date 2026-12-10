# Research Roadmap: A Standardized Longitudinal Competitive-Programming KT Benchmark (`CF-KT`)

A concrete, step-by-step plan for turning our `PRACTICE -> CONTESTANT` finding into an open, reproducible **Datasets & Benchmarks** paper (target venues: **EDM**, **AIED**, **LAK**, or **NeurIPS Datasets & Benchmarks**).

---

## 1. Core Thesis & Research Questions

**Why this paper matters:**
1. The standard online-judge benchmark in `pyKT` (`POJ`, NeurIPS '22) has **no skill tags, no difficulty ratings, and no practice/contest split**, causing Deep KT models to collapse to ~0.60 AUC.
2. Existing Codeforces dumps (`denkCF/UsersCodeforcesSubmissionsEnd2024`, `CodeNet`, `open-r1`) either strip `participantType` and `tags` or target LLM code generation rather than human student modeling.
3. **Novel Evaluation Protocol (`PRACTICE -> CONTESTANT`):** Competitive programmers routinely read editorials and iterate freely during `PRACTICE` (high pass rate, silent hint contamination), but live `CONTESTANT` rounds are timed and unassisted. Updating models on full longitudinal histories and evaluating strictly on **held-out `CONTESTANT` attempts** creates a natural zero-editorial ground truth for mastery transfer.

**Three crisp, falsifiable research questions:**
- **RQ1 (Simple Psychometrics vs. Deep KT under Shift):** Under noisy `PRACTICE -> CONTESTANT` shift, do lightweight interpretable rating models (Hierarchical Glicko, IRT, PFA, DAS3H) match or beat black-box Deep KT (`DKT`, `SAKT`, `AKT`, `simpleKT` via `pyKT`) on both discrimination (AUC) and calibration (Log-Loss, ECE)?
- **RQ2 (Editorial Contamination & Effort Signals):** How much does silent editorial contamination in `PRACTICE` inflate predicted live-contest solve rates, and do lightweight contaminated-likelihood guards ($\eta$) + ordinal WA-threshold models improve unassisted contest prediction?
- **RQ3 (Forgetting vs. Uncertainty After Breaks):** On multi-week/multi-month returnees, does explicit forgetting decay (FSRS / DASH) beat inactivity uncertainty growth (Glicko RD) for algorithmic problem solving?

---

## 2. Dataset Construction Protocol (`CF-KT`)

Collect directly from the official public Codeforces REST API (`codeforces.com/apiHelp`, obeying the 1 req/2s rate limit):

1. **Cohort Design (Pre-empting Reviewer Objections!):**
   - **Pre-ChatGPT Core Split (2015–Oct 2022):** Zero LLM contest cheating—cleanest possible ground truth for unassisted `CONTESTANT` attempts.
   - **Post-ChatGPT Shift Split (Nov 2022–2026):** Enables a dedicated bonus analysis of how LLM availability shifted `PRACTICE` and `CONTESTANT` dynamics!
   - **Scale target:** 2,000–5,000 stratified users across all rating tiers (`<1200`, `1200–1599`, `1600–1899`, `1900–2199`, `2200+`) with $\ge 100$ rated episodes and $\ge 20$ live `CONTESTANT` rounds ($\sim 1\text{–}3\text{M}$ clean episodes, $\sim 5\text{–}10\text{M}$ raw submissions).
2. **Schema (Metadata-Only — Zero Copyrighted Code or Prose):**
   - **Privacy:** Replace handles with irreversible salted hashes (`u_00001`), drop raw user code and problem statement text.
   - **Per-submission / per-episode fields:** `user_id`, `problem_id`, `contest_id`, `problem_rating`, `tags[]`, `timestamp`, `relative_time_sec`, `participant_type` (`CONTESTANT | PRACTICE | VIRTUAL | OUT_OF_COMPETITION`), `verdict`, `passed_test_count`, `wa_count_before_ac`, `user_official_rating_before`.
   - **Contest-Round Table (Pre-empting Selection Bias!):** For every official round a user participated in, also store the **full list of problems in that contest** so evaluators can report **both**:
     - *Conditional-on-attempt* metrics (did they AC the problems they submitted to?), AND
     - *Full-round* metrics (did they solve each problem in the contest up to their highest attempted index, mitigating selection bias / right-censoring!).
   - Exclude `SKIPPED` (cheating-disqualified) and `TESTING` verdicts; flag hacked submissions separately.
3. **Packaging & Release:**
   - Release as compact Parquet files on HuggingFace Datasets + Zenodo DOI (`CC BY 4.0`) with a deterministic `download_and_build.py` script and a `pyKT`-compatible loader so any KT researcher can benchmark a new model in 3 lines of Python.

### Leakage & Temporal Validity Audit (Pre-empting Reviewer #2)
Because Codeforces computes `problem.rating` from contest standings (and user ratings from contest solves), naive setups risk subtle leakage. `CF-KT` closes all four vectors explicitly:
1. **Never feed official `user_rating` to models:** Every model estimates skill strictly from the user's own past submission sequence; official ratings are used only for stratified cohort sampling (never as model inputs).
2. **User-disjoint problem calibration (zero own-outcome leakage):** Refit/verify problem difficulty $d_p$ strictly on **disjoint non-benchmark contestants** so no test user's own contest outcome touches $d_p$ (and document exact correlation with Codeforces's published `problem.rating`).
3. **Two evaluation tracks:**
   - **Track A (Calibrated Item Bank):** Disjoint-calibrated $d_p$ is given (mirrors real adaptive practice over an existing problem bank like LeetCode + Zerotrac).
   - **Track B (Strictly Online Joint Calibration):** Even $d_p$ is learned purely online from submissions strictly prior to timestamp $t$—zero future information of any kind.
4. **Rating-drift control:** Evaluate within bounded eras (e.g. `2019–Oct 2022` pre-ChatGPT vs. `2023–2025`) so multi-year Codeforces rating inflation doesn't masquerade as skill drift.

---

## 3. Experimental Benchmark Matrix

Evaluate strictly **forward-in-time** (per-user chronological online replay; zero future leakage) across 4 clean model families:

1. **Psychometric / Rating Baselines:**
   - Global Elo, Global Glicko-1, Independent Per-Tag Glicko-1, **Hierarchical Glicko-1 + Tag Specificity Q-Matrix**, **Samejima Ordinal Hierarchical Glicko** (Fail / Struggled AC / Clean 1-shot AC), **WHR** (global smoothing upper bound), **Multidimensional Elo / TrueSkill**.
2. **Classical Knowledge Tracing:**
   - **BKT**, **PFA**, **PFAE** (Pelánek), **DASH / DAS3H** (multi-window forgetting + Q-matrix).
3. **Deep Knowledge Tracing (via `pyKT`):**
   - **DKT**, **DKVMN**, **SAKT**, **AKT**, **simpleKT** — both vanilla and augmented with continuous `problem_rating` embeddings.
4. **Ablation & Stress Suites:**
   - **Clean `PRACTICE -> CONTESTANT`** vs. **Random/Mixed Split** (proves how standard mixed splits hide overconfidence!).
   - **Synthetic Editorial Injection** (flip 10% / 25% of hard `PRACTICE` failures into 1-shot ACs).
   - **Post-Break Returnee Slice** ($\Delta t \ge 30\text{d}, \ge 90\text{d}$): Glicko RD growth vs. FSRS / DASH decay.
   - **Pre-ChatGPT vs. Post-ChatGPT** calibration shift.

**Metrics:** Log-Loss (primary), Brier Score, ROC-AUC, 10-bin ECE, Mean Calibration Bias ($\overline{\hat{p} - y}$), plus per-rating-band breakdowns and inference latency (ms/episode).

---

## 4. Execution Timeline (Practical 6–8 Week Solo/Small-Team Plan)

1. **Week 1 — Pilot Scale-Up & Data Audit:** Extend `backend/benchmarks/cf_benchmark.py` to pull 500 pre-ChatGPT + 500 post-ChatGPT users with full contest-round tables; verify API pacing, anonymization, and zero-leakage episode rules.
2. **Week 2 — Full Dataset Collection & Parquet Release:** Pull 2,000–5,000 stratified users (~24–48h polite background crawl respecting 1 req/2s), write schema/integrity tests, publish Parquet + `pyKT` adapter.
3. **Week 3–4 — Psychometric + Classical KT + `pyKT` Deep Baselines:** Run all ~12 models on identical chronological splits across both *conditional-on-attempt* and *full-round* `CONTESTANT` metrics; compute bootstrap 95% confidence intervals across users.
4. **Week 5 — Deep Error Analysis & Ablations:** Pre- vs. post-ChatGPT split, post-break decay vs. Glicko RD, ordinal WA-threshold vs. binary, editorial sensitivity curves, and Pelánek-style qualitative failure case studies.
5. **Week 6–7 — Paper Writing & Artifact Reproducibility:** Draft 8–10 page paper (EDM / AIED / LAK / NeurIPS D&B format) with 1-command table/figure reproduction script (`make paper-results`).
