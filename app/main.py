
from __future__ import annotations

import json
import logging
import re
import sqlite3
import uuid
from html import escape as html_escape
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from app.analytics import compute_crosstab, compute_results, export_csv
from app.config import Settings, get_settings
from app.db import Database, IdempotencyConflictError, survey_definition
from app.feedback import normalize_feedback_submission, summarize_feedback
from app.logic_check import check_survey, describe_condition
from app.schemas import (
    FeedbackConfig,
    FeedbackSubmissionRequest,
    ForkRequest,
    LogicCheckRequest,
    FrontPageConfig,
    ShareConfig,
    PublishSnapshotRequest,
    PlaceSuggestionRequest,
    ResultsSignupRequest,
    SubmissionRequest,
    SubmissionResponse,
    SurveyCreate,
    SurveyUpdate,
    validate_and_normalize_answers,
)
from app.security import (
    compute_dedup_hash,
    create_form_token,
    enforce_rate_limit,
    get_client_ip,
    has_submitted_cookie,
    is_valid_admin_request,
    require_admin_auth,
    set_submitted_cookie,
    verify_form_token,
)
from app.seed import seed_surveys_from_dir

logger = logging.getLogger("status_curious")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = PROJECT_ROOT / "static"
AGENT_DOC_PATH = PROJECT_ROOT / "AGENT_API.md"


def _resolve_locale(survey: dict[str, Any], requested: str | None, accept_lang: str | None) -> str:
    default_loc = survey["default_locale"]
    published = {
        loc
        for loc, tr in survey["translations"].items()
        if tr.status == "published"
    }
    published.add(default_loc)

    def match(code: str) -> str | None:
        c = code.strip()
        if not c:
            return None
        if c in published:
            return c
        lower_map = {p.lower(): p for p in published}
        if c.lower() in lower_map:
            return lower_map[c.lower()]
        # Base language prefix fallback (e.g. zh-CN -> zh-Hans, es-MX -> es)
        prefix = c.split("-")[0].lower()
        if prefix == "zh" and "zh-Hans" in published:
            return "zh-Hans"
        for p in published:
            if p.lower().split("-")[0] == prefix:
                return p
        return None

    if requested:
        hit = match(requested)
        if hit:
            return hit

    if accept_lang:
        for part in accept_lang.split(","):
            lang_code = part.split(";")[0].strip()
            hit = match(lang_code)
            if hit:
                return hit

    return default_loc


def _locale_codes(survey: dict[str, Any]) -> set[str]:
    return {item["code"] for item in _available_locales(survey)}


def _available_locales(survey: dict[str, Any]) -> list[dict[str, str]]:
    default_loc = survey["default_locale"]
    default_tr = survey["translations"].get(default_loc)
    items: list[dict[str, str]] = [
        {
            "code": default_loc,
            "native_label": default_tr.native_label if default_tr else "English",
            "translation_version": default_tr.translation_version if default_tr else survey["schema_version"],
        }
    ]
    for code, tr in survey["translations"].items():
        if code == default_loc or tr.status != "published":
            continue
        items.append(
            {
                "code": code,
                "native_label": tr.native_label,
                "translation_version": tr.translation_version,
            }
        )
    return items


def _shorten(text: str, limit: int) -> str:
    """Trim to a word boundary for link previews."""
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    return text[: limit - 1].rsplit(" ", 1)[0].rstrip(",;:—-") + "…"


def _public_origin(request: Request) -> str:
    """https://host as the visitor sees it (behind a proxy too), for absolute link-preview URLs."""
    proto = request.headers.get("x-forwarded-proto", request.url.scheme).split(",")[0].strip().lower()
    host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc).split(",")[0].strip()
    if proto not in ("http", "https") or not re.fullmatch(r"[A-Za-z0-9.\-]+(:\d+)?", host):
        return ""
    return f"{proto}://{host}"


def _og_tags(request: Request, settings: Settings, path: str, title: str, desc: str, slug: str | None = None) -> str:
    """Open Graph + Twitter card tags, so shared links show a preview card. The image is
    static/og/<slug>.png if it exists, else static/og/default.png (see scripts/make_og_images.js)."""
    origin = _public_origin(request)
    if not origin:
        return ""
    e = html_escape
    tags = [
        f'<meta property="og:site_name" content="{e(settings.site_name)}" />',
        f'<meta property="og:url" content="{e(origin + settings.base_path + path)}" />',
        f'<meta name="twitter:title" content="{e(title)}" />',
        f'<meta name="twitter:description" content="{e(desc)}" />',
    ]
    for name in ([f"{slug}.png"] if slug else []) + ["default.png"]:
        img = STATIC_DIR / "og" / name
        if img.is_file():
            url = f"{origin}{settings.base_path}/static/og/{name}?v={int(img.stat().st_mtime)}"
            tags += [
                f'<meta property="og:image" content="{e(url)}" />',
                '<meta property="og:image:width" content="1200" />',
                '<meta property="og:image:height" content="630" />',
                f'<meta property="og:image:alt" content="{e(title)}" />',
                '<meta name="twitter:card" content="summary_large_image" />',
                f'<meta name="twitter:image" content="{e(url)}" />',
            ]
            break
    return "\n  ".join(tags)


def _render_html(
    filename: str, settings: Settings, extra_meta: dict[str, str] | None = None, og_extra: str = ""
) -> HTMLResponse:
    path = STATIC_DIR / filename
    html = path.read_text(encoding="utf-8")
    html = html.replace("__OG_EXTRA__", og_extra)
    base = settings.base_path
    cfg_json = json.dumps(
        {
            "basePath": base,
            "siteName": settings.site_name,
            "adminUsername": settings.admin_username,
        }
    )
    html = html.replace("__BASE_PATH__", base)
    html = html.replace("__SITE_NAME__", settings.site_name)
    html = html.replace("__ADMIN_USERNAME__", settings.admin_username)
    html = html.replace("__APP_CONFIG_JSON__", cfg_json)
    if extra_meta:
        for k, v in extra_meta.items():
            html = html.replace(k, v)
    return HTMLResponse(content=html, headers={"Cache-Control": "no-cache"})


def bump_version(version: str) -> str:
    """'2.1.0' -> '2.1.1'; anything without a trailing number gets '.1' appended."""
    head, _, last = version.rpartition(".")
    if last.isdigit():
        return f"{head}.{int(last) + 1}" if head else str(int(last) + 1)
    return f"{version}.1"


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    cfg.ensure_secrets()
    db = Database(cfg.database_path)
    seed_surveys_from_dir(db, cfg.seed_dir)

    base = cfg.base_path

    app = FastAPI(
        title=cfg.site_name,
        version="2.0.0",
        description="Reusable, multilingual, privacy-aware survey platform with idempotent submissions, versioned branching, and manual snapshot publication.",
        docs_url=f"{base}/docs",
        redoc_url=f"{base}/redoc",
        openapi_url=f"{base}/openapi.json",
    )
    app.state.settings = cfg
    app.state.db = db

    @app.middleware("http")
    async def request_size_and_security_headers(request: Request, call_next):
        # Enforce strict request body size limit (works even without Cloudflare/Nginx)
        if request.method in ("POST", "PUT", "PATCH"):
            limit = (
                cfg.max_admin_request_body_bytes
                if is_valid_admin_request(request, cfg)
                else cfg.max_request_body_bytes
            )
            too_large = JSONResponse(
                status_code=413, content={"detail": f"Request body too large (max {limit} bytes)."}
            )
            cl = request.headers.get("content-length")
            if cl:
                try:
                    if int(cl) > limit:
                        return too_large
                except ValueError:
                    return JSONResponse(status_code=400, content={"detail": "Invalid Content-Length header."})
            body = await request.body()
            if len(body) > limit:
                return too_large

        response: Response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if not request.url.path.endswith(("/docs", "/redoc")):
            response.headers.setdefault(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'",
            )
        return response

    app.mount(f"{base}/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    router = APIRouter(prefix=base)

    # ── Health & Agent Discovery ────────────────────────────────────────────
    @app.get("/healthz", include_in_schema=False)
    @router.get("/healthz", tags=["system"])
    def healthz() -> dict[str, Any]:
        return {"status": "ok", "db": db.healthcheck()}

    @router.get("/llms.txt", response_class=PlainTextResponse, tags=["agent"])
    def llms_txt(request: Request) -> PlainTextResponse:
        if AGENT_DOC_PATH.exists():
            text = AGENT_DOC_PATH.read_text(encoding="utf-8")
        else:
            text = f"# {cfg.site_name} Agent API\nSee {base}/openapi.json and {base}/docs\n"
        origin = f"{request.headers.get('x-forwarded-proto', request.url.scheme)}://{request.headers.get('host', request.url.netloc)}"
        text = text.replace("{{BASE_URL}}", f"{origin}{base}")
        return PlainTextResponse(text, media_type="text/plain; charset=utf-8")

    # ── Web Pages ───────────────────────────────────────────────────────────
    if base:
        @app.get("/", include_in_schema=False)
        def root_redirect() -> RedirectResponse:
            return RedirectResponse(url=f"{base}/", status_code=302)

    @router.get("", include_in_schema=False)
    def base_no_slash_redirect() -> RedirectResponse:
        return RedirectResponse(url=f"{base}/" if base else "/", status_code=301)

    @router.api_route("/", methods=["GET", "HEAD"], response_class=HTMLResponse, include_in_schema=False)
    def page_index(request: Request) -> HTMLResponse:
        desc = "Short community surveys with clear privacy facts. Results are checked by a person before anything is published."
        return _render_html(
            "index.html",
            cfg,
            og_extra=f'<meta property="og:title" content="{html_escape(cfg.site_name)}" />\n  '
            f'<meta property="og:description" content="{html_escape(desc)}" />\n  '
            '<meta property="og:type" content="website" />\n  '
            + _og_tags(request, cfg, "/", cfg.site_name, desc),
        )

    @router.api_route("/s/{slug}", methods=["GET", "HEAD"], response_class=HTMLResponse, include_in_schema=False)
    def page_survey(slug: str, request: Request) -> HTMLResponse:
        survey = db.get_survey_by_slug(slug)
        og_title = survey["title"] if survey else cfg.site_name
        og_desc = _shorten(survey["front_page"].intro or survey["description"] or "", 200) if survey else "Community survey"
        return _render_html(
            "survey.html",
            cfg,
            extra_meta={
                "__OG_TITLE__": html_escape(og_title),
                "__OG_DESC__": html_escape(og_desc),
            },
            og_extra=_og_tags(request, cfg, f"/s/{slug}", og_title, og_desc, survey["slug"] if survey else None),
        )

    @router.api_route(
        "/s/{slug}/results", methods=["GET", "HEAD"], response_class=HTMLResponse, include_in_schema=False
    )
    def page_results(slug: str, request: Request) -> HTMLResponse:
        survey = db.get_survey_by_slug(slug)
        og_title = f"Results: {survey['title']}" if survey else f"Results — {cfg.site_name}"
        return _render_html(
            "results.html",
            cfg,
            extra_meta={"__OG_TITLE__": html_escape(og_title)},
            og_extra=_og_tags(
                request, cfg, f"/s/{slug}/results", og_title,
                "Dated, reviewed summary of a community survey.", survey["slug"] if survey else None,
            ),
        )

    @router.api_route(
        "/s/{slug}/feedback", methods=["GET", "HEAD"], response_class=HTMLResponse, include_in_schema=False
    )
    def page_feedback(slug: str, request: Request) -> HTMLResponse:
        survey = db.get_survey_by_slug(slug)
        og_title = f"Help improve: {survey['title']}" if survey else cfg.site_name
        og_desc = "An anonymous review of a survey before it goes live: which questions work, which don't, and what's missing."
        return _render_html(
            "feedback.html",
            cfg,
            extra_meta={"__OG_TITLE__": html_escape(og_title), "__OG_DESC__": og_desc},
            og_extra=_og_tags(request, cfg, f"/s/{slug}/feedback", og_title, og_desc, survey["slug"] if survey else None),
        )

    # Distinct admin path (/surveys/admin-surveys) so browser password managers do not collide with generic /admin
    @router.api_route(
        "/admin-surveys", methods=["GET", "HEAD"], response_class=HTMLResponse, include_in_schema=False
    )
    def page_admin() -> HTMLResponse:
        return _render_html("admin.html", cfg)

    # ── Public Survey API (zero live response counts exposed!) ──────────────
    @router.get("/api/surveys", tags=["surveys"])
    def api_list_surveys(request: Request) -> list[dict[str, Any]]:
        enforce_rate_limit(request, "api", cfg.rate_limit_api_per_min, 60, cfg)
        is_admin = is_valid_admin_request(request, cfg)
        rows = [
            s
            for s in db.list_surveys(include_non_open=True)
            # Drafts stay private unless their owner has opened them up for review
            if is_admin or s["status"] != "draft" or s["feedback"].enabled
        ]
        out: list[dict[str, Any]] = []
        for s in rows:
            snap = db.get_latest_published_snapshot(s["id"])
            item: dict[str, Any] = {
                "slug": s["slug"],
                "title": s["title"],
                "description": s["description"],
                "schema_version": s["schema_version"],
                "status": s["status"],
                "dataset_mode": s["dataset_mode"],
                "default_locale": s["default_locale"],
                "available_locales": _available_locales(s),
                "question_count": len(s["questions"]),
                "has_published_snapshot": snap is not None,
                "results_url": f"{base}/s/{s['slug']}/results",
                "feedback_enabled": s["feedback"].enabled,
                "feedback_url": f"{base}/s/{s['slug']}/feedback" if s["feedback"].enabled else None,
                # For the "know someone who fits?" share button on the survey index
                "share": (
                    {"target_group": s["share"].target_group, "message": s["share"].message}
                    if s["share"].enabled and s["status"] == "open"
                    else None
                ),
                "created_at": s["created_at"],
                "updated_at": s["updated_at"],
            }
            if is_admin:
                item.update(
                    {
                        "feedback_count": s["feedback_count"],
                        "forked_from": s["forked_from"],
                        "share_enabled": s["share"].enabled,
                        "results_signup_enabled": s["share"].results_signup,
                        "results_signup_count": db.count_results_signups(s["id"]),
                        "response_count": s["response_count"],
                        "pilot_response_count": s["pilot_response_count"],
                        "live_response_count": s["live_response_count"],
                        "min_responses_for_review": s["min_responses_for_review"],
                        "ready_for_review": s["ready_for_review"],
                    }
                )
            out.append(item)
        return out

    @router.get("/api/surveys/{slug}", tags=["surveys"])
    def api_get_survey(
        slug: str,
        request: Request,
        lang: str | None = Query(default=None, max_length=16),
    ) -> dict[str, Any]:
        enforce_rate_limit(request, "api", cfg.rate_limit_api_per_min, 60, cfg)
        survey = db.get_survey_by_slug(slug)
        is_admin = is_valid_admin_request(request, cfg)
        if not survey or (survey["status"] == "draft" and not is_admin):
            raise HTTPException(status_code=404, detail="Survey not found.")

        resolved_locale = _resolve_locale(survey, lang, request.headers.get("accept-language"))
        published_translations = {
            code: tr.model_dump(mode="json")
            for code, tr in survey["translations"].items()
            if tr.status == "published" or code == survey["default_locale"]
        }

        return {
            "slug": survey["slug"],
            "title": survey["title"],
            "description": survey["description"],
            "disclaimer": survey["disclaimer"],
            "schema_version": survey["schema_version"],
            "status": survey["status"],
            "dataset_mode": survey["dataset_mode"],
            "default_locale": survey["default_locale"],
            "resolved_locale": resolved_locale,
            "available_locales": _available_locales(survey),
            "front_page": survey["front_page"].model_dump(mode="json"),
            "results_status_message": survey["results_status_message"],
            "expected_update_date": survey["expected_update_date"],
            "results_url": f"{base}/s/{survey['slug']}/results",
            "share": survey["share"].model_dump(mode="json"),
            "feedback_url": f"{base}/s/{survey['slug']}/feedback" if survey["feedback"].enabled else None,
            "questions": [q.model_dump(mode="json") for q in survey["questions"]],
            "translations": published_translations,
            "already_submitted": has_submitted_cookie(request, survey["slug"], cfg),
            "form_token": create_form_token(survey["slug"], cfg),
            "created_at": survey["created_at"],
            "updated_at": survey["updated_at"],
        }

    @router.post(
        "/api/surveys/{slug}/responses",
        response_model=SubmissionResponse,
        status_code=201,
        tags=["responses"],
    )
    def api_submit_response(
        slug: str,
        payload: SubmissionRequest,
        request: Request,
        response: Response,
    ) -> SubmissionResponse:
        enforce_rate_limit(request, "submit_min", cfg.rate_limit_submit_per_min, 60, cfg)
        enforce_rate_limit(request, "submit_hr", cfg.rate_limit_submit_per_hour, 3600, cfg)

        survey = db.get_survey_by_slug(slug)
        if not survey:
            raise HTTPException(status_code=404, detail="Survey not found.")

        is_agent = is_valid_admin_request(request, cfg)
        if survey["status"] != "open":
            raise HTTPException(
                status_code=403,
                detail="This survey is closed and is no longer accepting new responses.",
            )

        # Prevent stale drafts from attaching to a changed questionnaire version
        if payload.schema_version and payload.schema_version != survey["schema_version"]:
            raise HTTPException(
                status_code=409,
                detail="This survey was updated since you started. Please reload the page to complete the current version.",
            )

        idempotency_key = (payload.idempotency_key or "").strip()
        if not idempotency_key:
            if is_agent:
                idempotency_key = f"agent-{uuid.uuid4().hex}"
            else:
                raise HTTPException(
                    status_code=422,
                    detail="Missing idempotency_key. Please refresh the page and submit again.",
                )

        if is_agent:
            if not survey["allow_agent_submissions"]:
                raise HTTPException(status_code=403, detail="Agent API submissions are disabled for this survey.")
            source = "agent"
            dedup_hash = None
            duplicate_signal = False
        else:
            # 1. Honeypot check
            if payload.website and payload.website.strip():
                raise HTTPException(status_code=422, detail="Invalid submission.")

            # 2. Signed form-load timestamp check (anti-bot)
            ok_token, token_err = verify_form_token(payload.form_token, survey["slug"], cfg)
            if not ok_token:
                raise HTTPException(status_code=400, detail=token_err)

            # 3. Privacy-preserving network hash: quality signal by default (shared-network safe!)
            client_ip = get_client_ip(request, cfg)
            dedup_hash = compute_dedup_hash(survey["slug"], client_ip, cfg)
            existing_ip_count = db.count_dedup_hash(survey["id"], dedup_hash)
            max_per_ip = survey["max_per_ip_hash"]
            if max_per_ip > 0 and existing_ip_count >= max_per_ip:
                raise HTTPException(
                    status_code=409,
                    detail="The configured submission limit for this network has been reached.",
                )
            duplicate_signal = (
                cfg.soft_duplicate_threshold > 0 and existing_ip_count >= cfg.soft_duplicate_threshold
            )
            source = "web"

        # Validate & strip hidden answers according to declarative branching rules
        normalized, errors = validate_and_normalize_answers(survey["questions"], payload.answers)
        if errors:
            raise HTTPException(status_code=422, detail={"message": errors[0], "errors": errors})

        resolved_locale = _resolve_locale(survey, payload.response_locale, None)
        tr = survey["translations"].get(resolved_locale)
        tr_version = payload.translation_version or (
            tr.translation_version if tr else survey["schema_version"]
        )
        recruitment_source = payload.recruitment_source or "direct"

        try:
            response_id, is_dup_retry = db.create_response_idempotent(
                survey_id=survey["id"],
                idempotency_key=idempotency_key,
                answers=normalized,
                schema_version=survey["schema_version"],
                translation_version=tr_version,
                response_locale=resolved_locale,
                recruitment_source=recruitment_source,
                dataset_mode=survey["dataset_mode"],
                source=source,
                dedup_hash=dedup_hash,
                duplicate_signal=duplicate_signal,
            )
        except IdempotencyConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        except sqlite3.OperationalError:
            logger.error("Database write error while saving survey response for slug=%s", survey["slug"])
            raise HTTPException(
                status_code=500,
                detail="Temporary storage error: your response was NOT saved. Your answers are still here—please try submitting again.",
            )

        if is_dup_retry:
            response.status_code = 200

        if not is_agent:
            set_submitted_cookie(response, request, survey["slug"], cfg)

        return SubmissionResponse(
            ok=True,
            response_id=response_id,
            survey_slug=survey["slug"],
            schema_version=survey["schema_version"],
            duplicate_retry=is_dup_retry,
            results_url=f"{base}/s/{survey['slug']}/results",
            message="Your response has been saved."
            if not is_dup_retry
            else "Your response was already saved.",
        )

    # ── Pre-survey feedback mode (anonymous question review) ────────────────
    def _get_feedback_survey(slug: str) -> dict[str, Any]:
        survey = db.get_survey_by_slug(slug)
        if not survey or not survey["feedback"].enabled:
            raise HTTPException(status_code=404, detail="This survey is not open for feedback.")
        return survey

    @router.get("/api/surveys/{slug}/feedback-form", tags=["feedback"])
    def api_feedback_form(slug: str, request: Request) -> dict[str, Any]:
        enforce_rate_limit(request, "api", cfg.rate_limit_api_per_min, 60, cfg)
        survey = _get_feedback_survey(slug)
        fb = survey["feedback"]
        return {
            "slug": survey["slug"],
            "title": survey["title"],
            "description": survey["description"],
            "status": survey["status"],
            "dataset_mode": survey["dataset_mode"],
            "schema_version": survey["schema_version"],
            "front_page": survey["front_page"].model_dump(mode="json"),
            # Every question, including branched ones, so reviewers can comment on all of them
            "questions": [
                {
                    **q.model_dump(mode="json"),
                    "shown_when": describe_condition(q.show_if, by_id) if q.show_if else None,
                }
                for by_id in [{x.id: x for x in survey["questions"]}]
                for q in survey["questions"]
            ],
            "feedback": {
                "origin_story": fb.origin_story,
                "research_question": fb.research_question,
                "reviewer_note": fb.reviewer_note,
                "allow_proposals": fb.allow_proposals,
                "overall_questions": [q.model_dump(mode="json") for q in fb.overall_questions],
            },
            "share": survey["share"].model_dump(mode="json"),
            "survey_url": f"{base}/s/{survey['slug']}" if survey["status"] != "draft" else None,
            "form_token": create_form_token(survey["slug"], cfg),
        }

    @router.post("/api/surveys/{slug}/feedback", status_code=201, tags=["feedback"])
    def api_submit_feedback(
        slug: str, payload: FeedbackSubmissionRequest, request: Request, response: Response
    ) -> dict[str, Any]:
        enforce_rate_limit(request, "feedback_min", cfg.rate_limit_submit_per_min, 60, cfg)
        enforce_rate_limit(request, "feedback_hr", cfg.rate_limit_submit_per_hour, 3600, cfg)
        survey = _get_feedback_survey(slug)

        if payload.website and payload.website.strip():
            raise HTTPException(status_code=422, detail="Invalid submission.")
        ok_token, token_err = verify_form_token(payload.form_token, survey["slug"], cfg)
        if not ok_token:
            raise HTTPException(status_code=400, detail=token_err)
        if payload.schema_version and payload.schema_version != survey["schema_version"]:
            raise HTTPException(
                status_code=409,
                detail="The survey was edited while you were reviewing it. Copy anything long you wrote, then reload the page.",
            )

        per_question, overall, proposals, errors = normalize_feedback_submission(survey, payload)
        if errors:
            raise HTTPException(status_code=422, detail={"message": errors[0], "errors": errors})

        dedup_hash = compute_dedup_hash(f"feedback:{survey['slug']}", get_client_ip(request, cfg), cfg)
        duplicate_signal = (
            cfg.soft_duplicate_threshold > 0
            and db.count_feedback_dedup_hash(survey["id"], dedup_hash) >= cfg.soft_duplicate_threshold
        )
        try:
            feedback_id, is_dup = db.create_feedback_idempotent(
                survey_id=survey["id"],
                idempotency_key=payload.idempotency_key,
                schema_version=survey["schema_version"],
                question_feedback=per_question,
                overall=overall,
                proposals=proposals,
                recruitment_source=payload.recruitment_source or "direct",
                dedup_hash=dedup_hash,
                duplicate_signal=duplicate_signal,
            )
        except IdempotencyConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        if is_dup:
            response.status_code = 200
        return {"ok": True, "feedback_id": feedback_id, "duplicate_retry": is_dup}

    # ── Early-results sign-up ("email me when results are ready") ──
    # Stored in its own table with no response id, IP hash or time of day, so an email can't be
    # tied to anyone's answers. Same reply whether the email is new or already on the list.
    @router.post("/api/surveys/{slug}/results-signup", status_code=201, tags=["survey"])
    def api_results_signup(slug: str, payload: ResultsSignupRequest, request: Request) -> dict[str, Any]:
        enforce_rate_limit(request, "signup_min", cfg.rate_limit_submit_per_min, 60, cfg)
        enforce_rate_limit(request, "signup_hr", cfg.rate_limit_submit_per_hour, 3600, cfg)
        survey = db.get_survey_by_slug(slug)
        if not survey or survey["status"] == "draft" or not survey["share"].results_signup:
            raise HTTPException(status_code=404, detail="Survey not found.")
        if payload.website and payload.website.strip():
            raise HTTPException(status_code=422, detail="Invalid submission.")
        ok_token, token_err = verify_form_token(payload.form_token, survey["slug"], cfg)
        if not ok_token:
            raise HTTPException(status_code=400, detail=token_err)
        locale = payload.locale if payload.locale in _locale_codes(survey) else None
        db.add_results_signup(survey["id"], payload.email, locale)
        return {"ok": True}

    @router.post("/api/surveys/{slug}/place-suggestions", status_code=201, tags=["survey"])
    def api_place_suggestion(slug: str, payload: PlaceSuggestionRequest, request: Request) -> dict[str, Any]:
        enforce_rate_limit(request, "suggest_min", cfg.rate_limit_submit_per_min, 60, cfg)
        enforce_rate_limit(request, "suggest_hr", cfg.rate_limit_submit_per_hour, 3600, cfg)
        survey = db.get_survey_by_slug(slug)
        if not survey or survey["status"] == "draft" or not survey["share"].enabled:
            raise HTTPException(status_code=404, detail="Survey not found.")
        if payload.website and payload.website.strip():
            raise HTTPException(status_code=422, detail="Invalid submission.")
        ok_token, token_err = verify_form_token(payload.form_token, survey["slug"], cfg)
        if not ok_token:
            raise HTTPException(status_code=400, detail=token_err)
        db.add_place_suggestion(survey["id"], " ".join(payload.text.split()))
        return {"ok": True}

    # ── Public Results Endpoint (strict separation of collection vs publication) ─
    @router.get("/api/surveys/{slug}/results", tags=["results"])
    def api_public_results(
        slug: str,
        request: Request,
        lang: str | None = Query(default=None, max_length=16),
    ) -> dict[str, Any]:
        enforce_rate_limit(request, "api", cfg.rate_limit_api_per_min, 60, cfg)
        survey = db.get_survey_by_slug(slug)
        if not survey or survey["status"] == "draft":
            raise HTTPException(status_code=404, detail="Survey not found.")

        resolved_locale = _resolve_locale(survey, lang, request.headers.get("accept-language"))
        tr = survey["translations"].get(resolved_locale)
        title = (tr.title if tr and tr.title else None) or survey["title"]
        status_msg = (
            (tr.results_status_message if tr and tr.results_status_message else None)
            or survey["results_status_message"]
        )

        snapshot = db.get_latest_published_snapshot(survey["id"])
        if snapshot is None:
            # Expose ZERO live counts, ZERO charts, ZERO raw answers, ZERO unpublished data!
            return {
                "slug": survey["slug"],
                "title": title,
                "status": survey["status"],
                "publication_status": "unpublished",
                "resolved_locale": resolved_locale,
                "available_locales": _available_locales(survey),
                "results_status_message": status_msg,
                "expected_update_date": survey["expected_update_date"],
                "collection_continues": survey["status"] == "open",
                "published_snapshot": None,
            }

        return {
            "slug": survey["slug"],
            "title": title,
            "status": survey["status"],
            "publication_status": "published",
            "resolved_locale": resolved_locale,
            "available_locales": _available_locales(survey),
            "results_status_message": status_msg,
            "expected_update_date": survey["expected_update_date"],
            "collection_continues": snapshot["collection_continues"],
            "published_snapshot": snapshot,
        }

    # ── Admin & AI-Agent Management API (Auth via Depends BEFORE validation) ─
    def admin_dep(request: Request) -> None:
        require_admin_auth(request, cfg)

    @router.get("/api/admin/verify", tags=["admin"], dependencies=[Depends(admin_dep)])
    def api_admin_verify(request: Request) -> dict[str, Any]:
        peer = request.client.host if request.client else "unknown"
        return {
            "ok": True,
            "site_name": cfg.site_name,
            "base_path": cfg.base_path,
            "admin_username": cfg.admin_username,
            "proxy_mode": cfg.proxy_mode,
            # Deployment check: should be YOUR public IP. If it's a private/proxy address,
            # PROXY_MODE / TRUSTED_PROXY_IPS are wrong and every visitor shares one rate limit.
            "client_ip_seen": get_client_ip(request, cfg),
            "connected_from": peer,
        }

    def _admin_survey_view(survey: dict[str, Any], **extra: Any) -> dict[str, Any]:
        return {
            **survey_definition(survey),
            "response_count": survey["response_count"],
            "pilot_response_count": survey["pilot_response_count"],
            "live_response_count": survey["live_response_count"],
            "feedback_count": survey["feedback_count"],
            "ready_for_review": survey["ready_for_review"],
            "questions_locked": questions_locked(survey),
            "total_responses_any_state": db.count_responses_any_state(survey["id"]),
            "results_signup_count": db.count_results_signups(survey["id"]),
            "public_url": f"{base}/s/{survey['slug']}",
            "feedback_url": f"{base}/s/{survey['slug']}/feedback",
            "results_url": f"{base}/s/{survey['slug']}/results",
            "created_at": survey["created_at"],
            "updated_at": survey["updated_at"],
            **extra,
        }

    def questions_locked(survey: dict[str, Any]) -> bool:
        """Questions lock once a survey has any live response (hidden or trashed ones count too).
        Pilot responses don't lock them: piloting exists to find questions that need fixing."""
        return db.count_responses_any_state(survey["id"], dataset_mode="live") > 0

    def _slug_taken_detail(slug: str) -> str:
        other = db.get_survey_by_slug(slug, include_deleted=True)
        if other and other["deleted_at"]:
            return f"An archived survey already uses '{slug}'. Restore it, or pick another slug."
        return f"Survey with slug '{slug}' already exists."

    @router.get("/api/admin/surveys/{slug}", tags=["admin"], dependencies=[Depends(admin_dep)])
    def api_admin_get_survey(slug: str) -> dict[str, Any]:
        survey = db.get_survey_by_slug(slug)
        if not survey:
            raise HTTPException(status_code=404, detail="Survey not found.")
        return _admin_survey_view(survey, snapshots=db.list_published_snapshots(survey["id"]))

    @router.post("/api/surveys", status_code=201, tags=["admin", "agent"], dependencies=[Depends(admin_dep)])
    def api_create_survey(payload: SurveyCreate) -> dict[str, Any]:
        try:
            created = db.create_survey(payload)
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail=_slug_taken_detail(payload.slug))
        return _admin_survey_view(created)

    @router.put("/api/surveys/{slug}", tags=["admin", "agent"], dependencies=[Depends(admin_dep)])
    def api_update_survey(slug: str, payload: SurveyUpdate) -> dict[str, Any]:
        existing = db.get_survey_by_slug(slug)
        if not existing:
            raise HTTPException(status_code=404, detail="Survey not found.")
        return _apply_survey_update(existing, payload, note="Saved")

    def _apply_survey_update(existing: dict[str, Any], payload: SurveyUpdate, note: str) -> dict[str, Any]:
        slug = existing["slug"]
        extra: dict[str, Any] = {}
        changed_ids: list[str] = []
        if payload.questions is not None:
            old_by_id = {q.id: q.model_dump(mode="json") for q in existing["questions"]}
            new_q = [q.model_dump(mode="json") for q in payload.questions]
            changed_ids = [q["id"] for q in new_q if old_by_id.get(q["id"]) != q]
            questions_changed = new_q != list(old_by_id.values())
            # Once live responses exist, the questions are frozen: fork into a new survey instead.
            # Re-sending identical questions (e.g. a full-form save from the dashboard) is fine.
            if questions_changed and questions_locked(existing):
                raise HTTPException(
                    status_code=409,
                    detail="This survey already has live responses, so its questions can't be changed. Fork it into a new survey and edit the copy.",
                )
            # Pilot responses exist for this version: give the new wording its own version number,
            # so every response stays tied to the exact questions it answered.
            current_version = payload.schema_version or existing["schema_version"]
            if questions_changed and db.count_responses_for_version(existing["id"], current_version) > 0:
                # Going back to a wording used before reuses that wording's version number
                same = db.version_for_questions(existing["id"], new_q)
                if same:
                    new_version = same
                else:
                    used = db.versions_in_use(existing["id"])
                    new_version = bump_version(current_version)
                    while new_version in used:
                        new_version = bump_version(new_version)
                if new_version != current_version:
                    payload.schema_version = new_version
                    extra["version_bumped"] = {"from": current_version, "to": new_version}
            if questions_changed:
                # A translation is stale for a changed question only if its text for that
                # question wasn't updated in this same save.
                trs = payload.translations if payload.translations is not None else existing["translations"]
                old_trs = existing["translations"] or {}

                def _tq(tr: Any, qid: str) -> Any:
                    q = (tr.questions or {}).get(qid) if tr else None
                    return q.model_dump(mode="json") if q is not None else None

                stale_by_locale = {
                    code: [
                        qid for qid in changed_ids
                        if qid in (tr.questions or {}) and _tq(tr, qid) == _tq(old_trs.get(code), qid)
                    ]
                    for code, tr in trs.items()
                    if code != existing["default_locale"]
                }
                stale = sorted(code for code, ids in stale_by_locale.items() if ids)
                if stale:
                    stale_ids = sorted({qid for ids in stale_by_locale.values() for qid in ids})
                    extra["translation_warning"] = {"locales": stale, "question_ids": stale_ids}
        try:
            updated = db.update_survey(slug, payload, note=note)
        except ValidationError as exc:
            raise HTTPException(
                status_code=422,
                detail=[{"loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors(include_url=False)],
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        if not updated:
            raise HTTPException(status_code=404, detail="Survey not found.")
        return _admin_survey_view(updated, **extra)

    # ── Admin: sharing (responses per ?source= tag, and suggested places) ──
    @router.get("/api/admin/surveys/{slug}/sharing", tags=["admin"], dependencies=[Depends(admin_dep)])
    def api_sharing(slug: str) -> dict[str, Any]:
        survey = db.get_survey_by_slug(slug)
        if not survey:
            raise HTTPException(status_code=404, detail="Survey not found.")
        return {
            "slug": survey["slug"],
            "sources": db.responses_by_source(survey["id"]),
            "suggestions": db.list_place_suggestions(survey["id"]),
        }

    @router.delete(
        "/api/admin/surveys/{slug}/place-suggestions/{suggestion_id}", tags=["admin"], dependencies=[Depends(admin_dep)]
    )
    def api_delete_place_suggestion(slug: str, suggestion_id: int) -> dict[str, Any]:
        survey = db.get_survey_by_slug(slug)
        if not survey:
            raise HTTPException(status_code=404, detail="Survey not found.")
        if not db.delete_place_suggestion(survey["id"], suggestion_id):
            raise HTTPException(status_code=404, detail="Suggestion not found.")
        return {"ok": True}

    # ── Admin: early-results sign-up list ──
    @router.get("/api/admin/surveys/{slug}/results-signups", tags=["admin"], dependencies=[Depends(admin_dep)])
    def api_list_results_signups(slug: str) -> dict[str, Any]:
        survey = db.get_survey_by_slug(slug)
        if not survey:
            raise HTTPException(status_code=404, detail="Survey not found.")
        rows = db.list_results_signups(survey["id"])
        return {"slug": survey["slug"], "enabled": survey["share"].results_signup, "count": len(rows), "signups": rows}

    @router.delete("/api/admin/surveys/{slug}/results-signups", tags=["admin"], dependencies=[Depends(admin_dep)])
    def api_delete_all_results_signups(slug: str) -> dict[str, Any]:
        survey = db.get_survey_by_slug(slug)
        if not survey:
            raise HTTPException(status_code=404, detail="Survey not found.")
        return {"ok": True, "deleted": db.delete_results_signups(survey["id"])}

    @router.delete(
        "/api/admin/surveys/{slug}/results-signups/{signup_id}", tags=["admin"], dependencies=[Depends(admin_dep)]
    )
    def api_delete_results_signup(slug: str, signup_id: int) -> dict[str, Any]:
        survey = db.get_survey_by_slug(slug)
        if not survey:
            raise HTTPException(status_code=404, detail="Survey not found.")
        if not db.delete_results_signups(survey["id"], signup_id):
            raise HTTPException(status_code=404, detail="Sign-up not found.")
        return {"ok": True}

    # ── Admin: revision history (every saved version; restoring adds a new one) ──
    @router.get("/api/admin/surveys/{slug}/revisions", tags=["admin"], dependencies=[Depends(admin_dep)])
    def api_list_revisions(slug: str) -> dict[str, Any]:
        survey = db.get_survey_by_slug(slug)
        if not survey:
            raise HTTPException(status_code=404, detail="Survey not found.")
        return {"slug": survey["slug"], "revisions": db.list_revisions(survey["id"])}

    @router.get(
        "/api/admin/surveys/{slug}/revisions/{revision}", tags=["admin"], dependencies=[Depends(admin_dep)]
    )
    def api_get_revision(slug: str, revision: int) -> dict[str, Any]:
        survey = db.get_survey_by_slug(slug)
        rev = db.get_revision(survey["id"], revision) if survey else None
        if not rev:
            raise HTTPException(status_code=404, detail="Revision not found.")
        return rev

    @router.post(
        "/api/admin/surveys/{slug}/revisions/{revision}/restore",
        tags=["admin"],
        dependencies=[Depends(admin_dep)],
    )
    def api_restore_revision(slug: str, revision: int) -> dict[str, Any]:
        """Bring back an old revision's content (questions, texts, settings) as a new revision.
        Status and pilot/live mode stay as they are now. Locked questions stay locked."""
        survey = db.get_survey_by_slug(slug)
        rev = db.get_revision(survey["id"], revision) if survey else None
        if not survey or not rev:
            raise HTTPException(status_code=404, detail="Revision not found.")
        content = {
            k: v for k, v in rev["definition"].items()
            if k not in ("slug", "status", "dataset_mode", "forked_from")
        }
        try:
            payload = SurveyUpdate.model_validate(content)
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc))
        return _apply_survey_update(survey, payload, note=f"Restored revision {revision}")

    @router.get("/api/admin/survey-template", tags=["admin"], dependencies=[Depends(admin_dep)])
    def api_admin_survey_template() -> dict[str, Any]:
        """Defaults for a brand-new survey in the dashboard editor."""
        return {
            "slug": "",
            "title": "",
            "description": "",
            "disclaimer": "",
            "schema_version": "1.0.0",
            "status": "draft",
            "dataset_mode": "pilot",
            "default_locale": "en",
            "front_page": FrontPageConfig().model_dump(mode="json"),
            "feedback": FeedbackConfig().model_dump(mode="json"),
            "share": ShareConfig().model_dump(mode="json"),
            "questions": [
                {"id": "q1", "type": "single_choice", "title": "", "options": [
                    {"value": "yes", "label": "Yes"}, {"value": "no", "label": "No"}
                ]}
            ],
            "translations": {},
        }

    @router.post(
        "/api/admin/surveys/{slug}/fork", status_code=201, tags=["admin"], dependencies=[Depends(admin_dep)]
    )
    def api_fork_survey(slug: str, payload: ForkRequest) -> dict[str, Any]:
        try:
            forked = db.fork_survey(slug, payload.new_slug, payload.title)
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail=_slug_taken_detail(payload.new_slug))
        if not forked:
            raise HTTPException(status_code=404, detail="Survey not found.")
        return _admin_survey_view(forked)

    # ── Admin: logic check (which questions can be shown, and to whom) ──────
    @router.get("/api/admin/surveys/{slug}/logic-check", tags=["admin"], dependencies=[Depends(admin_dep)])
    def api_admin_logic_check(slug: str) -> dict[str, Any]:
        """
        Exhaustively checks the survey's branching: whether every question can be reached, a
        plain-language 'shown only if' for each, example answers that show it (accepted by the
        server's validator), and optional questions whose blank answer silently hides later ones.
        """
        survey = db.get_survey_by_slug(slug)
        if not survey:
            raise HTTPException(status_code=404, detail="Survey not found.")
        return {"slug": survey["slug"], "title": survey["title"], **check_survey(survey["questions"])}

    @router.post("/api/admin/logic-check", tags=["admin"], dependencies=[Depends(admin_dep)])
    def api_admin_logic_check_draft(payload: LogicCheckRequest) -> dict[str, Any]:
        """Same check for unsaved questions (the editor calls this before saving)."""
        return check_survey(payload.questions)

    # ── Admin: pre-survey feedback review ───────────────────────────────────
    @router.get("/api/admin/surveys/{slug}/feedback", tags=["admin"], dependencies=[Depends(admin_dep)])
    def api_admin_feedback(slug: str) -> dict[str, Any]:
        survey = db.get_survey_by_slug(slug)
        if not survey:
            raise HTTPException(status_code=404, detail="Survey not found.")
        submissions = db.list_feedback(survey["id"], include_hidden=True)
        return {
            **summarize_feedback(survey, [f for f in submissions if not f["is_hidden"]]),
            "feedback_enabled": survey["feedback"].enabled,
            "submissions": submissions,
        }

    @router.patch(
        "/api/admin/surveys/{slug}/feedback/{feedback_id}", tags=["admin"], dependencies=[Depends(admin_dep)]
    )
    def api_admin_toggle_feedback(slug: str, feedback_id: int, is_hidden: bool = Query(...)) -> dict[str, Any]:
        survey = db.get_survey_by_slug(slug)
        if not survey or not db.set_feedback_hidden(survey["id"], feedback_id, is_hidden):
            raise HTTPException(status_code=404, detail="Feedback not found.")
        return {"ok": True, "feedback_id": feedback_id, "is_hidden": is_hidden}

    @router.delete(
        "/api/admin/surveys/{slug}/feedback/{feedback_id}", tags=["admin"], dependencies=[Depends(admin_dep)]
    )
    def api_admin_delete_feedback(
        slug: str, feedback_id: int, purge: bool = Query(default=False)
    ) -> dict[str, Any]:
        """Moves a review to the trash. `?purge=true` permanently deletes one that's already in the trash."""
        survey = db.get_survey_by_slug(slug)
        if not survey:
            raise HTTPException(status_code=404, detail="Survey not found.")
        if purge:
            if not db.purge_feedback(survey["id"], feedback_id):
                raise HTTPException(status_code=404, detail="Review not found in the trash. Trash it first.")
            return {"ok": True, "purged_feedback_id": feedback_id}
        if not db.trash_feedback(survey["id"], feedback_id):
            raise HTTPException(status_code=404, detail="Feedback not found.")
        return {"ok": True, "trashed_feedback_id": feedback_id}

    @router.post(
        "/api/admin/surveys/{slug}/feedback/{feedback_id}/restore", tags=["admin"], dependencies=[Depends(admin_dep)]
    )
    def api_admin_restore_feedback(slug: str, feedback_id: int) -> dict[str, Any]:
        survey = db.get_survey_by_slug(slug)
        if not survey or not db.restore_feedback(survey["id"], feedback_id):
            raise HTTPException(status_code=404, detail="Review not found in the trash.")
        return {"ok": True, "restored_feedback_id": feedback_id}

    @router.get("/api/admin/surveys/{slug}/trash", tags=["admin"], dependencies=[Depends(admin_dep)])
    def api_admin_trash(slug: str) -> dict[str, Any]:
        """Trashed responses and reviews for a survey. Restore them, or purge them for good."""
        survey = db.get_survey_by_slug(slug)
        if not survey:
            raise HTTPException(status_code=404, detail="Survey not found.")
        return {
            "slug": survey["slug"],
            "responses": db.list_responses(survey["id"], include_hidden=True, trashed=True),
            "feedback": db.list_feedback(survey["id"], include_hidden=True, trashed=True),
        }

    @router.delete("/api/surveys/{slug}", tags=["admin", "agent"], dependencies=[Depends(admin_dep)])
    def api_delete_survey(slug: str, purge: bool = Query(default=False)) -> dict[str, Any]:
        """Archives the survey: it disappears from every page and list, but nothing is deleted and
        `POST /api/admin/surveys/{slug}/restore` brings it back. `?purge=true` permanently deletes an
        already-archived survey with all its responses, reviews, snapshots and history."""
        if purge:
            if not db.purge_survey(slug):
                raise HTTPException(status_code=404, detail="No archived survey with that slug. Archive it first.")
            return {"ok": True, "purged": slug}
        if not db.archive_survey(slug):
            raise HTTPException(status_code=404, detail="Survey not found.")
        return {"ok": True, "archived": slug}

    @router.post("/api/admin/surveys/{slug}/restore", tags=["admin"], dependencies=[Depends(admin_dep)])
    def api_restore_survey(slug: str) -> dict[str, Any]:
        if not db.restore_survey(slug):
            raise HTTPException(status_code=404, detail="No archived survey with that slug.")
        survey = db.get_survey_by_slug(slug)
        assert survey is not None
        return _admin_survey_view(survey)

    @router.get("/api/admin/archived-surveys", tags=["admin"], dependencies=[Depends(admin_dep)])
    def api_archived_surveys() -> list[dict[str, Any]]:
        return [
            {
                "slug": s["slug"],
                "title": s["title"],
                "status": s["status"],
                "schema_version": s["schema_version"],
                "response_count": s["response_count"],
                "feedback_count": s["feedback_count"],
                "archived_at": s["deleted_at"],
            }
            for s in db.list_surveys(include_non_open=True, archived=True)
        ]

    # ── Admin-Only Review, Crosstab, Export, and Snapshot Publication ───────
    @router.get("/api/admin/surveys/{slug}/review", tags=["admin"], dependencies=[Depends(admin_dep)])
    def api_admin_review(
        slug: str,
        dataset_mode: str | None = Query(default=None, pattern="^(pilot|live)$"),
        exclude_duplicate_signals: bool = Query(default=False),
    ) -> dict[str, Any]:
        survey = db.get_survey_by_slug(slug)
        if not survey:
            raise HTTPException(status_code=404, detail="Survey not found.")
        mode = dataset_mode or survey["dataset_mode"]
        responses = db.list_responses(survey["id"], include_hidden=False, dataset_mode=mode)
        if exclude_duplicate_signals:
            responses = [r for r in responses if not r.get("duplicate_signal")]

        aggregates = compute_results(
            survey, responses, include_private_text=True, suppress_below=None
        )
        return {
            "slug": survey["slug"],
            "title": survey["title"],
            "schema_version": survey["schema_version"],
            "dataset_mode": mode,
            "min_responses_for_review": survey["min_responses_for_review"],
            "ready_for_review": bool(
                survey["min_responses_for_review"] is not None
                and len(responses) >= survey["min_responses_for_review"]
            ),
            "pilot_response_count": survey["pilot_response_count"],
            "live_response_count": survey["live_response_count"],
            "latest_published_snapshot": db.get_latest_published_snapshot(survey["id"]),
            "aggregates": aggregates,
        }

    @router.get("/api/admin/surveys/{slug}/crosstab", tags=["admin"], dependencies=[Depends(admin_dep)])
    def api_admin_crosstab(
        slug: str,
        row_q: str = Query(...),
        col_q: str = Query(...),
        dataset_mode: str | None = Query(default=None, pattern="^(pilot|live)$"),
        suppress_below: int | None = Query(default=None, ge=2, le=50),
    ) -> dict[str, Any]:
        survey = db.get_survey_by_slug(slug)
        if not survey:
            raise HTTPException(status_code=404, detail="Survey not found.")
        mode = dataset_mode or survey["dataset_mode"]
        responses = db.list_responses(survey["id"], include_hidden=False, dataset_mode=mode)
        try:
            return compute_crosstab(survey, responses, row_q, col_q, suppress_below=suppress_below)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @router.post(
        "/api/admin/surveys/{slug}/snapshots",
        status_code=201,
        tags=["admin"],
        dependencies=[Depends(admin_dep)],
    )
    def api_publish_snapshot(slug: str, payload: PublishSnapshotRequest) -> dict[str, Any]:
        survey = db.get_survey_by_slug(slug)
        if not survey:
            raise HTTPException(status_code=404, detail="Survey not found.")
        mode = payload.dataset_mode or survey["dataset_mode"]
        responses = db.list_responses(survey["id"], include_hidden=False, dataset_mode=mode)
        if payload.exclude_duplicate_signals:
            responses = [r for r in responses if not r.get("duplicate_signal")]

        threshold = (
            payload.small_group_threshold
            if payload.small_group_threshold is not None
            else survey["small_group_threshold"]
        )
        timestamps = sorted(r["submitted_at"] for r in responses)
        collection_start = timestamps[0] if timestamps else None
        collection_end = timestamps[-1] if timestamps else None

        # Public snapshot strictly suppresses small groups and strips ALL private free text
        aggregates = compute_results(
            survey,
            responses,
            include_private_text=False,
            suppress_below=threshold,
        )

        snapshot = db.create_published_snapshot(
            survey_id=survey["id"],
            schema_version=survey["schema_version"],
            dataset_mode=mode,
            total_responses=len(responses),
            collection_start=collection_start,
            collection_end=collection_end,
            collection_continues=payload.collection_continues,
            small_group_threshold=threshold,
            methods_note=payload.methods_note,
            recruitment_note=payload.recruitment_note,
            limitations_note=payload.limitations_note,
            exploratory_note=payload.exploratory_note,
            findings_summary=payload.findings_summary,
            aggregates=aggregates,
        )
        return snapshot

    @router.get("/api/admin/surveys/{slug}/snapshots", tags=["admin"], dependencies=[Depends(admin_dep)])
    def api_list_snapshots(slug: str) -> list[dict[str, Any]]:
        survey = db.get_survey_by_slug(slug)
        if not survey:
            raise HTTPException(status_code=404, detail="Survey not found.")
        return db.list_published_snapshots(survey["id"])

    @router.get("/api/admin/surveys/{slug}/export", tags=["admin"], dependencies=[Depends(admin_dep)])
    def api_admin_export(
        slug: str,
        format: str = Query(default="csv", pattern="^(csv|json)$"),
        dataset_mode: str | None = Query(default=None, pattern="^(pilot|live)$"),
    ) -> Response:
        survey = db.get_survey_by_slug(slug)
        if not survey:
            raise HTTPException(status_code=404, detail="Survey not found.")
        mode = dataset_mode or survey["dataset_mode"]
        responses = db.list_responses(survey["id"], include_hidden=False, dataset_mode=mode)

        if format == "json":
            return JSONResponse(
                content={
                    "survey_slug": survey["slug"],
                    "title": survey["title"],
                    "schema_version": survey["schema_version"],
                    "dataset_mode": mode,
                    "total_responses": len(responses),
                    "responses": responses,
                },
                headers={"Content-Disposition": f'attachment; filename="{survey["slug"]}-{mode}.json"'},
            )

        csv_text = export_csv(survey, responses)
        return PlainTextResponse(
            content=csv_text,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{survey["slug"]}-{mode}.csv"'},
        )

    @router.get("/api/admin/surveys/{slug}/responses", tags=["admin"], dependencies=[Depends(admin_dep)])
    def api_admin_list_responses(
        slug: str,
        dataset_mode: str | None = Query(default=None, pattern="^(pilot|live)$"),
    ) -> dict[str, Any]:
        survey = db.get_survey_by_slug(slug)
        if not survey:
            raise HTTPException(status_code=404, detail="Survey not found.")
        return {
            "slug": survey["slug"],
            "dataset_mode": dataset_mode or "all",
            "responses": db.list_responses(survey["id"], include_hidden=True, dataset_mode=dataset_mode),
        }

    @router.patch(
        "/api/admin/surveys/{slug}/responses/{response_id}",
        tags=["admin"],
        dependencies=[Depends(admin_dep)],
    )
    def api_admin_toggle_response(
        slug: str,
        response_id: int,
        is_hidden: bool = Query(...),
    ) -> dict[str, Any]:
        survey = db.get_survey_by_slug(slug)
        if not survey:
            raise HTTPException(status_code=404, detail="Survey not found.")
        if not db.set_response_hidden(survey["id"], response_id, is_hidden):
            raise HTTPException(status_code=404, detail="Response not found.")
        return {"ok": True, "response_id": response_id, "is_hidden": is_hidden}

    @router.delete(
        "/api/admin/surveys/{slug}/responses/{response_id}",
        tags=["admin"],
        dependencies=[Depends(admin_dep)],
    )
    def api_admin_delete_response(
        slug: str, response_id: int, purge: bool = Query(default=False)
    ) -> dict[str, Any]:
        """Moves a response to the trash (left out of every count, export and snapshot, but kept).
        `?purge=true` permanently deletes one that's already in the trash."""
        survey = db.get_survey_by_slug(slug)
        if not survey:
            raise HTTPException(status_code=404, detail="Survey not found.")
        if purge:
            if not db.purge_response(survey["id"], response_id):
                raise HTTPException(status_code=404, detail="Response not found in the trash. Trash it first.")
            return {"ok": True, "purged_response_id": response_id}
        if not db.trash_response(survey["id"], response_id):
            raise HTTPException(status_code=404, detail="Response not found.")
        return {"ok": True, "trashed_response_id": response_id}

    @router.post(
        "/api/admin/surveys/{slug}/responses/{response_id}/restore",
        tags=["admin"],
        dependencies=[Depends(admin_dep)],
    )
    def api_admin_restore_response(slug: str, response_id: int) -> dict[str, Any]:
        survey = db.get_survey_by_slug(slug)
        if not survey or not db.restore_response(survey["id"], response_id):
            raise HTTPException(status_code=404, detail="Response not found in the trash.")
        return {"ok": True, "restored_response_id": response_id}

    app.include_router(router)
    return app


app = create_app()
