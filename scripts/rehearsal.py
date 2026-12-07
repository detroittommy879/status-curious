#!/usr/bin/env python3
"""
Capped staging rehearsal of normal participant journeys on an isolated disposable database.

Pre-set rehearsal plan & assumptions (small community launch on r/ADHD_Programmers + dev community):
  - Assumption: Burst traffic of ~60 participants over a short window with up to 6 concurrent users.
  - Duration cap: 30 seconds max
  - Concurrency ceiling: 6 workers
  - Latency budget: p95 POST /responses <= 250 ms
  - Stop conditions: abort if unexpected error rate > 2% OR accepted submissions != saved DB rows.
"""

from __future__ import annotations

import concurrent.futures
import json
import statistics
import sys
import tempfile
import time
import uuid
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import Settings
from app.main import create_app
from app.security import create_form_token, rate_limiter

TOTAL_JOURNEYS = 60
CONCURRENCY_CEILING = 6
LATENCY_BUDGET_P95_MS = 250.0
MAX_ERROR_RATE = 0.02
MAX_DURATION_SECONDS = 30.0


def run_rehearsal() -> int:
    rate_limiter.reset()
    with tempfile.TemporaryDirectory(prefix="surveys-rehearsal-") as td:
        db_path = Path(td) / "staging-rehearsal.db"
        cfg = Settings(
            base_path="/surveys",
            database_path=str(db_path),
            seed_dir=str(ROOT / "surveys"),
            admin_username="admin-surveys",
            admin_api_key="rehearsal-key",
            dedup_hmac_secret="rehearsal-dedup",
            form_token_secret="rehearsal-token",
            proxy_mode="reverse_proxy",
            min_form_fill_seconds=0.0,
            rate_limit_submit_per_min=200,
            rate_limit_submit_per_hour=1000,
            rate_limit_api_per_min=1000,
        )
        app = create_app(cfg)
        client = TestClient(app)

        locales = ["en", "zh-Hans", "hi", "es"]
        sources = ["adhd-programmers", "general-dev"]
        latencies_ms: list[float] = []
        accepted = 0
        unexpected_errors: list[str] = []

        t_start = time.monotonic()

        def participant_journey(idx: int) -> tuple[bool, float, str | None]:
            if time.monotonic() - t_start > MAX_DURATION_SECONDS:
                return False, 0.0, "Duration cap reached"
            ip = f"198.51.100.{(idx % 200) + 1}"
            loc = locales[idx % len(locales)]
            src = sources[idx % len(sources)]
            headers = {"X-Forwarded-For": ip}

            # 1. Load survey front page / schema
            r_get = client.get(f"/surveys/api/surveys/adhd-ai-sentiment?lang={loc}", headers=headers)
            if r_get.status_code != 200:
                return False, 0.0, f"GET survey HTTP {r_get.status_code}"

            tok = create_form_token("adhd-ai-sentiment", cfg, issued_at=int(time.time()) - 10)
            # Mix of realistic branching journeys
            if idx % 5 == 0:
                ans = {"ai_sentiment_overall": 2, "ai_days_30d": "days_0", "ai_ever_used": "no_never"}
            else:
                ans = {
                    "ai_sentiment_overall": (idx % 7) + 1,
                    "ai_days_30d": "days_10_19",
                    "ai_coding_use_cases": ["explain_debug", "generate_code"],
                    "ai_task_effect_30d": "somewhat_easier",
                    "ai_experienced_benefits": ["start_task"],
                    "ai_concerns": ["review_drain"],
                    "coding_role": "swe",
                    "paid_coding": "yes",
                    "enjoy_implementation": "quite_a_bit",
                    "workplace_ai_pressure": "some",
                    "adhd_status": "diagnosed" if idx % 2 == 0 else "no_adhd",
                }
                if ans["adhd_status"] == "diagnosed":
                    ans["adhd_pattern_self_report"] = ["inattentive", "combined", "unsure"][idx % 3]
                    ans["adhd_meds_30d"] = "yes" if idx % 4 == 0 else "no"
                    if ans["adhd_meds_30d"] == "yes":
                        ans["adhd_meds_ai_interest"] = "about_same"

            # 2. Submit response (timed)
            t0 = time.perf_counter()
            r_post = client.post(
                "/surveys/api/surveys/adhd-ai-sentiment/responses",
                json={
                    "answers": ans,
                    "idempotency_key": f"rehearsal-{idx}-{uuid.uuid4().hex}",
                    "schema_version": r_get.json()["schema_version"],
                    "response_locale": loc,
                    "recruitment_source": src,
                    "form_token": tok,
                },
                headers=headers,
            )
            dt_ms = (time.perf_counter() - t0) * 1000.0
            if r_post.status_code != 201:
                return False, dt_ms, f"POST response HTTP {r_post.status_code}: {r_post.text[:120]}"

            # 3. Check public results status page
            r_res = client.get(f"/surveys/api/surveys/adhd-ai-sentiment/results?lang={loc}", headers=headers)
            if r_res.status_code != 200 or r_res.json().get("publication_status") != "unpublished":
                return False, dt_ms, f"GET results unexpected status {r_res.status_code}"

            return True, dt_ms, None

        with concurrent.futures.ThreadPoolExecutor(max_workers=CONCURRENCY_CEILING) as pool:
            futs = [pool.submit(participant_journey, i) for i in range(TOTAL_JOURNEYS)]
            for f in concurrent.futures.as_completed(futs):
                ok, dt_ms, err = f.result()
                if dt_ms > 0:
                    latencies_ms.append(dt_ms)
                if ok:
                    accepted += 1
                else:
                    unexpected_errors.append(err or "unknown error")

        total_dur = time.monotonic() - t_start
        rev = client.get(
            "/surveys/api/admin/surveys/adhd-ai-sentiment/review",
            headers={"X-API-Key": "rehearsal-key", "X-Admin-User": "admin-surveys"},
        ).json()
        saved_rows = rev["aggregates"]["total_responses"]

        latencies_sorted = sorted(latencies_ms)
        p50 = statistics.median(latencies_sorted) if latencies_sorted else 0.0
        p95_idx = max(0, int(len(latencies_sorted) * 0.95) - 1)
        p95 = latencies_sorted[p95_idx] if latencies_sorted else 0.0
        err_rate = len(unexpected_errors) / TOTAL_JOURNEYS

        report = {
            "assumptions": {
                "total_journeys": TOTAL_JOURNEYS,
                "concurrency_ceiling": CONCURRENCY_CEILING,
                "duration_cap_seconds": MAX_DURATION_SECONDS,
                "latency_budget_p95_ms": LATENCY_BUDGET_P95_MS,
                "max_error_rate": MAX_ERROR_RATE,
            },
            "results": {
                "elapsed_seconds": round(total_dur, 2),
                "accepted_submissions": accepted,
                "rows_saved_in_db": saved_rows,
                "unexpected_errors": len(unexpected_errors),
                "p50_submit_ms": round(p50, 2),
                "p95_submit_ms": round(p95, 2),
                "max_submit_ms": round(max(latencies_sorted), 2) if latencies_sorted else 0.0,
            },
        }
        print(json.dumps(report, indent=2))

        if accepted != saved_rows:
            print(f"FAIL: accepted ({accepted}) != saved_rows ({saved_rows})", file=sys.stderr)
            return 1
        if err_rate > MAX_ERROR_RATE:
            print(f"FAIL: error rate {err_rate:.2%} > {MAX_ERROR_RATE:.2%}", file=sys.stderr)
            return 1
        if p95 > LATENCY_BUDGET_P95_MS:
            print(f"FAIL: p95 {p95:.2f}ms > budget {LATENCY_BUDGET_P95_MS}ms", file=sys.stderr)
            return 1
        return 0


if __name__ == "__main__":
    raise SystemExit(run_rehearsal())
