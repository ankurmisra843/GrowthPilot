# GrowthPilot

GrowthPilot is a local-first ecommerce research assistant. The initial release
provides a reliable FastAPI foundation, SQLite persistence, and a Streamlit
dashboard. It does not perform automated outreach or social interactions.

## Requirements

- CPython 3.12.x
- No GPU or local LLM is required
- No API key is required for basic operation

## Setup

Create and activate a virtual environment, then install dependencies:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
```

Copy [.env.example](.env.example) to `.env` and adjust settings if needed.
The default SQLite database is created automatically at `data/growthpilot.db`.

## Run locally

Start the API:

```powershell
python -m uvicorn app.api.main:app --reload
```

In a second terminal, start the dashboard:

```powershell
python -m streamlit run dashboard/app.py
```

The API documentation is available at `http://127.0.0.1:8000/docs`, and the
dashboard is available at `http://localhost:8501`.

## Phase 2 research workflow

The dashboard supports:

- Manual store URL entry and prospect name
- CSV import with selectable URL and name columns
- Optional Brave Search discovery when `SEARCH_PROVIDER=brave` and
  `SEARCH_API_KEY` are configured
- Duplicate detection by canonical domain
- Evidence-backed store profile extraction and retryable failed research

The API endpoints include `POST /research`, `GET /research`,
`POST /research/{id}/run`, `POST /research/import`, and
`POST /research/discover`. The API documentation provides request schemas.

## Phase 3 opportunity enrichment

After a store is researched, GrowthPilot creates a deterministic analytics
opportunity report. It records potential indicators with evidence URLs,
timestamps, confidence, why the indicator might matter, and one of these
classifications:

- `verified_fact`
- `reasonable_observation`
- `ai_hypothesis`
- `unknown`

The report explicitly distinguishes verified facts, reasonable observations,
unknown information, and any AI-generated hypotheses. The default report uses
deterministic rules and creates no AI hypotheses. Optional OpenRouter
configuration does not automatically send store content to a hosted model.

Use `POST /research/{id}/enrich` to rebuild a report from persisted evidence.

## Phase 4 lead qualification

GrowthPilot automatically assigns a transparent rule-based score after
research. The score stores every factor, points awarded, evidence field,
evidence URL, and explanation. The default weights total 100 and are
configurable through `SCORE_*` environment variables.

The dashboard's **Lead scores** tab supports:

- Filtering by researched or insufficient state
- Minimum score filtering
- Ascending or descending score sorting
- Viewing individual score components
- Manual adjustments with a required explanation

The API exposes `POST /research/{id}/adjust-score`. A complete scored record
can be adjusted; insufficiently researched records cannot receive a score.
No LLM can modify a score automatically.

Research is deterministic and does not require OpenRouter. Pages are fetched
only after a user action, public-network URLs are checked before requests and
redirects, and missing facts remain unknown.

## Configuration

The application reads environment variables and `.env`. SQLite is the default
database. `OPENROUTER_API_KEY` is optional; when it is blank, the app runs
without hosted AI and reports AI as disabled.

Search discovery is disabled by default. To enable Brave Search, set
`SEARCH_PROVIDER=brave`, `SEARCH_API_KEY`, and optionally
`SEARCH_BASE_URL`. No paid service is required for manual or CSV research.

## Test

```powershell
python -m pytest
```

If Ruff is installed:

```powershell
ruff check .
ruff format --check .
```