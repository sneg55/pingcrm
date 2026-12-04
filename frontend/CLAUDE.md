# Frontend

Next.js app router. Run every command below from `frontend/`.

## Layout

```
frontend/src/
├── app/          # Routes; route-only parts live beside the page in _components/ and _hooks/
├── components/   # Components shared across routes
├── hooks/        # Shared React hooks
├── lib/          # API client, error helpers, generated API types
└── test/         # Vitest setup
```

## Commands

```bash
npm install
npm run dev
npm test
npm run lint
npm run generate:api
bash scripts/check-as-any.sh
```

`npm run generate:api` rewrites `src/lib/api-types.d.ts` from `../backend/openapi.json`. Regenerate the schema in the backend first (see `backend/CLAUDE.md`). Never edit `api-types.d.ts` by hand.

## Rules

- The `as any` count must not increase; `scripts/check-as-any.sh` compares against its baseline.
- Put a component used by one route in that route's `_components/`; move it to `src/components/` only when a second route needs it.
