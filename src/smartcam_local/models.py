"""Response models for SmartCam local requests."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Optional


@dataclass(frozen=True)
class SmartCamResponse:
    """Raw camera response with a convenience JSON field when available."""

    status: int
    body: str
    headers: Mapping[str, str]
    json: Optional[Any] = None

    @property
    def ok(self) -> bool:
        """Return True for 2xx responses."""

        return 200 <= self.status < 300
