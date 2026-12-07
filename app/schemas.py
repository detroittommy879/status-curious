from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.branching import (
    ConditionSchema,
    evaluate_condition,
    validate_branching_rules,
)

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}[a-z0-9]$")
ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}$")
LOCALE_RE = re.compile(r"^[a-z]{2}(-[A-Za-z0-9]{2,8})*$")
SOURCE_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}$")

QuestionType = Literal["single_choice", "multi_choice", "scale", "short_text", "long_text"]
SurveyStatus = Literal["open", "closed", "draft"]
DatasetMode = Literal["pilot", "live"]
SemanticRole = Literal["substantive", "neutral", "unsure", "not_applicable", "declined", "none"]


class ChoiceOption(BaseModel):
    value: str = Field(..., min_length=1, max_length=64)
    label: str = Field(..., min_length=1, max_length=240)
    description: str | None = Field(default=None, max_length=320)
    exclusive: bool = False
    semantic_role: SemanticRole = "substantive"

    @field_validator("value")
    @classmethod
    def check_value(cls, v: str) -> str:
        v = v.strip()
        if not v or v == "__other__":
            raise ValueError("Option value cannot be empty or '__other__'")
        return v


class QuestionSchema(BaseModel):
    id: str = Field(..., min_length=1, max_length=48)
    type: QuestionType
    title: str = Field(..., min_length=1, max_length=360)
    help_text: str | None = Field(default=None, max_length=600)
    explainer_title: str | None = Field(default=None, max_length=160)
    explainer_body: str | None = Field(default=None, max_length=800)
    required: bool = False
    private: bool = False  # If true, omitted from public snapshots & public exports

    # For single_choice / multi_choice
    options: list[ChoiceOption] = Field(default_factory=list)
    allow_other: bool = False
    other_label: str = Field(default="Something else (please specify)", max_length=120)
    min_select: int | None = Field(default=None, ge=0, le=50)
    max_select: int | None = Field(default=None, ge=1, le=50)

    # For scale
    scale_min: int = Field(default=1, ge=0, le=10)
    scale_max: int = Field(default=7, ge=2, le=10)
    scale_min_label: str | None = Field(default=None, max_length=100)
    scale_mid_label: str | None = Field(default=None, max_length=100)
    scale_max_label: str | None = Field(default=None, max_length=100)
    scale_na_value: str | None = Field(default=None, max_length=48)
    scale_na_label: str | None = Field(default=None, max_length=120)

    # For short_text / long_text
    placeholder: str | None = Field(default=None, max_length=240)
    max_length: int = Field(default=1500, ge=20, le=5000)

    # Optional declarative conditional display (references only earlier questions)
    show_if: ConditionSchema | None = None

    @field_validator("id")
    @classmethod
    def check_id(cls, v: str) -> str:
        if not ID_RE.match(v):
            raise ValueError("Question id must match ^[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}$")
        return v

    @model_validator(mode="after")
    def validate_by_type(self) -> "QuestionSchema":
        if self.type in ("single_choice", "multi_choice"):
            if len(self.options) < 2:
                raise ValueError(f"Question '{self.id}' of type '{self.type}' needs at least 2 options")
            seen = set()
            for opt in self.options:
                if opt.value in seen:
                    raise ValueError(f"Duplicate option value '{opt.value}' in question '{self.id}'")
                seen.add(opt.value)
            if self.min_select is not None and self.max_select is not None and self.min_select > self.max_select:
                raise ValueError(f"min_select cannot exceed max_select in question '{self.id}'")
        elif self.type == "scale":
            if self.scale_min >= self.scale_max:
                raise ValueError(f"scale_min must be less than scale_max in question '{self.id}'")
            if bool(self.scale_na_value) != bool(self.scale_na_label):
                raise ValueError(f"Question '{self.id}' must set both scale_na_value and scale_na_label together")
        return self


class FrontPageConfig(BaseModel):
    subtitle: str = Field(default="", max_length=300)
    intro: str = Field(default="", max_length=2000)
    intended_audience: str = Field(default="", max_length=600)
    time_estimate: str = Field(default="Estimated 2–3 minutes (being timed during pilot)", max_length=160)
    what_is_collected: str = Field(default="", max_length=1000)
    who_can_see: str = Field(default="", max_length=1000)
    privacy_facts: list[str] = Field(default_factory=list, max_length=12)
    start_button_label: str = Field(default="Start survey", max_length=80)


# ── Pre-survey feedback ("question review") mode ─────────────────────────────
# Quick per-question reactions. "good" means "fine as-is" and cannot be combined with the others.
FEEDBACK_TAGS: dict[str, str] = {
    "good": "Good as-is",
    "unclear": "Confusing / unclear wording",
    "improve": "Could be more useful",
    "missing_option": "Answer options don't fit me",
    "too_personal": "Too personal / uncomfortable",
    "pointless": "Pointless / doesn't help the goal",
}


def default_feedback_overall_questions() -> list["QuestionSchema"]:
    """Starter whole-survey review questions; owners can edit or replace them in the dashboard."""
    raw: list[dict[str, Any]] = [
        {
            "id": "fb_answers_goal",
            "type": "single_choice",
            "title": "Thinking about the original question above, do you think these questions will actually help answer it?",
            "options": [
                {"value": "yes_well", "label": "Yes, they cover it well"},
                {"value": "mostly", "label": "Mostly, with a few gaps"},
                {"value": "partly", "label": "Only partly"},
                {"value": "not_really", "label": "Not really"},
                {"value": "unsure", "label": "Not sure", "semantic_role": "unsure"},
            ],
        },
        {
            "id": "fb_length",
            "type": "single_choice",
            "title": "How does the length feel?",
            "options": [
                {"value": "too_short", "label": "Too short. It could ask more"},
                {"value": "about_right", "label": "About right"},
                {"value": "bit_long", "label": "A bit long"},
                {"value": "too_long", "label": "Too long. I'd probably quit partway"},
            ],
        },
        {
            "id": "fb_would_take",
            "type": "single_choice",
            "title": "If this went live, would you take it (or pass it on to someone who fits)?",
            "options": [
                {"value": "yes", "label": "Yes"},
                {"value": "maybe", "label": "Maybe"},
                {"value": "no", "label": "No"},
            ],
        },
        {
            "id": "fb_missing",
            "type": "long_text",
            "title": "What's missing? Is there something important to the original question that the survey doesn't ask?",
            "max_length": 2000,
        },
        {
            "id": "fb_overall",
            "type": "long_text",
            "title": "Anything else? How could this survey be better? Be blunt; this is anonymous.",
            "max_length": 3000,
        },
    ]
    return [QuestionSchema.model_validate(q) for q in raw]


class FeedbackConfig(BaseModel):
    """Owner settings for the anonymous pre-survey review mode at /s/{slug}/feedback."""

    enabled: bool = False
    # The curiosity that started the survey, in the owner's own words.
    origin_story: str = Field(default="", max_length=3000)
    # The one question the finished survey is supposed to help answer.
    research_question: str = Field(default="", max_length=600)
    # Optional extra note to reviewers (what kind of feedback is most useful right now).
    reviewer_note: str = Field(default="", max_length=1500)
    allow_proposals: bool = True
    overall_questions: list[QuestionSchema] = Field(
        default_factory=default_feedback_overall_questions, max_length=12
    )

    @model_validator(mode="after")
    def validate_overall(self) -> "FeedbackConfig":
        ids = [q.id for q in self.overall_questions]
        if len(ids) != len(set(ids)):
            raise ValueError("Feedback overall question IDs must be unique")
        validate_branching_rules(self.overall_questions)
        return self


class ShareConfig(BaseModel):
    """Optional extras shown to participants: a 'share with someone who fits' button, and an
    early-results email sign-up on the thank-you screen."""

    enabled: bool = False
    # Who the survey is trying to reach, shown next to the share button.
    target_group: str = Field(default="", max_length=300)
    # Prefilled text for the native share sheet.
    message: str = Field(default="", max_length=400)
    # Offer "email me when results are ready" after submitting. Emails go to a separate list
    # (results_signups) that has no link to any response.
    results_signup: bool = False


class PlaceSuggestionRequest(BaseModel):
    """'Know a community that would welcome this survey?' from the thank-you screen."""

    text: str = Field(..., min_length=2, max_length=200)
    form_token: str | None = Field(default=None, max_length=512)
    website: str | None = Field(default=None, max_length=200)  # honeypot


class ResultsSignupRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    locale: str | None = Field(default=None, max_length=16)
    form_token: str | None = Field(default=None, max_length=512)
    website: str | None = Field(default=None, max_length=200)  # honeypot

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        v = v.strip().lower()
        if not re.fullmatch(r"[^@\s<>\"',;]+@[^@\s<>\"',;]+\.[a-z0-9-]{2,}", v):
            raise ValueError("That doesn't look like an email address.")
        return v


class QuestionTranslation(BaseModel):
    title: str | None = None
    help_text: str | None = None
    explainer_title: str | None = None
    explainer_body: str | None = None
    options: dict[str, str] = Field(default_factory=dict)
    option_descriptions: dict[str, str] = Field(default_factory=dict)
    other_label: str | None = None
    scale_min_label: str | None = None
    scale_mid_label: str | None = None
    scale_max_label: str | None = None
    scale_na_label: str | None = None
    placeholder: str | None = None


class LocaleTranslation(BaseModel):
    translation_version: str = Field(default="1.0.0", min_length=1, max_length=32)
    native_label: str = Field(..., min_length=1, max_length=64)
    status: Literal["published", "draft"] = "published"
    title: str | None = None
    description: str | None = None
    results_status_message: str | None = None
    front_page: dict[str, Any] = Field(default_factory=dict)
    questions: dict[str, QuestionTranslation] = Field(default_factory=dict)


def check_locale_completeness(
    default_locale: str,
    title: str,
    front_page: FrontPageConfig,
    questions: list[QuestionSchema],
    locale_code: str,
    translation: LocaleTranslation,
) -> list[str]:
    """Return a list of missing translation keys for a non-default locale."""
    if locale_code == default_locale:
        return []
    missing: list[str] = []
    if not (translation.title or "").strip():
        missing.append("title")
    if not (translation.results_status_message or "").strip():
        missing.append("results_status_message")

    fp = translation.front_page or {}
    for key in ("intro", "intended_audience", "time_estimate", "what_is_collected", "who_can_see", "start_button_label"):
        base_val = getattr(front_page, key, "")
        if base_val and not str(fp.get(key, "")).strip():
            missing.append(f"front_page.{key}")
    if front_page.privacy_facts:
        pf = fp.get("privacy_facts")
        if not isinstance(pf, list) or len(pf) < len(front_page.privacy_facts):
            missing.append("front_page.privacy_facts")

    for q in questions:
        qt = translation.questions.get(q.id)
        if qt is None:
            missing.append(f"questions.{q.id}")
            continue
        if not (qt.title or "").strip():
            missing.append(f"questions.{q.id}.title")
        if q.help_text and not (qt.help_text or "").strip():
            missing.append(f"questions.{q.id}.help_text")
        if q.explainer_title and not (qt.explainer_title or "").strip():
            missing.append(f"questions.{q.id}.explainer_title")
        if q.explainer_body and not (qt.explainer_body or "").strip():
            missing.append(f"questions.{q.id}.explainer_body")
        if q.type in ("single_choice", "multi_choice"):
            for opt in q.options:
                if not str(qt.options.get(opt.value, "")).strip():
                    missing.append(f"questions.{q.id}.options.{opt.value}")
            if q.allow_other and not (qt.other_label or "").strip():
                missing.append(f"questions.{q.id}.other_label")
        elif q.type == "scale":
            if q.scale_min_label and not (qt.scale_min_label or "").strip():
                missing.append(f"questions.{q.id}.scale_min_label")
            if q.scale_mid_label and not (qt.scale_mid_label or "").strip():
                missing.append(f"questions.{q.id}.scale_mid_label")
            if q.scale_max_label and not (qt.scale_max_label or "").strip():
                missing.append(f"questions.{q.id}.scale_max_label")
            if q.scale_na_label and not (qt.scale_na_label or "").strip():
                missing.append(f"questions.{q.id}.scale_na_label")

    return missing


class SurveyCreate(BaseModel):
    slug: str = Field(..., min_length=3, max_length=64)
    title: str = Field(..., min_length=2, max_length=200)
    description: str = Field(default="", max_length=2000)
    disclaimer: str = Field(default="", max_length=1200)
    schema_version: str = Field(default="1.0.0", min_length=1, max_length=32)
    dataset_mode: DatasetMode = "pilot"
    status: SurveyStatus = "open"
    default_locale: str = Field(default="en", max_length=16)

    front_page: FrontPageConfig = Field(default_factory=FrontPageConfig)
    results_status_message: str = Field(
        default="Responses are currently being collected. A dated summary will be published here after review.",
        max_length=1000,
    )
    expected_update_date: str | None = Field(default=None, max_length=64)
    min_responses_for_review: int | None = Field(default=None, ge=1, le=100000)
    small_group_threshold: int = Field(default=5, ge=2, le=50)

    # Anti-abuse / agent knobs
    max_per_ip_hash: int = Field(default=0, ge=0, le=50)  # 0 = shared-network safe (quality signal only)
    allow_agent_submissions: bool = True
    default_crosstab_row: str | None = Field(default=None, max_length=48)
    default_crosstab_col: str | None = Field(default=None, max_length=48)

    questions: list[QuestionSchema] = Field(..., min_length=1, max_length=60)
    translations: dict[str, LocaleTranslation] = Field(default_factory=dict)

    feedback: FeedbackConfig = Field(default_factory=FeedbackConfig)
    share: ShareConfig = Field(default_factory=ShareConfig)
    forked_from: str | None = Field(default=None, max_length=64)

    @field_validator("slug")
    @classmethod
    def check_slug(cls, v: str) -> str:
        v = v.strip().lower()
        if not SLUG_RE.match(v):
            raise ValueError("Slug must be 3-64 lowercase letters, digits, or hyphens")
        return v

    @field_validator("default_locale")
    @classmethod
    def check_default_locale(cls, v: str) -> str:
        v = v.strip()
        if not LOCALE_RE.match(v):
            raise ValueError("Invalid locale code")
        return v

    @model_validator(mode="after")
    def validate_survey_integrity(self) -> "SurveyCreate":
        q_ids = [q.id for q in self.questions]
        if len(q_ids) != len(set(q_ids)):
            raise ValueError("Question IDs must be unique within a survey")

        # Validate declarative branching (earlier-only & valid answer IDs)
        validate_branching_rules(self.questions)

        # Validate locale codes & completeness of any published non-default locales
        for loc, tr in self.translations.items():
            if not LOCALE_RE.match(loc):
                raise ValueError(f"Invalid locale key '{loc}'")
            if tr.status == "published" and loc != self.default_locale:
                missing = check_locale_completeness(
                    self.default_locale, self.title, self.front_page, self.questions, loc, tr
                )
                if missing:
                    sample = ", ".join(missing[:6])
                    raise ValueError(
                        f"Locale '{loc}' cannot be published with {len(missing)} missing string(s): {sample}"
                    )
        return self


class SurveyUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    disclaimer: str | None = Field(default=None, max_length=1200)
    schema_version: str | None = Field(default=None, min_length=1, max_length=32)
    dataset_mode: DatasetMode | None = None
    status: SurveyStatus | None = None
    default_locale: str | None = Field(default=None, max_length=16)
    front_page: FrontPageConfig | None = None
    results_status_message: str | None = Field(default=None, max_length=1000)
    expected_update_date: str | None = Field(default=None, max_length=64)
    min_responses_for_review: int | None = Field(default=None, ge=1, le=100000)
    small_group_threshold: int | None = Field(default=None, ge=2, le=50)
    max_per_ip_hash: int | None = Field(default=None, ge=0, le=50)
    allow_agent_submissions: bool | None = None
    default_crosstab_row: str | None = Field(default=None, max_length=48)
    default_crosstab_col: str | None = Field(default=None, max_length=48)
    questions: list[QuestionSchema] | None = Field(default=None, min_length=1, max_length=60)
    translations: dict[str, LocaleTranslation] | None = None
    feedback: FeedbackConfig | None = None
    share: ShareConfig | None = None


def sanitize_recruitment_source(v: str | None) -> str | None:
    if v is None:
        return None
    v = v.strip().lower()
    if not v:
        return None
    if not SOURCE_RE.match(v):
        return "other"
    return v


class LogicCheckRequest(BaseModel):
    """Questions to check before saving (same validation as a survey's question list)."""

    questions: list[QuestionSchema] = Field(..., min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_questions(self) -> "LogicCheckRequest":
        ids = [q.id for q in self.questions]
        if len(ids) != len(set(ids)):
            raise ValueError("Question IDs must be unique within a survey")
        validate_branching_rules(self.questions)
        return self


class ForkRequest(BaseModel):
    new_slug: str = Field(..., min_length=3, max_length=64)
    title: str | None = Field(default=None, min_length=2, max_length=200)

    @field_validator("new_slug")
    @classmethod
    def check_slug(cls, v: str) -> str:
        v = v.strip().lower()
        if not SLUG_RE.match(v):
            raise ValueError("Slug must be 3-64 lowercase letters, digits, or hyphens")
        return v


class QuestionFeedbackItem(BaseModel):
    tags: list[str] = Field(default_factory=list, max_length=len(FEEDBACK_TAGS))
    comment: str | None = Field(default=None, max_length=1500)

    @field_validator("tags")
    @classmethod
    def check_tags(cls, v: list[str]) -> list[str]:
        out: list[str] = []
        for tag in v:
            if tag not in FEEDBACK_TAGS:
                raise ValueError(f"Unknown feedback tag '{tag}'")
            if tag not in out:
                out.append(tag)
        if "good" in out and len(out) > 1:
            raise ValueError("'good' cannot be combined with other feedback tags")
        return out

    @field_validator("comment")
    @classmethod
    def strip_comment(cls, v: str | None) -> str | None:
        v = (v or "").strip()
        return v or None

    def is_empty(self) -> bool:
        return not self.tags and not self.comment


class ProposedQuestion(BaseModel):
    text: str = Field(..., min_length=3, max_length=400)
    why: str | None = Field(default=None, max_length=800)
    answer_options: str | None = Field(default=None, max_length=600)


class FeedbackSubmissionRequest(BaseModel):
    questions: dict[str, QuestionFeedbackItem] = Field(default_factory=dict, max_length=60)
    overall: dict[str, Any] = Field(default_factory=dict)
    proposals: list[ProposedQuestion] = Field(default_factory=list, max_length=8)
    idempotency_key: str = Field(..., min_length=8, max_length=128)
    schema_version: str | None = Field(default=None, max_length=32)
    recruitment_source: str | None = Field(default=None, max_length=48)
    form_token: str | None = Field(default=None, max_length=256)
    website: str | None = Field(default=None, max_length=200)  # Honeypot

    @field_validator("recruitment_source")
    @classmethod
    def sanitize_source(cls, v: str | None) -> str | None:
        return sanitize_recruitment_source(v)


class SubmissionRequest(BaseModel):
    answers: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=128)
    schema_version: str | None = Field(default=None, max_length=32)
    response_locale: str = Field(default="en", max_length=16)
    translation_version: str | None = Field(default=None, max_length=32)
    recruitment_source: str | None = Field(default=None, max_length=48)
    form_token: str | None = Field(default=None, max_length=256)
    website: str | None = Field(default=None, max_length=200)  # Honeypot

    @field_validator("recruitment_source")
    @classmethod
    def sanitize_source(cls, v: str | None) -> str | None:
        return sanitize_recruitment_source(v)


class SubmissionResponse(BaseModel):
    ok: bool = True
    response_id: int
    survey_slug: str
    schema_version: str
    duplicate_retry: bool = False
    results_url: str
    message: str = "Your response has been saved."


class PublishSnapshotRequest(BaseModel):
    dataset_mode: DatasetMode | None = None
    collection_continues: bool = True
    small_group_threshold: int | None = Field(default=None, ge=2, le=50)
    methods_note: str = Field(
        default="Aggregate counts, percentages, and eligible denominators computed programmatically from completed responses.",
        max_length=2000,
    )
    recruitment_note: str = Field(
        default="Opt-in community sample recruited via shared survey links; recruitment source is tracked by link parameter.",
        max_length=2000,
    )
    limitations_note: str = Field(
        default="This is a self-selected, opt-in sample and is not representative of all programmers or all people with ADHD. Small subgroups are suppressed and raw free-text responses are excluded.",
        max_length=2000,
    )
    exploratory_note: str = Field(
        default="Subgroup breakdowns (including ADHD presentation, autism status, and medication comparisons) are exploratory and descriptive only.",
        max_length=2000,
    )
    findings_summary: str | None = Field(default=None, max_length=6000)
    exclude_duplicate_signals: bool = False


def validate_and_normalize_answers(
    questions: list[QuestionSchema], raw_answers: dict[str, Any]
) -> tuple[dict[str, Any], list[str]]:
    """
    Validate incoming answers against the ordered question schema.
    - Respects declarative branching (`show_if`): hidden questions are stripped & never required.
    - Rejects unknown options, wrong types, exclusive-option conflicts, and over-limit strings.
    - Optional skipped answers remain valid.
    """
    normalized: dict[str, Any] = {}
    errors: list[str] = []

    if not isinstance(raw_answers, dict):
        return {}, ["Answers payload must be a JSON object mapping question IDs to values."]

    known_ids = {q.id for q in questions}
    unknown_qids = [k for k in raw_answers.keys() if k not in known_ids]
    if unknown_qids:
        errors.append(f"Unknown question ID(s): {', '.join(unknown_qids[:5])}")

    for q in questions:
        # Evaluate visibility against ALREADY normalized earlier answers
        if not evaluate_condition(q.show_if, normalized):
            continue

        val = raw_answers.get(q.id)

        if q.type == "single_choice":
            option_values = {o.value for o in q.options}
            other_text: str | None = None
            selected: str | None = None

            if val is None or val == "":
                if q.required:
                    errors.append(f"Required question missing: {q.id}")
                continue
            elif isinstance(val, dict):
                raw_sel = val.get("value")
                selected = str(raw_sel).strip() if isinstance(raw_sel, str) else None
                if val.get("other_text") is not None:
                    if not isinstance(val.get("other_text"), str):
                        errors.append(f"Invalid other_text type for '{q.id}'")
                        continue
                    other_text = val["other_text"].strip()
            elif isinstance(val, str):
                selected = val.strip() or None
            else:
                errors.append(f"Invalid value type for single_choice question '{q.id}'")
                continue

            if selected is None:
                if q.required:
                    errors.append(f"Required question missing: {q.id}")
                continue

            if selected == "__other__":
                if not q.allow_other:
                    errors.append(f"Option '__other__' is not allowed for '{q.id}'")
                    continue
                if not other_text:
                    errors.append(f"Please specify 'Other' text for '{q.id}'")
                    continue
                if len(other_text) > 300:
                    errors.append(f"'Other' text exceeds 300 characters for '{q.id}'")
                    continue
                normalized[q.id] = {"value": "__other__", "other_text": other_text}
            elif selected in option_values:
                normalized[q.id] = selected
            else:
                errors.append(f"Unknown option '{selected}' for '{q.id}'")

        elif q.type == "multi_choice":
            option_values = {o.value for o in q.options}
            exclusive_values = {o.value for o in q.options if o.exclusive}
            other_text = None
            selected_list: list[str] = []

            if val is None or val == []:
                if q.required:
                    errors.append(f"Required question missing: {q.id}")
                continue
            elif isinstance(val, dict):
                raw_list = val.get("values")
                if not isinstance(raw_list, list):
                    errors.append(f"Invalid values list for multi_choice question '{q.id}'")
                    continue
                if any(not isinstance(x, str) for x in raw_list):
                    errors.append(f"All selections must be strings for '{q.id}'")
                    continue
                selected_list = [x.strip() for x in raw_list if x.strip()]
                if val.get("other_text") is not None:
                    if not isinstance(val.get("other_text"), str):
                        errors.append(f"Invalid other_text type for '{q.id}'")
                        continue
                    other_text = val["other_text"].strip()
            elif isinstance(val, list):
                if any(not isinstance(x, str) for x in val):
                    errors.append(f"All selections must be strings for '{q.id}'")
                    continue
                selected_list = [x.strip() for x in val if x.strip()]
            else:
                errors.append(f"Invalid value type for multi_choice question '{q.id}'")
                continue

            deduped: list[str] = []
            for item in selected_list:
                if item not in deduped:
                    deduped.append(item)

            if not deduped:
                if q.required:
                    errors.append(f"Required question missing: {q.id}")
                continue

            invalid = [x for x in deduped if x not in option_values and x != "__other__"]
            if invalid:
                errors.append(f"Unknown option(s) {invalid} for '{q.id}'")
                continue

            # Exclusive option conflict check (e.g. "None of these" cannot be paired with others)
            chosen_exclusive = [x for x in deduped if x in exclusive_values]
            if chosen_exclusive and len(deduped) > 1:
                errors.append(f"Exclusive option '{chosen_exclusive[0]}' cannot be combined with other choices in '{q.id}'")
                continue

            if "__other__" in deduped:
                if not q.allow_other:
                    errors.append(f"'__other__' is not enabled for '{q.id}'")
                    continue
                if not other_text:
                    errors.append(f"Please specify 'Other' text for '{q.id}'")
                    continue
                if len(other_text) > 300:
                    errors.append(f"'Other' text exceeds 300 characters for '{q.id}'")
                    continue

            if q.min_select is not None and len(deduped) < q.min_select:
                errors.append(f"Select at least {q.min_select} option(s) for '{q.id}'")
                continue
            if q.max_select is not None and len(deduped) > q.max_select:
                errors.append(f"Select at most {q.max_select} option(s) for '{q.id}'")
                continue

            if "__other__" in deduped:
                normalized[q.id] = {"values": deduped, "other_text": other_text}
            else:
                normalized[q.id] = deduped

        elif q.type == "scale":
            if val is None or val == "":
                if q.required:
                    errors.append(f"Required rating missing: {q.id}")
                continue
            if q.scale_na_value and isinstance(val, str) and val.strip() == q.scale_na_value:
                normalized[q.id] = q.scale_na_value
                continue
            if isinstance(val, bool) or not isinstance(val, int):
                # Allow integer-like string from HTML forms only if pure digits
                if isinstance(val, str) and val.strip().lstrip("-").isdigit():
                    num = int(val.strip())
                else:
                    errors.append(f"Rating must be an integer for '{q.id}'")
                    continue
            else:
                num = val
            if num < q.scale_min or num > q.scale_max:
                errors.append(f"Rating must be between {q.scale_min} and {q.scale_max} for '{q.id}'")
                continue
            normalized[q.id] = num

        elif q.type in ("short_text", "long_text"):
            if val is None:
                if q.required:
                    errors.append(f"Required text missing: {q.id}")
                continue
            if not isinstance(val, str):
                errors.append(f"Text question '{q.id}' must be a string")
                continue
            text = val.strip()
            if not text:
                if q.required:
                    errors.append(f"Required text missing: {q.id}")
                continue
            if len(text) > q.max_length:
                errors.append(f"Text exceeds max length ({q.max_length}) for '{q.id}'")
                continue
            normalized[q.id] = text

    return normalized, errors
