## Project
NextCode — adaptive LeetCode problem recommender with full submission history sync, company-frequency weighting, Hierarchical Glicko-1 skill modeling, Pass/Fail FSRS spaced repetition, a FastAPI + React web GUI, and a legacy Python CLI.

### Quick Commands
- **Launch Web App (auto-builds `frontend/dist` & opens browser):** `.\run.ps1` (`-Rebuild` to force bundle rebuild, `-Dev` for FastAPI reload + Vite HMR on `:5173`)
- **Backend Server:** `uv run --directory backend python -m nextcode.server --host 127.0.0.1 --port 8765`
- **Backend Tests:** `uv run --directory backend --with pytest pytest -q`
- **Frontend Build / Typecheck:** `npm --prefix frontend run build`
- **Full History Sync CLI:** `uv run --directory backend python -m nextcode.sync <username>`
- **Legacy CLI:** `uv run --directory backend nextcode <username>` (or `python -m nextcode <username>`)

## Repository Layout
- `run.ps1` — one-command Windows launcher (builds frontend if needed, starts FastAPI on `:8765`, opens browser)
- `backend/nextcode/` — Python package (`pyproject.toml` + `uv.lock` live in `backend/`):
  - `engine.py` — swappable **M7** recommendation engine (kept isolated in backend for rapid iteration; later portable to browser TS)
  - `server.py` — FastAPI server (`/api/health`, `/api/queue`, `/api/patterns`, `/api/sync`, `/api/sync/status`, `/api/problems/{slug}/review|pin|note`) + static mount of `frontend/dist` at `/`
  - `db.py` — SQLite store at `~/.nextcode/nextcode.db` (WAL mode, `check_same_thread=False`, `SCHEMA_VERSION = 2`)
  - `sync.py` — resumable, checkpointed catalog + full submission history + progress syncer
  - `datasets.py` — Zerotrac Elo (`data.json`, 7d TTL) + `liquidslr/leetcode-company-wise-problems` CSV loaders (8 core companies × `30d`/`3m`/`6m`/`all`)
  - `api.py` — LeetCode GraphQL/REST client + `parse_auth_input()` (raw token, `Cookie:`, Chrome/Firefox Copy-as-cURL, PowerShell `Invoke-WebRequest`)
  - `curated.py` — Blind 75 / NeetCode 150 / Grind 75 frozensets + `PROBLEM_TOPICS` single source of truth
  - `analysis.py`, `cache.py`, `display.py`, `main.py` — legacy weakness-analysis CLI
- `backend/tests/` — pytest suite (`test_db.py`, `test_sync.py`, `test_engine.py`, `test_server.py`)
- `backend/benchmarks/` — Codeforces longitudinal `PRACTICE -> CONTESTANT` ablation scripts (`cf_benchmark.py`, `ordinal_test.py`; `data/` is gitignored)
- `frontend/src/` — React + TypeScript + Vite + Tailwind CSS v4 GUI:
  - `types/domain.ts` — algorithm-agnostic camelCase contract (`ScoreFactor[]`, `ProblemCandidate`, `PatternState`, `UserConfig`, `SyncOptions`)
  - `services/engineAdapter.ts`, `httpAdapter.ts`, `mockAdapter.ts` — swappable backend/demo adapter
  - `modules/` — modular toggleable panels (`TopBar`, `QueueModule`, `PatternMatrixModule`, `ControlsModule`, `InspectorModule`, `SyncModal`, `registry.ts`)
- `docs/` — algorithm writeups (`ALGORITHM_EXPLAINER_V3.md`), `READING_LIST.md`, `BENCHMARK_RESULTS.md`, `BENCHMARK_PAPER_PLAN.md`

## Core Design Principles
- **Avoid Stupidity (Pelánek):** Prefer simple, interpretable, empirically validated mechanics over large unvalidated hyperparameter surfaces.
- **UI Philosophy:** Minimal, information-dense, zero redundancies, modularizable (toggle/collapse/reorder panels). Keep frontend decoupled from engine internals via `EngineAdapter` and dynamic `ScoreFactor[]`.
- **Binary Pass/Fail Grading in UI:** UI exposes `Fail (1)` and `Pass (2)` (mapped to FSRS `Again=1` / `Good=3`). Backend `ReviewRequest` still accepts grades `1..4` for backwards compatibility, with monotonic scoring (`Good` and `Easy` both `y=1.0`).
- **Auto-API Mode:** Frontend defaults to `"api"` mode when served from `:8765` (unless overridden in `localStorage`). Empty/placeholder `"alex_dev"` resolves in `server.py` to `db_default or "sqrtnegativ1"`.

## Recommendation Engine (`backend/nextcode/engine.py` — M7)
Empirically validated on longitudinal Codeforces `PRACTICE -> CONTESTANT` logs (see `docs/BENCHMARK_RESULTS.md`):
1. **Asymmetric Episode Reconstructor:** Ignores `Compile Error` (typo forgiveness); starts a new episode at `>=12h` after an AC (merges refactors) or `>=24h` without an AC (merges overnight struggles). Historical episodes use binary Pass/Fail; clean 1-shot historical ACs get a tiny 3PL editorial guard (`eta=0.03`), raised to `eta=0.65` for `<4m` back-to-back `>=1500` Elo 1-shot ACs (burst-copy guard).
2. **3-Tier Specificity Q-Matrix (`compute_pattern_weights`):** Tier 1 algorithmic patterns (`1.0`), Tier 2 supporting (`hash-table`, `math`: `0.35` if Tier 1 present), Tier 3 generic containers (`array`, `string`: `0.05` if Tier 1/2 present), normalized to sum to `1.0`.
3. **Hierarchical Glicko-1:** Global `theta0` (`init=1450`, `phi0 in [50, 200]`) + per-pattern residuals `delta[k]` (`phi_tag in [35, 150]`), inactivity RD growth `c = 15.0 Elo/sqrt(day)`, Sherman-Morrison rank-1 update, precision-weighted identifiability re-centering. **`peakElo == effectiveElo == round(theta0 + delta[k])`** — strictly monotonic (never subtract fake rust from Elo, which causes failures to jump Elo upward).
4. **Stock Pass/Fail `py-fsrs` (`fsrs` v6) + Guardrails:**
   - Stretch-Fail Guard: failing a problem `> +200` Elo above skill updates Glicko only (skips FSRS lapse).
   - Pass-Only Prerequisite Compression: clean passes gently refresh overdue encompassed prerequisites (`R < 0.90`); failures never cascade downward.
5. **Two-Stage Deterministic Selection & Anti-Flooding:**
   - Company window backoff smoothing (`30d -> 3m -> 6m`) + company-weighted pattern demand `W_k`.
   - Repeat pool guardrails: anti-rote cooldowns (`1d` pin/fail, `4d` hard, `14d` pass), mastery dominance retirement (`pattern_elo - prob_elo > 250` unless pinned or `company_freq >= 0.40`), reachability guard (`prob_elo <= pattern_elo + 250`).
   - Stage 1 picks pattern priority deterministically (overdue urgency + weighted gap + `0.25 * phi` UCB + interleaving penalty); Stage 2 clamps ZPD target to the pattern's actual `[min_elo, max_elo]` range so hard-only patterns are never starved.

## Storage
- **SQLite (`~/.nextcode/nextcode.db`):** Primary store for the web app & syncer (`problems`, `submissions`, `user_progress`, `credentials`, `sync_state`, `zerotrac_ratings`, `company_frequencies`, `reviews`, `pins`, `notes`, `app_meta`). Auto-imports legacy `LEETCODE_SESSION` from `cache.json` if present.
- **Legacy JSON Cache (`~/.nextcode/cache.json`):** Used by the legacy CLI (`profiles`, `recent_subs` with 3600s TTL, `accumulated_solved`, `recommendation_history`, `session_cookies`).

## Critical LeetCode API Notes
- Endpoint: `POST https://leetcode.com/graphql`
- **Catalog Sync:** GraphQL `questionList` (100/page, public) returns all ~4,138 problems with `acRate`, `likes`, `dislikes`, `stats`, `similarQuestions`, and `topicTags`; `problemsetQuestionListV2` is the fallback. Unauthenticated REST `GET /api/problems/all/` returns Cloudflare 403 publicly.
- **Full History Auth:** Chrome 127+ on Windows uses App-Bound Encryption (blocking `browser-cookie3`). Authenticate via `parse_auth_input()` (paste raw `LEETCODE_SESSION`, `Cookie:` header, or Copy-as-cURL) for `submissionList` / authenticated `GET /api/problems/all/`.
- **Legacy `problemsetQuestionListV2` quirks:**
  - Filter format must use **inline literals**, not GraphQL variables (input type name is undocumented; variables return 400).
  - Topic filter: `topicFilter: { topicSlugs: ["slug"] }`, difficulty: `difficultyFilter: { difficulties: [EASY] }`.
  - `acRate` in V2 is a **0.0–1.0 float** (multiply ×100 for percentage) — NOT used in legacy CLI candidate scoring.
- **`tagProblemCounts` caveats:** Tiers are `fundamental` (Easy), `intermediate` (Medium), `advanced` (Hard). **Dynamic Programming only appears in `advanced`**, so `easy_solved` and `medium_solved` are always 0 for DP — always use `total_solved == 0` to detect untouched topics.
- **`recentAcSubmissionList`** is capped at ~20 entries for public unauthenticated profiles regardless of `limit`.

## Windows / Rich
- Always use `Console(legacy_windows=False)` to avoid CP1252 encoding errors with block chars.
- Pair with `sys.stdout.reconfigure(encoding='utf-8', errors='replace')` at module load.

## Legacy CLI (`backend/nextcode/main.py` & `analysis.py`)
- Skill score: `easy×1 + medium×3 + hard×6`; expected per topic proportional to weight; weakness `effective_weight × (1 − min(1, skill / expected)) × recency_penalty` (`1.0 + 0.3 × (1 − exp(−days/14))`).
- Difficulty rule: `total_solved == 0` → Easy; `medium < easy×0.4` → Medium; else Hard. Candidate bonus: +30 Blind75, +20 NC150, +10 Grind75, −200 solved/recommended (no `acRate`).
- CLI flags: `--count`, `--topic`, `--difficulty`, `--goal balanced|faang|startup`, `--json`, `--no-cache`, `--clear-history`, `--top`, `--verbose`, `--mark-solved`, `--session`.
- **Single Source of Truth:** `PROBLEM_TOPICS` in `curated.py` maps curated slugs → canonical topic slugs (used by `compute_recency_by_topic()` — do NOT maintain a separate hint dict). `greedy` is a first-class tracked topic (weight 6); `jump-game` / `jump-game-ii` are `greedy`, not DP.
- **18 Tracked Topics:** dynamic-programming(10), graph(9), tree(8), binary-search(8), backtracking(8), sliding-window(7), two-pointers(7), stack(7), heap-priority-queue(7), greedy(6), array(6), linked-list(6), trie(6), union-find(6), hash-table(5), string(5), bit-manipulation(3), math(3).
