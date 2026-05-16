"""Local client for Samsung SmartCam cameras exposing the stw-cgi-rest API."""

from smartcam_local.client import SmartCamClient
from smartcam_local.errors import (
    SmartCamAuthenticationError,
    SmartCamConnectionError,
    SmartCamError,
    SmartCamHTTPError,
    SmartCamProtocolError,
)
from smartcam_local.models import SmartCamResponse
from smartcam_local.ptz import Direction, PtzVector

__all__ = [
    "Direction",
    "PtzVector",
    "SmartCamAuthenticationError",
    "SmartCamClient",
    "SmartCamConnectionError",
    "SmartCamError",
    "SmartCamHTTPError",
    "SmartCamProtocolError",
    "SmartCamResponse",
]
