"""Unit tests for nextcode.api auth/retry helpers and nextcode.sync orchestrator."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import httpx
import pytest

from nextcode import api, sync
from nextcode.api import (
    AuthExpiredError,
    LeetCodeAPIError,
    RateLimitError,
    _auth_headers,
    fetch_submissions_page,
    fetch_user_progress_page,
    parse_auth_input,
)
from nextcode.db import NextCodeDB
from nextcode.sync import sync_problem_catalog, sync_user_history


# ---------------------------------------------------------------------------
# parse_auth_input & _auth_headers tests
# ---------------------------------------------------------------------------


def test_parse_auth_input_raw_session_token() -> None:
    token = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTYifQ.sig_value=="
    assert parse_auth_input(token) == (token, None)
    assert parse_auth_input(f"  {token}  ") == (token, None)


def test_parse_auth_input_cookie_header() -> None:
    raw = "Cookie: _ga=GA1.2.123; csrftoken=csrf_abc123; LEETCODE_SESSION=sess_xyz789; foo=bar"
    assert parse_auth_input(raw) == ("sess_xyz789", "csrf_abc123")

    bare = "LEETCODE_SESSION=only_sess; csrftoken=only_csrf"
    assert parse_auth_input(bare) == ("only_sess", "only_csrf")


def test_parse_auth_input_chrome_curl_bash() -> None:
    curl = """curl 'https://leetcode.com/graphql/' \\
  -H 'accept: */*' \\
  -b 'csrftoken=chrome_csrf_1; LEETCODE_SESSION=eyJ.chrome.session; _gid=123' \\
  -H 'origin: https://leetcode.com' \\
  -H 'x-csrftoken: chrome_csrf_1'"""
    assert parse_auth_input(curl) == ("eyJ.chrome.session", "chrome_csrf_1")


def test_parse_auth_input_chrome_curl_windows_cmd() -> None:
    curl_cmd = (
        'curl ^"https://leetcode.com/graphql^" ^\n'
        '  -H ^"cookie: _ga=1; LEETCODE_SESSION=win_sess_val^=^=; csrftoken=win_csrf_val^" ^\n'
        '  -H ^"x-csrftoken: win_csrf_val^"'
    )
    assert parse_auth_input(curl_cmd) == ("win_sess_val==", "win_csrf_val")


def test_parse_auth_input_firefox_curl() -> None:
    ff_curl = (
        "curl 'https://leetcode.com/graphql' -X POST "
        "-H 'User-Agent: Mozilla/5.0' "
        "-H 'Cookie: LEETCODE_SESSION=ff_sess_token; _ga=999' "
        "-H 'x-csrftoken: ff_header_csrf'"
    )
    assert parse_auth_input(ff_curl) == ("ff_sess_token", "ff_header_csrf")


def test_parse_auth_input_powershell_invoke_webrequest() -> None:
    ps = """$session = New-Object Microsoft.PowerShell.Commands.WebRequestSession
$session.Cookies.Add((New-Object System.Net.Cookie("csrftoken", "ps_csrf_99", "/", ".leetcode.com")))
$session.Cookies.Add((New-Object System.Net.Cookie("LEETCODE_SESSION", "ps_sess_88", "/", ".leetcode.com")))
Invoke-WebRequest -UseBasicParsing -Uri "https://leetcode.com/graphql" `
  -Method "POST" `
  -WebSession $session `
  -Headers @{"x-csrftoken"="ps_csrf_99"}"""
    assert parse_auth_input(ps) == ("ps_sess_88", "ps_csrf_99")


def test_parse_auth_input_empty_or_invalid() -> None:
    assert parse_auth_input("") == (None, None)
    assert parse_auth_input("   ") == (None, None)
    assert parse_auth_input("curl 'https://leetcode.com/graphql' -H 'accept: */*'") == (None, None)


def test_auth_headers_construction() -> None:
    h = _auth_headers("sess123", "csrf456")
    assert "LEETCODE_SESSION=sess123" in h["Cookie"]
    assert "csrftoken=csrf456" in h["Cookie"]
    assert h["x-csrftoken"] == "csrf456"
    assert h["Referer"] == "https://leetcode.com/"
    assert h["Origin"] == "https://leetcode.com"


# ---------------------------------------------------------------------------
# Catalog sync tests
# ---------------------------------------------------------------------------


def test_sync_problem_catalog_paginates_and_respects_ttl(tmp_path: Path) -> None:
    pages = [
        {
            "total": 3,
            "has_more": True,
            "source": "questionList",
            "problems": [
                {
                    "slug": "two-sum",
                    "frontend_id": "1",
                    "title": "Two Sum",
                    "difficulty": "Easy",
                    "ac_rate": 58.2,
                    "total_accepted": 1000,
                    "total_submitted": 2000,
                    "likes": 500,
                    "dislikes": 10,
                    "paid_only": False,
                    "topic_tags": ["array", "hash-table"],
                    "similar_questions": ["3sum"],
                },
                {
                    "slug": "add-two-numbers",
                    "frontend_id": "2",
                    "title": "Add Two Numbers",
                    "difficulty": "Medium",
                    "ac_rate": 49.0,
                    "total_accepted": 800,
                    "total_submitted": 1600,
                    "likes": 400,
                    "dislikes": 20,
                    "paid_only": False,
                    "topic_tags": ["linked-list"],
                    "similar_questions": [],
                },
            ],
        },
        {
            "total": 3,
            "has_more": False,
            "source": "questionList",
            "problems": [
                {
                    "slug": "median-of-two-sorted-arrays",
                    "frontend_id": "4",
                    "title": "Median of Two Sorted Arrays",
                    "difficulty": "Hard",
                    "ac_rate": 41.0,
                    "total_accepted": 500,
                    "total_submitted": 1200,
                    "likes": 300,
                    "dislikes": 30,
                    "paid_only": False,
                    "topic_tags": ["binary-search"],
                    "similar_questions": [],
                },
            ],
        },
    ]

    progress_calls: list[tuple[int, int]] = []
    with NextCodeDB(tmp_path / "test.db", legacy_cache_path=tmp_path / "cache.json") as db:
        with patch.object(sync, "fetch_problem_catalog_page", side_effect=pages) as mock_fetch:
            report1 = sync_problem_catalog(
                db,
                on_progress=lambda f, t: progress_calls.append((f, t)),
                delay_seconds=0,
            )
            assert report1.skipped is False
            assert report1.fetched_count == 3
            assert report1.total_problems == 3
            assert mock_fetch.call_count == 2
            assert progress_calls == [(2, 3), (3, 3)]

        # Second call within 7-day TTL should skip without network calls
        with patch.object(sync, "fetch_problem_catalog_page") as mock_fetch2:
            report2 = sync_problem_catalog(db, force=False, delay_seconds=0)
            assert report2.skipped is True
            assert report2.total_problems == 3
            assert mock_fetch2.call_count == 0


# ---------------------------------------------------------------------------
# Full, Incremental, and Resumable Submission History Sync tests
# ---------------------------------------------------------------------------


def _make_sub(sub_id: int, slug: str, ts: int, accepted: bool = True) -> dict:
    return {
        "id": str(sub_id),
        "title": slug.replace("-", " ").title(),
        "title_slug": slug,
        "status_display": "Accepted" if accepted else "Wrong Answer",
        "lang": "python3",
        "runtime": "35 ms" if accepted else "N/A",
        "memory": "17 MB" if accepted else "N/A",
        "timestamp": ts,
        "url": f"/submissions/detail/{sub_id}/",
        "is_accepted": accepted,
    }


def test_full_pagination_sync_and_incremental_early_stop(tmp_path: Path) -> None:
    initial_pages = [
        {
            "has_next": True,
            "last_key": "k1",
            "submissions": [
                _make_sub(104, "3sum", 1700000400, accepted=True),
                _make_sub(103, "3sum", 1700000300, accepted=False),
            ],
        },
        {
            "has_next": False,
            "last_key": "",
            "submissions": [
                _make_sub(102, "two-sum", 1700000200, accepted=True),
                _make_sub(101, "two-sum", 1700000100, accepted=False),
            ],
        },
    ]
    progress_page = {
        "total": 2,
        "has_more": False,
        "source": "graphql",
        "items": [
            {"title_slug": "two-sum", "status": "AC", "num_submitted": 2, "last_submitted_at": 1700000200},
            {"title_slug": "3sum", "status": "AC", "num_submitted": 2, "last_submitted_at": 1700000400},
        ],
    }

    with NextCodeDB(tmp_path / "test.db", legacy_cache_path=tmp_path / "cache.json") as db:
        with (
            patch.object(sync, "fetch_submissions_page", side_effect=initial_pages) as mock_subs,
            patch.object(sync, "fetch_user_progress_page", return_value=progress_page),
        ):
            report = sync_user_history(
                db,
                "alice",
                "sess_ok",
                "csrf_ok",
                delay_seconds=0,
            )
            assert report.pages_fetched == 2
            assert report.new_submissions == 4
            assert report.total_submissions == 4
            assert report.unique_solved == 2
            assert report.unique_attempted == 0
            assert report.is_complete is True
            assert report.stopped_early is False
            assert mock_subs.call_count == 2

        # Now user makes 1 new submission (105). Page 1 has [105, 104], Page 2 has [103, 102] (all known -> early stop!).
        # Page 3 must NEVER be requested.
        incremental_pages = [
            {
                "has_next": True,
                "last_key": "k_new1",
                "submissions": [
                    _make_sub(105, "valid-parentheses", 1700000500, accepted=False),
                    _make_sub(104, "3sum", 1700000400, accepted=True),
                ],
            },
            {
                "has_next": True,
                "last_key": "k_new2",
                "submissions": [
                    _make_sub(103, "3sum", 1700000300, accepted=False),
                    _make_sub(102, "two-sum", 1700000200, accepted=True),
                ],
            },
            # Sentinel that should never be reached
            {
                "has_next": False,
                "last_key": "",
                "submissions": [_make_sub(999, "should-not-be-fetched", 1600000000)],
            },
        ]

        with (
            patch.object(sync, "fetch_submissions_page", side_effect=incremental_pages) as mock_inc,
            patch.object(sync, "fetch_user_progress_page", return_value=progress_page),
        ):
            inc_report = sync_user_history(
                db,
                "alice",
                "sess_ok",
                "csrf_ok",
                full_resync=False,
                delay_seconds=0,
            )
            assert inc_report.pages_fetched == 2
            assert inc_report.new_submissions == 1
            assert inc_report.total_submissions == 5
            assert inc_report.stopped_early is True
            assert inc_report.is_complete is True
            assert inc_report.unique_attempted == 1
            assert mock_inc.call_count == 2


def test_resume_after_interruption_never_loses_progress(tmp_path: Path) -> None:
    page1 = {
        "has_next": True,
        "last_key": "cursor_page_2",
        "submissions": [
            _make_sub(202, "two-sum", 1700000200, accepted=True),
            _make_sub(201, "two-sum", 1700000100, accepted=False),
        ],
    }
    page2 = {
        "has_next": False,
        "last_key": "",
        "submissions": [
            _make_sub(200, "3sum", 1700000000, accepted=True),
        ],
    }

    with NextCodeDB(tmp_path / "test.db", legacy_cache_path=tmp_path / "cache.json") as db:
        # First run succeeds on page 1, then hits RateLimitError on page 2
        with patch.object(
            sync,
            "fetch_submissions_page",
            side_effect=[page1, RateLimitError("429 on page 2")],
        ):
            with pytest.raises(RateLimitError):
                sync_user_history(db, "bob", "sess_ok", delay_seconds=0)

        # Page 1 must already be persisted and sync_state must be incomplete with saved cursor
        assert db.get_known_submission_ids("bob") == {"202", "201"}
        state = db.get_sync_state("bob", "submissions")
        assert state is not None
        assert state["is_complete"] is False
        assert "cursor_page_2" in (state["last_cursor"] or "")

        # Re-running sync resumes right from offset=2, last_key="cursor_page_2"
        captured_calls: list[dict] = []

        def fake_fetch(**kwargs):
            captured_calls.append(kwargs)
            return page2

        with (
            patch.object(sync, "fetch_submissions_page", side_effect=fake_fetch),
            patch.object(
                sync,
                "fetch_user_progress_page",
                return_value={"total": 0, "has_more": False, "items": [], "source": "graphql"},
            ),
        ):
            report = sync_user_history(db, "bob", "sess_ok", delay_seconds=0)
            assert len(captured_calls) == 1
            assert captured_calls[0]["offset"] == 2
            assert captured_calls[0]["last_key"] == "cursor_page_2"
            assert report.new_submissions == 1
            assert report.total_submissions == 3
            assert report.is_complete is True


# ---------------------------------------------------------------------------
# Rate-limit retry/backoff, AuthExpiredError, and Fallback tests
# ---------------------------------------------------------------------------


def _mock_response(status_code: int, json_data: dict | None = None, headers: dict | None = None) -> httpx.Response:
    req = httpx.Request("POST", "https://leetcode.com/graphql")
    if json_data is not None:
        return httpx.Response(status_code, json=json_data, headers=headers, request=req)
    return httpx.Response(status_code, text="", headers=headers, request=req)


def test_rate_limit_retries_with_backoff_and_succeeds() -> None:
    sleeps: list[float] = []
    responses = [
        _mock_response(429, headers={"Retry-After": "2"}),
        _mock_response(429),
        _mock_response(
            200,
            json_data={
                "data": {
                    "submissionList": {
                        "hasNext": False,
                        "lastKey": "",
                        "submissions": [
                            {
                                "id": "555",
                                "title": "Two Sum",
                                "titleSlug": "two-sum",
                                "statusDisplay": "Accepted",
                                "lang": "python3",
                                "runtime": "30 ms",
                                "memory": "16 MB",
                                "timestamp": "1700000000",
                                "url": "/submissions/detail/555/",
                            }
                        ],
                    }
                }
            },
        ),
    ]

    with patch.object(api.httpx, "post", side_effect=responses) as mock_post:
        page = fetch_submissions_page("sess", "csrf", sleep_fn=sleeps.append)
        assert mock_post.call_count == 3
        assert len(sleeps) == 2
        assert sleeps[0] == 2.0  # respected Retry-After header
        assert sleeps[1] > 0
        assert len(page["submissions"]) == 1
        assert page["submissions"][0]["id"] == "555"


def test_rate_limit_raises_after_exhausting_retries() -> None:
    sleeps: list[float] = []
    responses = [_mock_response(429, headers={"Retry-After": "1"}) for _ in range(4)]

    with patch.object(api.httpx, "post", side_effect=responses):
        with pytest.raises(RateLimitError) as exc_info:
            fetch_submissions_page("sess", "csrf", sleep_fn=sleeps.append)
        assert exc_info.value.retry_after == 1.0
        assert len(sleeps) == 3


def test_auth_expired_errors_do_not_retry() -> None:
    sleeps: list[float] = []

    # 1. HTTP 403 -> immediate AuthExpiredError
    with patch.object(api.httpx, "post", return_value=_mock_response(403)) as mock_post:
        with pytest.raises(AuthExpiredError):
            fetch_submissions_page("expired_sess", "csrf", sleep_fn=sleeps.append)
        assert mock_post.call_count == 1
        assert sleeps == []

    # 2. GraphQL 200 with null submissionList.submissions -> AuthExpiredError
    null_resp = _mock_response(
        200,
        json_data={"data": {"submissionList": {"lastKey": None, "hasNext": None, "submissions": None}}},
    )
    with patch.object(api.httpx, "post", return_value=null_resp):
        with pytest.raises(AuthExpiredError):
            fetch_submissions_page("expired_sess", "csrf", sleep_fn=sleeps.append)


def test_submissions_graphql_falls_back_to_rest() -> None:
    gql_error = _mock_response(200, json_data={"errors": [{"message": "Internal query error"}]})
    rest_ok = httpx.Response(
        200,
        json={
            "has_next": False,
            "last_key": "",
            "submissions_dump": [
                {
                    "id": 777,
                    "title": "Two Sum",
                    "title_slug": "two-sum",
                    "status_display": "Accepted",
                    "lang": "python3",
                    "runtime": "42 ms",
                    "memory": "17 MB",
                    "timestamp": 1700000777,
                    "url": "/submissions/detail/777/",
                }
            ],
        },
        request=httpx.Request("GET", "https://leetcode.com/api/submissions/"),
    )

    with (
        patch.object(api.httpx, "post", return_value=gql_error),
        patch.object(api.httpx, "get", return_value=rest_ok),
    ):
        page = fetch_submissions_page("sess", "csrf", sleep_fn=lambda _: None)
        assert page["source"] == "rest"
        assert len(page["submissions"]) == 1
        assert page["submissions"][0]["id"] == "777"
        assert page["submissions"][0]["is_accepted"] is True


def test_user_progress_falls_back_to_rest_problems_all() -> None:
    gql_null = _mock_response(200, json_data={"data": {"userProgressQuestionList": None}})
    rest_ok = httpx.Response(
        200,
        json={
            "user_name": "alice",
            "stat_status_pairs": [
                {
                    "status": "ac",
                    "paid_only": False,
                    "difficulty": {"level": 1},
                    "stat": {
                        "frontend_question_id": 1,
                        "question__title": "Two Sum",
                        "question__title_slug": "two-sum",
                        "total_acs": 100,
                        "total_submitted": 200,
                    },
                },
                {
                    "status": "notac",
                    "paid_only": False,
                    "difficulty": {"level": 2},
                    "stat": {
                        "frontend_question_id": 15,
                        "question__title": "3Sum",
                        "question__title_slug": "3sum",
                        "total_acs": 50,
                        "total_submitted": 200,
                    },
                },
                {
                    "status": None,
                    "paid_only": False,
                    "difficulty": {"level": 3},
                    "stat": {
                        "frontend_question_id": 4,
                        "question__title": "Median",
                        "question__title_slug": "median",
                        "total_acs": 10,
                        "total_submitted": 100,
                    },
                },
            ],
        },
        request=httpx.Request("GET", "https://leetcode.com/api/problems/all/"),
    )

    with (
        patch.object(api.httpx, "post", return_value=gql_null),
        patch.object(api.httpx, "get", return_value=rest_ok),
    ):
        page = fetch_user_progress_page("sess", "csrf", sleep_fn=lambda _: None)
        assert page["source"] == "rest"
        assert page["has_more"] is False
        assert len(page["items"]) == 2
        statuses = {i["title_slug"]: i["status"] for i in page["items"]}
        assert statuses == {"two-sum": "AC", "3sum": "ATTEMPTED"}
