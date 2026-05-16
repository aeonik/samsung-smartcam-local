from __future__ import annotations

import json
import unittest
from dataclasses import dataclass
from typing import Mapping, Optional

from smartcam_local.client import SmartCamClient


@dataclass
class QueuedResponse:
    status: int
    body: str = ""
    headers: Optional[Mapping[str, str]] = None

    def read(self, amt: Optional[int] = None) -> bytes:
        del amt
        return self.body.encode("utf-8")

    def getheader(self, name: str, default: Optional[str] = None) -> Optional[str]:
        return dict(self.getheaders()).get(name.lower(), default)

    def getheaders(self) -> list[tuple[str, str]]:
        return [(key.lower(), value) for key, value in (self.headers or {}).items()]


class FakeConnection:
    def __init__(self, recorder: "ConnectionRecorder") -> None:
        self.recorder = recorder

    def request(
        self,
        method: str,
        url: str,
        body: Optional[bytes] = None,
        headers: Optional[Mapping[str, str]] = None,
    ) -> None:
        self.recorder.requests.append(
            {
                "method": method,
                "url": url,
                "body": body or b"",
                "headers": dict(headers or {}),
            }
        )

    def getresponse(self) -> QueuedResponse:
        return self.recorder.responses.pop(0)

    def close(self) -> None:
        self.recorder.closed += 1


class ConnectionRecorder:
    def __init__(self, responses: list[QueuedResponse]) -> None:
        self.responses = responses
        self.requests: list[dict[str, object]] = []
        self.closed = 0

    def factory(
        self,
        host: str,
        port: int,
        timeout: float,
        use_https: bool,
    ) -> FakeConnection:
        self.requests.append(
            {
                "connect_host": host,
                "connect_port": port,
                "connect_timeout": timeout,
                "connect_https": use_https,
            }
        )
        return FakeConnection(self)


def digest_response() -> QueuedResponse:
    return QueuedResponse(
        401,
        headers={
            "WWW-Authenticate": 'Digest realm="iPOLiS", nonce="nonce", qop="auth"'
        },
    )


class ClientTests(unittest.TestCase):
    def test_device_info_fetches_json_with_digest_auth(self) -> None:
        recorder = ConnectionRecorder(
            [
                digest_response(),
                QueuedResponse(200, body=json.dumps({"Model": "SNH-V6410PN"})),
            ]
        )
        client = SmartCamClient(
            host="camera.local",
            username="admin",
            password="secret",
            connection_factory=recorder.factory,
        )

        self.assertEqual(client.device_info(), {"Model": "SNH-V6410PN"})

        request_records = [record for record in recorder.requests if "method" in record]
        self.assertEqual(request_records[0]["method"], "GET")
        self.assertNotIn("Authorization", request_records[0]["headers"])
        self.assertIn("Authorization", request_records[1]["headers"])
        self.assertEqual(request_records[1]["url"], "/stw-cgi-rest/system/deviceinfo")

    def test_nudge_moves_sleeps_and_stops(self) -> None:
        sleeps: list[float] = []
        recorder = ConnectionRecorder(
            [
                digest_response(),
                QueuedResponse(200),
                QueuedResponse(200),
            ]
        )
        client = SmartCamClient(
            host="camera.local",
            password="secret",
            connection_factory=recorder.factory,
            sleeper=sleeps.append,
        )

        move_response, stop_response = client.nudge("down", duration=0.25)

        self.assertEqual(move_response.status, 200)
        self.assertEqual(stop_response.status, 200)
        self.assertEqual(sleeps, [0.25])
        request_records = [record for record in recorder.requests if "method" in record]
        move_payload = json.loads(request_records[1]["body"])
        stop_payload = json.loads(request_records[2]["body"])
        self.assertEqual(move_payload, {"Channel": 0, "Pan": 0, "Tilt": -1})
        self.assertEqual(stop_payload, {"Channel": 0, "Pan": 0, "Tilt": 0})

    def test_relative_move_uses_relative_route(self) -> None:
        recorder = ConnectionRecorder([digest_response(), QueuedResponse(200)])
        client = SmartCamClient(
            host="camera.local",
            password="secret",
            connection_factory=recorder.factory,
        )

        client.relative_move(pan=1, tilt=0)

        request_records = [record for record in recorder.requests if "method" in record]
        self.assertEqual(request_records[1]["url"], "/stw-cgi-rest/ptzcontrol/relative")
        self.assertEqual(
            json.loads(request_records[1]["body"]),
            {"Channel": 0, "Pan": 1, "Tilt": 0},
        )


if __name__ == "__main__":
    unittest.main()
