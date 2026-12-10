"""SQLite storage layer for NextCode.

Stores the full LeetCode problem catalog, timestamped user submission history,
per-problem progress status, authentication credentials, and incremental sync
checkpoints in ~/.nextcode/nextcode.db (configurable for tests).
"""

from __future__ import annotations

import json
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

DEFAULT_DB_PATH = Path.home() / ".nextcode" / "nextcode.db"
DEFAULT_LEGACY_CACHE_PATH = Path.home() / ".nextcode" / "cache.json"

SCHEMA_VERSION = 2

_SCHEMA_V1 = """
CREATE TABLE IF NOT EXISTS problems (
    slug TEXT PRIMARY KEY,
    frontend_id TEXT,
    title TEXT NOT NULL,
    difficulty TEXT NOT NULL,
    ac_rate REAL,
    total_accepted INTEGER,
    total_submitted INTEGER,
    likes INTEGER,
    dislikes INTEGER,
    paid_only INTEGER NOT NULL DEFAULT 0,
    topic_tags TEXT NOT NULL DEFAULT '[]',
    similar_questions TEXT,
    updated_at INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_problems_difficulty
    ON problems(difficulty);

CREATE TABLE IF NOT EXISTS submissions (
    id TEXT PRIMARY KEY,
    username TEXT NOT NULL,
    title_slug TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    status_display TEXT NOT NULL DEFAULT '',
    lang TEXT NOT NULL DEFAULT '',
    runtime TEXT NOT NULL DEFAULT '',
    memory TEXT NOT NULL DEFAULT '',
    timestamp INTEGER NOT NULL,
    url TEXT NOT NULL DEFAULT '',
    is_accepted INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_submissions_user_ts
    ON submissions(username, timestamp DESC);

CREATE INDEX IF NOT EXISTS idx_submissions_user_slug
    ON submissions(username, title_slug);

CREATE TABLE IF NOT EXISTS user_progress (
    username TEXT NOT NULL,
    title_slug TEXT NOT NULL,
    status TEXT NOT NULL,
    num_submitted INTEGER NOT NULL DEFAULT 0,
    last_submitted_at INTEGER,
    updated_at INTEGER NOT NULL,
    PRIMARY KEY (username, title_slug)
);

CREATE INDEX IF NOT EXISTS idx_user_progress_user_status
    ON user_progress(username, status);

CREATE TABLE IF NOT EXISTS credentials (
    username TEXT PRIMARY KEY,
    leetcode_session TEXT,
    csrf_token TEXT,
    updated_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS sync_state (
    username TEXT NOT NULL,
    sync_type TEXT NOT NULL,
    last_sync_at INTEGER NOT NULL,
    last_cursor TEXT,
    total_synced INTEGER NOT NULL DEFAULT 0,
    is_complete INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (username, sync_type)
);
"""

_SCHEMA_V2 = """
CREATE TABLE IF NOT EXISTS zerotrac_ratings (
    slug TEXT PRIMARY KEY,
    rating REAL NOT NULL,
    contest_slug TEXT,
    problem_index TEXT,
    updated_at REAL
);

CREATE TABLE IF NOT EXISTS company_frequencies (
    company TEXT NOT NULL,
    window TEXT NOT NULL,
    slug TEXT NOT NULL,
    frequency REAL NOT NULL,
    updated_at REAL,
    PRIMARY KEY (company, window, slug)
);

CREATE INDEX IF NOT EXISTS idx_company_freq_slug
    ON company_frequencies(slug);

CREATE INDEX IF NOT EXISTS idx_company_freq_company_window
    ON company_frequencies(company, window);

CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL,
    slug TEXT NOT NULL,
    grade INTEGER NOT NULL,
    reviewed_at REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_reviews_user_slug_ts
    ON reviews(username, slug, reviewed_at);

CREATE TABLE IF NOT EXISTS pins (
    username TEXT NOT NULL,
    slug TEXT NOT NULL,
    pinned_at REAL NOT NULL,
    PRIMARY KEY (username, slug)
);

CREATE TABLE IF NOT EXISTS notes (
    username TEXT NOT NULL,
    slug TEXT NOT NULL,
    approach TEXT,
    complexity TEXT,
    gotchas TEXT,
    updated_at REAL NOT NULL,
    PRIMARY KEY (username, slug)
);

CREATE TABLE IF NOT EXISTS app_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def _normalize_difficulty(diff: Any) -> str:
    if isinstance(diff, int):
        return {1: "Easy", 2: "Medium", 3: "Hard"}.get(diff, "Unknown")
    s = str(diff or "").strip().lower()
    if s == "easy":
        return "Easy"
    if s == "medium":
        return "Medium"
    if s == "hard":
        return "Hard"
    return str(diff).strip() or "Unknown"


def _normalize_topic_tags(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            return []
    if not isinstance(raw, list):
        return []
    slugs: list[str] = []
    for item in raw:
        if isinstance(item, str) and item:
            slugs.append(item)
        elif isinstance(item, dict):
            slug = item.get("slug") or item.get("tagSlug")
            if slug:
                slugs.append(str(slug))
    return slugs


def _normalize_similar_questions(raw: Any) -> list[str] | None:
    if raw is None:
        return None
    if isinstance(raw, str):
        raw_s = raw.strip()
        if not raw_s:
            return None
        try:
            raw = json.loads(raw_s)
        except json.JSONDecodeError:
            return None
    if not isinstance(raw, list):
        return None
    slugs: list[str] = []
    for item in raw:
        if isinstance(item, str) and item:
            slugs.append(item)
        elif isinstance(item, dict):
            slug = item.get("titleSlug") or item.get("slug")
            if slug:
                slugs.append(str(slug))
    return slugs


def _normalize_progress_status(raw: Any) -> str:
    s = str(raw or "").strip().upper()
    if s in {"AC", "SOLVED", "ACCEPTED"}:
        return "AC"
    if s in {"ATTEMPTED", "NOTAC", "TRIED"}:
        return "ATTEMPTED"
    return "NOT_STARTED"


def _parse_timestamp(value: Any) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return int(value)
    s = str(value).strip()
    if s.isdigit():
        return int(s)
    try:
        # Handle ISO-8601 strings such as "2024-05-01T12:34:56Z"
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp())
    except ValueError:
        return None


class NextCodeDB:
    """SQLite persistence layer for NextCode."""

    def __init__(
        self,
        db_path: Path | str | None = None,
        *,
        legacy_cache_path: Path | str | None = None,
    ) -> None:
        if db_path is None:
            self.db_path: Path | str = DEFAULT_DB_PATH
        elif str(db_path) == ":memory:":
            self.db_path = ":memory:"
        else:
            self.db_path = Path(db_path)

        if legacy_cache_path is None:
            self.legacy_cache_path: Path | None = DEFAULT_LEGACY_CACHE_PATH
        else:
            self.legacy_cache_path = Path(legacy_cache_path)

        if isinstance(self.db_path, Path):
            self.db_path.parent.mkdir(parents=True, exist_ok=True)

        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._configure_connection()
        self._migrate()

    def _configure_connection(self) -> None:
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.execute("PRAGMA foreign_keys=ON;")
        self._conn.execute("PRAGMA busy_timeout=5000;")

    @property
    def schema_version(self) -> int:
        row = self._conn.execute("PRAGMA user_version;").fetchone()
        return int(row[0]) if row else 0

    def _migrate(self) -> None:
        current = self.schema_version
        if current < 1:
            with self._conn:
                self._conn.executescript(_SCHEMA_V1)
                self._conn.execute("PRAGMA user_version = 1;")
            current = 1
        if current < 2:
            with self._conn:
                self._conn.executescript(_SCHEMA_V2)
                self._conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION};")

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> NextCodeDB:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Problems catalog
    # ------------------------------------------------------------------

    def upsert_problems(self, problems: Iterable[dict[str, Any]]) -> int:
        """Insert or update problem metadata rows. Returns number of rows processed."""
        now = int(time.time())
        rows: list[tuple[Any, ...]] = []
        for p in problems:
            slug = p.get("slug") or p.get("titleSlug") or p.get("title_slug")
            if not slug:
                continue
            frontend_id = (
                p.get("frontend_id")
                if p.get("frontend_id") is not None
                else p.get("questionFrontendId")
            )
            if frontend_id is not None:
                frontend_id = str(frontend_id)
            title = str(p.get("title") or slug)
            difficulty = _normalize_difficulty(p.get("difficulty"))
            ac_rate = p.get("ac_rate") if "ac_rate" in p else p.get("acRate")
            if ac_rate is not None:
                ac_rate = float(ac_rate)
            total_accepted = p.get("total_accepted")
            total_submitted = p.get("total_submitted")
            likes = p.get("likes")
            dislikes = p.get("dislikes")
            paid_only = int(bool(p.get("paid_only") if "paid_only" in p else p.get("paidOnly", False)))

            raw_tags = p.get("topic_tags") if "topic_tags" in p else p.get("topicTags")
            tags_json = json.dumps(_normalize_topic_tags(raw_tags)) if raw_tags is not None else None

            raw_similar = (
                p.get("similar_questions")
                if "similar_questions" in p
                else p.get("similarQuestions")
            )
            similar_list = _normalize_similar_questions(raw_similar)
            similar_json = json.dumps(similar_list) if similar_list is not None else None

            rows.append((
                str(slug),
                frontend_id,
                title,
                difficulty,
                ac_rate,
                int(total_accepted) if total_accepted is not None else None,
                int(total_submitted) if total_submitted is not None else None,
                int(likes) if likes is not None else None,
                int(dislikes) if dislikes is not None else None,
                paid_only,
                tags_json if tags_json is not None else "[]",
                similar_json,
                int(p.get("updated_at") or now),
            ))

        if not rows:
            return 0

        sql = """
        INSERT INTO problems (
            slug, frontend_id, title, difficulty, ac_rate,
            total_accepted, total_submitted, likes, dislikes,
            paid_only, topic_tags, similar_questions, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(slug) DO UPDATE SET
            frontend_id = COALESCE(excluded.frontend_id, problems.frontend_id),
            title = CASE WHEN excluded.title != '' THEN excluded.title ELSE problems.title END,
            difficulty = CASE WHEN excluded.difficulty != 'Unknown' THEN excluded.difficulty ELSE problems.difficulty END,
            ac_rate = COALESCE(excluded.ac_rate, problems.ac_rate),
            total_accepted = COALESCE(excluded.total_accepted, problems.total_accepted),
            total_submitted = COALESCE(excluded.total_submitted, problems.total_submitted),
            likes = COALESCE(excluded.likes, problems.likes),
            dislikes = COALESCE(excluded.dislikes, problems.dislikes),
            paid_only = excluded.paid_only,
            topic_tags = CASE WHEN excluded.topic_tags != '[]' OR problems.topic_tags = '[]'
                              THEN excluded.topic_tags ELSE problems.topic_tags END,
            similar_questions = COALESCE(excluded.similar_questions, problems.similar_questions),
            updated_at = excluded.updated_at
        """
        with self._conn:
            self._conn.executemany(sql, rows)
        return len(rows)

    def get_problem(self, slug: str) -> dict[str, Any] | None:
        row = self._conn.execute("SELECT * FROM problems WHERE slug = ?", (slug,)).fetchone()
        return self._row_to_problem(row) if row else None

    def get_all_problems(self) -> list[dict[str, Any]]:
        rows = self._conn.execute("SELECT * FROM problems ORDER BY slug").fetchall()
        return [self._row_to_problem(r) for r in rows]

    def get_problem_count(self) -> int:
        row = self._conn.execute("SELECT COUNT(*) FROM problems").fetchone()
        return int(row[0]) if row else 0

    @staticmethod
    def _row_to_problem(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["paid_only"] = bool(d["paid_only"])
        try:
            d["topic_tags"] = json.loads(d["topic_tags"]) if d["topic_tags"] else []
        except json.JSONDecodeError:
            d["topic_tags"] = []
        if d["similar_questions"] is not None:
            try:
                d["similar_questions"] = json.loads(d["similar_questions"])
            except json.JSONDecodeError:
                d["similar_questions"] = None
        return d

    # ------------------------------------------------------------------
    # Submissions
    # ------------------------------------------------------------------

    def upsert_submissions(self, username: str, submissions: Iterable[dict[str, Any]]) -> int:
        """Upsert submissions for a user and return count of newly inserted rows."""
        normalized: list[tuple[Any, ...]] = []
        seen_in_batch: set[str] = set()
        for sub in submissions:
            raw_id = sub.get("id")
            if raw_id is None or str(raw_id).strip() == "":
                continue
            sub_id = str(raw_id).strip()
            if sub_id in seen_in_batch:
                continue
            seen_in_batch.add(sub_id)

            slug = str(sub.get("title_slug") or sub.get("titleSlug") or "")
            title = str(sub.get("title") or slug)
            status_display = str(sub.get("status_display") or sub.get("statusDisplay") or "")
            lang = str(sub.get("lang") or "")
            runtime = str(sub.get("runtime") or "")
            memory = str(sub.get("memory") or "")
            ts = _parse_timestamp(sub.get("timestamp")) or 0
            url = str(sub.get("url") or "")
            if "is_accepted" in sub:
                is_accepted = int(bool(sub["is_accepted"]))
            else:
                is_accepted = int(status_display.strip().lower() == "accepted")

            normalized.append((
                sub_id,
                username,
                slug,
                title,
                status_display,
                lang,
                runtime,
                memory,
                ts,
                url,
                is_accepted,
            ))

        if not normalized:
            return 0

        # Identify which IDs already exist so we return the exact newly-inserted count.
        batch_ids = [r[0] for r in normalized]
        existing_ids: set[str] = set()
        chunk_size = 500
        for i in range(0, len(batch_ids), chunk_size):
            chunk = batch_ids[i : i + chunk_size]
            placeholders = ",".join("?" for _ in chunk)
            rows = self._conn.execute(
                f"SELECT id FROM submissions WHERE id IN ({placeholders})",
                chunk,
            ).fetchall()
            existing_ids.update(str(r[0]) for r in rows)

        new_count = sum(1 for sub_id in batch_ids if sub_id not in existing_ids)

        sql = """
        INSERT INTO submissions (
            id, username, title_slug, title, status_display,
            lang, runtime, memory, timestamp, url, is_accepted
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            username = excluded.username,
            title_slug = excluded.title_slug,
            title = excluded.title,
            status_display = excluded.status_display,
            lang = excluded.lang,
            runtime = excluded.runtime,
            memory = excluded.memory,
            timestamp = excluded.timestamp,
            url = excluded.url,
            is_accepted = excluded.is_accepted
        """
        with self._conn:
            self._conn.executemany(sql, normalized)

        return new_count

    def get_known_submission_ids(self, username: str) -> set[str]:
        rows = self._conn.execute(
            "SELECT id FROM submissions WHERE username = ?",
            (username,),
        ).fetchall()
        return {str(r[0]) for r in rows}

    def has_submission(self, username: str, sub_id: str | int) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM submissions WHERE username = ? AND id = ? LIMIT 1",
            (username, str(sub_id)),
        ).fetchone()
        return row is not None

    def get_submissions(
        self,
        username: str,
        slug: str | None = None,
        accepted_only: bool = False,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        clauses = ["username = ?"]
        params: list[Any] = [username]
        if slug is not None:
            clauses.append("title_slug = ?")
            params.append(slug)
        if accepted_only:
            clauses.append("is_accepted = 1")

        sql = f"SELECT * FROM submissions WHERE {' AND '.join(clauses)} ORDER BY timestamp DESC, id DESC"
        if limit is not None:
            sql += " LIMIT ?"
            params.append(int(limit))

        rows = self._conn.execute(sql, params).fetchall()
        result: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            d["is_accepted"] = bool(d["is_accepted"])
            result.append(d)
        return result

    # ------------------------------------------------------------------
    # User progress
    # ------------------------------------------------------------------

    def upsert_user_progress(self, username: str, items: Iterable[dict[str, Any]]) -> int:
        """Upsert per-problem progress rows for a user. Returns rows processed."""
        now = int(time.time())
        rows: list[tuple[Any, ...]] = []
        for item in items:
            slug = item.get("title_slug") or item.get("titleSlug") or item.get("slug")
            if not slug:
                continue
            status = _normalize_progress_status(
                item.get("status") if "status" in item else item.get("questionStatus")
            )
            num_submitted = item.get("num_submitted")
            if num_submitted is None:
                num_submitted = item.get("numSubmitted", 0)
            last_sub = _parse_timestamp(
                item.get("last_submitted_at")
                if "last_submitted_at" in item
                else item.get("lastSubmittedAt")
            )
            rows.append((
                username,
                str(slug),
                status,
                int(num_submitted or 0),
                last_sub,
                int(item.get("updated_at") or now),
            ))

        if not rows:
            return 0

        sql = """
        INSERT INTO user_progress (
            username, title_slug, status, num_submitted, last_submitted_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(username, title_slug) DO UPDATE SET
            status = excluded.status,
            num_submitted = MAX(excluded.num_submitted, user_progress.num_submitted),
            last_submitted_at = COALESCE(excluded.last_submitted_at, user_progress.last_submitted_at),
            updated_at = excluded.updated_at
        """
        with self._conn:
            self._conn.executemany(sql, rows)
        return len(rows)

    def get_user_progress(
        self,
        username: str,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        if status is not None:
            rows = self._conn.execute(
                "SELECT * FROM user_progress WHERE username = ? AND status = ? ORDER BY title_slug",
                (username, _normalize_progress_status(status)),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM user_progress WHERE username = ? ORDER BY title_slug",
                (username,),
            ).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # History summary
    # ------------------------------------------------------------------

    def get_history_summary(self, username: str) -> dict[str, Any]:
        """Compute comprehensive submission and progress summary joined with problems."""
        agg = self._conn.execute(
            """
            SELECT
                COUNT(*) AS total_submissions,
                COALESCE(SUM(CASE WHEN is_accepted = 1 THEN 1 ELSE 0 END), 0) AS accepted_count,
                COALESCE(SUM(CASE WHEN is_accepted = 0 THEN 1 ELSE 0 END), 0) AS failed_count,
                MIN(timestamp) AS earliest_timestamp,
                MAX(timestamp) AS latest_timestamp
            FROM submissions
            WHERE username = ?
            """,
            (username,),
        ).fetchone()

        total_submissions = int(agg["total_submissions"])
        accepted_count = int(agg["accepted_count"])
        failed_count = int(agg["failed_count"])
        earliest_ts = int(agg["earliest_timestamp"]) if agg["earliest_timestamp"] is not None else None
        latest_ts = int(agg["latest_timestamp"]) if agg["latest_timestamp"] is not None else None

        # Gather solved and attempted slugs across both submissions and user_progress
        sub_slug_rows = self._conn.execute(
            """
            SELECT
                title_slug,
                COUNT(*) AS sub_count,
                SUM(CASE WHEN is_accepted = 1 THEN 1 ELSE 0 END) AS ac_count
            FROM submissions
            WHERE username = ?
            GROUP BY title_slug
            """,
            (username,),
        ).fetchall()

        sub_stats_by_slug: dict[str, tuple[int, int]] = {}
        solved_slugs: set[str] = set()
        touched_slugs: set[str] = set()

        for r in sub_slug_rows:
            slug = str(r["title_slug"])
            sub_count = int(r["sub_count"])
            ac_count = int(r["ac_count"])
            sub_stats_by_slug[slug] = (sub_count, ac_count)
            touched_slugs.add(slug)
            if ac_count > 0:
                solved_slugs.add(slug)

        prog_rows = self._conn.execute(
            "SELECT title_slug, status FROM user_progress WHERE username = ?",
            (username,),
        ).fetchall()
        for r in prog_rows:
            slug = str(r["title_slug"])
            status = str(r["status"])
            if status == "AC":
                solved_slugs.add(slug)
                touched_slugs.add(slug)
            elif status == "ATTEMPTED":
                touched_slugs.add(slug)

        attempted_only_slugs = touched_slugs - solved_slugs

        # Load matching problem metadata (difficulty + topic_tags) for all touched slugs
        problem_meta: dict[str, tuple[str, list[str]]] = {}
        touched_list = list(touched_slugs)
        chunk_size = 500
        for i in range(0, len(touched_list), chunk_size):
            chunk = touched_list[i : i + chunk_size]
            placeholders = ",".join("?" for _ in chunk)
            p_rows = self._conn.execute(
                f"SELECT slug, difficulty, topic_tags FROM problems WHERE slug IN ({placeholders})",
                chunk,
            ).fetchall()
            for pr in p_rows:
                try:
                    tags = json.loads(pr["topic_tags"]) if pr["topic_tags"] else []
                except json.JSONDecodeError:
                    tags = []
                problem_meta[str(pr["slug"])] = (str(pr["difficulty"] or "Unknown"), tags)

        by_difficulty: dict[str, dict[str, int]] = {
            "Easy": {"solved": 0, "attempted": 0, "submissions": 0, "accepted": 0},
            "Medium": {"solved": 0, "attempted": 0, "submissions": 0, "accepted": 0},
            "Hard": {"solved": 0, "attempted": 0, "submissions": 0, "accepted": 0},
        }
        by_topic: dict[str, dict[str, int]] = {}

        for slug in touched_slugs:
            diff, tags = problem_meta.get(slug, ("Unknown", []))
            if diff not in by_difficulty:
                by_difficulty[diff] = {"solved": 0, "attempted": 0, "submissions": 0, "accepted": 0}
            is_solved = slug in solved_slugs
            sub_count, ac_count = sub_stats_by_slug.get(slug, (0, 0))

            if is_solved:
                by_difficulty[diff]["solved"] += 1
            else:
                by_difficulty[diff]["attempted"] += 1
            by_difficulty[diff]["submissions"] += sub_count
            by_difficulty[diff]["accepted"] += ac_count

            for tag in tags:
                bucket = by_topic.setdefault(
                    tag,
                    {"solved": 0, "attempted": 0, "submissions": 0, "accepted": 0},
                )
                if is_solved:
                    bucket["solved"] += 1
                else:
                    bucket["attempted"] += 1
                bucket["submissions"] += sub_count
                bucket["accepted"] += ac_count

        return {
            "username": username,
            "total_submissions": total_submissions,
            "accepted_count": accepted_count,
            "failed_count": failed_count,
            "unique_solved": len(solved_slugs),
            "unique_attempted": len(attempted_only_slugs),
            "unique_touched": len(touched_slugs),
            "earliest_timestamp": earliest_ts,
            "latest_timestamp": latest_ts,
            "by_difficulty": by_difficulty,
            "by_topic": by_topic,
        }

    # ------------------------------------------------------------------
    # Credentials (with legacy cache.json auto-import)
    # ------------------------------------------------------------------

    def save_credentials(
        self,
        username: str,
        session: str | None,
        csrf: str | None = None,
    ) -> None:
        now = int(time.time())
        sql = """
        INSERT INTO credentials (username, leetcode_session, csrf_token, updated_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(username) DO UPDATE SET
            leetcode_session = COALESCE(excluded.leetcode_session, credentials.leetcode_session),
            csrf_token = COALESCE(excluded.csrf_token, credentials.csrf_token),
            updated_at = excluded.updated_at
        """
        with self._conn:
            self._conn.execute(sql, (username, session, csrf, now))

    def get_credentials(self, username: str) -> tuple[str | None, str | None]:
        row = self._conn.execute(
            "SELECT leetcode_session, csrf_token FROM credentials WHERE username = ?",
            (username,),
        ).fetchone()
        if row and row["leetcode_session"]:
            return row["leetcode_session"], row["csrf_token"]

        # Auto-import legacy LEETCODE_SESSION from ~/.nextcode/cache.json if present
        legacy_session = self._read_legacy_session(username)
        if legacy_session:
            csrf = row["csrf_token"] if row else None
            self.save_credentials(username, legacy_session, csrf)
            return legacy_session, csrf

        if row:
            return row["leetcode_session"], row["csrf_token"]
        return None, None

    def _read_legacy_session(self, username: str) -> str | None:
        if self.legacy_cache_path is None or not self.legacy_cache_path.exists():
            return None
        try:
            data = json.loads(self.legacy_cache_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        cookie = data.get("session_cookies", {}).get(username)
        return str(cookie).strip() if cookie else None

    # ------------------------------------------------------------------
    # Sync state
    # ------------------------------------------------------------------

    def get_sync_state(self, username: str, sync_type: str) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT * FROM sync_state WHERE username = ? AND sync_type = ?",
            (username, sync_type),
        ).fetchone()
        if not row:
            return None
        d = dict(row)
        d["is_complete"] = bool(d["is_complete"])
        return d

    def update_sync_state(
        self,
        username: str,
        sync_type: str,
        *,
        last_cursor: str | None = None,
        total_synced: int = 0,
        is_complete: bool = False,
        last_sync_at: int | None = None,
    ) -> None:
        now = int(last_sync_at if last_sync_at is not None else time.time())
        sql = """
        INSERT INTO sync_state (
            username, sync_type, last_sync_at, last_cursor, total_synced, is_complete
        ) VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(username, sync_type) DO UPDATE SET
            last_sync_at = excluded.last_sync_at,
            last_cursor = excluded.last_cursor,
            total_synced = excluded.total_synced,
            is_complete = excluded.is_complete
        """
        with self._conn:
            self._conn.execute(
                sql,
                (username, sync_type, now, last_cursor, int(total_synced), int(bool(is_complete))),
            )

    # ------------------------------------------------------------------
    # Zerotrac ratings (v2)
    # ------------------------------------------------------------------

    def upsert_zerotrac_ratings(self, rows: Iterable[dict[str, Any]]) -> int:
        """Upsert Zerotrac contest difficulty ratings. Returns count processed."""
        now = time.time()
        batch: list[tuple[Any, ...]] = []
        for item in rows:
            slug = str(item.get("slug") or item.get("TitleSlug") or "").strip()
            raw_rating = item.get("rating") if "rating" in item else item.get("Rating")
            if not slug or raw_rating is None:
                continue
            try:
                rating = float(raw_rating)
            except (TypeError, ValueError):
                continue
            contest_slug = item.get("contest_slug") or item.get("ContestSlug")
            problem_index = item.get("problem_index") or item.get("ProblemIndex")
            updated_at = float(item.get("updated_at") or now)
            batch.append((
                slug,
                rating,
                str(contest_slug) if contest_slug is not None else None,
                str(problem_index) if problem_index is not None else None,
                updated_at,
            ))

        if not batch:
            return 0

        sql = """
        INSERT INTO zerotrac_ratings (slug, rating, contest_slug, problem_index, updated_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(slug) DO UPDATE SET
            rating = excluded.rating,
            contest_slug = COALESCE(excluded.contest_slug, zerotrac_ratings.contest_slug),
            problem_index = COALESCE(excluded.problem_index, zerotrac_ratings.problem_index),
            updated_at = excluded.updated_at
        """
        with self._conn:
            self._conn.executemany(sql, batch)
        return len(batch)

    def get_zerotrac_map(self) -> dict[str, float]:
        rows = self._conn.execute("SELECT slug, rating FROM zerotrac_ratings").fetchall()
        return {str(r["slug"]): float(r["rating"]) for r in rows}

    def get_zerotrac_count(self) -> int:
        row = self._conn.execute("SELECT COUNT(*) FROM zerotrac_ratings").fetchone()
        return int(row[0]) if row else 0

    # ------------------------------------------------------------------
    # Company frequencies (v2)
    # ------------------------------------------------------------------

    def upsert_company_frequencies(self, rows: Iterable[dict[str, Any]]) -> int:
        """Upsert company frequency rows. Returns count processed."""
        now = time.time()
        batch: list[tuple[Any, ...]] = []
        for item in rows:
            company = str(item.get("company") or "").strip()
            window = str(item.get("window") or "").strip()
            slug = str(item.get("slug") or "").strip()
            raw_freq = item.get("frequency")
            if not company or not window or not slug or raw_freq is None:
                continue
            try:
                freq = float(raw_freq)
            except (TypeError, ValueError):
                continue
            if freq > 1.0:
                freq = freq / 100.0
            freq = max(0.0, min(1.0, freq))
            updated_at = float(item.get("updated_at") or now)
            batch.append((company, window, slug, freq, updated_at))

        if not batch:
            return 0

        sql = """
        INSERT INTO company_frequencies (company, window, slug, frequency, updated_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(company, window, slug) DO UPDATE SET
            frequency = excluded.frequency,
            updated_at = excluded.updated_at
        """
        with self._conn:
            self._conn.executemany(sql, batch)
        return len(batch)

    def get_company_frequencies_map(self) -> dict[str, list[dict[str, Any]]]:
        """Return {slug: [{"name": company, "freq": frequency, "window": window}, ...]}."""
        rows = self._conn.execute(
            "SELECT slug, company, window, frequency FROM company_frequencies ORDER BY slug, frequency DESC"
        ).fetchall()
        out: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            out.setdefault(str(r["slug"]), []).append({
                "name": str(r["company"]),
                "freq": float(r["frequency"]),
                "window": str(r["window"]),
            })
        return out

    # ------------------------------------------------------------------
    # Reviews (v2)
    # ------------------------------------------------------------------

    def add_review(
        self,
        username: str,
        slug: str,
        grade: int,
        reviewed_at: float | None = None,
    ) -> int:
        ts = float(reviewed_at if reviewed_at is not None else time.time())
        with self._conn:
            cur = self._conn.execute(
                "INSERT INTO reviews (username, slug, grade, reviewed_at) VALUES (?, ?, ?, ?)",
                (username, slug, int(grade), ts),
            )
            return int(cur.lastrowid or 0)

    def get_reviews(
        self,
        username: str,
        slug: str | None = None,
    ) -> list[dict[str, Any]]:
        if slug is not None:
            rows = self._conn.execute(
                "SELECT * FROM reviews WHERE username = ? AND slug = ? ORDER BY reviewed_at ASC, id ASC",
                (username, slug),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM reviews WHERE username = ? ORDER BY reviewed_at ASC, id ASC",
                (username,),
            ).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Pins (v2)
    # ------------------------------------------------------------------

    def toggle_pin(self, username: str, slug: str) -> bool:
        """Toggle pin status for (username, slug). Returns True if now pinned."""
        existing = self._conn.execute(
            "SELECT 1 FROM pins WHERE username = ? AND slug = ?",
            (username, slug),
        ).fetchone()
        with self._conn:
            if existing:
                self._conn.execute(
                    "DELETE FROM pins WHERE username = ? AND slug = ?",
                    (username, slug),
                )
                return False
            self._conn.execute(
                "INSERT INTO pins (username, slug, pinned_at) VALUES (?, ?, ?)",
                (username, slug, time.time()),
            )
            return True

    def get_pinned_slugs(self, username: str) -> set[str]:
        rows = self._conn.execute(
            "SELECT slug FROM pins WHERE username = ?",
            (username,),
        ).fetchall()
        return {str(r["slug"]) for r in rows}

    # ------------------------------------------------------------------
    # Notes (v2)
    # ------------------------------------------------------------------

    def save_note(
        self,
        username: str,
        slug: str,
        approach: str = "",
        complexity: str = "",
        gotchas: str = "",
        updated_at: float | None = None,
    ) -> dict[str, Any]:
        ts = float(updated_at if updated_at is not None else time.time())
        sql = """
        INSERT INTO notes (username, slug, approach, complexity, gotchas, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(username, slug) DO UPDATE SET
            approach = excluded.approach,
            complexity = excluded.complexity,
            gotchas = excluded.gotchas,
            updated_at = excluded.updated_at
        """
        with self._conn:
            self._conn.execute(sql, (username, slug, approach, complexity, gotchas, ts))
        return {
            "username": username,
            "slug": slug,
            "approach": approach,
            "complexity": complexity,
            "gotchas": gotchas,
            "updated_at": ts,
        }

    def get_note(self, username: str, slug: str) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT * FROM notes WHERE username = ? AND slug = ?",
            (username, slug),
        ).fetchone()
        return dict(row) if row else None

    # ------------------------------------------------------------------
    # App metadata (v2)
    # ------------------------------------------------------------------

    def get_meta(self, key: str, default: str | None = None) -> str | None:
        row = self._conn.execute(
            "SELECT value FROM app_meta WHERE key = ?",
            (key,),
        ).fetchone()
        return str(row["value"]) if row else default

    def set_meta(self, key: str, value: str) -> None:
        sql = """
        INSERT INTO app_meta (key, value) VALUES (?, ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """
        with self._conn:
            self._conn.execute(sql, (key, str(value)))

    def has_user_data(self, username: str) -> bool:
        """Return True if any user-specific table has rows for username."""
        for table in ("submissions", "user_progress", "credentials", "reviews", "pins", "notes"):
            row = self._conn.execute(
                f"SELECT 1 FROM {table} WHERE username = ? LIMIT 1",
                (username,),
            ).fetchone()
            if row:
                return True
        return False

    def get_most_recent_username(self) -> str | None:
        """Return the most recently active username found in local tables."""
        row = self._conn.execute(
            "SELECT username FROM submissions ORDER BY timestamp DESC LIMIT 1"
        ).fetchone()
        if row and row["username"]:
            return str(row["username"])
        row = self._conn.execute(
            "SELECT username FROM credentials ORDER BY updated_at DESC LIMIT 1"
        ).fetchone()
        if row and row["username"]:
            return str(row["username"])
        row = self._conn.execute(
            "SELECT username FROM user_progress ORDER BY updated_at DESC LIMIT 1"
        ).fetchone()
        if row and row["username"]:
            return str(row["username"])
        row = self._conn.execute(
            "SELECT username FROM reviews ORDER BY reviewed_at DESC LIMIT 1"
        ).fetchone()
        if row and row["username"]:
            return str(row["username"])
        return None
