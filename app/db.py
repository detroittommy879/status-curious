from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from app.schemas import (
    FeedbackConfig,
    FrontPageConfig,
    LocaleTranslation,
    QuestionSchema,
    ShareConfig,
    SurveyCreate,
    SurveyUpdate,
)

SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;
PRAGMA foreign_keys = ON;
PRAGMA busy_timeout = 5000;

CREATE TABLE IF NOT EXISTS surveys (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    disclaimer TEXT NOT NULL DEFAULT '',
    schema_version TEXT NOT NULL DEFAULT '1.0.0',
    dataset_mode TEXT NOT NULL DEFAULT 'pilot' CHECK (dataset_mode IN ('pilot', 'live')),
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'closed', 'draft')),
    default_locale TEXT NOT NULL DEFAULT 'en',
    front_page_json TEXT NOT NULL DEFAULT '{}',
    results_status_message TEXT NOT NULL DEFAULT '',
    expected_update_date TEXT,
    min_responses_for_review INTEGER,
    small_group_threshold INTEGER NOT NULL DEFAULT 5,
    max_per_ip_hash INTEGER NOT NULL DEFAULT 0,
    allow_agent_submissions INTEGER NOT NULL DEFAULT 1,
    default_crosstab_row TEXT,
    default_crosstab_col TEXT,
    questions_json TEXT NOT NULL,
    translations_json TEXT NOT NULL DEFAULT '{}',
    feedback_json TEXT NOT NULL DEFAULT '{}',
    share_json TEXT NOT NULL DEFAULT '{}',
    forked_from TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS responses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    survey_id INTEGER NOT NULL REFERENCES surveys(id) ON DELETE CASCADE,
    idempotency_key TEXT NOT NULL,
    answers_hash TEXT NOT NULL,
    answers_json TEXT NOT NULL,
    schema_version TEXT NOT NULL DEFAULT '1.0.0',
    translation_version TEXT NOT NULL DEFAULT '1.0.0',
    response_locale TEXT NOT NULL DEFAULT 'en',
    recruitment_source TEXT NOT NULL DEFAULT 'direct',
    dataset_mode TEXT NOT NULL DEFAULT 'pilot' CHECK (dataset_mode IN ('pilot', 'live')),
    source TEXT NOT NULL DEFAULT 'web' CHECK (source IN ('web', 'agent')),
    dedup_hash TEXT,
    duplicate_signal INTEGER NOT NULL DEFAULT 0,
    is_hidden INTEGER NOT NULL DEFAULT 0,
    submitted_at TEXT NOT NULL,
    UNIQUE(survey_id, idempotency_key)
);

CREATE TABLE IF NOT EXISTS published_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    survey_id INTEGER NOT NULL REFERENCES surveys(id) ON DELETE CASCADE,
    snapshot_version INTEGER NOT NULL,
    schema_version TEXT NOT NULL,
    dataset_mode TEXT NOT NULL CHECK (dataset_mode IN ('pilot', 'live')),
    total_responses INTEGER NOT NULL,
    collection_start TEXT,
    collection_end TEXT,
    collection_continues INTEGER NOT NULL DEFAULT 1,
    small_group_threshold INTEGER NOT NULL DEFAULT 5,
    methods_note TEXT NOT NULL DEFAULT '',
    recruitment_note TEXT NOT NULL DEFAULT '',
    limitations_note TEXT NOT NULL DEFAULT '',
    exploratory_note TEXT NOT NULL DEFAULT '',
    findings_summary TEXT,
    aggregates_json TEXT NOT NULL,
    published_at TEXT NOT NULL,
    UNIQUE(survey_id, snapshot_version)
);

-- Anonymous pre-survey reviews ("is this a good question?"). Never mixed with real responses.
CREATE TABLE IF NOT EXISTS feedback_submissions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    survey_id INTEGER NOT NULL REFERENCES surveys(id) ON DELETE CASCADE,
    idempotency_key TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    schema_version TEXT NOT NULL,
    question_feedback_json TEXT NOT NULL DEFAULT '{}',
    overall_json TEXT NOT NULL DEFAULT '{}',
    proposals_json TEXT NOT NULL DEFAULT '[]',
    recruitment_source TEXT NOT NULL DEFAULT 'direct',
    dedup_hash TEXT,
    duplicate_signal INTEGER NOT NULL DEFAULT 0,
    is_hidden INTEGER NOT NULL DEFAULT 0,
    submitted_at TEXT NOT NULL,
    UNIQUE(survey_id, idempotency_key)
);

-- Every saved version of a survey's definition. Append-only: nothing here is ever updated,
-- and restoring an old version adds a new row, so any mistake can be undone.
CREATE TABLE IF NOT EXISTS survey_revisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    survey_id INTEGER NOT NULL REFERENCES surveys(id) ON DELETE CASCADE,
    revision INTEGER NOT NULL,
    schema_version TEXT NOT NULL,
    definition_json TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE(survey_id, revision)
);

-- "Email me when results are ready" sign-ups. Deliberately separate from responses: no response
-- id, no IP hash, and only the date (not the time), so an email can't be matched to answers.
CREATE TABLE IF NOT EXISTS results_signups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    survey_id INTEGER NOT NULL REFERENCES surveys(id) ON DELETE CASCADE,
    email TEXT NOT NULL,
    locale TEXT,
    created_on TEXT NOT NULL,
    UNIQUE(survey_id, email)
);

-- "Know a community that would welcome this?" suggestions from participants. Owner-only.
CREATE TABLE IF NOT EXISTS place_suggestions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    survey_id INTEGER NOT NULL REFERENCES surveys(id) ON DELETE CASCADE,
    text TEXT NOT NULL,
    created_on TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_feedback_survey ON feedback_submissions(survey_id, is_hidden);
CREATE INDEX IF NOT EXISTS idx_responses_survey_id ON responses(survey_id);
CREATE INDEX IF NOT EXISTS idx_responses_survey_mode ON responses(survey_id, dataset_mode, is_hidden);
CREATE INDEX IF NOT EXISTS idx_responses_survey_dedup ON responses(survey_id, dedup_hash);
CREATE INDEX IF NOT EXISTS idx_snapshots_survey ON published_snapshots(survey_id, snapshot_version DESC);
"""


class IdempotencyConflictError(Exception):
    """Raised when an idempotency_key is reused with different answers."""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def canonical_answers_hash(answers: dict[str, Any]) -> str:
    canonical = json.dumps(answers, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


DEFINITION_KEYS = (
    "slug", "title", "description", "disclaimer", "schema_version", "dataset_mode", "status",
    "default_locale", "results_status_message", "expected_update_date", "min_responses_for_review",
    "small_group_threshold", "max_per_ip_hash", "allow_agent_submissions", "default_crosstab_row",
    "default_crosstab_col", "forked_from",
)


def survey_definition(survey: dict[str, Any]) -> dict[str, Any]:
    """The JSON-serializable SurveyCreate payload for a stored survey (no counts or timestamps)."""
    return {
        **{k: survey[k] for k in DEFINITION_KEYS},
        "front_page": survey["front_page"].model_dump(mode="json"),
        "questions": [q.model_dump(mode="json") for q in survey["questions"]],
        "translations": {k: v.model_dump(mode="json") for k, v in survey["translations"].items()},
        "feedback": survey["feedback"].model_dump(mode="json"),
        "share": survey["share"].model_dump(mode="json"),
    }


class Database:
    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_db()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0, isolation_level="DEFERRED")
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA busy_timeout = 5000;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_db(self) -> None:
        with self.connect() as conn:
            # Handle clean upgrade if an older v1 empty DB is present
            tbl = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='surveys'"
            ).fetchone()
            if tbl:
                cols = {r["name"] for r in conn.execute("PRAGMA table_info(surveys)").fetchall()}
                if "schema_version" not in cols:
                    resp_cnt = conn.execute("SELECT COUNT(*) AS c FROM responses").fetchone()["c"]
                    if resp_cnt == 0:
                        conn.execute("DROP TABLE IF EXISTS responses")
                        conn.execute("DROP TABLE IF EXISTS surveys")
            conn.executescript(SCHEMA_SQL)
            # Additive column migrations for databases created before feedback/share/fork existed
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(surveys)").fetchall()}
            for name, ddl in (
                ("feedback_json", "TEXT NOT NULL DEFAULT '{}'"),
                ("share_json", "TEXT NOT NULL DEFAULT '{}'"),
                ("forked_from", "TEXT"),
            ):
                if name not in cols:
                    conn.execute(f"ALTER TABLE surveys ADD COLUMN {name} {ddl}")
            # Soft delete ("archive" / "trash"): rows are hidden by setting deleted_at, never removed,
            # unless the owner explicitly purges something that is already in the trash.
            for table in ("surveys", "responses", "feedback_submissions"):
                tcols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
                if "deleted_at" not in tcols:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN deleted_at TEXT")
        self._backfill_revisions()

    def _backfill_revisions(self) -> None:
        """Give every survey that predates revision history a baseline revision."""
        with self.connect() as conn:
            slugs = [
                r["slug"]
                for r in conn.execute(
                    "SELECT slug FROM surveys s WHERE NOT EXISTS "
                    "(SELECT 1 FROM survey_revisions v WHERE v.survey_id = s.id)"
                ).fetchall()
            ]
        for slug in slugs:
            survey = self.get_survey_by_slug(slug, include_deleted=True)
            if survey:
                self.record_revision(survey, "Baseline (saved before revision history existed)")

    # ── Early-results sign-ups (separate from responses on purpose) ──
    def add_results_signup(self, survey_id: int, email: str, locale: str | None) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO results_signups (survey_id, email, locale, created_on) VALUES (?, ?, ?, ?)",
                (survey_id, email, locale, utc_now_iso()[:10]),
            )

    def list_results_signups(self, survey_id: int) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT id, email, locale, created_on FROM results_signups WHERE survey_id = ? ORDER BY email",
                (survey_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def count_results_signups(self, survey_id: int) -> int:
        with self.connect() as conn:
            return conn.execute(
                "SELECT COUNT(*) AS c FROM results_signups WHERE survey_id = ?", (survey_id,)
            ).fetchone()["c"]

    def delete_results_signups(self, survey_id: int, signup_id: int | None = None) -> int:
        """Really deletes (emails are personal data the person can ask to remove)."""
        with self.connect() as conn:
            if signup_id is None:
                cur = conn.execute("DELETE FROM results_signups WHERE survey_id = ?", (survey_id,))
            else:
                cur = conn.execute(
                    "DELETE FROM results_signups WHERE survey_id = ? AND id = ?", (survey_id, signup_id)
                )
            return cur.rowcount

    # ── Sharing: where responses came from, and places participants suggest ──
    def responses_by_source(self, survey_id: int) -> list[dict[str, Any]]:
        """Counts per ?source= tag, split by dataset. Trashed and hidden responses are left out."""
        with self.connect() as conn:
            rows = conn.execute(
                """SELECT COALESCE(NULLIF(recruitment_source, ''), 'direct') AS source,
                          SUM(dataset_mode = 'pilot') AS pilot, SUM(dataset_mode = 'live') AS live
                   FROM responses WHERE survey_id = ? AND deleted_at IS NULL AND is_hidden = 0
                   GROUP BY 1 ORDER BY (pilot + live) DESC, source""",
                (survey_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def add_place_suggestion(self, survey_id: int, text: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO place_suggestions (survey_id, text, created_on) VALUES (?, ?, ?)",
                (survey_id, text, utc_now_iso()[:10]),
            )

    def list_place_suggestions(self, survey_id: int) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT id, text, created_on FROM place_suggestions WHERE survey_id = ? ORDER BY id DESC",
                (survey_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def delete_place_suggestion(self, survey_id: int, suggestion_id: int) -> int:
        with self.connect() as conn:
            return conn.execute(
                "DELETE FROM place_suggestions WHERE survey_id = ? AND id = ?", (survey_id, suggestion_id)
            ).rowcount

    def healthcheck(self) -> bool:
        with self.connect() as conn:
            row = conn.execute("SELECT 1 AS ok").fetchone()
            return bool(row and row["ok"] == 1)

    @staticmethod
    def _row_to_survey(
        row: sqlite3.Row,
        response_count: int = 0,
        pilot_count: int = 0,
        live_count: int = 0,
    ) -> dict[str, Any]:
        questions = [QuestionSchema.model_validate(q) for q in json.loads(row["questions_json"])]
        fp_raw = json.loads(row["front_page_json"] or "{}")
        front_page = FrontPageConfig.model_validate(fp_raw)
        tr_raw = json.loads(row["translations_json"] or "{}")
        translations = {k: LocaleTranslation.model_validate(v) for k, v in tr_raw.items()}
        feedback = FeedbackConfig.model_validate(json.loads(row["feedback_json"] or "{}"))
        share = ShareConfig.model_validate(json.loads(row["share_json"] or "{}"))
        min_rev = row["min_responses_for_review"]
        active_mode_count = pilot_count if row["dataset_mode"] == "pilot" else live_count
        return {
            "id": int(row["id"]),
            "slug": row["slug"],
            "title": row["title"],
            "description": row["description"],
            "disclaimer": row["disclaimer"],
            "schema_version": row["schema_version"],
            "dataset_mode": row["dataset_mode"],
            "status": row["status"],
            "default_locale": row["default_locale"],
            "front_page": front_page,
            "results_status_message": row["results_status_message"],
            "expected_update_date": row["expected_update_date"],
            "min_responses_for_review": int(min_rev) if min_rev is not None else None,
            "ready_for_review": bool(min_rev is not None and active_mode_count >= int(min_rev)),
            "small_group_threshold": int(row["small_group_threshold"]),
            "max_per_ip_hash": int(row["max_per_ip_hash"]),
            "allow_agent_submissions": bool(row["allow_agent_submissions"]),
            "default_crosstab_row": row["default_crosstab_row"],
            "default_crosstab_col": row["default_crosstab_col"],
            "questions": questions,
            "translations": translations,
            "feedback": feedback,
            "share": share,
            "forked_from": row["forked_from"],
            "feedback_count": int(row["feedback_count"]) if "feedback_count" in row.keys() else 0,
            "response_count": response_count,
            "pilot_response_count": pilot_count,
            "live_response_count": live_count,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "deleted_at": row["deleted_at"] if "deleted_at" in row.keys() else None,
        }

    def list_surveys(self, include_non_open: bool = False, archived: bool = False) -> list[dict[str, Any]]:
        """Active surveys, or (archived=True) only the archived ones."""
        query = """
            SELECT s.*,
                   (SELECT COUNT(*) FROM responses r WHERE r.survey_id = s.id AND r.is_hidden = 0 AND r.deleted_at IS NULL) AS response_count,
                   (SELECT COUNT(*) FROM responses r WHERE r.survey_id = s.id AND r.is_hidden = 0 AND r.deleted_at IS NULL AND r.dataset_mode = 'pilot') AS pilot_count,
                   (SELECT COUNT(*) FROM responses r WHERE r.survey_id = s.id AND r.is_hidden = 0 AND r.deleted_at IS NULL AND r.dataset_mode = 'live') AS live_count,
                   (SELECT COUNT(*) FROM feedback_submissions f WHERE f.survey_id = s.id AND f.is_hidden = 0 AND f.deleted_at IS NULL) AS feedback_count
            FROM surveys s
        """
        query += " WHERE s.deleted_at IS NOT NULL" if archived else " WHERE s.deleted_at IS NULL"
        if not include_non_open:
            query += " AND s.status IN ('open', 'closed')"
        query += " ORDER BY s.created_at DESC, s.id DESC"
        with self.connect() as conn:
            rows = conn.execute(query).fetchall()
            return [
                self._row_to_survey(
                    r,
                    int(r["response_count"]),
                    int(r["pilot_count"]),
                    int(r["live_count"]),
                )
                for r in rows
            ]

    def get_survey_by_slug(self, slug: str, include_deleted: bool = False) -> dict[str, Any] | None:
        """Archived surveys behave as if they don't exist unless include_deleted is set."""
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT s.*,
                       (SELECT COUNT(*) FROM responses r WHERE r.survey_id = s.id AND r.is_hidden = 0 AND r.deleted_at IS NULL) AS response_count,
                       (SELECT COUNT(*) FROM responses r WHERE r.survey_id = s.id AND r.is_hidden = 0 AND r.deleted_at IS NULL AND r.dataset_mode = 'pilot') AS pilot_count,
                       (SELECT COUNT(*) FROM responses r WHERE r.survey_id = s.id AND r.is_hidden = 0 AND r.deleted_at IS NULL AND r.dataset_mode = 'live') AS live_count,
                       (SELECT COUNT(*) FROM feedback_submissions f WHERE f.survey_id = s.id AND f.is_hidden = 0 AND f.deleted_at IS NULL) AS feedback_count
                FROM surveys s
                WHERE s.slug = ?
                """,
                (slug.lower(),),
            ).fetchone()
            if not row or (row["deleted_at"] is not None and not include_deleted):
                return None
            return self._row_to_survey(
                row,
                int(row["response_count"]),
                int(row["pilot_count"]),
                int(row["live_count"]),
            )

    def create_survey(self, payload: SurveyCreate) -> dict[str, Any]:
        now = utc_now_iso()
        questions_json = json.dumps([q.model_dump(mode="json") for q in payload.questions], ensure_ascii=False)
        front_page_json = json.dumps(payload.front_page.model_dump(mode="json"), ensure_ascii=False)
        translations_json = json.dumps(
            {k: v.model_dump(mode="json") for k, v in payload.translations.items()},
            ensure_ascii=False,
        )
        feedback_json = json.dumps(payload.feedback.model_dump(mode="json"), ensure_ascii=False)
        share_json = json.dumps(payload.share.model_dump(mode="json"), ensure_ascii=False)
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO surveys (
                    slug, title, description, disclaimer, schema_version, dataset_mode,
                    status, default_locale, front_page_json, results_status_message,
                    expected_update_date, min_responses_for_review, small_group_threshold,
                    max_per_ip_hash, allow_agent_submissions, default_crosstab_row,
                    default_crosstab_col, questions_json, translations_json,
                    feedback_json, share_json, forked_from,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload.slug,
                    payload.title,
                    payload.description,
                    payload.disclaimer,
                    payload.schema_version,
                    payload.dataset_mode,
                    payload.status,
                    payload.default_locale,
                    front_page_json,
                    payload.results_status_message,
                    payload.expected_update_date,
                    payload.min_responses_for_review,
                    payload.small_group_threshold,
                    payload.max_per_ip_hash,
                    int(payload.allow_agent_submissions),
                    payload.default_crosstab_row,
                    payload.default_crosstab_col,
                    questions_json,
                    translations_json,
                    feedback_json,
                    share_json,
                    payload.forked_from,
                    now,
                    now,
                ),
            )
        survey = self.get_survey_by_slug(payload.slug)
        assert survey is not None
        self.record_revision(survey, f"Forked from /{payload.forked_from}" if payload.forked_from else "Created")
        return survey

    def update_survey(self, slug: str, payload: SurveyUpdate, note: str = "") -> dict[str, Any] | None:
        existing = self.get_survey_by_slug(slug)
        if not existing:
            return None

        updates = payload.model_dump(exclude_unset=True)
        if not updates:
            return existing

        # Merge into a full SurveyCreate to enforce branching & locale completeness invariants
        merged = {
            "slug": existing["slug"],
            "title": updates.get("title", existing["title"]),
            "description": updates.get("description", existing["description"]),
            "disclaimer": updates.get("disclaimer", existing["disclaimer"]),
            "schema_version": updates.get("schema_version", existing["schema_version"]),
            "dataset_mode": updates.get("dataset_mode", existing["dataset_mode"]),
            "status": updates.get("status", existing["status"]),
            "default_locale": updates.get("default_locale", existing["default_locale"]),
            "front_page": (
                payload.front_page.model_dump(mode="json")
                if "front_page" in updates and payload.front_page is not None
                else existing["front_page"].model_dump(mode="json")
            ),
            "results_status_message": updates.get(
                "results_status_message", existing["results_status_message"]
            ),
            "expected_update_date": updates.get("expected_update_date", existing["expected_update_date"]),
            "min_responses_for_review": updates.get(
                "min_responses_for_review", existing["min_responses_for_review"]
            ),
            "small_group_threshold": updates.get("small_group_threshold", existing["small_group_threshold"]),
            "max_per_ip_hash": updates.get("max_per_ip_hash", existing["max_per_ip_hash"]),
            "allow_agent_submissions": updates.get(
                "allow_agent_submissions", existing["allow_agent_submissions"]
            ),
            "default_crosstab_row": updates.get("default_crosstab_row", existing["default_crosstab_row"]),
            "default_crosstab_col": updates.get("default_crosstab_col", existing["default_crosstab_col"]),
            "questions": (
                [q.model_dump(mode="json") for q in payload.questions]
                if "questions" in updates and payload.questions is not None
                else [q.model_dump(mode="json") for q in existing["questions"]]
            ),
            "translations": (
                {k: v.model_dump(mode="json") for k, v in payload.translations.items()}
                if "translations" in updates and payload.translations is not None
                else {k: v.model_dump(mode="json") for k, v in existing["translations"].items()}
            ),
            "feedback": (
                payload.feedback.model_dump(mode="json")
                if "feedback" in updates and payload.feedback is not None
                else existing["feedback"].model_dump(mode="json")
            ),
            "share": (
                payload.share.model_dump(mode="json")
                if "share" in updates and payload.share is not None
                else existing["share"].model_dump(mode="json")
            ),
            "forked_from": existing["forked_from"],
        }
        validated = SurveyCreate.model_validate(merged)

        with self.connect() as conn:
            conn.execute(
                """
                UPDATE surveys SET
                    title = ?, description = ?, disclaimer = ?, schema_version = ?,
                    dataset_mode = ?, status = ?, default_locale = ?, front_page_json = ?,
                    results_status_message = ?, expected_update_date = ?,
                    min_responses_for_review = ?, small_group_threshold = ?,
                    max_per_ip_hash = ?, allow_agent_submissions = ?,
                    default_crosstab_row = ?, default_crosstab_col = ?,
                    questions_json = ?, translations_json = ?,
                    feedback_json = ?, share_json = ?, updated_at = ?
                WHERE slug = ?
                """,
                (
                    validated.title,
                    validated.description,
                    validated.disclaimer,
                    validated.schema_version,
                    validated.dataset_mode,
                    validated.status,
                    validated.default_locale,
                    json.dumps(validated.front_page.model_dump(mode="json"), ensure_ascii=False),
                    validated.results_status_message,
                    validated.expected_update_date,
                    validated.min_responses_for_review,
                    validated.small_group_threshold,
                    validated.max_per_ip_hash,
                    int(validated.allow_agent_submissions),
                    validated.default_crosstab_row,
                    validated.default_crosstab_col,
                    json.dumps([q.model_dump(mode="json") for q in validated.questions], ensure_ascii=False),
                    json.dumps(
                        {k: v.model_dump(mode="json") for k, v in validated.translations.items()},
                        ensure_ascii=False,
                    ),
                    json.dumps(validated.feedback.model_dump(mode="json"), ensure_ascii=False),
                    json.dumps(validated.share.model_dump(mode="json"), ensure_ascii=False),
                    utc_now_iso(),
                    slug.lower(),
                ),
            )
        survey = self.get_survey_by_slug(slug)
        if survey:
            self.record_revision(survey, note or "Saved")
        return survey

    # ── Revision history (append-only) ──────────────────────────────────────
    def record_revision(self, survey: dict[str, Any], note: str = "") -> int | None:
        """Store the survey's current definition as a new revision, unless it equals the latest one."""
        definition = json.dumps(survey_definition(survey), ensure_ascii=False, sort_keys=True)
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            last = conn.execute(
                "SELECT revision, definition_json FROM survey_revisions WHERE survey_id = ? "
                "ORDER BY revision DESC LIMIT 1",
                (survey["id"],),
            ).fetchone()
            if last and last["definition_json"] == definition:
                return None
            rev = (int(last["revision"]) + 1) if last else 1
            conn.execute(
                "INSERT INTO survey_revisions (survey_id, revision, schema_version, definition_json, note, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (survey["id"], rev, survey["schema_version"], definition, note[:200], utc_now_iso()),
            )
            return rev

    def list_revisions(self, survey_id: int) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT revision, schema_version, definition_json, note, created_at FROM survey_revisions "
                "WHERE survey_id = ? ORDER BY revision DESC",
                (survey_id,),
            ).fetchall()
        out = []
        for r in rows:
            d = json.loads(r["definition_json"])
            out.append(
                {
                    "revision": int(r["revision"]),
                    "schema_version": r["schema_version"],
                    "note": r["note"],
                    "created_at": r["created_at"],
                    "title": d.get("title"),
                    "status": d.get("status"),
                    "dataset_mode": d.get("dataset_mode"),
                    "question_count": len(d.get("questions", [])),
                    "question_ids": [q.get("id") for q in d.get("questions", [])],
                }
            )
        return out

    def get_revision(self, survey_id: int, revision: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT revision, schema_version, definition_json, note, created_at FROM survey_revisions "
                "WHERE survey_id = ? AND revision = ?",
                (survey_id, revision),
            ).fetchone()
        if not row:
            return None
        return {
            "revision": int(row["revision"]),
            "schema_version": row["schema_version"],
            "note": row["note"],
            "created_at": row["created_at"],
            "definition": json.loads(row["definition_json"]),
        }

    def fork_survey(self, src_slug: str, new_slug: str, title: str | None = None) -> dict[str, Any] | None:
        """Copy a survey's definition (not its responses or feedback) into a new draft."""
        src = self.get_survey_by_slug(src_slug)
        if not src:
            return None
        definition = survey_definition(src)
        # Translations come along as drafts: once questions change they need updating before re-publishing
        for tr in definition["translations"].values():
            tr["status"] = "draft"
        payload = SurveyCreate.model_validate(
            {
                **definition,
                "slug": new_slug,
                "title": title or src["title"],
                "status": "draft",
                "dataset_mode": "pilot",
                "forked_from": src["slug"],
            }
        )
        return self.create_survey(payload)

    def archive_survey(self, slug: str) -> bool:
        """Soft delete: hide the survey everywhere. Responses, reviews and history are kept."""
        with self.connect() as conn:
            cur = conn.execute(
                "UPDATE surveys SET deleted_at = ? WHERE slug = ? AND deleted_at IS NULL",
                (utc_now_iso(), slug.lower()),
            )
            return cur.rowcount > 0

    def restore_survey(self, slug: str) -> bool:
        with self.connect() as conn:
            cur = conn.execute(
                "UPDATE surveys SET deleted_at = NULL WHERE slug = ? AND deleted_at IS NOT NULL",
                (slug.lower(),),
            )
            return cur.rowcount > 0

    def purge_survey(self, slug: str) -> bool:
        """Permanent delete, cascading to responses, reviews, snapshots and history. Archived surveys only."""
        with self.connect() as conn:
            cur = conn.execute(
                "DELETE FROM surveys WHERE slug = ? AND deleted_at IS NOT NULL", (slug.lower(),)
            )
            return cur.rowcount > 0

    def count_dedup_hash(self, survey_id: int, dedup_hash: str) -> int:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM responses WHERE survey_id = ? AND dedup_hash = ?",
                (survey_id, dedup_hash),
            ).fetchone()
            return int(row["cnt"]) if row else 0

    def create_response_idempotent(
        self,
        *,
        survey_id: int,
        idempotency_key: str,
        answers: dict[str, Any],
        schema_version: str,
        translation_version: str,
        response_locale: str,
        recruitment_source: str,
        dataset_mode: str,
        source: str = "web",
        dedup_hash: str | None = None,
        duplicate_signal: bool = False,
    ) -> tuple[int, bool]:
        """
        Atomically store a completed response enforcing UNIQUE(survey_id, idempotency_key).
        Returns (response_id, is_duplicate_retry).
        Raises IdempotencyConflictError if the same key is reused with different answers.
        """
        answers_hash = canonical_answers_hash(answers)
        answers_json = json.dumps(answers, ensure_ascii=False)
        now = utc_now_iso()

        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute(
                "SELECT id, answers_hash FROM responses WHERE survey_id = ? AND idempotency_key = ?",
                (survey_id, idempotency_key),
            ).fetchone()
            if existing:
                if existing["answers_hash"] == answers_hash:
                    return int(existing["id"]), True
                raise IdempotencyConflictError(
                    "This submission key was already used with different answers. Start a fresh submission to send new answers."
                )

            try:
                cur = conn.execute(
                    """
                    INSERT INTO responses (
                        survey_id, idempotency_key, answers_hash, answers_json,
                        schema_version, translation_version, response_locale,
                        recruitment_source, dataset_mode, source,
                        dedup_hash, duplicate_signal, is_hidden, submitted_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                    """,
                    (
                        survey_id,
                        idempotency_key,
                        answers_hash,
                        answers_json,
                        schema_version,
                        translation_version,
                        response_locale,
                        recruitment_source,
                        dataset_mode,
                        source,
                        dedup_hash,
                        int(duplicate_signal),
                        now,
                    ),
                )
                assert cur.lastrowid is not None
                return int(cur.lastrowid), False
            except sqlite3.IntegrityError:
                # Race fallback: another transaction committed the same idempotency_key
                row = conn.execute(
                    "SELECT id, answers_hash FROM responses WHERE survey_id = ? AND idempotency_key = ?",
                    (survey_id, idempotency_key),
                ).fetchone()
                if row and row["answers_hash"] == answers_hash:
                    return int(row["id"]), True
                raise IdempotencyConflictError(
                    "This submission key was already used with different answers."
                )

    def list_responses(
        self,
        survey_id: int,
        include_hidden: bool = False,
        dataset_mode: str | None = None,
        trashed: bool = False,
    ) -> list[dict[str, Any]]:
        """Responses not in the trash, or (trashed=True) only those in the trash."""
        clauses = ["survey_id = ?", "deleted_at IS NOT NULL" if trashed else "deleted_at IS NULL"]
        params: list[Any] = [survey_id]
        if not include_hidden:
            clauses.append("is_hidden = 0")
        if dataset_mode:
            clauses.append("dataset_mode = ?")
            params.append(dataset_mode)
        where = " AND ".join(clauses)
        query = f"""
            SELECT id, idempotency_key, answers_json, schema_version, translation_version,
                   response_locale, recruitment_source, dataset_mode, source,
                   duplicate_signal, is_hidden, submitted_at, deleted_at
            FROM responses
            WHERE {where}
            ORDER BY id DESC
        """
        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
            return [
                {
                    "id": int(r["id"]),
                    "idempotency_key": r["idempotency_key"],
                    "answers": json.loads(r["answers_json"]),
                    "schema_version": r["schema_version"],
                    "translation_version": r["translation_version"],
                    "response_locale": r["response_locale"],
                    "recruitment_source": r["recruitment_source"],
                    "dataset_mode": r["dataset_mode"],
                    "source": r["source"],
                    "duplicate_signal": bool(r["duplicate_signal"]),
                    "is_hidden": bool(r["is_hidden"]),
                    "submitted_at": r["submitted_at"],
                    "deleted_at": r["deleted_at"],
                }
                for r in rows
            ]

    def count_responses_any_state(self, survey_id: int, dataset_mode: str | None = None) -> int:
        """Responses including hidden and trashed ones (a trashed response can be restored)."""
        sql = "SELECT COUNT(*) AS c FROM responses WHERE survey_id = ?"
        params: list[Any] = [survey_id]
        if dataset_mode:
            sql += " AND dataset_mode = ?"
            params.append(dataset_mode)
        with self.connect() as conn:
            return int(conn.execute(sql, params).fetchone()["c"])

    def count_responses_for_version(self, survey_id: int, schema_version: str) -> int:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS c FROM responses WHERE survey_id = ? AND schema_version = ?",
                (survey_id, schema_version),
            ).fetchone()
            return int(row["c"])

    def versions_in_use(self, survey_id: int) -> set[str]:
        """Every schema_version that a response or a saved revision of this survey carries."""
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT schema_version FROM responses WHERE survey_id = ? "
                "UNION SELECT schema_version FROM survey_revisions WHERE survey_id = ?",
                (survey_id, survey_id),
            ).fetchall()
        return {r["schema_version"] for r in rows}

    def version_for_questions(self, survey_id: int, questions: list[dict[str, Any]]) -> str | None:
        """The schema_version of the latest revision with exactly these questions, if any."""
        for rev in self.list_revisions(survey_id):
            full = self.get_revision(survey_id, rev["revision"])
            if full and full["definition"].get("questions") == questions:
                return full["schema_version"]
        return None

    def set_response_hidden(self, survey_id: int, response_id: int, is_hidden: bool) -> bool:
        with self.connect() as conn:
            cur = conn.execute(
                "UPDATE responses SET is_hidden = ? WHERE id = ? AND survey_id = ?",
                (int(is_hidden), response_id, survey_id),
            )
            return cur.rowcount > 0

    def trash_response(self, survey_id: int, response_id: int) -> bool:
        return self._set_deleted("responses", survey_id, response_id, True)

    def restore_response(self, survey_id: int, response_id: int) -> bool:
        return self._set_deleted("responses", survey_id, response_id, False)

    def purge_response(self, survey_id: int, response_id: int) -> bool:
        """Permanent delete, only for a response already in the trash."""
        return self._purge("responses", survey_id, response_id)

    def _set_deleted(self, table: str, survey_id: int, row_id: int, deleted: bool) -> bool:
        assert table in ("responses", "feedback_submissions")
        cond = "deleted_at IS NULL" if deleted else "deleted_at IS NOT NULL"
        with self.connect() as conn:
            cur = conn.execute(
                f"UPDATE {table} SET deleted_at = ? WHERE id = ? AND survey_id = ? AND {cond}",
                (utc_now_iso() if deleted else None, row_id, survey_id),
            )
            return cur.rowcount > 0

    def _purge(self, table: str, survey_id: int, row_id: int) -> bool:
        assert table in ("responses", "feedback_submissions")
        with self.connect() as conn:
            cur = conn.execute(
                f"DELETE FROM {table} WHERE id = ? AND survey_id = ? AND deleted_at IS NOT NULL",
                (row_id, survey_id),
            )
            return cur.rowcount > 0

    # ── Pre-survey feedback (question review) ───────────────────────────────
    def create_feedback_idempotent(
        self,
        *,
        survey_id: int,
        idempotency_key: str,
        schema_version: str,
        question_feedback: dict[str, Any],
        overall: dict[str, Any],
        proposals: list[dict[str, Any]],
        recruitment_source: str,
        dedup_hash: str | None,
        duplicate_signal: bool,
    ) -> tuple[int, bool]:
        """Store one anonymous review. Returns (feedback_id, is_duplicate_retry)."""
        body = {"q": question_feedback, "o": overall, "p": proposals}
        payload_hash = canonical_answers_hash(body)
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute(
                "SELECT id, payload_hash FROM feedback_submissions WHERE survey_id = ? AND idempotency_key = ?",
                (survey_id, idempotency_key),
            ).fetchone()
            if existing:
                if existing["payload_hash"] == payload_hash:
                    return int(existing["id"]), True
                raise IdempotencyConflictError(
                    "This feedback key was already used with different content. Reload the page to send new feedback."
                )
            cur = conn.execute(
                """
                INSERT INTO feedback_submissions (
                    survey_id, idempotency_key, payload_hash, schema_version,
                    question_feedback_json, overall_json, proposals_json,
                    recruitment_source, dedup_hash, duplicate_signal, is_hidden, submitted_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    survey_id,
                    idempotency_key,
                    payload_hash,
                    schema_version,
                    json.dumps(question_feedback, ensure_ascii=False),
                    json.dumps(overall, ensure_ascii=False),
                    json.dumps(proposals, ensure_ascii=False),
                    recruitment_source,
                    dedup_hash,
                    int(duplicate_signal),
                    utc_now_iso(),
                ),
            )
            assert cur.lastrowid is not None
            return int(cur.lastrowid), False

    def count_feedback_dedup_hash(self, survey_id: int, dedup_hash: str) -> int:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM feedback_submissions WHERE survey_id = ? AND dedup_hash = ?",
                (survey_id, dedup_hash),
            ).fetchone()
            return int(row["cnt"]) if row else 0

    def list_feedback(
        self, survey_id: int, include_hidden: bool = False, trashed: bool = False
    ) -> list[dict[str, Any]]:
        where = "survey_id = ?" + ("" if include_hidden else " AND is_hidden = 0")
        where += " AND deleted_at IS NOT NULL" if trashed else " AND deleted_at IS NULL"
        with self.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT id, schema_version, question_feedback_json, overall_json, proposals_json,
                       recruitment_source, duplicate_signal, is_hidden, submitted_at, deleted_at
                FROM feedback_submissions WHERE {where} ORDER BY id DESC
                """,
                (survey_id,),
            ).fetchall()
            return [
                {
                    "id": int(r["id"]),
                    "schema_version": r["schema_version"],
                    "questions": json.loads(r["question_feedback_json"]),
                    "overall": json.loads(r["overall_json"]),
                    "proposals": json.loads(r["proposals_json"]),
                    "recruitment_source": r["recruitment_source"],
                    "duplicate_signal": bool(r["duplicate_signal"]),
                    "is_hidden": bool(r["is_hidden"]),
                    "submitted_at": r["submitted_at"],
                    "deleted_at": r["deleted_at"],
                }
                for r in rows
            ]

    def set_feedback_hidden(self, survey_id: int, feedback_id: int, is_hidden: bool) -> bool:
        with self.connect() as conn:
            cur = conn.execute(
                "UPDATE feedback_submissions SET is_hidden = ? WHERE id = ? AND survey_id = ?",
                (int(is_hidden), feedback_id, survey_id),
            )
            return cur.rowcount > 0

    def trash_feedback(self, survey_id: int, feedback_id: int) -> bool:
        return self._set_deleted("feedback_submissions", survey_id, feedback_id, True)

    def restore_feedback(self, survey_id: int, feedback_id: int) -> bool:
        return self._set_deleted("feedback_submissions", survey_id, feedback_id, False)

    def purge_feedback(self, survey_id: int, feedback_id: int) -> bool:
        """Permanent delete, only for a review already in the trash."""
        return self._purge("feedback_submissions", survey_id, feedback_id)

    # ── Published Snapshots ─────────────────────────────────────────────────
    def create_published_snapshot(
        self,
        *,
        survey_id: int,
        schema_version: str,
        dataset_mode: str,
        total_responses: int,
        collection_start: str | None,
        collection_end: str | None,
        collection_continues: bool,
        small_group_threshold: int,
        methods_note: str,
        recruitment_note: str,
        limitations_note: str,
        exploratory_note: str,
        findings_summary: str | None,
        aggregates: dict[str, Any],
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT COALESCE(MAX(snapshot_version), 0) AS max_v FROM published_snapshots WHERE survey_id = ?",
                (survey_id,),
            ).fetchone()
            next_v = int(row["max_v"]) + 1
            conn.execute(
                """
                INSERT INTO published_snapshots (
                    survey_id, snapshot_version, schema_version, dataset_mode,
                    total_responses, collection_start, collection_end, collection_continues,
                    small_group_threshold, methods_note, recruitment_note, limitations_note,
                    exploratory_note, findings_summary, aggregates_json, published_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    survey_id,
                    next_v,
                    schema_version,
                    dataset_mode,
                    total_responses,
                    collection_start,
                    collection_end,
                    int(collection_continues),
                    small_group_threshold,
                    methods_note,
                    recruitment_note,
                    limitations_note,
                    exploratory_note,
                    findings_summary,
                    json.dumps(aggregates, ensure_ascii=False),
                    now,
                ),
            )
        snap = self.get_latest_published_snapshot(survey_id)
        assert snap is not None
        return snap

    @staticmethod
    def _row_to_snapshot(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": int(row["id"]),
            "snapshot_version": int(row["snapshot_version"]),
            "schema_version": row["schema_version"],
            "dataset_mode": row["dataset_mode"],
            "total_responses": int(row["total_responses"]),
            "collection_start": row["collection_start"],
            "collection_end": row["collection_end"],
            "collection_continues": bool(row["collection_continues"]),
            "small_group_threshold": int(row["small_group_threshold"]),
            "methods_note": row["methods_note"],
            "recruitment_note": row["recruitment_note"],
            "limitations_note": row["limitations_note"],
            "exploratory_note": row["exploratory_note"],
            "findings_summary": row["findings_summary"],
            "aggregates": json.loads(row["aggregates_json"]),
            "published_at": row["published_at"],
        }

    def get_latest_published_snapshot(self, survey_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM published_snapshots WHERE survey_id = ? ORDER BY snapshot_version DESC LIMIT 1",
                (survey_id,),
            ).fetchone()
            return self._row_to_snapshot(row) if row else None

    def list_published_snapshots(self, survey_id: int) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM published_snapshots WHERE survey_id = ? ORDER BY snapshot_version DESC",
                (survey_id,),
            ).fetchall()
            return [self._row_to_snapshot(r) for r in rows]

    def backup_to(self, dest_path: str | Path) -> Path:
        dest = Path(dest_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(str(self.db_path), timeout=10.0) as src:
            with sqlite3.connect(str(dest)) as dst:
                src.backup(dst)
        return dest
