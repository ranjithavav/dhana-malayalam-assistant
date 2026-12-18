"""Admin password (scrypt hash) and signed session cookie."""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from pathlib import Path

from itsdangerous import BadSignature, SignatureExpired, TimestampSigner

from . import ROOT

DATA = ROOT / "data"
ADMIN_FILE = DATA / "admin.json"
SECRET_FILE = DATA / "secret.key"
COOKIE = "dhana_admin"
SESSION_SECONDS = 12 * 3600

_N, _R, _P = 2**14, 8, 1


def _hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=_N, r=_R, p=_P, dklen=32)


def set_password(password: str) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    salt = secrets.token_bytes(16)
    ADMIN_FILE.write_text(json.dumps({"salt": salt.hex(), "hash": _hash(password, salt).hex()}), encoding="utf-8")
    # A new password logs out every existing admin session
    SECRET_FILE.write_bytes(secrets.token_bytes(32))


def is_configured() -> bool:
    return ADMIN_FILE.exists()


def check_password(password: str) -> bool:
    if not ADMIN_FILE.exists():
        return False
    data = json.loads(ADMIN_FILE.read_text(encoding="utf-8"))
    return hmac.compare_digest(_hash(password, bytes.fromhex(data["salt"])).hex(), data["hash"])


def _signer() -> TimestampSigner:
    DATA.mkdir(parents=True, exist_ok=True)
    if not SECRET_FILE.exists():
        SECRET_FILE.write_bytes(secrets.token_bytes(32))
    return TimestampSigner(SECRET_FILE.read_bytes(), salt="dhana-admin")


def make_session() -> str:
    return _signer().sign(b"admin").decode()


def valid_session(token: str | None) -> bool:
    if not token:
        return False
    try:
        return _signer().unsign(token, max_age=SESSION_SECONDS) == b"admin"
    except (BadSignature, SignatureExpired):
        return False


class LoginLimiter:
    """5 wrong passwords from one address -> locked for 60 s."""

    def __init__(self, max_fail: int = 5, lock_seconds: int = 60) -> None:
        self.max_fail, self.lock_seconds = max_fail, lock_seconds
        self._fails: dict[str, tuple[int, float]] = {}

    def locked(self, ip: str) -> float:
        n, until = self._fails.get(ip, (0, 0.0))
        return max(0.0, until - time.time()) if n >= self.max_fail else 0.0

    def fail(self, ip: str) -> None:
        n, _ = self._fails.get(ip, (0, 0.0))
        n += 1
        self._fails[ip] = (n, time.time() + self.lock_seconds if n >= self.max_fail else 0.0)

    def ok(self, ip: str) -> None:
        self._fails.pop(ip, None)
