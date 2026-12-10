"""Open datasets loader for NextCode (Zerotrac ratings + company frequencies).

Fetches public GitHub datasets with 7-day local SQLite TTL caching:
  - Zerotrac LeetCode contest difficulty ratings
  - liquidslr/leetcode-company-wise-problems CSVs across 30d / 3m / 6m / all
"""

from __future__ import annotations

import csv
import io
import re
import time
import urllib.parse
from typing import Any, Iterable

import httpx

from .db import NextCodeDB

ZEROTRAC_URL = "https://raw.githubusercontent.com/zerotrac/leetcode_problem_rating/main/data.json"
COMPANY_CSV_BASE = (
    "https://raw.githubusercontent.com/liquidslr/leetcode-company-wise-problems/main"
)

DEFAULT_COMPANIES: tuple[str, ...] = (
    "Google",
    "Meta",
    "Amazon",
    "Microsoft",
    "Apple",
    "Stripe",
    "Uber",
    "Bloomberg",
)

WINDOW_FILES: dict[str, str] = {
    "30d": "1. Thirty Days.csv",
    "3m": "2. Three Months.csv",
    "6m": "3. Six Months.csv",
    "all": "5. All.csv",
}

DATASET_TTL_SECONDS = 7 * 24 * 3600  # 7 days

_LC_SLUG_RE = re.compile(r"leetcode\.com/problems/([a-z0-9-]+)", re.IGNORECASE)


def extract_slug_from_link(link: str | None) -> str | None:
    """Extract canonical problem slug from a LeetCode problem URL."""
    if not link:
        return None
    m = _LC_SLUG_RE.search(link.strip())
    return m.group(1).lower() if m else None


def parse_company_csv(
    csv_text: str,
    company: str,
    window: str,
) -> list[dict[str, Any]]:
    """Parse a liquidslr company-wise CSV into normalized frequency dicts."""
    reader = csv.DictReader(io.StringIO(csv_text))
    rows: list[dict[str, Any]] = []
    for rec in reader:
        # Handle slight header casing/whitespace variations defensively
        norm = {str(k).strip().lower(): (v or "").strip() for k, v in rec.items() if k is not None}
        slug = extract_slug_from_link(norm.get("link"))
        if not slug:
            continue
        raw_freq = norm.get("frequency", "")
        if not raw_freq:
            continue
        try:
            freq = float(raw_freq.rstrip("%"))
        except ValueError:
            continue
        if freq > 1.0:
            freq = freq / 100.0
        freq = max(0.0, min(1.0, freq))
        rows.append({
            "company": company,
            "window": window,
            "slug": slug,
            "frequency": freq,
        })
    return rows


def _is_fresh(db: NextCodeDB, meta_key: str, ttl: float = DATASET_TTL_SECONDS) -> bool:
    raw = db.get_meta(meta_key)
    if not raw:
        return False
    try:
        last_ts = float(raw)
    except ValueError:
        return False
    return (time.time() - last_ts) < ttl


def sync_zerotrac(
    db: NextCodeDB,
    force: bool = False,
    *,
    client: httpx.Client | None = None,
    timeout: float = 25.0,
) -> dict[str, Any]:
    """Fetch Zerotrac contest difficulty ratings and store in `zerotrac_ratings`."""
    existing_count = db.get_zerotrac_count()
    if not force and existing_count > 0 and _is_fresh(db, "last_zerotrac_sync"):
        return {
            "count": existing_count,
            "fetched": 0,
            "skipped": True,
        }

    owns_client = client is None
    http = client or httpx.Client(timeout=timeout, follow_redirects=True)
    try:
        resp = http.get(ZEROTRAC_URL)
        resp.raise_for_status()
        payload = resp.json()
    finally:
        if owns_client:
            http.close()

    if not isinstance(payload, list):
        raise ValueError("Unexpected Zerotrac payload format (expected JSON array).")

    rows: list[dict[str, Any]] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        slug = str(item.get("TitleSlug") or item.get("titleSlug") or "").strip().lower()
        rating = item.get("Rating") if "Rating" in item else item.get("rating")
        if not slug or rating is None:
            continue
        rows.append({
            "slug": slug,
            "rating": float(rating),
            "contest_slug": item.get("ContestSlug") or item.get("contestSlug"),
            "problem_index": item.get("ProblemIndex") or item.get("problemIndex"),
        })

    upserted = db.upsert_zerotrac_ratings(rows)
    db.set_meta("last_zerotrac_sync", str(time.time()))
    return {
        "count": db.get_zerotrac_count(),
        "fetched": upserted,
        "skipped": False,
    }


def sync_company_frequencies(
    db: NextCodeDB,
    companies: Iterable[str] | None = None,
    force: bool = False,
    *,
    client: httpx.Client | None = None,
    timeout: float = 20.0,
) -> dict[str, Any]:
    """Fetch company-wise LeetCode frequency CSVs across 30d/3m/6m/all windows."""
    if not force and _is_fresh(db, "last_company_sync"):
        return {
            "rows_upserted": 0,
            "files_fetched": 0,
            "files_skipped_404": 0,
            "skipped": True,
            "errors": [],
        }

    target_companies = list(companies) if companies is not None else list(DEFAULT_COMPANIES)
    rows_upserted = 0
    files_fetched = 0
    files_skipped_404 = 0
    errors: list[str] = []

    owns_client = client is None
    http = client or httpx.Client(timeout=timeout, follow_redirects=True)
    try:
        for company in target_companies:
            comp_enc = urllib.parse.quote(company, safe="")
            for window, filename in WINDOW_FILES.items():
                file_enc = urllib.parse.quote(filename, safe="")
                url = f"{COMPANY_CSV_BASE}/{comp_enc}/{file_enc}"
                try:
                    resp = http.get(url)
                except httpx.HTTPError as exc:
                    errors.append(f"{company}/{window}: {exc}")
                    continue

                if resp.status_code == 404:
                    files_skipped_404 += 1
                    continue
                if resp.status_code != 200:
                    errors.append(f"{company}/{window}: HTTP {resp.status_code}")
                    continue

                parsed = parse_company_csv(resp.text, company, window)
                if parsed:
                    rows_upserted += db.upsert_company_frequencies(parsed)
                files_fetched += 1
    finally:
        if owns_client:
            http.close()

    if files_fetched > 0:
        db.set_meta("last_company_sync", str(time.time()))

    return {
        "rows_upserted": rows_upserted,
        "files_fetched": files_fetched,
        "files_skipped_404": files_skipped_404,
        "skipped": False,
        "errors": errors,
    }
