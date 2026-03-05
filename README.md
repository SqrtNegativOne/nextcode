# LeetFlash

Recommends the single best LeetCode problem to work on next, based on your actual weaknesses.

## Install

```bash
pip install -e .
```

## Usage

```bash
leetflash <username>
leetflash <username> --top 3      # show top 3 weakness topics instead of 5
leetflash <username> --verbose    # debug candidate scoring
```

## How it works

1. Fetches your topic solve counts from LeetCode's public GraphQL API
2. Scores each topic by importance × (1 − your skill level), with a recency bump if you haven't touched it in >2 weeks
3. Queries LeetCode for candidate problems in your top weak topics at the right difficulty
4. Scores candidates: +30 if Blind 75, +20 if NeetCode 150, +10 if Grind 75, +10 for 40–70% acceptance rate
5. Recommends the highest-scoring candidate

Works with any public LeetCode profile. No API key or login needed.
