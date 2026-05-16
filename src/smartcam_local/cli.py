"""Command line interface for samsung-smartcam-local."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any, Optional, Sequence, cast

from smartcam_local.client import SmartCamClient
from smartcam_local.errors import SmartCamError
from smartcam_local.ptz import DIRECTIONS, Direction, vector_for

READ_COMMANDS = {
    "info": "device_info",
    "network": "network_info",
    "image": "image_settings",
    "flip": "flip_settings",
}


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entrypoint."""

    args = build_parser().parse_args(argv)
    if args.command is None:
        args.command = "info"

    try:
        password = resolve_password(args)
        client = SmartCamClient(
            host=args.host,
            username=args.username,
            password=password,
            port=args.port,
            use_https=args.https,
            timeout=args.timeout,
            channel=args.channel,
        )
        result = run_command(client, args)
    except (SmartCamError, OSError, ValueError) as exc:
        print(f"smartcam-local: {exc}", file=sys.stderr)
        return 1

    print_result(result, as_json=args.json)
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level argument parser."""

    parser = argparse.ArgumentParser(
        prog="smartcam-local",
        description="Control Samsung SmartCam cameras over the local stw-cgi-rest API.",
    )
    parser.add_argument("--host", required=True, help="Camera hostname or IP address.")
    parser.add_argument("-u", "--username", default="admin", help="Camera username.")
    parser.add_argument("--password", help="Camera password. Prefer safer options.")
    parser.add_argument(
        "--password-env",
        default="SMARTCAM_PASSWORD",
        help="Environment variable containing the camera password.",
    )
    parser.add_argument(
        "--password-file",
        type=Path,
        help="File whose first line is the camera password.",
    )
    parser.add_argument(
        "--password-command",
        help="Command that prints the password. Parsed with shlex; no shell is used.",
    )
    parser.add_argument("--port", type=int, default=80, help="Camera HTTP port.")
    parser.add_argument("--https", action="store_true", help="Use HTTPS.")
    parser.add_argument("--timeout", type=float, default=5.0, help="HTTP timeout seconds.")
    parser.add_argument("--channel", type=int, default=0, help="Camera channel.")
    parser.add_argument("--json", action="store_true", help="Print command result as JSON.")

    subparsers = parser.add_subparsers(dest="command")

    for command in READ_COMMANDS:
        subparsers.add_parser(command, help=f"Read {command} state.")

    ptz_parser = subparsers.add_parser("ptz", help="Timed continuous PTZ movement.")
    ptz_parser.add_argument("direction", choices=sorted(DIRECTIONS))
    ptz_parser.add_argument(
        "--duration",
        type=float,
        default=0.8,
        help="Seconds to move before stop. Ignored for ptz stop.",
    )

    move_parser = subparsers.add_parser("move", help="Timed continuous PTZ vector.")
    move_parser.add_argument("--pan", type=int, required=True)
    move_parser.add_argument("--tilt", type=int, required=True)
    move_parser.add_argument(
        "--duration",
        type=float,
        default=0.8,
        help="Seconds to move before stop. Use 0 to leave movement active.",
    )

    relative_parser = subparsers.add_parser("relative", help="Relative PTZ movement.")
    relative_parser.add_argument("direction", nargs="?", choices=sorted(DIRECTIONS))
    relative_parser.add_argument("--pan", type=int)
    relative_parser.add_argument("--tilt", type=int)

    preset_parser = subparsers.add_parser("preset", help="Recall a PTZ preset.")
    preset_parser.add_argument("preset", type=int)

    return parser


def resolve_password(args: argparse.Namespace) -> str:
    """Resolve password from CLI flag, env, file, command, or prompt."""

    if args.password is not None:
        return args.password

    env_value = os.environ.get(args.password_env)
    if env_value:
        return env_value

    if args.password_file is not None:
        return _first_line(args.password_file.read_text(encoding="utf-8"))

    if args.password_command is not None:
        command = shlex.split(args.password_command)
        if not command:
            raise ValueError("--password-command cannot be empty")
        try:
            output = subprocess.check_output(command, text=True, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.CalledProcessError) as exc:
            raise ValueError(f"Password command failed: {exc}") from exc
        return _first_line(output)

    return getpass.getpass("Camera password: ")


def run_command(client: SmartCamClient, args: argparse.Namespace) -> Any:
    """Run a parsed CLI command."""

    if args.command in READ_COMMANDS:
        method_name = READ_COMMANDS[args.command]
        method = getattr(client, method_name)
        return method()

    if args.command == "ptz":
        direction = _direction(args.direction)
        if direction == "stop":
            return client.stop()
        move_response, stop_response = client.nudge(direction, duration=args.duration)
        return [move_response, stop_response]

    if args.command == "move":
        move_response = client.continuous_move(pan=args.pan, tilt=args.tilt)
        if args.duration > 0 and (args.pan or args.tilt):
            client.sleeper(args.duration)
            return [move_response, client.stop()]
        return move_response

    if args.command == "relative":
        pan, tilt = _relative_vector(args)
        return client.relative_move(pan=pan, tilt=tilt)

    if args.command == "preset":
        return client.goto_preset(args.preset)

    raise ValueError(f"Unknown command: {args.command}")


def print_result(result: Any, *, as_json: bool) -> None:
    """Print a command result."""

    if as_json:
        print(json.dumps(_jsonable(result), indent=2, sort_keys=True))
        return

    if isinstance(result, list):
        for item in result:
            print_result(item, as_json=False)
        return

    if hasattr(result, "status") and hasattr(result, "body"):
        body = getattr(result, "body").strip()
        suffix = f" body={body}" if body else ""
        print(f"http={getattr(result, 'status')}{suffix}")
        return

    print(json.dumps(result, indent=2, sort_keys=True))


def _jsonable(value: Any) -> Any:
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    if hasattr(value, "status") and hasattr(value, "body"):
        return {
            "status": getattr(value, "status"),
            "body": getattr(value, "body"),
            "json": getattr(value, "json"),
        }
    return value


def _relative_vector(args: argparse.Namespace) -> tuple[int, int]:
    if args.direction is not None:
        vector = vector_for(_direction(args.direction))
        default_pan, default_tilt = vector.pan, vector.tilt
    else:
        default_pan, default_tilt = 0, 0
    pan = default_pan if args.pan is None else args.pan
    tilt = default_tilt if args.tilt is None else args.tilt
    return pan, tilt


def _direction(value: str) -> Direction:
    if value not in DIRECTIONS:
        raise ValueError(f"Unknown direction: {value}")
    return cast(Direction, value)


def _first_line(value: str) -> str:
    for line in value.splitlines():
        if line:
            return line
    raise ValueError("Password source produced no usable output")
