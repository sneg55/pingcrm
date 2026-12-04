# Backend

FastAPI app, Celery worker and MCP server. Run every command below from `backend/`.

## Layout

Organized by feature: each package under `app/` holds that feature's routes (`api.py`), external client, logic and Celery tasks (`tasks.py`). The architecture doc (`docs/docs/architecture.md`) lists every feature package.

```
backend/
├── app/
│   ├── main.py         # FastAPI app; `fastapi_app` is the ASGI app, `app` wraps it
│   ├── <feature>/      # contacts, followups, telegram, twitter, google, organizations, ...
│   ├── contacts/routes/  # Contact sub-routers mounted under /api/v1/contacts
│   ├── tasks/          # Celery registry (registry.py) and shared task helpers
│   ├── models/         # SQLAlchemy models (`__init__.py` imports every model)
│   ├── schemas/        # Pydantic schemas shared across features
│   ├── constants/      # Provider enum, ErrorId registry
│   └── core/           # Config, auth, deps, Celery app, static paths
├── mcp_server/         # MCP server (6 read-only tools)
├── worker.py           # Celery entry point
├── alembic/            # DB migrations
├── scripts/            # CI guards and one-off maintenance scripts
└── tests/
```

New code goes in the feature it belongs to. Create a new feature package rather than a generic `services/` or `utils/` module.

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
- **Register new Celery tasks in `app/tasks/registry.py`.** Celery loads tasks via `include=["app.tasks.registry"]` in `app/core/celery_app.py`. A task defined in a feature's `tasks.py` only gets registered when re-exported from `registry.py` (both the import and the `__all__` list). Skipping this causes `.delay()` to silently enqueue to a task name no worker consumes. Give every task an explicit `name="app.services.tasks.<function>"`: that prefix is the stable wire name the beat schedule and queued messages use, not a module path.
- **Update the route-inventory snapshot when adding contact routes.** `tests/test_route_inventory.py` keeps two lists (`expected` and `must_be_before_param`) that mirror `/api/v1/contacts/*` paths. Adding any sub-router under `app/contacts/routes/` requires appending to both.
- **Avoid circular imports via `app/models/__init__.py`.** That file eagerly imports every model. A listener in `app/models/` (e.g., `listeners.py`) that imports from a feature package risks a partial-init cycle whenever the service transitively imports a model. Lazy-import the service inside the handler body, not at module top level.
- **Twitter polling strategy:** cron only polls bios via bird CLI; tweet fetching + LLM classification is on-demand for suggestion generation (not daily).
- **Every endpoint declares `response_model`.** `scripts/check_response_models.py` enforces it.
