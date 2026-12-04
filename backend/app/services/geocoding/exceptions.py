from app.constants import AppError, ErrorId


class GeocodingError(AppError):
    default_error_id = ErrorId.SYNC_PROVIDER_UNAVAILABLE

    def __init__(self, message: str) -> None:
        super().__init__(self.default_error_id, message, provider="mapbox")


class GeocodingRateLimitError(GeocodingError):
    default_error_id = ErrorId.GEO_RATE_LIMITED


class GeocodingNotFoundError(GeocodingError):
    default_error_id = ErrorId.GEO_NOT_FOUND
