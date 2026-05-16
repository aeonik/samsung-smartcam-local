"""Small HTTP Digest authentication helper."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Mapping, Optional

from smartcam_local.errors import SmartCamProtocolError

_PAIR_RE = re.compile(r'([A-Za-z0-9_-]+)=("((?:\\.|[^"])*)"|([^,\s]+))')


@dataclass(frozen=True)
class DigestChallenge:
    """Parsed Digest challenge from WWW-Authenticate."""

    realm: str
    nonce: str
    qop: Optional[str] = None
    algorithm: str = "MD5"
    opaque: Optional[str] = None
    stale: bool = False


def parse_www_authenticate(header: str) -> DigestChallenge:
    """Parse a WWW-Authenticate Digest challenge."""

    scheme, _, params = header.partition(" ")
    if scheme.lower() != "digest" or not params:
        raise SmartCamProtocolError(f"Expected Digest challenge, got {header!r}")

    values = {
        key.lower(): _unquote(full_value, quoted_inner, bare_value)
        for key, full_value, quoted_inner, bare_value in _PAIR_RE.findall(params)
    }
    realm = values.get("realm")
    nonce = values.get("nonce")
    if not realm or not nonce:
        raise SmartCamProtocolError(f"Digest challenge missing realm or nonce: {header!r}")

    return DigestChallenge(
        realm=realm,
        nonce=nonce,
        qop=_select_qop(values.get("qop")),
        algorithm=values.get("algorithm", "MD5"),
        opaque=values.get("opaque"),
        stale=values.get("stale", "").lower() == "true",
    )


def build_authorization(
    *,
    challenge: DigestChallenge,
    username: str,
    password: str,
    method: str,
    uri: str,
    nonce_count: int,
    cnonce: str,
) -> str:
    """Build a Digest Authorization header."""

    algorithm = challenge.algorithm.upper()
    if algorithm not in {"MD5", "MD5-SESS"}:
        raise SmartCamProtocolError(f"Unsupported Digest algorithm: {challenge.algorithm}")

    ha1 = _hash(f"{username}:{challenge.realm}:{password}")
    if algorithm == "MD5-SESS":
        ha1 = _hash(f"{ha1}:{challenge.nonce}:{cnonce}")

    ha2 = _hash(f"{method.upper()}:{uri}")
    fields = {
        "username": username,
        "realm": challenge.realm,
        "nonce": challenge.nonce,
        "uri": uri,
        "algorithm": algorithm,
    }

    if challenge.opaque is not None:
        fields["opaque"] = challenge.opaque

    if challenge.qop:
        nc_value = f"{nonce_count:08x}"
        response = _hash(
            f"{ha1}:{challenge.nonce}:{nc_value}:{cnonce}:{challenge.qop}:{ha2}"
        )
        fields.update(
            {
                "response": response,
                "qop": challenge.qop,
                "nc": nc_value,
                "cnonce": cnonce,
            }
        )
    else:
        fields["response"] = _hash(f"{ha1}:{challenge.nonce}:{ha2}")

    return "Digest " + ", ".join(_format_field(key, value) for key, value in fields.items())


def is_stale_digest_challenge(header: str) -> bool:
    """Return True if a new Digest challenge says the nonce is stale."""

    try:
        return parse_www_authenticate(header).stale
    except SmartCamProtocolError:
        return False


def _select_qop(raw_qop: Optional[str]) -> Optional[str]:
    if raw_qop is None:
        return None
    qops = [item.strip() for item in raw_qop.split(",")]
    if "auth" in qops:
        return "auth"
    if qops:
        raise SmartCamProtocolError(f"Unsupported Digest qop values: {raw_qop}")
    return None


def _unquote(full_value: str, quoted_inner: str, bare_value: str) -> str:
    if full_value.startswith('"'):
        return quoted_inner.replace(r"\"", '"').replace(r"\\", "\\")
    return bare_value


def _format_field(key: str, value: str) -> str:
    if key in {"qop", "nc", "algorithm"}:
        return f"{key}={value}"
    return f'{key}="{_escape(value)}"'


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', r"\"")


def _hash(value: str) -> str:
    return hashlib.md5(value.encode("utf-8")).hexdigest()
