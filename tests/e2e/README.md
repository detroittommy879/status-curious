# Browser check (optional)

`browser_paths.js` opens the real survey page in a headless browser and checks that it shows
exactly the questions the branching rules say it should. It never submits anything, so it's
safe against a live survey.

1. **Proven paths:** for each question, it enters the example answers from the logic check
   (`GET /api/admin/surveys/<slug>/logic-check`). The server has already accepted those answers.
   It then compares every question card's shown/hidden state with what the server computed.
2. **Random clicking:** it makes many random click sequences, including changing and clearing
   earlier answers. After every click, what's on screen must match the rules applied to the
   answers on screen, and hidden questions must hold no answers.

```bash
cd tests/e2e
npm install && npx playwright install chromium
SURVEYS_URL=http://127.0.0.1:3777/surveys ADMIN_API_KEY=... node browser_paths.js <slug> [random-runs]
```

Set `CHROMIUM_PATH` to use a Chromium you already have.
