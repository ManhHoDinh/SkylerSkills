"""Ed25519 signing primitives via PyNaCl."""
from __future__ import annotations

import base64
from typing import Tuple

from nacl import signing
from nacl.exceptions import BadSignatureError


def generate_keypair() -> Tuple[bytes, bytes]:
    """Generate a new ed25519 keypair. Returns (private_bytes, public_bytes)."""
    sk = signing.SigningKey.generate()
    private_bytes = bytes(sk)
    public_bytes = bytes(sk.verify_key)
    return private_bytes, public_bytes


def sign(msg: bytes, private_key_bytes: bytes) -> bytes:
    """Return raw 64-byte ed25519 signature over msg."""
    sk = signing.SigningKey(private_key_bytes)
    signed = sk.sign(msg)
    return signed.signature


def verify(msg: bytes, sig_bytes: bytes, public_key_bytes: bytes) -> bool:
    """Verify raw ed25519 signature. Returns True iff valid."""
    try:
        vk = signing.VerifyKey(public_key_bytes)
        vk.verify(msg, sig_bytes)
        return True
    except BadSignatureError:
        return False
    except Exception:
        return False


def encode_sig(sig_bytes: bytes) -> str:
    """Encode raw signature as 'ed25519:<base64>'."""
    return "ed25519:" + base64.b64encode(sig_bytes).decode("ascii")


def decode_sig(encoded: str) -> bytes:
    """Decode 'ed25519:<base64>' back to raw bytes."""
    if not encoded.startswith("ed25519:"):
        raise ValueError(f"signature missing ed25519: prefix: {encoded[:20]}")
    return base64.b64decode(encoded[len("ed25519:") :])
