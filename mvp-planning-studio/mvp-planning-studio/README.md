# MVP Planning Studio

FastAPI application that turns a rough product idea into a first-release delivery plan with scoped features, entities, endpoints, risks, metrics and saved history.

## What this repository demonstrates
This repository is a compact full-stack planning tool with a deterministic rule-based core, typed API contracts and an optional OpenAI-compatible provider path. It focuses on a small but credible product flow: turn a rough idea into a structured first-release plan, persist the result and keep provider fallback behavior visible.

![UI preview](docs/ui-preview.png)

## Core capabilities
- Generate a structured delivery plan from a raw product idea.
- Infer product shape from workflow signals such as triage, approvals, marketplace operations, analytics or scheduling.
- Persist generation history in SQLite.
- Export the latest plan, or a recent set of plans, as Markdown.
- Use an optional OpenAI-compatible provider when environment variables are configured.
- Fall back to the deterministic planner with an explicit warning when the provider response fails.

## Architecture at a glance
- **Backend:** FastAPI app with typed request and response models.
- **Planner layer:** Deterministic rule-based engine plus provider-backed extension point.
- **Validation:** Pydantic models enforce the plan contract before data is stored or returned.
- **Persistence:** SQLite history store.
- **Frontend:** Minimal Jinja template with dependency-light JavaScript and explicit error states.
- **Testing:** Generator, route flow, provider fallback and export behavior.

## Stack
- Python 3.11+
- FastAPI
- Pydantic v2
- Jinja2
- SQLite
- Vanilla JavaScript

## Project structure
```text
app/
  database.py      SQLite helpers and history persistence
  main.py          App factory and route layer
  schemas.py       Typed request/response and plan schemas
  settings.py      Environment-backed configuration
  services/
    generator.py   Deterministic and provider-backed planning logic
  static/
    app.js         Frontend behavior
    styles.css     Styling
  templates/
    index.html     Page template
tests/
  test_generator.py
```

## Run locally
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
# optional: cp .env.example .env
uvicorn app.main:app --reload --port 8000
```

Open `http://localhost:8000`.

The app reads `.env` automatically when the file exists.

## Quality checks
```bash
make lint
make test
```

## API
- `GET /api/health`
- `POST /api/generate`
- `GET /api/history`
- `GET /api/export.md`

### Example payload
```json
{
  "idea": "Internal workspace for triaging launch blockers across support, product and engineering"
}
```

### Example response shape
```json
{
  "id": 1,
  "idea": "Internal workspace for triaging launch blockers across support, product and engineering",
  "meta": {
    "engine": "deterministic",
    "provider_attempted": false,
    "fallback_reason": null,
    "fallback_message": null
  },
  "result": {
    "summary": "...",
    "product_type": "internal-ops",
    "personas": ["..."],
    "scope_now": ["..."],
    "scope_later": ["..."],
    "entities": [{"name": "Blocker", "fields": ["title", "severity"]}],
    "endpoints": [{"method": "POST", "path": "/api/blockers", "description": "..."}],
    "success_metrics": ["..."],
    "risks": ["..."],
    "release_plan": ["..."]
  }
}
```

## Environment variables
```bash
APP_TITLE=MVP Planning Studio
APP_SLUG=mvp-planning-studio
PORT=8000
APP_DATA_DIR=./data
# Optional. If omitted, the database path is derived from APP_DATA_DIR and APP_SLUG.
APP_DB_PATH=./data/mvp_planning_studio.db
PROVIDER_TIMEOUT_SECONDS=20
OPENAI_API_KEY=
OPENAI_MODEL=gpt-4.1-mini
OPENAI_BASE_URL=https://api.openai.com/v1
```

When `OPENAI_API_KEY` is absent, the app uses the deterministic planner only.
When a provider request fails or returns invalid data, the API returns a deterministic fallback result together with explicit fallback metadata.

## Engineering notes
- The app uses FastAPI lifespan instead of startup event hooks.
- Stored user content is rendered safely on the client side.
- SQLite keeps the repo practical to run while still demonstrating real persistence.
- The deterministic planner is intentionally inspectable rather than pretending to be a hidden model.

## Tradeoffs
- The planner is rule-based, not domain-complete. It is designed to produce structured first-release plans, not production-grade product strategy.
- The provider integration stays lightweight on purpose. This keeps the failure modes visible and the repository easy to review.
- The frontend stays simple so the code review surface remains focused on backend flow, data contracts and output quality.
