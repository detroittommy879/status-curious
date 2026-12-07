#!/usr/bin/env bash
# Single repeatable local & CI verification command for Status: Curious.
# Uses a disposable database and synthetic data; never touches ./data/surveys.db.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

run_in_python() {
  if command -v pytest >/dev/null 2>&1 && python3 -c "import fastapi, httpx" >/dev/null 2>&1; then
    echo "==> [1/5] Validating survey JSON schemas, branching & locale completeness"
    python3 -c "
import json, pathlib
from app.schemas import SurveyCreate
for p in sorted(pathlib.Path('surveys').glob('*.json')):
    s = SurveyCreate.model_validate(json.loads(p.read_text(encoding='utf-8')))
    print(f'  OK: {p.name} -> {s.slug} v{s.schema_version} ({len(s.questions)} questions, locales={list(s.translations.keys())})')
"
    echo "==> [2/5] Logic check: every question reachable, no optional question silently blocking a later one"
    python3 -m app.logic_check surveys/*.json
    echo "==> [3/5] Running full pytest verification suite (disposable DBs)"
    python3 -m pytest -v tests
    echo "==> [4/5] Running capped staging rehearsal (60 journeys, concurrency=6, p95<=250ms)"
    python3 scripts/rehearsal.py
    echo "==> [5/5] Verifying synthetic report generator & persona denominators"
    python3 scripts/generate_synthetic_report.py
  else
    echo "==> Running inside ephemeral Docker container (surveys-surveys image)"
    docker compose build surveys >/dev/null
    # The image has no Node.js; borrow the host's (if it's a standalone binary) so the
    # browser-vs-server branching parity test can run. Without it that test is skipped.
    NODE_MOUNT=()
    if command -v node >/dev/null 2>&1; then
      NODE_MOUNT=(-v "$(readlink -f "$(command -v node)"):/usr/local/bin/node:ro")
    fi
    docker run --rm --user 0 "${NODE_MOUNT[@]}" \
      -v "$ROOT_DIR/tests:/app/tests:ro" \
      -v "$ROOT_DIR/scripts:/app/scripts:ro" \
      -v "$ROOT_DIR/docs:/app/docs" \
      -v "$ROOT_DIR/requirements-dev.txt:/tmp/requirements-dev.txt:ro" \
      surveys-surveys sh -c "
        set -euo pipefail
        pip install -q --no-cache-dir -r /tmp/requirements-dev.txt
        echo '==> [1/5] Validating survey JSON schemas, branching & locale completeness'
        python -c \"
import json, pathlib
from app.schemas import SurveyCreate
for p in sorted(pathlib.Path('/app/surveys').glob('*.json')):
    s = SurveyCreate.model_validate(json.loads(p.read_text(encoding='utf-8')))
    print(f'  OK: {p.name} -> {s.slug} v{s.schema_version} ({len(s.questions)} questions, locales={list(s.translations.keys())})')
\"
        echo '==> [2/5] Logic check: every question reachable, no optional question silently blocking a later one'
        cd /app && python -m app.logic_check surveys/*.json
        echo '==> [3/5] Running full pytest verification suite (disposable DBs)'
        python -m pytest -v /app/tests
        echo '==> [4/5] Running capped staging rehearsal (60 journeys, concurrency=6, p95<=250ms)'
        python /app/scripts/rehearsal.py
        echo '==> [5/5] Verifying synthetic report generator & persona denominators'
        python /app/scripts/generate_synthetic_report.py
      "
  fi
}

run_in_python
echo "==> ALL LAUNCH VERIFICATION CHECKS PASSED!"
