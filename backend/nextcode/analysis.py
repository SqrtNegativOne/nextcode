"""Weakness scoring engine.

Turns raw LeetCode topic stats + recent submission data into an ordered list
of (topic_slug, weakness_score, recommended_difficulty) tuples.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

from .curated import PROBLEM_DIFFICULTIES, PROBLEM_TOPICS

# Difficulty tier name used in TopicStats attributes
_DIFF_TO_ATTR: dict[str, str] = {"EASY": "easy_solved", "MEDIUM": "medium_solved", "HARD": "hard_solved"}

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
    "greedy":              6,
    "array":               6,
    "linked-list":         6,
    "trie":                6,
    "union-find":          6,
    "hash-table":          5,
    "string":              5,
    "bit-manipulation":    3,
    "math":                3,
}

_TOTAL_WEIGHT = sum(TOPIC_WEIGHTS.values())
NUM_MAIN_TOPICS = len(TOPIC_WEIGHTS)

# Slug aliases: LeetCode uses different tag slugs in different API responses.
# Note: "greedy" is now a tracked topic — it no longer aliases to DP.
_TAG_ALIASES: dict[str, str] = {
    "trees":               "tree",
    "graphs":              "graph",
    "dynamic programming": "dynamic-programming",
    "breadth-first-search": "graph",
    "depth-first-search":  "graph",
    "divide-and-conquer":  "dynamic-programming",
    "monotonic-stack":     "stack",
    "monotonic-queue":     "stack",
    "priority-queue":      "heap-priority-queue",
    "heap":                "heap-priority-queue",
    "binary-indexed-tree": "tree",
    "segment-tree":        "tree",
    "hash-map":            "hash-table",
    "hashing":             "hash-table",
}

# ---------------------------------------------------------------------------
# Goal multipliers — scale topic weights for different interview targets
# ---------------------------------------------------------------------------
# Multipliers only affect the *effective weight* used in weakness scoring.
# They don't inflate the expected-skill baseline, so a topic you've already
# mastered stays low priority even with a goal multiplier.

GOAL_MULTIPLIERS: dict[str, dict[str, float]] = {
    "balanced": {},
    "faang": {
        "dynamic-programming": 1.5,
        "graph":               1.5,
        "tree":                1.3,
        "binary-search":       1.3,
        "backtracking":        1.2,
        "heap-priority-queue": 1.2,
    },
    "startup": {
        "array":          1.4,
        "string":         1.4,
        "hash-table":     1.4,
        "sliding-window": 1.3,
        "two-pointers":   1.3,
        "greedy":         1.2,
    },
}


def _compute_topic_importance_factors() -> dict[str, float]:
    """Compute a per-topic importance multiplier based on frequency and difficulty.

    Frequency = number of curated problems in the topic (more problems → more
    interview-relevant).  Ease score = fraction of Easy problems in the topic
    (easier topics appear more often in interviews and are more accessible).

    Both are normalized so the average topic gets a multiplier of 1.0 — topics
    that are more frequent AND easier than average get > 1.0, rarer or harder
    topics get < 1.0.
    """
    _DIFF_EASE = {"EASY": 1.0, "MEDIUM": 0.5, "HARD": 0.0}

    counts: dict[str, dict[str, int]] = {
        slug: {"total": 0, "ease_sum": 0} for slug in TOPIC_WEIGHTS
    }
    for prob_slug, topic in PROBLEM_TOPICS.items():
        if topic not in counts:
            continue
        diff = PROBLEM_DIFFICULTIES.get(prob_slug, "MEDIUM")
        counts[topic]["total"] += 1
        counts[topic]["ease_sum"] += _DIFF_EASE[diff]

    max_total = max((c["total"] for c in counts.values()), default=1) or 1

    raw: dict[str, float] = {}
    for topic, c in counts.items():
        total = c["total"] or 1
        freq_score = c["total"] / max_total          # 0.0 → 1.0
        ease_score = c["ease_sum"] / total            # 0.0 (all Hard) → 1.0 (all Easy)
        # Combine: frequent + easy → higher importance.
        # Floor at 0.1 so topics absent from curated lists still get some weight.
        raw[topic] = max(freq_score * (1.0 + ease_score), 0.1)

    # Normalize around 1.0 so existing TOPIC_WEIGHTS stay in the same ballpark
    mean = sum(raw.values()) / len(raw) if raw else 1.0
    return {topic: v / mean for topic, v in raw.items()}


# Pre-computed once at import time (PROBLEM_TOPICS / PROBLEM_DIFFICULTIES are static)
_TOPIC_IMPORTANCE_FACTORS: dict[str, float] = _compute_topic_importance_factors()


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

    # tagProblemCounts tiers: fundamental=Easy, intermediate=Medium, advanced=Hard
    tag_data = raw_user.get("tagProblemCounts", {})
    tier_map = {
        "fundamental":  "easy",
        "intermediate": "medium",
        "advanced":     "hard",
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

    # Ensure every tracked topic exists, even if the user has done nothing in it
    for slug in TOPIC_WEIGHTS:
        if slug not in profile.topic_stats:
            profile.topic_stats[slug] = TopicStats(slug=slug)

    return profile


def augment_profile_from_solved(profile: UserProfile, solved_slugs: set[str]) -> None:
    """Patch topic stats using curated slug→topic+difficulty mappings.

    tagProblemCounts omits DP at Easy/Medium tiers (and has other gaps).
    When we have the full solved list we can compute accurate per-topic counts
    directly and take the max against whatever the API returned, so we never
    regress topics that ARE counted correctly.

    Mutates profile.topic_stats in-place.
    """
    curated_counts: dict[str, dict[str, int]] = {slug: {"easy_solved": 0, "medium_solved": 0, "hard_solved": 0} for slug in TOPIC_WEIGHTS}

    for prob_slug in solved_slugs:
        topic = PROBLEM_TOPICS.get(prob_slug)
        if topic not in curated_counts:
            continue
        diff = PROBLEM_DIFFICULTIES.get(prob_slug, "MEDIUM").upper()
        attr = _DIFF_TO_ATTR.get(diff)
        if attr:
            curated_counts[topic][attr] += 1

    for topic, counts in curated_counts.items():
        stats = profile.topic_stats.setdefault(topic, TopicStats(slug=topic))
        # Take max so API data and curated data are merged without regression.
        stats.easy_solved   = max(stats.easy_solved,   counts["easy_solved"])
        stats.medium_solved = max(stats.medium_solved, counts["medium_solved"])
        stats.hard_solved   = max(stats.hard_solved,   counts["hard_solved"])


# ---------------------------------------------------------------------------
# Recency signal
# ---------------------------------------------------------------------------


def compute_recency_by_topic(recent_submissions: list[dict]) -> dict[str, int]:
    """Return {topic_slug: days_since_last_solved} from recent submissions.

    Uses PROBLEM_TOPICS from curated.py as the single source of truth for which
    topic each problem belongs to.  Non-curated problems are skipped — their
    topics won't get a recency credit, so the recency penalty stays at max.
    """
    now = time.time()
    latest_ts: dict[str, float] = {}

    for sub in recent_submissions:
        slug = sub.get("titleSlug", "")
        ts = float(sub.get("timestamp", 0))
        topic = PROBLEM_TOPICS.get(slug)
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
    goal: str = "balanced",
) -> list[WeaknessTopic]:
    """Return topics ranked by weakness score (highest = most in need of work).

    Scoring formula per topic:
        weakness = effective_weight × (1 − normalized_skill) × recency_penalty

    Where:
      effective_weight  = base_weight × goal_multiplier (1.0 if no goal boost)
      normalized_skill  = min(1, topic_skill / expected_skill)
      expected_skill    = global_skill × (base_weight / total_weight)
                          ← proportional baseline: DP expects more than bit-manip
      recency_penalty   = 1.0 + 0.3 × (1 − exp(−days_since / 14))
                          ← smooth decay: 1.0 at 0 days → 1.3 at infinity
    """
    recency = compute_recency_by_topic(recent_submissions)
    global_skill = max(profile.global_skill, 1.0)
    goal_mults = GOAL_MULTIPLIERS.get(goal, {})

    results: list[WeaknessTopic] = []

    for slug, base_weight in TOPIC_WEIGHTS.items():
        stats = profile.topic_stats.get(slug, TopicStats(slug=slug))
        skill = stats.skill_score

        # Proportional expected baseline — a high-weight topic is expected to
        # have more progress than a low-weight one, reflecting interview reality.
        expected = global_skill * (base_weight / _TOTAL_WEIGHT)
        normalized_skill = min(1.0, skill / max(expected, 1.0))

        # Continuous recency decay — smoother than the old binary 14-day cliff.
        days_away = recency.get(slug, 999)
        recency_penalty = 1.0 + 0.3 * (1.0 - math.exp(-days_away / 14.0))

        importance_factor = _TOPIC_IMPORTANCE_FACTORS.get(slug, 1.0)
        effective_weight = base_weight * goal_mults.get(slug, 1.0) * importance_factor
        weakness_score = effective_weight * (1.0 - normalized_skill) * recency_penalty

        # Difficulty recommendation
        # Use total_solved (not easy_solved) as the "untouched" check — some topics
        # (e.g. dynamic-programming) only appear in the Advanced tier of LeetCode's
        # tagProblemCounts, so easy_solved is always 0 even for experienced users.
        if stats.total_solved == 0:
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
