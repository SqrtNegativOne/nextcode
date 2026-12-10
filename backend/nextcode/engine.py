"""Swappable recommendation engine for NextCode (M7 Architecture).

Implements the empirically validated skill, memory, and selection stack in a
single self-contained module:

  1. Asymmetric Episode Reconstructor + Typo Forgiveness:
     - Ignores Compile Error submissions (skips degenerate CE-only episodes).
     - Splits historical submissions on >=12h after an AC (merges refactors) or
       >=24h without an AC (merges overnight struggles).
     - Binary Pass/Fail outcomes for historical submissions; 4-grade monotonic
       UI reviews (Again=0.0, Hard=0.65, Good=1.0, Easy=1.0 @ beta+100).
     - Tiny 3PL editorial guard (eta=0.03) on clean historical 1-shot ACs and
       elevated burst-copy guard (eta=0.65) on <4m back-to-back >=1500 1-shot ACs.

  2. 3-Tier Specificity Q-Matrix (`compute_pattern_weights`):
     - Tier 1 (Algorithmic Patterns): 1.0
     - Tier 2 (Supporting: hash-table, math): 0.35 if Tier 1 present else 1.0
     - Tier 3 (Generic Containers: array, string): 0.05 if Tier 1/2 present else 1.0
     - Normalized so sum_k q_{p,k} = 1.0.

  3. M7 Hierarchical Glicko-1 Skill Model:
     - Global skill (theta0=1450, phi0 in [50, 200]) + per-pattern residuals
       (delta[k]=0, phi_tag[k] in [35, 150]) with inactivity RD growth c=15.
     - Exact Sherman-Morrison rank-1 Gaussian update + identifiability re-centering.
     - peakElo == effectiveElo == round(theta0 + delta[k]) (strictly monotonic;
       no synthetic rust subtraction).

  4. Stock Pass/Fail `py-fsrs` + Guardrails:
     - Stretch-Fail Guard: failing a >+200 Elo stretch updates Glicko only.
     - Pass-Only Prerequisite Compression: clean passes gently refresh overdue
       encompassed prerequisites (R < 0.90); failures never cascade downward.

  5. Company Backoff Smoothing, Anti-Flooding Repeat Pool & Two-Stage Selection:
     - Backoff-smoothed company frequencies + company-weighted pattern demand W_k.
     - Anti-rote cooldowns (1d/4d/14d), mastery dominance retirement (>250 Elo),
       and reachability guard for far-above-skill attempts.
     - Deterministic Stage-1 pattern priority (overdue urgency + weighted gap +
       0.25*phi UCB + interleaving penalty) + Stage-2 clamped ZPD problem ranking.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import fsrs

from .curated import BLIND_75, GRIND_75, NEETCODE_150, PROBLEM_TOPICS
from .db import NextCodeDB

# ---------------------------------------------------------------------------
# Constants & Canonical Patterns
# ---------------------------------------------------------------------------

# Asymmetric episode boundary thresholds (seconds)
AC_SPLIT_GAP_SECONDS = 12 * 3600      # >=12h after an AC starts a new episode
NO_AC_SPLIT_GAP_SECONDS = 24 * 3600   # >=24h without an AC starts a new episode

# Ignored submission verdicts (typo forgiveness)
_IGNORED_SUBMISSION_STATUSES: frozenset[str] = frozenset({
    "compile error",
    "compilation error",
    "compile_error",
    "compilation_error",
    "testing",
    "skipped",
    "internal error",
})

# Hierarchical Glicko-1 (M7) parameters
GLICKO_Q = math.log(10.0) / 400.0
INIT_THETA0 = 1450.0
THETA0_MIN = 600.0
THETA0_MAX = 3200.0
PHI0_INIT = 200.0
PHI0_MIN = 50.0
PHI0_MAX = 200.0

DELTA_MIN = -500.0
DELTA_MAX = 500.0
PHI_TAG_INIT = 150.0
PHI_TAG_MIN = 35.0
PHI_TAG_MAX = 150.0

C_INACTIVITY = 15.0  # Elo / sqrt(day)
PROBLEM_RD_ZEROTRAC = 50.0
PROBLEM_RD_CALIBRATED = 120.0

# 3PL editorial & burst-copy guards
ETA_HISTORICAL_CLEAN = 0.03
ETA_BURST_COPY = 0.65
BURST_COPY_GAP_SECONDS = 240.0  # < 4 minutes
BURST_COPY_MIN_ELO = 1500.0

# FSRS & anti-flooding constants
FAIL_RETENTION_CEILING = 0.65
TARGET_RETENTION = 0.88
PREREQ_COMPRESS_RETENTION = 0.90
STRETCH_FAIL_GUARD_ELO = 200.0
MASTERY_RETIRE_MARGIN_ELO = 250.0
MASTERY_RETIRE_COMPANY_EXEMPT = 0.40
REACHABILITY_GUARD_ELO = 250.0
OVERDUE_REVIEW_OFFSET_ELO = 120.0
SIGMA_ZPD = 175.0

# Anti-rote cooldowns (days)
COOLDOWN_PINNED_OR_FAIL_DAYS = 1.0
COOLDOWN_HARD_DAYS = 4.0
COOLDOWN_PASS_DAYS = 14.0

# Stage-1 interleaving penalties & exploration
INTERLEAVE_PENALTY_LAST1 = 0.55
INTERLEAVE_PENALTY_LAST2 = 0.80
UCB_PHI_COEFF = 0.25

WINDOW_RANK: dict[str, int] = {
    "30d": 1,
    "3m": 2,
    "6m": 3,
    "all": 4,
}

# (slug, display_name, default_weight)
PATTERN_DEFINITIONS: tuple[tuple[str, str, float], ...] = (
    ("dynamic-programming", "Dynamic Programming", 1.35),
    ("shortest-path", "Shortest Path", 1.20),
    ("graph", "Graph BFS / DFS", 1.25),
    ("tree", "Trees & BST", 1.20),
    ("binary-search", "Binary Search", 1.20),
    ("backtracking", "Backtracking", 1.10),
    ("monotonic-stack", "Monotonic Stack", 1.15),
    ("sliding-window", "Sliding Window", 1.15),
    ("heap-priority-queue", "Heap / Priority Queue", 1.15),
    ("union-find", "Union-Find / DSU", 1.05),
    ("trie", "Trie", 0.95),
    ("two-pointers", "Two Pointers", 1.05),
    ("stack", "Stack / Queue", 1.00),
    ("greedy", "Greedy / Intervals", 1.05),
    ("linked-list", "Linked List", 0.95),
    ("array", "Array / Prefix", 0.90),
    ("hash-table", "Hash Map / Design", 0.90),
    ("string", "String", 0.85),
    ("bit-manipulation", "Bit Manipulation", 0.70),
    ("math", "Math", 0.65),
)

PATTERN_NAMES: dict[str, str] = {slug: name for slug, name, _ in PATTERN_DEFINITIONS}
PATTERN_BASE_WEIGHTS: dict[str, float] = {slug: w for slug, _, w in PATTERN_DEFINITIONS}

# 3-Tier Specificity Q-Matrix sets
TIER1_PATTERNS: frozenset[str] = frozenset({
    "dynamic-programming",
    "shortest-path",
    "graph",
    "tree",
    "binary-search",
    "backtracking",
    "monotonic-stack",
    "sliding-window",
    "heap-priority-queue",
    "union-find",
    "trie",
    "two-pointers",
    "stack",
    "greedy",
    "linked-list",
    "bit-manipulation",
})
TIER2_PATTERNS: frozenset[str] = frozenset({"hash-table", "math"})
TIER3_PATTERNS: frozenset[str] = frozenset({"array", "string"})

# Primary-pattern tie-breaking order: more specific algorithmic patterns take precedence
# over generic container tags like "array" or "string".
PRIMARY_SPECIFICITY_ORDER: tuple[str, ...] = (
    "trie",
    "union-find",
    "shortest-path",
    "monotonic-stack",
    "sliding-window",
    "backtracking",
    "dynamic-programming",
    "binary-search",
    "heap-priority-queue",
    "tree",
    "graph",
    "linked-list",
    "two-pointers",
    "greedy",
    "stack",
    "bit-manipulation",
    "hash-table",
    "math",
    "string",
    "array",
)
_SPECIFICITY_RANK: dict[str, int] = {
    slug: idx for idx, slug in enumerate(PRIMARY_SPECIFICITY_ORDER)
}

# Small, clean prerequisite/encompassing graph (~16 obvious transfer edges)
ENCOMPASSES: dict[str, list[tuple[str, float]]] = {
    "dynamic-programming": [("array", 0.35), ("greedy", 0.25)],
    "shortest-path": [("graph", 0.55), ("heap-priority-queue", 0.50)],
    "graph": [("hash-table", 0.25)],
    "union-find": [("graph", 0.40)],
    "tree": [("backtracking", 0.25)],
    "trie": [("tree", 0.35), ("string", 0.25)],
    "binary-search": [("array", 0.25)],
    "monotonic-stack": [("stack", 0.50), ("array", 0.30)],
    "sliding-window": [("two-pointers", 0.45), ("hash-table", 0.35)],
    "heap-priority-queue": [("greedy", 0.30)],
    "backtracking": [("hash-table", 0.20)],
    "greedy": [("two-pointers", 0.25)],
    "two-pointers": [("array", 0.30)],
    "linked-list": [("two-pointers", 0.25)],
    "stack": [("array", 0.20)],
    "array": [("hash-table", 0.25)],
}

# LeetCode raw topic tag slug -> canonical pattern slug
_TAG_TO_PATTERN: dict[str, str] = {
    "dynamic-programming": "dynamic-programming",
    "dynamic programming": "dynamic-programming",
    "memoization": "dynamic-programming",
    "divide-and-conquer": "dynamic-programming",
    "shortest-path": "shortest-path",
    "minimum-spanning-tree": "shortest-path",
    "graph": "graph",
    "graphs": "graph",
    "breadth-first-search": "graph",
    "depth-first-search": "graph",
    "topological-sort": "graph",
    "strongly-connected-component": "graph",
    "eulerian-circuit": "graph",
    "biconnected-component": "graph",
    "tree": "tree",
    "trees": "tree",
    "binary-tree": "tree",
    "binary-search-tree": "tree",
    "segment-tree": "tree",
    "binary-indexed-tree": "tree",
    "ordered-set": "tree",
    "binary-search": "binary-search",
    "backtracking": "backtracking",
    "recursion": "backtracking",
    "monotonic-stack": "monotonic-stack",
    "monotonic-queue": "monotonic-stack",
    "sliding-window": "sliding-window",
    "heap-priority-queue": "heap-priority-queue",
    "priority-queue": "heap-priority-queue",
    "heap": "heap-priority-queue",
    "union-find": "union-find",
    "trie": "trie",
    "two-pointers": "two-pointers",
    "stack": "stack",
    "queue": "stack",
    "greedy": "greedy",
    "line-sweep": "greedy",
    "linked-list": "linked-list",
    "doubly-linked-list": "linked-list",
    "array": "array",
    "matrix": "array",
    "prefix-sum": "array",
    "sorting": "array",
    "counting": "array",
    "simulation": "array",
    "hash-table": "hash-table",
    "hash-map": "hash-table",
    "hashing": "hash-table",
    "hash-function": "hash-table",
    "design": "hash-table",
    "string": "string",
    "string-matching": "string",
    "rolling-hash": "string",
    "bit-manipulation": "bit-manipulation",
    "bitmask": "bit-manipulation",
    "math": "math",
    "geometry": "math",
    "number-theory": "math",
    "combinatorics": "math",
    "probability-and-statistics": "math",
    "game-theory": "math",
}

TRAP_TAGS: frozenset[str] = frozenset({
    "game-theory",
    "brainteaser",
    "number-theory",
    "combinatorics",
    "interactive",
    "randomized",
    "rejection-sampling",
    "reservoir-sampling",
    "probability-and-statistics",
})

_DIFF_CALIBRATION: dict[str, tuple[float, float, float, float]] = {
    # difficulty: (baseline_elo, mid_ac_rate, min_elo, max_elo)
    "Easy": (1280.0, 0.60, 1100.0, 1500.0),
    "Medium": (1640.0, 0.48, 1350.0, 2050.0),
    "Hard": (2120.0, 0.38, 1800.0, 2700.0),
}

# Manual UI review grade -> (target y, beta_offset)
# Strictly monotonic: Good and Easy both use y=1.0 so solving an Easy problem
# cleanly can NEVER lower skill rating.
_REVIEW_GRADE_TARGETS: dict[fsrs.Rating, tuple[float, float]] = {
    fsrs.Rating.Again: (0.0, 0.0),
    fsrs.Rating.Hard: (0.65, 0.0),
    fsrs.Rating.Good: (1.0, 0.0),
    fsrs.Rating.Easy: (1.0, 100.0),
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def _sigmoid(z: float) -> float:
    if z >= 35.0:
        return 1.0
    if z <= -35.0:
        return 0.0
    return 1.0 / (1.0 + math.exp(-z))


def _glicko_g(phi: float) -> float:
    return 1.0 / math.sqrt(1.0 + 3.0 * (GLICKO_Q * GLICKO_Q) * (phi * phi) / (math.pi * math.pi))


def _iso_utc(ts: float | None) -> str | None:
    if ts is None:
        return None
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat().replace("+00:00", "Z")


def _normalize_difficulty(raw: Any) -> str:
    s = str(raw or "").strip().lower()
    if s == "easy":
        return "Easy"
    if s == "hard":
        return "Hard"
    return "Medium"


def _normalize_ac_rate(raw: Any) -> float:
    if raw is None:
        return 0.5
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return 0.5
    if val > 1.0:
        val /= 100.0
    return _clamp(val, 0.0, 1.0)


def _bayesian_likes_ratio(likes: Any, dislikes: Any) -> float:
    try:
        lk = int(likes) if likes is not None else None
        dl = int(dislikes) if dislikes is not None else None
    except (TypeError, ValueError):
        return 0.85
    if lk is None or dl is None or (lk == 0 and dl == 0):
        return 0.85
    # Beta(15, 5) prior => 0.75 neutral prior that converges to exact likes/(likes+dislikes)
    return _clamp((lk + 15.0) / (lk + dl + 20.0), 0.0, 1.0)


def _parse_frontend_id(raw: Any) -> int:
    if raw is None:
        return 0
    try:
        return int(str(raw).strip())
    except ValueError:
        return 0


def _curated_short_lists(slug: str) -> list[str]:
    out: list[str] = []
    if slug in BLIND_75:
        out.append("B75")
    if slug in NEETCODE_150:
        out.append("NC150")
    if slug in GRIND_75:
        out.append("G75")
    return out


def compute_pattern_weights(
    slug: str,
    raw_tags: list[str] | None,
) -> tuple[str, dict[str, float]]:
    """Compute 3-tier specificity Q-matrix weights for a problem.

    Tier 1 (Algorithmic Patterns): 1.0
    Tier 2 (Supporting: hash-table, math): 0.35 if any Tier 1 exists else 1.0
    Tier 3 (Generic Containers: array, string): 0.05 if any Tier 1 or Tier 2 exists else 1.0

    Returns `(primary_pattern, normalized_weights)` where `sum(weights.values()) == 1.0`
    and `primary_pattern = argmax_k q_{p,k}` (ties broken by `_SPECIFICITY_RANK`).
    """
    mapped: list[str] = []
    seen: set[str] = set()
    for tag in raw_tags or []:
        canon = _TAG_TO_PATTERN.get(str(tag).strip().lower())
        if canon and canon in PATTERN_NAMES and canon not in seen:
            seen.add(canon)
            mapped.append(canon)

    if not mapped:
        fallback = PROBLEM_TOPICS.get(slug)
        if fallback and fallback in PATTERN_NAMES:
            mapped.append(fallback)
        else:
            mapped.append("array")

    has_tier1 = any(p in TIER1_PATTERNS for p in mapped)
    has_tier2 = any(p in TIER2_PATTERNS for p in mapped)

    raw_weights: dict[str, float] = {}
    for p in mapped:
        if p in TIER1_PATTERNS:
            raw_weights[p] = 1.0
        elif p in TIER2_PATTERNS:
            raw_weights[p] = 0.35 if has_tier1 else 1.0
        else:
            # Tier 3 generic containers (array, string)
            raw_weights[p] = 0.05 if (has_tier1 or has_tier2) else 1.0

    total = sum(raw_weights.values())
    if total <= 0.0:
        uniform = 1.0 / len(mapped)
        norm_weights = {p: uniform for p in mapped}
    else:
        norm_weights = {p: w / total for p, w in raw_weights.items()}

    ordered = sorted(
        norm_weights.keys(),
        key=lambda p: (-norm_weights[p], _SPECIFICITY_RANK.get(p, 999)),
    )
    ordered_weights = {p: norm_weights[p] for p in ordered}
    return ordered[0], ordered_weights


def map_problem_patterns(slug: str, raw_tags: list[str] | None) -> tuple[str, list[str]]:
    """Map LeetCode topic tags to (primary_pattern, ordered_canonical_patterns)."""
    primary, weights = compute_pattern_weights(slug, raw_tags)
    return primary, list(weights.keys())


def calibrate_problem_elo(
    problem: dict[str, Any],
    zerotrac_map: dict[str, float],
) -> tuple[int, str]:
    """Return (elo, 'zerotrac' | 'calibrated') for a problem."""
    slug = str(problem.get("slug") or "")
    if slug in zerotrac_map:
        return int(round(zerotrac_map[slug])), "zerotrac"

    diff = _normalize_difficulty(problem.get("difficulty"))
    base, mid_ac, lo, hi = _DIFF_CALIBRATION.get(diff, _DIFF_CALIBRATION["Medium"])
    ac_rate = _normalize_ac_rate(problem.get("ac_rate"))

    # Lower acceptance rate -> slightly harder; higher acceptance rate -> slightly easier
    ac_adj = (mid_ac - ac_rate) * 320.0

    # Gentle submission volume adjustment (very obscure problems skew slightly harder)
    total_submitted = problem.get("total_submitted")
    vol_adj = 0.0
    if total_submitted is not None:
        try:
            sub_val = int(total_submitted)
            if sub_val > 0:
                vol_adj = (5.0 - math.log10(max(100, sub_val))) * 35.0
        except (TypeError, ValueError):
            vol_adj = 0.0

    elo = int(round(_clamp(base + ac_adj + vol_adj, lo, hi)))
    return elo, "calibrated"


def _compute_smoothed_company_freqs(
    raw_companies: list[dict[str, Any]],
    selected_window: str,
) -> list[dict[str, Any]]:
    """Compute backoff-smoothed company frequencies for a problem.

    Backoff formula per company:
      30d: 0.75 * f_30d + 0.20 * f_3m + 0.05 * f_6m
      3m:  0.80 * f_3m  + 0.20 * f_6m
      6m:  0.85 * f_6m  + 0.15 * f_all
      all: f_all
    """
    by_company: dict[str, dict[str, float]] = {}
    for row in raw_companies:
        c_name = str(row.get("name") or "")
        c_win = str(row.get("window") or "all")
        if not c_name:
            continue
        freq = _clamp(float(row.get("freq") or 0.0), 0.0, 1.0)
        wins = by_company.setdefault(c_name, {})
        if c_win not in wins or freq > wins[c_win]:
            wins[c_win] = freq

    win_limit = WINDOW_RANK.get(selected_window, WINDOW_RANK["3m"])
    out: list[dict[str, Any]] = []
    for c_name, wins in by_company.items():
        # Monotonic subset fallback when a wider window wasn't stored in DB
        f_30d = wins.get("30d", 0.0)
        f_3m = wins["3m"] if "3m" in wins else f_30d
        f_6m = wins["6m"] if "6m" in wins else f_3m
        f_all = wins["all"] if "all" in wins else f_6m

        if selected_window == "30d":
            smoothed = 0.75 * f_30d + 0.20 * f_3m + 0.05 * f_6m
        elif selected_window == "3m":
            smoothed = 0.80 * f_3m + 0.20 * f_6m
        elif selected_window == "6m":
            smoothed = 0.85 * f_6m + 0.15 * f_all
        else:
            smoothed = f_all

        # Pick representative window label for UI badge
        present_wins = sorted(wins.keys(), key=lambda w: WINDOW_RANK.get(w, 99))
        eligible_wins = [w for w in present_wins if WINDOW_RANK.get(w, 99) <= win_limit]
        rep_win = eligible_wins[0] if eligible_wins else (present_wins[0] if present_wins else selected_window)
        if rep_win not in WINDOW_RANK:
            rep_win = selected_window if selected_window in WINDOW_RANK else "all"

        if smoothed > 0.0:
            out.append({
                "name": c_name,
                "freq": _clamp(smoothed, 0.0, 1.0),
                "window": rep_win,
            })

    out.sort(key=lambda x: (-x["freq"], x["name"]))
    return out


# ---------------------------------------------------------------------------
# Internal Replay State (M7 Hierarchical Glicko-1 + Stock Pass/Fail FSRS)
# ---------------------------------------------------------------------------


@dataclass
class _HierarchicalGlickoState:
    """M7 Hierarchical Glicko-1 skill model (theta0 + per-pattern delta[k])."""

    theta0: float = INIT_THETA0
    phi0: float = PHI0_INIT
    last_global_ts: float | None = None
    delta: dict[str, float] = field(default_factory=dict)
    phi_tag: dict[str, float] = field(default_factory=dict)
    last_tag_ts: dict[str, float] = field(default_factory=dict)

    def inflated_global_phi(self, ts: float) -> float:
        if self.last_global_ts is None:
            return self.phi0
        dt_days = max(0.0, (ts - self.last_global_ts) / 86400.0)
        return min(PHI0_MAX, math.sqrt(self.phi0 * self.phi0 + C_INACTIVITY * C_INACTIVITY * dt_days))

    def inflated_tag_phi(self, pattern: str, ts: float) -> float:
        ph = self.phi_tag.get(pattern, PHI_TAG_INIT)
        lts = self.last_tag_ts.get(pattern)
        if lts is not None:
            dt_days = max(0.0, (ts - lts) / 86400.0)
            ph = min(PHI_TAG_MAX, math.sqrt(ph * ph + C_INACTIVITY * C_INACTIVITY * dt_days))
        return ph

    def pattern_elo(self, pattern: str) -> float:
        return self.theta0 + self.delta.get(pattern, 0.0)

    def pattern_phi(self, pattern: str, ts: float) -> float:
        """Combined posterior uncertainty (RD) for pattern skill theta0 + delta[k]."""
        return math.hypot(self.inflated_global_phi(ts), self.inflated_tag_phi(pattern, ts))

    def update(
        self,
        *,
        beta_eff: float,
        problem_rd: float,
        pattern_weights: dict[str, float],
        ts: float,
        y: float,
        eta: float,
    ) -> float:
        """Apply exact Sherman-Morrison rank-1 Gaussian update with 3PL editorial guard.

        Returns pre-update `theta_eff` for downstream guardrails (e.g. stretch-fail check).
        """
        phi0_eff = self.inflated_global_phi(ts)
        v0 = phi0_eff * phi0_eff

        theta_eff = self.theta0
        v_skill = v0
        v_tags: list[tuple[str, float, float]] = []
        for pat, w in pattern_weights.items():
            d_k = self.delta.get(pat, 0.0)
            ph_k = self.inflated_tag_phi(pat, ts)
            vk = ph_k * ph_k
            theta_eff += w * d_k
            v_skill += (w * w) * vk
            v_tags.append((pat, w, vk))

        g_p = _glicko_g(problem_rd)
        e = _sigmoid(GLICKO_Q * g_p * (theta_eff - beta_eff))

        if eta > 0.0:
            p_obs = eta + (1.0 - eta) * e
            score = GLICKO_Q * g_p * (e / p_obs) * (y - p_obs)
            tau_obs = (GLICKO_Q * GLICKO_Q) * (g_p * g_p) * ((1.0 - eta) * e * e * (1.0 - e) / p_obs)
        else:
            score = GLICKO_Q * g_p * (y - e)
            tau_obs = (GLICKO_Q * GLICKO_Q) * (g_p * g_p) * e * (1.0 - e)

        denom = 1.0 + tau_obs * v_skill

        self.theta0 += (v0 / denom) * score
        v0_new = max(1.0, v0 * (1.0 - (tau_obs * v0) / denom))
        self.phi0 = _clamp(math.sqrt(v0_new), PHI0_MIN, PHI0_MAX)
        self.last_global_ts = ts

        for pat, w, vk in v_tags:
            d_new = self.delta.get(pat, 0.0) + ((w * vk) / denom) * score
            self.delta[pat] = _clamp(d_new, DELTA_MIN, DELTA_MAX)
            vk_new = max(1.0, vk * (1.0 - (tau_obs * (w * w) * vk) / denom))
            self.phi_tag[pat] = _clamp(math.sqrt(vk_new), PHI_TAG_MIN, PHI_TAG_MAX)
            self.last_tag_ts[pat] = ts

        # Identifiability re-centering when >= 3 patterns observed
        n_seen = len(self.delta)
        if n_seen >= 3:
            prec_sum = 0.0
            weighted_sum = 0.0
            for pat, d_val in self.delta.items():
                ph_k = self.phi_tag.get(pat, PHI_TAG_INIT)
                prec = 1.0 / (ph_k * ph_k)
                prec_sum += prec
                weighted_sum += prec * d_val
            if prec_sum > 0.0:
                mean_delta = (weighted_sum / prec_sum) * (n_seen / (n_seen + 3.0))
                self.theta0 += mean_delta
                for pat in self.delta:
                    self.delta[pat] = _clamp(self.delta[pat] - mean_delta, DELTA_MIN, DELTA_MAX)

        self.theta0 = _clamp(self.theta0, THETA0_MIN, THETA0_MAX)
        return theta_eff


@dataclass
class _PatternMemoryState:
    slug: str
    card: fsrs.Card | None = None
    fail_retention_cap: float | None = None
    last_event_dt: datetime | None = None
    last_solved_ts: float | None = None
    solved_slugs: set[str] = field(default_factory=set)

    def current_retention(self, scheduler: fsrs.Scheduler, at_dt: datetime) -> float:
        if self.card is None:
            return 0.0
        r_fsrs = float(scheduler.get_card_retrievability(self.card, current_datetime=at_dt))
        if self.fail_retention_cap is not None:
            r_fsrs = min(r_fsrs, self.fail_retention_cap)
        return _clamp(r_fsrs, 0.0, 1.0)

    def stability_days(self) -> float:
        if self.card is None or self.card.stability is None:
            return 0.0
        return round(float(self.card.stability), 1)


@dataclass
class _ProblemHistoryState:
    solve_count: int = 0
    last_pass_ts: float | None = None
    last_event_ts: float | None = None
    last_rating: fsrs.Rating | None = None
    last_outcome: str | None = None  # "pass" | "fail"
    attempted: bool = False


@dataclass
class _ReplayEvent:
    timestamp: float
    slug: str
    rating: fsrs.Rating
    source: str  # "submission" | "progress" | "review"
    wa_count: int = 0


# ---------------------------------------------------------------------------
# Core Engine
# ---------------------------------------------------------------------------


class RecommendationEngine:
    """Stateless-per-call engine that reads SQLite state and computes patterns & queue."""

    def __init__(self, db: NextCodeDB) -> None:
        self.db = db

    def _build_events(
        self,
        username: str,
        now_ts: float,
    ) -> tuple[list[_ReplayEvent], dict[str, _ProblemHistoryState]]:
        """Reconstruct asymmetric submission episodes, user_progress, and UI reviews.

        - Ignores Compile Error / skipped verdicts when counting WAs and skips
          degenerate episodes that only contain ignored verdicts.
        - Splits submissions per slug when:
            * current episode already has an AC and gap >= 12h (merges refactors), OR
            * current episode has no AC yet and gap >= 24h (merges overnight struggles).
        - Historical episodes map cleanly to binary Pass (`Good`) / Fail (`Again`).
        - Manual UI reviews preserve grades 1..4 chronologically.
        """
        submissions = self.db.get_submissions(username)
        progress_rows = self.db.get_user_progress(username)
        reviews = self.db.get_reviews(username)

        events: list[_ReplayEvent] = []
        prob_state: dict[str, _ProblemHistoryState] = {}

        # 1. Group submissions per slug into asymmetric episodes
        subs_by_slug: dict[str, list[dict[str, Any]]] = {}
        for sub in submissions:
            slug = str(sub.get("title_slug") or "")
            if slug:
                subs_by_slug.setdefault(slug, []).append(sub)

        slugs_with_ac_sub: set[str] = set()
        for slug, slug_subs in subs_by_slug.items():
            slug_subs.sort(key=lambda s: (int(s.get("timestamp") or 0), str(s.get("id") or "")))

            chunks: list[list[dict[str, Any]]] = []
            cur_chunk: list[dict[str, Any]] = []
            cur_has_ac = False
            last_ts = -1

            for sub in slug_subs:
                ts = int(sub.get("timestamp") or 0)
                if ts <= 0:
                    continue
                is_ac = bool(sub.get("is_accepted"))
                if cur_chunk:
                    gap = ts - last_ts
                    threshold = AC_SPLIT_GAP_SECONDS if cur_has_ac else NO_AC_SPLIT_GAP_SECONDS
                    if gap >= threshold:
                        chunks.append(cur_chunk)
                        cur_chunk = []
                        cur_has_ac = False
                cur_chunk.append(sub)
                if is_ac:
                    cur_has_ac = True
                last_ts = ts

            if cur_chunk:
                chunks.append(cur_chunk)

            for chunk in chunks:
                is_ac = False
                wa_count = 0
                meaningful_last_ts = 0

                for sub in chunk:
                    ts = int(sub.get("timestamp") or 0)
                    sub_ac = bool(sub.get("is_accepted"))
                    status_norm = str(sub.get("status_display") or "").strip().lower()

                    if sub_ac or status_norm == "accepted":
                        meaningful_last_ts = max(meaningful_last_ts, ts)
                        is_ac = True
                    elif status_norm in _IGNORED_SUBMISSION_STATUSES:
                        continue
                    else:
                        meaningful_last_ts = max(meaningful_last_ts, ts)
                        if not is_ac:
                            wa_count += 1

                # Skip degenerate episodes that ONLY had Compile Error / ignored verdicts
                if not is_ac and wa_count == 0:
                    continue

                if meaningful_last_ts <= 0:
                    meaningful_last_ts = int(chunk[-1].get("timestamp") or 0)

                rating = fsrs.Rating.Good if is_ac else fsrs.Rating.Again
                events.append(
                    _ReplayEvent(
                        timestamp=float(meaningful_last_ts),
                        slug=slug,
                        rating=rating,
                        source="submission",
                        wa_count=wa_count,
                    )
                )
                if is_ac:
                    slugs_with_ac_sub.add(slug)

        # 2. Include older solved/attempted problems present only in user_progress
        fallback_ts = now_ts - 60.0 * 86400.0
        for row in progress_rows:
            slug = str(row.get("title_slug") or "")
            status = str(row.get("status") or "")
            if not slug:
                continue
            if status == "AC" and slug not in slugs_with_ac_sub:
                ts = float(row.get("last_submitted_at") or fallback_ts)
                events.append(
                    _ReplayEvent(
                        timestamp=ts,
                        slug=slug,
                        rating=fsrs.Rating.Good,
                        source="progress",
                        wa_count=0,
                    )
                )
            elif status == "ATTEMPTED":
                st = prob_state.setdefault(slug, _ProblemHistoryState())
                st.attempted = True

        # 3. Merge manual UI reviews (grades 1..4 map directly to fsrs.Rating)
        for rev in reviews:
            slug = str(rev.get("slug") or "")
            if not slug:
                continue
            grade = int(_clamp(int(rev.get("grade") or 3), 1, 4))
            ts = float(rev.get("reviewed_at") or now_ts)
            events.append(
                _ReplayEvent(
                    timestamp=ts,
                    slug=slug,
                    rating=fsrs.Rating(grade),
                    source="review",
                    wa_count=0,
                )
            )

        events.sort(key=lambda e: (e.timestamp, 0 if e.source != "review" else 1, e.slug))

        # Populate per-problem summary state in chronological order
        for ev in events:
            st = prob_state.setdefault(ev.slug, _ProblemHistoryState())
            st.attempted = True
            st.last_event_ts = ev.timestamp
            st.last_rating = ev.rating
            if ev.rating == fsrs.Rating.Again:
                st.last_outcome = "fail"
            else:
                st.last_outcome = "pass"
                st.solve_count += 1
                st.last_pass_ts = ev.timestamp

        return events, prob_state

    def _replay_history(
        self,
        username: str,
        problems_by_slug: dict[str, dict[str, Any]],
        zerotrac_map: dict[str, float],
        fire_transfer: float,
        now_ts: float,
    ) -> tuple[
        fsrs.Scheduler,
        _HierarchicalGlickoState,
        dict[str, _PatternMemoryState],
        dict[str, _ProblemHistoryState],
        list[str],
    ]:
        """Replay chronological events through M7 Hierarchical Glicko-1 + stock FSRS."""
        scheduler = fsrs.Scheduler(enable_fuzzing=False)
        glicko = _HierarchicalGlickoState()
        mem_states: dict[str, _PatternMemoryState] = {
            slug: _PatternMemoryState(slug=slug) for slug, _, _ in PATTERN_DEFINITIONS
        }
        events, prob_state = self._build_events(username, now_ts)

        fire_lambda = _clamp(float(fire_transfer), 0.0, 1.0)
        last_clean_high_ac_ts: float | None = None
        recent_primary_patterns: list[str] = []

        for ev in events:
            prob = problems_by_slug.get(ev.slug)
            if prob is not None:
                primary_pat, q_weights = compute_pattern_weights(ev.slug, prob.get("topic_tags"))
                prob_elo, elo_source = calibrate_problem_elo(prob, zerotrac_map)
            else:
                primary_pat, q_weights = compute_pattern_weights(ev.slug, [])
                if ev.slug in zerotrac_map:
                    prob_elo, elo_source = int(round(zerotrac_map[ev.slug])), "zerotrac"
                else:
                    prob_elo, elo_source = 1550, "calibrated"

            pstate = mem_states.get(primary_pat)
            if pstate is None:
                continue

            problem_rd = (
                PROBLEM_RD_ZEROTRAC if elo_source == "zerotrac" else PROBLEM_RD_CALIBRATED
            )

            # Determine Glicko outcome target y, effective difficulty beta_eff, and 3PL eta
            burst_suspect = False
            if ev.source == "review":
                y, beta_offset = _REVIEW_GRADE_TARGETS[ev.rating]
                beta_eff = float(prob_elo) + beta_offset
                eta = 0.0
            elif ev.source == "submission":
                beta_eff = float(prob_elo)
                if ev.rating == fsrs.Rating.Again:
                    y = 0.0
                    eta = 0.0
                else:
                    y = 1.0
                    if ev.wa_count == 0:
                        if (
                            prob_elo >= BURST_COPY_MIN_ELO
                            and last_clean_high_ac_ts is not None
                            and (ev.timestamp - last_clean_high_ac_ts) < BURST_COPY_GAP_SECONDS
                        ):
                            eta = ETA_BURST_COPY
                            burst_suspect = True
                        else:
                            eta = ETA_HISTORICAL_CLEAN
                        if prob_elo >= BURST_COPY_MIN_ELO:
                            last_clean_high_ac_ts = ev.timestamp
                    else:
                        eta = 0.0
            else:
                # Historical solved entry from user_progress
                beta_eff = float(prob_elo)
                y = 1.0 if ev.rating != fsrs.Rating.Again else 0.0
                eta = ETA_HISTORICAL_CLEAN if y > 0.0 else 0.0

            # 1. Always update M7 Hierarchical Glicko-1 skill model
            theta_eff_before = glicko.update(
                beta_eff=beta_eff,
                problem_rd=problem_rd,
                pattern_weights=q_weights,
                ts=ev.timestamp,
                y=y,
                eta=eta,
            )

            # Track recent episodes for interleaving penalty (ignore bulk fallback progress rows)
            if ev.source in ("submission", "review"):
                recent_primary_patterns.append(primary_pat)

            ev_dt = datetime.fromtimestamp(ev.timestamp, tz=timezone.utc)
            if pstate.last_event_dt is not None and ev_dt <= pstate.last_event_dt:
                ev_dt = pstate.last_event_dt + timedelta(seconds=1)

            # 2. Stock Pass/Fail FSRS + Guardrails
            if ev.rating == fsrs.Rating.Again:
                # Stretch-Fail Guard: failing a >+200 Elo stretch updates Glicko only (no FSRS lapse)
                if float(prob_elo) > theta_eff_before + STRETCH_FAIL_GUARD_ELO:
                    continue

                r_before = pstate.current_retention(scheduler, ev_dt)
                if pstate.card is None:
                    pstate.card = fsrs.Card()
                pstate.card, _ = scheduler.review_card(
                    pstate.card, fsrs.Rating.Again, review_datetime=ev_dt
                )
                pstate.last_event_dt = ev_dt

                cap = min(r_before, FAIL_RETENTION_CEILING) if r_before > 0.0 else FAIL_RETENTION_CEILING
                if pstate.fail_retention_cap is not None:
                    cap = min(cap, pstate.fail_retention_cap)
                pstate.fail_retention_cap = cap
            else:
                # Pass: stock FSRS review (binary Good for submissions, explicit rating for UI reviews)
                fsrs_rating = ev.rating if ev.source == "review" else fsrs.Rating.Good
                if pstate.card is None:
                    pstate.card = fsrs.Card()
                pstate.card, _ = scheduler.review_card(
                    pstate.card, fsrs_rating, review_datetime=ev_dt
                )
                pstate.last_event_dt = ev_dt
                pstate.fail_retention_cap = None
                pstate.solved_slugs.add(ev.slug)
                pstate.last_solved_ts = ev.timestamp

                # Pass-Only Prerequisite Compression (never cascades on failures or burst copies)
                if fire_lambda > 0.0 and not burst_suspect:
                    for target_slug, edge_weight in ENCOMPASSES.get(primary_pat, []):
                        tstate = mem_states.get(target_slug)
                        if tstate is None or tstate.card is None:
                            continue
                        t_ret = tstate.current_retention(scheduler, ev_dt)
                        if t_ret >= PREREQ_COMPRESS_RETENTION:
                            continue

                        strength = _clamp(fire_lambda * edge_weight, 0.0, 1.0)
                        if tstate.card.stability is not None:
                            boost = 1.0 + 0.12 * strength
                            tstate.card.stability = min(365.0, float(tstate.card.stability) * boost)
                        if (
                            tstate.card.last_review is not None
                            and tstate.fail_retention_cap is None
                            and ev_dt > tstate.card.last_review
                        ):
                            elapsed = ev_dt - tstate.card.last_review
                            pull = elapsed * min(0.75, 0.50 * strength)
                            tstate.card.last_review = tstate.card.last_review + pull
                            if tstate.card.due is not None:
                                tstate.card.due = tstate.card.due + pull

        return scheduler, glicko, mem_states, prob_state, recent_primary_patterns

    def compute_patterns(
        self,
        username: str,
        config: dict[str, Any],
        *,
        now_ts: float | None = None,
    ) -> list[dict[str, Any]]:
        """Return list[PatternState] matching frontend/src/types/domain.ts."""
        now = float(now_ts if now_ts is not None else time.time())
        now_dt = datetime.fromtimestamp(now, tz=timezone.utc)

        problems = self.db.get_all_problems()
        problems_by_slug = {str(p["slug"]): p for p in problems}
        zerotrac_map = self.db.get_zerotrac_map()

        fire_transfer = float(config.get("fireTransfer", 0.7))
        topic_weights = config.get("topicWeights") or {}

        scheduler, glicko, mem_states, _, _ = self._replay_history(
            username,
            problems_by_slug,
            zerotrac_map,
            fire_transfer,
            now,
        )

        result: list[dict[str, Any]] = []
        for slug, name, base_weight in PATTERN_DEFINITIONS:
            st = mem_states[slug]
            ret = st.current_retention(scheduler, now_dt)
            pat_elo = int(round(glicko.pattern_elo(slug)))
            weight = float(topic_weights.get(slug, base_weight))
            entry: dict[str, Any] = {
                "slug": slug,
                "name": name,
                "peakElo": pat_elo,
                "effectiveElo": pat_elo,
                "retention": round(ret, 4),
                "stabilityDays": st.stability_days(),
                "solvedCount": len(st.solved_slugs),
                "weight": round(weight, 2),
                "encompasses": [
                    {"target": target, "weight": w}
                    for target, w in ENCOMPASSES.get(slug, [])
                ],
            }
            last_iso = _iso_utc(st.last_solved_ts)
            if last_iso is not None:
                entry["lastSolvedAt"] = last_iso
            result.append(entry)

        return result

    def compute_queue(
        self,
        username: str,
        config: dict[str, Any],
        filters: dict[str, Any] | None = None,
        *,
        limit: int = 100,
        now_ts: float | None = None,
    ) -> list[dict[str, Any]]:
        """Return top `limit` ProblemCandidate dicts matching frontend/src/types/domain.ts."""
        now = float(now_ts if now_ts is not None else time.time())
        now_dt = datetime.fromtimestamp(now, tz=timezone.utc)
        filters = filters or {}

        problems = self.db.get_all_problems()
        if not problems:
            return []

        problems_by_slug = {str(p["slug"]): p for p in problems}
        zerotrac_map = self.db.get_zerotrac_map()
        company_map = self.db.get_company_frequencies_map()
        pinned_slugs = self.db.get_pinned_slugs(username)

        target_elo = float(config.get("targetElo", 1950))
        stretch_elo = float(config.get("stretchElo", 60))
        company_window = str(config.get("companyWindow", "3m"))
        company_weights_raw = config.get("companyWeights") or {}
        fresh_vs_repeat = _clamp(float(config.get("freshVsRepeat", 0.3)), 0.0, 1.0)
        fire_transfer = _clamp(float(config.get("fireTransfer", 0.7)), 0.0, 1.0)
        anti_trap = bool(config.get("antiTrap", True))
        topic_weights = config.get("topicWeights") or {}

        scheduler, glicko, mem_states, prob_history, recent_primary = self._replay_history(
            username,
            problems_by_slug,
            zerotrac_map,
            fire_transfer,
            now,
        )

        active_companies = [
            (name, float(w)) for name, w in company_weights_raw.items() if float(w) > 0
        ]
        total_company_weight = sum(w for _, w in active_companies)

        # Pre-pass: exclude paid_only, map Q-matrix patterns & Elos, smooth company freqs,
        # compute per-pattern Elo bounds (for clamped ZPD) and company pattern demand W_k.
        enriched: list[
            tuple[dict[str, Any], str, dict[str, float], int, str, list[dict[str, Any]], float]
        ] = []
        pattern_elo_bounds: dict[str, list[int]] = {}
        company_demand_raw: dict[str, float] = {slug: 0.0 for slug, _, _ in PATTERN_DEFINITIONS}

        for prob in problems:
            if prob.get("paid_only"):
                continue
            slug = str(prob["slug"])
            primary_pat, q_weights = compute_pattern_weights(slug, prob.get("topic_tags"))
            elo, elo_source = calibrate_problem_elo(prob, zerotrac_map)

            smoothed_companies = _compute_smoothed_company_freqs(
                company_map.get(slug, []), company_window
            )
            by_comp_lower = {c["name"].lower(): c for c in smoothed_companies}

            target_company_freq = 0.0
            if total_company_weight > 0.0:
                for comp_name, comp_w in active_companies:
                    hit = by_comp_lower.get(comp_name.lower())
                    if hit is not None:
                        target_company_freq += (comp_w / total_company_weight) * float(hit["freq"])
                if target_company_freq > 0.0:
                    for pat, q_w in q_weights.items():
                        if pat in company_demand_raw:
                            company_demand_raw[pat] += q_w * target_company_freq

            enriched.append(
                (prob, primary_pat, q_weights, elo, elo_source, smoothed_companies, target_company_freq)
            )

            bounds = pattern_elo_bounds.get(primary_pat)
            if bounds is None:
                pattern_elo_bounds[primary_pat] = [elo, elo]
            else:
                if elo < bounds[0]:
                    bounds[0] = elo
                if elo > bounds[1]:
                    bounds[1] = elo

        # Company-weighted pattern demand multiplier W_k clamped to [0.6, 2.0]
        positive_demands = [v for v in company_demand_raw.values() if v > 0.0]
        mean_demand = (sum(positive_demands) / len(positive_demands)) if positive_demands else 0.0

        filter_pattern = filters.get("pattern") or None
        filter_status = str(filters.get("status") or "all")
        filter_search = str(filters.get("search") or "").strip().lower()

        # Recent completed episode primary patterns for Stage-1 interleaving penalty
        last1_pat = recent_primary[-1] if len(recent_primary) >= 1 else None
        last2_pat = recent_primary[-2] if len(recent_primary) >= 2 else None

        # --- Stage 1: Deterministic Pattern Priority ---
        pattern_info: dict[str, dict[str, Any]] = {}
        stage1_raw: dict[str, float] = {}

        for slug, name, base_weight in PATTERN_DEFINITIONS:
            st = mem_states[slug]
            ret = st.current_retention(scheduler, now_dt)
            pat_elo = int(round(glicko.pattern_elo(slug)))
            pat_phi = glicko.pattern_phi(slug, now)
            base_w = float(topic_weights.get(slug, base_weight))

            if total_company_weight > 0.0 and mean_demand > 0.0:
                demand_mult = _clamp(
                    0.60 + 0.40 * (company_demand_raw[slug] / mean_demand), 0.6, 2.0
                )
                eff_w = _clamp(base_w * demand_mult, 0.6, 2.0)
            else:
                eff_w = _clamp(base_w, 0.6, 2.0)

            # Overdue FSRS urgency (only for practiced patterns)
            if st.card is not None and ret < TARGET_RETENTION:
                overdue_urgency = _clamp((TARGET_RETENTION - ret) / TARGET_RETENTION, 0.0, 1.0)
            else:
                overdue_urgency = 0.0

            skill_gap = max(0.0, target_elo - float(pat_elo))
            ucb_bonus = UCB_PHI_COEFF * pat_phi
            priority = eff_w * ((skill_gap + ucb_bonus) / 600.0 + 0.85 * overdue_urgency)

            interleave_mult = 1.0
            if not filter_pattern:
                if slug == last1_pat:
                    interleave_mult = INTERLEAVE_PENALTY_LAST1
                elif slug == last2_pat:
                    interleave_mult = INTERLEAVE_PENALTY_LAST2
            priority *= interleave_mult

            stage1_raw[slug] = priority
            pattern_info[slug] = {
                "slug": slug,
                "name": name,
                "elo": pat_elo,
                "phi": pat_phi,
                "retention": ret,
                "stabilityDays": st.stability_days(),
                "hasCard": st.card is not None,
                "weight": eff_w,
                "overdueUrgency": overdue_urgency,
                "skillGap": skill_gap,
                "ucbBonus": ucb_bonus,
                "interleaveMult": interleave_mult,
                "priority": priority,
                "encompasses": ENCOMPASSES.get(slug, []),
            }

        max_stage1 = max(1.0, max(stage1_raw.values(), default=1.0))

        # --- Stage 2: Within-Pattern Candidate Evaluation ---
        scored_rows: list[tuple[str, float, float, dict[str, Any]]] = []

        for (
            prob,
            primary_pat,
            q_weights,
            elo,
            elo_source,
            smoothed_companies,
            target_company_freq,
        ) in enriched:
            slug = str(prob["slug"])
            all_pats = list(q_weights.keys())
            pinfo = pattern_info[primary_pat]
            pat_elo = int(pinfo["elo"])
            pat_phi = float(pinfo["phi"])
            pat_ret = float(pinfo["retention"])
            pat_stab = float(pinfo["stabilityDays"])
            pat_weight = float(pinfo["weight"])

            pinned = slug in pinned_slugs
            hist = prob_history.get(slug)
            solve_count = hist.solve_count if hist else 0
            last_pass_ts = hist.last_pass_ts if hist else None
            last_event_ts = hist.last_event_ts if hist else None
            last_rating = hist.last_rating if hist else None
            last_outcome = hist.last_outcome if hist else None

            # Anti-Flooding Repeat Pool: cooldowns, mastery dominance retirement, reachability guard
            is_mastery_retired = False
            is_unreachable_attempt = False
            cooldown_days = COOLDOWN_PASS_DAYS
            days_since_event = (
                max(0.0, (now - last_event_ts) / 86400.0) if last_event_ts is not None else 30.0
            )
            days_since_pass = (
                max(0.0, (now - last_pass_ts) / 86400.0) if last_pass_ts is not None else 30.0
            )

            if solve_count == 0 and hist and (last_outcome == "fail" or hist.attempted):
                status = "attempted"
                cooldown_days = COOLDOWN_PINNED_OR_FAIL_DAYS
                if (not pinned) and (float(elo) > float(pat_elo) + REACHABILITY_GUARD_ELO):
                    is_unreachable_attempt = True
            elif solve_count > 0:
                if pinned or last_outcome == "fail" or last_rating == fsrs.Rating.Again:
                    cooldown_days = COOLDOWN_PINNED_OR_FAIL_DAYS
                elif last_rating == fsrs.Rating.Hard:
                    cooldown_days = COOLDOWN_HARD_DAYS
                else:
                    cooldown_days = COOLDOWN_PASS_DAYS

                if last_outcome == "fail":
                    status = "due"
                else:
                    # Mastery Dominance Retirement: cleanly solved problems >250 Elo below skill retire
                    if (
                        (float(pat_elo) - float(elo)) > MASTERY_RETIRE_MARGIN_ELO
                        and not pinned
                        and target_company_freq < MASTERY_RETIRE_COMPANY_EXEMPT
                    ):
                        is_mastery_retired = True
                        status = "solved"
                    elif days_since_pass < cooldown_days:
                        status = "solved"
                    else:
                        if last_rating == fsrs.Rating.Hard:
                            due_threshold = COOLDOWN_HARD_DAYS
                        elif pinned:
                            due_threshold = COOLDOWN_PINNED_OR_FAIL_DAYS
                        else:
                            due_threshold = max(
                                COOLDOWN_PASS_DAYS,
                                min(45.0, pat_stab * 0.85 if pat_stab > 0 else COOLDOWN_PASS_DAYS),
                            )
                        status = (
                            "due"
                            if (days_since_pass >= due_threshold or pat_ret < TARGET_RETENTION)
                            else "solved"
                        )
            else:
                status = "new"

            # Apply filters early
            if filter_pattern and filter_pattern != primary_pat and filter_pattern not in all_pats:
                continue
            if filter_status == "new" and status not in ("new", "attempted"):
                continue
            if filter_status == "review" and status not in ("due", "solved"):
                continue
            if filter_status == "pinned" and not pinned:
                continue

            frontend_id = _parse_frontend_id(prob.get("frontend_id"))
            title = str(prob.get("title") or slug)
            difficulty = _normalize_difficulty(prob.get("difficulty"))
            curated_lists = _curated_short_lists(slug)

            if filter_search:
                hay = (
                    f"{frontend_id} {title} {slug} {primary_pat} {' '.join(all_pats)} "
                    f"{' '.join(c['name'] for c in smoothed_companies)} {' '.join(curated_lists)}"
                ).lower()
                if filter_search not in hay:
                    continue

            # --- Factor 1: Stage-1 Pattern Priority (+ Pass-Only FIRe Knockout Credit) ---
            knockout_bonus = 0.0
            knockout_patterns: list[str] = []
            if fire_transfer > 0.0:
                for t_slug, e_w in pinfo["encompasses"]:
                    tinfo = pattern_info.get(t_slug)
                    if not tinfo:
                        continue
                    t_overdue = tinfo["hasCard"] and (tinfo["retention"] < PREREQ_COMPRESS_RETENTION)
                    t_def = max(0.0, target_elo - float(tinfo["elo"]))
                    contrib = (
                        fire_transfer
                        * e_w
                        * (
                            0.30 * _clamp(t_def / 600.0, 0.0, 1.0)
                            + (0.25 * (PREREQ_COMPRESS_RETENTION - tinfo["retention"]) if t_overdue else 0.0)
                        )
                    )
                    if contrib > 0.02:
                        knockout_bonus += contrib
                        knockout_patterns.append(t_slug)

            pin_boost = 0.18 if (pinned and status in ("due", "attempted")) else 0.0
            f_pattern = _clamp(
                (float(pinfo["priority"]) / max_stage1) + knockout_bonus + pin_boost,
                0.08,
                1.0,
            )

            # --- Factor 2: Clamped ZPD Difficulty Fit ---
            is_overdue_review = status == "due"
            if is_overdue_review:
                raw_target = float(pat_elo) - OVERDUE_REVIEW_OFFSET_ELO
            else:
                raw_target = float(pat_elo) + stretch_elo

            min_pat_elo, max_pat_elo = pattern_elo_bounds.get(primary_pat, [elo, elo])
            effective_target = _clamp(raw_target, float(min_pat_elo), float(max_pat_elo))
            sigma_d = PROBLEM_RD_ZEROTRAC if elo_source == "zerotrac" else PROBLEM_RD_CALIBRATED
            diff_delta = float(elo) - effective_target
            f_fit = math.exp(
                -(diff_delta * diff_delta) / (2.0 * (SIGMA_ZPD * SIGMA_ZPD + sigma_d * sigma_d))
            )

            # --- Factor 3: Relevance (Smoothed Company + Curated + Quality + Anti-Trap) ---
            if total_company_weight > 0.0:
                company_score = target_company_freq
            elif smoothed_companies:
                company_score = float(smoothed_companies[0]["freq"]) * 0.45
            else:
                company_score = 0.0

            if "B75" in curated_lists:
                curated_bonus = 0.28
            elif curated_lists:
                curated_bonus = 0.22
            else:
                curated_bonus = 0.0

            ac_rate = _normalize_ac_rate(prob.get("ac_rate"))
            likes_ratio = _bayesian_likes_ratio(prob.get("likes"), prob.get("dislikes"))
            quality = _clamp((likes_ratio - 0.50) / 0.48, 0.25, 1.0)

            raw_tags_lower = [str(t).strip().lower() for t in (prob.get("topic_tags") or [])]
            matched_traps = [t for t in raw_tags_lower if t in TRAP_TAGS]
            is_trap = len(matched_traps) > 0
            trap_exempt = (not anti_trap) or company_score >= 0.35 or len(curated_lists) > 0
            trap_mult = 0.20 if (is_trap and not trap_exempt) else 1.0

            f_relevance = _clamp(
                trap_mult
                * quality
                * (
                    0.34 * _clamp(pat_weight / 1.4, 0.35, 1.25)
                    + 0.50 * company_score
                    + curated_bonus
                ),
                0.05,
                1.0,
            )

            # --- Factor 4: Freshness & Anti-Flooding ---
            if status == "attempted":
                if is_unreachable_attempt:
                    f_freshness = 0.32
                    fresh_detail = (
                        f"Attempted, reachability guard (+{elo - pat_elo} Elo above skill)"
                    )
                elif (not pinned) and days_since_event < COOLDOWN_PINNED_OR_FAIL_DAYS:
                    f_freshness = 0.72
                    fresh_detail = "Attempted recently (1d retry cooldown)"
                else:
                    f_freshness = 0.96
                    fresh_detail = "Previously attempted, ready to retry"
            elif status == "due":
                days_ago = int(round(days_since_pass if last_outcome != "fail" else days_since_event))
                base_due = _clamp(
                    0.45 + 0.55 * fresh_vs_repeat + (0.15 if pinned else 0.0),
                    0.35,
                    1.0,
                )
                if last_outcome == "fail" and (not pinned) and days_since_event < COOLDOWN_PINNED_OR_FAIL_DAYS:
                    f_freshness = base_due * 0.75
                    fresh_detail = f"Failed recently (1d cooldown{', pinned' if pinned else ''})"
                else:
                    f_freshness = base_due
                    fresh_detail = f"Due for review ({days_ago}d ago{', pinned' if pinned else ''})"
            elif status == "solved":
                if is_mastery_retired:
                    f_freshness = 0.05
                    fresh_detail = (
                        f"Retired — mastered (+{pat_elo - elo} Elo above problem)"
                    )
                else:
                    days_ago = int(round(days_since_pass))
                    f_freshness = _clamp(
                        0.08 + 0.24 * fresh_vs_repeat + (0.15 if pinned else 0.0),
                        0.06,
                        0.45,
                    )
                    fresh_detail = (
                        f"Solved {days_ago}d ago ({int(cooldown_days)}d anti-rote cooldown)"
                    )
            else:
                f_freshness = _clamp(
                    1.0 - 0.32 * fresh_vs_repeat + (0.10 if pinned else 0.0),
                    0.65,
                    1.0,
                )
                fresh_detail = "Unsolved sibling (fresh transfer)"

            # Plain-English Factor Details
            pat_name = PATTERN_NAMES.get(primary_pat, primary_pat)
            ret_pct = int(round(pat_ret * 100)) if pinfo["hasCard"] else 0
            pat_parts = [
                f"{pat_name} Elo {pat_elo} (RD ±{int(round(pat_phi))})",
                f"FSRS R={ret_pct}%" if pinfo["hasCard"] else "Unseen (UCB explore)",
            ]
            if pinfo["interleaveMult"] < 1.0:
                pat_parts.append(f"interleaving x{pinfo['interleaveMult']:.2f}")
            if knockout_patterns:
                pat_parts.append(
                    f"+{len(knockout_patterns)} prereq compression"
                )

            if int(round(effective_target)) > int(round(raw_target)):
                fit_note = f", Entry / Stretch (clamped from {int(round(raw_target))})"
            elif int(round(effective_target)) < int(round(raw_target)):
                fit_note = f", clamped from {int(round(raw_target))}"
            elif is_overdue_review:
                fit_note = ", overdue review target"
            else:
                fit_note = ""

            top_comp = smoothed_companies[0] if smoothed_companies else None
            rel_parts: list[str] = []
            if top_comp:
                rel_parts.append(
                    f"{top_comp['name']} {round(float(top_comp['freq']) * 100)}% ({top_comp['window']})"
                )
            else:
                rel_parts.append("No company match")
            if curated_lists:
                rel_parts.append("/".join(curated_lists))
            if is_trap and not trap_exempt:
                rel_parts.append(f"Anti-Trap x0.20 ({', '.join(matched_traps)})")
            elif is_trap and not anti_trap:
                rel_parts.append(f"Trap allowed ({', '.join(matched_traps)})")

            score_factors = [
                {
                    "key": "pattern",
                    "label": "Pattern Priority",
                    "value": round(f_pattern, 2),
                    "color": "#6366f1",
                    "detail": " · ".join(pat_parts),
                },
                {
                    "key": "fit",
                    "label": "Difficulty Fit",
                    "value": round(f_fit, 2),
                    "color": "#10b981",
                    "detail": (
                        f"Problem {elo}{'~' if elo_source == 'calibrated' else ''} vs "
                        f"target {int(round(effective_target))}{fit_note}"
                    ),
                },
                {
                    "key": "relevance",
                    "label": "Relevance",
                    "value": round(f_relevance, 2),
                    "color": "#f59e0b",
                    "detail": " · ".join(rel_parts),
                },
                {
                    "key": "freshness",
                    "label": "Freshness",
                    "value": round(f_freshness, 2),
                    "color": "#38bdf8",
                    "detail": fresh_detail,
                },
            ]

            within_score = f_fit * (0.40 + 0.60 * f_relevance) * f_freshness
            base_composite = (0.12 + 0.88 * f_pattern) * f_fit * f_relevance * f_freshness

            candidate: dict[str, Any] = {
                "slug": slug,
                "frontendId": frontend_id,
                "title": title,
                "difficulty": difficulty,
                "elo": elo,
                "eloSource": elo_source,
                "acRate": round(ac_rate, 4),
                "likesRatio": round(likes_ratio, 4),
                "primaryPattern": primary_pat,
                "patterns": all_pats,
                "companies": [
                    {
                        "name": c["name"],
                        "freq": round(float(c["freq"]), 4),
                        "window": c["window"],
                    }
                    for c in smoothed_companies[:8]
                ],
                "curatedLists": curated_lists,
                "status": status,
                "pinned": pinned,
                "solveCount": solve_count,
                "score": 0.0,  # filled after deterministic Stage-2 rank diversification
                "scoreFactors": score_factors,
                "knockoutPatterns": knockout_patterns,
                "url": f"https://leetcode.com/problems/{slug}/",
            }
            last_iso = _iso_utc(last_pass_ts)
            if last_iso is not None:
                candidate["lastSolvedAt"] = last_iso

            scored_rows.append((primary_pat, within_score, base_composite, candidate))

        # Deterministic within-pattern ordering + smooth cross-pattern diversification
        by_pattern: dict[str, list[tuple[float, float, dict[str, Any]]]] = {}
        for primary_pat, within_score, base_composite, cand in scored_rows:
            by_pattern.setdefault(primary_pat, []).append((within_score, base_composite, cand))

        candidates: list[dict[str, Any]] = []
        for primary_pat, items in by_pattern.items():
            items.sort(key=lambda x: (-x[0], -x[1], x[2]["frontendId"], x[2]["slug"]))
            for rank_in_pat, (_, base_composite, cand) in enumerate(items):
                div_mult = 1.0 if filter_pattern else (1.0 / (1.0 + 0.08 * rank_in_pat))
                cand["score"] = round(_clamp(base_composite * div_mult * 135.0, 1.0, 99.9), 1)
                candidates.append(cand)

        candidates.sort(key=lambda c: (-c["score"], c["frontendId"], c["slug"]))
        return candidates[:limit]
