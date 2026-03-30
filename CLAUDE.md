# NextCode — Claude Instructions

## Project
Python CLI that recommends the next LeetCode problem based on weakness analysis.
Install: `pip install -e .` | Run: `nextcode <username>` or `python -m nextcode <username>`

## Architecture
- `api.py` — LeetCode GraphQL client (3 queries) + REST solved-list fetch
- `analysis.py` — weakness scoring engine + data classes + GOAL_MULTIPLIERS
- `curated.py` — Blind 75 / NeetCode 150 / Grind 75 as frozensets + `PROBLEM_TOPICS` dict
- `cache.py` — local JSON cache at `~/.nextcode/cache.json` (TTL, solved accumulator, history)
- `display.py` — Rich terminal output
- `main.py` — typer CLI, orchestrates everything

## Critical API Notes
- Endpoint: `POST https://leetcode.com/graphql`
- Problem list field: `problemsetQuestionListV2` (not the old `problemsetQuestionList`)
- Filter format must use **inline literals**, not GraphQL variables — the input type name is not publicly documented and variables fail with a 400
- Topic filter: `topicFilter: { topicSlugs: ["slug"] }`, difficulty: `difficultyFilter: { difficulties: [EASY] }`
- `acRate` in V2 is a **0.0–1.0 float** (multiply ×100 for percentage) — but ac rate is NOT used in candidate scoring
- `tagProblemCounts` tiers: `fundamental` = Easy, `intermediate` = Medium, `advanced` = Hard
- `tagProblemCounts` **does NOT include DP at Easy/Medium tiers** — Dynamic Programming only appears in `advanced` (Hard), so `easy_solved` and `medium_solved` are always 0 for DP regardless of reality. Use `total_solved == 0` (not `easy_solved == 0`) to detect untouched topics.
- `recentAcSubmissionList` is capped at ~20 entries for public (unauthenticated) profiles regardless of `limit`
- Full solved list requires auth: `GET https://leetcode.com/api/problems/all/` with `Cookie: LEETCODE_SESSION=<value>` returns all problems with `status: "ac"` for solved

## Windows / Rich
- Always use `Console(legacy_windows=False)` to avoid CP1252 encoding errors with block chars
- Pair with `sys.stdout.reconfigure(encoding='utf-8', errors='replace')` at module load

## Scoring
- Skill score: `easy×1 + medium×3 + hard×6`
- Expected per topic: `global_skill × (topic_weight / total_weight)` — proportional, not uniform
- Weakness: `effective_weight × (1 − min(1, skill / expected)) × recency_penalty`
- Recency penalty: `1.0 + 0.3 × (1 − exp(−days/14))` — exponential decay, 1.0 → 1.3
- Difficulty recommendation: 0 **total** solved → recommend Easy; medium < easy×0.4 → recommend Medium; else Hard (use `total_solved`, not `easy_solved` — see DP caveat above)
- Candidate bonus: +30 Blind75, +20 NC150, +10 Grind75; −200 for solved or already recommended
- Acceptance rate is **NOT** used in scoring

## CLI Flags
- `--count N` — recommend N problems (default 1)
- `--topic SLUG` — force a specific topic (moves it to front of weakness list)
- `--difficulty EASY|MEDIUM|HARD` — override difficulty for all fetched candidates
- `--goal balanced|faang|startup` — scale topic weights via GOAL_MULTIPLIERS in analysis.py
- `--json` — suppress Rich output, print structured JSON to stdout
- `--no-cache` — bypass cache, always fetch fresh
- `--clear-history` — reset recommendation history for user
- `--top N` — show N weakness topics in panel (default 5)
- `--verbose` — show full weakness score table + per-candidate scores
- `--mark-solved SLUG` — manually add slug(s) to accumulated_solved (repeatable)
- `--session VALUE` — LeetCode session cookie; stored in cache and reused automatically

## Cache (`~/.nextcode/cache.json`)
- `profiles[username]` — raw API user dict, TTL 3600s
- `recent_subs[username]` — recent submission list, TTL 3600s
- `accumulated_solved[username]` — sorted list of all slugs ever seen; grows across runs; fully replaced when session cookie is available
- `recommendation_history[username]` — slugs recommended so far; cleared with --clear-history
- `session_cookies[username]` — stored LEETCODE_SESSION cookie; set once via --session, reused automatically

## Single Source of Truth
- `PROBLEM_TOPICS` in `curated.py` maps every curated problem slug → canonical topic slug
- Used by `analysis.py`'s `compute_recency_by_topic()` — do NOT maintain a separate hint dict
- `greedy` is a first-class tracked topic (weight 6); `jump-game` / `jump-game-ii` are greedy, not DP

## Tracked Topics (18 total)
dynamic-programming(10), graph(9), tree(8), binary-search(8), backtracking(8),
sliding-window(7), two-pointers(7), stack(7), heap-priority-queue(7),
greedy(6), array(6), linked-list(6), trie(6), union-find(6),
hash-table(5), string(5), bit-manipulation(3), math(3)
