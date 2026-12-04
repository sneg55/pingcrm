---
paths:
  - "backend/**/*.py"
  - "frontend/src/**/*.ts"
  - "frontend/src/**/*.tsx"
  - "chrome-extension/**/*.js"
  - "whatsapp-sidecar/**/*.js"
---

# Exception handling policy

Every exception handler does two things: it logs with context, and it either re-raises or returns a sentinel the caller checks. A handler that does neither is a silent error.

## Banned patterns

- Bare `except:` and `except: pass`
- `except Exception:` whose body does not log or re-raise
- Empty `catch {}` and `.catch(() => {})`
- A `catch` whose only statement is `console.log`

When you edit a file, fix every one of these in that file, not only the lines you touched.

## Logging

- Python: `logger = logging.getLogger(__name__)` at module level. Use `logger.exception(...)` inside `except` blocks that are not expected, so the traceback is kept. Use `logger.warning(...)` for expected, recoverable failures (rate limits, a provider returning 404).
- Every log call names the operation and the entity it was working on: `"enrich_contact: Apollo failed for contact %s"`, not `"error"`.
- Put structured fields in `extra=`: `provider` (a `Provider` member), `contact_id`, `user_id`, and `error_id` when the failure has one.
- Frontend: `console.error("<operation> failed", err)` is the minimum, and the UI must surface the failure (toast, error state) unless the operation is a background refresh.

## Typed exceptions

- Each integration raises its own exception type rather than `Exception` or a bare `RuntimeError`: `ApolloError` in `app/contacts/apollo.py`, `TelegramError` and its subclasses in `app/telegram/errors.py`, `GeocodingError` and its subclasses in `app/geocoding/exceptions.py`. Catch the narrowest type that the caller can actually handle.
- Provider-specific types subclass `AppError` from `app/constants/error_ids.py` and pass an `ErrorId`. A filter installed by `setup_logging` adds `error_id` to the JSON log record of any `logger.exception` or `exc_info=True` call made while handling one; pass `extra=exc.log_extra` to attach the rest of its context. `str(exc)` is the message alone. Add a new `ErrorId` member when a failure cause has none. Never reuse or renumber an ID.
- Handlers that translate a typed exception into an HTTP response log it first, then raise `HTTPException(...) from exc`.

## Re-raise or sentinel

- Re-raise when the caller can do something different with the failure (retry, mark the sync as failed, return a 4xx), or when the failure means the data is wrong.
- Return a sentinel (`None`, `[]`, `False`) only when the caller treats "nothing" as a normal outcome, such as an optional enrichment or an avatar download. Document the sentinel in the function's return type (`-> str | None`).
- Celery tasks that retry use `raise self.retry(exc=exc, countdown=...) from exc` after logging.

## Intentional silence

Mark a genuinely intentional swallow with `# silent-ok: <reason>` or `// silent-ok: <reason>` on the line, for example a filter that ignores an unparseable optional date. The reason is required.

## Checks

`.github/scripts/check-exception-handling.sh` flags `except Exception` blocks whose next line does not log or re-raise. It runs in the deploy workflow as an advisory check.
