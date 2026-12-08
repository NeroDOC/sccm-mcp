"""Typed error hierarchy. Messages are user-facing: actionable, no secrets, no stack traces."""

from __future__ import annotations

import re


class SccmMcpError(Exception):
    """Base class. ``str(exc)`` is safe to show to the MCP client."""


class ConfigError(SccmMcpError):
    """Invalid or inconsistent server configuration."""


class ValidationFailure(SccmMcpError):
    """A tool argument failed strict validation."""


# --- AdminService / transport errors -------------------------------------------------


class AdminServiceError(SccmMcpError):
    """Base class for errors talking to the AdminService."""


class AuthenticationError(AdminServiceError):
    """HTTP 401."""


class PermissionDeniedError(AdminServiceError):
    """HTTP 403."""


class NotFoundError(AdminServiceError):
    """HTTP 404 or an empty lookup result."""


class BadRequestError(AdminServiceError):
    """HTTP 400/405/409/... - the server rejected the request."""


class ServerSideError(AdminServiceError):
    """HTTP 5xx / 429 after retries."""


class RequestTimeoutError(AdminServiceError):
    """The request timed out."""


class TlsError(AdminServiceError):
    """TLS verification or handshake failure."""


class ConnectionFailure(AdminServiceError):
    """DNS / TCP / unexpected transport failure."""


# --- Safety errors -------------------------------------------------------------------


class SafetyError(SccmMcpError):
    """Base class for refusals made by the safety layer."""


class TierDisabledError(SafetyError):
    """The capability tier needed for this operation is not enabled."""


class ReadOnlyViolation(SafetyError):
    """A non-GET request was attempted through the read-only client."""


class ConfirmationRequired(SafetyError):
    """Apply was called without ``confirm=true`` and a confirmation token."""


class InvalidTokenError(SafetyError):
    """Confirmation token is unknown, tampered with, reused or bound to a different plan."""


class ExpiredTokenError(InvalidTokenError):
    """Confirmation token has expired."""


class ProtectedTargetError(SafetyError):
    """Target is a built-in/protected object or outside the allow-list."""


class BlastRadiusError(SafetyError):
    """Operation would touch more objects than allowed."""


class RateLimitError(SafetyError):
    """Too many write operations in the recent window."""


_STATUS_MESSAGES: dict[int, tuple[type[AdminServiceError], str]] = {
    401: (
        AuthenticationError,
        "AdminService rejected the credentials (HTTP 401). Check that a valid Kerberos ticket "
        "or SCCM_MCP_USERNAME/SCCM_MCP_PASSWORD is available and the account is an "
        "administrative user in ConfigMgr.",
    ),
    403: (
        PermissionDeniedError,
        "The account is authenticated but not permitted to do this (HTTP 403). Check the "
        "ConfigMgr security role, security scope and collection scope of the service account.",
    ),
    404: (
        NotFoundError,
        "The AdminService resource was not found (HTTP 404). The object may not exist, the "
        "class/entity name may be wrong (names are case-sensitive), or the site version may "
        "not support it.",
    ),
}


def error_for_status(status: int, detail: str | None = None) -> AdminServiceError:
    """Map an HTTP status to a typed error with an actionable message."""
    if status in _STATUS_MESSAGES:
        cls, msg = _STATUS_MESSAGES[status]
        return cls(msg)
    suffix = f" Server said: {detail}" if detail else ""
    if status == 500 and detail and re.search(r"\bdoes not have\b.*\brights\b", detail):
        # WMI reports missing ConfigMgr permissions as HTTP 500, which would read as transient.
        return PermissionDeniedError(
            f"The account lacks a ConfigMgr permission for this operation.{suffix}"
        )
    if status == 429 or status >= 500:
        return ServerSideError(f"AdminService returned HTTP {status}; try again later.{suffix}")
    return BadRequestError(f"AdminService rejected the request (HTTP {status}).{suffix}")
