"""Pre-survey feedback mode, question locking, forking, share settings and seed backfill."""
from __future__ import annotations

import json
import sqlite3
import uuid
from pathlib import Path

from app.db import Database
from app.main import bump_version
from app.schemas import FeedbackConfig, SurveyCreate, SurveyUpdate
from app.seed import seed_surveys_from_dir

from tests.test_surveys import SEED_DIR, _aged_token, _auth_headers, _valid_base_answers, make_client  # noqa: F401

SLUG = "adhd-ai-sentiment"
BASE = "/surveys/api/surveys"


def _feedback_body(client, **overrides) -> dict:
    body = {
        "questions": {
            "ai_sentiment_overall": {"tags": ["good"]},
            "adhd_meds_ai_interest": {"tags": ["unclear", "too_personal"], "comment": "Too long, split it in two."},
        },
        "overall": {"fb_answers_goal": "mostly", "fb_missing": "Ask about years of experience."},
        "proposals": [{"text": "How many years have you been programming?", "why": "Experience may confound."}],
        "idempotency_key": uuid.uuid4().hex,
        "schema_version": "2.1.1",
        "form_token": _aged_token(client),
    }
    body.update(overrides)
    return body


def _draft_survey(slug: str, feedback_enabled: bool) -> dict:
    return {
        "slug": slug,
        "title": "Draft survey",
        "status": "draft",
        "questions": [
            {"id": "q1", "type": "single_choice", "title": "Pick one",
             "options": [{"value": "a", "label": "A"}, {"value": "b", "label": "B"}]},
        ],
        "feedback": {"enabled": feedback_enabled, "research_question": "Does A beat B?"},
    }


def test_feedback_form_submit_summary_and_idempotency(make_client) -> None:
    client = make_client()

    assert client.get(f"/surveys/s/{SLUG}/feedback").status_code == 200

    form = client.get(f"{BASE}/{SLUG}/feedback-form").json()
    # Reviewers see every question, including branched ones participants may never reach
    assert len(form["questions"]) == 19
    assert form["feedback"]["research_question"]
    assert [q["id"] for q in form["feedback"]["overall_questions"]][:2] == ["fb_answers_goal", "fb_length"]
    assert form["survey_url"] == f"/surveys/s/{SLUG}"

    body = _feedback_body(client)
    r1 = client.post(f"{BASE}/{SLUG}/feedback", json=body)
    assert r1.status_code == 201, r1.text
    # Network retry with the same key is a no-op
    r2 = client.post(f"{BASE}/{SLUG}/feedback", json=body)
    assert r2.status_code == 200 and r2.json()["duplicate_retry"] is True
    # Same key, different content is a conflict
    changed = {**body, "overall": {"fb_answers_goal": "not_really"}}
    assert client.post(f"{BASE}/{SLUG}/feedback", json=changed).status_code == 409

    # Feedback never touches real survey responses
    admin_survey = client.get(f"/surveys/api/admin/surveys/{SLUG}", headers=_auth_headers()).json()
    assert admin_survey["response_count"] == 0 and admin_survey["feedback_count"] == 1

    summary = client.get(f"/surveys/api/admin/surveys/{SLUG}/feedback", headers=_auth_headers()).json()
    assert summary["total_reviews"] == 1
    by_id = {q["id"]: q for q in summary["questions"]}
    assert by_id["ai_sentiment_overall"]["tags"]["good"] == 1
    meds = by_id["adhd_meds_ai_interest"]
    assert meds["tags"]["unclear"] == 1 and meds["tags"]["too_personal"] == 1
    assert meds["comments"][0]["text"] == "Too long, split it in two."
    assert meds["comments"][0]["seen_title"] is None  # wording unchanged since the review
    goal = next(q for q in summary["overall"] if q["id"] == "fb_answers_goal")
    assert next(b for b in goal["breakdown"] if b["value"] == "mostly")["count"] == 1
    assert summary["proposals"][0]["text"].startswith("How many years")

    # Hidden reviews drop out of the summary but stay listed
    fid = r1.json()["feedback_id"]
    client.patch(f"/surveys/api/admin/surveys/{SLUG}/feedback/{fid}?is_hidden=true", headers=_auth_headers())
    summary = client.get(f"/surveys/api/admin/surveys/{SLUG}/feedback", headers=_auth_headers()).json()
    assert summary["total_reviews"] == 0 and len(summary["submissions"]) == 1


def test_feedback_validation_rejections(make_client) -> None:
    client = make_client()
    url = f"{BASE}/{SLUG}/feedback"

    empty = _feedback_body(client, questions={}, overall={}, proposals=[])
    assert client.post(url, json=empty).status_code == 422

    good_plus = _feedback_body(client, questions={"ai_days_30d": {"tags": ["good", "unclear"]}})
    assert client.post(url, json=good_plus).status_code == 422

    unknown_q = _feedback_body(client, questions={"nope": {"tags": ["unclear"]}})
    assert client.post(url, json=unknown_q).status_code == 422

    bad_overall = _feedback_body(client, overall={"fb_length": "infinite"})
    assert client.post(url, json=bad_overall).status_code == 422

    honeypot = _feedback_body(client, website="http://spam")
    assert client.post(url, json=honeypot).status_code == 422

    too_fast = _feedback_body(client, form_token=_aged_token(client, age_seconds=0))
    assert client.post(url, json=too_fast).status_code == 400

    stale = _feedback_body(client, schema_version="1.0.0")
    assert client.post(url, json=stale).status_code == 409

    # Turning the review page off closes both endpoints
    cfg = client.get(f"/surveys/api/admin/surveys/{SLUG}", headers=_auth_headers()).json()["feedback"]
    client.put(f"{BASE}/{SLUG}", json={"feedback": {**cfg, "enabled": False}}, headers=_auth_headers())
    assert client.get(f"{BASE}/{SLUG}/feedback-form").status_code == 404
    assert client.post(url, json=_feedback_body(client)).status_code == 404


def test_draft_review_visibility(make_client) -> None:
    client = make_client()
    for slug, enabled in (("draft-open-review", True), ("draft-private", False)):
        r = client.post(BASE, json=_draft_survey(slug, enabled), headers=_auth_headers())
        assert r.status_code == 201, r.text

    public = {s["slug"]: s for s in client.get(BASE).json()}
    assert "draft-private" not in public
    assert public["draft-open-review"]["feedback_url"] == "/surveys/s/draft-open-review/feedback"
    assert public["draft-open-review"]["status"] == "draft"

    # The survey itself stays unavailable; only its review page is public
    assert client.get(f"{BASE}/draft-open-review").status_code == 404
    form = client.get(f"{BASE}/draft-open-review/feedback-form").json()
    assert form["survey_url"] is None
    assert client.get(f"{BASE}/draft-private/feedback-form").status_code == 404

    r = client.post(
        f"{BASE}/draft-open-review/feedback",
        json={
            "questions": {"q1": {"tags": ["missing_option"], "comment": "Need a C."}},
            "idempotency_key": uuid.uuid4().hex,
            "form_token": _aged_token(client, slug="draft-open-review"),
        },
    )
    assert r.status_code == 201, r.text


def test_questions_lock_after_responses_and_fork(make_client) -> None:
    client = make_client()
    h = _auth_headers()

    original = client.get(f"/surveys/api/admin/surveys/{SLUG}", headers=h).json()
    assert original["questions_locked"] is False
    v0 = original["schema_version"]
    v1 = bump_version(v0)

    r = client.post(
        f"{BASE}/{SLUG}/responses",
        json={"answers": _valid_base_answers(), "idempotency_key": uuid.uuid4().hex,
              "schema_version": v0, "form_token": _aged_token(client)},
    )
    assert r.status_code == 201

    # A pilot response doesn't lock the questions. Editing bumps the version (so the pilot answer
    # stays tied to the wording it saw) and warns that other languages still have the old text.
    edited = json.loads(json.dumps(original["questions"]))
    edited[0]["title"] = "A reworded question"
    r_pilot = client.put(f"{BASE}/{SLUG}", json={"questions": edited}, headers=h)
    assert r_pilot.status_code == 200, r_pilot.text
    pilot_edit = r_pilot.json()
    assert pilot_edit["version_bumped"] == {"from": v0, "to": v1}
    assert pilot_edit["schema_version"] == v1 and pilot_edit["questions_locked"] is False
    assert pilot_edit["translation_warning"]["question_ids"] == [edited[0]["id"]]
    assert set(pilot_edit["translation_warning"]["locales"]) == {"es", "hi", "zh-Hans"}
    # Updating a language's text in the same save clears the warning for that language only
    trs = json.loads(json.dumps(original["translations"]))
    trs["es"]["questions"][edited[0]["id"]]["title"] = "Una pregunta reformulada"
    edited2 = json.loads(json.dumps(edited))
    edited2[0]["title"] = "A reworded question, again"
    r_both = client.put(f"{BASE}/{SLUG}", json={"questions": edited2, "translations": trs}, headers=h)
    assert r_both.status_code == 200, r_both.text
    assert set(r_both.json()["translation_warning"]["locales"]) == {"hi", "zh-Hans"}
    assert client.put(f"{BASE}/{SLUG}", json={"questions": edited}, headers=h).status_code == 200
    # The old wording is one click away in the history
    revs = client.get(f"/surveys/api/admin/surveys/{SLUG}/revisions", headers=h).json()["revisions"]
    assert revs[0]["schema_version"] == v1
    rev0 = next(r for r in revs if r["schema_version"] == v0)
    r_back = client.post(f"/surveys/api/admin/surveys/{SLUG}/revisions/{rev0['revision']}/restore", headers=h)
    assert r_back.status_code == 200
    assert r_back.json()["questions"] == original["questions"]
    assert r_back.json()["schema_version"] == v0
    assert r_back.json()["dataset_mode"] == "pilot"  # restoring content never flips status or mode

    # Once a live response exists, the questions lock: fork instead
    client.put(f"{BASE}/{SLUG}", json={"dataset_mode": "live"}, headers=h)
    r_live = client.post(
        f"{BASE}/{SLUG}/responses",
        json={"answers": _valid_base_answers(), "idempotency_key": uuid.uuid4().hex,
              "schema_version": "2.1.1", "form_token": _aged_token(client)},
    )
    assert r_live.status_code == 201, r_live.text
    r_lock = client.put(f"{BASE}/{SLUG}", json={"questions": edited}, headers=h)
    assert r_lock.status_code == 409 and "fork" in r_lock.json()["detail"].lower()
    # ...even if that live response is moved to the trash (it could be restored)
    live_id = r_live.json()["response_id"]
    assert client.delete(f"/surveys/api/admin/surveys/{SLUG}/responses/{live_id}", headers=h).status_code == 200
    assert client.put(f"{BASE}/{SLUG}", json={"questions": edited}, headers=h).status_code == 409
    assert client.post(f"/surveys/api/admin/surveys/{SLUG}/responses/{live_id}/restore", headers=h).status_code == 200

    # A full-form save that re-sends identical questions and changes other settings is allowed
    r_ok = client.put(
        f"{BASE}/{SLUG}",
        json={"questions": original["questions"], "share": {"enabled": False, "target_group": "", "message": ""}},
        headers=h,
    )
    assert r_ok.status_code == 200 and r_ok.json()["share"]["enabled"] is False

    r_fork = client.post(f"/surveys/api/admin/surveys/{SLUG}/fork", json={"new_slug": "adhd-ai-v3"}, headers=h)
    assert r_fork.status_code == 201, r_fork.text
    fork = r_fork.json()
    assert fork["status"] == "draft" and fork["forked_from"] == SLUG
    assert fork["response_count"] == 0 and fork["questions_locked"] is False
    assert fork["translations"].keys() == original["translations"].keys()
    assert {t["status"] for t in fork["translations"].values()} == {"draft"}

    # Adding a question to the fork works even though its translations don't cover it yet
    with_new = json.loads(json.dumps(original["questions"])) + [
        {"id": "years_coding", "type": "single_choice", "title": "Years programming?",
         "options": [{"value": "lt2", "label": "<2"}, {"value": "2plus", "label": "2+"}]}
    ]
    assert client.put(f"{BASE}/adhd-ai-v3", json={"questions": with_new}, headers=h).status_code == 200
    # ...but publishing an incomplete translation is refused with a readable message
    tr = fork["translations"]
    tr["es"]["status"] = "published"
    r_pub = client.put(f"{BASE}/adhd-ai-v3", json={"translations": tr}, headers=h)
    assert r_pub.status_code == 422 and "years_coding" in r_pub.json()["detail"][0]["msg"]
    assert client.put(f"{BASE}/adhd-ai-v3", json={"questions": original["questions"]}, headers=h).status_code == 200

    # The fork's questions are freely editable; the original is untouched
    assert client.put(f"{BASE}/adhd-ai-v3", json={"questions": edited}, headers=h).status_code == 200
    assert client.get(f"/surveys/api/admin/surveys/{SLUG}", headers=h).json()["questions"][0]["title"] != "A reworded question"

    # Reviews collected before a rewording keep the wording the reviewer saw
    fb = client.post(
        f"{BASE}/adhd-ai-v3/feedback",
        json={"questions": {"ai_sentiment_overall": {"tags": ["unclear"], "comment": "Wordy"}},
              "idempotency_key": uuid.uuid4().hex, "form_token": _aged_token(client, slug="adhd-ai-v3")},
    )
    assert fb.status_code == 201
    edited[0]["title"] = "Shorter wording"
    client.put(f"{BASE}/adhd-ai-v3", json={"questions": edited}, headers=h)
    summary = client.get("/surveys/api/admin/surveys/adhd-ai-v3/feedback", headers=h).json()
    assert summary["questions"][0]["comments"][0]["seen_title"] == "A reworded question"

    assert client.post(f"/surveys/api/admin/surveys/{SLUG}/fork", json={"new_slug": "adhd-ai-v3"}, headers=h).status_code == 409
    assert client.post("/surveys/api/admin/surveys/nope/fork", json={"new_slug": "x-y-z"}, headers=h).status_code == 404
    assert client.post(f"/surveys/api/admin/surveys/{SLUG}/fork", json={"new_slug": "x"}).status_code == 401


def test_share_settings_public_and_template(make_client) -> None:
    client = make_client()
    survey = client.get(f"{BASE}/{SLUG}").json()
    assert survey["share"]["enabled"] is True
    assert survey["share"]["target_group"]
    assert survey["feedback_url"] == f"/surveys/s/{SLUG}/feedback"

    # Share-tagged recruitment sources are accepted as ordinary sources
    r = client.post(
        f"{BASE}/{SLUG}/responses",
        json={"answers": _valid_base_answers(), "idempotency_key": uuid.uuid4().hex, "schema_version": "2.1.1",
              "recruitment_source": "share-adhd-programmers", "form_token": _aged_token(client)},
    )
    assert r.status_code == 201
    exported = client.get(f"/surveys/api/admin/surveys/{SLUG}/export?format=json", headers=_auth_headers()).json()
    assert exported["responses"][0]["recruitment_source"] == "share-adhd-programmers"

    tpl = client.get("/surveys/api/admin/survey-template", headers=_auth_headers()).json()
    assert tpl["status"] == "draft" and len(tpl["feedback"]["overall_questions"]) == 5
    assert client.get("/surveys/api/admin/survey-template").status_code == 401


def test_seed_backfills_review_settings_without_overwriting(tmp_path: Path) -> None:
    raw = json.loads((SEED_DIR / f"{SLUG}.json").read_text(encoding="utf-8"))
    bare = {k: v for k, v in raw.items() if k not in ("feedback", "share")}

    db = Database(tmp_path / "a.db")
    db.create_survey(SurveyCreate.model_validate(bare))
    assert db.get_survey_by_slug(SLUG)["feedback"].enabled is False
    seed_surveys_from_dir(db, SEED_DIR)
    stored = db.get_survey_by_slug(SLUG)
    assert stored["feedback"].enabled is True and stored["share"].enabled is True
    assert stored["schema_version"] == raw["schema_version"]

    # Settings saved by the owner are never replaced by the seed file
    db.update_survey(SLUG, SurveyUpdate(feedback=FeedbackConfig(enabled=False, origin_story="Mine")))
    seed_surveys_from_dir(db, SEED_DIR)
    assert db.get_survey_by_slug(SLUG)["feedback"].origin_story == "Mine"


def test_migration_adds_columns_to_existing_database(tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    Database(path)
    with sqlite3.connect(path) as conn:
        for col in ("feedback_json", "share_json", "forked_from"):
            conn.execute(f"ALTER TABLE surveys DROP COLUMN {col}")
        conn.execute("DROP TABLE feedback_submissions")

    db = Database(path)  # re-open runs the additive migration
    seed_surveys_from_dir(db, SEED_DIR)
    survey = db.get_survey_by_slug(SLUG)
    assert survey["feedback"].enabled is True and survey["feedback_count"] == 0


def test_admin_body_cap_allows_full_definitions_but_anonymous_cap_holds(make_client) -> None:
    client = make_client()
    raw = json.loads((SEED_DIR / f"{SLUG}.json").read_text(encoding="utf-8"))
    raw["slug"] = "adhd-copy-full"
    # Pretty-printed, as the dashboard's raw-JSON editor sends it
    payload = json.dumps(raw, ensure_ascii=False, indent=2).encode("utf-8")
    assert len(payload) > 65536  # the real survey with translations exceeds the anonymous cap

    headers = {**_auth_headers(), "Content-Type": "application/json"}
    assert client.post(BASE, content=payload, headers=headers).status_code == 201
    anon = client.post(f"{BASE}/{SLUG}/feedback", content=payload, headers={"Content-Type": "application/json"})
    assert anon.status_code == 413
    wrong_key = client.post(BASE, content=payload, headers={"X-API-Key": "nope", "Content-Type": "application/json"})
    assert wrong_key.status_code == 413
