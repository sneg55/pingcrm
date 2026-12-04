from pathlib import Path

STATIC_DIR = Path(__file__).resolve().parent.parent.parent / "static"
AVATARS_DIR = STATIC_DIR / "avatars"
AVATARS_URL_PREFIX = "/static/avatars"


def avatar_file(filename: str) -> Path:
    AVATARS_DIR.mkdir(parents=True, exist_ok=True)
    return AVATARS_DIR / filename


def avatar_url(filename: str) -> str:
    return f"{AVATARS_URL_PREFIX}/{filename}"
