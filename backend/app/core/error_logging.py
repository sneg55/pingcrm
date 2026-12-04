import logging

from app.constants import AppError


class ErrorIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        exc = record.exc_info[1] if record.exc_info else None
        if isinstance(exc, AppError) and not getattr(record, "error_id", None):
            record.error_id = str(exc.error_id)
        return True
