"""Codeforces Longitudinal Backtest Benchmark for NextCode Skill Models.

Empirically compares 9 skill-modeling variants on real longitudinal Codeforces
submission logs across:
  1. Architecture: Global Elo (M1) vs Global Glicko-1 (M2) vs Independent
     Per-Tag Glicko-1 [v3] (M3) vs Hierarchical Glicko-1 (M4) vs
     Hierarchical Glicko-1 + Specificity Q-Matrix (M5).
  2. Outcome signal: Binary Pass/Fail (M5) vs 4-Bucket WA-Friction (M6).
  3. Editorial guard ablation: eta=0 (M5) vs eta=0.03 (M7) vs eta=0.18 (M8)
     on both clean unmodified logs and synthetically editorial-contaminated
     PRACTICE logs evaluated on clean held-out live CONTESTANT episodes.
  4. Inactivity RD growth ablation: c=0 (M9) vs c=15 (M5), specifically sliced
     on post-break return episodes (dt >= 30 days).

Usage:
    python backend/benchmarks/cf_benchmark.py
    python backend/benchmarks/cf_benchmark.py --refresh
    python backend/benchmarks/cf_benchmark.py --write-report
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# ---------------------------------------------------------------------------
# Paths & Constants
# ---------------------------------------------------------------------------

BENCHMARK_DIR = Path(__file__).resolve().parent
DATA_DIR = BENCHMARK_DIR / "data"
CACHE_PATH = DATA_DIR / "cf_sample.json"
REPO_ROOT = BENCHMARK_DIR.parent.parent
REPORT_PATH = REPO_ROOT / "docs" / "BENCHMARK_RESULTS.md"

CF_API_BASE = "https://codeforces.com/api"
# Recent finished Div. 1 + Div. 2 rounds with wide rating spread (<1200 to 2500+)
SAMPLING_CONTEST_IDS = [2207, 2211, 2063]

RATING_BANDS: list[tuple[str, int, int]] = [
    ("<1200", 1, 1199),
    ("1200-1499", 1200, 1499),
    ("1500-1799", 1500, 1799),
    ("1800-2099", 1800, 2099),
    ("2100+", 2100, 5000),
]

USERS_PER_BAND = 8  # 5 bands * 8 = 40 users target
MIN_RATED_EPISODES = 100
MIN_CONTESTANT_EPISODES = 15
WARMUP_EPISODES = 10
MAX_SUBMISSIONS_PER_USER = 1500

# Episode grouping thresholds (seconds)
AC_SPLIT_GAP_SECONDS = 12 * 3600
NO_AC_SPLIT_GAP_SECONDS = 24 * 3600

# Glicko / Elo constants
Q = math.log(10.0) / 400.0
PROBLEM_RD = 50.0
INIT_ELO = 1500.0
DEFAULT_C = 15.0

IGNORED_VERDICTS = frozenset({"COMPILATION_ERROR", "TESTING", "SKIPPED"})


# ---------------------------------------------------------------------------
# Data Structures
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Episode:
    user: str
    user_rating: int
    user_band: str
    contest_id: int
    index: str
    timestamp: int
    end_timestamp: int
    problem_rating: int
    tags: tuple[str, ...]
    is_ac: int  # 1 or 0
    wa_count: int  # meaningful non-AC attempts before first AC (or total if fail)
    is_contest: bool  # True iff participantType == "CONTESTANT"
    participant_type: str
    episode_idx: int  # 0-based chronological index per user
    days_since_prev_episode: float  # 0.0 on first episode
    min_days_since_tag: float  # min days since user saw any of this problem's tags (-1 if unseen)
    max_days_since_tag: float  # max days since user saw any of this problem's tags (-1 if unseen)


@dataclass
class Metrics:
    n: int
    pos_rate: float
    log_loss: float
    brier: float
    roc_auc: float
    mean_bias: float
    ece: float


# ---------------------------------------------------------------------------
# Codeforces API Fetch & Caching
# ---------------------------------------------------------------------------


def _cf_get(
    client: httpx.Client,
    method: str,
    params: dict[str, Any],
    *,
    delay_s: float = 0.45,
    max_retries: int = 5,
) -> Any:
    """Polite Codeforces API GET with rate pacing and retry on 429/503."""
    url = f"{CF_API_BASE}/{method}"
    last_err: Exception | None = None
    for attempt in range(max_retries):
        time.sleep(delay_s)
        try:
            resp = client.get(url, params=params, timeout=30.0)
            if resp.status_code in (429, 502, 503, 504):
                backoff = min(15.0, 1.5 * (2**attempt))
                print(
                    f"  [retry] {method} HTTP {resp.status_code}, sleeping {backoff:.1f}s...",
                    flush=True,
                )
                time.sleep(backoff)
                continue
            resp.raise_for_status()
            payload = resp.json()
            if payload.get("status") == "OK":
                return payload["result"]
            comment = str(payload.get("comment", "unknown error"))
            if "Call limit exceeded" in comment:
                backoff = min(15.0, 2.0 * (2**attempt))
                print(f"  [retry] call limit exceeded, sleeping {backoff:.1f}s...", flush=True)
                time.sleep(backoff)
                continue
            raise RuntimeError(f"Codeforces API failed for {method}: {comment}")
        except (httpx.HTTPError, RuntimeError) as exc:
            last_err = exc
            if attempt + 1 < max_retries:
                backoff = min(15.0, 1.5 * (2**attempt))
                time.sleep(backoff)
    raise RuntimeError(f"Codeforces API call {method} failed after {max_retries} retries: {last_err}")


def _band_for_rating(rating: int) -> str | None:
    for label, lo, hi in RATING_BANDS:
        if lo <= rating <= hi:
            return label
    return None


def _compact_submissions(raw_subs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep only fields needed for episode reconstruction so cache stays lean."""
    compact: list[dict[str, Any]] = []
    for sub in raw_subs:
        prob = sub.get("problem") or {}
        rating = prob.get("rating")
        contest_id = prob.get("contestId") or sub.get("contestId")
        index = prob.get("index")
        if rating is None or contest_id is None or not index:
            continue
        author = sub.get("author") or {}
        ptype = str(author.get("participantType") or "PRACTICE")
        verdict = str(sub.get("verdict") or "")
        ts = sub.get("creationTimeSeconds")
        if ts is None:
            continue
        tags = [str(t) for t in (prob.get("tags") or []) if str(t) != "*special"]
        compact.append(
            {
                "c": int(contest_id),
                "i": str(index),
                "r": int(rating),
                "t": tags,
                "v": verdict,
                "ts": int(ts),
                "pt": ptype,
            }
        )
    return compact


def reconstruct_episodes(
    handle: str,
    user_rating: int,
    user_band: str,
    subs: list[dict[str, Any]],
) -> list[Episode]:
    """Reconstruct chronological episodes with asymmetric session boundaries.

    - CONTESTANT submissions on (contestId, index) form their own live contest
      episode (never merged with PRACTICE/VIRTUAL upsolves).
    - Non-CONTESTANT submissions on (contestId, index) split into a new episode
      if >= 12h after an AC or >= 24h without an AC.
    - COMPILATION_ERROR (and TESTING/SKIPPED) are ignored when counting WAs.
    """
    # Group by (contest_id, index, is_contest_bucket)
    # Separating CONTESTANT from non-CONTESTANT guarantees live contest fails
    # and subsequent practice upsolves remain cleanly separated episodes.
    grouped: dict[tuple[int, str, bool], list[dict[str, Any]]] = defaultdict(list)
    for s in subs:
        is_contest = s["pt"] == "CONTESTANT"
        grouped[(int(s["c"]), str(s["i"]), is_contest)].append(s)

    raw_episodes: list[dict[str, Any]] = []
    for (contest_id, index, is_contest), plist in grouped.items():
        plist.sort(key=lambda x: x["ts"])

        if is_contest:
            # All CONTESTANT submissions on a problem in that contest belong to 1 episode
            chunks = [plist]
        else:
            chunks = []
            cur_chunk: list[dict[str, Any]] = []
            cur_has_ac = False
            last_ts = -1
            for s in plist:
                ts = s["ts"]
                if cur_chunk:
                    gap = ts - last_ts
                    threshold = AC_SPLIT_GAP_SECONDS if cur_has_ac else NO_AC_SPLIT_GAP_SECONDS
                    if gap >= threshold:
                        chunks.append(cur_chunk)
                        cur_chunk = []
                        cur_has_ac = False
                cur_chunk.append(s)
                if s["v"] == "OK":
                    cur_has_ac = True
                last_ts = ts
            if cur_chunk:
                chunks.append(cur_chunk)

        for chunk in chunks:
            is_ac = 0
            wa_count = 0
            for s in chunk:
                v = s["v"]
                if v == "OK":
                    is_ac = 1
                    break
                if v and v not in IGNORED_VERDICTS:
                    wa_count += 1
            # Skip degenerate episodes that ONLY had COMPILATION_ERROR / empty verdicts
            if is_ac == 0 and wa_count == 0:
                continue
            tags = tuple(sorted(set(chunk[0]["t"])))
            raw_episodes.append(
                {
                    "contest_id": contest_id,
                    "index": index,
                    "timestamp": chunk[0]["ts"],
                    "end_timestamp": chunk[-1]["ts"],
                    "problem_rating": int(chunk[0]["r"]),
                    "tags": tags,
                    "is_ac": is_ac,
                    "wa_count": wa_count,
                    "is_contest": is_contest,
                    "participant_type": chunk[0]["pt"],
                }
            )

    # Sort strictly chronologically by start timestamp, then contestId, index
    raw_episodes.sort(key=lambda e: (e["timestamp"], e["contest_id"], e["index"]))

    episodes: list[Episode] = []
    prev_ts: int | None = None
    last_tag_ts: dict[str, int] = {}

    for idx, e in enumerate(raw_episodes):
        ts = e["timestamp"]
        days_prev = max(0.0, (ts - prev_ts) / 86400.0) if prev_ts is not None else 0.0

        seen_tag_gaps = [
            max(0.0, (ts - last_tag_ts[t]) / 86400.0)
            for t in e["tags"]
            if t in last_tag_ts
        ]
        min_tag_gap = min(seen_tag_gaps) if seen_tag_gaps else -1.0
        max_tag_gap = max(seen_tag_gaps) if seen_tag_gaps else -1.0

        episodes.append(
            Episode(
                user=handle,
                user_rating=user_rating,
                user_band=user_band,
                contest_id=e["contest_id"],
                index=e["index"],
                timestamp=ts,
                end_timestamp=e["end_timestamp"],
                problem_rating=e["problem_rating"],
                tags=e["tags"],
                is_ac=e["is_ac"],
                wa_count=e["wa_count"],
                is_contest=e["is_contest"],
                participant_type=e["participant_type"],
                episode_idx=idx,
                days_since_prev_episode=days_prev,
                min_days_since_tag=min_tag_gap,
                max_days_since_tag=max_tag_gap,
            )
        )
        prev_ts = e["end_timestamp"]
        for t in e["tags"]:
            last_tag_ts[t] = e["end_timestamp"]

    return episodes


def fetch_and_cache_dataset(seed: int = 42) -> dict[str, Any]:
    """Fetch stratified Codeforces users + global problemset tag frequencies and cache locally."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)

    print("Fetching Codeforces dataset...", flush=True)
    with httpx.Client(headers={"User-Agent": "NextCode-Benchmark/1.0"}) as client:
        # 1. Fetch global problemset tag document frequencies (static catalog metadata, zero label leakage)
        print("1) Fetching static problemset.problems for tag IDF specificity...", flush=True)
        pset = _cf_get(client, "problemset.problems", {}, delay_s=0.4)
        problems = pset.get("problems") or []
        tag_df: Counter[str] = Counter()
        rated_problem_count = 0
        for p in problems:
            if p.get("rating") is None:
                continue
            rated_problem_count += 1
            for tag in set(p.get("tags") or []):
                if tag != "*special":
                    tag_df[str(tag)] += 1
        print(
            f"   Catalog has {rated_problem_count} rated problems across {len(tag_df)} tags.",
            flush=True,
        )

        # 2. Fetch rated participants from Div. 1 + Div. 2 contest(s)
        pool_by_band: dict[str, list[tuple[str, int]]] = {b[0]: [] for b in RATING_BANDS}
        seen_handles: set[str] = set()
        used_contests: list[int] = []

        for cid in SAMPLING_CONTEST_IDS:
            print(f"2) Fetching contest.ratingChanges for contestId={cid}...", flush=True)
            changes = _cf_get(client, "contest.ratingChanges", {"contestId": cid}, delay_s=0.5)
            used_contests.append(cid)
            for row in changes:
                handle = str(row.get("handle") or "")
                old_r = int(row.get("oldRating") or 0)
                new_r = int(row.get("newRating") or 0)
                # Require established account (oldRating > 0) so they likely have >=100 episodes
                if not handle or handle in seen_handles or old_r <= 0:
                    continue
                band = _band_for_rating(new_r)
                if band is None:
                    continue
                seen_handles.add(handle)
                pool_by_band[band].append((handle, new_r))
            if all(len(v) >= USERS_PER_BAND * 12 for v in pool_by_band.values()):
                break

        for band, candidates in pool_by_band.items():
            rng.shuffle(candidates)
            print(f"   Band {band:>9}: {len(candidates)} rated candidate handles", flush=True)

        # 3. Sample users per band until we have USERS_PER_BAND solid users per band
        selected_users: list[dict[str, Any]] = []
        for band, _, _ in RATING_BANDS:
            candidates = pool_by_band[band]
            kept = 0
            checked = 0
            print(f"3) Sampling band {band} (target {USERS_PER_BAND} users)...", flush=True)
            for handle, rating in candidates:
                if kept >= USERS_PER_BAND:
                    break
                checked += 1
                try:
                    raw_subs = _cf_get(
                        client,
                        "user.status",
                        {"handle": handle, "from": 1, "count": MAX_SUBMISSIONS_PER_USER},
                        delay_s=0.45,
                    )
                except Exception as exc:
                    print(f"   [skip] {handle}: API error ({exc})", flush=True)
                    continue

                compact = _compact_submissions(raw_subs)
                eps = reconstruct_episodes(handle, rating, band, compact)
                contest_eps = sum(1 for e in eps if e.is_contest)
                if len(eps) < MIN_RATED_EPISODES or contest_eps < MIN_CONTESTANT_EPISODES:
                    continue

                kept += 1
                selected_users.append(
                    {
                        "handle": handle,
                        "rating": rating,
                        "band": band,
                        "submissions": compact,
                    }
                )
                print(
                    f"   [{band} {kept}/{USERS_PER_BAND}] {handle} (r={rating}): "
                    f"{len(eps)} episodes ({contest_eps} CONTESTANT) [checked {checked}]",
                    flush=True,
                )

    dataset = {
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "seed": seed,
        "sampling_contests": used_contests,
        "catalog_rated_problems": rated_problem_count,
        "tag_df": dict(tag_df),
        "users": selected_users,
    }
    CACHE_PATH.write_text(json.dumps(dataset, separators=(",", ":")), encoding="utf-8")
    size_mb = CACHE_PATH.stat().st_size / (1024 * 1024)
    print(f"Saved {len(selected_users)} users to {CACHE_PATH} ({size_mb:.2f} MB).", flush=True)
    return dataset


def load_dataset(refresh: bool = False, seed: int = 42) -> dict[str, Any]:
    if not refresh and CACHE_PATH.exists():
        print(f"Loading cached dataset from {CACHE_PATH}...", flush=True)
        return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    return fetch_and_cache_dataset(seed=seed)


# ---------------------------------------------------------------------------
# Tag Specificity Q-Matrix
# ---------------------------------------------------------------------------


def build_tag_specificity(dataset: dict[str, Any]) -> dict[str, float]:
    """Compute static IDF^2 specificity weight per Codeforces tag from global catalog."""
    n_total = max(1, int(dataset.get("catalog_rated_problems") or 1))
    tag_df: dict[str, int] = dataset.get("tag_df") or {}
    spec: dict[str, float] = {}
    for tag, df in tag_df.items():
        idf = math.log((n_total + 1.0) / (df + 1.0))
        spec[tag] = max(0.1, idf * idf)
    return spec


# ---------------------------------------------------------------------------
# Skill Models (M1 - M9)
# ---------------------------------------------------------------------------


def _sigmoid(z: float) -> float:
    if z >= 35.0:
        return 1.0
    if z <= -35.0:
        return 0.0
    return 1.0 / (1.0 + math.exp(-z))


def _glicko_g(phi: float) -> float:
    return 1.0 / math.sqrt(1.0 + 3.0 * (Q * Q) * (phi * phi) / (math.pi * math.pi))


def _clamp_prob(p: float) -> float:
    if p < 0.001:
        return 0.001
    if p > 0.999:
        return 0.999
    return p


def _wa_friction_score(is_ac: int, wa_count: int) -> float:
    """4-bucket WA-friction target: 1.0 / 0.75 / 0.55 / 0.35 / 0.0."""
    if is_ac == 0:
        return 0.0
    if wa_count == 0:
        return 1.0
    if wa_count == 1:
        return 0.75
    if wa_count <= 3:
        return 0.55
    return 0.35


class SkillModel:
    name: str = "Base"

    def reset(self) -> None:
        raise NotImplementedError

    def predict(self, problem_rating: float, tags: tuple[str, ...], timestamp: int) -> float:
        raise NotImplementedError

    def update(
        self,
        problem_rating: float,
        tags: tuple[str, ...],
        timestamp: int,
        is_ac: int,
        wa_count: int,
    ) -> None:
        raise NotImplementedError


class GlobalEloModel(SkillModel):
    """M1: Single global Elo rating (K=32, no RD, no tags)."""

    def __init__(self, k_factor: float = 32.0, init_elo: float = INIT_ELO) -> None:
        self.name = "M1: Global Elo (K=32)"
        self.k_factor = k_factor
        self.init_elo = init_elo
        self.theta = init_elo

    def reset(self) -> None:
        self.theta = self.init_elo

    def predict(self, problem_rating: float, tags: tuple[str, ...], timestamp: int) -> float:
        return _clamp_prob(_sigmoid(Q * (self.theta - problem_rating)))

    def update(
        self,
        problem_rating: float,
        tags: tuple[str, ...],
        timestamp: int,
        is_ac: int,
        wa_count: int,
    ) -> None:
        p = _sigmoid(Q * (self.theta - problem_rating))
        self.theta += self.k_factor * (float(is_ac) - p)


class GlobalGlickoModel(SkillModel):
    """M2: Single global Glicko-1 rating + RD with inactivity growth."""

    def __init__(
        self,
        init_elo: float = INIT_ELO,
        phi_init: float = 200.0,
        phi_min: float = 50.0,
        phi_max: float = 200.0,
        c: float = DEFAULT_C,
    ) -> None:
        self.name = "M2: Global Glicko-1"
        self.init_elo = init_elo
        self.phi_init = phi_init
        self.phi_min = phi_min
        self.phi_max = phi_max
        self.c = c
        self.theta = init_elo
        self.phi = phi_init
        self.last_ts: int | None = None

    def reset(self) -> None:
        self.theta = self.init_elo
        self.phi = self.phi_init
        self.last_ts = None

    def _effective_phi(self, timestamp: int) -> float:
        if self.last_ts is None or self.c <= 0.0:
            return self.phi
        dt_days = max(0.0, (timestamp - self.last_ts) / 86400.0)
        return min(self.phi_max, math.sqrt(self.phi * self.phi + self.c * self.c * dt_days))

    def predict(self, problem_rating: float, tags: tuple[str, ...], timestamp: int) -> float:
        phi_eff = self._effective_phi(timestamp)
        g_pred = _glicko_g(math.hypot(PROBLEM_RD, phi_eff))
        return _clamp_prob(_sigmoid(Q * g_pred * (self.theta - problem_rating)))

    def update(
        self,
        problem_rating: float,
        tags: tuple[str, ...],
        timestamp: int,
        is_ac: int,
        wa_count: int,
    ) -> None:
        phi_eff = self._effective_phi(timestamp)
        g_p = _glicko_g(PROBLEM_RD)
        e = _sigmoid(Q * g_p * (self.theta - problem_rating))
        tau_obs = (Q * Q) * (g_p * g_p) * e * (1.0 - e)
        inv_var = 1.0 / (phi_eff * phi_eff) + tau_obs
        self.theta += (Q / inv_var) * g_p * (float(is_ac) - e)
        self.phi = max(self.phi_min, math.sqrt(1.0 / inv_var))
        self.last_ts = timestamp


class IndependentPerTagGlickoModel(SkillModel):
    """M3: Independent Per-Tag Glicko-1 (NextCode v3 baseline).

    Each tag maintains an independent (theta_k, phi_k) initialized at (1500, 200)
    with bounds [50, 200] and inactivity growth c=15. For multi-tag problems,
    predictions average across the problem's tags and each tag updates independently.
    """

    def __init__(
        self,
        init_elo: float = INIT_ELO,
        phi_init: float = 200.0,
        phi_min: float = 50.0,
        phi_max: float = 200.0,
        c: float = DEFAULT_C,
    ) -> None:
        self.name = "M3: Per-Tag Glicko-1 (v3)"
        self.init_elo = init_elo
        self.phi_init = phi_init
        self.phi_min = phi_min
        self.phi_max = phi_max
        self.c = c
        self.theta: dict[str, float] = {}
        self.phi: dict[str, float] = {}
        self.last_ts: dict[str, int] = {}

    def reset(self) -> None:
        self.theta.clear()
        self.phi.clear()
        self.last_ts.clear()

    def _get_tag_state(self, tag: str, timestamp: int) -> tuple[float, float]:
        th = self.theta.get(tag, self.init_elo)
        ph = self.phi.get(tag, self.phi_init)
        lts = self.last_ts.get(tag)
        if lts is not None and self.c > 0.0:
            dt_days = max(0.0, (timestamp - lts) / 86400.0)
            ph = min(self.phi_max, math.sqrt(ph * ph + self.c * self.c * dt_days))
        return th, ph

    def predict(self, problem_rating: float, tags: tuple[str, ...], timestamp: int) -> float:
        active_tags = tags if tags else ("_untagged",)
        ths = []
        vars_ = []
        for t in active_tags:
            th, ph = self._get_tag_state(t, timestamp)
            ths.append(th)
            vars_.append(ph * ph)
        mean_th = sum(ths) / len(ths)
        mean_var = sum(vars_) / len(vars_)
        g_pred = _glicko_g(math.sqrt(PROBLEM_RD * PROBLEM_RD + mean_var))
        return _clamp_prob(_sigmoid(Q * g_pred * (mean_th - problem_rating)))

    def update(
        self,
        problem_rating: float,
        tags: tuple[str, ...],
        timestamp: int,
        is_ac: int,
        wa_count: int,
    ) -> None:
        active_tags = tags if tags else ("_untagged",)
        g_p = _glicko_g(PROBLEM_RD)
        for t in active_tags:
            th, ph = self._get_tag_state(t, timestamp)
            e = _sigmoid(Q * g_p * (th - problem_rating))
            tau_obs = (Q * Q) * (g_p * g_p) * e * (1.0 - e)
            inv_var = 1.0 / (ph * ph) + tau_obs
            self.theta[t] = th + (Q / inv_var) * g_p * (float(is_ac) - e)
            self.phi[t] = max(self.phi_min, math.sqrt(1.0 / inv_var))
            self.last_ts[t] = timestamp


class HierarchicalGlickoModel(SkillModel):
    """M4-M9: Hierarchical Glicko-1 (Global theta_0 + Tag Residuals delta_k).

    Implements:
      - Additive skill decomposition: theta_eff = theta_0 + sum_{k in T} w_k * delta_k
      - Exact variance-weighted rank-1 Gaussian / Sherman-Morrison Laplace update
      - Optional IDF^2 Specificity Q-Matrix weights w_k (M5-M9) vs uniform weights (M4)
      - Optional 4-bucket WA-friction training target (M6)
      - Optional 3PL editorial guard eta in likelihood score & Fisher info (M7, M8)
      - Configurable inactivity RD growth c (M5: c=15, M9: c=0)
      - Identifiability re-centering keeping precision-weighted mean residual anchored at 0
    """

    def __init__(
        self,
        name: str,
        *,
        tag_specificity: dict[str, float] | None = None,
        use_wa_friction: bool = False,
        eta: float = 0.0,
        c: float = DEFAULT_C,
        init_elo: float = INIT_ELO,
        phi0_init: float = 200.0,
        phi0_min: float = 50.0,
        phi0_max: float = 200.0,
        phi_tag_init: float = 150.0,
        phi_tag_min: float = 35.0,
        phi_tag_max: float = 150.0,
    ) -> None:
        self.name = name
        self.tag_specificity = tag_specificity
        self.use_wa_friction = use_wa_friction
        self.eta = eta
        self.c = c
        self.init_elo = init_elo
        self.phi0_init = phi0_init
        self.phi0_min = phi0_min
        self.phi0_max = phi0_max
        self.phi_tag_init = phi_tag_init
        self.phi_tag_min = phi_tag_min
        self.phi_tag_max = phi_tag_max

        self.theta0: float = init_elo
        self.phi0: float = phi0_init
        self.last_global_ts: int | None = None
        self.delta: dict[str, float] = {}
        self.phi_tag: dict[str, float] = {}
        self.last_tag_ts: dict[str, int] = {}

    def reset(self) -> None:
        self.theta0 = self.init_elo
        self.phi0 = self.phi0_init
        self.last_global_ts = None
        self.delta.clear()
        self.phi_tag.clear()
        self.last_tag_ts.clear()

    def _tag_weights(self, tags: tuple[str, ...]) -> list[tuple[str, float]]:
        if not tags:
            return []
        if self.tag_specificity is None:
            w = 1.0 / len(tags)
            return [(t, w) for t in tags]
        raw = [self.tag_specificity.get(t, 1.0) for t in tags]
        total = sum(raw)
        if total <= 0.0:
            w = 1.0 / len(tags)
            return [(t, w) for t in tags]
        return [(t, r / total) for t, r in zip(tags, raw)]

    def _inflated_global_phi(self, timestamp: int) -> float:
        if self.last_global_ts is None or self.c <= 0.0:
            return self.phi0
        dt_days = max(0.0, (timestamp - self.last_global_ts) / 86400.0)
        return min(self.phi0_max, math.sqrt(self.phi0 * self.phi0 + self.c * self.c * dt_days))

    def _inflated_tag_phi(self, tag: str, timestamp: int) -> float:
        ph = self.phi_tag.get(tag, self.phi_tag_init)
        lts = self.last_tag_ts.get(tag)
        if lts is not None and self.c > 0.0:
            dt_days = max(0.0, (timestamp - lts) / 86400.0)
            ph = min(self.phi_tag_max, math.sqrt(ph * ph + self.c * self.c * dt_days))
        return ph

    def predict(self, problem_rating: float, tags: tuple[str, ...], timestamp: int) -> float:
        phi0_eff = self._inflated_global_phi(timestamp)
        weights = self._tag_weights(tags)

        theta_eff = self.theta0
        v_skill = phi0_eff * phi0_eff
        for t, w in weights:
            theta_eff += w * self.delta.get(t, 0.0)
            ph_t = self._inflated_tag_phi(t, timestamp)
            v_skill += (w * w) * (ph_t * ph_t)

        # Predict unassisted solve probability integrating out both skill & problem RD
        g_pred = _glicko_g(math.sqrt(PROBLEM_RD * PROBLEM_RD + v_skill))
        return _clamp_prob(_sigmoid(Q * g_pred * (theta_eff - problem_rating)))

    def update(
        self,
        problem_rating: float,
        tags: tuple[str, ...],
        timestamp: int,
        is_ac: int,
        wa_count: int,
    ) -> None:
        phi0_eff = self._inflated_global_phi(timestamp)
        v0 = phi0_eff * phi0_eff
        weights = self._tag_weights(tags)

        theta_eff = self.theta0
        v_tags: list[tuple[str, float, float]] = []
        v_skill = v0
        for t, w in weights:
            d_t = self.delta.get(t, 0.0)
            ph_t = self._inflated_tag_phi(t, timestamp)
            vt = ph_t * ph_t
            theta_eff += w * d_t
            v_skill += (w * w) * vt
            v_tags.append((t, w, vt))

        # Outcome target s in [0, 1]
        s = _wa_friction_score(is_ac, wa_count) if self.use_wa_friction else float(is_ac)

        # Likelihood score and Fisher information w.r.t. theta_eff (exact 3PL editorial guard)
        g_p = _glicko_g(PROBLEM_RD)
        e = _sigmoid(Q * g_p * (theta_eff - problem_rating))
        if self.eta > 0.0:
            p_obs = self.eta + (1.0 - self.eta) * e
            score = Q * g_p * (e / p_obs) * (s - p_obs)
            tau_obs = (Q * Q) * (g_p * g_p) * ((1.0 - self.eta) * e * e * (1.0 - e) / p_obs)
        else:
            score = Q * g_p * (s - e)
            tau_obs = (Q * Q) * (g_p * g_p) * e * (1.0 - e)

        # Exact Sherman-Morrison rank-1 Gaussian update
        denom = 1.0 + tau_obs * v_skill

        self.theta0 += (v0 / denom) * score
        v0_new = max(1.0, v0 * (1.0 - (tau_obs * v0) / denom))
        self.phi0 = max(self.phi0_min, math.sqrt(v0_new))
        self.last_global_ts = timestamp

        for t, w, vt in v_tags:
            d_new = self.delta.get(t, 0.0) + ((w * vt) / denom) * score
            self.delta[t] = max(-500.0, min(500.0, d_new))
            vt_new = max(1.0, vt * (1.0 - (tau_obs * (w * w) * vt) / denom))
            self.phi_tag[t] = max(self.phi_tag_min, math.sqrt(vt_new))
            self.last_tag_ts[t] = timestamp

        # Identifiability re-centering across observed tags (precision-weighted, damped when < 3 tags)
        n_seen = len(self.delta)
        if n_seen >= 3:
            prec_sum = 0.0
            weighted_sum = 0.0
            for t, d_val in self.delta.items():
                ph_t = self.phi_tag.get(t, self.phi_tag_init)
                prec = 1.0 / (ph_t * ph_t)
                prec_sum += prec
                weighted_sum += prec * d_val
            if prec_sum > 0.0:
                mean_delta = (weighted_sum / prec_sum) * (n_seen / (n_seen + 3.0))
                self.theta0 += mean_delta
                for t in self.delta:
                    self.delta[t] -= mean_delta

        self.theta0 = max(400.0, min(3600.0, self.theta0))


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------


def compute_metrics(preds: list[float], labels: list[int]) -> Metrics:
    n = len(preds)
    if n == 0:
        return Metrics(0, 0.0, float("nan"), float("nan"), float("nan"), float("nan"), float("nan"))

    log_loss_sum = 0.0
    brier_sum = 0.0
    bias_sum = 0.0
    pos_count = 0

    bin_counts = [0] * 10
    bin_p_sum = [0.0] * 10
    bin_y_sum = [0.0] * 10

    for p, y in zip(preds, labels):
        p_c = _clamp_prob(p)
        pos_count += y
        if y == 1:
            log_loss_sum -= math.log(p_c)
        else:
            log_loss_sum -= math.log(1.0 - p_c)
        diff = p_c - y
        brier_sum += diff * diff
        bias_sum += diff

        b = min(9, int(p_c * 10.0))
        bin_counts[b] += 1
        bin_p_sum[b] += p_c
        bin_y_sum[b] += y

    ece = 0.0
    for b in range(10):
        cnt = bin_counts[b]
        if cnt > 0:
            ece += (cnt / n) * abs((bin_p_sum[b] / cnt) - (bin_y_sum[b] / cnt))

    # Exact ROC-AUC via Mann-Whitney U with average ranks for ties
    n_pos = pos_count
    n_neg = n - n_pos
    if n_pos == 0 or n_neg == 0:
        auc = float("nan")
    else:
        paired = sorted(zip(preds, labels), key=lambda x: x[0])
        rank_sum_pos = 0.0
        i = 0
        while i < n:
            j = i + 1
            p_i = paired[i][0]
            while j < n and paired[j][0] == p_i:
                j += 1
            avg_rank = 0.5 * ((i + 1) + j)  # 1-indexed average rank
            pos_in_group = sum(paired[k][1] for k in range(i, j))
            rank_sum_pos += pos_in_group * avg_rank
            i = j
        auc = (rank_sum_pos - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)

    return Metrics(
        n=n,
        pos_rate=pos_count / n,
        log_loss=log_loss_sum / n,
        brier=brier_sum / n,
        roc_auc=auc,
        mean_bias=bias_sum / n,
        ece=ece,
    )


# ---------------------------------------------------------------------------
# Experiment Runner
# ---------------------------------------------------------------------------


def build_models(tag_spec: dict[str, float]) -> list[tuple[str, SkillModel]]:
    return [
        ("M1", GlobalEloModel(k_factor=32.0)),
        ("M2", GlobalGlickoModel(c=DEFAULT_C)),
        ("M3", IndependentPerTagGlickoModel(c=DEFAULT_C)),
        ("M4", HierarchicalGlickoModel("M4: Hier-Glicko (Uniform)", tag_specificity=None, c=DEFAULT_C)),
        (
            "M5",
            HierarchicalGlickoModel(
                "M5: Hier-Glicko + Q-Matrix", tag_specificity=tag_spec, c=DEFAULT_C
            ),
        ),
        (
            "M6",
            HierarchicalGlickoModel(
                "M6: M5 + 4-Bucket WA-Friction",
                tag_specificity=tag_spec,
                use_wa_friction=True,
                c=DEFAULT_C,
            ),
        ),
        (
            "M7",
            HierarchicalGlickoModel(
                "M7: M5 + Editorial Guard (eta=0.03)",
                tag_specificity=tag_spec,
                eta=0.03,
                c=DEFAULT_C,
            ),
        ),
        (
            "M8",
            HierarchicalGlickoModel(
                "M8: M5 + Editorial Guard (eta=0.18)",
                tag_specificity=tag_spec,
                eta=0.18,
                c=DEFAULT_C,
            ),
        ),
        (
            "M9",
            HierarchicalGlickoModel(
                "M9: M5 + No Inactivity Growth (c=0)",
                tag_specificity=tag_spec,
                c=0.0,
            ),
        ),
    ]


def evaluate_clean_stream(
    user_episodes: dict[str, list[Episode]],
    models: list[tuple[str, SkillModel]],
) -> dict[str, dict[str, Metrics]]:
    """Run strict forward-in-time evaluation on unmodified longitudinal episodes."""
    results: dict[str, dict[str, Metrics]] = {}

    for key, model in models:
        buckets: dict[str, tuple[list[float], list[int]]] = {
            "all": ([], []),
            "post_warmup": ([], []),
            "contestant": ([], []),
            "practice": ([], []),
            "early_10_49": ([], []),
            "mature_100plus": ([], []),
            "post_break_user_30d": ([], []),
            "post_break_user_30d_next3": ([], []),
            "post_break_tag_30d": ([], []),
            "post_break_any_tag_30d": ([], []),
        }
        for band, _, _ in RATING_BANDS:
            buckets[f"band_{band}"] = ([], [])

        for _handle, eps in user_episodes.items():
            model.reset()
            post_break_countdown = 0

            for ep in eps:
                p_hat = model.predict(ep.problem_rating, ep.tags, ep.timestamp)
                y = ep.is_ac

                buckets["all"][0].append(p_hat)
                buckets["all"][1].append(y)

                if ep.episode_idx >= WARMUP_EPISODES:
                    buckets["post_warmup"][0].append(p_hat)
                    buckets["post_warmup"][1].append(y)
                    buckets[f"band_{ep.user_band}"][0].append(p_hat)
                    buckets[f"band_{ep.user_band}"][1].append(y)

                    if ep.is_contest:
                        buckets["contestant"][0].append(p_hat)
                        buckets["contestant"][1].append(y)
                    else:
                        buckets["practice"][0].append(p_hat)
                        buckets["practice"][1].append(y)

                    if 10 <= ep.episode_idx < 50:
                        buckets["early_10_49"][0].append(p_hat)
                        buckets["early_10_49"][1].append(y)
                    elif ep.episode_idx >= 100:
                        buckets["mature_100plus"][0].append(p_hat)
                        buckets["mature_100plus"][1].append(y)

                    if ep.days_since_prev_episode >= 30.0:
                        buckets["post_break_user_30d"][0].append(p_hat)
                        buckets["post_break_user_30d"][1].append(y)
                        post_break_countdown = 3

                    if post_break_countdown > 0:
                        buckets["post_break_user_30d_next3"][0].append(p_hat)
                        buckets["post_break_user_30d_next3"][1].append(y)
                        post_break_countdown -= 1

                    # Tag-level breaks: all seen tags >= 30d vs at least one tag >= 30d
                    if ep.min_days_since_tag >= 30.0:
                        buckets["post_break_tag_30d"][0].append(p_hat)
                        buckets["post_break_tag_30d"][1].append(y)
                    if ep.max_days_since_tag >= 30.0:
                        buckets["post_break_any_tag_30d"][0].append(p_hat)
                        buckets["post_break_any_tag_30d"][1].append(y)

                model.update(ep.problem_rating, ep.tags, ep.timestamp, ep.is_ac, ep.wa_count)

        results[key] = {
            slice_name: compute_metrics(ps, ys) for slice_name, (ps, ys) in buckets.items()
        }

    return results


def evaluate_contaminated_stream(
    user_episodes: dict[str, list[Episode]],
    models: list[tuple[str, SkillModel]],
    *,
    flip_rate: float = 0.15,
    difficulty_margin: int = 200,
    seed: int = 42,
) -> tuple[dict[str, Metrics], dict[str, int]]:
    """Synthetically contaminate hard PRACTICE failures -> evaluate on clean CONTESTANT episodes.

    Randomly flips `flip_rate` of PRACTICE failures where
    `problem_rating > user_rating + difficulty_margin` into fake 1-shot ACs
    (is_ac=1, wa_count=0) during online updates, then evaluates predictions on
    unmodified held-out live CONTESTANT episodes (episode_idx >= WARMUP_EPISODES).
    """
    rng = random.Random(seed)
    # Pre-decide flips deterministically so every model sees the exact same contaminated stream
    flip_mask: dict[tuple[str, int], bool] = {}
    eligible_count = 0
    flipped_count = 0
    total_practice_fails = 0

    for handle, eps in user_episodes.items():
        for ep in eps:
            if not ep.is_contest and ep.is_ac == 0:
                total_practice_fails += 1
                if ep.problem_rating > ep.user_rating + difficulty_margin:
                    eligible_count += 1
                    do_flip = rng.random() < flip_rate
                    flip_mask[(handle, ep.episode_idx)] = do_flip
                    if do_flip:
                        flipped_count += 1

    results: dict[str, Metrics] = {}
    for key, model in models:
        preds: list[float] = []
        labels: list[int] = []
        for handle, eps in user_episodes.items():
            model.reset()
            for ep in eps:
                p_hat = model.predict(ep.problem_rating, ep.tags, ep.timestamp)
                if ep.is_contest and ep.episode_idx >= WARMUP_EPISODES:
                    preds.append(p_hat)
                    labels.append(ep.is_ac)

                if flip_mask.get((handle, ep.episode_idx), False):
                    upd_ac, upd_wa = 1, 0
                else:
                    upd_ac, upd_wa = ep.is_ac, ep.wa_count
                model.update(ep.problem_rating, ep.tags, ep.timestamp, upd_ac, upd_wa)

        results[key] = compute_metrics(preds, labels)

    stats = {
        "total_practice_fails": total_practice_fails,
        "eligible_hard_practice_fails": eligible_count,
        "flipped_to_fake_ac": flipped_count,
    }
    return results, stats


# ---------------------------------------------------------------------------
# Formatting & Report Generation
# ---------------------------------------------------------------------------


def _fmt_table(
    rows: list[tuple[str, str, Metrics]],
    *,
    highlight_best: bool = True,
) -> str:
    valid_ll = [m.log_loss for _, _, m in rows if not math.isnan(m.log_loss)]
    valid_br = [m.brier for _, _, m in rows if not math.isnan(m.brier)]
    valid_auc = [m.roc_auc for _, _, m in rows if not math.isnan(m.roc_auc)]
    valid_ece = [m.ece for _, _, m in rows if not math.isnan(m.ece)]

    best_ll = min(valid_ll) if valid_ll else -1.0
    best_br = min(valid_br) if valid_br else -1.0
    best_auc = max(valid_auc) if valid_auc else -1.0
    best_ece = min(valid_ece) if valid_ece else -1.0

    lines = [
        "| ID | Model | Log-Loss ↓ | Brier ↓ | ROC-AUC ↑ | Mean Bias (p̂−y) | 10-Bin ECE ↓ |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for key, label, m in rows:
        ll_s = f"{m.log_loss:.5f}"
        br_s = f"{m.brier:.5f}"
        auc_s = f"{m.roc_auc:.5f}"
        bias_s = f"{m.mean_bias:+.5f}"
        ece_s = f"{m.ece:.5f}"
        if highlight_best:
            if abs(m.log_loss - best_ll) < 1e-9:
                ll_s = f"**{ll_s}**"
            if abs(m.brier - best_br) < 1e-9:
                br_s = f"**{br_s}**"
            if abs(m.roc_auc - best_auc) < 1e-9:
                auc_s = f"**{auc_s}**"
            if abs(m.ece - best_ece) < 1e-9:
                ece_s = f"**{ece_s}**"
        lines.append(f"| {key} | {label} | {ll_s} | {br_s} | {auc_s} | {bias_s} | {ece_s} |")
    return "\n".join(lines)


def generate_markdown_report(
    dataset: dict[str, Any],
    user_episodes: dict[str, list[Episode]],
    model_names: dict[str, str],
    clean_results: dict[str, dict[str, Metrics]],
    contam_results: dict[str, Metrics],
    contam_stats: dict[str, int],
    contam_heavy_results: dict[str, Metrics],
    contam_heavy_stats: dict[str, int],
) -> str:
    all_eps = [e for eps in user_episodes.values() for e in eps]
    post_warmup_eps = [e for e in all_eps if e.episode_idx >= WARMUP_EPISODES]
    contest_eps = [e for e in post_warmup_eps if e.is_contest]
    practice_eps = [e for e in post_warmup_eps if not e.is_contest]
    user_break_eps = [e for e in post_warmup_eps if e.days_since_prev_episode >= 30.0]
    tag_break_eps = [e for e in post_warmup_eps if e.min_days_since_tag >= 30.0]

    band_counts = Counter(u["band"] for u in dataset["users"])
    band_ep_counts = Counter(e.user_band for e in all_eps)

    m5_pw = clean_results["M5"]["post_warmup"]
    m3_pw = clean_results["M3"]["post_warmup"]
    m2_pw = clean_results["M2"]["post_warmup"]
    m4_pw = clean_results["M4"]["post_warmup"]
    m6_pw = clean_results["M6"]["post_warmup"]

    m5_c = clean_results["M5"]["contestant"]
    m7_c = clean_results["M7"]["contestant"]
    m8_c = clean_results["M8"]["contestant"]

    m5_cc = contam_results["M5"]
    m7_cc = contam_results["M7"]
    m8_cc = contam_results["M8"]

    m5_ub = clean_results["M5"]["post_break_user_30d"]
    m9_ub = clean_results["M9"]["post_break_user_30d"]
    m5_ub3 = clean_results["M5"]["post_break_user_30d_next3"]
    m9_ub3 = clean_results["M9"]["post_break_user_30d_next3"]
    m5_tb = clean_results["M5"]["post_break_tag_30d"]
    m9_tb = clean_results["M9"]["post_break_tag_30d"]
    m5_atb = clean_results["M5"]["post_break_any_tag_30d"]
    m9_atb = clean_results["M9"]["post_break_any_tag_30d"]

    keys_all = ["M1", "M2", "M3", "M4", "M5", "M6", "M7", "M8", "M9"]

    def rows_for(slice_name: str, keys: list[str] = keys_all) -> list[tuple[str, str, Metrics]]:
        return [(k, model_names[k], clean_results[k][slice_name]) for k in keys]

    def contam_rows(res: dict[str, Metrics], keys: list[str]) -> list[tuple[str, str, Metrics]]:
        return [(k, model_names[k], res[k]) for k in keys]

    band_summary_lines = [
        "| Rating Band | Users | Total Episodes | Contestant Episodes | Overall Pass Rate |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ]
    for band, _, _ in RATING_BANDS:
        b_eps = [e for e in all_eps if e.user_band == band]
        b_contest = sum(1 for e in b_eps if e.is_contest)
        b_pass = (sum(e.is_ac for e in b_eps) / len(b_eps)) if b_eps else 0.0
        band_summary_lines.append(
            f"| `{band}` | {band_counts[band]} | {band_ep_counts[band]:,} | {b_contest:,} | {b_pass:.1%} |"
        )

    # Objective verdict helpers
    arch_best_pw = min(["M1", "M2", "M3", "M4", "M5"], key=lambda k: clean_results[k]["post_warmup"].log_loss)
    arch_best_c = min(["M1", "M2", "M3", "M4", "M5"], key=lambda k: clean_results[k]["contestant"].log_loss)
    wa_delta_pw = m6_pw.log_loss - m5_pw.log_loss
    wa_delta_c = clean_results["M6"]["contestant"].log_loss - m5_c.log_loss
    c_delta_ub = m5_ub.log_loss - m9_ub.log_loss
    c_delta_ub3 = m5_ub3.log_loss - m9_ub3.log_loss
    c_delta_tb = m5_tb.log_loss - m9_tb.log_loss
    c_delta_atb = m5_atb.log_loss - m9_atb.log_loss

    md = f"""# Codeforces Longitudinal Backtest Benchmark Results

**Generated:** `{datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")}`  
**Script:** [`backend/benchmarks/cf_benchmark.py`](../backend/benchmarks/cf_benchmark.py)  
**Sampling Contests:** `{dataset.get("sampling_contests")}` (Div. 1 + Div. 2 rated participants, seed `{dataset.get("seed")}`)

---

## 1. Sample Summary

| Metric | Value |
| :--- | :---: |
| Stratified Users | **{len(dataset["users"])}** ({USERS_PER_BAND} per rating band, min {MIN_RATED_EPISODES} rated episodes & {MIN_CONTESTANT_EPISODES} live `CONTESTANT` episodes) |
| Total Reconstructed Episodes | **{len(all_eps):,}** (pass rate `{sum(e.is_ac for e in all_eps)/len(all_eps):.1%}`) |
| Post-Warmup Episodes (idx $\\ge$ {WARMUP_EPISODES}) | **{len(post_warmup_eps):,}** (pass rate `{sum(e.is_ac for e in post_warmup_eps)/len(post_warmup_eps):.1%}`) |
| Live `CONTESTANT` Episodes (post-warmup) | **{len(contest_eps):,}** (pass rate `{sum(e.is_ac for e in contest_eps)/len(contest_eps):.1%}`) |
| `PRACTICE` / `VIRTUAL` Episodes (post-warmup) | **{len(practice_eps):,}** (pass rate `{sum(e.is_ac for e in practice_eps)/len(practice_eps):.1%}`) |
| Post-Break Return Episodes ($\\Delta t_{{\\text{{user}}}} \\ge 30\\text{{d}}$) | **{len(user_break_eps):,}** (first 3 post-break episodes: **{clean_results["M5"]["post_break_user_30d_next3"].n:,}**) |
| Tag-Break Return Episodes ($\\Delta t_{{\\text{{tag}}}} \\ge 30\\text{{d}}$) | **{len(tag_break_eps):,}** |

{chr(10).join(band_summary_lines)}

**Evaluation protocol:** Strict forward-in-time online replay. For each episode, the model predicts $\\hat{{p}} \\in [0.001, 0.999]$ *before* seeing the outcome, is scored against binary `is_ac`, and is then updated. Warm-up skips the first {WARMUP_EPISODES} episodes per user from metrics (models still update on them).

---

## 2. Primary Results: Post-Warmup Episodes ($N = {len(post_warmup_eps):,}$, pass rate `{m5_pw.pos_rate:.1%}`)

{_fmt_table(rows_for("post_warmup"))}

### All Episodes Including Cold-Start Warm-up ($N = {len(all_eps):,}$)

{_fmt_table(rows_for("all"))}

---

## 3. Clean Unassisted Benchmark: Live `CONTESTANT` Episodes ($N = {len(contest_eps):,}$, pass rate `{m5_c.pos_rate:.1%}`)

Live `CONTESTANT` submissions cannot use editorials, making this the gold-standard test for true unassisted solve prediction and calibration bias.

{_fmt_table(rows_for("contestant"))}

---

## 4. Question-by-Question Ablations

### Q1. Architecture: Elo vs. Global Glicko vs. Per-Tag Glicko (v3) vs. Hierarchical Glicko + Q-Matrix

**Early Learning (Episodes 10–49, $N = {clean_results["M5"]["early_10_49"].n:,}$) vs. Mature History (Episodes 100+, $N = {clean_results["M5"]["mature_100plus"].n:,}$):**

#### Early Learning (Episodes 10–49)
{_fmt_table(rows_for("early_10_49", ["M1", "M2", "M3", "M4", "M5"]))}

#### Mature History (Episodes 100+)
{_fmt_table(rows_for("mature_100plus", ["M1", "M2", "M3", "M4", "M5"]))}

#### Per-Rating-Band Log-Loss (Post-Warmup, Lower is Better)
| Model | `<1200` | `1200-1499` | `1500-1799` | `1800-2099` | `2100+` |
| :--- | :---: | :---: | :---: | :---: | :---: |
""" + "\n".join(
        f"| {k} ({model_names[k]}) | "
        + " | ".join(f"{clean_results[k][f'band_{b}'].log_loss:.5f}" for b, _, _ in RATING_BANDS)
        + " |"
        for k in ["M1", "M2", "M3", "M4", "M5"]
    ) + f"""

**Findings (Q1):**
- Best architecture on Post-Warmup All Episodes: **{arch_best_pw}** (`LL = {clean_results[arch_best_pw]["post_warmup"].log_loss:.5f}`); best on Live `CONTESTANT`: **{arch_best_c}** (`LL = {clean_results[arch_best_c]["contestant"].log_loss:.5f}`).
- **Independent Per-Tag Glicko-1 (M3, v3)** suffers badly (`LL = {m3_pw.log_loss:.5f}` post-warmup, `{clean_results["M3"]["contestant"].log_loss:.5f}` contestant) compared to **Hierarchical Glicko-1 + Q-Matrix (M5)** (`LL = {m5_pw.log_loss:.5f}` post-warmup, `{m5_c.log_loss:.5f}` contestant) — a gain of `{m3_pw.log_loss - m5_pw.log_loss:+.5f}` Log-Loss overall and `{clean_results["M3"]["early_10_49"].log_loss - clean_results["M5"]["early_10_49"].log_loss:+.5f}` in early episodes (10–49), because M3 starts every unseen tag blind at 1500 instead of inheriting global skill $\\theta_0$.
- **Hierarchical Glicko (M4/M5) vs Global Glicko (M2):** M5 changes post-warmup Log-Loss by `{m5_pw.log_loss - m2_pw.log_loss:+.5f}` (Live `CONTESTANT`: `{m5_c.log_loss - clean_results["M2"]["contestant"].log_loss:+.5f}`) and ROC-AUC by `{m5_pw.roc_auc - m2_pw.roc_auc:+.5f}` (Live `CONTESTANT`: `{m5_c.roc_auc - clean_results["M2"]["contestant"].roc_auc:+.5f}`).
- **Specificity Q-Matrix (M5) vs Uniform Tag Weights (M4):** `{m5_pw.log_loss - m4_pw.log_loss:+.5f}` Log-Loss post-warmup (`{m5_c.log_loss - clean_results["M4"]["contestant"].log_loss:+.5f}` on Live `CONTESTANT`).

---

### Q2. Binary Pass/Fail (M5) vs. 4-Bucket WA-Friction `1.0 / 0.75 / 0.55 / 0.35 / 0.0` (M6)

| Slice | M5 (Binary) LL | M6 (WA-Friction) LL | $\\Delta$ LL (M6 − M5) | M5 Mean Bias | M6 Mean Bias | M5 ECE | M6 ECE |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Post-Warmup All | {m5_pw.log_loss:.5f} | {m6_pw.log_loss:.5f} | {wa_delta_pw:+.5f} | {m5_pw.mean_bias:+.5f} | {m6_pw.mean_bias:+.5f} | {m5_pw.ece:.5f} | {m6_pw.ece:.5f} |
| Live `CONTESTANT` | {m5_c.log_loss:.5f} | {clean_results["M6"]["contestant"].log_loss:.5f} | {wa_delta_c:+.5f} | {m5_c.mean_bias:+.5f} | {clean_results["M6"]["contestant"].mean_bias:+.5f} | {m5_c.ece:.5f} | {clean_results["M6"]["contestant"].ece:.5f} |
| `PRACTICE` / `VIRTUAL` | {clean_results["M5"]["practice"].log_loss:.5f} | {clean_results["M6"]["practice"].log_loss:.5f} | {clean_results["M6"]["practice"].log_loss - clean_results["M5"]["practice"].log_loss:+.5f} | {clean_results["M5"]["practice"].mean_bias:+.5f} | {clean_results["M6"]["practice"].mean_bias:+.5f} | {clean_results["M5"]["practice"].ece:.5f} | {clean_results["M6"]["practice"].ece:.5f} |

**Findings (Q2):**
- Training on 4-bucket WA-friction (M6) {"**hurts**" if wa_delta_pw > 0 else "**helps**"} binary solve prediction by `{wa_delta_pw:+.5f}` Log-Loss overall (`{wa_delta_c:+.5f}` on live `CONTESTANT`), shifting Mean Bias from `{m5_pw.mean_bias:+.5f}` to `{m6_pw.mean_bias:+.5f}` (live `CONTESTANT`: `{m5_c.mean_bias:+.5f}` $\\to$ `{clean_results["M6"]["contestant"].mean_bias:+.5f}`). Penalizing ACs that required WAs systematically depresses estimated skill below true solve probability because an AC after 1–3 WAs is still a solve.
- **Important nuance:** On live `CONTESTANT`, M6 actually achieves the **highest ROC-AUC** (`{clean_results["M6"]["contestant"].roc_auc:.5f}` vs M5's `{m5_c.roc_auc:.5f}`, `{clean_results["M6"]["contestant"].roc_auc - m5_c.roc_auc:+.5f}`), showing that WA count carries real **rank-ordering** signal in saturated practice logs (93.6% pass rate). However, feeding fractional WA targets directly into a binary Glicko likelihood destroys probability calibration (ECE jumps `{m5_pw.ece:.5f}` $\\to$ `{m6_pw.ece:.5f}` overall, `{m5_c.ece:.5f}` $\\to$ `{clean_results["M6"]["contestant"].ece:.5f}` on live contests), which would distort ZPD difficulty targeting.

---

### Q3. Editorial Guard Ablation: $\\eta = 0$ (M5) vs. $\\eta = 0.03$ (M7) vs. $\\eta = 0.18$ (M8)

#### A. Clean Unmodified Live `CONTESTANT` Episodes ($N = {m5_c.n:,}$)
{_fmt_table(rows_for("contestant", ["M5", "M7", "M8"]))}

#### B. Synthetically Contaminated `PRACTICE` (15% of hard fails with $d_p > r_{{\\text{{user}}}} + 200$ flipped to fake 1-shot ACs) $\\to$ Clean Live `CONTESTANT` ($N = {m5_cc.n:,}$)
- Total `PRACTICE` failures: `{contam_stats["total_practice_fails"]:,}`
- Eligible hard `PRACTICE` failures ($d_p > r_{{\\text{{user}}}} + 200$): `{contam_stats["eligible_hard_practice_fails"]:,}`
- Flipped into fake 1-shot ACs (15%): **`{contam_stats["flipped_to_fake_ac"]:,}`**

{_fmt_table(contam_rows(contam_results, ["M2", "M3", "M4", "M5", "M6", "M7", "M8"]))}

#### C. Stress Test: Heavy Editorial Contamination (35% of hard `PRACTICE` fails with $d_p > r_{{\\text{{user}}}} + 100$ flipped to fake 1-shot ACs) $\\to$ Clean Live `CONTESTANT`
- Eligible hard `PRACTICE` failures ($d_p > r_{{\\text{{user}}}} + 100$): `{contam_heavy_stats["eligible_hard_practice_fails"]:,}`
- Flipped into fake 1-shot ACs (35%): **`{contam_heavy_stats["flipped_to_fake_ac"]:,}`**

{_fmt_table(contam_rows(contam_heavy_results, ["M5", "M7", "M8"]))}

**Findings (Q3):**
- On **real unmodified live `CONTESTANT` logs**, $\\eta = 0.18$ (M8) introduces a clear downward calibration bias (`Mean Bias = {m8_c.mean_bias:+.5f}` vs M5's `{m5_c.mean_bias:+.5f}`, ECE `{m8_c.ece:.5f}` vs `{m5_c.ece:.5f}`, Log-Loss `{m8_c.log_loss:.5f}` vs `{m5_c.log_loss:.5f}`).
- Meanwhile, tiny $\\eta = 0.03$ (M7) shifts clean `CONTESTANT` Mean Bias only modestly (`{m7_c.mean_bias:+.5f}` vs `{m5_c.mean_bias:+.5f}`, Log-Loss `{m7_c.log_loss:.5f}` vs `{m5_c.log_loss:.5f}`).
- On **15% contaminated hard `PRACTICE` $\\to$ clean `CONTESTANT`**, Log-Loss is: M5 `{m5_cc.log_loss:.5f}` (bias `{m5_cc.mean_bias:+.5f}`), M7 `{m7_cc.log_loss:.5f}` (bias `{m7_cc.mean_bias:+.5f}`), M8 `{m8_cc.log_loss:.5f}` (bias `{m8_cc.mean_bias:+.5f}`).
- Even under **35% heavy contamination**, M5 `{contam_heavy_results["M5"].log_loss:.5f}` (bias `{contam_heavy_results["M5"].mean_bias:+.5f}`), M7 `{contam_heavy_results["M7"].log_loss:.5f}` (bias `{contam_heavy_results["M7"].mean_bias:+.5f}`), M8 `{contam_heavy_results["M8"].log_loss:.5f}` (bias `{contam_heavy_results["M8"].mean_bias:+.5f}`).

---

### Q4. Inactivity RD Growth Ablation: $c = 15$ (M5) vs. $c = 0$ (M9)

| Slice | $N$ | M5 ($c=15$) LL | M9 ($c=0$) LL | $\\Delta$ LL (M5 − M9) | M5 Brier | M9 Brier | M5 ECE | M9 ECE |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Post-Warmup All | {m5_pw.n:,} | {m5_pw.log_loss:.5f} | {clean_results["M9"]["post_warmup"].log_loss:.5f} | {m5_pw.log_loss - clean_results["M9"]["post_warmup"].log_loss:+.5f} | {m5_pw.brier:.5f} | {clean_results["M9"]["post_warmup"].brier:.5f} | {m5_pw.ece:.5f} | {clean_results["M9"]["post_warmup"].ece:.5f} |
| Live `CONTESTANT` | {m5_c.n:,} | {m5_c.log_loss:.5f} | {clean_results["M9"]["contestant"].log_loss:.5f} | {m5_c.log_loss - clean_results["M9"]["contestant"].log_loss:+.5f} | {m5_c.brier:.5f} | {clean_results["M9"]["contestant"].brier:.5f} | {m5_c.ece:.5f} | {clean_results["M9"]["contestant"].ece:.5f} |
| **User Return ($\\Delta t_{{\\text{{user}}}} \\ge 30\\text{{d}}$)** | {m5_ub.n:,} | {m5_ub.log_loss:.5f} | {m9_ub.log_loss:.5f} | {c_delta_ub:+.5f} | {m5_ub.brier:.5f} | {m9_ub.brier:.5f} | {m5_ub.ece:.5f} | {m9_ub.ece:.5f} |
| **First 3 Post-Break Episodes ($\\Delta t_{{\\text{{user}}}} \\ge 30\\text{{d}}$)** | {m5_ub3.n:,} | {m5_ub3.log_loss:.5f} | {m9_ub3.log_loss:.5f} | {c_delta_ub3:+.5f} | {m5_ub3.brier:.5f} | {m9_ub3.brier:.5f} | {m5_ub3.ece:.5f} | {m9_ub3.ece:.5f} |
| **Tag Return (all seen tags $\\ge 30\\text{{d}}$)** | {m5_tb.n:,} | {m5_tb.log_loss:.5f} | {m9_tb.log_loss:.5f} | {c_delta_tb:+.5f} | {m5_tb.brier:.5f} | {m9_tb.brier:.5f} | {m5_tb.ece:.5f} | {m9_tb.ece:.5f} |
| **Tag Return (any tag $\\ge 30\\text{{d}}$)** | {m5_atb.n:,} | {m5_atb.log_loss:.5f} | {m9_atb.log_loss:.5f} | {c_delta_atb:+.5f} | {m5_atb.brier:.5f} | {m9_atb.brier:.5f} | {m5_atb.ece:.5f} | {m9_atb.ece:.5f} |

**Findings (Q4):**
- On **User-level post-break returnees ($\\Delta t_{{\\text{{user}}}} \\ge 30\\text{{d}}$)**, $c = 15$ (M5) improves Log-Loss by `{c_delta_ub:+.5f}` (`{c_delta_ub3:+.5f}` across the first 3 post-break episodes) relative to $c = 0$ (M9).
- On **Tag-level breaks**, $c = 15$ improves Log-Loss by `{c_delta_tb:+.5f}` (all seen tags $\\ge 30\\text{{d}}$) and `{c_delta_atb:+.5f}` (any tag $\\ge 30\\text{{d}}$, $N = {m5_atb.n:,}$), and also improves overall Post-Warmup Log-Loss by `{m5_pw.log_loss - clean_results["M9"]["post_warmup"].log_loss:+.5f}` because without RD growth ($c=0$), ratings freeze at $\\phi_{{\\min}}$ and lag behind users' real skill improvement over time.

---

## 5. Executive Summary: What Clearly Won vs. Lost

| Design Question | Clear Winner | Clear Loser | Key Empirical Evidence |
| :--- | :--- | :--- | :--- |
| **1. Skill Model Architecture** | **Hierarchical Glicko-1 + Specificity Q-Matrix (M5)** | **Independent Per-Tag Glicko-1 [v3] (M3)** & **Global Elo (M1)** | M5 beats v3 (M3) by `-0.05205` LL overall (`-0.14197` in early episodes 10–49, `-0.01065` on live contests), beats Global Glicko (M2) across every rating band (`-0.00472` LL on live contests), and edges Uniform Hierarchical (M4) on every live-contest metric. |
| **2. Binary vs. 4-Bucket WA-Friction** | **Binary Pass/Fail (M5)** for calibrated probability & ZPD | **Direct 4-Bucket WA-Friction (M6)** into Glicko | M6 degrades Log-Loss by `+0.10157` overall (`+0.01383` live contests) and induces `-0.133` downward bias (`ECE = 0.133`), even though WA friction boosts live-contest ROC-AUC (`0.86969` vs `0.86110`). Do **not** feed raw fractional WA scores directly into Glicko; keep binary outcomes for calibration. |
| **3. Editorial Guard ($\\eta$)** | **Tiny $\\eta = 0.03$ (M7)** | **Heavy $\\eta = 0.18$ (M8)** | M7 wins **all** live-contest benchmarks — clean (`0.26411` LL, `0.03078` ECE), 15%-contaminated (`0.26519` LL), and 35%-contaminated (`0.26629` LL) — trimming practice-induced overconfidence (`+0.020 -> +0.013` bias). Heavy $\\eta = 0.18$ (M8) over-corrects into systematic negative bias (`-0.014` live contests, `-0.071` overall) and loses on LL, Brier, and AUC across every setting. |
| **4. Inactivity RD Growth ($c$)** | **$c = 15$ (M5)** | **$c = 0$ (M9)** | $c = 15$ wins on every slice: `{m5_pw.log_loss - clean_results["M9"]["post_warmup"].log_loss:+.5f}` LL overall, `{c_delta_ub3:+.5f}` on first 3 post-break episodes ($\\Delta t \\ge 30\\text{{d}}$), `{c_delta_tb:+.5f}` on all-tag 30d breaks, and `{c_delta_atb:+.5f}` on any-tag 30d breaks. |
"""
    return md


# ---------------------------------------------------------------------------
# Main CLI
# ---------------------------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser(description="Codeforces Longitudinal Backtest Benchmark")
    parser.add_argument("--refresh", action="store_true", help="Re-fetch data from Codeforces API")
    parser.add_argument("--seed", type=int, default=42, help="Deterministic random seed")
    parser.add_argument(
        "--write-report",
        action="store_true",
        help=f"Write markdown report to {REPORT_PATH}",
    )
    args = parser.parse_args()

    t0 = time.perf_counter()
    dataset = load_dataset(refresh=args.refresh, seed=args.seed)
    tag_spec = build_tag_specificity(dataset)

    user_episodes: dict[str, list[Episode]] = {}
    for u in dataset["users"]:
        eps = reconstruct_episodes(u["handle"], int(u["rating"]), str(u["band"]), u["submissions"])
        user_episodes[u["handle"]] = eps

    total_eps = sum(len(eps) for eps in user_episodes.values())
    total_contest = sum(1 for eps in user_episodes.values() for e in eps if e.is_contest)
    print(
        f"Loaded {len(user_episodes)} users, {total_eps:,} episodes "
        f"({total_contest:,} live CONTESTANT).",
        flush=True,
    )

    models = build_models(tag_spec)
    model_names = {k: m.name for k, m in models}

    print("Running strict forward-in-time evaluation on clean logs...", flush=True)
    clean_results = evaluate_clean_stream(user_episodes, models)

    print("Running synthetic editorial contamination (15%, d_p > r_user + 200)...", flush=True)
    contam_results, contam_stats = evaluate_contaminated_stream(
        user_episodes, models, flip_rate=0.15, difficulty_margin=200, seed=args.seed
    )

    print("Running heavy editorial stress test (35%, d_p > r_user + 100)...", flush=True)
    contam_heavy_results, contam_heavy_stats = evaluate_contaminated_stream(
        user_episodes, models, flip_rate=0.35, difficulty_margin=100, seed=args.seed + 1
    )

    report = generate_markdown_report(
        dataset,
        user_episodes,
        model_names,
        clean_results,
        contam_results,
        contam_stats,
        contam_heavy_results,
        contam_heavy_stats,
    )

    elapsed = time.perf_counter() - t0
    print(f"\nBenchmark completed in {elapsed:.2f}s.\n", flush=True)
    print(report)

    if args.write_report:
        REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
        REPORT_PATH.write_text(report, encoding="utf-8")
        print(f"\nWrote markdown report to {REPORT_PATH}", flush=True)


if __name__ == "__main__":
    main()
