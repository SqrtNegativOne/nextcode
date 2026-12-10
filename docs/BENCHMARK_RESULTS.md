# Codeforces Longitudinal Backtest Benchmark Results

**Generated:** `2026-12-10 17:33 UTC`  
**Script:** [`backend/benchmarks/cf_benchmark.py`](../backend/benchmarks/cf_benchmark.py)  
**Sampling Contests:** `[2207]` (Div. 1 + Div. 2 rated participants, seed `42`)

---

## 1. Sample Summary

| Metric | Value |
| :--- | :---: |
| Stratified Users | **40** (8 per rating band, min 100 rated episodes & 15 live `CONTESTANT` episodes) |
| Total Reconstructed Episodes | **18,904** (pass rate `92.0%`) |
| Post-Warmup Episodes (idx $\ge$ 10) | **18,504** (pass rate `92.1%`) |
| Live `CONTESTANT` Episodes (post-warmup) | **6,132** (pass rate `88.9%`) |
| `PRACTICE` / `VIRTUAL` Episodes (post-warmup) | **12,372** (pass rate `93.6%`) |
| Post-Break Return Episodes ($\Delta t_{\text{user}} \ge 30\text{d}$) | **116** (first 3 post-break episodes: **320**) |
| Tag-Break Return Episodes ($\Delta t_{\text{tag}} \ge 30\text{d}$) | **341** |

| Rating Band | Users | Total Episodes | Contestant Episodes | Overall Pass Rate |
| :--- | :---: | :---: | :---: | :---: |
| `<1200` | 8 | 3,147 | 715 | 90.8% |
| `1200-1499` | 8 | 3,799 | 1,041 | 89.8% |
| `1500-1799` | 8 | 3,564 | 1,269 | 92.1% |
| `1800-2099` | 8 | 3,732 | 1,744 | 91.2% |
| `2100+` | 8 | 4,662 | 1,485 | 95.3% |

**Evaluation protocol:** Strict forward-in-time online replay. For each episode, the model predicts $\hat{p} \in [0.001, 0.999]$ *before* seeing the outcome, is scored against binary `is_ac`, and is then updated. Warm-up skips the first 10 episodes per user from metrics (models still update on them).

---

## 2. Primary Results: Post-Warmup Episodes ($N = 18,504$, pass rate `92.1%`)

| ID | Model | Log-Loss ↓ | Brier ↓ | ROC-AUC ↑ | Mean Bias (p̂−y) | 10-Bin ECE ↓ |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| M1 | M1: Global Elo (K=32) | 0.30005 | 0.08411 | 0.79688 | -0.04358 | 0.06127 |
| M2 | M2: Global Glicko-1 | 0.26543 | 0.07374 | 0.80202 | -0.02825 | 0.04458 |
| M3 | M3: Per-Tag Glicko-1 (v3) | 0.31349 | 0.09137 | 0.79232 | -0.07040 | 0.07449 |
| M4 | M4: Hier-Glicko (Uniform) | 0.26151 | **0.07308** | 0.80276 | -0.02930 | **0.04258** |
| M5 | M5: Hier-Glicko + Q-Matrix | **0.26144** | 0.07320 | **0.80291** | -0.03071 | 0.04283 |
| M6 | M6: M5 + 4-Bucket WA-Friction | 0.36301 | 0.11040 | 0.79919 | -0.13316 | 0.13316 |
| M7 | M7: M5 + Editorial Guard (eta=0.03) | 0.27075 | 0.07662 | 0.80274 | -0.04020 | 0.04920 |
| M8 | M8: M5 + Editorial Guard (eta=0.18) | 0.30201 | 0.08782 | 0.80232 | -0.07077 | 0.07140 |
| M9 | M9: M5 + No Inactivity Growth (c=0) | 0.27919 | 0.07927 | 0.80003 | -0.04740 | 0.05659 |

### All Episodes Including Cold-Start Warm-up ($N = 18,904$)

| ID | Model | Log-Loss ↓ | Brier ↓ | ROC-AUC ↑ | Mean Bias (p̂−y) | 10-Bin ECE ↓ |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| M1 | M1: Global Elo (K=32) | 0.31142 | 0.08679 | 0.79539 | -0.04643 | 0.06444 |
| M2 | M2: Global Glicko-1 | 0.27224 | 0.07574 | 0.80083 | -0.03092 | 0.04696 |
| M3 | M3: Per-Tag Glicko-1 (v3) | 0.32279 | 0.09374 | 0.79099 | -0.07289 | 0.07664 |
| M4 | M4: Hier-Glicko (Uniform) | 0.26798 | **0.07501** | 0.80155 | -0.03197 | **0.04465** |
| M5 | M5: Hier-Glicko + Q-Matrix | **0.26784** | 0.07512 | **0.80173** | -0.03338 | 0.04490 |
| M6 | M6: M5 + 4-Bucket WA-Friction | 0.36914 | 0.11203 | 0.79807 | -0.13466 | 0.13466 |
| M7 | M7: M5 + Editorial Guard (eta=0.03) | 0.27927 | 0.07892 | 0.80121 | -0.04312 | 0.05156 |
| M8 | M8: M5 + Editorial Guard (eta=0.18) | 0.31120 | 0.09017 | 0.80070 | -0.07340 | 0.07367 |
| M9 | M9: M5 + No Inactivity Growth (c=0) | 0.28529 | 0.08107 | 0.79901 | -0.04970 | 0.05838 |

---

## 3. Clean Unassisted Benchmark: Live `CONTESTANT` Episodes ($N = 6,132$, pass rate `88.9%`)

Live `CONTESTANT` submissions cannot use editorials, making this the gold-standard test for true unassisted solve prediction and calibration bias.

| ID | Model | Log-Loss ↓ | Brier ↓ | ROC-AUC ↑ | Mean Bias (p̂−y) | 10-Bin ECE ↓ |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| M1 | M1: Global Elo (K=32) | 0.28253 | 0.08073 | 0.85927 | +0.00870 | 0.04117 |
| M2 | M2: Global Glicko-1 | 0.27038 | 0.07703 | 0.86061 | +0.02262 | 0.03784 |
| M3 | M3: Per-Tag Glicko-1 (v3) | 0.27632 | 0.08206 | 0.85692 | -0.01005 | 0.03509 |
| M4 | M4: Hier-Glicko (Uniform) | 0.26682 | 0.07662 | 0.86027 | +0.02110 | 0.03526 |
| M5 | M5: Hier-Glicko + Q-Matrix | 0.26567 | **0.07653** | 0.86110 | +0.02029 | 0.03425 |
| M6 | M6: M5 + 4-Bucket WA-Friction | 0.27950 | 0.08540 | **0.86969** | -0.05960 | 0.05960 |
| M7 | M7: M5 + Editorial Guard (eta=0.03) | **0.26411** | 0.07668 | 0.86152 | +0.01279 | **0.03078** |
| M8 | M8: M5 + Editorial Guard (eta=0.18) | 0.26811 | 0.07922 | 0.85976 | -0.01360 | 0.03105 |
| M9 | M9: M5 + No Inactivity Growth (c=0) | 0.26809 | 0.07814 | 0.86150 | +0.00766 | 0.03336 |

---

## 4. Question-by-Question Ablations

### Q1. Architecture: Elo vs. Global Glicko vs. Per-Tag Glicko (v3) vs. Hierarchical Glicko + Q-Matrix

**Early Learning (Episodes 10–49, $N = 1,600$) vs. Mature History (Episodes 100+, $N = 14,904$):**

#### Early Learning (Episodes 10–49)
| ID | Model | Log-Loss ↓ | Brier ↓ | ROC-AUC ↑ | Mean Bias (p̂−y) | 10-Bin ECE ↓ |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| M1 | M1: Global Elo (K=32) | 0.52505 | 0.15291 | 0.79232 | -0.09969 | 0.12788 |
| M2 | M2: Global Glicko-1 | 0.34100 | 0.10317 | 0.82761 | -0.04304 | 0.05379 |
| M3 | M3: Per-Tag Glicko-1 (v3) | 0.47517 | 0.14508 | 0.79427 | -0.10692 | 0.11222 |
| M4 | M4: Hier-Glicko (Uniform) | 0.33390 | **0.10128** | 0.82781 | -0.04512 | **0.05151** |
| M5 | M5: Hier-Glicko + Q-Matrix | **0.33320** | 0.10130 | **0.82931** | -0.04637 | 0.05231 |

#### Mature History (Episodes 100+)
| ID | Model | Log-Loss ↓ | Brier ↓ | ROC-AUC ↑ | Mean Bias (p̂−y) | 10-Bin ECE ↓ |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| M1 | M1: Global Elo (K=32) | 0.26499 | 0.07245 | 0.79113 | -0.03496 | 0.05378 |
| M2 | M2: Global Glicko-1 | 0.24934 | 0.06749 | 0.79338 | -0.02646 | 0.04387 |
| M3 | M3: Per-Tag Glicko-1 (v3) | 0.28583 | 0.08184 | 0.78713 | -0.06518 | 0.07081 |
| M4 | M4: Hier-Glicko (Uniform) | **0.24553** | **0.06688** | 0.79442 | -0.02726 | **0.04151** |
| M5 | M5: Hier-Glicko + Q-Matrix | 0.24555 | 0.06704 | **0.79443** | -0.02869 | 0.04223 |

#### Per-Rating-Band Log-Loss (Post-Warmup, Lower is Better)
| Model | `<1200` | `1200-1499` | `1500-1799` | `1800-2099` | `2100+` |
| :--- | :---: | :---: | :---: | :---: | :---: |
| M1 (M1: Global Elo (K=32)) | 0.27852 | 0.31591 | 0.27559 | 0.31807 | 0.30581 |
| M2 (M2: Global Glicko-1) | 0.27317 | 0.31083 | 0.26011 | 0.28395 | 0.21267 |
| M3 (M3: Per-Tag Glicko-1 (v3)) | 0.28247 | 0.32729 | 0.28125 | 0.33045 | 0.33405 |
| M4 (M4: Hier-Glicko (Uniform)) | 0.27313 | 0.30770 | 0.25556 | 0.27773 | 0.20786 |
| M5 (M5: Hier-Glicko + Q-Matrix) | 0.27236 | 0.30712 | 0.25479 | 0.27851 | 0.20849 |

**Findings (Q1):**
- Best architecture on Post-Warmup All Episodes: **M5** (`LL = 0.26144`); best on Live `CONTESTANT`: **M5** (`LL = 0.26567`).
- **Independent Per-Tag Glicko-1 (M3, v3)** suffers badly (`LL = 0.31349` post-warmup, `0.27632` contestant) compared to **Hierarchical Glicko-1 + Q-Matrix (M5)** (`LL = 0.26144` post-warmup, `0.26567` contestant) — a gain of `+0.05205` Log-Loss overall and `+0.14197` in early episodes (10–49), because M3 starts every unseen tag blind at 1500 instead of inheriting global skill $\theta_0$.
- **Hierarchical Glicko (M4/M5) vs Global Glicko (M2):** M5 changes post-warmup Log-Loss by `-0.00399` (Live `CONTESTANT`: `-0.00472`) and ROC-AUC by `+0.00089` (Live `CONTESTANT`: `+0.00049`).
- **Specificity Q-Matrix (M5) vs Uniform Tag Weights (M4):** `-0.00008` Log-Loss post-warmup (`-0.00116` on Live `CONTESTANT`).

---

### Q2. Binary Pass/Fail (M5) vs. 4-Bucket WA-Friction `1.0 / 0.75 / 0.55 / 0.35 / 0.0` (M6)

| Slice | M5 (Binary) LL | M6 (WA-Friction) LL | $\Delta$ LL (M6 − M5) | M5 Mean Bias | M6 Mean Bias | M5 ECE | M6 ECE |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Post-Warmup All | 0.26144 | 0.36301 | +0.10157 | -0.03071 | -0.13316 | 0.04283 | 0.13316 |
| Live `CONTESTANT` | 0.26567 | 0.27950 | +0.01383 | +0.02029 | -0.05960 | 0.03425 | 0.05960 |
| `PRACTICE` / `VIRTUAL` | 0.25934 | 0.40440 | +0.14506 | -0.05600 | -0.16961 | 0.05676 | 0.16961 |

**Findings (Q2):**
- Training on 4-bucket WA-friction (M6) **hurts** binary solve prediction by `+0.10157` Log-Loss overall (`+0.01383` on live `CONTESTANT`), shifting Mean Bias from `-0.03071` to `-0.13316` (live `CONTESTANT`: `+0.02029` $\to$ `-0.05960`). Penalizing ACs that required WAs systematically depresses estimated skill below true solve probability because an AC after 1–3 WAs is still a solve.
- **Important nuance:** On live `CONTESTANT`, M6 actually achieves the **highest ROC-AUC** (`0.86969` vs M5's `0.86110`, `+0.00858`), showing that WA count carries real **rank-ordering** signal in saturated practice logs (93.6% pass rate). However, feeding fractional WA targets directly into a binary Glicko likelihood destroys probability calibration (ECE jumps `0.04283` $\to$ `0.13316` overall, `0.03425` $\to$ `0.05960` on live contests), which would distort ZPD difficulty targeting.

---

### Q3. Editorial Guard Ablation: $\eta = 0$ (M5) vs. $\eta = 0.03$ (M7) vs. $\eta = 0.18$ (M8)

#### A. Clean Unmodified Live `CONTESTANT` Episodes ($N = 6,132$)
| ID | Model | Log-Loss ↓ | Brier ↓ | ROC-AUC ↑ | Mean Bias (p̂−y) | 10-Bin ECE ↓ |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| M5 | M5: Hier-Glicko + Q-Matrix | 0.26567 | **0.07653** | 0.86110 | +0.02029 | 0.03425 |
| M7 | M7: M5 + Editorial Guard (eta=0.03) | **0.26411** | 0.07668 | **0.86152** | +0.01279 | **0.03078** |
| M8 | M8: M5 + Editorial Guard (eta=0.18) | 0.26811 | 0.07922 | 0.85976 | -0.01360 | 0.03105 |

#### B. Synthetically Contaminated `PRACTICE` (15% of hard fails with $d_p > r_{\text{user}} + 200$ flipped to fake 1-shot ACs) $\to$ Clean Live `CONTESTANT` ($N = 6,132$)
- Total `PRACTICE` failures: `816`
- Eligible hard `PRACTICE` failures ($d_p > r_{\text{user}} + 200$): `300`
- Flipped into fake 1-shot ACs (15%): **`44`**

| ID | Model | Log-Loss ↓ | Brier ↓ | ROC-AUC ↑ | Mean Bias (p̂−y) | 10-Bin ECE ↓ |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| M2 | M2: Global Glicko-1 | 0.27163 | 0.07729 | 0.86042 | +0.02400 | 0.03904 |
| M3 | M3: Per-Tag Glicko-1 (v3) | 0.27655 | 0.08198 | 0.85657 | -0.00874 | 0.03466 |
| M4 | M4: Hier-Glicko (Uniform) | 0.26806 | 0.07685 | 0.85989 | +0.02244 | 0.03639 |
| M5 | M5: Hier-Glicko + Q-Matrix | 0.26700 | **0.07682** | 0.86061 | +0.02159 | 0.03558 |
| M6 | M6: M5 + 4-Bucket WA-Friction | 0.27884 | 0.08518 | **0.86948** | -0.05802 | 0.05802 |
| M7 | M7: M5 + Editorial Guard (eta=0.03) | **0.26519** | 0.07689 | 0.86095 | +0.01406 | 0.03189 |
| M8 | M8: M5 + Editorial Guard (eta=0.18) | 0.26876 | 0.07933 | 0.85898 | -0.01243 | **0.03067** |

#### C. Stress Test: Heavy Editorial Contamination (35% of hard `PRACTICE` fails with $d_p > r_{\text{user}} + 100$ flipped to fake 1-shot ACs) $\to$ Clean Live `CONTESTANT`
- Eligible hard `PRACTICE` failures ($d_p > r_{\text{user}} + 100$): `375`
- Flipped into fake 1-shot ACs (35%): **`136`**

| ID | Model | Log-Loss ↓ | Brier ↓ | ROC-AUC ↑ | Mean Bias (p̂−y) | 10-Bin ECE ↓ |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| M5 | M5: Hier-Glicko + Q-Matrix | 0.26884 | 0.07707 | 0.85997 | +0.02510 | 0.03785 |
| M7 | M7: M5 + Editorial Guard (eta=0.03) | **0.26629** | **0.07699** | **0.86046** | +0.01721 | 0.03334 |
| M8 | M8: M5 + Editorial Guard (eta=0.18) | 0.26879 | 0.07925 | 0.85840 | -0.00931 | **0.03080** |

**Findings (Q3):**
- On **real unmodified live `CONTESTANT` logs**, $\eta = 0.18$ (M8) introduces a clear downward calibration bias (`Mean Bias = -0.01360` vs M5's `+0.02029`, ECE `0.03105` vs `0.03425`, Log-Loss `0.26811` vs `0.26567`).
- Meanwhile, tiny $\eta = 0.03$ (M7) shifts clean `CONTESTANT` Mean Bias only modestly (`+0.01279` vs `+0.02029`, Log-Loss `0.26411` vs `0.26567`).
- On **15% contaminated hard `PRACTICE` $\to$ clean `CONTESTANT`**, Log-Loss is: M5 `0.26700` (bias `+0.02159`), M7 `0.26519` (bias `+0.01406`), M8 `0.26876` (bias `-0.01243`).
- Even under **35% heavy contamination**, M5 `0.26884` (bias `+0.02510`), M7 `0.26629` (bias `+0.01721`), M8 `0.26879` (bias `-0.00931`).

---

### Q4. Inactivity RD Growth Ablation: $c = 15$ (M5) vs. $c = 0$ (M9)

| Slice | $N$ | M5 ($c=15$) LL | M9 ($c=0$) LL | $\Delta$ LL (M5 − M9) | M5 Brier | M9 Brier | M5 ECE | M9 ECE |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Post-Warmup All | 18,504 | 0.26144 | 0.27919 | -0.01776 | 0.07320 | 0.07927 | 0.04283 | 0.05659 |
| Live `CONTESTANT` | 6,132 | 0.26567 | 0.26809 | -0.00242 | 0.07653 | 0.07814 | 0.03425 | 0.03336 |
| **User Return ($\Delta t_{\text{user}} \ge 30\text{d}$)** | 116 | 0.21052 | 0.21348 | -0.00296 | 0.05086 | 0.05345 | 0.04562 | 0.04687 |
| **First 3 Post-Break Episodes ($\Delta t_{\text{user}} \ge 30\text{d}$)** | 320 | 0.27624 | 0.28866 | -0.01243 | 0.06681 | 0.07212 | 0.05470 | 0.05884 |
| **Tag Return (all seen tags $\ge 30\text{d}$)** | 341 | 0.28482 | 0.30201 | -0.01719 | 0.07598 | 0.08069 | 0.06120 | 0.06748 |
| **Tag Return (any tag $\ge 30\text{d}$)** | 3,056 | 0.30988 | 0.34672 | -0.03684 | 0.09020 | 0.10181 | 0.05393 | 0.08187 |

**Findings (Q4):**
- On **User-level post-break returnees ($\Delta t_{\text{user}} \ge 30\text{d}$)**, $c = 15$ (M5) improves Log-Loss by `-0.00296` (`-0.01243` across the first 3 post-break episodes) relative to $c = 0$ (M9).
- On **Tag-level breaks**, $c = 15$ improves Log-Loss by `-0.01719` (all seen tags $\ge 30\text{d}$) and `-0.03684` (any tag $\ge 30\text{d}$, $N = 3,056$), and also improves overall Post-Warmup Log-Loss by `-0.01776` because without RD growth ($c=0$), ratings freeze at $\phi_{\min}$ and lag behind users' real skill improvement over time.

---

## 5. Executive Summary: What Clearly Won vs. Lost

| Design Question | Clear Winner | Clear Loser | Key Empirical Evidence |
| :--- | :--- | :--- | :--- |
| **1. Skill Model Architecture** | **Hierarchical Glicko-1 + Specificity Q-Matrix (M5)** | **Independent Per-Tag Glicko-1 [v3] (M3)** & **Global Elo (M1)** | M5 beats v3 (M3) by `-0.05205` LL overall (`-0.14197` in early episodes 10–49, `-0.01065` on live contests), beats Global Glicko (M2) across every rating band (`-0.00472` LL on live contests), and edges Uniform Hierarchical (M4) on every live-contest metric. |
| **2. Binary vs. 4-Bucket WA-Friction** | **Binary Pass/Fail (M5)** for calibrated probability & ZPD | **Direct 4-Bucket WA-Friction (M6)** into Glicko | M6 degrades Log-Loss by `+0.10157` overall (`+0.01383` live contests) and induces `-0.133` downward bias (`ECE = 0.133`), even though WA friction boosts live-contest ROC-AUC (`0.86969` vs `0.86110`). Do **not** feed raw fractional WA scores directly into Glicko; keep binary outcomes for calibration. |
| **3. Editorial Guard ($\eta$)** | **Tiny $\eta = 0.03$ (M7)** | **Heavy $\eta = 0.18$ (M8)** | M7 wins **all** live-contest benchmarks — clean (`0.26411` LL, `0.03078` ECE), 15%-contaminated (`0.26519` LL), and 35%-contaminated (`0.26629` LL) — trimming practice-induced overconfidence (`+0.020 -> +0.013` bias). Heavy $\eta = 0.18$ (M8) over-corrects into systematic negative bias (`-0.014` live contests, `-0.071` overall) and loses on LL, Brier, and AUC across every setting. |
| **4. Inactivity RD Growth ($c$)** | **$c = 15$ (M5)** | **$c = 0$ (M9)** | $c = 15$ wins on every slice: `-0.01776` LL overall, `-0.01243` on first 3 post-break episodes ($\Delta t \ge 30\text{d}$), `-0.01719` on all-tag 30d breaks, and `-0.03684` on any-tag 30d breaks. |
