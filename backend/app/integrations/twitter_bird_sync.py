from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.constants import Provider
from app.integrations.twitter_auth import _user_bearer_headers
from app.integrations.twitter_contacts import _build_twitter_id_to_contact_map
from app.integrations.twitter_time import parse_twitter_ts as _parse_twitter_ts
from app.models.contact import Contact
from app.models.user import User

logger = logging.getLogger(__name__)


async def sync_twitter_mentions(
    user: User,
    db: AsyncSession,
    *,
    _id_map: dict[str, Contact] | None = None,
    _headers: dict[str, str] | None = None,
) -> int:
    """Sync Twitter mentions via bird CLI. Returns count of new interactions."""
    from app.models.interaction import Interaction
    from app.integrations.bird import fetch_mentions_bird, is_available as bird_available
    from app.services.bird_session import get_cookies, handle_bird_failure

    if not user.twitter_username:
        return 0

    if not bird_available():
        logger.error(
            "sync_twitter_mentions: bird CLI unavailable for user %s",
            user.id,
            extra={"provider": Provider.TWITTER, "operation": "mentions"},
        )
        from app.models.notification import Notification
        db.add(Notification(
            user_id=user.id,
            notification_type="system",
            title="Twitter mention sync unavailable",
            body="bird CLI is not installed. Mention sync requires bird CLI.",
            link="/settings",
        ))
        await db.flush()
        return 0

    cookies = get_cookies(user)
    if cookies is None:
        # User has not connected bird cookies. Skip silently — settings row
        # already prompts them to connect.
        return 0
    auth_token, ct0 = cookies

    # Read cursor for delta sync
    sync_settings = user.sync_settings or {}
    mention_cursor = sync_settings.get("twitter_mention_cursor")

    mentions, bird_error = await fetch_mentions_bird(
        user.twitter_username, count=50, auth_token=auth_token, ct0=ct0,
    )
    if bird_error:
        await handle_bird_failure(user, db, bird_error, operation="mentions")
        return 0

    if not mentions:
        return 0

    # Apply cursor: only process tweets newer than the last seen ID
    if mention_cursor:
        mentions = [m for m in mentions if m["id"] > mention_cursor]

    if not mentions:
        return 0

    # Build or reuse Twitter user ID -> Contact mapping
    headers = _headers or await _user_bearer_headers(user, db)
    id_to_contact = _id_map if _id_map is not None else await _build_twitter_id_to_contact_map(user, db, headers or {})
    new_count = 0

    # Batch dedup: collect all ref IDs and query once
    all_ref_ids = [f"twitter_mention:{mention.get('id', '')}" for mention in mentions]
    existing_refs: set[str] = set()
    if all_ref_ids:
        dedup_result = await db.execute(
            select(Interaction.raw_reference_id).where(
                Interaction.raw_reference_id.in_(all_ref_ids),
                Interaction.user_id == user.id,
            )
        )
        existing_refs = {row[0] for row in dedup_result.all()}

    for mention in mentions:
        tweet_id = mention.get("id", "")
        author_id = mention.get("author_id", "")
        text = mention.get("text", "")

        if author_id == user.twitter_user_id:
            continue  # Skip self-mentions

        if f"twitter_mention:{tweet_id}" in existing_refs:
            continue

        # Match author to a specific contact by Twitter user ID
        contact = id_to_contact.get(author_id)
        if not contact:
            continue

        interaction = Interaction(
            contact_id=contact.id,
            user_id=user.id,
            platform=Provider.TWITTER,
            direction="inbound",
            content_preview=text[:500] if text else "",
            raw_reference_id=f"twitter_mention:{tweet_id}",
            occurred_at=_parse_twitter_ts(mention.get("created_at")),
        )
        db.add(interaction)
        if contact.last_interaction_at is None or contact.last_interaction_at < interaction.occurred_at:
            contact.last_interaction_at = interaction.occurred_at
        new_count += 1

    # Advance cursor to the newest tweet ID processed
    if mentions:
        newest = max(m["id"] for m in mentions)
        sync_settings = user.sync_settings or {}
        sync_settings["twitter_mention_cursor"] = newest
        user.sync_settings = sync_settings

    await db.flush()
    return new_count



async def sync_twitter_replies(
    user: User,
    db: AsyncSession,
    *,
    _id_map: dict[str, Contact] | None = None,
    _headers: dict[str, str] | None = None,
) -> int:
    """Sync outbound replies to contacts' tweets via bird CLI. Returns count of new interactions."""
    from app.models.interaction import Interaction
    from app.integrations.bird import fetch_user_replies_bird, is_available as bird_available
    from app.services.bird_session import get_cookies, handle_bird_failure

    if not user.twitter_username:
        return 0

    if not bird_available():
        logger.error(
            "sync_twitter_replies: bird CLI unavailable for user %s",
            user.id,
            extra={"provider": Provider.TWITTER, "operation": "replies"},
        )
        from app.models.notification import Notification
        db.add(Notification(
            user_id=user.id,
            notification_type="system",
            title="Twitter reply sync unavailable",
            body="bird CLI is not installed. Reply sync requires bird CLI.",
            link="/settings",
        ))
        await db.flush()
        return 0

    cookies = get_cookies(user)
    if cookies is None:
        return 0
    auth_token, ct0 = cookies

    # Read cursor for delta sync
    sync_settings = user.sync_settings or {}
    reply_cursor = sync_settings.get("twitter_reply_cursor")

    replies, bird_error = await fetch_user_replies_bird(
        user.twitter_username, count=50, auth_token=auth_token, ct0=ct0,
    )
    if bird_error:
        await handle_bird_failure(user, db, bird_error, operation="replies")
        return 0

    if not replies:
        return 0

    # Apply cursor: only process tweets newer than the last seen ID
    if reply_cursor:
        replies = [r for r in replies if r["id"] > reply_cursor]

    if not replies:
        return 0

    # Build or reuse Twitter user ID -> Contact mapping
    headers = _headers or await _user_bearer_headers(user, db)
    id_to_contact = _id_map if _id_map is not None else await _build_twitter_id_to_contact_map(user, db, headers or {})
    new_count = 0

    # Batch dedup: collect all ref IDs and query once
    all_ref_ids = [f"twitter_reply:{reply.get('id', '')}" for reply in replies]
    existing_refs: set[str] = set()
    if all_ref_ids:
        dedup_result = await db.execute(
            select(Interaction.raw_reference_id).where(
                Interaction.raw_reference_id.in_(all_ref_ids),
                Interaction.user_id == user.id,
            )
        )
        existing_refs = {row[0] for row in dedup_result.all()}

    for reply in replies:
        tweet_id = reply.get("id", "")
        reply_to_user_id = reply.get("in_reply_to_user_id", "")
        text = reply.get("text", "")

        # Skip self-replies (threads)
        if reply_to_user_id == user.twitter_user_id:
            continue

        # Match to a known contact
        contact = id_to_contact.get(reply_to_user_id)
        if not contact:
            continue

        if f"twitter_reply:{tweet_id}" in existing_refs:
            continue

        interaction = Interaction(
            contact_id=contact.id,
            user_id=user.id,
            platform=Provider.TWITTER,
            direction="outbound",
            content_preview=text[:500] if text else "",
            raw_reference_id=f"twitter_reply:{tweet_id}",
            occurred_at=_parse_twitter_ts(reply.get("created_at")),
        )
        db.add(interaction)
        if contact.last_interaction_at is None or contact.last_interaction_at < interaction.occurred_at:
            contact.last_interaction_at = interaction.occurred_at
        new_count += 1

    # Advance cursor to the newest tweet ID processed
    if replies:
        newest = max(r["id"] for r in replies)
        sync_settings = user.sync_settings or {}
        sync_settings["twitter_reply_cursor"] = newest
        user.sync_settings = sync_settings

    await db.flush()
    return new_count
