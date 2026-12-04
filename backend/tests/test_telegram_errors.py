from unittest.mock import AsyncMock, MagicMock

import pytest

from app.constants import AppError, ErrorId, Provider
from app.integrations.telegram_errors import (
    TELEGRAM_SESSION_EXPIRED_MESSAGE,
    TelegramRateLimitError,
    TelegramSessionExpiredError,
)
from app.integrations.telegram_transport import _ensure_authorized


def test_app_error_str_is_the_user_facing_message_and_id_lives_in_log_extra():
    err = AppError(ErrorId.SYNC_PROVIDER_AUTH, "Session expired", user_id="u1")

    assert str(err) == "Session expired"
    assert err.log_extra == {"error_id": "E_SYNC_002", "user_id": "u1"}


def test_telegram_errors_stay_catchable_as_runtime_error():
    err = TelegramRateLimitError("slow down", 90)

    assert isinstance(err, RuntimeError)
    assert err.retry_after_seconds == 90
    assert err.log_extra == {
        "error_id": ErrorId.SYNC_RATE_LIMITED.value,
        "provider": Provider.TELEGRAM,
        "retry_after_seconds": 90,
    }


@pytest.mark.asyncio
async def test_ensure_authorized_disconnects_and_raises_session_expired():
    client = MagicMock()
    client.is_user_authorized = AsyncMock(return_value=False)
    client.disconnect = AsyncMock()

    with pytest.raises(TelegramSessionExpiredError, match=TELEGRAM_SESSION_EXPIRED_MESSAGE):
        await _ensure_authorized(client)

    client.disconnect.assert_awaited_once()


@pytest.mark.asyncio
async def test_ensure_authorized_passes_an_authorized_client_through():
    client = MagicMock()
    client.is_user_authorized = AsyncMock(return_value=True)
    client.disconnect = AsyncMock()

    await _ensure_authorized(client)

    client.disconnect.assert_not_awaited()
