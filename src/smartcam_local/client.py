"""Synchronous SmartCam local REST client."""

from __future__ import annotations

import http.client
import json
import os
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Mapping, Optional, Protocol, Tuple, cast

from smartcam_local.digest import (
    DigestChallenge,
    build_authorization,
    is_stale_digest_challenge,
    parse_www_authenticate,
)
from smartcam_local.errors import (
    SmartCamAuthenticationError,
    SmartCamConnectionError,
    SmartCamHTTPError,
    SmartCamProtocolError,
)
from smartcam_local.models import SmartCamResponse
from smartcam_local.ptz import Direction, preset_payload, ptz_payload, vector_for

DEVICE_INFO_PATH = "/stw-cgi-rest/system/deviceinfo"
NETWORK_PATH = "/stw-cgi-rest/network/interface"
IMAGE_PATH = "/stw-cgi-rest/image/camera"
FLIP_PATH = "/stw-cgi-rest/image/flip"
PTZ_CONTINUOUS_PATH = "/stw-cgi-rest/ptzcontrol/continuous"
PTZ_RELATIVE_PATH = "/stw-cgi-rest/ptzcontrol/relative"
PTZ_PRESET_PATH = "/stw-cgi-rest/ptzcontrol/preset"

ConnectionFactory = Callable[[str, int, float, bool], "_HTTPConnection"]
Sleeper = Callable[[float], None]


class _HTTPResponse(Protocol):
    status: int

    def read(self, amt: Optional[int] = None) -> bytes:
        ...

    def getheader(self, name: str, default: Optional[str] = None) -> Optional[str]:
        ...

    def getheaders(self) -> list[tuple[str, str]]:
        ...


class _HTTPConnection(Protocol):
    def request(
        self,
        method: str,
        url: str,
        body: Optional[bytes] = None,
        headers: Optional[Mapping[str, str]] = None,
    ) -> None:
        ...

    def getresponse(self) -> _HTTPResponse:
        ...

    def close(self) -> None:
        ...


@dataclass
class SmartCamClient:
    """Client for cameras exposing Samsung SmartCam's local REST API."""

    host: str
    password: str
    username: str = "admin"
    port: int = 80
    use_https: bool = False
    timeout: float = 5.0
    channel: int = 0
    user_agent: str = "smartcam-local/0.1"
    connection_factory: Optional[ConnectionFactory] = None
    sleeper: Sleeper = time.sleep
    _challenge: Optional[DigestChallenge] = field(default=None, init=False, repr=False)
    _nonce_count: int = field(default=0, init=False, repr=False)
    _cnonce: str = field(default_factory=lambda: os.urandom(8).hex(), init=False, repr=False)

    def device_info(self) -> Any:
        """Return parsed device information JSON."""

        return self.get_json(DEVICE_INFO_PATH)

    def network_info(self) -> Any:
        """Return parsed network interface JSON."""

        return self.get_json(NETWORK_PATH)

    def image_settings(self) -> Any:
        """Return parsed image/camera settings JSON."""

        return self.get_json(IMAGE_PATH)

    def flip_settings(self) -> Any:
        """Return parsed image flip settings JSON."""

        return self.get_json(FLIP_PATH)

    def continuous_move(
        self,
        *,
        pan: int,
        tilt: int,
        channel: Optional[int] = None,
    ) -> SmartCamResponse:
        """Start or stop continuous PTZ movement."""

        return self.put_json(
            PTZ_CONTINUOUS_PATH,
            ptz_payload(self._channel(channel), pan, tilt),
        )

    def stop(self, *, channel: Optional[int] = None) -> SmartCamResponse:
        """Stop PTZ movement."""

        return self.continuous_move(pan=0, tilt=0, channel=channel)

    def nudge(
        self,
        direction: Direction,
        *,
        duration: float = 0.8,
        channel: Optional[int] = None,
    ) -> Tuple[SmartCamResponse, SmartCamResponse]:
        """Move briefly in one direction, then stop."""

        vector = vector_for(direction)
        move_response = self.continuous_move(
            pan=vector.pan,
            tilt=vector.tilt,
            channel=channel,
        )
        if duration > 0 and (vector.pan or vector.tilt):
            self.sleeper(duration)
        stop_response = self.stop(channel=channel)
        return move_response, stop_response

    def relative_move(
        self,
        *,
        pan: int,
        tilt: int,
        channel: Optional[int] = None,
    ) -> SmartCamResponse:
        """Send a relative PTZ movement request."""

        return self.put_json(
            PTZ_RELATIVE_PATH,
            ptz_payload(self._channel(channel), pan, tilt),
        )

    def goto_preset(
        self,
        preset: int,
        *,
        channel: Optional[int] = None,
    ) -> SmartCamResponse:
        """Recall a camera PTZ preset."""

        if preset < 0:
            raise ValueError("preset must be >= 0")
        return self.put_json(
            PTZ_PRESET_PATH,
            preset_payload(self._channel(channel), preset),
        )

    def get_json(self, path: str) -> Any:
        """GET a JSON route and return the parsed value."""

        response = self.request("GET", path)
        if response.json is None:
            raise SmartCamProtocolError(f"Expected JSON response from GET {path}")
        return response.json

    def put_json(self, path: str, payload: Mapping[str, Any]) -> SmartCamResponse:
        """PUT a JSON route and return the response."""

        return self.request("PUT", path, json_body=payload)

    def request(
        self,
        method: str,
        path: str,
        *,
        json_body: Optional[Mapping[str, Any]] = None,
        expected_statuses: Iterable[int] = range(200, 300),
    ) -> SmartCamResponse:
        """Send an authenticated camera request."""

        expected = set(expected_statuses)
        body = _encode_json(json_body)
        if self._challenge is None:
            self._challenge = self._fetch_challenge(method, path, body, json_body)
            self._nonce_count = 0

        response = self._send_authenticated(method, path, body, json_body)
        if response.status == 401:
            header = response.headers.get("www-authenticate", "")
            if not is_stale_digest_challenge(header):
                raise SmartCamAuthenticationError("Camera rejected the supplied credentials")
            self._challenge = parse_www_authenticate(header)
            self._nonce_count = 0
            response = self._send_authenticated(method, path, body, json_body)

        if response.status == 401:
            raise SmartCamAuthenticationError("Camera rejected the supplied credentials")
        if response.status not in expected:
            raise SmartCamHTTPError(method.upper(), path, response.status, response.body)
        return response

    def _fetch_challenge(
        self,
        method: str,
        path: str,
        body: bytes,
        json_body: Optional[Mapping[str, Any]],
    ) -> DigestChallenge:
        response = self._send(method, path, body, json_body, auth_header=None)
        if response.status != 401:
            if response.ok:
                raise SmartCamProtocolError(
                    "Camera did not request authentication; refusing unauthenticated use"
                )
            raise SmartCamHTTPError(method.upper(), path, response.status, response.body)

        header = response.headers.get("www-authenticate")
        if not header:
            raise SmartCamProtocolError("401 response did not include WWW-Authenticate")
        return parse_www_authenticate(header)

    def _send_authenticated(
        self,
        method: str,
        path: str,
        body: bytes,
        json_body: Optional[Mapping[str, Any]],
    ) -> SmartCamResponse:
        if self._challenge is None:
            raise SmartCamProtocolError("Digest challenge has not been initialized")
        self._nonce_count += 1
        auth_header = build_authorization(
            challenge=self._challenge,
            username=self.username,
            password=self.password,
            method=method,
            uri=path,
            nonce_count=self._nonce_count,
            cnonce=self._cnonce,
        )
        return self._send(method, path, body, json_body, auth_header=auth_header)

    def _send(
        self,
        method: str,
        path: str,
        body: bytes,
        json_body: Optional[Mapping[str, Any]],
        *,
        auth_header: Optional[str],
    ) -> SmartCamResponse:
        headers = {
            "Accept": "application/json",
            "Content-Length": str(len(body)),
            "User-Agent": self.user_agent,
        }
        if json_body is not None:
            headers["Content-Type"] = "application/json"
        if auth_header is not None:
            headers["Authorization"] = auth_header

        connection = self._open_connection()
        try:
            connection.request(method.upper(), path, body=body, headers=headers)
            return _read_response(connection.getresponse())
        except (OSError, http.client.HTTPException) as exc:
            raise SmartCamConnectionError(f"Could not reach camera {self.host}: {exc}") from exc
        finally:
            connection.close()

    def _open_connection(self) -> _HTTPConnection:
        if self.connection_factory is not None:
            return self.connection_factory(self.host, self.port, self.timeout, self.use_https)
        cls = http.client.HTTPSConnection if self.use_https else http.client.HTTPConnection
        return cast(_HTTPConnection, cls(self.host, self.port, timeout=self.timeout))

    def _channel(self, channel: Optional[int]) -> int:
        return self.channel if channel is None else channel


def _encode_json(payload: Optional[Mapping[str, Any]]) -> bytes:
    if payload is None:
        return b""
    return json.dumps(payload, separators=(",", ":")).encode("utf-8")


def _read_response(response: _HTTPResponse) -> SmartCamResponse:
    body = response.read().decode("utf-8", "replace")
    headers = {key.lower(): value for key, value in response.getheaders()}
    parsed_json = _try_json(body)
    return SmartCamResponse(
        status=response.status,
        body=body,
        headers=headers,
        json=parsed_json,
    )


def _try_json(body: str) -> Any:
    stripped = body.strip()
    if not stripped:
        return None
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        return None
