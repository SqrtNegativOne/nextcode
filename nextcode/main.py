"""NextCode CLI entry point.

Usage:
    nextcode <username>
    python -m nextcode <username>
"""

from __future__ import annotations

import json as _json
import webbrowser
from contextlib import nullcontext
from typing import Optional

import typer
from rich.console import Console

from . import cache as _cache
from .analysis import GOAL_MULTIPLIERS, TOPIC_WEIGHTS, WeaknessTopic, augment_profile_from_solved, parse_user_profile, score_weaknesses
from .api import (
    LeetCodeAPIError,
    ProfileNotFoundError,
    fetch_all_solved_slugs,
    fetch_candidate_problems,
    fetch_recent_submissions,
    fetch_user_stats,
)
from .curated import curated_list_names, get_curated_score
from .display import show_error, show_header, show_recommendation, show_weakness_profile

app = typer.Typer(add_completion=False, help="Weakness-based LeetCode problem recommender.")
console = Console(legacy_windows=False)

# Max candidates fetched per topic from LeetCode
_CANDIDATES_PER_TOPIC = 30

_VALID_DIFFICULTIES = {"EASY", "MEDIUM", "HARD"}


def _score_candidate(
    problem: dict,
    solved_slugs: set[str],
    history_slugs: set[str],
) -> int:
    """Composite score for a candidate problem (higher = better pick).

    Acceptance rate is deliberately excluded — it's a property of the problem,
    not the user, and the sweet-spot heuristic (40–70%) added noise.
    """
    slug = problem.get("titleSlug", "")
    score = get_curated_score(slug)          # +30 Blind75, +20 NC150, +10 Grind75

    if slug in solved_slugs:
        score -= 200                          # already solved — skip

    if slug in history_slugs:
        score -= 200                          # already recommended — skip

    return score


def _status(msg: str, quiet: bool):
    """Return a Rich status spinner, or a no-op context when quiet (--json mode)."""
    return nullcontext() if quiet else console.status(msg)


@app.command()
def recommend(
    username: str = typer.Argument(..., help="LeetCode username (public profile)"),
    count: int = typer.Option(1, "--count", "-n", help="Number of problems to recommend", min=1, max=10),
    top: int = typer.Option(5, "--top", "-t", help="Number of weakness topics to display"),
    topic: Optional[str] = typer.Option(None, "--topic", help="Force a specific topic (e.g. dynamic-programming)"),
    difficulty: Optional[str] = typer.Option(None, "--difficulty", "-d", help="Override difficulty: EASY | MEDIUM | HARD"),
    goal: str = typer.Option("balanced", "--goal", "-g", help="Interview goal: balanced | faang | startup"),
    json_output: bool = typer.Option(False, "--json", help="Output results as JSON (suppresses Rich panels)"),
    no_cache: bool = typer.Option(False, "--no-cache", help="Bypass cache and fetch fresh data from LeetCode"),
    clear_history: bool = typer.Option(False, "--clear-history", help="Clear recommendation history for this user"),
    mark_solved: Optional[list[str]] = typer.Option(None, "--mark-solved", "-s", help="Mark slug(s) as solved before recommending (can repeat)"),
    session: Optional[str] = typer.Option(None, "--session", help="LeetCode session cookie (LEETCODE_SESSION) — stored and reused automatically"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Show candidate scores and full weakness table"),
) -> None:
    """Analyse @username's LeetCode profile and recommend the best next problem(s)."""

    # ------------------------------------------------------------------
    # 0. Pre-flight validation
    # ------------------------------------------------------------------
    if topic and topic not in TOPIC_WEIGHTS:
        valid = ", ".join(sorted(TOPIC_WEIGHTS))
        show_error(f"Unknown topic '{topic}'. Valid topics:\n{valid}")
        raise typer.Exit(1)

    if difficulty and difficulty.upper() not in _VALID_DIFFICULTIES:
        show_error(f"Invalid difficulty '{difficulty}'. Use EASY, MEDIUM, or HARD.")
        raise typer.Exit(1)

    if goal not in GOAL_MULTIPLIERS:
        valid = ", ".join(GOAL_MULTIPLIERS)
        show_error(f"Unknown goal '{goal}'. Valid options: {valid}")
        raise typer.Exit(1)

    if clear_history:
        _cache.clear_history(username)
        if not json_output:
            console.print(f"[green]Recommendation history cleared for @{username}.[/]")

    if mark_solved:
        _cache.add_solved_slugs(username, set(mark_solved))
        if not json_output:
            for slug in mark_solved:
                console.print(f"[green]Marked as solved: {slug}[/]")

    difficulty = difficulty.upper() if difficulty else None

    # ------------------------------------------------------------------
    # 1. Fetch user data (cache-aware)
    # ------------------------------------------------------------------
    with _status(f"[cyan]Fetching profile for @{username}…[/]", json_output):
        raw_user, fresh = (None, False) if no_cache else _cache.get_profile(username)
        if raw_user is None or not fresh:
            try:
                raw_user = fetch_user_stats(username)
            except ProfileNotFoundError as e:
                show_error(f"User not found: {e}")
                raise typer.Exit(1)
            except LeetCodeAPIError as e:
                show_error(f"Could not reach LeetCode: {e}")
                raise typer.Exit(1)
            _cache.set_profile(username, raw_user)

    with _status("[cyan]Fetching recent submissions…[/]", json_output):
        recent_subs, subs_fresh = (None, False) if no_cache else _cache.get_recent_subs(username)
        if recent_subs is None or not subs_fresh:
            recent_subs = fetch_recent_submissions(username, limit=50)
            _cache.set_recent_subs(username, recent_subs)

    # Resolve session cookie: flag > stored > none.
    session_cookie = session or _cache.get_session_cookie(username)
    if session:
        _cache.set_session_cookie(username, session)
        if not json_output:
            console.print("[green]Session cookie saved — will be reused automatically.[/]")

    # Build solved-slugs set. With a session cookie we can fetch the complete
    # list in one shot; otherwise we fall back to the rolling accumulator.
    if session_cookie:
        with _status("[cyan]Fetching your full solved list…[/]", json_output):
            try:
                solved_slugs = fetch_all_solved_slugs(session_cookie)
                _cache.add_solved_slugs(username, solved_slugs)  # keep accumulator warm
            except LeetCodeAPIError as e:
                if not json_output:
                    console.print(f"[yellow]Could not fetch full solved list ({e}); falling back to recent history.[/]")
                solved_slugs = _cache.get_accumulated_solved(username)
    else:
        new_slugs = {s["titleSlug"] for s in recent_subs}
        _cache.add_solved_slugs(username, new_slugs)
        solved_slugs = _cache.get_accumulated_solved(username)

    # Recommendation history — penalise previously recommended problems.
    history_slugs = set(_cache.get_recommendation_history(username))

    # ------------------------------------------------------------------
    # 2. Parse & score weaknesses
    # ------------------------------------------------------------------
    profile = parse_user_profile(raw_user)
    if solved_slugs:
        augment_profile_from_solved(profile, solved_slugs)

    if profile.total_solved == 0:
        if not json_output:
            show_header(username, profile)
            console.print(
                "[yellow]No accepted submissions found. Start anywhere — "
                "try [bold]Two Sum[/] (Easy) to get going![/]"
            )
        else:
            print(_json.dumps({"username": username, "error": "no submissions"}))
        raise typer.Exit(0)

    weaknesses = score_weaknesses(profile, recent_subs, goal=goal)

    # ------------------------------------------------------------------
    # 3. Display header + weakness profile (skipped in JSON mode)
    # ------------------------------------------------------------------
    if not json_output:
        show_header(username, profile)
        if goal != "balanced":
            console.print(f"  [dim]Goal mode: [bold]{goal}[/][/]\n")
        show_weakness_profile(weaknesses, top_n=top)

        if verbose:
            console.print("\n[dim]Full weakness scores:[/]")
            for i, w in enumerate(weaknesses, 1):
                console.print(
                    f"  [dim]{i:2}. {w.display_name:26} "
                    f"score={w.weakness_score:6.2f}  rec={w.recommended_difficulty}[/]"
                )

    # ------------------------------------------------------------------
    # 4. Determine which topics to search
    # ------------------------------------------------------------------
    # Scale how many topics we search so we always have enough candidates
    # to fill the requested count.
    top_n_topics = min(len(weaknesses), max(3, count + 2))

    if topic:
        # Move the forced topic to the front; keep the rest in weakness order.
        ordered = [t for t in weaknesses if t.slug == topic]
        ordered += [t for t in weaknesses if t.slug != topic]
        top_topics = ordered[:top_n_topics]
    else:
        top_topics = weaknesses[:top_n_topics]

    # ------------------------------------------------------------------
    # 5. Fetch candidates and score them
    # ------------------------------------------------------------------
    all_candidates: list[tuple[int, dict, WeaknessTopic]] = []  # (score, problem, topic)

    with _status("[cyan]Finding the best problem(s)…[/]", json_output):
        for wt in top_topics:
            rec_diff = difficulty if difficulty else wt.recommended_difficulty

            candidates = fetch_candidate_problems(
                topic_slug=wt.slug,
                difficulty=rec_diff,
                limit=_CANDIDATES_PER_TOPIC,
            )

            # Fall back one difficulty if no results and no manual override
            if not candidates and not difficulty and rec_diff != "EASY":
                fallback = {"HARD": "MEDIUM", "MEDIUM": "EASY"}[rec_diff]
                candidates = fetch_candidate_problems(
                    topic_slug=wt.slug,
                    difficulty=fallback,
                    limit=_CANDIDATES_PER_TOPIC,
                )

            for problem in candidates:
                s = _score_candidate(problem, solved_slugs, history_slugs)
                # Topics ranked higher in weakness list get a bonus.
                topic_rank_bonus = (len(weaknesses) - weaknesses.index(wt)) * 2
                total = s + topic_rank_bonus

                if verbose and not json_output:
                    console.print(
                        f"  [dim]{problem.get('titleSlug')} "
                        f"({wt.slug}) score={total}[/]"
                    )

                all_candidates.append((total, problem, wt))

    # Sort, deduplicate by slug, take the top-N.
    seen_slugs: set[str] = set()
    ranked: list[tuple[dict, WeaknessTopic, int]] = []
    for score, problem, wt in sorted(all_candidates, key=lambda x: x[0], reverse=True):
        slug = problem["titleSlug"]
        if slug not in seen_slugs:
            seen_slugs.add(slug)
            ranked.append((problem, wt, score))
        if len(ranked) == count:
            break

    # ------------------------------------------------------------------
    # 6. Output
    # ------------------------------------------------------------------
    if not ranked:
        msg = (
            "Could not find a good candidate problem via the API. "
            "LeetCode may be rate-limiting or the topic has no public problems.\n"
            "Tip: try again in a minute, or run with [bold]--verbose[/] to debug."
        )
        if json_output:
            print(_json.dumps({"username": username, "error": "no candidates found"}))
        else:
            console.print(f"[yellow]{msg}[/]")
        raise typer.Exit(1)

    if json_output:
        output = {
            "username": username,
            "goal": goal,
            "profile": {
                "total_solved": profile.total_solved,
                "easy": profile.total_easy,
                "medium": profile.total_medium,
                "hard": profile.total_hard,
            },
            "weaknesses": [
                {
                    "rank": i + 1,
                    "topic": w.slug,
                    "display_name": w.display_name,
                    "score": round(w.weakness_score, 3),
                    "difficulty": w.recommended_difficulty,
                    "easy_solved": w.easy_solved,
                    "medium_solved": w.medium_solved,
                    "hard_solved": w.hard_solved,
                }
                for i, w in enumerate(weaknesses[:top])
            ],
            "recommendations": [
                {
                    "rank": i + 1,
                    "number": problem.get("questionFrontendId", "?"),
                    "slug": problem["titleSlug"],
                    "title": problem.get("title", ""),
                    "difficulty": problem.get("difficulty", ""),
                    "topic": wt.slug,
                    "curated": curated_list_names(problem["titleSlug"]),
                }
                for i, (problem, wt, _score) in enumerate(ranked)
            ],
        }
        print(_json.dumps(output, indent=2))
    else:
        for i, (problem, wt, _score) in enumerate(ranked, 1):
            show_recommendation(problem, wt, username, weaknesses, rank=i)

        # Open the top recommendation in the default browser and wait.
        top_slug = ranked[0][0]["titleSlug"]
        top_url = f"https://leetcode.com/problems/{top_slug}"
        webbrowser.open(top_url)
        console.print("\n[dim]Press [bold]Enter[/] to exit…[/]", end="")
        input()

    # Persist the recommendations to history so they aren't repeated.
    _cache.add_recommendations(username, [p["titleSlug"] for p, _, _ in ranked])


def main() -> None:
    app()


if __name__ == "__main__":
    main()
