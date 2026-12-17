import hashlib
import hmac
import time

from app.services.webhooks import verify_razorpay, verify_stripe

S = "whsec_test"
BODY = b'{"id":"evt_1","type":"checkout.session.completed"}'


def _hdr(t, body=BODY, secret=S):
    return f"t={t},v1=" + hmac.new(secret.encode(), str(t).encode() + b"." + body, hashlib.sha256).hexdigest()


def test_stripe_valid_and_rotation():
    t = int(time.time())
    assert verify_stripe(BODY, _hdr(t), S)
    assert verify_stripe(BODY, _hdr(t) + ",v1=deadbeef", S)


def test_stripe_rejects_tamper_wrong_secret_replay_garbage():
    t = int(time.time())
    assert not verify_stripe(BODY + b" ", _hdr(t), S)
    assert not verify_stripe(BODY, _hdr(t, secret="other"), S)
    assert not verify_stripe(BODY, _hdr(t - 1000), S)
    assert not verify_stripe(BODY, "garbage", S) and not verify_stripe(BODY, "", S) and not verify_stripe(BODY, _hdr(t), "")


def test_razorpay():
    sig = hmac.new(b"k", BODY, hashlib.sha256).hexdigest()
    assert verify_razorpay(BODY, sig, "k")
    assert not verify_razorpay(BODY + b"x", sig, "k") and not verify_razorpay(BODY, "", "k") and not verify_razorpay(BODY, sig, "")
