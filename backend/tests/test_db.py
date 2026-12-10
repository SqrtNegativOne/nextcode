"""Unit tests for nextcode.db (SQLite storage layer)."""

from __future__ import annotations

import json
from pathlib import Path

from nextcode.db import NextCodeDB, SCHEMA_VERSION


def test_schema_creation_wal_and_version(tmp_path: Path) -> None:
    db_file = tmp_path / "sub" / "nextcode.db"
    with NextCodeDB(db_file, legacy_cache_path=tmp_path / "cache.json") as db:
        assert db_file.exists()
        assert db.schema_version == SCHEMA_VERSION

        journal_mode = db._conn.execute("PRAGMA journal_mode;").fetchone()[0]
        assert str(journal_mode).lower() == "wal"

        fk_enabled = db._conn.execute("PRAGMA foreign_keys;").fetchone()[0]
        assert fk_enabled == 1

        tables = {
            row[0]
            for row in db._conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert {"problems", "submissions", "user_progress", "credentials", "sync_state"}.issubset(tables)


def test_problem_upserts_are_idempotent_and_preserve_rich_fields(tmp_path: Path) -> None:
    with NextCodeDB(tmp_path / "test.db", legacy_cache_path=tmp_path / "cache.json") as db:
        count = db.upsert_problems([
            {
                "slug": "two-sum",
                "frontend_id": "1",
                "title": "Two Sum",
                "difficulty": "EASY",
                "ac_rate": 58.2,
                "total_accepted": 24000000,
                "total_submitted": 41000000,
                "likes": 71000,
                "dislikes": 2600,
                "paid_only": False,
                "topic_tags": ["array", "hash-table"],
                "similar_questions": ["3sum", "4sum"],
            },
            {
                "titleSlug": "add-two-numbers",
                "questionFrontendId": "2",
                "title": "Add Two Numbers",
                "difficulty": 2,
                "acRate": 49.8,
                "paidOnly": False,
                "topicTags": [{"slug": "linked-list"}, {"slug": "math"}],
                "similarQuestions": json.dumps([{"titleSlug": "multiply-strings"}]),
            },
        ])
        assert count == 2
        assert db.get_problem_count() == 2

        p1 = db.get_problem("two-sum")
        assert p1 is not None
        assert p1["difficulty"] == "Easy"
        assert p1["total_accepted"] == 24000000
        assert p1["topic_tags"] == ["array", "hash-table"]
        assert p1["similar_questions"] == ["3sum", "4sum"]

        p2 = db.get_problem("add-two-numbers")
        assert p2 is not None
        assert p2["difficulty"] == "Medium"
        assert p2["topic_tags"] == ["linked-list", "math"]
        assert p2["similar_questions"] == ["multiply-strings"]

        # Partial re-upsert (e.g. from REST without topic_tags or likes) must preserve existing rich fields
        db.upsert_problems([
            {
                "slug": "two-sum",
                "frontend_id": "1",
                "title": "Two Sum",
                "difficulty": "Easy",
                "total_accepted": 24500000,
                "total_submitted": 41500000,
            }
        ])
        assert db.get_problem_count() == 2
        p1_after = db.get_problem("two-sum")
        assert p1_after is not None
        assert p1_after["total_accepted"] == 24500000
        assert p1_after["likes"] == 71000
        assert p1_after["topic_tags"] == ["array", "hash-table"]
        assert p1_after["similar_questions"] == ["3sum", "4sum"]


def test_submission_upserts_and_queries(tmp_path: Path) -> None:
    with NextCodeDB(tmp_path / "test.db", legacy_cache_path=tmp_path / "cache.json") as db:
        batch1 = [
            {
                "id": "101",
                "title_slug": "two-sum",
                "title": "Two Sum",
                "status_display": "Wrong Answer",
                "lang": "python3",
                "runtime": "N/A",
                "memory": "N/A",
                "timestamp": 1700000100,
                "url": "/submissions/detail/101/",
            },
            {
                "id": "102",
                "title_slug": "two-sum",
                "title": "Two Sum",
                "status_display": "Accepted",
                "lang": "python3",
                "runtime": "40 ms",
                "memory": "17.5 MB",
                "timestamp": 1700000200,
                "url": "/submissions/detail/102/",
            },
        ]
        inserted1 = db.upsert_submissions("alice", batch1)
        assert inserted1 == 2

        # Re-inserting overlapping batch returns only genuinely new rows
        batch2 = [
            batch1[1],
            {
                "id": "103",
                "titleSlug": "3sum",
                "title": "3Sum",
                "statusDisplay": "Time Limit Exceeded",
                "lang": "python3",
                "runtime": "N/A",
                "memory": "N/A",
                "timestamp": "1700000300",
                "url": "/submissions/detail/103/",
            },
        ]
        inserted2 = db.upsert_submissions("alice", batch2)
        assert inserted2 == 1

        assert db.get_known_submission_ids("alice") == {"101", "102", "103"}
        assert db.has_submission("alice", "102") is True
        assert db.has_submission("alice", 999) is False

        all_subs = db.get_submissions("alice")
        assert [s["id"] for s in all_subs] == ["103", "102", "101"]

        ac_subs = db.get_submissions("alice", accepted_only=True)
        assert [s["id"] for s in ac_subs] == ["102"]
        assert ac_subs[0]["is_accepted"] is True

        slug_subs = db.get_submissions("alice", slug="two-sum")
        assert [s["id"] for s in slug_subs] == ["102", "101"]


def test_history_summary_joins_problems_and_user_progress(tmp_path: Path) -> None:
    with NextCodeDB(tmp_path / "test.db", legacy_cache_path=tmp_path / "cache.json") as db:
        db.upsert_problems([
            {
                "slug": "two-sum",
                "frontend_id": "1",
                "title": "Two Sum",
                "difficulty": "Easy",
                "topic_tags": ["array", "hash-table"],
            },
            {
                "slug": "3sum",
                "frontend_id": "15",
                "title": "3Sum",
                "difficulty": "Medium",
                "topic_tags": ["array", "two-pointers"],
            },
            {
                "slug": "median-of-two-sorted-arrays",
                "frontend_id": "4",
                "title": "Median of Two Sorted Arrays",
                "difficulty": "Hard",
                "topic_tags": ["binary-search", "array"],
            },
        ])

        db.upsert_submissions("alice", [
            {
                "id": "1",
                "title_slug": "two-sum",
                "status_display": "Wrong Answer",
                "timestamp": 1700000000,
            },
            {
                "id": "2",
                "title_slug": "two-sum",
                "status_display": "Accepted",
                "timestamp": 1700000500,
            },
            {
                "id": "3",
                "title_slug": "3sum",
                "status_display": "Wrong Answer",
                "timestamp": 1700001000,
            },
        ])

        # Suppose Hard problem was solved before submission window (only present in user_progress)
        db.upsert_user_progress("alice", [
            {"title_slug": "two-sum", "status": "SOLVED", "num_submitted": 2, "last_submitted_at": 1700000500},
            {"title_slug": "3sum", "status": "notac", "num_submitted": 1, "last_submitted_at": "2023-11-14T22:30:00Z"},
            {"title_slug": "median-of-two-sorted-arrays", "status": "AC", "num_submitted": 3},
        ])

        summary = db.get_history_summary("alice")
        assert summary["total_submissions"] == 3
        assert summary["accepted_count"] == 1
        assert summary["failed_count"] == 2
        assert summary["unique_solved"] == 2
        assert summary["unique_attempted"] == 1
        assert summary["earliest_timestamp"] == 1700000000
        assert summary["latest_timestamp"] == 1700001000

        assert summary["by_difficulty"]["Easy"]["solved"] == 1
        assert summary["by_difficulty"]["Easy"]["submissions"] == 2
        assert summary["by_difficulty"]["Easy"]["accepted"] == 1
        assert summary["by_difficulty"]["Medium"]["solved"] == 0
        assert summary["by_difficulty"]["Medium"]["attempted"] == 1
        assert summary["by_difficulty"]["Hard"]["solved"] == 1

        assert summary["by_topic"]["array"]["solved"] == 2
        assert summary["by_topic"]["array"]["attempted"] == 1
        assert summary["by_topic"]["hash-table"]["solved"] == 1
        assert summary["by_topic"]["two-pointers"]["attempted"] == 1
        assert summary["by_topic"]["binary-search"]["solved"] == 1


def test_credentials_and_legacy_cache_auto_import(tmp_path: Path) -> None:
    legacy_cache = tmp_path / "cache.json"
    legacy_cache.write_text(
        json.dumps({"session_cookies": {"alice": "legacy_session_token_123"}}),
        encoding="utf-8",
    )

    with NextCodeDB(tmp_path / "test.db", legacy_cache_path=legacy_cache) as db:
        # Auto-imports from legacy cache.json when DB has none
        session, csrf = db.get_credentials("alice")
        assert session == "legacy_session_token_123"
        assert csrf is None

        # Verify it was persisted into SQLite credentials table
        legacy_cache.unlink()
        session2, csrf2 = db.get_credentials("alice")
        assert session2 == "legacy_session_token_123"
        assert csrf2 is None

        # Explicit update overwrites cleanly and preserves session if csrf updated
        db.save_credentials("alice", "new_sess_456", "new_csrf_789")
        assert db.get_credentials("alice") == ("new_sess_456", "new_csrf_789")

        # Unknown user returns (None, None)
        assert db.get_credentials("bob") == (None, None)
