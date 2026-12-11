import json
import re
from base64 import urlsafe_b64encode
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from test_agent_tasks import _signup

from app.billing import create_app
from app.config import settings

ORIGIN = "https://pay.queviflow.ru"
EMAIL = "buyer@example.com"


@pytest.mark.parametrize(("period", "amount"), [("month", "490.00"), ("year", "4900.00")])
async def test_payment_issues_only_a_matching_plus_license(
    client, monkeypatch, tmp_path, period, amount,
):
    owner = await _signup(client)
    other = await _signup(client, slug="another-team", email="owner@another.example")
    workspace = (await client.get("/github/connection", headers=owner)).json()
    assert workspace["licensed"] is False
    signer = Ed25519PrivateKey.generate()
    monkeypatch.setattr(settings, "github_license_public_key", urlsafe_b64encode(
        signer.public_key().public_bytes_raw(),
    ).decode())
    paid_at = datetime.now(UTC)
    payment_id = str(uuid4())
    payment = {
        "id": payment_id, "test": True, "status": "pending", "paid": False,
        "confirmation": {"confirmation_url": "https://yoomoney.ru/api-pages/v2/confirm"},
    }
    creations = []
    outage = False

    def yookassa(request):
        assert request.url.host == "api.yookassa.ru"
        if request.method == "POST":
            assert request.url.path == "/v3/payments"
            body = json.loads(request.content)
            assert body["amount"] == {"value": amount, "currency": "RUB"}
            assert EMAIL not in request.content.decode()
            order_id = body["metadata"]["order_id"]
            assert request.headers["Idempotence-Key"] == order_id
            assert body["confirmation"]["return_url"] == f"{ORIGIN}/orders/{order_id}"
            creations.append(order_id)
            payment.update(amount=body["amount"], metadata=body["metadata"])
        else:
            assert request.url.path == f"/v3/payments/{payment_id}"
        if outage:
            return httpx.Response(503)
        return httpx.Response(200, json=payment)

    def billing():
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_app(
                origin=ORIGIN, database=tmp_path / "billing.sqlite3", shop_id="12345",
                secret_key="test_credential", signer=signer, test=True,
                gateway_transport=httpx.MockTransport(yookassa),
            )),
            base_url=ORIGIN,
        )

    headers = {"Origin": ORIGIN}
    async with billing() as checkout:
        page = (await checkout.get(f"/buy?period={period}&lang=en")).raise_for_status()
        assert page.headers["Referrer-Policy"] == "same-origin"
        order_id = re.search(r'name="order_id" value="([^"]+)"', page.text)[1]
        fields = {
            "order_id": order_id, "workspace": workspace["team_id"], "email": EMAIL,
            "period": period, "lang": "en",
        }
        assert (await checkout.post("/orders", data=fields)).status_code == 403
        order = await checkout.post("/orders", data=fields, headers=headers)
        assert order.status_code == 303
        location = order.headers["Location"]
        replay = await checkout.post("/orders", data=fields, headers=headers)
        assert replay.headers["Location"] == location
        assert creations == [order_id]
        altered = await checkout.post("/orders", data=dict(fields, email="other@example.com"),
                                      headers=headers)
        assert altered.status_code == 409
        waiting = (await checkout.get(location)).raise_for_status()
        assert "Pay with YooKassa" in waiting.text
        assert "License code" not in waiting.text
        payment["status"] = "canceled"
        canceled = (await checkout.get(location)).raise_for_status()
        assert "The payment was canceled." in canceled.text
        assert "License code" not in canceled.text

    # A payment can finish after the checkout process restarts.
    async with billing() as checkout:
        payment.update(status="succeeded", paid=True, captured_at=paid_at.isoformat())
        for field, wrong in (
            ("test", False),
            ("paid", False),
            ("amount", {"value": "1.00", "currency": "RUB"}),
            ("metadata", {"order_id": "different"}),
            ("id", str(uuid4())),
            ("captured_at", "2026-01-10T00:00:00"),
        ):
            expected = payment[field]
            payment[field] = wrong
            rejected = await checkout.get(location)
            assert rejected.status_code == 502 and "License code" not in rejected.text
            payment[field] = expected

        paid = (await checkout.get(location)).raise_for_status()
        assert paid.headers["Cache-Control"] == "no-store"
        code = re.search(r"<textarea readonly>([^<]+)", paid.text)[1]

    outage = True
    async with billing() as checkout:
        assert code in (await checkout.get(location)).raise_for_status().text
        assert (await checkout.get(f"/orders/{uuid4().hex}")).status_code == 404

    details = {"email": EMAIL, "code": code}
    wrong_team = await client.post("/github/license", headers=other, json=details)
    assert wrong_team.status_code == 422
    wrong_email = await client.post(
        "/github/license", headers=owner, json=dict(details, email="other@example.com"),
    )
    assert wrong_email.status_code == 422
    plus = (await client.post(
        "/github/license", headers=owner, json=details,
    )).raise_for_status().json()
    assert plus["licensed"] is True
    remaining = datetime.fromisoformat(plus["expires_at"]) - paid_at
    assert timedelta(days=28 if period == "month" else 365) <= remaining
    assert remaining <= timedelta(days=31 if period == "month" else 366)
    assert (await client.get("/github/connection", headers=other)).json()["licensed"] is False
