import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from cryptography.fernet import Fernet

from .config import settings

ALGO = "HS256"


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode()[:72], bcrypt.gensalt()).decode()


def verify_password(pw: str, hashed: str | None) -> bool:
    return bool(hashed) and bcrypt.checkpw(pw.encode()[:72], hashed.encode())


def make_token(user_id: str, version: int = 0, days: int = 7) -> str:
    exp = datetime.now(timezone.utc) + timedelta(days=days)
    return jwt.encode({"sub": user_id, "v": version, "exp": exp}, settings.jwt_secret, algorithm=ALGO)


def read_token(token: str) -> tuple[str, int] | None:
    try:
        d = jwt.decode(token, settings.jwt_secret, algorithms=[ALGO])
    except jwt.PyJWTError:
        return None
    return None if "p" in d else (d["sub"], d.get("v", 0))  # purpose tokens (reset/verify) must never work as a session


def make_purpose_token(sub: str, purpose: str, minutes: int, **extra) -> str:
    exp = datetime.now(timezone.utc) + timedelta(minutes=minutes)
    return jwt.encode({"sub": sub, "p": purpose, "exp": exp, **extra}, settings.jwt_secret, algorithm=ALGO)


def read_purpose_token(token: str, purpose: str) -> dict | None:
    try:
        d = jwt.decode(token, settings.jwt_secret, algorithms=[ALGO])
    except jwt.PyJWTError:
        return None
    return d if d.get("p") == purpose else None


def fingerprint(password_hash: str | None) -> str:
    """Binds a reset token to the current password, so it stops working after use."""
    return hashlib.sha256((password_hash or "").encode()).hexdigest()[:16]


def new_state() -> str:
    return secrets.token_urlsafe(24)


def _fernet() -> Fernet:
    if not settings.fernet_key:
        raise RuntimeError("FERNET_KEY is not set")
    return Fernet(settings.fernet_key.encode())


def encrypt(s: str) -> str:
    return _fernet().encrypt(s.encode()).decode() if s else ""


def decrypt(s: str) -> str:
    return _fernet().decrypt(s.encode()).decode() if s else ""
