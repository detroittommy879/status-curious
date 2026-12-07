from __future__ import annotations

import json
import logging
from pathlib import Path

from app.db import Database
from app.schemas import FeedbackConfig, ShareConfig, SurveyCreate, SurveyUpdate

logger = logging.getLogger(__name__)


def seed_surveys_from_dir(db: Database, seed_dir: str | Path) -> list[str]:
    """
    Idempotently load JSON survey definitions in seed_dir.
    - Creates surveys not yet in DB.
    - If a seeded survey exists with 0 responses and a lower schema_version, upgrades it cleanly.
    """
    directory = Path(seed_dir)
    if not directory.exists() or not directory.is_dir():
        return []

    touched: list[str] = []
    for path in sorted(directory.glob("*.json")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            payload = SurveyCreate.model_validate(raw)
            existing = db.get_survey_by_slug(payload.slug, include_deleted=True)
            if existing is not None and existing["deleted_at"]:
                continue  # archived by the owner: leave it alone
            if existing is None:
                db.create_survey(payload)
                touched.append(payload.slug)
                logger.info("Seeded survey '%s' (v%s) from %s", payload.slug, payload.schema_version, path.name)
            elif (
                db.count_responses_any_state(existing["id"]) == 0
                and existing["schema_version"] != payload.schema_version
            ):
                upd = SurveyUpdate(**payload.model_dump(exclude={"slug"}))
                db.update_survey(payload.slug, upd, note=f"Upgraded from seed file {path.name}")
                touched.append(payload.slug)
                logger.info(
                    "Upgraded empty seeded survey '%s' to v%s",
                    payload.slug,
                    payload.schema_version,
                )
            else:
                # Backfill review/share settings onto a stored survey that has never had them configured.
                # Never overwrites settings an owner has saved from the dashboard.
                backfill = {}
                if existing["feedback"] == FeedbackConfig() and payload.feedback != FeedbackConfig():
                    backfill["feedback"] = payload.feedback
                if existing["share"] == ShareConfig() and payload.share != ShareConfig():
                    backfill["share"] = payload.share
                if backfill:
                    db.update_survey(payload.slug, SurveyUpdate(**backfill))
                    touched.append(payload.slug)
                    logger.info("Backfilled %s settings for '%s'", "/".join(backfill), payload.slug)
        except Exception as exc:
            logger.warning("Skipping seed file %s: %s", path.name, exc)
    return touched
