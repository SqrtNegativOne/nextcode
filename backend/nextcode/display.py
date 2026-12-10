"""Rich terminal output for LeetFlash."""

from __future__ import annotations

import sys

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich import box

from .analysis import UserProfile, WeaknessTopic
from .curated import curated_list_names

# Force UTF-8 output on Windows so block chars (█░) render correctly.
# legacy_windows=False uses ANSI escapes instead of Win32 console API.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

console = Console(legacy_windows=False)

_DIVIDER = "━" * 42

_DIFFICULTY_COLORS = {
    "Easy":   "bright_green",
    "Medium": "yellow",
    "Hard":   "red",
}


# ---------------------------------------------------------------------------
# Header
# ---------------------------------------------------------------------------


def show_header(username: str, profile: UserProfile) -> None:
    total = profile.total_solved
    easy = profile.total_easy
    med = profile.total_medium
    hard = profile.total_hard

    name_part = f"  [bold cyan]LeetFlash[/] · [bold white]@{username}[/]"
    if profile.real_name:
        name_part += f"  [dim]({profile.real_name})[/]"

    solved_line = (
        f"Solved: [bold]{total}[/] total  "
        f"([bright_green]{easy} Easy[/] · "
        f"[yellow]{med} Medium[/] · "
        f"[red]{hard} Hard[/])"
    )

    content = Text.from_markup(f"{name_part}\n{solved_line}")
    console.print(Panel(content, box=box.HEAVY, border_style="cyan", padding=(0, 1)))


# ---------------------------------------------------------------------------
# Weakness Profile
# ---------------------------------------------------------------------------

_BAR_WIDTH = 10


def _bar(normalized: float) -> str:
    """Return a block-char bar representing skill 0..1."""
    filled = round(normalized * _BAR_WIDTH)
    empty = _BAR_WIDTH - filled
    return "█" * filled + "░" * empty


def _weakness_label(score: float, max_score: float) -> tuple[str, str]:
    """Return (label, color) for a weakness score."""
    ratio = score / max(max_score, 1.0)
    if ratio >= 0.7:
        return "HIGH", "red"
    elif ratio >= 0.4:
        return "MED", "yellow"
    else:
        return "LOW", "green"


def show_weakness_profile(topics: list[WeaknessTopic], top_n: int = 5) -> None:
    top = topics[:top_n]
    if not top:
        console.print("[dim]No topic data available.[/]")
        return

    max_score = top[0].weakness_score

    table = Table(box=None, show_header=False, padding=(0, 1))
    table.add_column(justify="right", width=3)
    table.add_column(width=24)
    table.add_column(width=12)
    table.add_column(width=6, justify="right")
    table.add_column(width=7)

    for i, topic in enumerate(top, 1):
        # skill_pct: invert weakness to show how "skilled" they are in that topic
        weakness_ratio = topic.weakness_score / max(max_score, 1.0)
        skill_ratio = 1.0 - weakness_ratio
        bar = _bar(skill_ratio)
        pct = int(skill_ratio * 100)

        label, color = _weakness_label(topic.weakness_score, max_score)

        bar_colored = f"[{'bright_green' if skill_ratio > 0.6 else 'yellow' if skill_ratio > 0.3 else 'red'}]{bar}[/]"

        table.add_row(
            f"[dim]{i}.[/]",
            f"[bold]{topic.display_name}[/]",
            bar_colored,
            f"[dim]{pct}%[/]",
            f"[{color}][{label}][/]",
        )

    panel = Panel(
        table,
        title="[bold]Weakness Profile[/]",
        border_style="yellow",
        box=box.HEAVY,
        padding=(0, 1),
    )
    console.print(panel)


# ---------------------------------------------------------------------------
# Recommendation
# ---------------------------------------------------------------------------


def show_recommendation(
    problem: dict,
    weakness_topic: WeaknessTopic,
    username: str,
    all_weaknesses: list[WeaknessTopic],
    rank: int = 1,
) -> None:
    slug = problem["titleSlug"]
    title = problem.get("title", slug)
    number = problem.get("questionFrontendId", "?")
    difficulty = problem.get("difficulty", "Medium")
    ac_rate = problem.get("acRate", 0.0)
    topic_name = weakness_topic.display_name
    curated = curated_list_names(slug)
    diff_color = _DIFFICULTY_COLORS.get(difficulty, "white")

    url = f"https://leetcode.com/problems/{slug}"

    # Build curated badges
    badges = "  ".join(f"[bright_cyan]{name} ✓[/]" for name in curated)
    if not badges:
        badges = "[dim]No curated list[/]"

    # Build why text
    why = _build_why(weakness_topic, all_weaknesses, curated)

    lines: list[str] = [
        f"  [bold white]#{number} · {title}[/]",
        f"  [{diff_color}]{difficulty}[/] · [dim]{topic_name}[/]",
        f"  Acceptance: [bold]{ac_rate:.1f}%[/]  ·  {badges}",
        f"  [link={url}][underline]{url}[/underline][/link]",
        "",
        f"  [dim italic]{why}[/]",
    ]

    lines.append(
        f"  [dim]Already solved this? nextcode {username} --mark-solved {slug}[/]"
    )
    content = "\n".join(lines)
    title = (
        "[bold green]Recommended Next Problem[/]"
        if rank == 1
        else f"[bold green]Recommendation #{rank}[/]"
    )
    panel = Panel(
        Text.from_markup(content),
        title=title,
        border_style="green",
        box=box.HEAVY,
        padding=(0, 0),
    )
    console.print(panel)


def _build_why(
    topic: WeaknessTopic,
    all_weaknesses: list[WeaknessTopic],
    curated: list[str],
) -> str:
    rank = next(
        (i + 1 for i, t in enumerate(all_weaknesses) if t.slug == topic.slug), 1
    )

    # Explain the topic weakness
    # Use total count (not just easy_solved) — some topics like DP only appear
    # in LeetCode's Hard tier, so easy_solved is 0 even for experienced users.
    total_solved = topic.easy_solved + topic.medium_solved + topic.hard_solved
    if total_solved == 0:
        topic_reason = f"{topic.display_name} is untouched — start with Easy."
    elif topic.medium_solved < topic.easy_solved * 0.4:
        topic_reason = (
            f"You've done {topic.easy_solved} Easy in {topic.display_name} "
            f"but only {topic.medium_solved} Medium. Time to level up."
        )
    else:
        topic_reason = (
            f"{topic.display_name} is your weakness #{rank} — "
            f"you're ready for Hard problems here."
        )

    # Explain curated membership
    if len(curated) >= 2:
        curated_reason = f"This problem appears in {len(curated)} curated lists ({', '.join(curated)}), making it very high-value."
    elif len(curated) == 1:
        curated_reason = f"This is a canonical {curated[0]} problem."
    else:
        curated_reason = "This problem matches your difficulty sweet spot."

    return f"{topic_reason} {curated_reason}"


# ---------------------------------------------------------------------------
# Error display
# ---------------------------------------------------------------------------


def show_error(message: str) -> None:
    console.print(Panel(
        f"[red bold]{message}[/]",
        title="[red]Error[/]",
        border_style="red",
        box=box.HEAVY,
    ))
