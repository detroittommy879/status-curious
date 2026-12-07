from __future__ import annotations

import concurrent.futures
import copy
import json
import os
import sqlite3
import stat
import time
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import Database
from app.main import create_app
from app.security import create_form_token, rate_limiter

SEED_DIR = Path(__file__).resolve().parent.parent / "surveys"


class FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture()
def make_client(tmp_path: Path):
    def _factory(**overrides) -> TestClient:
        rate_limiter.set_clock(time.monotonic)
        rate_limiter.reset()
        db_file = overrides.pop("database_path", str(tmp_path / f"test-{uuid.uuid4().hex[:8]}.db"))
        cfg = Settings(
            base_path="/surveys",
            database_path=db_file,
            seed_dir=str(SEED_DIR),
            admin_username="admin-surveys",
            admin_api_key="test-admin-secret-key",
            dedup_hmac_secret="test-dedup-secret",
            form_token_secret="test-form-token-secret",
            proxy_mode=overrides.pop("proxy_mode", "direct"),
            min_form_fill_seconds=overrides.pop("min_form_fill_seconds", 2.0),
            rate_limit_submit_per_min=overrides.pop("rate_limit_submit_per_min", 25),
            rate_limit_submit_per_hour=overrides.pop("rate_limit_submit_per_hour", 100),
            max_request_body_bytes=overrides.pop("max_request_body_bytes", 65536),
            soft_duplicate_threshold=overrides.pop("soft_duplicate_threshold", 2),
            **overrides,
        )
        return TestClient(create_app(cfg))

    yield _factory
    rate_limiter.set_clock(time.monotonic)
    rate_limiter.reset()


def _aged_token(client: TestClient, slug: str = "adhd-ai-sentiment", age_seconds: int = 10) -> str:
    return create_form_token(slug, client.app.state.settings, issued_at=int(time.time()) - age_seconds)


def _auth_headers(user: str | None = "admin-surveys") -> dict[str, str]:
    h = {"X-API-Key": "test-admin-secret-key"}
    if user is not None:
        h["X-Admin-User"] = user
    return h


def _valid_base_answers() -> dict:
    return {
        "ai_sentiment_overall": 5,
        "ai_days_30d": "days_10_19",
        "ai_coding_use_cases": ["explain_debug", "generate_code"],
        "ai_task_effect_30d": "somewhat_easier",
        "ai_experienced_benefits": ["start_task", "understand_code"],
        "ai_concerns": ["review_drain", "sidetracked"],
        "coding_role": "swe",
        "paid_coding": "yes",
        "enjoy_implementation": "quite_a_bit",
        "workplace_ai_pressure": "some",
    }


def test_multilingual_unicode_save_export_and_fallback(make_client) -> None:
    client = make_client()

    # Fallback when browser language unavailable (e.g. Klingon/French -> en)
    r_fb = client.get("/surveys/api/surveys/adhd-ai-sentiment", headers={"Accept-Language": "fr-FR,fr;q=0.9"})
    assert r_fb.status_code == 200
    assert r_fb.json()["resolved_locale"] == "en"

    samples = [
        ("en", "adhd-programmers", "Helpful for starting tasks, tiring for huge PRs."),
        ("zh-Hans", "general-dev", "用来拆解复杂报错很顺手，但审查长代码很累。"),
        ("hi", "adhd-programmers", "शुरुआत करने में मदद मिलती है, पर कभी-कभी ध्यान भटक जाता है।"),
        ("es", "general-dev", "Útil para depurar código ajeno; prefiero escribir la lógica principal."),
    ]

    for loc, src, comment in samples:
        ans = {**_valid_base_answers(), "closing_comments": comment}
        res = client.post(
            "/surveys/api/surveys/adhd-ai-sentiment/responses",
            json={
                "answers": ans,
                "idempotency_key": f"loc-{loc}-{uuid.uuid4().hex}",
                "schema_version": "2.1.1",
                "response_locale": loc,
                "recruitment_source": src,
                "form_token": _aged_token(client),
            },
        )
        assert res.status_code == 201, res.text

    # Admin CSV & JSON exports preserve intact Unicode & stable IDs
    csv_r = client.get("/surveys/api/admin/surveys/adhd-ai-sentiment/export?format=csv", headers=_auth_headers())
    assert csv_r.status_code == 200
    for loc, src, comment in samples:
        assert loc in csv_r.text
        assert src in csv_r.text
        assert comment in csv_r.text

    json_r = client.get("/surveys/api/admin/surveys/adhd-ai-sentiment/export?format=json", headers=_auth_headers())
    assert json_r.status_code == 200
    exported = json_r.json()["responses"]
    assert len(exported) == 4
    assert {r["response_locale"] for r in exported} == {"en", "zh-Hans", "hi", "es"}
    assert all(r["schema_version"] == "2.1.1" for r in exported)


def test_validation_boundaries_zero_rows_and_optional_skips(make_client) -> None:
    client = make_client(max_request_body_bytes=4096)

    # 1. Missing required field -> 422
    r_miss = client.post(
        "/surveys/api/surveys/adhd-ai-sentiment/responses",
        json={
            "answers": {"ai_days_30d": "days_0", "ai_ever_used": "no_never"},
            "idempotency_key": uuid.uuid4().hex,
            "form_token": _aged_token(client),
        },
    )
    assert r_miss.status_code == 422

    # 2. Unknown option -> 422
    r_unk = client.post(
        "/surveys/api/surveys/adhd-ai-sentiment/responses",
        json={
            "answers": {"ai_sentiment_overall": 4, "ai_days_30d": "days_999"},
            "idempotency_key": uuid.uuid4().hex,
            "form_token": _aged_token(client),
        },
    )
    assert r_unk.status_code == 422

    # 3. Wrong field type & out-of-range scale (0 and 8 vs valid 1 and 7)
    for bad_scale in (0, 8, "high", True):
        r_bad = client.post(
            "/surveys/api/surveys/adhd-ai-sentiment/responses",
            json={
                "answers": {"ai_sentiment_overall": bad_scale, "ai_days_30d": "days_1_2"},
                "idempotency_key": uuid.uuid4().hex,
                "form_token": _aged_token(client),
            },
        )
        assert r_bad.status_code == 422

    # 4. Exclusive option paired with another option -> 422
    r_excl = client.post(
        "/surveys/api/surveys/adhd-ai-sentiment/responses",
        json={
            "answers": {
                "ai_sentiment_overall": 4,
                "ai_days_30d": "days_1_2",
                "ai_concerns": ["none", "environment"],
            },
            "idempotency_key": uuid.uuid4().hex,
            "form_token": _aged_token(client),
        },
    )
    assert r_excl.status_code == 422

    # 5. Text max_length + 1 (201 for other_conditions_text, max=200) -> 422
    r_over = client.post(
        "/surveys/api/surveys/adhd-ai-sentiment/responses",
        json={
            "answers": {
                "ai_sentiment_overall": "no_opinion",
                "ai_days_30d": "days_0",
                "ai_ever_used": "no_never",
                "other_conditions_text": "a" * 201,
            },
            "idempotency_key": uuid.uuid4().hex,
            "form_token": _aged_token(client),
        },
    )
    assert r_over.status_code == 422

    # 6. Oversized HTTP request body -> 413
    r_big = client.post(
        "/surveys/api/surveys/adhd-ai-sentiment/responses",
        json={
            "answers": {"closing_comments": "x" * 5000},
            "idempotency_key": uuid.uuid4().hex,
            "form_token": _aged_token(client),
        },
    )
    assert r_big.status_code == 413

    # Verify ZERO rows written after all invalid attempts
    rev0 = client.get("/surveys/api/admin/surveys/adhd-ai-sentiment/review", headers=_auth_headers()).json()
    assert rev0["aggregates"]["total_responses"] == 0

    # 7. Exact boundary (200 chars) + optional questions skipped + outside-scale "no_opinion" -> 201
    r_exact = client.post(
        "/surveys/api/surveys/adhd-ai-sentiment/responses",
        json={
            "answers": {
                "ai_sentiment_overall": "no_opinion",
                "ai_days_30d": "days_0",
                "ai_ever_used": "no_never",
                "other_conditions_text": "a" * 200,
            },
            "idempotency_key": uuid.uuid4().hex,
            "form_token": _aged_token(client),
        },
    )
    assert r_exact.status_code == 201
    rev1 = client.get("/surveys/api/admin/surveys/adhd-ai-sentiment/review", headers=_auth_headers()).json()
    assert rev1["aggregates"]["total_responses"] == 1


def test_idempotency_double_tap_concurrency_and_conflict(make_client) -> None:
    client = make_client()
    key = f"idem-{uuid.uuid4().hex}"
    tok = _aged_token(client)
    ans = _valid_base_answers()

    # Two simultaneous deliveries of the same submission -> exactly 1 row
    def send_once():
        return client.post(
            "/surveys/api/surveys/adhd-ai-sentiment/responses",
            json={"answers": ans, "idempotency_key": key, "form_token": tok},
        )

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(send_once)
        f2 = pool.submit(send_once)
        r1, r2 = f1.result(), f2.result()

    assert {r1.status_code, r2.status_code}.issubset({200, 201})
    assert r1.json()["response_id"] == r2.json()["response_id"]

    # Retry after lost confirmation -> 200 with same response_id
    r3 = send_once()
    assert r3.status_code == 200
    assert r3.json()["duplicate_retry"] is True
    assert r3.json()["response_id"] == r1.json()["response_id"]

    # Reusing same idempotency_key with DIFFERENT answers -> 409 Conflict, no overwrite
    r_conflict = client.post(
        "/surveys/api/surveys/adhd-ai-sentiment/responses",
        json={"answers": {**ans, "ai_sentiment_overall": 1}, "idempotency_key": key, "form_token": tok},
    )
    assert r_conflict.status_code == 409

    # Two different people with identical answers (different idempotency_keys) BOTH succeed
    r_person2 = client.post(
        "/surveys/api/surveys/adhd-ai-sentiment/responses",
        json={"answers": ans, "idempotency_key": f"idem-{uuid.uuid4().hex}", "form_token": tok},
    )
    assert r_person2.status_code == 201
    assert r_person2.json()["response_id"] != r1.json()["response_id"]

    rev = client.get("/surveys/api/admin/surveys/adhd-ai-sentiment/review", headers=_auth_headers()).json()
    assert rev["aggregates"]["total_responses"] == 2
    # Confirm first row was NOT overwritten
    rows = client.get("/surveys/api/admin/surveys/adhd-ai-sentiment/responses", headers=_auth_headers()).json()["responses"]
    first_row = next(r for r in rows if r["id"] == r1.json()["response_id"])
    assert first_row["answers"]["ai_sentiment_overall"] == 5


def test_closed_survey_and_stale_schema_version_rejected(make_client) -> None:
    client = make_client()

    # Stale schema_version from an older draft cannot attach to changed survey
    r_stale = client.post(
        "/surveys/api/surveys/adhd-ai-sentiment/responses",
        json={
            "answers": _valid_base_answers(),
            "idempotency_key": uuid.uuid4().hex,
            "schema_version": "2.0.0",
            "form_token": _aged_token(client),
        },
    )
    assert r_stale.status_code == 409

    # Closing survey while participant has it open gives clear 403 message
    r_close = client.put(
        "/surveys/api/surveys/adhd-ai-sentiment",
        json={"status": "closed"},
        headers=_auth_headers(),
    )
    assert r_close.status_code == 200

    r_closed = client.post(
        "/surveys/api/surveys/adhd-ai-sentiment/responses",
        json={
            "answers": _valid_base_answers(),
            "idempotency_key": uuid.uuid4().hex,
            "schema_version": "2.1.1",
            "form_token": _aged_token(client),
        },
    )
    assert r_closed.status_code == 403
    assert "closed" in r_closed.json()["detail"].lower()


def test_branching_validation_and_medication_backtrack_regression(make_client) -> None:
    client = make_client()

    # Invalid branching referencing a later question is rejected when publishing a survey
    bad_survey = {
        "slug": "bad-branch-test",
        "title": "Bad Branch Test",
        "questions": [
            {
                "id": "q1",
                "type": "single_choice",
                "title": "First",
                "show_if": {"question_id": "q2", "operator": "equals", "values": ["yes"]},
                "options": [{"value": "a", "label": "A"}, {"value": "b", "label": "B"}],
            },
            {
                "id": "q2",
                "type": "single_choice",
                "title": "Second",
                "options": [{"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}],
            },
        ],
    }
    r_bad = client.post("/surveys/api/surveys", json=bad_survey, headers=_auth_headers())
    assert r_bad.status_code == 422

    # REGRESSION CASE (Item 8):
    # User selects ADHD diagnosed, medication "yes", answers medication-AI comparison ("much_more"),
    # then backtracks and changes medication to "no" and submits (even if stale hidden key arrives!).
    ans_backtracked = {
        **_valid_base_answers(),
        "adhd_status": "diagnosed",
        "adhd_meds_30d": "no",  # Changed from "yes" to "no"!
        "adhd_meds_ai_interest": "much_more",  # Stale hidden follow-up MUST be stripped!
    }
    r_sub = client.post(
        "/surveys/api/surveys/adhd-ai-sentiment/responses",
        json={
            "answers": ans_backtracked,
            "idempotency_key": uuid.uuid4().hex,
            "schema_version": "2.1.1",
            "form_token": _aged_token(client),
        },
    )
    assert r_sub.status_code == 201
    rid = r_sub.json()["response_id"]

    # 1. Verify stored DB row does NOT contain adhd_meds_ai_interest
    rows = client.get("/surveys/api/admin/surveys/adhd-ai-sentiment/responses", headers=_auth_headers()).json()["responses"]
    saved = next(r for r in rows if r["id"] == rid)
    assert "adhd_meds_ai_interest" not in saved["answers"]

    # 2. Verify CSV export marks adhd_meds_ai_interest as __NOT_SHOWN__
    csv_text = client.get("/surveys/api/admin/surveys/adhd-ai-sentiment/export?format=csv", headers=_auth_headers()).text
    assert "__NOT_SHOWN__" in csv_text
    assert "much_more" not in csv_text

    # 3. Verify review report shows 0 eligible / 0 answered / 1 not_shown for adhd_meds_ai_interest
    rev = client.get("/surveys/api/admin/surveys/adhd-ai-sentiment/review", headers=_auth_headers()).json()
    q_med_cmp = next(q for q in rev["aggregates"]["questions"] if q["id"] == "adhd_meds_ai_interest")
    assert q_med_cmp["n_eligible"] == 0
    assert q_med_cmp["n_answered"] == 0
    assert q_med_cmp["n_not_shown"] == 1


@pytest.mark.parametrize(
    "status,pattern,task_effect,eligible,compare",
    [
        ("diagnosed", "combined", "somewhat_easier", True, True),
        ("suspected", "another_pattern", "somewhat_harder", True, True),
        ("evaluating", "unsure", "no_tech_tasks", True, False),
        ("prefer_not", "combined", "no_difference", False, False),
        ("unsure", "combined", "no_difference", False, False),
        ("no_adhd", "combined", "no_difference", False, False),
        (None, "combined", "no_difference", False, False),
    ],
)
def test_self_described_pattern_and_comparison_routing(
    make_client, status, pattern, task_effect, eligible, compare
) -> None:
    client = make_client()
    answers = {
        **_valid_base_answers(),
        "adhd_pattern_self_report": pattern,
        "ai_task_effect_30d": task_effect,
        "adhd_meds_30d": "yes",
        "adhd_meds_ai_interest": "somewhat_more",
    }
    if status:
        answers["adhd_status"] = status
    response = client.post(
        "/surveys/api/surveys/adhd-ai-sentiment/responses",
        json={"answers": answers, "idempotency_key": uuid.uuid4().hex, "form_token": _aged_token(client)},
    )
    assert response.status_code == 201, response.text
    rows = client.get("/surveys/api/admin/surveys/adhd-ai-sentiment/responses", headers=_auth_headers()).json()
    saved = rows["responses"][0]["answers"]
    assert saved.get("adhd_pattern_self_report") == (pattern if eligible else None)
    assert saved.get("adhd_meds_ai_interest") == ("somewhat_more" if compare else None)
    if eligible:
        review = client.get("/surveys/api/admin/surveys/adhd-ai-sentiment/review", headers=_auth_headers()).json()
        groups = review["aggregates"]["derived_adhd_autism_groups"]
        assert [g["group"] for g in groups] == ["other_or_partial_disclosure"]


def test_separation_of_collection_and_manual_publication(make_client) -> None:
    client = make_client()

    # Lower min_responses_for_review to 3 for test
    client.put(
        "/surveys/api/surveys/adhd-ai-sentiment",
        json={"min_responses_for_review": 3, "small_group_threshold": 5},
        headers=_auth_headers(),
    )

    # Unauthenticated visitor CANNOT export, review, list raw responses, or publish
    assert client.get("/surveys/api/admin/surveys/adhd-ai-sentiment/review").status_code == 401
    assert client.get("/surveys/api/admin/surveys/adhd-ai-sentiment/export").status_code == 401
    assert client.get("/surveys/api/admin/surveys/adhd-ai-sentiment/responses").status_code == 401
    assert client.post("/surveys/api/admin/surveys/adhd-ai-sentiment/snapshots", json={}).status_code == 401

    # Public results page before publication exposes ZERO counts/charts/data
    pub_before = client.get("/surveys/api/surveys/adhd-ai-sentiment/results").json()
    assert pub_before["publication_status"] == "unpublished"
    assert pub_before["published_snapshot"] is None
    assert "total_responses" not in pub_before

    # Submit 6 responses (crossing threshold=3)
    for i in range(6):
        client.post(
            "/surveys/api/surveys/adhd-ai-sentiment/responses",
            json={
                "answers": {
                    **_valid_base_answers(),
                    "adhd_status": "diagnosed" if i < 5 else "no_adhd",  # 5 vs 1 (1 must be suppressed!)
                    "other_conditions_text": f"private note {i}",
                    "closing_comments": f"secret comment {i}",
                },
                "idempotency_key": f"pub-{i}-{uuid.uuid4().hex}",
                "schema_version": "2.1.1",
                "form_token": _aged_token(client),
            },
        )

    # Admin sees ready_for_review=True, BUT public page is STILL unchanged/unpublished!
    rev = client.get("/surveys/api/admin/surveys/adhd-ai-sentiment/review", headers=_auth_headers()).json()
    assert rev["ready_for_review"] is True
    assert rev["aggregates"]["total_responses"] == 6

    pub_still_hidden = client.get("/surveys/api/surveys/adhd-ai-sentiment/results").json()
    assert pub_still_hidden["publication_status"] == "unpublished"
    assert pub_still_hidden["published_snapshot"] is None

    # Manual publication of dated snapshot
    snap_r = client.post(
        "/surveys/api/admin/surveys/adhd-ai-sentiment/snapshots",
        json={
            "collection_continues": True,
            "small_group_threshold": 5,
            "findings_summary": "Pilot test summary checked by human.",
        },
        headers=_auth_headers(),
    )
    assert snap_r.status_code == 201

    # Public page now serves ONLY the published snapshot with small groups suppressed & private text omitted!
    pub_after = client.get("/surveys/api/surveys/adhd-ai-sentiment/results").json()
    assert pub_after["publication_status"] == "published"
    snap = pub_after["published_snapshot"]
    assert snap["total_responses"] == 6
    assert snap["collection_continues"] is True
    assert "secret comment" not in json.dumps(pub_after)
    assert "private note" not in json.dumps(pub_after)

    q_adhd = next(q for q in snap["aggregates"]["questions"] if q["id"] == "adhd_status")
    b_map = {b["value"]: b for b in q_adhd["breakdown"]}
    assert b_map["diagnosed"]["count"] == 5
    assert b_map["diagnosed"]["suppressed"] is False
    assert b_map["no_adhd"]["suppressed"] is True
    assert b_map["no_adhd"]["count"] is None


def test_rate_limit_without_cloudflare_controllable_clock_and_shared_network(make_client) -> None:
    clock = FakeClock(5000.0)
    client = make_client(
        proxy_mode="direct",
        rate_limit_submit_per_min=3,
        soft_duplicate_threshold=2,
    )
    rate_limiter.set_clock(clock)
    tok = _aged_token(client)

    # First 3 submissions from same direct peer succeed (no Cloudflare headers needed!)
    # 3rd gets duplicate_signal=True (quality signal, NOT hard-blocked on shared network!)
    for i in range(3):
        r = client.post(
            "/surveys/api/surveys/adhd-ai-sentiment/responses",
            json={"answers": _valid_base_answers(), "idempotency_key": f"rate-limit-key-{i}", "form_token": tok},
        )
        assert r.status_code == 201, r.text

    # 4th within 60s hits 429 with Retry-After guidance
    r4 = client.post(
        "/surveys/api/surveys/adhd-ai-sentiment/responses",
        json={"answers": _valid_base_answers(), "idempotency_key": "rate-limit-key-4", "form_token": tok},
    )
    assert r4.status_code == 429
    assert int(r4.headers["Retry-After"]) >= 1

    # Advance fake clock past 60s window -> recovers cleanly!
    clock.advance(61.0)
    r5 = client.post(
        "/surveys/api/surveys/adhd-ai-sentiment/responses",
        json={"answers": _valid_base_answers(), "idempotency_key": "rate-limit-key-5", "form_token": tok},
    )
    assert r5.status_code == 201, r5.text

    # Verify duplicate_signal was recorded on the 3rd+ submissions
    rev = client.get("/surveys/api/admin/surveys/adhd-ai-sentiment/review", headers=_auth_headers()).json()
    assert rev["aggregates"]["total_responses"] == 4
    assert rev["aggregates"]["duplicate_signal_count"] >= 2


def test_db_write_failure_restart_and_backup_restore(make_client, tmp_path: Path) -> None:
    db_path = tmp_path / "persist.db"
    client = make_client(database_path=str(db_path))

    # Save 1 response + publish snapshot
    r1 = client.post(
        "/surveys/api/surveys/adhd-ai-sentiment/responses",
        json={
            "answers": _valid_base_answers(),
            "idempotency_key": "backup-resp-1",
            "form_token": _aged_token(client),
        },
    )
    assert r1.status_code == 201
    assert (
        client.post(
            "/surveys/api/admin/surveys/adhd-ai-sentiment/snapshots",
            json={"findings_summary": "Backup test snapshot"},
            headers=_auth_headers(),
        ).status_code
        == 201
    )

    # Simulate DB write failure (works identically under root or non-root CI/Docker)
    orig_create = client.app.state.db.create_response_idempotent

    def _fail_write(**kwargs):
        raise sqlite3.OperationalError("attempt to write a readonly database")

    client.app.state.db.create_response_idempotent = _fail_write
    try:
        r_fail = client.post(
            "/surveys/api/surveys/adhd-ai-sentiment/responses",
            json={
                "answers": _valid_base_answers(),
                "idempotency_key": "will-fail-readonly",
                "form_token": _aged_token(client),
            },
        )
        assert r_fail.status_code == 500
        assert "not saved" in r_fail.json()["detail"].lower()
    finally:
        client.app.state.db.create_response_idempotent = orig_create

    # Backup to a fresh DB path, restart fresh app pointing to restored backup, verify data + snapshot
    backup_path = tmp_path / "restored.db"
    client.app.state.db.backup_to(backup_path)

    restored_client = make_client(database_path=str(backup_path))
    rev = restored_client.get("/surveys/api/admin/surveys/adhd-ai-sentiment/review", headers=_auth_headers()).json()
    assert rev["aggregates"]["total_responses"] == 1
    pub = restored_client.get("/surveys/api/surveys/adhd-ai-sentiment/results").json()
    assert pub["publication_status"] == "published"
    assert pub["published_snapshot"]["findings_summary"] == "Backup test snapshot"


def test_missing_locale_blocks_publish_and_admin_username(make_client) -> None:
    client = make_client()

    # Dedicated admin route works, old /surveys/admin does not collide
    assert client.get("/surveys/admin-surveys").status_code == 200
    assert 'value="admin-surveys"' in client.get("/surveys/admin-surveys").text
    assert client.get("/surveys/admin").status_code == 404
    assert client.get("/surveys/api/admin/verify", headers=_auth_headers("wrong-user")).status_code == 401
    assert client.get("/surveys/api/admin/verify", headers=_auth_headers("admin-surveys")).status_code == 200

    # Publishing a locale with missing strings fails validation
    incomplete_survey = {
        "slug": "missing-i18n-test",
        "title": "Test Survey",
        "questions": [
            {
                "id": "q1",
                "type": "single_choice",
                "title": "Pick one",
                "options": [{"value": "a", "label": "A"}, {"value": "b", "label": "B"}],
            }
        ],
        "translations": {
            "es": {
                "translation_version": "1.0.0",
                "native_label": "Español",
                "status": "published",
                "title": "Encuesta",
                # Missing results_status_message and q1 translation!
            }
        },
    }
    r_inc = client.post("/surveys/api/surveys", json=incomplete_survey, headers=_auth_headers())
    assert r_inc.status_code == 422
