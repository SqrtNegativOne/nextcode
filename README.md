# NextCode

Recommends the best LeetCode problem(s) to work on next, based on a real weakness analysis of your profile.

## Install

```bash
pip install -e .
```

## Usage

```bash
# Basic — recommend one problem
nextcode <username>

# Recommend 3 problems
nextcode <username> --count 3

# Force a topic or difficulty
nextcode <username> --topic dynamic-programming
nextcode <username> --difficulty MEDIUM
nextcode <username> --topic graph --difficulty HARD

# Tune for a specific interview target
nextcode <username> --goal faang
nextcode <username> --goal startup

# Combine flags freely
nextcode <username> --count 3 --goal faang --topic tree

# Display / output
nextcode <username> --top 8           # show 8 weakness topics instead of 5
nextcode <username> --json            # machine-readable JSON output
nextcode <username> --verbose         # show all weakness scores + candidate scores

# Cache control
nextcode <username> --no-cache        # bypass cache, fetch fresh data
nextcode <username> --clear-history   # stop avoiding previously recommended problems

# Authenticated mode — sees your full solved history (not just the last ~20)
nextcode <username> --session <LEETCODE_SESSION>   # cookie stored; omit on future runs
nextcode <username> --mark-solved two-sum          # manually mark a problem solved
```

## How it works

Pulls your topic solve counts and recent submissions from LeetCode's public GraphQL API. No login needed by default — but see [Authenticated mode](#cache-and-history) below for a more accurate solved list. Results are cached in `~/.nextcode/cache.json` (1-hour TTL) so repeat runs are instant.

Each topic gets a **weakness score**:

```
weakness = effective_weight × (1 − normalized_skill) × recency_penalty
```

- **effective_weight** — base interview importance (DP=10, Graph=9, … Math=3), scaled by `--goal` multiplier
- **normalized_skill** — your skill in this topic divided by a *proportional* expected baseline (high-weight topics have a higher bar than low-weight ones)
- **recency_penalty** — `1.0 + 0.3 × (1 − e^(−days/14))`: smooth exponential decay; solving a topic recently reduces its priority, never doing it gives the full 1.3× penalty

Queries LeetCode for problems in your top weak topic(s) at your recommended difficulty. Candidates are scored by curated list membership (+30 Blind 75, +20 NeetCode 150, +10 Grind 75). Already-solved and previously-recommended problems are heavily penalised.

Displays the top-N candidates with a plain-English explanation of why each was chosen.

## Goal modes

| Flag | Boosts |
|------|--------|
| `--goal balanced` | No boost (default) |
| `--goal faang` | DP ×1.5, Graph ×1.5, Tree ×1.3, Binary Search ×1.3, Backtracking ×1.2, Heap ×1.2 |
| `--goal startup` | Array ×1.4, String ×1.4, Hash Table ×1.4, Sliding Window ×1.3, Two Pointers ×1.3 |

## Tracked topics

Dynamic Programming, Graph, Tree, Binary Search, Backtracking, Sliding Window, Two Pointers, Stack, Heap/Priority Queue, Greedy, Array, Linked List, Trie, Union-Find, Hash Table, String, Bit Manipulation, Math

## Cache and history

- **Profile + recent submissions**: cached 1 hour in `~/.nextcode/cache.json`
- **Accumulated solved slugs**: LeetCode's public API only returns ~20 recent submissions. Without auth, each run merges those into a persistent set that grows over time. With `--session`, the tool fetches your *complete* solved history in one shot and is accurate from the first run.
- **Session cookie**: pass `--session <value>` once; it's stored in the cache and reused automatically on every subsequent run. To get the value:
  1. Log in to [leetcode.com](https://leetcode.com) in your browser
  2. Open DevTools (`F12`) → **Application** tab (Chrome/Edge) or **Storage** tab (Firefox)
  3. Under **Cookies → https://leetcode.com**, find `LEETCODE_SESSION` and copy its value
  4. Run `nextcode <username> --session <paste value here>` — the cookie is saved; you won't need to repeat this step
- **Recommendation history**: recommended problems are remembered and deprioritised on future runs; reset with `--clear-history`

## JSON output

```bash
nextcode alice --json --count 3 | jq '.recommendations[].title'
```

```json
{
  "username": "alice",
  "goal": "balanced",
  "profile": { "total_solved": 145, "easy": 55, "medium": 72, "hard": 18 },
  "weaknesses": [
    { "rank": 1, "topic": "dynamic-programming", "score": 8.71, "difficulty": "MEDIUM", ... }
  ],
  "recommendations": [
    { "rank": 1, "number": "300", "slug": "longest-increasing-subsequence",
      "title": "Longest Increasing Subsequence", "difficulty": "Medium",
      "topic": "dynamic-programming", "curated": ["Blind 75", "NeetCode 150"] }
  ]
}
```
