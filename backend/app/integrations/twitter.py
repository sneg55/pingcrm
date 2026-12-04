"""Twitter / X API v2 integration for PingCRM."""
from __future__ import annotations

import asyncio
import logging
import urllib.parse
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.constants import Provider
from app.core.config import settings
from app.core.static_paths import avatar_file, avatar_url
from app.integrations.twitter_contacts import (
    _build_twitter_id_to_contact_map,
    _cached_resolve_handles,
)
from app.integrations.twitter_auth import (
    _TOKEN_REFRESH_BUFFER_SECONDS,
    _refresh_and_retry,
    _user_bearer_headers,
    build_twitter_oauth2_url,
    exchange_twitter_code,
    generate_pkce_pair,
    refresh_twitter_token,
    store_tokens,
)
from app.integrations.twitter_time import parse_twitter_ts as _parse_twitter_ts
from app.models.contact import Contact
from app.models.user import User
from app.services.contact_resolver import find_or_create_contact_by_twitter_user_id

logger = logging.getLogger(__name__)

_TWITTER_API_BASE = "https://api.twitter.com/2"

ALLOWED_AVATAR_DOMAINS = {"pbs.twimg.com", "abs.twimg.com", "si0.twimg.com"}


async def download_twitter_avatar(
    profile_image_url: str, contact_id: uuid.UUID
) -> str | None:
    """Download a Twitter profile image and save to static/avatars/.

    Twitter returns ``_normal`` (48×48) by default; we swap to ``_200x200``
    for a sharper image.  Returns the local URL path, or ``None`` on failure.
    """
    url = profile_image_url.replace("_normal.", "_200x200.")
    parsed = urllib.parse.urlparse(url)
    if parsed.hostname not in ALLOWED_AVATAR_DOMAINS:
        logger.warning(
            "download_twitter_avatar: rejected URL with disallowed domain %r for contact %s",
            parsed.hostname,
            contact_id,
        )
        return None
    try:
        filename = f"{contact_id}.jpg"
        filepath = avatar_file(filename)
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            filepath.write_bytes(resp.content)
        return avatar_url(filename)
    except Exception:
        logger.debug("Failed to download Twitter avatar for contact %s", contact_id)
    return None


# ---------------------------------------------------------------------------
# Poll contacts
# ---------------------------------------------------------------------------


async def poll_contacts_activity(
    user: User,
    db: AsyncSession,
) -> list[dict[str, Any]]:
    """For each contact with a twitter_handle, fetch profile/bio.

    Detects bio changes by comparing the fetched description with the
    contact's ``twitter_bio`` column.  When a change is detected the column
    is updated and a Notification record is created.

    NOTE: Tweet fetching and LLM classification are NOT done here.
    Tweets are fetched on-demand when composing follow-up suggestions
    (see message_composer._fetch_twitter_context with 12h Redis cache).

    Returns:
        A list of activity dicts, one per contact that has a twitter_handle.
    """
    from app.models.notification import Notification
    from app.integrations.bird import fetch_user_profile_bird
    from app.services.bird_session import get_cookies, handle_bird_failure

    result = await db.execute(
        select(Contact).where(
            Contact.user_id == user.id,
            Contact.twitter_handle.isnot(None),
            Contact.priority_level != "archived",
        )
    )
    contacts: list[Contact] = list(result.scalars().all())

    activity_records: list[dict[str, Any]] = []

    cookies = get_cookies(user)
    if cookies is None:
        return activity_records  # user hasn't connected bird cookies

    auth_token, ct0 = cookies

    _POLL_CONCURRENCY = 5
    semaphore = asyncio.Semaphore(_POLL_CONCURRENCY)

    async def _poll_contact(contact: Contact) -> dict | None:
        handle = (contact.twitter_handle or "").lstrip("@").strip()
        if not handle:
            return None

        async with semaphore:
            profile, bird_error = await fetch_user_profile_bird(
                handle, auth_token=auth_token, ct0=ct0,
            )
        if bird_error:
            await handle_bird_failure(user, db, bird_error, operation="bios")
            return None

        current_bio = profile.get("description", "")

        # Update location from Twitter profile (respects user-edited fields)
        twitter_location = profile.get("location", "")
        if twitter_location:
            from app.services.sync_utils import sync_set_field
            sync_set_field(contact, "location", twitter_location)

        # Download Twitter avatar if the contact doesn't have one yet
        if not contact.avatar_url:
            image_url = profile.get("profileImageUrl") or profile.get("profile_image_url")
            if image_url:
                avatar_path = await download_twitter_avatar(image_url, contact.id)
                if avatar_path:
                    contact.avatar_url = avatar_path
                    await db.flush()

        stored_bio = contact.twitter_bio or ""
        bio_changed = bool(current_bio and current_bio != stored_bio)

        if bio_changed:
            contact.twitter_bio = current_bio
            # Create a notification for the bio change
            display_name = contact.full_name or handle
            notif = Notification(
                user_id=user.id,
                notification_type="bio_change",
                title=f"@{handle} updated their Twitter bio",
                body=f"{display_name} changed their bio to: {current_bio[:200]}",
                link=f"/contacts/{contact.id}",
            )
            db.add(notif)
            from app.models.interaction import Interaction
            db.add(Interaction(
                contact_id=contact.id,
                user_id=user.id,
                platform=Provider.TWITTER,
                direction="event",
                content_preview=f"Bio updated: {current_bio[:500]}",
                raw_reference_id=f"bio_change:twitter:{contact.id}:{datetime.now(UTC).isoformat()}",
                occurred_at=datetime.now(UTC),
            ))
            await db.flush()
        elif current_bio and not contact.twitter_bio:
            # First time we see a bio — store it without notification
            contact.twitter_bio = current_bio
            await db.flush()

        return {
            "contact_id": str(contact.id),
            "twitter_handle": handle,
            "current_bio": current_bio,
            "previous_bio": stored_bio,
            "bio_changed": bio_changed,
        }

    results = await asyncio.gather(*(_poll_contact(c) for c in contacts))
    activity_records = [r for r in results if r is not None]

    return activity_records





from app.integrations.twitter_bird_sync import (  # noqa: E402,F401
    sync_twitter_mentions,
    sync_twitter_replies,
)
from app.integrations.twitter_dms import (  # noqa: E402,F401
    fetch_dm_conversation_with,
    fetch_dm_conversations,
    sync_twitter_contact_dms,
    sync_twitter_dms,
)
