# NextCode — Claude Instructions

## Project
Python CLI that recommends the next LeetCode problem based on weakness analysis.
Install: `pip install -e .` | Run: `python -m nextcode <username>`

## Architecture
- `api.py` — LeetCode GraphQL client (3 queries)
- `analysis.py` — weakness scoring engine + data classes
- `curated.py` — Blind 75 / NeetCode 150 / Grind 75 as frozensets
- `display.py` — Rich terminal output
- `main.py` — typer CLI, orchestrates everything

## Critical API Notes
- Endpoint: `POST https://leetcode.com/graphql`
- Problem list field: `problemsetQuestionListV2` (not the old `problemsetQuestionList`)
- Filter format must use **inline literals**, not GraphQL variables — the input type name is not publicly documented and variables fail with a 400
- Topic filter: `topicFilter: { topicSlugs: ["slug"] }`, difficulty: `difficultyFilter: { difficulties: [EASY] }`
- `acRate` in V2 is a **0.0–1.0 float** (multiply ×100 for percentage)
- `tagProblemCounts` tiers: `fundamental` = Easy, `intermediate` = Medium, `advanced` = Hard

## Windows / Rich
- Always use `Console(legacy_windows=False)` to avoid CP1252 encoding errors with block chars
- Pair with `sys.stdout.reconfigure(encoding='utf-8', errors='replace')` at module load

## Scoring
- Skill score: `easy×1 + medium×3 + hard×6`
- Weakness: `topic_weight × (1 − min(1, skill / (global_skill/17))) × recency_penalty`
- Difficulty recommendation: 0 Easy → recommend Easy; medium < easy×0.4 → recommend Medium; else Hard
- Candidate bonus: +30 Blind75, +20 NC150, +10 Grind75, +10 for 40–70% ac rate
