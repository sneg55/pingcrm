from typing import Any

from app.constants import AppError, ErrorId, Provider

TELEGRAM_SESSION_EXPIRED_MESSAGE = "Telegram session expired. Please reconnect your account."


class TelegramError(AppError, RuntimeError):
    def __init__(self, error_id: ErrorId, message: str, **context: Any) -> None:
        super().__init__(error_id, message, provider=Provider.TELEGRAM, **context)


class TelegramNotConnectedError(TelegramError):
    def __init__(self, **context: Any) -> None:
        super().__init__(
            ErrorId.SYNC_PROVIDER_AUTH, "No Telegram session. Please connect your account first.", **context
        )


class TelegramSessionExpiredError(TelegramError):
    def __init__(self, **context: Any) -> None:
        super().__init__(ErrorId.SYNC_PROVIDER_AUTH, TELEGRAM_SESSION_EXPIRED_MESSAGE, **context)


class TelegramRateLimitError(TelegramError):
    def __init__(self, message: str, retry_after_seconds: int, **context: Any) -> None:
        super().__init__(
            ErrorId.SYNC_RATE_LIMITED, message, retry_after_seconds=retry_after_seconds, **context
        )
        self.retry_after_seconds = retry_after_seconds
