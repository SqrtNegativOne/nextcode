"""API integration tests for nextcode.server (FastAPI contract with httpAdapter.ts)."""

from __future__ import annotations

import time
from pathlib import Path

from fastapi.testclient import TestClient

from nextcode.db import NextCodeDB
from nextcode.server import create_app


def _seed_sample_db(db_path: Path, cache_path: Path) -> None:
    now = int(time.time())
    with NextCodeDB(db_path, legacy_cache_path=cache_path) as db:
        db.set_meta("active_username", "alice")
        db.upsert_problems([
            {
                "slug": "cheapest-flights-within-k-stops",
                "frontend_id": "787",
                "title": "Cheapest Flights Within K Stops",
                "difficulty": "Medium",
                "ac_rate": 40.2,
                "likes": 9500,
                "dislikes": 400,
                "paid_only": False,
                "topic_tags": ["graph", "shortest-path", "heap-priority-queue"],
            },
            {
                "slug": "coin-change",
                "frontend_id": "322",
                "title": "Coin Change",
                "difficulty": "Medium",
                "ac_rate": 45.0,
                "likes": 19000,
                "dislikes": 430,
                "paid_only": False,
                "topic_tags": ["array", "dynamic-programming"],
            },
            {
                "slug": "two-sum",
                "frontend_id": "1",
                "title": "Two Sum",
                "difficulty": "Easy",
                "ac_rate": 54.5,
                "likes": 58000,
                "dislikes": 2000,
                "paid_only": False,
                "topic_tags": ["array", "hash-table"],
            },
        ])
        db.upsert_zerotrac_ratings([
            {"slug": "cheapest-flights-within-k-stops", "rating": 1786.0},
        ])
        db.upsert_company_frequencies([
            {"company": "Google", "window": "30d", "slug": "cheapest-flights-within-k-stops", "frequency": 82.0},
            {"company": "Meta", "window": "3m", "slug": "coin-change", "frequency": 90.0},
        ])
        db.upsert_submissions("alice", [
            {
                "id": "sub-1",
                "title_slug": "two-sum",
                "title": "Two Sum",
                "status_display": "Accepted",
                "timestamp": now - 2 * 86400,
            }
        ])


def test_health_and_empty_db_endpoints(tmp_path: Path) -> None:
    db_path = tmp_path / "empty.db"
    cache_path = tmp_path / "cache.json"
    app = create_app(db_path=db_path, legacy_cache_path=cache_path, mount_static=False)
    client = TestClient(app)

    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert r_health.json() == {"ok": True}

    r_status = client.get("/api/sync/status")
    assert r_status.status_code == 200
    status = r_status.json()
    assert status["connected"] is True
    assert status["source"] == "api"
    assert status["catalogCount"] == 0
    assert status["totalSubmissions"] == 0
    assert status["uniqueSolved"] == 0
    assert "empty" in status["message"].lower()

    r_queue = client.post("/api/queue", json={"config": {}, "filters": {}})
    assert r_queue.status_code == 200
    assert r_queue.json() == []


def test_queue_patterns_contract_and_camel_case_fields(tmp_path: Path) -> None:
    db_path = tmp_path / "api.db"
    cache_path = tmp_path / "cache.json"
    _seed_sample_db(db_path, cache_path)

    app = create_app(db_path=db_path, legacy_cache_path=cache_path, mount_static=False)
    client = TestClient(app)

    # Note: frontend sends default demo username "alex_dev"; server should resolve to active user "alice"
    config = {
        "username": "alex_dev",
        "targetElo": 1950,
        "stretchElo": 60,
        "companyWindow": "3m",
        "companyWeights": {"Google": 1.0, "Meta": 0.9},
        "freshVsRepeat": 0.3,
        "fireTransfer": 0.7,
        "antiTrap": True,
        "topicWeights": {},
        "preset": "balanced",
    }
    filters = {"search": "", "status": "all", "pattern": None}

    r_q = client.post("/api/queue", json={"config": config, "filters": filters})
    assert r_q.status_code == 200
    queue = r_q.json()
    assert len(queue) == 3

    expected_prob_keys = {
        "slug",
        "frontendId",
        "title",
        "difficulty",
        "elo",
        "eloSource",
        "acRate",
        "likesRatio",
        "primaryPattern",
        "patterns",
        "companies",
        "curatedLists",
        "status",
        "pinned",
        "solveCount",
        "score",
        "scoreFactors",
        "knockoutPatterns",
        "url",
    }
    for item in queue:
        assert expected_prob_keys.issubset(item.keys())
        assert isinstance(item["frontendId"], int)
        assert 0.0 <= item["acRate"] <= 1.0
        assert 0.0 <= item["likesRatio"] <= 1.0
        assert item["difficulty"] in ("Easy", "Medium", "Hard")
        assert item["eloSource"] in ("zerotrac", "calibrated")
        assert item["status"] in ("new", "due", "solved", "attempted")
        assert len(item["scoreFactors"]) == 4
        for sf in item["scoreFactors"]:
            assert {"key", "label", "value", "detail"}.issubset(sf.keys())

    # Verify two-sum reflects alice's submission
    two_sum = next(p for p in queue if p["slug"] == "two-sum")
    assert two_sum["solveCount"] == 1
    assert two_sum["status"] == "solved"
    assert "lastSolvedAt" in two_sum

    # Verify patterns schema
    r_p = client.post("/api/patterns", json={"config": config})
    assert r_p.status_code == 200
    patterns = r_p.json()
    assert len(patterns) >= 18
    expected_pat_keys = {
        "slug",
        "name",
        "peakElo",
        "effectiveElo",
        "retention",
        "stabilityDays",
        "solvedCount",
        "weight",
        "encompasses",
    }
    for pat in patterns:
        assert expected_pat_keys.issubset(pat.keys())
        assert 0.0 <= pat["retention"] <= 1.0

    # Verify sync status schema
    r_s = client.get("/api/sync/status")
    assert r_s.status_code == 200
    st = r_s.json()
    assert st["connected"] is True
    assert st["source"] == "api"
    assert st["username"] == "alice"
    assert st["totalSubmissions"] == 1
    assert st["uniqueSolved"] == 1
    assert st["catalogCount"] == 3
    assert st["zerotracCount"] == 1


def test_review_pin_and_notes_persist_and_affect_queue_and_patterns(tmp_path: Path) -> None:
    db_path = tmp_path / "actions.db"
    cache_path = tmp_path / "cache.json"
    _seed_sample_db(db_path, cache_path)

    app = create_app(db_path=db_path, legacy_cache_path=cache_path, mount_static=False)
    client = TestClient(app)

    config = {"username": "alice", "targetElo": 1950, "stretchElo": 60}

    # 1. Notes: initially null, PUT saves, GET retrieves camelCase ProblemNote
    r_note0 = client.get("/api/problems/coin-change/note")
    assert r_note0.status_code == 200
    assert r_note0.json() is None

    r_put = client.put(
        "/api/problems/coin-change/note",
        json={
            "approach": "Bottom-up 1D DP over amount",
            "complexity": "O(amount * coins)",
            "gotchas": "Init dp array to inf except dp[0] = 0",
        },
    )
    assert r_put.status_code == 204

    r_note1 = client.get("/api/problems/coin-change/note")
    assert r_note1.status_code == 200
    note = r_note1.json()
    assert note["approach"] == "Bottom-up 1D DP over amount"
    assert note["complexity"] == "O(amount * coins)"
    assert note["gotchas"] == "Init dp array to inf except dp[0] = 0"
    assert "updatedAt" in note

    # 2. Pin toggle with EMPTY BODY + Content-Type: application/json (exact httpAdapter.ts behavior!)
    r_pin = client.post(
        "/api/problems/coin-change/pin",
        headers={"Content-Type": "application/json"},
    )
    assert r_pin.status_code == 204

    r_pinned_q = client.post(
        "/api/queue",
        json={"config": config, "filters": {"search": "", "status": "pinned", "pattern": None}},
    )
    assert r_pinned_q.status_code == 200
    pinned_items = r_pinned_q.json()
    assert [p["slug"] for p in pinned_items] == ["coin-change"]
    assert pinned_items[0]["pinned"] is True

    # Toggle pin off
    assert client.post("/api/problems/coin-change/pin").status_code == 204
    r_pinned_q2 = client.post(
        "/api/queue",
        json={"config": config, "filters": {"search": "", "status": "pinned", "pattern": None}},
    )
    assert r_pinned_q2.json() == []

    # 3. Review submission updates pattern state + problem status + optional note
    pats_before = {p["slug"]: p for p in client.post("/api/patterns", json={"config": config}).json()}
    dp_before = pats_before["dynamic-programming"]
    assert dp_before["solvedCount"] == 0

    r_rev = client.post(
        "/api/problems/coin-change/review",
        json={
            "grade": 3,
            "note": {
                "approach": "Updated DP note",
                "complexity": "O(A*C)",
                "gotchas": "Return -1 if unreachable",
            },
        },
    )
    assert r_rev.status_code == 204

    pats_after = {p["slug"]: p for p in client.post("/api/patterns", json={"config": config}).json()}
    dp_after = pats_after["dynamic-programming"]
    assert dp_after["solvedCount"] == 1
    assert dp_after["effectiveElo"] > dp_before["effectiveElo"]
    assert dp_after["stabilityDays"] > 0

    q_after = client.post(
        "/api/queue",
        json={"config": config, "filters": {"search": "coin", "status": "all", "pattern": None}},
    ).json()
    assert len(q_after) == 1
    assert q_after[0]["slug"] == "coin-change"
    assert q_after[0]["solveCount"] == 1
    assert q_after[0]["status"] == "solved"

    note_after = client.get("/api/problems/coin-change/note").json()
    assert note_after["approach"] == "Updated DP note"


def test_sync_endpoint_mocked_and_invalid_auth(tmp_path: Path, monkeypatch) -> None:
    db_path = tmp_path / "sync.db"
    cache_path = tmp_path / "cache.json"
    app = create_app(db_path=db_path, legacy_cache_path=cache_path, mount_static=False)
    client = TestClient(app)

    # Invalid auth input -> HTTP 400
    r_bad = client.post("/api/sync", json={"authInput": "http://not-a-cookie"})
    assert r_bad.status_code == 400

    # Mock external sync calls for catalogOnly sync
    import nextcode.server as srv
    from nextcode.sync import CatalogSyncReport

    def fake_catalog(db, **kwargs):
        db.upsert_problems([{"slug": "two-sum", "frontend_id": "1", "title": "Two Sum", "difficulty": "Easy"}])
        return CatalogSyncReport(total_problems=1, fetched_count=1, skipped=False)

    def fake_zt(db, **kwargs):
        db.upsert_zerotrac_ratings([{"slug": "two-sum", "rating": 1200.0}])
        return {"count": 1, "fetched": 1, "skipped": False}

    def fake_cf(db, **kwargs):
        return {"rows_upserted": 0, "files_fetched": 1, "files_skipped_404": 0, "skipped": False, "errors": []}

    monkeypatch.setattr(srv, "sync_problem_catalog", fake_catalog)
    monkeypatch.setattr(srv, "sync_zerotrac", fake_zt)
    monkeypatch.setattr(srv, "sync_company_frequencies", fake_cf)

    r_ok = client.post("/api/sync", json={"catalogOnly": True, "username": "alice"})
    assert r_ok.status_code == 200
    st = r_ok.json()
    assert st["connected"] is True
    assert st["source"] == "api"
    assert st["username"] == "alice"
    assert st["catalogCount"] == 1
    assert st["zerotracCount"] == 1
