"""Revision history, archive/restore of surveys, and the trash for responses and reviews.

Nothing the owner does from the dashboard or API deletes data outright: surveys are archived,
responses and reviews go to a trash, and every saved definition is kept as a revision.
Permanent deletion ("purge") only works on something already archived or trashed.
"""
from __future__ import annotations

import uuid

from app.db import Database

from tests.test_surveys import _aged_token, _auth_headers, _valid_base_answers, make_client  # noqa: F401

SLUG = "adhd-ai-sentiment"
BASE = "/surveys/api/surveys"
ADMIN = "/surveys/api/admin/surveys"


def _submit(client) -> int:
    r = client.post(
        f"{BASE}/{SLUG}/responses",
        json={"answers": _valid_base_answers(), "idempotency_key": uuid.uuid4().hex,
              "schema_version": "2.1.1", "form_token": _aged_token(client)},
    )
    assert r.status_code == 201, r.text
    return r.json()["response_id"]


def test_every_save_is_a_revision_and_restoring_adds_one(make_client) -> None:
    client = make_client()
    h = _auth_headers()
    revs = client.get(f"{ADMIN}/{SLUG}/revisions", headers=h).json()["revisions"]
    assert len(revs) == 1 and revs[0]["note"] == "Created"

    client.put(f"{BASE}/{SLUG}", json={"title": "Second title"}, headers=h)
    client.put(f"{BASE}/{SLUG}", json={"title": "Third title"}, headers=h)
    # Saving with no actual change doesn't add a revision
    client.put(f"{BASE}/{SLUG}", json={"title": "Third title"}, headers=h)
    revs = client.get(f"{ADMIN}/{SLUG}/revisions", headers=h).json()["revisions"]
    assert [r["title"] for r in revs] == ["Third title", "Second title", revs[2]["title"]]
    assert [r["revision"] for r in revs] == [3, 2, 1]

    full = client.get(f"{ADMIN}/{SLUG}/revisions/2", headers=h).json()
    assert full["definition"]["title"] == "Second title"

    restored = client.post(f"{ADMIN}/{SLUG}/revisions/2/restore", headers=h)
    assert restored.status_code == 200 and restored.json()["title"] == "Second title"
    revs = client.get(f"{ADMIN}/{SLUG}/revisions", headers=h).json()["revisions"]
    assert revs[0]["revision"] == 4 and revs[0]["note"] == "Restored revision 2"
    # Nothing was lost: "Third title" is still in the history
    assert any(r["title"] == "Third title" for r in revs)

    assert client.get(f"{ADMIN}/{SLUG}/revisions/99", headers=h).status_code == 404


def test_status_changes_dont_restore_with_content(make_client) -> None:
    client = make_client()
    h = _auth_headers()
    client.put(f"{BASE}/{SLUG}", json={"status": "closed"}, headers=h)
    # Restoring revision 1 (saved while open) brings back content, not the open/closed status
    restored = client.post(f"{ADMIN}/{SLUG}/revisions/1/restore", headers=h).json()
    assert restored["status"] == "closed"


def test_archive_hides_everywhere_and_restore_brings_it_back(make_client) -> None:
    client = make_client()
    h = _auth_headers()
    _submit(client)

    r = client.delete(f"{BASE}/{SLUG}", headers=h)
    assert r.status_code == 200 and r.json() == {"ok": True, "archived": SLUG}

    assert SLUG not in [s["slug"] for s in client.get(f"{BASE}", headers=h).json()]
    assert client.get(f"{BASE}/{SLUG}").status_code == 404
    title = client.get(f"{ADMIN}/{SLUG}/revisions", headers=h)  # 404 too: archived surveys are invisible
    assert title.status_code == 404
    assert "How programmers experience AI tools" not in client.get(f"/surveys/s/{SLUG}").text
    assert client.get(f"{ADMIN}/{SLUG}", headers=h).status_code == 404
    archived = client.get("/surveys/api/admin/archived-surveys", headers=h).json()
    assert [a["slug"] for a in archived] == [SLUG] and archived[0]["response_count"] == 1

    # The slug stays reserved, with a message that says why
    r_dup = client.post(f"{ADMIN}/{SLUG}/fork", json={"new_slug": SLUG}, headers=h)
    assert r_dup.status_code == 404  # can't fork an archived survey
    r_new = client.post(BASE, json={"slug": SLUG, "title": "Another survey", "questions": [
        {"id": "q1", "type": "single_choice", "title": "?",
         "options": [{"value": "a", "label": "A"}, {"value": "b", "label": "B"}]}]}, headers=h)
    assert r_new.status_code == 409 and "archived" in r_new.json()["detail"]

    r_restore = client.post(f"{ADMIN}/{SLUG}/restore", headers=h)
    assert r_restore.status_code == 200 and r_restore.json()["response_count"] == 1
    assert client.get(f"{BASE}/{SLUG}").status_code == 200
    assert client.get("/surveys/api/admin/archived-surveys", headers=h).json() == []


def test_purge_only_works_on_archived_surveys(make_client) -> None:
    client = make_client()
    h = _auth_headers()
    assert client.delete(f"{BASE}/{SLUG}?purge=true", headers=h).status_code == 404
    assert client.get(f"{BASE}/{SLUG}").status_code == 200

    client.delete(f"{BASE}/{SLUG}", headers=h)
    assert client.delete(f"{BASE}/{SLUG}?purge=true", headers=h).json() == {"ok": True, "purged": SLUG}
    assert client.post(f"{ADMIN}/{SLUG}/restore", headers=h).status_code == 404


def test_response_trash_restore_and_purge(make_client) -> None:
    client = make_client()
    h = _auth_headers()
    keep, trash = _submit(client), _submit(client)

    assert client.delete(f"{ADMIN}/{SLUG}/responses/{trash}?purge=true", headers=h).status_code == 404
    assert client.delete(f"{ADMIN}/{SLUG}/responses/{trash}", headers=h).json()["trashed_response_id"] == trash

    # Trashed responses are left out of counts, the list, exports and review
    survey = client.get(f"{ADMIN}/{SLUG}", headers=h).json()
    assert survey["pilot_response_count"] == 1 and survey["total_responses_any_state"] == 2
    ids = [r["id"] for r in client.get(f"{ADMIN}/{SLUG}/responses", headers=h).json()["responses"]]
    assert ids == [keep]
    export = client.get(f"{ADMIN}/{SLUG}/export?format=json&dataset_mode=pilot", headers=h).json()
    assert export["total_responses"] == 1
    review = client.get(f"{ADMIN}/{SLUG}/review?dataset_mode=pilot", headers=h).json()
    assert review["aggregates"]["total_responses"] == 1

    trash_list = client.get(f"{ADMIN}/{SLUG}/trash", headers=h).json()
    assert [r["id"] for r in trash_list["responses"]] == [trash]
    assert trash_list["responses"][0]["deleted_at"]

    assert client.post(f"{ADMIN}/{SLUG}/responses/{trash}/restore", headers=h).status_code == 200
    assert client.get(f"{ADMIN}/{SLUG}", headers=h).json()["pilot_response_count"] == 2

    client.delete(f"{ADMIN}/{SLUG}/responses/{trash}", headers=h)
    assert client.delete(f"{ADMIN}/{SLUG}/responses/{trash}?purge=true", headers=h).status_code == 200
    assert client.get(f"{ADMIN}/{SLUG}/trash", headers=h).json()["responses"] == []
    assert client.get(f"{ADMIN}/{SLUG}", headers=h).json()["total_responses_any_state"] == 1


def test_review_trash_restore_and_purge(make_client) -> None:
    client = make_client()
    h = _auth_headers()
    r = client.post(
        f"{BASE}/{SLUG}/feedback",
        json={"questions": {"ai_sentiment_overall": {"tags": ["good"]}},
              "idempotency_key": uuid.uuid4().hex, "form_token": _aged_token(client)},
    )
    fid = r.json()["feedback_id"]
    assert client.delete(f"{ADMIN}/{SLUG}/feedback/{fid}", headers=h).status_code == 200
    assert client.get(f"{ADMIN}/{SLUG}/feedback", headers=h).json()["submissions"] == []
    assert [f["id"] for f in client.get(f"{ADMIN}/{SLUG}/trash", headers=h).json()["feedback"]] == [fid]
    assert client.post(f"{ADMIN}/{SLUG}/feedback/{fid}/restore", headers=h).status_code == 200
    assert len(client.get(f"{ADMIN}/{SLUG}/feedback", headers=h).json()["submissions"]) == 1
    client.delete(f"{ADMIN}/{SLUG}/feedback/{fid}", headers=h)
    assert client.delete(f"{ADMIN}/{SLUG}/feedback/{fid}?purge=true", headers=h).status_code == 200


def test_old_database_gets_baseline_revisions(tmp_path) -> None:
    """A database from before revision history gets one baseline revision per survey on startup."""
    db_path = tmp_path / "old.db"
    db = Database(db_path)
    from app.schemas import SurveyCreate

    db.create_survey(SurveyCreate.model_validate({
        "slug": "legacy", "title": "Legacy", "questions": [
            {"id": "q1", "type": "single_choice", "title": "?",
             "options": [{"value": "a", "label": "A"}, {"value": "b", "label": "B"}]}]}))
    with db.connect() as conn:
        conn.execute("DELETE FROM survey_revisions")
    reopened = Database(db_path)
    survey = reopened.get_survey_by_slug("legacy")
    revs = reopened.list_revisions(survey["id"])
    assert len(revs) == 1 and revs[0]["note"].startswith("Baseline")


def test_public_survey_says_when_it_is_a_test_run(make_client) -> None:
    client = make_client()
    h = _auth_headers()
    assert client.get(f"{BASE}/{SLUG}").json()["dataset_mode"] == "pilot"
    listed = {s["slug"]: s for s in client.get(BASE).json()}
    assert listed[SLUG]["dataset_mode"] == "pilot"
    client.put(f"{BASE}/{SLUG}", json={"dataset_mode": "live"}, headers=h)
    assert client.get(f"{BASE}/{SLUG}").json()["dataset_mode"] == "live"
