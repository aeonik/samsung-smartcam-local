"""Exceptions raised by samsung-smartcam-local."""

from __future__ import annotations


class SmartCamError(Exception):
    """Base class for all smartcam-local errors."""


class SmartCamConnectionError(SmartCamError):
    """The camera could not be reached or the connection failed."""


class SmartCamProtocolError(SmartCamError):
    """The camera returned an unexpected or malformed protocol response."""


class SmartCamAuthenticationError(SmartCamError):
    """The camera rejected the supplied credentials."""


class SmartCamHTTPError(SmartCamError):
    """A camera request returned an unsuccessful HTTP status."""

    def __init__(self, method: str, path: str, status: int, body: str) -> None:
        self.method = method
        self.path = path
        self.status = status
        self.body = body
        preview = body.strip()[:200] or "<empty body>"
        super().__init__(f"{method} {path} returned HTTP {status}: {preview}")
