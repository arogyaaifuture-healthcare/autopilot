import hashlib
import hmac

from app.services.webhooks import verify_razorpay

BODY = b'{"event":"order.paid"}'


def test_razorpay():
    sig = hmac.new(b"k", BODY, hashlib.sha256).hexdigest()
    assert verify_razorpay(BODY, sig, "k")
    assert not verify_razorpay(BODY + b"x", sig, "k") and not verify_razorpay(BODY, "", "k") and not verify_razorpay(BODY, sig, "")
