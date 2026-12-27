"""Webhook signature checks (pure, stdlib only). """
import hashlib
import hmac


def verify_razorpay(raw: bytes, signature: str, secret: str) -> bool:
    """X-Razorpay-Signature: hex HMAC-SHA256(webhook secret, RAW body). Never re-serialise the JSON before checking."""
    if not secret or not signature:
        return False
    return hmac.compare_digest(hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest(), signature)
