"""Weakness scoring engine.

Turns raw LeetCode topic stats + recent submission data into an ordered list
of (topic_slug, weakness_score, recommended_difficulty) tuples.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from .curated import BLIND_75, NEETCODE_150, GRIND_75

# ---------------------------------------------------------------------------
# Topic importance weights — higher = more interview-relevant
# ---------------------------------------------------------------------------

TOPIC_WEIGHTS: dict[str, int] = {
    "dynamic-programming": 10,
    "graph":               9,
    "tree":                8,
    "binary-search":       8,
    "backtracking":        8,
    "sliding-window":      7,
    "two-pointers":        7,
    "stack":               7,
    "heap-priority-queue": 7,
    "array":               6,
    "linked-list":         6,
    "hash-table":          5,
    "string":              5,
    "trie":                6,
    "union-find":          6,
    "bit-manipulation":    3,
    "math":                3,
}

# How many main topics we consider for normalization
NUM_MAIN_TOPICS = len(TOPIC_WEIGHTS)

# Slug aliases: LeetCode sometimes uses different tag slugs in different APIs
_TAG_ALIASES: dict[str, str] = {
    "trees":                  "tree",
    "graphs":                 "graph",
    "dynamic programming":    "dynamic-programming",
    "breadth-first-search":   "graph",
    "depth-first-search":     "graph",
    "divide-and-conquer":     "dynamic-programming",
    "monotonic-stack":        "stack",
    "monotonic-queue":        "stack",
    "priority-queue":         "heap-priority-queue",
    "heap":                   "heap-priority-queue",
    "binary-indexed-tree":    "tree",
    "segment-tree":           "tree",
    "hash-map":               "hash-table",
    "hashing":                "hash-table",
    "greedy":                 "dynamic-programming",  # often paired with DP
}


def _normalize_slug(slug: str) -> str:
    """Map tag variations to canonical TOPIC_WEIGHTS keys."""
    s = slug.lower().strip()
    return _TAG_ALIASES.get(s, s)


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------


@dataclass
class TopicStats:
    slug: str
    easy_solved: int = 0
    medium_solved: int = 0
    hard_solved: int = 0

    @property
    def skill_score(self) -> float:
        return self.easy_solved * 1 + self.medium_solved * 3 + self.hard_solved * 6

    @property
    def total_solved(self) -> int:
        return self.easy_solved + self.medium_solved + self.hard_solved


@dataclass
class WeaknessTopic:
    slug: str
    weakness_score: float
    recommended_difficulty: str  # "EASY" | "MEDIUM" | "HARD"
    easy_solved: int
    medium_solved: int
    hard_solved: int
    display_name: str = ""

    @property
    def skill_pct(self) -> float:
        """0..1 skill level for display purposes (clamped)."""
        # We'll set this from outside after normalization
        return 0.0


@dataclass
class UserProfile:
    real_name: str
    total_easy: int
    total_medium: int
    total_hard: int
    topic_stats: dict[str, TopicStats] = field(default_factory=dict)

    @property
    def global_skill(self) -> float:
        return self.total_easy * 1 + self.total_medium * 3 + self.total_hard * 6

    @property
    def total_solved(self) -> int:
        return self.total_easy + self.total_medium + self.total_hard


# ---------------------------------------------------------------------------
# Parsing raw API data
# ---------------------------------------------------------------------------


def parse_user_profile(raw_user: dict) -> UserProfile:
    """Convert raw matchedUser dict from API into a UserProfile."""
    # Submission counts
    total_easy = total_medium = total_hard = 0
    for entry in raw_user.get("submitStats", {}).get("acSubmissionNum", []):
        diff = entry.get("difficulty", "").upper()
        count = entry.get("count", 0)
        if diff == "EASY":
            total_easy = count
        elif diff == "MEDIUM":
            total_medium = count
        elif diff == "HARD":
            total_hard = count

    profile = UserProfile(
        real_name=raw_user.get("profile", {}).get("realName", ""),
        total_easy=total_easy,
        total_medium=total_medium,
        total_hard=total_hard,
    )

    # Tag problem counts — three tiers: fundamental=Easy, intermediate=Medium, advanced=Hard
    tag_data = raw_user.get("tagProblemCounts", {})
    tier_map = {
        "fundamental":   "easy",
        "intermediate":  "medium",
        "advanced":      "hard",
    }

    for tier_key, difficulty_attr in tier_map.items():
        for tag_entry in tag_data.get(tier_key, []):
            raw_slug = tag_entry.get("tagSlug", "")
            slug = _normalize_slug(raw_slug)
            if slug not in TOPIC_WEIGHTS:
                continue
            solved = tag_entry.get("problemsSolved", 0)
            if slug not in profile.topic_stats:
                profile.topic_stats[slug] = TopicStats(slug=slug)
            setattr(profile.topic_stats[slug], f"{difficulty_attr}_solved", solved)

    # Ensure all tracked topics exist in the stats dict (even if 0 solved)
    for slug in TOPIC_WEIGHTS:
        if slug not in profile.topic_stats:
            profile.topic_stats[slug] = TopicStats(slug=slug)

    return profile


# ---------------------------------------------------------------------------
# Recency signal
# ---------------------------------------------------------------------------

# Slugs in each curated list mapped to their primary topic
_CURATED_TOPIC_HINTS: dict[str, str] = {
    # DP problems
    "coin-change": "dynamic-programming",
    "climbing-stairs": "dynamic-programming",
    "longest-increasing-subsequence": "dynamic-programming",
    "longest-common-subsequence": "dynamic-programming",
    "word-break": "dynamic-programming",
    "combination-sum-iv": "dynamic-programming",
    "house-robber": "dynamic-programming",
    "house-robber-ii": "dynamic-programming",
    "decode-ways": "dynamic-programming",
    "unique-paths": "dynamic-programming",
    "jump-game": "dynamic-programming",
    "jump-game-ii": "dynamic-programming",
    "partition-equal-subset-sum": "dynamic-programming",
    "coin-change-ii": "dynamic-programming",
    "edit-distance": "dynamic-programming",
    "target-sum": "dynamic-programming",
    "burst-balloons": "dynamic-programming",
    "regular-expression-matching": "dynamic-programming",
    "interleaving-string": "dynamic-programming",
    "distinct-subsequences": "dynamic-programming",
    "maximum-product-subarray": "dynamic-programming",
    "longest-palindromic-substring": "dynamic-programming",
    "palindromic-substrings": "dynamic-programming",
    # Graph
    "number-of-islands": "graph",
    "clone-graph": "graph",
    "course-schedule": "graph",
    "course-schedule-ii": "graph",
    "pacific-atlantic-water-flow": "graph",
    "longest-consecutive-sequence": "graph",
    "alien-dictionary": "graph",
    "graph-valid-tree": "graph",
    "word-ladder": "graph",
    "rotting-oranges": "graph",
    "surrounded-regions": "graph",
    "max-area-of-island": "graph",
    "network-delay-time": "graph",
    "min-cost-to-connect-all-points": "graph",
    "swim-in-rising-water": "graph",
    "cheapest-flights-within-k-stops": "graph",
    "redundant-connection": "union-find",
    "number-of-connected-components-in-an-undirected-graph": "union-find",
    "accounts-merge": "union-find",
    # Tree
    "maximum-depth-of-binary-tree": "tree",
    "same-tree": "tree",
    "invert-binary-tree": "tree",
    "binary-tree-maximum-path-sum": "tree",
    "binary-tree-level-order-traversal": "tree",
    "serialize-and-deserialize-binary-tree": "tree",
    "subtree-of-another-tree": "tree",
    "construct-binary-tree-from-preorder-and-inorder-traversal": "tree",
    "validate-binary-search-tree": "tree",
    "kth-smallest-element-in-a-bst": "tree",
    "lowest-common-ancestor-of-a-binary-search-tree": "tree",
    "lowest-common-ancestor-of-a-binary-tree": "tree",
    "diameter-of-binary-tree": "tree",
    "balanced-binary-tree": "tree",
    "binary-tree-right-side-view": "tree",
    "count-good-nodes-in-binary-tree": "tree",
    # Binary search
    "binary-search": "binary-search",
    "find-minimum-in-rotated-sorted-array": "binary-search",
    "search-in-rotated-sorted-array": "binary-search",
    "search-a-2d-matrix": "binary-search",
    "koko-eating-bananas": "binary-search",
    "time-based-key-value-store": "binary-search",
    "median-of-two-sorted-arrays": "binary-search",
    # Backtracking
    "combination-sum": "backtracking",
    "combination-sum-ii": "backtracking",
    "permutations": "backtracking",
    "subsets": "backtracking",
    "subsets-ii": "backtracking",
    "word-search": "backtracking",
    "palindrome-partitioning": "backtracking",
    "letter-combinations-of-a-phone-number": "backtracking",
    "n-queens": "backtracking",
    # Sliding window
    "longest-substring-without-repeating-characters": "sliding-window",
    "longest-repeating-character-replacement": "sliding-window",
    "minimum-window-substring": "sliding-window",
    "permutation-in-string": "sliding-window",
    "sliding-window-maximum": "sliding-window",
    # Two pointers
    "valid-palindrome": "two-pointers",
    "two-sum-ii-input-array-is-sorted": "two-pointers",
    "3sum": "two-pointers",
    "container-with-most-water": "two-pointers",
    "trapping-rain-water": "two-pointers",
    # Stack
    "valid-parentheses": "stack",
    "min-stack": "stack",
    "evaluate-reverse-polish-notation": "stack",
    "generate-parentheses": "stack",
    "daily-temperatures": "stack",
    "car-fleet": "stack",
    "largest-rectangle-in-histogram": "stack",
    # Heap
    "find-median-from-data-stream": "heap-priority-queue",
    "kth-largest-element-in-a-stream": "heap-priority-queue",
    "k-closest-points-to-origin": "heap-priority-queue",
    "kth-largest-element-in-an-array": "heap-priority-queue",
    "task-scheduler": "heap-priority-queue",
    "merge-k-sorted-lists": "heap-priority-queue",
    # Trie
    "implement-trie-prefix-tree": "trie",
    "design-add-and-search-words-data-structure": "trie",
    "word-search-ii": "trie",
    # Linked list
    "reverse-linked-list": "linked-list",
    "linked-list-cycle": "linked-list",
    "merge-two-sorted-lists": "linked-list",
    "remove-nth-node-from-end-of-list": "linked-list",
    "reorder-list": "linked-list",
    "copy-list-with-random-pointer": "linked-list",
    "add-two-numbers": "linked-list",
    "find-the-duplicate-number": "linked-list",
    "lru-cache": "linked-list",
    "reverse-nodes-in-k-group": "linked-list",
    # Array / hash table
    "two-sum": "hash-table",
    "contains-duplicate": "array",
    "product-of-array-except-self": "array",
    "maximum-subarray": "array",
    "top-k-frequent-elements": "heap-priority-queue",
    "valid-sudoku": "hash-table",
    # String
    "valid-anagram": "string",
    "group-anagrams": "string",
    "encode-and-decode-strings": "string",
    # Bit manipulation
    "sum-of-two-integers": "bit-manipulation",
    "number-of-1-bits": "bit-manipulation",
    "counting-bits": "bit-manipulation",
    "missing-number": "bit-manipulation",
    "reverse-bits": "bit-manipulation",
    "single-number": "bit-manipulation",
}


def compute_recency_by_topic(recent_submissions: list[dict]) -> dict[str, int]:
    """Return {topic_slug: days_since_last_solved} for topics in recent submissions.

    Only considers problems we have topic hints for (curated list problems).
    Unlisted problems are ignored — recency penalty for their topics won't be reduced.
    """
    now = time.time()
    latest_ts: dict[str, float] = {}

    for sub in recent_submissions:
        slug = sub.get("titleSlug", "")
        ts = float(sub.get("timestamp", 0))
        topic = _CURATED_TOPIC_HINTS.get(slug)
        if topic and (topic not in latest_ts or ts > latest_ts[topic]):
            latest_ts[topic] = ts

    return {
        topic: int((now - ts) / 86400)
        for topic, ts in latest_ts.items()
    }


# ---------------------------------------------------------------------------
# Weakness scoring
# ---------------------------------------------------------------------------


def score_weaknesses(
    profile: UserProfile,
    recent_submissions: list[dict],
) -> list[WeaknessTopic]:
    """Return topics ranked by weakness score (highest = most in need of work)."""
    recency = compute_recency_by_topic(recent_submissions)

    global_skill = max(profile.global_skill, 1.0)
    # Expected skill per topic if evenly distributed
    expected_per_topic = global_skill / NUM_MAIN_TOPICS

    results: list[WeaknessTopic] = []

    for slug, weight in TOPIC_WEIGHTS.items():
        stats = profile.topic_stats.get(slug, TopicStats(slug=slug))
        skill = stats.skill_score

        # normalized_skill: 0 = nothing done, 1 = "expected" level reached
        normalized_skill = min(1.0, skill / max(expected_per_topic, 1.0))

        # Recency penalty: if haven't touched topic in >14 days, bump priority
        days_away = recency.get(slug, 999)  # 999 = never seen in recent subs
        recency_penalty = 1.2 if days_away > 14 else 1.0

        weakness_score = weight * (1.0 - normalized_skill) * recency_penalty

        # Determine recommended difficulty
        if stats.easy_solved == 0:
            rec_difficulty = "EASY"
        elif stats.medium_solved < stats.easy_solved * 0.4:
            rec_difficulty = "MEDIUM"
        else:
            rec_difficulty = "HARD"

        results.append(
            WeaknessTopic(
                slug=slug,
                weakness_score=weakness_score,
                recommended_difficulty=rec_difficulty,
                easy_solved=stats.easy_solved,
                medium_solved=stats.medium_solved,
                hard_solved=stats.hard_solved,
                display_name=_pretty_name(slug),
            )
        )

    results.sort(key=lambda t: t.weakness_score, reverse=True)
    return results


def _pretty_name(slug: str) -> str:
    """Convert slug to display name, e.g. 'dynamic-programming' → 'Dynamic Programming'."""
    return slug.replace("-", " ").title()
