import logging

from app.constants import AppError, ErrorId
from app.core.error_logging import ErrorIdFilter


def _record_for(exc: BaseException | None, **extra) -> logging.LogRecord:
    exc_info = (type(exc), exc, None) if exc else None
    record = logging.LogRecord("t", logging.ERROR, __file__, 1, "failed", None, exc_info)
    for key, value in extra.items():
        setattr(record, key, value)
    return record


def test_filter_adds_error_id_from_the_exception_being_logged():
    record = _record_for(AppError(ErrorId.SYNC_PROVIDER_AUTH, "expired"))

    assert ErrorIdFilter().filter(record) is True
    assert record.error_id == "E_SYNC_002"


def test_filter_keeps_an_error_id_passed_explicitly():
    record = _record_for(AppError(ErrorId.SYNC_PROVIDER_AUTH, "expired"), error_id="E_DB_001")

    ErrorIdFilter().filter(record)

    assert record.error_id == "E_DB_001"


def test_filter_leaves_records_without_an_app_error_untouched():
    plain = _record_for(ValueError("boom"))
    no_exc = _record_for(None)

    ErrorIdFilter().filter(plain)
    ErrorIdFilter().filter(no_exc)

    assert not hasattr(plain, "error_id")
    assert not hasattr(no_exc, "error_id")
