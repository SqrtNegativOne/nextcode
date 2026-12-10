"""Sync orchestrator and standalone CLI for NextCode SQLite history & catalog.

Usage:
    python -m nextcode.sync <username> --auth "<cookie or Copy-as-cURL>"
    python -m nextcode.sync <username>
    python -m nextcode.sync <username> --full
    python -m nextcode.sync <username> --catalog-only
    python -m nextcode.sync <username> --stats
"""

from __future__ import annotations

import json
import random
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

import typer
from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.progress import BarColumn, Progress, SpinnerColumn, TaskProgressColumn, TextColumn
from rich.table import Table

from .api import (
    AuthExpiredError,
    LeetCodeAPIError,
    RateLimitError,
    fetch_problem_catalog_page,
    fetch_problems_all_rest,
    fetch_submissions_page,
    fetch_user_progress_page,
    parse_auth_input,
)
from .db import NextCodeDB

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

console = Console(legacy_windows=False)

CATALOG_SYNC_USER = "__catalog__"
CATALOG_TTL_SECONDS = 7 * 24 * 3600  # 7 days
CATALOG_PAGE_SIZE = 100
SUBMISSIONS_PAGE_SIZE = 20
PROGRESS_PAGE_SIZE = 100


@dataclass
class CatalogSyncReport:
    total_problems: int
    fetched_count: int
    skipped: bool = False
    duration_seconds: float = 0.0
    warnings: list[str] = field(default_factory=list)


@dataclass
class SyncReport:
    username: str
    pages_fetched: int
    new_submissions: int
    total_submissions: int
    unique_solved: int
    unique_attempted: int
    progress_synced: int = 0
    earliest_timestamp: int | None = None
    latest_timestamp: int | None = None
    is_complete: bool = False
    stopped_early: bool = False
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def _polite_sleep(
    delay_seconds: float,
    sleep_fn: Callable[[float], None],
) -> None:
    if delay_seconds > 0:
        jittered = delay_seconds * random.uniform(0.8, 1.25)
        sleep_fn(jittered)


# ---------------------------------------------------------------------------
# Catalog Sync
# ---------------------------------------------------------------------------


def sync_problem_catalog(
    db: NextCodeDB,
    on_progress: Callable[[int, int], None] | None = None,
    force: bool = False,
    *,
    session_cookie: str | None = None,
    csrf_token: str | None = None,
    delay_seconds: float = 0.25,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> CatalogSyncReport:
    """Sync the full LeetCode problem catalog into SQLite.

    Skips fetching if a complete catalog sync ran within the last 7 days
    unless `force=True`.
    """
    t0 = time.monotonic()
    warnings: list[str] = []

    if not force:
        state = db.get_sync_state(CATALOG_SYNC_USER, "catalog")
        existing_count = db.get_problem_count()
        if (
            state
            and state["is_complete"]
            and existing_count > 0
            and (time.time() - state["last_sync_at"]) < CATALOG_TTL_SECONDS
        ):
            return CatalogSyncReport(
                total_problems=existing_count,
                fetched_count=0,
                skipped=True,
                duration_seconds=round(time.monotonic() - t0, 2),
            )

    skip = 0
    fetched = 0
    total = 0
    needs_rest_counts = False

    while True:
        page = fetch_problem_catalog_page(
            skip=skip,
            limit=CATALOG_PAGE_SIZE,
            sleep_fn=sleep_fn,
        )
        problems = page.get("problems") or []
        total = int(page.get("total") or total or len(problems))

        if problems:
            if any(p.get("total_accepted") is None for p in problems):
                needs_rest_counts = True
            db.upsert_problems(problems)
            fetched += len(problems)
            skip += len(problems)

        db.update_sync_state(
            CATALOG_SYNC_USER,
            "catalog",
            last_cursor=str(skip),
            total_synced=fetched,
            is_complete=False,
        )

        if on_progress:
            on_progress(fetched, total)

        if not page.get("has_more") or not problems:
            break

        _polite_sleep(delay_seconds, sleep_fn)

    # If the V2 fallback was used and lacked raw accept/submit counts, try merging /api/problems/all/
    if needs_rest_counts:
        try:
            rest_problems = fetch_problems_all_rest(
                session_cookie=session_cookie,
                csrf_token=csrf_token,
                sleep_fn=sleep_fn,
            )
            if rest_problems:
                db.upsert_problems(rest_problems)
        except LeetCodeAPIError as exc:
            warnings.append(f"Optional /api/problems/all/ count enrichment skipped: {exc}")

    final_count = db.get_problem_count()
    db.update_sync_state(
        CATALOG_SYNC_USER,
        "catalog",
        last_cursor=str(skip),
        total_synced=final_count,
        is_complete=True,
    )

    return CatalogSyncReport(
        total_problems=final_count,
        fetched_count=fetched,
        skipped=False,
        duration_seconds=round(time.monotonic() - t0, 2),
        warnings=warnings,
    )


# ---------------------------------------------------------------------------
# User Progress Sync
# ---------------------------------------------------------------------------


def sync_user_progress(
    db: NextCodeDB,
    username: str,
    session_cookie: str,
    csrf_token: str | None = None,
    *,
    delay_seconds: float = 0.25,
    on_progress: Callable[[int, int], None] | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> int:
    """Sync per-problem solved/attempted status into user_progress."""
    offset = 0
    synced = 0
    total = 0

    while True:
        page = fetch_user_progress_page(
            session_cookie=session_cookie,
            csrf_token=csrf_token,
            offset=offset,
            limit=PROGRESS_PAGE_SIZE,
            sleep_fn=sleep_fn,
        )
        items = page.get("items") or []
        total = int(page.get("total") or total or len(items))

        if items:
            db.upsert_user_progress(username, items)
            synced += len(items)
            offset += len(items)

        if on_progress:
            on_progress(synced, total)

        if not page.get("has_more") or not items:
            break

        _polite_sleep(delay_seconds, sleep_fn)

    db.update_sync_state(
        username,
        "progress",
        last_cursor=str(offset),
        total_synced=synced,
        is_complete=True,
    )
    return synced


# ---------------------------------------------------------------------------
# User Full / Incremental Submission History Sync
# ---------------------------------------------------------------------------


def _encode_cursor(offset: int, last_key: str) -> str:
    return json.dumps({"offset": offset, "last_key": last_key})


def _decode_cursor(raw: str | None) -> tuple[int, str]:
    if not raw:
        return 0, ""
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return int(parsed.get("offset", 0)), str(parsed.get("last_key", ""))
    except (ValueError, TypeError):
        pass
    return 0, ""


def sync_user_history(
    db: NextCodeDB,
    username: str,
    session_cookie: str,
    csrf_token: str | None = None,
    full_resync: bool = False,
    delay_seconds: float = 1.0,
    max_pages: int | None = None,
    on_progress: Callable[[int, int, int], None] | None = None,
    *,
    sleep_fn: Callable[[float], None] = time.sleep,
    sync_progress: bool = True,
) -> SyncReport:
    """Sync a user's timestamped submission history (and progress) into SQLite.

    - Saves every page immediately so interrupted syncs can resume cleanly.
    - Incremental mode (`full_resync=False` after a previous completed sync):
      starts at offset 0 and stops early once an entire page consists of
      already-known submission IDs.
    - Resume mode (`full_resync=False` after an interrupted incomplete sync):
      resumes from the saved cursor `(offset, last_key)`.
    - Full resync (`full_resync=True`): walks from offset 0 through all pages.
    """
    prev_state = db.get_sync_state(username, "submissions")
    was_complete = bool(prev_state and prev_state["is_complete"])
    incremental = (not full_resync) and was_complete

    if full_resync or incremental:
        offset = 0
        last_key = ""
    elif prev_state and not was_complete and prev_state.get("last_cursor"):
        offset, last_key = _decode_cursor(prev_state["last_cursor"])
    else:
        offset = 0
        last_key = ""

    pages_fetched = 0
    new_submissions = 0
    stopped_early = False
    completed = False
    warnings: list[str] = []
    errors: list[str] = []

    while True:
        if max_pages is not None and pages_fetched >= max_pages:
            break

        page = fetch_submissions_page(
            session_cookie=session_cookie,
            csrf_token=csrf_token,
            offset=offset,
            limit=SUBMISSIONS_PAGE_SIZE,
            last_key=last_key,
            question_slug="",
            sleep_fn=sleep_fn,
        )

        subs = page.get("submissions") or []
        pages_fetched += 1

        new_count = db.upsert_submissions(username, subs)
        new_submissions += new_count

        next_offset = offset + len(subs)
        next_last_key = str(page.get("last_key") or "")
        has_next = bool(page.get("has_next", False))

        total_in_db = len(db.get_known_submission_ids(username))

        # Incremental early stop: an entire non-empty page was already known
        if incremental and subs and new_count == 0:
            stopped_early = True
            completed = True
            db.update_sync_state(
                username,
                "submissions",
                last_cursor=_encode_cursor(0, ""),
                total_synced=total_in_db,
                is_complete=True,
            )
            if on_progress:
                on_progress(pages_fetched, new_submissions, total_in_db)
            break

        if not has_next or not subs:
            completed = True
            db.update_sync_state(
                username,
                "submissions",
                last_cursor=_encode_cursor(0, ""),
                total_synced=total_in_db,
                is_complete=True,
            )
            if on_progress:
                on_progress(pages_fetched, new_submissions, total_in_db)
            break

        # Persist checkpoint immediately so interruptions never lose progress
        offset = next_offset
        last_key = next_last_key
        db.update_sync_state(
            username,
            "submissions",
            last_cursor=_encode_cursor(offset, last_key),
            total_synced=total_in_db,
            is_complete=was_complete if incremental else False,
        )

        if on_progress:
            on_progress(pages_fetched, new_submissions, total_in_db)

        if max_pages is not None and pages_fetched >= max_pages:
            break

        _polite_sleep(delay_seconds, sleep_fn)

    progress_synced = 0
    if sync_progress:
        try:
            progress_synced = sync_user_progress(
                db,
                username,
                session_cookie,
                csrf_token,
                delay_seconds=min(delay_seconds, 0.3),
                sleep_fn=sleep_fn,
            )
        except AuthExpiredError:
            raise
        except LeetCodeAPIError as exc:
            warnings.append(f"Could not sync user_progress: {exc}")

    summary = db.get_history_summary(username)
    return SyncReport(
        username=username,
        pages_fetched=pages_fetched,
        new_submissions=new_submissions,
        total_submissions=summary["total_submissions"],
        unique_solved=summary["unique_solved"],
        unique_attempted=summary["unique_attempted"],
        progress_synced=progress_synced,
        earliest_timestamp=summary["earliest_timestamp"],
        latest_timestamp=summary["latest_timestamp"],
        is_complete=completed or (was_complete and incremental),
        stopped_early=stopped_early,
        warnings=warnings,
        errors=errors,
    )


# ---------------------------------------------------------------------------
# Rich formatting & standalone CLI
# ---------------------------------------------------------------------------


def _fmt_ts(ts: int | None) -> str:
    if not ts:
        return "—"
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _print_history_stats(db: NextCodeDB, username: str) -> None:
    summary = db.get_history_summary(username)
    catalog_count = db.get_problem_count()
    sub_state = db.get_sync_state(username, "submissions")

    lines = [
        f"  [bold cyan]NextCode History[/] · [bold white]@{username}[/]",
        f"  Submissions: [bold]{summary['total_submissions']}[/] total "
        f"([bright_green]{summary['accepted_count']} AC[/] · "
        f"[red]{summary['failed_count']} Failed[/])",
        f"  Problems:    [bold bright_green]{summary['unique_solved']}[/] solved · "
        f"[yellow]{summary['unique_attempted']}[/] attempted (unsolved)",
        f"  Date range:  {_fmt_ts(summary['earliest_timestamp'])}  ->  {_fmt_ts(summary['latest_timestamp'])}",
        f"  Catalog:     [bold]{catalog_count}[/] problems cached in SQLite",
    ]
    if sub_state:
        status_label = "[green]complete[/]" if sub_state["is_complete"] else "[yellow]in-progress (resumable)[/]"
        lines.append(
            f"  Sync state:  {status_label} (last synced {_fmt_ts(sub_state['last_sync_at'])})"
        )

    console.print(Panel("\n".join(lines), box=box.HEAVY, border_style="cyan", padding=(0, 1)))

    # Difficulty table
    diff_table = Table(title="Breakdown by Difficulty", box=box.SIMPLE_HEAVY)
    diff_table.add_column("Difficulty", style="bold")
    diff_table.add_column("Solved", justify="right", style="bright_green")
    diff_table.add_column("Attempted", justify="right", style="yellow")
    diff_table.add_column("Submissions", justify="right")
    diff_table.add_column("Accepted", justify="right")

    for diff_name in ("Easy", "Medium", "Hard", "Unknown"):
        stats = summary["by_difficulty"].get(diff_name)
        if not stats:
            continue
        if diff_name == "Unknown" and stats["solved"] == 0 and stats["attempted"] == 0:
            continue
        diff_table.add_row(
            diff_name,
            str(stats["solved"]),
            str(stats["attempted"]),
            str(stats["submissions"]),
            str(stats["accepted"]),
        )
    console.print(diff_table)

    # Top topics table
    by_topic = summary["by_topic"]
    if by_topic:
        top_topics = sorted(
            by_topic.items(),
            key=lambda kv: (kv[1]["solved"], kv[1]["submissions"]),
            reverse=True,
        )[:15]
        topic_table = Table(title="Top Topics (by Solved)", box=box.SIMPLE_HEAVY)
        topic_table.add_column("Topic", style="bold")
        topic_table.add_column("Solved", justify="right", style="bright_green")
        topic_table.add_column("Attempted", justify="right", style="yellow")
        topic_table.add_column("Submissions", justify="right")
        for slug, stats in top_topics:
            topic_table.add_row(
                slug,
                str(stats["solved"]),
                str(stats["attempted"]),
                str(stats["submissions"]),
            )
        console.print(topic_table)


sync_app = typer.Typer(
    add_completion=False,
    help="Sync LeetCode problem catalog and full user submission history into SQLite.",
)


@sync_app.command()
def run_sync(
    username: str = typer.Argument(..., help="LeetCode username"),
    auth: Optional[str] = typer.Option(
        None,
        "--auth",
        help="LEETCODE_SESSION token, Cookie header, Copy-as-cURL, PowerShell Invoke-WebRequest, or '-' to read from stdin",
    ),
    full: bool = typer.Option(False, "--full", help="Force full resync of all submissions (and catalog)"),
    catalog_only: bool = typer.Option(False, "--catalog-only", help="Only sync the LeetCode problem catalog"),
    stats: bool = typer.Option(False, "--stats", help="Show local SQLite sync statistics without network calls"),
    delay: float = typer.Option(1.0, "--delay", help="Polite delay in seconds between submission pages", min=0.0),
    max_pages: Optional[int] = typer.Option(None, "--max-pages", help="Limit submission pages fetched (for testing/partial runs)", min=1),
    db_path: Optional[Path] = typer.Option(None, "--db", help="Custom SQLite database path"),
) -> None:
    """Sync LeetCode catalog and/or user submission history into ~/.nextcode/nextcode.db."""
    with NextCodeDB(db_path=db_path) as db:
        if auth is not None:
            raw_auth = sys.stdin.read() if auth == "-" else auth
            parsed_session, parsed_csrf = parse_auth_input(raw_auth)
            if not parsed_session:
                console.print(
                    "[red bold]Could not extract LEETCODE_SESSION from --auth input.[/]\n"
                    "Pass either the raw LEETCODE_SESSION value, a Cookie header, or a browser 'Copy as cURL' snippet."
                )
                raise typer.Exit(1)
            db.save_credentials(username, parsed_session, parsed_csrf)
            csrf_note = " + csrftoken" if parsed_csrf else ""
            console.print(f"[green]Saved credentials (LEETCODE_SESSION{csrf_note}) for @{username}.[/]")

        if stats:
            _print_history_stats(db, username)
            return

        session_cookie, csrf_token = db.get_credentials(username)

        # 1. Sync catalog
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TaskProgressColumn(),
            console=console,
        ) as progress:
            cat_task = progress.add_task("[cyan]Syncing problem catalog…", total=None)

            def _on_cat_progress(fetched: int, total: int) -> None:
                progress.update(cat_task, completed=fetched, total=total or None)

            try:
                cat_report = sync_problem_catalog(
                    db,
                    on_progress=_on_cat_progress,
                    force=full or catalog_only,
                    session_cookie=session_cookie,
                    csrf_token=csrf_token,
                )
            except LeetCodeAPIError as exc:
                console.print(f"[red]Catalog sync failed: {exc}[/]")
                if catalog_only:
                    raise typer.Exit(1)
                cat_report = None

        if cat_report:
            if cat_report.skipped:
                console.print(
                    f"[dim]Catalog is fresh ({cat_report.total_problems} problems cached; use --full to refresh).[/]"
                )
            else:
                console.print(
                    f"[green]Catalog synced: {cat_report.total_problems} problems "
                    f"({cat_report.fetched_count} fetched in {cat_report.duration_seconds}s).[/]"
                )
            for w in cat_report.warnings:
                console.print(f"[yellow]Warning: {w}[/]")

        if catalog_only:
            return

        # 2. Sync user history
        if not session_cookie:
            console.print(
                Panel(
                    f"[yellow]No LEETCODE_SESSION credentials stored for @{username}.[/]\n\n"
                    "To sync your full submission history, open leetcode.com in your browser,\n"
                    "open DevTools -> Network -> right-click any graphql request -> Copy as cURL,\n"
                    "then run:\n\n"
                    f"  [bold]python -m nextcode.sync {username} --auth \"<paste cURL or cookie>\"[/]\n\n"
                    "Or pipe it via stdin:\n"
                    f"  [bold]Get-Clipboard | python -m nextcode.sync {username} --auth -[/]",
                    title="[yellow]Authentication Required[/]",
                    border_style="yellow",
                    box=box.HEAVY,
                )
            )
            raise typer.Exit(1)

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            hist_task = progress.add_task(f"[cyan]Syncing submissions for @{username}…", total=None)

            def _on_hist_progress(page_num: int, new_count: int, total_in_db: int) -> None:
                progress.update(
                    hist_task,
                    description=(
                        f"[cyan]Syncing @{username}… page {page_num} "
                        f"(+{new_count} new, {total_in_db} stored)"
                    ),
                )

            try:
                report = sync_user_history(
                    db,
                    username,
                    session_cookie,
                    csrf_token,
                    full_resync=full,
                    delay_seconds=delay,
                    max_pages=max_pages,
                    on_progress=_on_hist_progress,
                )
            except AuthExpiredError as exc:
                console.print(
                    f"[red bold]Authentication failed:[/] {exc}\n"
                    f"Refresh your cookie with: [bold]python -m nextcode.sync {username} --auth \"...\"[/]"
                )
                raise typer.Exit(1)
            except RateLimitError as exc:
                console.print(
                    f"[yellow bold]Rate limited by LeetCode:[/] {exc}\n"
                    "Progress so far has been saved — re-run the same command in a minute to resume."
                )
                raise typer.Exit(1)
            except LeetCodeAPIError as exc:
                console.print(f"[red]Sync interrupted: {exc}[/]\nSaved progress will resume on next run.")
                raise typer.Exit(1)

        early_note = " (incremental early stop)" if report.stopped_early else ""
        console.print(
            f"[green]Synced {report.pages_fetched} page(s){early_note}: "
            f"+{report.new_submissions} new submissions, "
            f"{report.progress_synced} progress records.[/]"
        )
        for w in report.warnings:
            console.print(f"[yellow]Warning: {w}[/]")

        _print_history_stats(db, username)


def main() -> None:
    sync_app()


if __name__ == "__main__":
    main()
