"""Unit tests for schema v2, open datasets loader, and M7 RecommendationEngine."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import httpx

from nextcode.datasets import (
    extract_slug_from_link,
    parse_company_csv,
    sync_company_frequencies,
    sync_zerotrac,
)
from nextcode.db import NextCodeDB, SCHEMA_VERSION, _SCHEMA_V1
from nextcode.engine import (
    RecommendationEngine,
    calibrate_problem_elo,
    compute_pattern_weights,
    map_problem_patterns,
)


def test_v1_to_v2_migration_and_v2_crud(tmp_path: Path) -> None:
    db_file = tmp_path / "migrate.db"
    # Create a v1 database manually
    conn = sqlite3.connect(str(db_file))
    with conn:
        conn.executescript(_SCHEMA_V1)
        conn.execute(
            "INSERT INTO problems (slug, frontend_id, title, difficulty, updated_at) "
            "VALUES ('two-sum', '1', 'Two Sum', 'Easy', 1700000000)"
        )
        conn.execute("PRAGMA user_version = 1;")
    conn.close()

    with NextCodeDB(db_file, legacy_cache_path=tmp_path / "cache.json") as db:
        assert db.schema_version == SCHEMA_VERSION == 2
        # Existing v1 data preserved
        p = db.get_problem("two-sum")
        assert p is not None and p["title"] == "Two Sum"

        # Zerotrac CRUD
        assert db.upsert_zerotrac_ratings([{"slug": "two-sum", "rating": 1205.4, "contest_slug": "wc-1"}]) == 1
        assert db.get_zerotrac_map() == {"two-sum": 1205.4}
        assert db.get_zerotrac_count() == 1

        # Company frequency CRUD (normalizes >1 to 0..1)
        assert db.upsert_company_frequencies([
            {"company": "Google", "window": "30d", "slug": "two-sum", "frequency": 88.5},
            {"company": "Meta", "window": "all", "slug": "two-sum", "frequency": 0.92},
        ]) == 2
        cmap = db.get_company_frequencies_map()
        assert len(cmap["two-sum"]) == 2
        assert abs(cmap["two-sum"][0]["freq"] - 0.92) < 1e-6

        # Reviews CRUD
        rid = db.add_review("alice", "two-sum", 3, reviewed_at=1700001000.0)
        assert rid > 0
        revs = db.get_reviews("alice")
        assert len(revs) == 1 and revs[0]["grade"] == 3

        # Pins CRUD
        assert db.toggle_pin("alice", "two-sum") is True
        assert db.get_pinned_slugs("alice") == {"two-sum"}
        assert db.toggle_pin("alice", "two-sum") is False
        assert db.get_pinned_slugs("alice") == set()

        # Notes CRUD
        assert db.get_note("alice", "two-sum") is None
        db.save_note("alice", "two-sum", "Hash map", "O(n)", "Check dupes")
        note = db.get_note("alice", "two-sum")
        assert note is not None and note["approach"] == "Hash map"

        # App meta CRUD
        assert db.get_meta("active_username") is None
        db.set_meta("active_username", "alice")
        assert db.get_meta("active_username") == "alice"


def test_datasets_parsing_and_sync_with_404_and_ttl(tmp_path: Path) -> None:
    assert extract_slug_from_link("https://leetcode.com/problems/two-sum") == "two-sum"
    assert extract_slug_from_link("https://leetcode.com/problems/3sum/description/") == "3sum"
    assert extract_slug_from_link("invalid") is None

    csv_body = (
        "Difficulty,Title,Frequency,Acceptance Rate,Link,Topics\n"
        'EASY,Two Sum,100.0,0.55,https://leetcode.com/problems/two-sum,"Array, Hash Table"\n'
        'MEDIUM,3Sum,72.5,0.35,https://leetcode.com/problems/3sum,"Two Pointers"\n'
    )
    parsed = parse_company_csv(csv_body, "Google", "all")
    assert len(parsed) == 2
    assert parsed[0]["slug"] == "two-sum" and parsed[0]["frequency"] == 1.0
    assert parsed[1]["slug"] == "3sum" and abs(parsed[1]["frequency"] - 0.725) < 1e-6

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("data.json"):
            return httpx.Response(
                200,
                json=[
                    {"TitleSlug": "two-sum", "Rating": 1200.5, "ContestSlug": "wc-1", "ProblemIndex": "Q1"},
                    {"TitleSlug": "3sum", "Rating": 1550.2, "ContestSlug": "wc-2", "ProblemIndex": "Q2"},
                ],
            )
        if "Thirty%20Days" in url:
            return httpx.Response(404)
        return httpx.Response(200, text=csv_body)

    transport = httpx.MockTransport(handler)
    with NextCodeDB(tmp_path / "ds.db", legacy_cache_path=tmp_path / "cache.json") as db:
        with httpx.Client(transport=transport) as client:
            zt1 = sync_zerotrac(db, client=client)
            assert zt1["skipped"] is False and zt1["count"] == 2
            # Cached on second call
            zt2 = sync_zerotrac(db, client=client)
            assert zt2["skipped"] is True and zt2["count"] == 2

            cf1 = sync_company_frequencies(db, companies=["Google"], client=client)
            assert cf1["skipped"] is False
            assert cf1["files_fetched"] == 3
            assert cf1["files_skipped_404"] == 1
            assert cf1["rows_upserted"] == 6

            # Cached on second call
            cf2 = sync_company_frequencies(db, companies=["Google"], client=client)
            assert cf2["skipped"] is True


def test_empty_db_returns_empty_queue_cleanly(tmp_path: Path) -> None:
    with NextCodeDB(tmp_path / "empty.db", legacy_cache_path=tmp_path / "cache.json") as db:
        engine = RecommendationEngine(db)
        assert engine.compute_queue("alice", {}) == []
        pats = engine.compute_patterns("alice", {})
        assert len(pats) >= 18


def test_calibration_zerotrac_and_fallback_bounds() -> None:
    zt = {"coin-change": 1712.7}
    assert calibrate_problem_elo({"slug": "coin-change", "difficulty": "Medium"}, zt) == (1713, "zerotrac")

    e_elo, e_src = calibrate_problem_elo({"slug": "a", "difficulty": "Easy", "ac_rate": 95.0, "total_submitted": 50_000_000}, {})
    assert e_src == "calibrated" and 1100 <= e_elo <= 1500

    m_elo, m_src = calibrate_problem_elo({"slug": "b", "difficulty": "Medium", "ac_rate": 0.45, "total_submitted": 200_000}, {})
    assert m_src == "calibrated" and 1350 <= m_elo <= 2050

    h_elo, h_src = calibrate_problem_elo({"slug": "c", "difficulty": "Hard", "ac_rate": 10.0, "total_submitted": 500}, {})
    assert h_src == "calibrated" and 1800 <= h_elo <= 2700


def test_three_tier_specificity_q_matrix() -> None:
    """3-Tier Q-Matrix gives Tier-1 patterns >0.90 over Tier-3 generic containers."""
    prim, w = compute_pattern_weights("max-window", ["array", "sliding-window"])
    assert prim == "sliding-window"
    assert abs(sum(w.values()) - 1.0) < 1e-9
    assert w["sliding-window"] > 0.90
    assert w["array"] < 0.10

    # Tier 1 + Tier 2 + Tier 3
    prim2, w2 = compute_pattern_weights("dp-hash-arr", ["array", "hash-table", "dynamic-programming"])
    assert prim2 == "dynamic-programming"
    assert abs(sum(w2.values()) - 1.0) < 1e-9
    assert w2["dynamic-programming"] > w2["hash-table"] > w2["array"]

    # Tier 2 + Tier 3 (no Tier 1 -> Tier 2 gets 1.0, Tier 3 gets 0.05)
    prim3, w3 = compute_pattern_weights("two-sum", ["array", "hash-table"])
    assert prim3 == "hash-table"
    assert w3["hash-table"] > 0.90

    # Tier 3 only -> uniform 0.5 / 0.5, tie broken by specificity rank
    prim4, w4 = compute_pattern_weights("str-arr", ["array", "string"])
    assert prim4 == "string"
    assert abs(w4["string"] - 0.5) < 1e-9
    assert abs(w4["array"] - 0.5) < 1e-9

    # map_problem_patterns agrees with compute_pattern_weights
    mp_prim, mp_list = map_problem_patterns("max-window", ["array", "sliding-window"])
    assert mp_prim == prim and mp_list == ["sliding-window", "array"]


def test_hierarchical_skill_transfer_to_unseen_pattern(tmp_path: Path) -> None:
    """Solving Hard graph problems raises global theta0 and improves unseen trie Elo."""
    now = 1_750_000_000.0
    day = 86400.0

    with NextCodeDB(tmp_path / "hier.db", legacy_cache_path=tmp_path / "cache.json") as db:
        db.upsert_problems([
            {"slug": f"hard-graph-{i}", "frontend_id": str(2000 + i), "title": f"Hard Graph {i}", "difficulty": "Hard", "topic_tags": ["graph"]}
            for i in range(5)
        ])
        db.upsert_zerotrac_ratings([
            {"slug": f"hard-graph-{i}", "rating": 2000 + i * 40}
            for i in range(5)
        ])

        engine = RecommendationEngine(db)
        baseline = {p["slug"]: p for p in engine.compute_patterns("u", {}, now_ts=now)}
        assert baseline["trie"]["effectiveElo"] == 1450
        assert baseline["graph"]["effectiveElo"] == 1450

        for i in range(5):
            db.add_review("u", f"hard-graph-{i}", 3, reviewed_at=now - (10 - i) * day)

        after = {p["slug"]: p for p in engine.compute_patterns("u", {}, now_ts=now)}
        # Unseen pattern `trie` inherits raised global skill theta0
        assert after["trie"]["solvedCount"] == 0
        assert after["trie"]["effectiveElo"] > baseline["trie"]["effectiveElo"] + 100
        # Observed `graph` is even higher than unseen `trie`
        assert after["graph"]["effectiveElo"] > after["trie"]["effectiveElo"]


def test_asymmetric_episode_grouping_and_compile_error_forgiveness(tmp_path: Path) -> None:
    """12h post-AC refactor merge, 24h pre-AC overnight struggle merge, CE ignored."""
    now = 1_750_000_000.0
    hour = 3600

    with NextCodeDB(tmp_path / "episodes.db", legacy_cache_path=tmp_path / "cache.json") as db:
        db.upsert_problems([
            {"slug": "p-refactor", "frontend_id": "10", "title": "Refactor", "difficulty": "Medium", "topic_tags": ["graph"]},
            {"slug": "p-overnight", "frontend_id": "11", "title": "Overnight", "difficulty": "Medium", "topic_tags": ["graph"]},
            {"slug": "p-split-fail", "frontend_id": "12", "title": "Split Fail", "difficulty": "Medium", "topic_tags": ["graph"]},
            {"slug": "p-ce-only", "frontend_id": "13", "title": "CE Only", "difficulty": "Medium", "topic_tags": ["graph"]},
            {"slug": "p-ce-then-ac", "frontend_id": "14", "title": "CE Then AC", "difficulty": "Medium", "topic_tags": ["graph"]},
        ])
        t0 = int(now - 10 * 86400)
        db.upsert_submissions("alice", [
            # 1) AC then refactor AC 6h later (<12h) => 1 episode; then AC 13h later (>=12h) => 2nd episode
            {"id": "r1", "title_slug": "p-refactor", "status_display": "Accepted", "timestamp": t0},
            {"id": "r2", "title_slug": "p-refactor", "status_display": "Accepted", "timestamp": t0 + 6 * hour},
            {"id": "r3", "title_slug": "p-refactor", "status_display": "Accepted", "timestamp": t0 + 19 * hour},
            # 2) WA then overnight AC 18h later (<24h without AC) => 1 PASS episode (wa_count=1)
            {"id": "o1", "title_slug": "p-overnight", "status_display": "Wrong Answer", "timestamp": t0},
            {"id": "o2", "title_slug": "p-overnight", "status_display": "Accepted", "timestamp": t0 + 18 * hour},
            # 3) WA then AC 25h later (>=24h without AC) => 2 episodes (1 FAIL, 1 PASS)
            {"id": "s1", "title_slug": "p-split-fail", "status_display": "Wrong Answer", "timestamp": t0},
            {"id": "s2", "title_slug": "p-split-fail", "status_display": "Accepted", "timestamp": t0 + 25 * hour},
            # 4) Compile Error ONLY => completely skipped (0 events)
            {"id": "ce1", "title_slug": "p-ce-only", "status_display": "Compile Error", "timestamp": t0},
            {"id": "ce2", "title_slug": "p-ce-only", "status_display": "Compile Error", "timestamp": t0 + 60},
            # 5) Compile Error then AC => 1 PASS episode with wa_count == 0
            {"id": "ca1", "title_slug": "p-ce-then-ac", "status_display": "Compile Error", "timestamp": t0},
            {"id": "ca2", "title_slug": "p-ce-then-ac", "status_display": "Accepted", "timestamp": t0 + 120},
        ])

        engine = RecommendationEngine(db)
        events, prob_state = engine._build_events("alice", now)

        by_slug: dict[str, list] = {}
        for ev in events:
            by_slug.setdefault(ev.slug, []).append(ev)

        assert len(by_slug["p-refactor"]) == 2
        assert prob_state["p-refactor"].solve_count == 2

        assert len(by_slug["p-overnight"]) == 1
        assert by_slug["p-overnight"][0].wa_count == 1
        assert prob_state["p-overnight"].solve_count == 1

        assert len(by_slug["p-split-fail"]) == 2
        assert by_slug["p-split-fail"][0].rating.name == "Again"
        assert by_slug["p-split-fail"][1].rating.name == "Good"

        assert "p-ce-only" not in by_slug
        assert "p-ce-only" not in prob_state

        assert len(by_slug["p-ce-then-ac"]) == 1
        assert by_slug["p-ce-then-ac"][0].wa_count == 0


def test_editorial_guard_and_burst_copy_guard(tmp_path: Path) -> None:
    """Tiny eta=0.03 damps +800 Elo 1-shot ACs; <4m burst-copy guard damps strongly."""
    now = 1_750_000_000.0

    with NextCodeDB(tmp_path / "eta.db", legacy_cache_path=tmp_path / "cache.json") as db:
        db.upsert_problems([
            {"slug": "dp-1450", "frontend_id": "100", "title": "Normal DP", "difficulty": "Medium", "topic_tags": ["dynamic-programming"]},
            {"slug": "dp-2250", "frontend_id": "200", "title": "Insane DP", "difficulty": "Hard", "topic_tags": ["dynamic-programming"]},
            {"slug": "dp-2260", "frontend_id": "201", "title": "Insane DP 2", "difficulty": "Hard", "topic_tags": ["dynamic-programming"]},
        ])
        db.upsert_zerotrac_ratings([
            {"slug": "dp-1450", "rating": 1450},
            {"slug": "dp-2250", "rating": 2250},
            {"slug": "dp-2260", "rating": 2260},
        ])

        engine = RecommendationEngine(db)

        # User A: Genuine struggle (1 WA then AC -> eta=0.0) on +800 Elo problem
        db.upsert_submissions("genuine", [
            {"id": "g1", "title_slug": "dp-2250", "status_display": "Wrong Answer", "timestamp": int(now - 600)},
            {"id": "g2", "title_slug": "dp-2250", "status_display": "Accepted", "timestamp": int(now - 300)},
        ])
        # User B: Suspicious 1-shot AC (wa_count=0 -> eta=0.03) on same +800 Elo problem
        db.upsert_submissions("oneshot", [
            {"id": "o1", "title_slug": "dp-2250", "status_display": "Accepted", "timestamp": int(now - 300)},
        ])
        # User C: Burst-copy (two >=1500 1-shot ACs 90s apart < 4m -> 2nd gets eta=0.65)
        db.upsert_submissions("burst", [
            {"id": "b1", "title_slug": "dp-2250", "status_display": "Accepted", "timestamp": int(now - 300)},
            {"id": "b2", "title_slug": "dp-2260", "status_display": "Accepted", "timestamp": int(now - 210)},
        ])
        # User D: Same two solves 10 minutes apart (>= 4m -> normal eta=0.03 on both)
        db.upsert_submissions("spaced", [
            {"id": "sp1", "title_slug": "dp-2250", "status_display": "Accepted", "timestamp": int(now - 900)},
            {"id": "sp2", "title_slug": "dp-2260", "status_display": "Accepted", "timestamp": int(now - 300)},
        ])

        elo_genuine = {p["slug"]: p["effectiveElo"] for p in engine.compute_patterns("genuine", {}, now_ts=now)}["dynamic-programming"]
        elo_oneshot = {p["slug"]: p["effectiveElo"] for p in engine.compute_patterns("oneshot", {}, now_ts=now)}["dynamic-programming"]
        elo_burst = {p["slug"]: p["effectiveElo"] for p in engine.compute_patterns("burst", {}, now_ts=now)}["dynamic-programming"]
        elo_spaced = {p["slug"]: p["effectiveElo"] for p in engine.compute_patterns("spaced", {}, now_ts=now)}["dynamic-programming"]

        # 1-shot +800 Elo AC is significantly damped vs genuine multi-attempt AC
        assert elo_oneshot < elo_genuine - 40
        # Burst-copy <4m 2nd AC adds practically nothing vs spaced 2nd AC
        assert elo_burst < elo_spaced - 20
        assert (elo_burst - elo_oneshot) < 15

        # Normal solve at user's own level (1450): minimal difference between eta=0.03 and eta=0.0
        db.upsert_submissions("norm_clean", [
            {"id": "nc1", "title_slug": "dp-1450", "status_display": "Accepted", "timestamp": int(now - 300)},
        ])
        db.upsert_submissions("norm_wa", [
            {"id": "nw1", "title_slug": "dp-1450", "status_display": "Wrong Answer", "timestamp": int(now - 400)},
            {"id": "nw2", "title_slug": "dp-1450", "status_display": "Accepted", "timestamp": int(now - 300)},
        ])
        elo_nc = {p["slug"]: p["effectiveElo"] for p in engine.compute_patterns("norm_clean", {}, now_ts=now)}["dynamic-programming"]
        elo_nw = {p["slug"]: p["effectiveElo"] for p in engine.compute_patterns("norm_wa", {}, now_ts=now)}["dynamic-programming"]
        assert abs(elo_nw - elo_nc) <= 10


def test_failing_while_rusty_never_increases_effective_elo(tmp_path: Path) -> None:
    """Critical invariant: Failing a problem MUST NEVER jump effectiveElo upward."""
    now = 1_750_000_000.0
    day = 86400.0

    with NextCodeDB(tmp_path / "rust.db", legacy_cache_path=tmp_path / "cache.json") as db:
        db.upsert_problems([
            {
                "slug": "coin-change",
                "frontend_id": "322",
                "title": "Coin Change",
                "difficulty": "Medium",
                "topic_tags": ["dynamic-programming"],
            },
            {
                "slug": "edit-distance",
                "frontend_id": "72",
                "title": "Edit Distance",
                "difficulty": "Medium",
                "topic_tags": ["dynamic-programming"],
            },
            {
                "slug": "burst-balloons",
                "frontend_id": "312",
                "title": "Burst Balloons",
                "difficulty": "Hard",
                "topic_tags": ["dynamic-programming"],
            },
        ])
        db.upsert_zerotrac_ratings([
            {"slug": "coin-change", "rating": 1650},
            {"slug": "edit-distance", "rating": 1700},
            {"slug": "burst-balloons", "rating": 2100},
        ])

        engine = RecommendationEngine(db)

        # Case 1: Untouched pattern -> Fail strictly drops effectiveElo
        pat_untouched = {p["slug"]: p for p in engine.compute_patterns("u1", {}, now_ts=now)}["dynamic-programming"]
        assert pat_untouched["effectiveElo"] == pat_untouched["peakElo"]
        db.add_review("u1", "coin-change", 1, reviewed_at=now)
        pat_after_first_fail = {p["slug"]: p for p in engine.compute_patterns("u1", {}, now_ts=now)}["dynamic-programming"]
        assert pat_after_first_fail["effectiveElo"] == pat_after_first_fail["peakElo"]
        assert pat_after_first_fail["effectiveElo"] < pat_untouched["effectiveElo"]

        # Case 2: Practiced pattern that became heavily rusty (1 solve 45 days ago) -> Fail today
        db.add_review("u2", "coin-change", 3, reviewed_at=now - 45 * day)
        pat_rusty = {p["slug"]: p for p in engine.compute_patterns("u2", {}, now_ts=now)}["dynamic-programming"]
        assert pat_rusty["retention"] < 0.70
        # M7 reports clean Hierarchical Elo without synthetic rust subtraction
        assert pat_rusty["effectiveElo"] == pat_rusty["peakElo"]

        # Fail today while rusty (even a stretch or an in-reach problem) -> strictly lowers effectiveElo
        db.add_review("u2", "edit-distance", 1, reviewed_at=now)
        pat_after_fail = {p["slug"]: p for p in engine.compute_patterns("u2", {}, now_ts=now)}["dynamic-programming"]

        assert pat_after_fail["peakElo"] < pat_rusty["peakElo"]
        assert pat_after_fail["retention"] <= pat_rusty["retention"]
        assert pat_after_fail["effectiveElo"] < pat_rusty["effectiveElo"]

        # Consecutive second fail shortly after still never increases effectiveElo
        db.add_review("u2", "coin-change", 1, reviewed_at=now + 60)
        pat_after_fail2 = {p["slug"]: p for p in engine.compute_patterns("u2", {}, now_ts=now + 60)}["dynamic-programming"]
        assert pat_after_fail2["effectiveElo"] <= pat_after_fail["effectiveElo"]

        # Case 3: Freshly practiced pattern (high retention) -> Fail today drops effectiveElo
        db.add_review("u3", "coin-change", 3, reviewed_at=now - 1 * day)
        pat_fresh = {p["slug"]: p for p in engine.compute_patterns("u3", {}, now_ts=now)}["dynamic-programming"]
        assert pat_fresh["retention"] > 0.90
        db.add_review("u3", "edit-distance", 1, reviewed_at=now)
        pat_fresh_fail = {p["slug"]: p for p in engine.compute_patterns("u3", {}, now_ts=now)}["dynamic-programming"]
        assert pat_fresh_fail["effectiveElo"] < pat_fresh["effectiveElo"]


def test_stretch_fail_guard_skips_fsrs_lapse(tmp_path: Path) -> None:
    """Failing a >+200 Elo stretch updates Glicko only and does NOT trigger FSRS lapse."""
    now = 1_750_000_000.0
    day = 86400.0

    with NextCodeDB(tmp_path / "stretch.db", legacy_cache_path=tmp_path / "cache.json") as db:
        db.upsert_problems([
            {"slug": "dp-mid", "frontend_id": "10", "title": "Mid DP", "difficulty": "Medium", "topic_tags": ["dynamic-programming"]},
            {"slug": "dp-huge", "frontend_id": "11", "title": "Huge DP", "difficulty": "Hard", "topic_tags": ["dynamic-programming"]},
        ])
        db.upsert_zerotrac_ratings([
            {"slug": "dp-mid", "rating": 1500},
            {"slug": "dp-huge", "rating": 2200},
        ])

        engine = RecommendationEngine(db)
        # Establish solid FSRS card on DP
        db.add_review("u1", "dp-mid", 3, reviewed_at=now - 10 * day)
        db.add_review("u1", "dp-mid", 3, reviewed_at=now - 2 * day)
        before = {p["slug"]: p for p in engine.compute_patterns("u1", {}, now_ts=now)}["dynamic-programming"]
        assert before["stabilityDays"] > 4.0

        # Fail huge +600 Elo stretch -> Glicko drops slightly, FSRS stability & retention UNCHANGED
        db.add_review("u1", "dp-huge", 1, reviewed_at=now)
        after_stretch = {p["slug"]: p for p in engine.compute_patterns("u1", {}, now_ts=now)}["dynamic-programming"]
        assert after_stretch["effectiveElo"] < before["effectiveElo"]
        assert after_stretch["stabilityDays"] == before["stabilityDays"]
        assert after_stretch["retention"] == before["retention"]

        # Fail an in-reach problem (1500 <= theta_eff + 200) -> FSRS lapse DOES occur
        db.add_review("u1", "dp-mid", 1, reviewed_at=now + 60)
        after_in_reach = {p["slug"]: p for p in engine.compute_patterns("u1", {}, now_ts=now + 60)}["dynamic-programming"]
        assert after_in_reach["stabilityDays"] < before["stabilityDays"]


def test_mastery_dominance_retirement_and_exemptions(tmp_path: Path) -> None:
    """Cleanly solved problems >250 Elo below skill retire unless pinned or company staple."""
    now = 1_750_000_000.0
    day = 86400.0

    with NextCodeDB(tmp_path / "retire.db", legacy_cache_path=tmp_path / "cache.json") as db:
        db.upsert_problems([
            {"slug": "easy-dp-plain", "frontend_id": "1", "title": "Easy DP Plain", "difficulty": "Easy", "topic_tags": ["dynamic-programming"]},
            {"slug": "easy-dp-pinned", "frontend_id": "2", "title": "Easy DP Pinned", "difficulty": "Easy", "topic_tags": ["dynamic-programming"]},
            {"slug": "easy-dp-google", "frontend_id": "3", "title": "Easy DP Google", "difficulty": "Easy", "topic_tags": ["dynamic-programming"]},
            {"slug": "hard-dp-1", "frontend_id": "4", "title": "Hard DP 1", "difficulty": "Hard", "topic_tags": ["dynamic-programming"]},
            {"slug": "hard-dp-2", "frontend_id": "5", "title": "Hard DP 2", "difficulty": "Hard", "topic_tags": ["dynamic-programming"]},
            {"slug": "hard-dp-3", "frontend_id": "6", "title": "Hard DP 3", "difficulty": "Hard", "topic_tags": ["dynamic-programming"]},
        ])
        db.upsert_zerotrac_ratings([
            {"slug": "easy-dp-plain", "rating": 1150},
            {"slug": "easy-dp-pinned", "rating": 1150},
            {"slug": "easy-dp-google", "rating": 1150},
            {"slug": "hard-dp-1", "rating": 2050},
            {"slug": "hard-dp-2", "rating": 2100},
            {"slug": "hard-dp-3", "rating": 2150},
        ])
        db.upsert_company_frequencies([
            {"company": "Google", "window": "3m", "slug": "easy-dp-google", "frequency": 0.75},
        ])

        # Solved the 3 easy problems 40 days ago, then leveled up DP past 1800 Elo
        for slug in ("easy-dp-plain", "easy-dp-pinned", "easy-dp-google"):
            db.add_review("alice", slug, 3, reviewed_at=now - 40 * day)
        db.add_review("alice", "hard-dp-1", 3, reviewed_at=now - 35 * day)
        db.add_review("alice", "hard-dp-2", 3, reviewed_at=now - 34 * day)
        db.add_review("alice", "hard-dp-3", 3, reviewed_at=now - 33 * day)
        db.toggle_pin("alice", "easy-dp-pinned")

        engine = RecommendationEngine(db)
        dp_state = {p["slug"]: p for p in engine.compute_patterns("alice", {}, now_ts=now)}["dynamic-programming"]
        assert dp_state["effectiveElo"] > 1150 + 250

        q = engine.compute_queue(
            "alice",
            {"companyWeights": {"Google": 1.0}, "companyWindow": "3m"},
            now_ts=now,
        )
        by_slug = {c["slug"]: c for c in q}
        # Plain easy problem retires from `due` -> `solved`
        assert by_slug["easy-dp-plain"]["status"] == "solved"
        # Pinned and >=0.40 target-company staple remain `due`
        assert by_slug["easy-dp-pinned"]["status"] == "due"
        assert by_slug["easy-dp-google"]["status"] == "due"


def test_clean_good_or_easy_on_easy_problem_never_lowers_elo(tmp_path: Path) -> None:
    """Monotonicity: clean Good or Easy review on a low-Elo problem NEVER drops Elo."""
    now = 1_750_000_000.0
    day = 86400.0

    with NextCodeDB(tmp_path / "mono.db", legacy_cache_path=tmp_path / "cache.json") as db:
        db.upsert_problems([
            {"slug": "h1", "frontend_id": "1", "title": "H1", "difficulty": "Hard", "topic_tags": ["graph"]},
            {"slug": "h2", "frontend_id": "2", "title": "H2", "difficulty": "Hard", "topic_tags": ["tree"]},
            {"slug": "h3", "frontend_id": "3", "title": "H3", "difficulty": "Hard", "topic_tags": ["dynamic-programming"]},
            {"slug": "e1", "frontend_id": "4", "title": "E1", "difficulty": "Easy", "topic_tags": ["dynamic-programming"]},
            {"slug": "e2", "frontend_id": "5", "title": "E2", "difficulty": "Easy", "topic_tags": ["dynamic-programming"]},
        ])
        db.upsert_zerotrac_ratings([
            {"slug": "h1", "rating": 2100},
            {"slug": "h2", "rating": 2100},
            {"slug": "h3", "rating": 2100},
            {"slug": "e1", "rating": 1100},
            {"slug": "e2", "rating": 1100},
        ])

        engine = RecommendationEngine(db)
        # Level up across 3 patterns so identifiability re-centering is also active
        db.add_review("alice", "h1", 3, reviewed_at=now - 5 * day)
        db.add_review("alice", "h2", 3, reviewed_at=now - 4 * day)
        db.add_review("alice", "h3", 3, reviewed_at=now - 3 * day)

        before = {p["slug"]: p["effectiveElo"] for p in engine.compute_patterns("alice", {}, now_ts=now)}["dynamic-programming"]
        assert before > 1600

        # Good (grade 3) on 1100-Elo Easy problem
        db.add_review("alice", "e1", 3, reviewed_at=now - 1 * day)
        after_good = {p["slug"]: p["effectiveElo"] for p in engine.compute_patterns("alice", {}, now_ts=now)}["dynamic-programming"]
        assert after_good >= before

        # Easy (grade 4) on 1100-Elo Easy problem
        db.add_review("alice", "e2", 4, reviewed_at=now)
        after_easy = {p["slug"]: p["effectiveElo"] for p in engine.compute_patterns("alice", {}, now_ts=now)}["dynamic-programming"]
        assert after_easy >= after_good


def test_hard_only_pattern_clamps_zpd_and_surfaces_most_approachable(tmp_path: Path) -> None:
    """A pattern with ONLY Hard problems must clamp ZPD to its available Elo range."""
    with NextCodeDB(tmp_path / "hard_only.db", legacy_cache_path=tmp_path / "cache.json") as db:
        db.upsert_problems([
            {
                "slug": "hard-trie-1",
                "frontend_id": "212",
                "title": "Hard Trie One",
                "difficulty": "Hard",
                "ac_rate": 38.0,
                "likes": 9000,
                "dislikes": 400,
                "topic_tags": ["trie"],
            },
            {
                "slug": "hard-trie-2",
                "frontend_id": "213",
                "title": "Hard Trie Two",
                "difficulty": "Hard",
                "ac_rate": 25.0,
                "likes": 9000,
                "dislikes": 400,
                "topic_tags": ["trie"],
            },
        ])
        db.upsert_zerotrac_ratings([
            {"slug": "hard-trie-1", "rating": 2100},
            {"slug": "hard-trie-2", "rating": 2500},
        ])

        engine = RecommendationEngine(db)
        # Untouched user has Elo 1450, raw target 1510 (far below 2100!)
        queue = engine.compute_queue("newbie", {"targetElo": 1950, "stretchElo": 60}, {"pattern": "trie"})
        assert len(queue) == 2
        first, second = queue[0], queue[1]
        assert first["slug"] == "hard-trie-1"

        fit_first = next(f for f in first["scoreFactors"] if f["key"] == "fit")
        fit_second = next(f for f in second["scoreFactors"] if f["key"] == "fit")
        # Clamped target = 2100 -> hard-trie-1 gets perfect fit 1.0 instead of starving
        assert fit_first["value"] == 1.0
        assert "Entry / Stretch" in fit_first["detail"]
        assert fit_second["value"] < fit_first["value"]
        assert first["score"] > 20.0
        assert first["score"] > second["score"]


def test_session_grouping_anti_trap_and_paid_only_skip(tmp_path: Path) -> None:
    now = 1_750_000_000.0
    with NextCodeDB(tmp_path / "misc.db", legacy_cache_path=tmp_path / "cache.json") as db:
        db.upsert_problems([
            {
                "slug": "paid-problem",
                "frontend_id": "253",
                "title": "Paid Problem",
                "difficulty": "Medium",
                "paid_only": True,
                "topic_tags": ["greedy"],
            },
            {
                "slug": "normal-dp",
                "frontend_id": "70",
                "title": "Normal DP",
                "difficulty": "Medium",
                "ac_rate": 50.0,
                "likes": 5000,
                "dislikes": 200,
                "topic_tags": ["dynamic-programming"],
            },
            {
                "slug": "trap-dp",
                "frontend_id": "1872",
                "title": "Stone Game Trap",
                "difficulty": "Medium",
                "ac_rate": 50.0,
                "likes": 5000,
                "dislikes": 200,
                "topic_tags": ["dynamic-programming", "game-theory"],
            },
        ])
        db.upsert_zerotrac_ratings([
            {"slug": "normal-dp", "rating": 1600},
            {"slug": "trap-dp", "rating": 1600},
        ])
        # Failed attempt + AC 10 mins later => 1 PASS episode (solveCount == 1)
        db.upsert_submissions("alice", [
            {"id": "1", "title_slug": "normal-dp", "status_display": "Wrong Answer", "timestamp": int(now - 3600)},
            {"id": "2", "title_slug": "normal-dp", "status_display": "Accepted", "timestamp": int(now - 3000)},
        ])

        engine = RecommendationEngine(db)
        q_anti = engine.compute_queue("alice", {"antiTrap": True}, now_ts=now)
        slugs = [c["slug"] for c in q_anti]
        assert "paid-problem" not in slugs
        assert set(slugs) == {"normal-dp", "trap-dp"}

        normal_item = next(c for c in q_anti if c["slug"] == "normal-dp")
        assert normal_item["solveCount"] == 1
        assert normal_item["status"] == "solved"

        trap_on = next(c for c in q_anti if c["slug"] == "trap-dp")
        q_no_anti = engine.compute_queue("alice", {"antiTrap": False}, now_ts=now)
        trap_off = next(c for c in q_no_anti if c["slug"] == "trap-dp")
        assert trap_off["score"] > trap_on["score"]


def test_pass_only_prereq_compression_never_cascades_on_fail(tmp_path: Path) -> None:
    """Clean pass compresses overdue prerequisites (R < 0.90); fails NEVER cascade."""
    now = 1_750_000_000.0
    day = 86400.0

    with NextCodeDB(tmp_path / "prereq.db", legacy_cache_path=tmp_path / "cache.json") as db:
        db.upsert_problems([
            {"slug": "bfs-1", "frontend_id": "1", "title": "BFS", "difficulty": "Medium", "topic_tags": ["graph"]},
            {"slug": "dijkstra-1", "frontend_id": "2", "title": "Dijkstra", "difficulty": "Medium", "topic_tags": ["shortest-path"]},
        ])
        db.upsert_zerotrac_ratings([
            {"slug": "bfs-1", "rating": 1500},
            {"slug": "dijkstra-1", "rating": 1650},
        ])

        engine = RecommendationEngine(db)
        # Practice `graph` 30 days ago so it is overdue (R < 0.90)
        db.add_review("u_pass", "bfs-1", 3, reviewed_at=now - 30 * day)
        db.add_review("u_fail", "bfs-1", 3, reviewed_at=now - 30 * day)

        base_graph = {p["slug"]: p for p in engine.compute_patterns("u_pass", {"fireTransfer": 0.8}, now_ts=now)}["graph"]
        assert base_graph["retention"] < 0.90

        # Passing `shortest-path` (encompasses `graph` w=0.55) compresses `graph` retention & stability
        db.add_review("u_pass", "dijkstra-1", 3, reviewed_at=now)
        after_pass = {p["slug"]: p for p in engine.compute_patterns("u_pass", {"fireTransfer": 0.8}, now_ts=now)}["graph"]
        assert after_pass["retention"] > base_graph["retention"]
        assert after_pass["stabilityDays"] >= base_graph["stabilityDays"]

        # Failing `shortest-path` NEVER cascades downward to `graph`
        db.add_review("u_fail", "dijkstra-1", 1, reviewed_at=now)
        after_fail = {p["slug"]: p for p in engine.compute_patterns("u_fail", {"fireTransfer": 0.8}, now_ts=now)}["graph"]
        assert after_fail["retention"] == base_graph["retention"]
        assert after_fail["stabilityDays"] == base_graph["stabilityDays"]


def test_company_backoff_smoothing_interleaving_and_reachability_guard(tmp_path: Path) -> None:
    """Verify backoff smoothing, Stage-1 interleaving penalty, and reachability guard."""
    now = 1_750_000_000.0
    day = 86400.0

    with NextCodeDB(tmp_path / "stage12.db", legacy_cache_path=tmp_path / "cache.json") as db:
        db.upsert_problems([
            {"slug": "dp-done", "frontend_id": "1", "title": "DP Done", "difficulty": "Medium", "topic_tags": ["dynamic-programming"]},
            {"slug": "dp-next", "frontend_id": "2", "title": "DP Next", "difficulty": "Medium", "topic_tags": ["dynamic-programming"]},
            {"slug": "graph-next", "frontend_id": "3", "title": "Graph Next", "difficulty": "Medium", "topic_tags": ["graph"]},
            {"slug": "graph-far-attempt", "frontend_id": "4", "title": "Graph Far", "difficulty": "Hard", "topic_tags": ["graph"]},
        ])
        db.upsert_zerotrac_ratings([
            {"slug": "dp-done", "rating": 1500},
            {"slug": "dp-next", "rating": 1520},
            {"slug": "graph-next", "rating": 1520},
            {"slug": "graph-far-attempt", "rating": 2300},
        ])
        # Google has 3m=0.80, 6m=0.60, NO 30d -> 30d backoff should be 0.20*0.80 + 0.05*0.60 = 0.19
        db.upsert_company_frequencies([
            {"company": "Google", "window": "3m", "slug": "graph-next", "frequency": 0.80},
            {"company": "Google", "window": "6m", "slug": "graph-next", "frequency": 0.60},
        ])

        # User just finished a DP problem -> DP gets interleaving penalty x0.55
        db.add_review("alice", "dp-done", 3, reviewed_at=now - 3600)
        # User attempted an out-of-reach Hard graph problem (2300 > ~1450 + 250)
        db.upsert_submissions("alice", [
            {"id": "f1", "title_slug": "graph-far-attempt", "status_display": "Wrong Answer", "timestamp": int(now - 2 * day)},
        ])

        engine = RecommendationEngine(db)
        q = engine.compute_queue(
            "alice",
            {"companyWindow": "30d", "companyWeights": {"Google": 1.0}},
            now_ts=now,
        )
        by_slug = {c["slug"]: c for c in q}

        # Backoff smoothing produces 0.19 for Google under 30d window
        g_comp = next(c for c in by_slug["graph-next"]["companies"] if c["name"] == "Google")
        assert abs(g_comp["freq"] - 0.19) < 1e-4

        # Interleaving penalty shows up on DP when unfiltered, but disappears when filtered to DP
        dp_pat_factor = next(f for f in by_slug["dp-next"]["scoreFactors"] if f["key"] == "pattern")
        assert "interleaving" in dp_pat_factor["detail"]

        q_dp_only = engine.compute_queue("alice", {}, {"pattern": "dynamic-programming"}, now_ts=now)
        dp_filtered_factor = next(
            f for f in next(c for c in q_dp_only if c["slug"] == "dp-next")["scoreFactors"] if f["key"] == "pattern"
        )
        assert "interleaving" not in dp_filtered_factor["detail"]

        # Reachability guard damps the far-above-skill attempted problem
        far_fresh = next(f for f in by_slug["graph-far-attempt"]["scoreFactors"] if f["key"] == "freshness")
        assert by_slug["graph-far-attempt"]["status"] == "attempted"
        assert far_fresh["value"] < 0.40
        assert "reachability guard" in far_fresh["detail"]

