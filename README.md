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

## Configuration

The application reads environment variables and `.env`. SQLite is the default
database. `OPENROUTER_API_KEY` is optional; when it is blank, the app runs
without hosted AI and reports AI as disabled.

## Test

```powershell
python -m pytest
```

If Ruff is installed:

```powershell
ruff check .
ruff format --check .
```