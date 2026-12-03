"""Authentication hashing, JWT helpers, and ES256 asymmetric QR signing."""

from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

import bcrypt
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from app.core.config import get_settings


def utcnow() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password with bcrypt."""
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(plain_password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(
    *,
    user_id: int,
    email: str,
    role: str,
    expires_minutes: int | None = None,
) -> str:
    """Issue a signed HS256 JWT access token for API authentication."""
    settings = get_settings()
    ttl = expires_minutes or settings.jwt_access_token_expire_minutes
    now = utcnow()
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "email": email,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=ttl)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and validate an API JWT access token."""
    settings = get_settings()
    decoded = jwt.decode(
        token,
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
    )
    return dict(decoded)


def _b64url_uint(value: int, length: int = 32) -> str:
    """Encode an integer as unpadded URL-safe base64 fixed-width big-endian bytes."""
    raw = value.to_bytes(length, byteorder="big")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


@dataclass(frozen=True)
class QrSigningKeys:
    """Loaded or generated ECDSA P-256 keypair plus public JWK metadata."""

    private_key: ec.EllipticCurvePrivateKey
    public_key: ec.EllipticCurvePublicKey
    kid: str
    public_jwk: dict[str, Any]


def _load_or_create_ec_keypair(
    key_path: Path,
    private_key_pem: str | None = None,
) -> QrSigningKeys:
    """Load a configured PEM secret or load/create a persistent on-disk keypair."""
    if private_key_pem and private_key_pem.strip():
        pem_bytes = private_key_pem.encode("utf-8")
        loaded = serialization.load_pem_private_key(pem_bytes, password=None)
        if not isinstance(loaded, ec.EllipticCurvePrivateKey):
            raise TypeError("QR_SIGNING_PRIVATE_KEY_PEM must contain an EC private key.")
        private_key = loaded
    else:
        key_path.parent.mkdir(parents=True, exist_ok=True)
        if key_path.exists():
            pem_bytes = key_path.read_bytes()
            loaded = serialization.load_pem_private_key(pem_bytes, password=None)
            if not isinstance(loaded, ec.EllipticCurvePrivateKey):
                raise TypeError(f"Expected EC private key at {key_path}")
            private_key = loaded
        else:
            private_key = ec.generate_private_key(ec.SECP256R1())
            pem_bytes = private_key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.PKCS8,
                encryption_algorithm=serialization.NoEncryption(),
            )
            key_path.write_bytes(pem_bytes)

        # Keep the signing secret readable only by the account running the backend.
        key_path.chmod(0o600)

    public_key = private_key.public_key()
    numbers = public_key.public_numbers()
    x_b64 = _b64url_uint(numbers.x, 32)
    y_b64 = _b64url_uint(numbers.y, 32)
    kid = hashlib.sha256(f"{x_b64}.{y_b64}".encode("ascii")).hexdigest()[:16]
    public_jwk: dict[str, Any] = {
        "kty": "EC",
        "crv": "P-256",
        "x": x_b64,
        "y": y_b64,
        "alg": "ES256",
        "use": "sig",
        "key_ops": ["verify"],
        "ext": True,
        "kid": kid,
    }
    return QrSigningKeys(
        private_key=private_key,
        public_key=public_key,
        kid=kid,
        public_jwk=public_jwk,
    )


@lru_cache(maxsize=1)
def get_qr_signing_keys() -> QrSigningKeys:
    """Return cached ECDSA P-256 keys used for offline-verifiable QR tokens."""
    settings = get_settings()
    private_key_pem = (
        settings.qr_signing_private_key_pem.get_secret_value()
        if settings.qr_signing_private_key_pem
        else None
    )
    return _load_or_create_ec_keypair(
        settings.resolved_qr_private_key_path,
        private_key_pem=private_key_pem,
    )


def create_signed_qr_token(
    *,
    token_uuid: str,
    nonce: str,
    order_id: int,
    order_number: str,
    component_id: int,
    component_code: str,
    component_name: str,
    approved_quantity: int,
    client_id: int,
    worker_id: int,
    issued_at: datetime | None = None,
    expires_at: datetime | None = None,
) -> tuple[str, str]:
    """Create an ES256 JWS token for a specific order QR code and return (token, sha256)."""
    settings = get_settings()
    keys = get_qr_signing_keys()
    now = issued_at or utcnow()
    exp = expires_at or (now + timedelta(days=settings.qr_token_ttl_days))

    payload: dict[str, Any] = {
        "v": 1,
        "tid": token_uuid,
        "jti": nonce,
        "oid": order_id,
        "onum": order_number,
        "comp_id": component_id,
        "cid": component_code,
        "cname": component_name,
        "qty": approved_quantity,
        "uid": client_id,
        "wid": worker_id,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    signed = jwt.encode(
        payload,
        keys.private_key,
        algorithm="ES256",
        headers={"kid": keys.kid, "typ": "INDQR+JWT"},
    )
    payload_canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    payload_hash = hashlib.sha256(payload_canonical).hexdigest()
    return signed, payload_hash


def verify_signed_qr_token(token: str) -> dict[str, Any]:
    """Verify the ES256 signature and expiration of a scanned QR token."""
    keys = get_qr_signing_keys()
    decoded = jwt.decode(
        token,
        keys.public_key,
        algorithms=["ES256"],
        options={"require": ["v", "tid", "jti", "oid", "cid", "qty", "exp"]},
    )
    return dict(decoded)
