class ServiceError(Exception):
    """A business-rule violation whose message is safe to show to the user."""

    status_code = 400
    code = "invalid"

    def __init__(self, message: str, field: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.field = field


class NotFoundError(ServiceError):
    # Also used when a record exists but the user may not see it, so that
    # employees cannot discover other people's task IDs.
    status_code = 404
    code = "not_found"


class ForbiddenError(ServiceError):
    status_code = 403
    code = "forbidden"
