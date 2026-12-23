"""Errors the domain raises when a business rule is broken.

Domain and service code raise DomainError instead of FastAPI's HTTPException, so the rules know
nothing about the web. main.py has one handler that turns it into the same JSON reply an
HTTPException gives ({"detail": message} with the status), so the page sees no difference."""


class DomainError(Exception):
    """A business rule said no. message is shown to the person; status is the HTTP code to reply with."""

    def __init__(self, message, status=422):
        super().__init__(message)
        self.message = message
        self.status = status


class NotFound(DomainError):
    """The item isn't there, or belongs to another household."""

    def __init__(self, message="That item wasn't found. Reload the page and try again."):
        super().__init__(message, 404)


class Conflict(DomainError):
    """The item is in a state that doesn't allow the change, like a settled trip."""

    def __init__(self, message):
        super().__init__(message, 409)
