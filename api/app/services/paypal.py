"""The few PayPal REST calls we need (Orders v2). Used only for buyers outside India."""
import json

import httpx

from ..config import settings


class PayPalError(Exception):
    pass


class PayPalDeclined(PayPalError):
    """The buyer's card or balance was refused."""


def configured() -> bool:
    return bool(settings.paypal_client_id and settings.paypal_client_secret and settings.paypal_webhook_id)


def base() -> str:
    return "https://api-m.sandbox.paypal.com" if settings.paypal_env == "sandbox" else "https://api-m.paypal.com"


async def _call(method: str, path: str, *, content: bytes | None = None, headers: dict | None = None) -> dict:
    try:
        async with httpx.AsyncClient(base_url=base(), timeout=30) as c:
            t = await c.post("/v1/oauth2/token", data={"grant_type": "client_credentials"},
                             auth=(settings.paypal_client_id, settings.paypal_client_secret))
            if t.status_code != 200:
                raise PayPalError(f"token {t.status_code}")
            r = await c.request(method, path, content=content, headers={
                "Authorization": f"Bearer {t.json()['access_token']}", "Content-Type": "application/json", **(headers or {})})
    except httpx.HTTPError as e:
        raise PayPalError(str(e))
    if r.status_code == 422 and "INSTRUMENT_DECLINED" in r.text:
        raise PayPalDeclined(path)
    if r.status_code not in (200, 201):
        raise PayPalError(f"{path} {r.status_code} {r.text[:200]}")
    return r.json()


async def create_order(usd: str, custom_id: str, description: str) -> str:
    """Returns the PayPal page the buyer must visit to approve the payment."""
    back = f"{settings.web_url}/dashboard"
    body = {"intent": "CAPTURE",
            "purchase_units": [{"amount": {"currency_code": "USD", "value": usd}, "custom_id": custom_id, "description": description}],
            "payment_source": {"paypal": {"experience_context": {
                "brand_name": settings.app_name, "user_action": "PAY_NOW", "shipping_preference": "NO_SHIPPING",
                "return_url": f"{back}?paypal=return", "cancel_url": f"{back}?paypal=cancel"}}}}
    order = await _call("POST", "/v2/checkout/orders", content=json.dumps(body).encode())
    url = next((x["href"] for x in order.get("links", []) if x.get("rel") in ("payer-action", "approve")), None)
    if not url:
        raise PayPalError("no approval link")
    return url


async def get_order(order_id: str) -> dict:
    return await _call("GET", f"/v2/checkout/orders/{order_id}")


async def capture_order(order_id: str) -> dict:
    return await _call("POST", f"/v2/checkout/orders/{order_id}/capture", content=b"{}",
                       headers={"PayPal-Request-Id": f"capture-{order_id}", "Prefer": "return=representation"})


def payer_country(order: dict) -> str:
    for part in (order.get("payer"), (order.get("payment_source") or {}).get("paypal")):
        code = ((part or {}).get("address") or {}).get("country_code")
        if code:
            return code
    return ""


async def verify_webhook(raw: bytes, headers) -> bool:
    """Ask PayPal whether it really sent this. The event goes back byte for byte: re-serialising it breaks the check."""
    names = {"transmission_id": "paypal-transmission-id", "transmission_time": "paypal-transmission-time", "cert_url": "paypal-cert-url",
             "auth_algo": "paypal-auth-algo", "transmission_sig": "paypal-transmission-sig"}
    fields = {k: headers.get(v, "") for k, v in names.items()}
    if not configured() or not all(fields.values()):
        return False
    try:
        json.loads(raw)
    except ValueError:
        return False
    head = json.dumps({**fields, "webhook_id": settings.paypal_webhook_id})[:-1].encode()
    res = await _call("POST", "/v1/notifications/verify-webhook-signature", content=head + b', "webhook_event": ' + raw + b"}")
    return res.get("verification_status") == "SUCCESS"
