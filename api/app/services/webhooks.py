"""Webhook signature checks (pure, stdlib only). Both schemes verified against the providers' current docs."""
import hashlib
import hmac
import time


def verify_stripe(raw: bytes, header: str, secret: str, tolerance: int = 300, now: float | None = None) -> bool:
    """Stripe-Signature: t=<unix>,v1=<hex HMAC-SHA256(secret, f"{t}.{raw}")>. Several v1 values may appear during key rotation."""
    if not secret or not header:
        return False
    t, sigs = None, []
    for part in header.split(","):
        k, _, v = part.strip().partition("=")
        if k == "t":
            t = v
        elif k == "v1":
            sigs.append(v)
    if not t or not t.isdigit() or not sigs:
        return False
    if abs((now if now is not None else time.time()) - int(t)) > tolerance:
        return False  # replay protection
    expected = hmac.new(secret.encode(), t.encode() + b"." + raw, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, s) for s in sigs)


def verify_razorpay(raw: bytes, signature: str, secret: str) -> bool:
    """X-Razorpay-Signature: hex HMAC-SHA256(webhook secret, RAW body). Never re-serialise the JSON before checking."""
    if not secret or not signature:
        return False
    return hmac.compare_digest(hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest(), signature)
