"""LeetCode GraphQL & REST API client."""

from __future__ import annotations

import json
import random
import re
import time
from typing import Any, Callable

import httpx

GRAPHQL_URL = "https://leetcode.com/graphql"
PROBLEMS_ALL_URL = "https://leetcode.com/api/problems/all/"
SUBMISSIONS_REST_URL = "https://leetcode.com/api/submissions/"

HEADERS = {
    "Content-Type": "application/json",
    "Referer": "https://leetcode.com",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    ),
    "x-csrftoken": "leetflash",
    "Origin": "https://leetcode.com",
}


class LeetCodeAPIError(Exception):
    pass


class ProfileNotFoundError(LeetCodeAPIError):
    pass


class PrivateProfileError(LeetCodeAPIError):
    pass


class RateLimitError(LeetCodeAPIError):
    """Raised when LeetCode responds with HTTP 429 Too Many Requests."""

    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class AuthExpiredError(LeetCodeAPIError):
    """Raised when session credentials are missing, invalid, or expired."""


# ---------------------------------------------------------------------------
# Auth helpers
# ---------------------------------------------------------------------------

_PS_COOKIE_RE = lambda name: re.compile(
    rf'System\.Net\.Cookie\s*\(\s*["\']{re.escape(name)}["\']\s*,\s*["\']([^"\']+)["\']',
    re.IGNORECASE,
)
_KV_COOKIE_RE = lambda name: re.compile(
    rf'(?:^|[;\s\'"`,]){re.escape(name)}=([^\s;\'"`\\]+)',
    re.IGNORECASE,
)
_X_CSRF_HEADER_RE = re.compile(
    r'x-csrftoken["\']?\s*[:=]\s*["\']?([^\s;\'"`,}\\]+)',
    re.IGNORECASE,
)


def parse_auth_input(raw: str) -> tuple[str | None, str | None]:
    """Extract (LEETCODE_SESSION, csrftoken) from flexible user input.

    Accepts:
      - A raw LEETCODE_SESSION value (e.g. JWT / session token)
      - A Cookie header string ("Cookie: LEETCODE_SESSION=...; csrftoken=...")
      - A pasted browser "Copy as cURL" (bash, POSIX, or Windows cmd)
      - A pasted PowerShell Invoke-WebRequest snippet from DevTools
    """
    if not raw or not raw.strip():
        return None, None

    text = raw.strip()
    # Unwrap shell line continuations (bash \, cmd ^, PowerShell `)
    text = re.sub(r'(?:\\|\^|`)\r?\n', ' ', text)
    # Unescape common Windows cmd caret-escaped characters (^", ^=, ^&, ^;, ^%)
    text = re.sub(r'\^([=";&|<>^%])', r'\1', text)
    # Unescape backslash-escaped quotes (\" -> ")
    text = text.replace('\\"', '"')

    session: str | None = None
    csrf: str | None = None

    # 1. PowerShell System.Net.Cookie("LEETCODE_SESSION", "...")
    m_ps_sess = _PS_COOKIE_RE("LEETCODE_SESSION").search(text)
    if m_ps_sess:
        session = m_ps_sess.group(1).strip()

    m_ps_csrf = _PS_COOKIE_RE("csrftoken").search(text)
    if m_ps_csrf:
        csrf = m_ps_csrf.group(1).strip()

    # 2. Cookie key=value pairs (Cookie header, cURL -b / -H 'cookie: ...')
    if not session:
        m_sess = _KV_COOKIE_RE("LEETCODE_SESSION").search(text)
        if m_sess:
            session = m_sess.group(1).strip()

    if not csrf:
        m_csrf = _KV_COOKIE_RE("csrftoken").search(text)
        if m_csrf:
            csrf = m_csrf.group(1).strip()

    # 3. x-csrftoken header fallback
    if not csrf:
        m_xcsrf = _X_CSRF_HEADER_RE.search(text)
        if m_xcsrf:
            csrf = m_xcsrf.group(1).strip()

    if session or csrf:
        return session, csrf

    # 4. Raw LEETCODE_SESSION token fallback
    stripped = text.strip().strip('"').strip("'")
    if (
        stripped
        and not any(ch.isspace() for ch in stripped)
        and ";" not in stripped
        and not stripped.lower().startswith(("http://", "https://", "curl"))
    ):
        return stripped, None

    return None, None


def _auth_headers(session_cookie: str, csrf_token: str | None = None) -> dict[str, str]:
    """Build authenticated request headers for LeetCode GraphQL / REST APIs."""
    cookie_parts = [f"LEETCODE_SESSION={session_cookie}"]
    if csrf_token:
        cookie_parts.append(f"csrftoken={csrf_token}")

    headers = {
        **HEADERS,
        "Referer": "https://leetcode.com/",
        "Origin": "https://leetcode.com",
        "Cookie": "; ".join(cookie_parts),
    }
    if csrf_token:
        headers["x-csrftoken"] = csrf_token
    return headers


# ---------------------------------------------------------------------------
# HTTP helpers with retry/backoff
# ---------------------------------------------------------------------------

def _parse_retry_after(resp: httpx.Response) -> float | None:
    raw = resp.headers.get("Retry-After")
    if not raw:
        return None
    try:
        return max(0.0, float(raw))
    except ValueError:
        return None


def _request_with_retry(
    method: str,
    url: str,
    *,
    headers: dict[str, str],
    json_body: dict[str, Any] | None = None,
    params: dict[str, Any] | None = None,
    timeout: float = 20.0,
    max_retries: int = 3,
    base_delay: float = 1.5,
    authenticated: bool = False,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> httpx.Response:
    """Execute an HTTP request with exponential backoff on 429 and transient 5xx."""
    last_exc: Exception | None = None

    for attempt in range(max_retries + 1):
        try:
            if method.upper() == "POST":
                resp = httpx.post(url, json=json_body, params=params, headers=headers, timeout=timeout)
            else:
                resp = httpx.get(url, params=params, headers=headers, timeout=timeout)
        except httpx.TimeoutException as exc:
            last_exc = exc
            if attempt < max_retries:
                delay = base_delay * (2 ** attempt) * random.uniform(0.8, 1.2)
                sleep_fn(delay)
                continue
            raise LeetCodeAPIError("Request timed out — LeetCode may be slow right now.") from exc
        except httpx.TransportError as exc:
            last_exc = exc
            if attempt < max_retries:
                delay = base_delay * (2 ** attempt) * random.uniform(0.8, 1.2)
                sleep_fn(delay)
                continue
            raise LeetCodeAPIError(f"Network error contacting LeetCode: {exc}") from exc

        status = resp.status_code

        if status in (401, 403):
            if authenticated:
                raise AuthExpiredError(
                    f"HTTP {status} from LeetCode — session cookie or CSRF token is invalid/expired."
                )
            raise LeetCodeAPIError(f"HTTP {status} from LeetCode API.")

        if status == 429:
            retry_after = _parse_retry_after(resp)
            if attempt < max_retries:
                delay = retry_after if retry_after is not None else base_delay * (2 ** attempt) * random.uniform(0.9, 1.3)
                sleep_fn(delay)
                continue
            raise RateLimitError(
                "HTTP 429 Too Many Requests from LeetCode — rate limit exceeded.",
                retry_after=retry_after,
            )

        if 500 <= status < 600:
            if attempt < max_retries:
                delay = base_delay * (2 ** attempt) * random.uniform(0.8, 1.2)
                sleep_fn(delay)
                continue
            raise LeetCodeAPIError(f"HTTP {status} from LeetCode API.")

        try:
            resp.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise LeetCodeAPIError(f"HTTP {exc.response.status_code} from LeetCode API.") from exc

        return resp

    raise LeetCodeAPIError(f"Failed after {max_retries} retries: {last_exc}")


def _post_graphql(
    query: str,
    variables: dict[str, Any],
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 20.0,
    max_retries: int = 3,
    authenticated: bool = False,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    resp = _request_with_retry(
        "POST",
        GRAPHQL_URL,
        headers=headers or HEADERS,
        json_body={"query": query, "variables": variables},
        timeout=timeout,
        max_retries=max_retries,
        authenticated=authenticated,
        sleep_fn=sleep_fn,
    )
    try:
        data = resp.json()
    except ValueError as exc:
        raise LeetCodeAPIError("LeetCode returned a non-JSON response.") from exc

    if "errors" in data and data["errors"]:
        msgs = [e.get("message", "") for e in data["errors"]]
        combined = "; ".join(msgs)
        lower = combined.lower()
        if any("does not exist" in m.lower() or "not found" in m.lower() for m in msgs):
            raise ProfileNotFoundError(combined)
        if authenticated and any(
            kw in lower for kw in ("not authenticated", "login", "unauthorized", "permission", "csrf")
        ):
            raise AuthExpiredError(f"Authentication error: {combined}")
        raise LeetCodeAPIError(f"GraphQL error: {combined}")

    return data.get("data", {})


def _post(query: str, variables: dict) -> dict:
    try:
        resp = httpx.post(
            GRAPHQL_URL,
            json={"query": query, "variables": variables},
            headers=HEADERS,
            timeout=15,
        )
        resp.raise_for_status()
    except httpx.TimeoutException:
        raise LeetCodeAPIError("Request timed out — LeetCode may be slow right now.")
    except httpx.HTTPStatusError as e:
        raise LeetCodeAPIError(f"HTTP {e.response.status_code} from LeetCode API.")

    data = resp.json()
    if "errors" in data:
        msgs = [e.get("message", "") for e in data["errors"]]
        combined = "; ".join(msgs)
        # Surface user-not-found as its own exception type
        if any("does not exist" in m.lower() or "not found" in m.lower() for m in msgs):
            raise ProfileNotFoundError(combined)
        raise LeetCodeAPIError(f"GraphQL error: {combined}")

    return data.get("data", {})


# ---------------------------------------------------------------------------
# Query 1 — skill stats + submission counts
# ---------------------------------------------------------------------------

_SKILL_STATS_QUERY = """
query skillStats($username: String!) {
  matchedUser(username: $username) {
    tagProblemCounts {
      advanced   { tagName tagSlug problemsSolved }
      intermediate { tagName tagSlug problemsSolved }
      fundamental  { tagName tagSlug problemsSolved }
    }
    submitStats {
      acSubmissionNum { difficulty count }
    }
    profile { realName }
  }
}
"""


def fetch_user_stats(username: str) -> dict:
    """Return raw matchedUser dict from LeetCode, or raise on error."""
    data = _post(_SKILL_STATS_QUERY, {"username": username})
    user = data.get("matchedUser")
    if user is None:
        raise ProfileNotFoundError(
            f"No LeetCode user found for '{username}'. "
            "Check the username or try again — LeetCode may return None for private profiles too."
        )
    return user


# ---------------------------------------------------------------------------
# Query 2 — candidate problems by topic + difficulty
# ---------------------------------------------------------------------------

def fetch_candidate_problems(
    topic_slug: str,
    difficulty: str,  # "EASY" | "MEDIUM" | "HARD"
    limit: int = 50,
) -> list[dict]:
    """Return a list of problem dicts for the given topic and difficulty.

    Inline filters are used because the V2 input type name is not publicly
    documented and can't be reliably parameterised via GraphQL variables.
    acRate in the response is a 0.0–1.0 float; we convert it to 0–100.
    """
    query = f"""
    query {{
      problemsetQuestionListV2(
        filters: {{
          filterCombineType: ALL
          difficultyFilter: {{ difficulties: [{difficulty}] }}
          topicFilter: {{ topicSlugs: ["{topic_slug}"] }}
        }}
        skip: 0
        limit: {limit}
      ) {{
        questions {{
          titleSlug
          title
          questionFrontendId
          difficulty
          acRate
          paidOnly
          topicTags {{ slug }}
        }}
      }}
    }}
    """
    try:
        data = _post(query, {})
    except LeetCodeAPIError:
        return []

    result = data.get("problemsetQuestionListV2") or {}
    questions = result.get("questions") or []

    normalised = []
    for q in questions:
        if q.get("paidOnly"):
            continue  # skip premium-only problems
        q["difficulty"] = q.get("difficulty", "MEDIUM").capitalize()
        q["acRate"] = round((q.get("acRate") or 0.0) * 100, 1)
        normalised.append(q)

    return normalised


# ---------------------------------------------------------------------------
# Query 3 — recent accepted submissions (for recency signal)
# ---------------------------------------------------------------------------

_RECENT_AC_QUERY = """
query recentAcSubmissions($username: String!, $limit: Int!) {
  recentAcSubmissionList(username: $username, limit: $limit) {
    titleSlug
    timestamp
  }
}
"""


def fetch_recent_submissions(username: str, limit: int = 20) -> list[dict]:
    """Return list of {titleSlug, timestamp} for recent AC submissions."""
    try:
        data = _post(_RECENT_AC_QUERY, {"username": username, "limit": limit})
    except LeetCodeAPIError:
        return []
    return data.get("recentAcSubmissionList") or []


# ---------------------------------------------------------------------------
# Query 4 — full solved list (requires LEETCODE_SESSION cookie)
# ---------------------------------------------------------------------------

def fetch_all_solved_slugs(session_cookie: str) -> set[str]:
    """Return the set of all accepted problem slugs for the authenticated user.

    Uses the /api/problems/all/ REST endpoint — one GET request that returns
    every problem with a per-user 'status' field ('ac' = accepted).
    Requires the LEETCODE_SESSION cookie from the user's browser.
    """
    try:
        resp = httpx.get(
            PROBLEMS_ALL_URL,
            headers={
                **HEADERS,
                "Cookie": f"LEETCODE_SESSION={session_cookie}",
            },
            timeout=30,
        )
        resp.raise_for_status()
    except httpx.TimeoutException:
        raise LeetCodeAPIError("Timed out fetching solved list.")
    except httpx.HTTPStatusError as e:
        raise LeetCodeAPIError(f"HTTP {e.response.status_code} fetching solved list.")

    data = resp.json()
    return {
        q["stat"]["question__title_slug"]
        for q in data.get("stat_status_pairs", [])
        if q.get("status") == "ac"
    }


# ---------------------------------------------------------------------------
# Query 5 — Full Problem Catalog (GraphQL questionList + V2 fallback + REST)
# ---------------------------------------------------------------------------

_CATALOG_QUESTION_LIST_QUERY = """
query problemsetQuestionList($categorySlug: String, $limit: Int, $skip: Int, $filters: QuestionListFilterInput) {
  questionList(
    categorySlug: $categorySlug
    limit: $limit
    skip: $skip
    filters: $filters
  ) {
    totalNum
    data {
      questionFrontendId
      title
      titleSlug
      difficulty
      acRate
      isPaidOnly
      likes
      dislikes
      stats
      similarQuestions
      topicTags {
        slug
        name
      }
    }
  }
}
"""


def _parse_stats_json(raw_stats: Any) -> tuple[int | None, int | None]:
    if not raw_stats:
        return None, None
    try:
        parsed = json.loads(raw_stats) if isinstance(raw_stats, str) else raw_stats
    except (json.JSONDecodeError, TypeError):
        return None, None
    if not isinstance(parsed, dict):
        return None, None
    acc = parsed.get("totalAcceptedRaw")
    sub = parsed.get("totalSubmissionRaw")
    return (int(acc) if acc is not None else None, int(sub) if sub is not None else None)


def _parse_similar_json(raw_similar: Any) -> list[str] | None:
    if not raw_similar:
        return None
    try:
        parsed = json.loads(raw_similar) if isinstance(raw_similar, str) else raw_similar
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(parsed, list):
        return None
    return [
        str(item["titleSlug"])
        for item in parsed
        if isinstance(item, dict) and item.get("titleSlug")
    ]


def _fetch_catalog_page_v2(
    skip: int = 0,
    limit: int = 100,
    *,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Fallback catalog page fetcher using problemsetQuestionListV2."""
    query = f"""
    query {{
      problemsetQuestionListV2(
        skip: {int(skip)}
        limit: {int(limit)}
      ) {{
        totalLength
        hasMore
        questions {{
          questionFrontendId
          title
          titleSlug
          difficulty
          acRate
          paidOnly
          topicTags {{
            slug
            name
          }}
        }}
      }}
    }}
    """
    data = _post_graphql(query, {}, timeout=25.0, sleep_fn=sleep_fn)
    block = data.get("problemsetQuestionListV2") or {}
    questions = block.get("questions") or []
    total = int(block.get("totalLength") or 0)
    has_more = bool(block.get("hasMore")) if block.get("hasMore") is not None else (skip + len(questions) < total)

    problems: list[dict[str, Any]] = []
    for q in questions:
        slug = q.get("titleSlug")
        if not slug:
            continue
        raw_ac = q.get("acRate")
        ac_pct = round(float(raw_ac) * 100.0, 2) if raw_ac is not None else None
        problems.append({
            "slug": slug,
            "frontend_id": str(q.get("questionFrontendId") or ""),
            "title": q.get("title") or slug,
            "difficulty": str(q.get("difficulty") or "Unknown").capitalize(),
            "ac_rate": ac_pct,
            "total_accepted": None,
            "total_submitted": None,
            "likes": None,
            "dislikes": None,
            "paid_only": bool(q.get("paidOnly", False)),
            "topic_tags": [t["slug"] for t in (q.get("topicTags") or []) if t.get("slug")],
            "similar_questions": None,
        })

    return {"total": total, "has_more": has_more, "problems": problems, "source": "v2"}


def fetch_problem_catalog_page(
    skip: int = 0,
    limit: int = 100,
    *,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Fetch a page of the LeetCode problem catalog.

    Primary query uses GraphQL `questionList` which returns topic tags, likes,
    dislikes, exact raw accepted/submitted counts (via `stats`), and
    `similarQuestions` in a single public request. Falls back to
    `problemsetQuestionListV2` if `questionList` fails.
    """
    try:
        data = _post_graphql(
            _CATALOG_QUESTION_LIST_QUERY,
            {"categorySlug": "", "skip": int(skip), "limit": int(limit), "filters": {}},
            timeout=25.0,
            sleep_fn=sleep_fn,
        )
        block = data.get("questionList") or {}
        raw_questions = block.get("data")
        if raw_questions is None:
            raise LeetCodeAPIError("questionList returned null data.")
    except RateLimitError:
        raise
    except LeetCodeAPIError:
        return _fetch_catalog_page_v2(skip=skip, limit=limit, sleep_fn=sleep_fn)

    total = int(block.get("totalNum") or 0)
    problems: list[dict[str, Any]] = []
    for q in raw_questions:
        slug = q.get("titleSlug")
        if not slug:
            continue
        total_acc, total_sub = _parse_stats_json(q.get("stats"))
        ac_raw = q.get("acRate")
        ac_pct = round(float(ac_raw), 2) if ac_raw is not None else None
        problems.append({
            "slug": slug,
            "frontend_id": str(q.get("questionFrontendId") or ""),
            "title": q.get("title") or slug,
            "difficulty": str(q.get("difficulty") or "Unknown").capitalize(),
            "ac_rate": ac_pct,
            "total_accepted": total_acc,
            "total_submitted": total_sub,
            "likes": q.get("likes"),
            "dislikes": q.get("dislikes"),
            "paid_only": bool(q.get("isPaidOnly", False)),
            "topic_tags": [t["slug"] for t in (q.get("topicTags") or []) if t.get("slug")],
            "similar_questions": _parse_similar_json(q.get("similarQuestions")),
        })

    has_more = (skip + len(problems) < total) and len(problems) > 0
    return {"total": total, "has_more": has_more, "problems": problems, "source": "questionList"}


def fetch_problems_all_rest(
    session_cookie: str | None = None,
    csrf_token: str | None = None,
    *,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> list[dict[str, Any]]:
    """Fetch all problems (and optional user status) via GET /api/problems/all/."""
    headers = (
        _auth_headers(session_cookie, csrf_token)
        if session_cookie
        else {**HEADERS, "Referer": "https://leetcode.com/problemset/"}
    )
    resp = _request_with_retry(
        "GET",
        PROBLEMS_ALL_URL,
        headers=headers,
        timeout=30.0,
        authenticated=bool(session_cookie),
        sleep_fn=sleep_fn,
    )
    try:
        payload = resp.json()
    except ValueError as exc:
        raise LeetCodeAPIError("Non-JSON response from /api/problems/all/.") from exc

    if session_cookie and "user_name" in payload and not payload.get("user_name"):
        raise AuthExpiredError(
            "LeetCode /api/problems/all/ returned empty user_name — session cookie is expired."
        )

    diff_map = {1: "Easy", 2: "Medium", 3: "Hard"}
    results: list[dict[str, Any]] = []
    for pair in payload.get("stat_status_pairs", []):
        stat = pair.get("stat") or {}
        slug = stat.get("question__title_slug")
        if not slug:
            continue
        raw_status = pair.get("status")
        if raw_status == "ac":
            status = "AC"
        elif raw_status == "notac":
            status = "ATTEMPTED"
        else:
            status = "NOT_STARTED"

        total_acs = stat.get("total_acs")
        total_submitted = stat.get("total_submitted")
        ac_rate = None
        if total_acs is not None and total_submitted:
            ac_rate = round((float(total_acs) / float(total_submitted)) * 100.0, 2)

        results.append({
            "slug": slug,
            "frontend_id": str(stat.get("frontend_question_id") or ""),
            "title": stat.get("question__title") or slug,
            "difficulty": diff_map.get((pair.get("difficulty") or {}).get("level"), "Unknown"),
            "ac_rate": ac_rate,
            "total_accepted": int(total_acs) if total_acs is not None else None,
            "total_submitted": int(total_submitted) if total_submitted is not None else None,
            "paid_only": bool(pair.get("paid_only", False)),
            "status": status,
        })
    return results


# ---------------------------------------------------------------------------
# Query 6 — Full Submission History (authenticated, paginated)
# ---------------------------------------------------------------------------

_SUBMISSION_LIST_QUERY = """
query submissionList($offset: Int!, $limit: Int!, $lastKey: String, $questionSlug: String!) {
  submissionList(
    offset: $offset
    limit: $limit
    lastKey: $lastKey
    questionSlug: $questionSlug
  ) {
    lastKey
    hasNext
    submissions {
      id
      title
      titleSlug
      statusDisplay
      lang
      runtime
      timestamp
      url
      memory
    }
  }
}
"""


def _normalize_submission_row(raw: dict[str, Any]) -> dict[str, Any]:
    status_display = str(raw.get("statusDisplay") or raw.get("status_display") or "")
    ts_raw = raw.get("timestamp")
    try:
        timestamp = int(ts_raw) if ts_raw is not None else 0
    except (ValueError, TypeError):
        timestamp = 0
    return {
        "id": str(raw.get("id", "")),
        "title": str(raw.get("title") or ""),
        "title_slug": str(raw.get("titleSlug") or raw.get("title_slug") or ""),
        "status_display": status_display,
        "lang": str(raw.get("lang") or ""),
        "runtime": str(raw.get("runtime") or ""),
        "memory": str(raw.get("memory") or ""),
        "timestamp": timestamp,
        "url": str(raw.get("url") or ""),
        "is_accepted": status_display.strip().lower() == "accepted",
    }


def _fetch_submissions_page_rest(
    session_cookie: str,
    csrf_token: str | None = None,
    offset: int = 0,
    limit: int = 20,
    last_key: str = "",
    *,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    headers = _auth_headers(session_cookie, csrf_token)
    params: dict[str, Any] = {"offset": int(offset), "limit": int(limit)}
    if last_key:
        params["lastkey"] = last_key
    resp = _request_with_retry(
        "GET",
        SUBMISSIONS_REST_URL,
        headers=headers,
        params=params,
        timeout=20.0,
        authenticated=True,
        sleep_fn=sleep_fn,
    )
    try:
        payload = resp.json()
    except ValueError as exc:
        raise LeetCodeAPIError("Non-JSON response from /api/submissions/.") from exc

    raw_subs = payload.get("submissions_dump")
    if raw_subs is None:
        raise AuthExpiredError("LeetCode /api/submissions/ returned no submission data — session may be expired.")

    return {
        "has_next": bool(payload.get("has_next", False)),
        "last_key": str(payload.get("last_key") or ""),
        "submissions": [_normalize_submission_row(s) for s in raw_subs],
        "source": "rest",
    }


def fetch_submissions_page(
    session_cookie: str,
    csrf_token: str | None = None,
    offset: int = 0,
    limit: int = 20,
    last_key: str = "",
    question_slug: str = "",
    *,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Fetch one page of authenticated user submissions.

    Primary: GraphQL `submissionList`.
    Fallback: `GET /api/submissions/` when GraphQL returns a non-auth error.
    Raises `AuthExpiredError` on 401/403 or unauthenticated null payloads,
    and `RateLimitError` when HTTP 429 persists after retries.
    """
    if not session_cookie:
        raise AuthExpiredError("LEETCODE_SESSION cookie is required to fetch submission history.")

    headers = _auth_headers(session_cookie, csrf_token)
    try:
        data = _post_graphql(
            _SUBMISSION_LIST_QUERY,
            {
                "offset": int(offset),
                "limit": int(limit),
                "lastKey": last_key or "",
                "questionSlug": question_slug or "",
            },
            headers=headers,
            timeout=20.0,
            authenticated=True,
            sleep_fn=sleep_fn,
        )
        block = data.get("submissionList")
        if block is None or block.get("submissions") is None:
            # LeetCode returns submissions=null when LEETCODE_SESSION is missing/expired
            raise AuthExpiredError(
                "LeetCode returned null submissionList — LEETCODE_SESSION cookie is invalid or expired."
            )
        return {
            "has_next": bool(block.get("hasNext", False)),
            "last_key": str(block.get("lastKey") or ""),
            "submissions": [_normalize_submission_row(s) for s in block["submissions"]],
            "source": "graphql",
        }
    except (AuthExpiredError, RateLimitError):
        raise
    except LeetCodeAPIError:
        if question_slug:
            raise
        return _fetch_submissions_page_rest(
            session_cookie,
            csrf_token,
            offset=offset,
            limit=limit,
            last_key=last_key,
            sleep_fn=sleep_fn,
        )


# ---------------------------------------------------------------------------
# Query 7 — User Progress (authenticated GraphQL + REST fallback)
# ---------------------------------------------------------------------------

_USER_PROGRESS_QUERY = """
query userProgressQuestionList($filters: UserProgressQuestionListInput) {
  userProgressQuestionList(filters: $filters) {
    totalNum
    questions {
      frontendId
      title
      titleSlug
      difficulty
      lastSubmittedAt
      numSubmitted
      questionStatus
      lastResult
    }
  }
}
"""


def fetch_user_progress_page(
    session_cookie: str,
    csrf_token: str | None = None,
    offset: int = 0,
    limit: int = 100,
    *,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Fetch user per-problem progress (solved / attempted status).

    Primary: GraphQL `userProgressQuestionList`.
    Fallback: authenticated `GET /api/problems/all/` (returns all problems in one call).
    """
    if not session_cookie:
        raise AuthExpiredError("LEETCODE_SESSION cookie is required to fetch user progress.")

    headers = _auth_headers(session_cookie, csrf_token)
    try:
        data = _post_graphql(
            _USER_PROGRESS_QUERY,
            {"filters": {"skip": int(offset), "limit": int(limit)}},
            headers=headers,
            timeout=20.0,
            authenticated=True,
            sleep_fn=sleep_fn,
        )
        block = data.get("userProgressQuestionList")
        if block is not None and block.get("questions") is not None:
            raw_qs = block["questions"]
            total = int(block.get("totalNum") or len(raw_qs))
            items: list[dict[str, Any]] = []
            for q in raw_qs:
                slug = q.get("titleSlug")
                if not slug:
                    continue
                raw_status = str(q.get("questionStatus") or "").upper()
                if raw_status in ("SOLVED", "AC"):
                    status = "AC"
                elif raw_status in ("ATTEMPTED", "NOTAC"):
                    status = "ATTEMPTED"
                else:
                    status = "NOT_STARTED"
                items.append({
                    "title_slug": slug,
                    "status": status,
                    "num_submitted": int(q.get("numSubmitted") or 0),
                    "last_submitted_at": q.get("lastSubmittedAt"),
                })
            has_more = (offset + len(items) < total) and len(items) > 0
            return {"total": total, "has_more": has_more, "items": items, "source": "graphql"}
    except RateLimitError:
        raise
    except (AuthExpiredError, LeetCodeAPIError):
        # Fall back to authenticated /api/problems/all/ before giving up
        pass

    # Fallback: /api/problems/all/ returns all statuses in a single GET
    all_problems = fetch_problems_all_rest(session_cookie, csrf_token, sleep_fn=sleep_fn)
    items = [
        {
            "title_slug": p["slug"],
            "status": p["status"],
            "num_submitted": 1 if p["status"] in ("AC", "ATTEMPTED") else 0,
            "last_submitted_at": None,
        }
        for p in all_problems
        if p["status"] in ("AC", "ATTEMPTED")
    ]
    return {"total": len(items), "has_more": False, "items": items, "source": "rest"}
