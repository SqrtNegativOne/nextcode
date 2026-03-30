"""LeetCode GraphQL API client."""

from __future__ import annotations

import httpx

GRAPHQL_URL = "https://leetcode.com/graphql"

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
    # Build inline query — safer than guessing the input type name for variables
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
            "https://leetcode.com/api/problems/all/",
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
