"""'Email me when results are ready' sign-ups.

They're opt-in per survey, kept in their own table with no link to any response, and really
deleted (not trashed) when the owner removes them.
"""
from __future__ import annotations

import sqlite3

from tests.test_surveys import _aged_token, _auth_headers, make_client  # noqa: F401

SLUG = "adhd-ai-sentiment"
BASE = "/surveys/api/surveys"
ADMIN = "/surveys/api/admin/surveys"


def _enable(client, on: bool = True) -> None:
    h = _auth_headers()
    share = client.get(f"{ADMIN}/{SLUG}", headers=h).json()["share"]
    share["results_signup"] = on
    assert client.put(f"{BASE}/{SLUG}", json={"share": share}, headers=h).status_code == 200


def _signup(client, email: str, **extra):
    return client.post(
        f"{BASE}/{SLUG}/results-signup",
        json={"email": email, "locale": "es", "form_token": _aged_token(client), **extra},
    )


def test_signup_is_off_unless_the_survey_enables_it(make_client) -> None:
    client = make_client()
    _enable(client, False)
    assert _signup(client, "a@example.com").status_code == 404
    _enable(client, True)
    assert client.get(f"{BASE}/{SLUG}").json()["share"]["results_signup"] is True
    assert _signup(client, "a@example.com").status_code == 201


def test_signup_validates_dedupes_and_lists(make_client) -> None:
    client = make_client()
    _enable(client)
    h = _auth_headers()
    assert _signup(client, "not-an-email").status_code == 422
    assert _signup(client, "x@y.com", website="spam").status_code == 422  # honeypot
    bad_token = client.post(f"{BASE}/{SLUG}/results-signup", json={"email": "a@example.com"})
    assert bad_token.status_code == 400
    assert _signup(client, " Person@Example.com ").status_code == 201
    assert _signup(client, "person@example.com").status_code == 201  # same reply, no duplicate
    assert _signup(client, "other@example.org", locale="xx").status_code == 201

    listed = client.get(f"{ADMIN}/{SLUG}/results-signups", headers=h).json()
    assert listed["count"] == 2
    by_email = {s["email"]: s for s in listed["signups"]}
    assert by_email["person@example.com"]["locale"] == "es"
    assert by_email["other@example.org"]["locale"] is None  # unknown locale dropped
    assert len(by_email["person@example.com"]["created_on"]) == 10  # date only, no time of day
    assert client.get(f"{ADMIN}/{SLUG}", headers=h).json()["results_signup_count"] == 2
    assert client.get(f"{ADMIN}/{SLUG}/results-signups").status_code in (401, 403)


def test_signups_are_not_linked_to_responses(make_client) -> None:
    client = make_client()
    _enable(client)
    _signup(client, "a@example.com")
    path = client.app.state.settings.database_path
    cols = {r[1] for r in sqlite3.connect(path).execute("PRAGMA table_info(results_signups)")}
    assert cols == {"id", "survey_id", "email", "locale", "created_on"}


def test_owner_can_delete_one_or_all(make_client) -> None:
    client = make_client()
    _enable(client)
    h = _auth_headers()
    for e in ("a@example.com", "b@example.com", "c@example.com"):
        _signup(client, e)
    rows = client.get(f"{ADMIN}/{SLUG}/results-signups", headers=h).json()["signups"]
    assert client.delete(f"{ADMIN}/{SLUG}/results-signups/{rows[0]['id']}", headers=h).status_code == 200
    assert client.delete(f"{ADMIN}/{SLUG}/results-signups/{rows[0]['id']}", headers=h).status_code == 404
    assert client.delete(f"{ADMIN}/{SLUG}/results-signups", headers=h).json()["deleted"] == 2
    assert client.get(f"{ADMIN}/{SLUG}/results-signups", headers=h).json()["count"] == 0


def test_public_list_exposes_share_text_only_when_enabled_and_open(make_client) -> None:
    client = make_client()
    h = _auth_headers()
    share = client.get(f"{ADMIN}/{SLUG}", headers=h).json()["share"]
    share.update(enabled=True, target_group="Anyone who codes", message="Quick survey")
    client.put(f"{BASE}/{SLUG}", json={"share": share}, headers=h)
    item = next(s for s in client.get(BASE).json() if s["slug"] == SLUG)
    assert item["share"] == {"target_group": "Anyone who codes", "message": "Quick survey"}
    client.put(f"{BASE}/{SLUG}", json={"status": "closed"}, headers=h)
    item = next(s for s in client.get(BASE).json() if s["slug"] == SLUG)
    assert item["share"] is None


def test_place_suggestions_and_source_counts(make_client) -> None:
    import uuid

    from tests.test_surveys import _valid_base_answers

    client = make_client()
    h = _auth_headers()
    share = client.get(f"{ADMIN}/{SLUG}", headers=h).json()["share"]
    share["enabled"] = False
    client.put(f"{BASE}/{SLUG}", json={"share": share}, headers=h)
    body = {"text": "r/ADHD_Programmers", "form_token": _aged_token(client)}
    assert client.post(f"{BASE}/{SLUG}/place-suggestions", json=body).status_code == 404  # share off
    share["enabled"] = True
    client.put(f"{BASE}/{SLUG}", json={"share": share}, headers=h)
    assert client.post(f"{BASE}/{SLUG}/place-suggestions", json={"text": "x"}).status_code == 422
    assert client.post(f"{BASE}/{SLUG}/place-suggestions", json={**body, "website": "s"}).status_code == 422
    assert client.post(f"{BASE}/{SLUG}/place-suggestions", json={**body, "text": "  r/ADHD_Programmers \n "}).status_code == 201

    version = client.get(f"{BASE}/{SLUG}").json()["schema_version"]
    for src in ("reddit", "reddit", "share-discord", None):
        r = client.post(
            f"{BASE}/{SLUG}/responses",
            json={"answers": _valid_base_answers(), "idempotency_key": uuid.uuid4().hex, "schema_version": version,
                  "form_token": _aged_token(client), **({"recruitment_source": src} if src else {})},
        )
        assert r.status_code == 201, r.text

    data = client.get(f"{ADMIN}/{SLUG}/sharing", headers=h).json()
    assert data["suggestions"][0]["text"] == "r/ADHD_Programmers"
    counts = {s["source"]: (s["pilot"], s["live"]) for s in data["sources"]}
    assert counts == {"reddit": (2, 0), "share-discord": (1, 0), "direct": (1, 0)}
    sid = data["suggestions"][0]["id"]
    assert client.delete(f"{ADMIN}/{SLUG}/place-suggestions/{sid}", headers=h).status_code == 200
    assert client.get(f"{ADMIN}/{SLUG}/sharing", headers=h).json()["suggestions"] == []
    assert client.get(f"{ADMIN}/{SLUG}/sharing").status_code in (401, 403)


def test_survey_page_has_link_preview_tags(make_client) -> None:
    client = make_client()
    html = client.get(f"/surveys/s/{SLUG}", headers={"x-forwarded-proto": "https", "host": "surveys.example.org"}).text
    assert '<meta property="og:url" content="https://surveys.example.org/surveys/s/adhd-ai-sentiment" />' in html
    assert 'name="twitter:title"' in html
    assert "__OG_EXTRA__" not in html
    bad = client.get(f"/surveys/s/{SLUG}", headers={"host": 'evil"><script>'}).text
    assert "<script>\"" not in bad and 'evil"' not in bad
