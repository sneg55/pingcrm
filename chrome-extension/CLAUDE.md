# Chrome extension

Manifest V3 extension that syncs LinkedIn profiles and messages to a PingCRM instance. LinkedIn cookies never leave the browser: the extension calls the Voyager API client-side and posts the results to the backend.

## Layout

```
chrome-extension/
├── manifest.json   # Version lives here
├── background/     # Service worker
├── content/        # LinkedIn page scripts
├── popup/          # Pairing and status UI
├── lib/            # Shared helpers
└── test/
```

## Commands

```bash
cd test && node --test "**/*.test.mjs"
```

## Rules

- Bump `version` in `manifest.json` whenever any other extension file changes. The pre-push hook rejects extension changes without a version bump.
