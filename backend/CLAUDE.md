# Backend

FastAPI app, Celery worker and MCP server. Run every command below from `backend/`.

## Layout

```
backend/
├── app/
│   ├── main.py         # FastAPI app; `fastapi_app` is the ASGI app, `app` wraps it
│   ├── models/         # SQLAlchemy models (`__init__.py` imports every model)
│   ├── schemas/        # Pydantic schemas
│   ├── api/            # Route handlers; contact sub-routers in api/contacts_routes/
│   ├── services/       # Business logic; Celery task bodies in services/task_jobs/
│   ├── integrations/   # Gmail, Telegram, Twitter, LinkedIn, WhatsApp, Apollo clients
│   ├── constants/      # Provider enum, ErrorId registry
│   └── core/           # Config, auth, deps, Celery app
├── mcp_server/         # MCP server (6 read-only tools)
├── worker.py           # Celery entry point
├── alembic/            # DB migrations
├── scripts/            # CI guards and one-off maintenance scripts
└── tests/
```

## Commands

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload

alembic upgrade head
alembic revision --autogenerate -m "description"

celery -A worker.celery_app worker --beat --loglevel=info
celery -A worker.celery_app beat --loglevel=info
celery -A worker.celery_app worker --loglevel=info

PYTHONPATH=. python3 scripts/check_response_models.py
PYTHONPATH=. python3 scripts/check_import_boundaries.py

pip install -r requirements-test.txt
createdb pingcrm_test
pytest
```

The combined `worker --beat` form is for development; production runs beat and worker as separate processes.

Tests need a live PostgreSQL (`TEST_DATABASE_URL`) and a live Redis (`REDIS_URL`). Many tests use the real Redis, not fakeredis.

The pre-push hook (`.githooks/pre-push`, enabled with `git config core.hooksPath .githooks`) runs `backend/.venv`'s pytest, so a new test dependency in `requirements-test.txt` must also be installed into that venv:

```bash
source .venv/bin/activate && pip install -r requirements-test.txt
```

After adding or changing an endpoint, regenerate the OpenAPI schema, then the frontend types (`npm run generate:api` in `frontend/`):

```bash
PYTHONPATH=. python3 -c "
import json; from app.main import fastapi_app as app; from fastapi.openapi.utils import get_openapi
schema = get_openapi(title=app.title, version=app.version, routes=app.routes)
with open('openapi.json', 'w') as f: json.dump(schema, f, indent=2)
"
```

## Logs

Structured JSON with rotating files: `logs/pingcrm.log` locally (10MB, 5 backups), `docker compose logs backend --tail=200` and `docker compose logs worker --tail=200` in Docker. Levels come from `LOG_LEVEL`, `LOG_LEVEL_SQL` and `LOG_LEVEL_CELERY`.

## Rules

- **Settings come from `app.core.config.settings`.** Only `app/core/` reads `os.environ`; everywhere else, add a field to `Settings`. Static file locations come from `app/core/static_paths.py`.
- **Use `Provider` and `ErrorId` from `app.constants`** instead of bare provider strings and ad hoc error messages.
- **Register new Celery tasks in `app/services/tasks.py`.** Celery discovers tasks via `include=["app.services.tasks"]` in `app/core/celery_app.py`. Tasks defined in `app/services/task_jobs/<module>.py` only get registered when re-exported from `tasks.py` (both the import and the `__all__` list). Skipping this causes `.delay()` to silently enqueue to a task name no worker consumes.
- **Update the route-inventory snapshot when adding contact routes.** `tests/test_route_inventory.py` keeps two lists (`expected` and `must_be_before_param`) that mirror `/api/v1/contacts/*` paths. Adding any sub-router under `contacts_routes/` requires appending to both.
- **Avoid circular imports via `app/models/__init__.py`.** That file eagerly imports every model. A listener in `app/models/` (e.g., `listeners.py`) that imports from `app/services/` risks a partial-init cycle whenever the service transitively imports a model. Lazy-import the service inside the handler body, not at module top level.
- **Twitter polling strategy:** cron only polls bios via bird CLI; tweet fetching + LLM classification is on-demand for suggestion generation (not daily).
- **Every endpoint declares `response_model`.** `scripts/check_response_models.py` enforces it.
