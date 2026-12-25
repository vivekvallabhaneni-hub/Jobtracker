# Job Tracker API (Python)

FastAPI + SQLAlchemy backend (it replaced the earlier Spring Boot backend). Same URLs, JSON, error format, database schema,
login tokens and Gmail token encryption, so the dashboard and the Chrome extension work unchanged and existing
accounts and Gmail connections keep working.

## Run

```powershell
docker compose up -d                       # from the repo root: PostgreSQL + Mailpit
cd backend-py
python -m venv .venv                       # first time only
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m uvicorn app.main:app --port 8080 --reload
```

It reads its settings from environment variables, or `.env` in the repo root or in `backend-py/`;
see `../.env.example`). `DB_URL` may be the JDBC form (`jdbc:postgresql://localhost:5432/jobtracker`).
Migrations in `migrations/` run on startup; on a database the old Java backend (Flyway) set up, the versions it
applied are skipped. API docs: http://localhost:8080/docs (not in production).

## Tests

```powershell
docker exec jobtracker-postgres psql -U jobtracker -d postgres -c "CREATE DATABASE jobtracker_test"   # first time only
.venv\Scripts\python -m pytest -q
```

The tests rebuild the `jobtracker_test` database (never the real one) and fake Google, email sending and web pages.

## Layout

| Path | What |
| --- | --- |
| `app/main.py` | App, security headers, CORS, health/ping, startup (migrations, Gmail scheduler) |
| `app/config.py` | Settings (see `../.env.example`) |
| `app/models.py`, `migrations/` | Tables (the SQL migrations own the schema) |
| `app/errors.py` | Problem-JSON errors with a stable `code` |
| `app/security/` | JWT tokens, rate limiter, audit log, password policy, production guard |
| `app/auth/`, `app/users/`, `app/mail/` | Sign-up / login / Google, account endpoints, emails |
| `app/applications/`, `app/enrichment/`, `app/companies.py` | Applications API, reading job pages |
| `app/gmail/` | Gmail connection, inbox sync, email classifier / matcher, creating applications from emails |
