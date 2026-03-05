"""LeetFlash CLI entry point.

Usage:
    leetflash <username>
    python -m leetflash <username>
"""

from __future__ import annotations

import sys
from typing import Optional

import typer
from rich.console import Console

from .api import (
    fetch_candidate_problems,
    fetch_recent_submissions,
    fetch_user_stats,
    LeetCodeAPIError,
    ProfileNotFoundError,
)
from .analysis import parse_user_profile, score_weaknesses
from .curated import get_curated_score
from .display import show_error, show_header, show_recommendation, show_weakness_profile

app = typer.Typer(add_completion=False, help="Weakness-based LeetCode problem recommender.")
console = Console()

# How many top-weak topics to search for candidates
_TOP_TOPICS = 3
# Max candidates to fetch per topic from LeetCode
_CANDIDATES_PER_TOPIC = 30


def _score_candidate(problem: dict, solved_slugs: set[str]) -> int:
    """Return a composite score for a candidate problem (higher = better pick)."""
    slug = problem.get("titleSlug", "")
    score = 0

    # Curated list membership
    score += get_curated_score(slug)

    # Acceptance rate sweet spot: 40–70% is ideal practice difficulty
    ac = problem.get("acRate", 0.0)
    if 40.0 <= ac <= 70.0:
        score += 10

    # Penalise already-solved problems heavily (don't recommend them)
    if slug in solved_slugs:
        score -= 200

    return score


@app.command()
def recommend(
    username: str = typer.Argument(..., help="LeetCode username (public profile)"),
    top: int = typer.Option(5, "--top", "-t", help="Number of weakness topics to display"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Show extra debug info"),
) -> None:
    """Analyse @username's LeetCode profile and recommend the single best next problem."""

    # ------------------------------------------------------------------
    # 1. Fetch user data
    # ------------------------------------------------------------------
    with console.status(f"[cyan]Fetching profile for @{username}…[/]"):
        try:
            raw_user = fetch_user_stats(username)
        except ProfileNotFoundError as e:
            show_error(f"User not found: {e}")
            raise typer.Exit(1)
        except LeetCodeAPIError as e:
            show_error(f"Could not reach LeetCode: {e}")
            raise typer.Exit(1)

    with console.status("[cyan]Fetching recent submissions…[/]"):
        recent_subs = fetch_recent_submissions(username, limit=20)

    # ------------------------------------------------------------------
    # 2. Parse & score weaknesses
    # ------------------------------------------------------------------
    profile = parse_user_profile(raw_user)

    if profile.total_solved == 0:
        show_header(username, profile)
        console.print(
            "[yellow]No accepted submissions found. Start anywhere — "
            "try [bold]Two Sum[/] (Easy) to get going![/]"
        )
        raise typer.Exit(0)

    weaknesses = score_weaknesses(profile, recent_subs)

    # ------------------------------------------------------------------
    # 3. Display header + weakness profile
    # ------------------------------------------------------------------
    show_header(username, profile)
    show_weakness_profile(weaknesses, top_n=top)

    # ------------------------------------------------------------------
    # 4. Find the best candidate problem
    # ------------------------------------------------------------------
    # Collect slugs the user has already solved (from recent subs as proxy;
    # full solved list requires auth, so we use what we have)
    solved_slugs: set[str] = {s["titleSlug"] for s in recent_subs}

    best_problem: Optional[dict] = None
    best_topic = None
    best_score = -9999

    top_topics = weaknesses[:_TOP_TOPICS]

    with console.status("[cyan]Finding the best problem…[/]"):
        for topic in top_topics:
            candidates = fetch_candidate_problems(
                topic_slug=topic.slug,
                difficulty=topic.recommended_difficulty,
                limit=_CANDIDATES_PER_TOPIC,
            )

            if not candidates and topic.recommended_difficulty != "EASY":
                # Fall back to one difficulty lower if no results
                fallback = {"HARD": "MEDIUM", "MEDIUM": "EASY"}.get(
                    topic.recommended_difficulty, "EASY"
                )
                candidates = fetch_candidate_problems(
                    topic_slug=topic.slug,
                    difficulty=fallback,
                    limit=_CANDIDATES_PER_TOPIC,
                )

            for problem in candidates:
                s = _score_candidate(problem, solved_slugs)
                # Boost score by how high the topic ranks in weakness
                topic_rank_bonus = (len(weaknesses) - weaknesses.index(topic)) * 2
                total = s + topic_rank_bonus

                if verbose:
                    console.print(
                        f"  [dim]{problem.get('titleSlug')} "
                        f"({topic.slug}) score={total}[/]"
                    )

                if total > best_score:
                    best_score = total
                    best_problem = problem
                    best_topic = topic

    # ------------------------------------------------------------------
    # 5. Display recommendation
    # ------------------------------------------------------------------
    if best_problem is None:
        console.print(
            "[yellow]Could not find a good candidate problem via the API. "
            "LeetCode may be rate-limiting or the topic has no public problems.[/]\n"
            "Tip: try again in a minute, or run with [bold]--verbose[/] to debug."
        )
        raise typer.Exit(1)

    show_recommendation(best_problem, best_topic, username, weaknesses)


def main() -> None:
    app()


if __name__ == "__main__":
    main()
