"""FastAPI server for NextCode.

Connects the local SQLite database, dataset loaders, and swappable
RecommendationEngine directly to the React frontend (`httpAdapter.ts`).

Usage:
    python -m nextcode.server --host 127.0.0.1 --port 8765
    python -m nextcode.server --reload
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import Body, FastAPI, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from .api import AuthExpiredError, LeetCodeAPIError, parse_auth_input
from .datasets import sync_company_frequencies, sync_zerotrac
from .db import NextCodeDB
from .engine import RecommendationEngine
from .sync import CATALOG_SYNC_USER, sync_problem_catalog, sync_user_history

DEFAULT_FALLBACK_USERNAME = "sqrtnegativ1"
FRONTEND_DEMO_USERNAME = "alex_dev"

ALLOWED_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:4173",
    "http://127.0.0.1:4173",
    "http://localhost:8765",
    "http://127.0.0.1:8765",
]


# ---------------------------------------------------------------------------
# Request / Response Models (exact camelCase contract with domain.ts)
# ---------------------------------------------------------------------------


class UserConfigModel(BaseModel):
    model_config = ConfigDict(extra="ignore")

    username: str = ""
    targetElo: float = 1950
    stretchElo: float = 60
    companyWindow: Literal["30d", "3m", "6m", "all"] = "3m"
    companyWeights: dict[str, float] = Field(default_factory=dict)
    freshVsRepeat: float = 0.3
    fireTransfer: float = 0.7
    antiTrap: bool = True
    topicWeights: dict[str, float] = Field(default_factory=dict)
    preset: str = "balanced"


class QueueFiltersModel(BaseModel):
    model_config = ConfigDict(extra="ignore")

    search: str = ""
    status: Literal["all", "new", "review", "pinned"] = "all"
    pattern: str | None = None


class QueueRequest(BaseModel):
    config: UserConfigModel = Field(default_factory=UserConfigModel)
    filters: QueueFiltersModel = Field(default_factory=QueueFiltersModel)


class PatternsRequest(BaseModel):
    config: UserConfigModel = Field(default_factory=UserConfigModel)


class NotePayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    approach: str = ""
    complexity: str = ""
    gotchas: str = ""
    updatedAt: str | None = None
    username: str | None = None


class ReviewRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    grade: int = Field(..., ge=1, le=4)
    note: NotePayload | None = None
    username: str | None = None


class PinRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    username: str | None = None


class SyncRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    authInput: str | None = None
    full: bool = False
    catalogOnly: bool = False
    username: str | None = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _iso_utc(ts: float | int | None) -> str | None:
    if not ts:
        return None
    return datetime.fromtimestamp(float(ts), tz=timezone.utc).isoformat().replace("+00:00", "Z")


def _resolve_username(db: NextCodeDB, requested: str | None = None) -> str:
    """Resolve active username cleanly.

    Priority:
      1. Explicit non-empty `requested` username — UNLESS it's the frontend's
         placeholder demo username (`alex_dev`) with zero DB data while a real
         synced/active user already exists in SQLite.
      2. `app_meta.active_username`
      3. Most recently active username across submissions / credentials / progress / reviews
      4. Default fallback (`sqrtnegativ1`)
    """
    active_meta = db.get_meta("active_username")
    recent_db_user = db.get_most_recent_username()
    db_default = active_meta or recent_db_user

    req = (requested or "").strip()
    if req:
        if req == FRONTEND_DEMO_USERNAME and not db.has_user_data(req):
            return db_default or DEFAULT_FALLBACK_USERNAME
        return req

    return db_default or DEFAULT_FALLBACK_USERNAME


def _build_sync_status(
    db: NextCodeDB,
    username: str,
    *,
    message_override: str | None = None,
) -> dict[str, Any]:
    summary = db.get_history_summary(username)
    catalog_count = db.get_problem_count()
    zerotrac_count = db.get_zerotrac_count()

    # Determine latest sync timestamp across submissions, catalog, and datasets
    timestamps: list[float] = []
    for u, stype in ((username, "submissions"), (username, "progress"), (CATALOG_SYNC_USER, "catalog")):
        st = db.get_sync_state(u, stype)
        if st and st.get("last_sync_at"):
            timestamps.append(float(st["last_sync_at"]))
    for key in ("last_zerotrac_sync", "last_company_sync"):
        raw = db.get_meta(key)
        if raw:
            try:
                timestamps.append(float(raw))
            except ValueError:
                pass

    last_synced_at = _iso_utc(max(timestamps)) if timestamps else None

    if message_override is not None:
        message = message_override
    elif catalog_count == 0:
        message = "Local problem catalog is empty — click Sync or Catalog Only to populate."
    elif summary["total_submissions"] == 0 and summary["unique_solved"] == 0:
        message = (
            f"Catalog ready ({catalog_count} problems, {zerotrac_count} Zerotrac). "
            f"Paste LeetCode auth in Sync to import @{username} history."
        )
    else:
        message = (
            f"Synced @{username} · {catalog_count} catalog problems, "
            f"{zerotrac_count} Zerotrac ratings"
        )

    payload: dict[str, Any] = {
        "connected": True,
        "source": "api",
        "username": username,
        "totalSubmissions": summary["total_submissions"],
        "uniqueSolved": summary["unique_solved"],
        "catalogCount": catalog_count,
        "zerotracCount": zerotrac_count,
        "message": message,
    }
    if last_synced_at is not None:
        payload["lastSyncedAt"] = last_synced_at
    return payload


# ---------------------------------------------------------------------------
# FastAPI App Factory
# ---------------------------------------------------------------------------


def create_app(
    db_path: Path | str | None = None,
    *,
    legacy_cache_path: Path | str | None = None,
    mount_static: bool = True,
) -> FastAPI:
    """Create and configure the NextCode FastAPI application."""
    app = FastAPI(title="NextCode Engine API", version="0.2.0")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=ALLOWED_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def _open_db() -> NextCodeDB:
        return NextCodeDB(db_path=db_path, legacy_cache_path=legacy_cache_path)

    @app.get("/api/health")
    def health() -> dict[str, bool]:
        return {"ok": True}

    @app.post("/api/queue")
    def get_queue(body: QueueRequest) -> list[dict[str, Any]]:
        with _open_db() as db:
            username = _resolve_username(db, body.config.username)
            engine = RecommendationEngine(db)
            return engine.compute_queue(
                username=username,
                config=body.config.model_dump(),
                filters=body.filters.model_dump(),
                limit=100,
            )

    @app.post("/api/patterns")
    def get_patterns(body: PatternsRequest) -> list[dict[str, Any]]:
        with _open_db() as db:
            username = _resolve_username(db, body.config.username)
            engine = RecommendationEngine(db)
            return engine.compute_patterns(
                username=username,
                config=body.config.model_dump(),
            )

    @app.get("/api/sync/status")
    def get_sync_status(
        username: str | None = Query(default=None),
    ) -> dict[str, Any]:
        with _open_db() as db:
            resolved = _resolve_username(db, username)
            return _build_sync_status(db, resolved)

    @app.post("/api/sync")
    def trigger_sync(body: SyncRequest = Body(default_factory=SyncRequest)) -> dict[str, Any]:
        with _open_db() as db:
            username = _resolve_username(db, body.username)
            if body.username and body.username.strip():
                db.set_meta("active_username", username)

            if body.authInput and body.authInput.strip():
                parsed_session, parsed_csrf = parse_auth_input(body.authInput)
                if not parsed_session:
                    raise HTTPException(
                        status_code=400,
                        detail=(
                            "Could not extract LEETCODE_SESSION from authInput. "
                            "Paste a LEETCODE_SESSION cookie value, Cookie header, or Copy-as-cURL."
                        ),
                    )
                db.save_credentials(username, parsed_session, parsed_csrf)
                db.set_meta("active_username", username)

            session_cookie, csrf_token = db.get_credentials(username)
            parts: list[str] = []

            # 1. Problem catalog
            try:
                cat_report = sync_problem_catalog(
                    db,
                    force=bool(body.full or body.catalogOnly),
                    session_cookie=session_cookie,
                    csrf_token=csrf_token,
                )
                if cat_report.skipped:
                    parts.append(f"Catalog cached ({cat_report.total_problems})")
                else:
                    parts.append(f"Catalog synced ({cat_report.total_problems})")
            except LeetCodeAPIError as exc:
                parts.append(f"Catalog warning: {exc}")

            # 2. Zerotrac ratings
            try:
                zt = sync_zerotrac(db, force=bool(body.full))
                parts.append(
                    f"Zerotrac cached ({zt['count']})"
                    if zt["skipped"]
                    else f"Zerotrac synced ({zt['count']})"
                )
            except Exception as exc:  # noqa: BLE001
                parts.append(f"Zerotrac warning: {exc}")

            # 3. Company frequencies
            try:
                cf = sync_company_frequencies(db, force=bool(body.full))
                if cf["skipped"]:
                    parts.append("Companies cached")
                else:
                    parts.append(f"Companies synced ({cf['files_fetched']} files)")
            except Exception as exc:  # noqa: BLE001
                parts.append(f"Companies warning: {exc}")

            # 4. User submission history (unless catalogOnly)
            if not body.catalogOnly:
                if session_cookie:
                    try:
                        hist_report = sync_user_history(
                            db,
                            username,
                            session_cookie,
                            csrf_token,
                            full_resync=bool(body.full),
                        )
                        parts.append(
                            f"@{username}: +{hist_report.new_submissions} new subs "
                            f"({hist_report.unique_solved} solved)"
                        )
                    except AuthExpiredError as exc:
                        raise HTTPException(status_code=401, detail=str(exc)) from exc
                    except LeetCodeAPIError as exc:
                        parts.append(f"History warning: {exc}")
                else:
                    parts.append(f"No credentials stored for @{username} (history skipped)")

            return _build_sync_status(db, username, message_override=" · ".join(parts))

    @app.post("/api/problems/{slug}/review", status_code=204)
    def submit_review(slug: str, body: ReviewRequest) -> Response:
        with _open_db() as db:
            username = _resolve_username(db, body.username)
            db.add_review(username, slug, body.grade)
            if body.note is not None:
                db.save_note(
                    username,
                    slug,
                    approach=body.note.approach,
                    complexity=body.note.complexity,
                    gotchas=body.note.gotchas,
                )
        return Response(status_code=204)

    @app.post("/api/problems/{slug}/pin", status_code=204)
    def toggle_pin(
        slug: str,
        body: PinRequest | None = Body(default=None),
    ) -> Response:
        with _open_db() as db:
            username = _resolve_username(db, body.username if body else None)
            db.toggle_pin(username, slug)
        return Response(status_code=204)

    @app.get("/api/problems/{slug}/note")
    def get_note(
        slug: str,
        username: str | None = Query(default=None),
    ) -> dict[str, Any] | None:
        with _open_db() as db:
            resolved = _resolve_username(db, username)
            note = db.get_note(resolved, slug)
            if note is None:
                return None
            out: dict[str, Any] = {
                "approach": note.get("approach") or "",
                "complexity": note.get("complexity") or "",
                "gotchas": note.get("gotchas") or "",
            }
            updated_iso = _iso_utc(note.get("updated_at"))
            if updated_iso is not None:
                out["updatedAt"] = updated_iso
            return out

    @app.put("/api/problems/{slug}/note", status_code=204)
    def save_note(slug: str, body: NotePayload) -> Response:
        with _open_db() as db:
            username = _resolve_username(db, body.username)
            db.save_note(
                username,
                slug,
                approach=body.approach,
                complexity=body.complexity,
                gotchas=body.gotchas,
            )
        return Response(status_code=204)

    if mount_static:
        dist_dir = Path(__file__).resolve().parents[2] / "frontend" / "dist"
        if dist_dir.is_dir() and (dist_dir / "index.html").is_file():
            app.mount("/", StaticFiles(directory=str(dist_dir), html=True), name="spa")

    return app


app = create_app()


def main() -> None:
    import uvicorn

    parser = argparse.ArgumentParser(description="Run the NextCode FastAPI server.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765)")
    parser.add_argument("--reload", action="store_true", help="Enable auto-reload for development")
    parser.add_argument("--db", type=Path, default=None, help="Custom SQLite database path")
    args = parser.parse_args()

    if args.reload:
        uvicorn.run("nextcode.server:app", host=args.host, port=args.port, reload=True)
    else:
        target_app = create_app(db_path=args.db) if args.db is not None else app
        uvicorn.run(target_app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
