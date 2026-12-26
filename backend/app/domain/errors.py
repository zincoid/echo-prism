"""Domain exception hierarchy classifying retryable vs permanent failures."""


class EchoPrismError(Exception):
    """Base class for all domain and application errors."""

    def __init__(self, message: str, *, code: str = "echoprism_error") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


class PermanentError(EchoPrismError):
    """Non-retryable failure (invalid input, blocked URL, schema mismatch, poison message)."""

    def __init__(self, message: str, *, code: str = "permanent_error") -> None:
        super().__init__(message, code=code)


class ValidationFailedError(PermanentError):
    """User input or dataset schema failed synchronous validation."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="validation_failed")


class ResourceNotFoundError(PermanentError):
    """Requested entity does not exist or belongs to another user."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="not_found")


class AuthenticationError(PermanentError):
    """Missing, invalid, or expired credentials."""

    def __init__(self, message: str = "Authentication required") -> None:
        super().__init__(message, code="unauthenticated")


class AuthorizationError(PermanentError):
    """Authenticated user lacks permission for the requested action."""

    def __init__(self, message: str = "Insufficient permissions") -> None:
        super().__init__(message, code="forbidden")


class RateLimitExceededError(EchoPrismError):
    """Request rejected by per-user or global sliding-window rate limiter."""

    def __init__(self, message: str = "Rate limit exceeded, please retry shortly") -> None:
        super().__init__(message, code="rate_limited")


class TransientError(EchoPrismError):
    """Retryable infrastructure or upstream network/rate-limit failure."""

    def __init__(self, message: str, *, code: str = "transient_error") -> None:
        super().__init__(message, code=code)


class BudgetExceededError(EchoPrismError):
    """Agent reached configured tool-step or critic-round budget cap."""

    def __init__(self, message: str = "Analysis investigation budget reached") -> None:
        super().__init__(message, code="budget_exceeded")
