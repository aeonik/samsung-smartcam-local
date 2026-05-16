"""PTZ payload helpers."""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal, Mapping

Direction = Literal["stop", "left", "right", "up", "down"]


@dataclass(frozen=True)
class PtzVector:
    """Pan/tilt vector used by the SmartCam PTZ REST routes."""

    pan: int
    tilt: int


DIRECTIONS: Mapping[Direction, PtzVector] = MappingProxyType(
    {
        "stop": PtzVector(0, 0),
        "left": PtzVector(-1, 0),
        "right": PtzVector(1, 0),
        "up": PtzVector(0, 1),
        "down": PtzVector(0, -1),
    }
)


def vector_for(direction: Direction) -> PtzVector:
    """Return the pan/tilt vector for a named direction."""

    return DIRECTIONS[direction]


def ptz_payload(channel: int, pan: int, tilt: int) -> dict[str, int]:
    """Build a PTZ pan/tilt payload."""

    return {"Channel": channel, "Pan": pan, "Tilt": tilt}


def preset_payload(channel: int, preset: int) -> dict[str, int]:
    """Build a PTZ preset payload."""

    return {"Channel": channel, "Preset": preset}
