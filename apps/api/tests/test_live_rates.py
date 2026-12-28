import json

import httpx
import pytest

from app.core.config import get_settings
from app.services.live_rates import (
    LiveRateError,
    fetch_nebula_rates,
    parse_nebula_response,
    sync_live_rates,
)
from tests.conftest import API, create_tenant, customer_sign_in, sign_in_first_time

NEBULA_SAMPLE = {
    "success": True,
    "date": "2026-12-26",
    "level": "retail",
    "rate": "live",
    "city": "Madurai",
    "prices": {
        "gold24k": {
            "basePricePerGram": 12725,
            "gstAmountPerGram": 382,
            "finalPricePerGram": 13107,
            "pricePerGram": 13107,
            "priceFor10g": 131068,
            "priceFor100g": 1310680,
            "currency": "INR",
        },
        "gold22k": {
            "basePricePerGram": 11665,
            "gstAmountPerGram": 350,
            "finalPricePerGram": 12015,
            "pricePerGram": 12015,
            "priceFor10g": 120150,
            "priceFor100g": 1201500,
            "currency": "INR",
        },
        "gold18k": {
            "basePricePerGram": 9544,
            "gstAmountPerGram": 286,
            "finalPricePerGram": 9830,
            "pricePerGram": 9830,
            "priceFor10g": 98303,
            "priceFor100g": 983030,
            "currency": "INR",
        },
    },
    "market": "Indian Market",
    "timestamp": "2026-12-26T10:41:42.924Z",
    "metadata": {
        "confidence": "high",
        "validation_passed": True,
        "gst_included": True,
    },
    "validation_notes": "Retail rate for Madurai",
}


def test_parse_nebula_response_formats_22k_and_24k():
    parsed = parse_nebula_response(NEBULA_SAMPLE, "madurai")
    assert parsed.city == "madurai"
    by_purity = {item.purity: item for item in parsed.items}
    assert set(by_purity) == {"22K", "24K"}
    assert str(by_purity["22K"].base_price_per_gram) == "11665.00"
    assert str(by_purity["22K"].gst_amount_per_gram) == "350.00"
    assert str(by_purity["22K"].rate_per_gram) == "12015.00"
    assert str(by_purity["24K"].rate_per_gram) == "13107.00"
    assert "gold18k" in parsed.rate_metadata["other_purities"]


def test_parse_nebula_response_rejects_unsuccessful_or_unvalidated():
    bad = {**NEBULA_SAMPLE, "success": False}
    with pytest.raises(LiveRateError):
        parse_nebula_response(bad, "madurai")

    unvalidated = {**NEBULA_SAMPLE, "metadata": {"validation_passed": False}}
    with pytest.raises(LiveRateError):
        parse_nebula_response(unvalidated, "madurai")


async def test_sync_live_rates_groups_by_city_and_serves_crm_and_app(client, admin_headers):
    await create_tenant(client, admin_headers, slug="sri-gold", owner="owner1@sri.example.com")
    await create_tenant(client, admin_headers, slug="madurai-gold", owner="owner2@sri.example.com")
    owner1 = await sign_in_first_time(client, "sri-gold", "owner1@sri.example.com")
    owner2 = await sign_in_first_time(client, "madurai-gold", "owner2@sri.example.com")

    # Configure second tenant for Chennai; first remains on default Madurai.
    s2 = (await client.get(f"{API}/crm/settings", headers=owner2)).json()
    s2["rate_city"] = "Chennai"
    assert (await client.put(f"{API}/crm/settings", json=s2, headers=owner2)).status_code == 200

    requested_cities: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        city = request.url.params.get("city", "")
        requested_cities.append(city)
        payload = json.loads(json.dumps(NEBULA_SAMPLE))
        payload["city"] = city.title()
        if city == "chennai":
            payload["prices"]["gold22k"]["finalPricePerGram"] = 12100
        return httpx.Response(200, json=payload)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_http:
        result = await sync_live_rates(http_client=mock_http, retry_delays=())
        assert result == {"tenants": 2, "rates": 4, "skipped": 0, "failed_cities": 0}
        assert sorted(requested_cities) == ["chennai", "madurai"]

        # Running again on the same day is idempotent.
        again = await sync_live_rates(http_client=mock_http, retry_delays=())
        assert again == {"tenants": 0, "rates": 0, "skipped": 2, "failed_cities": 0}

    cur1 = (await client.get(f"{API}/crm/rates/current", headers=owner1)).json()
    assert cur1["rate_city"] == "madurai"
    assert cur1["rates"]["22K"]["base_price_per_gram"] == "11665.00"
    assert cur1["rates"]["22K"]["gst_amount_per_gram"] == "350.00"
    assert cur1["rates"]["22K"]["rate_per_gram"] == "12015.00"
    assert cur1["rates"]["22K"]["source"] == "nebula"
    assert cur1["buying_open"] is True

    cur2 = (await client.get(f"{API}/crm/rates/current", headers=owner2)).json()
    assert cur2["rate_city"] == "chennai"
    assert cur2["rates"]["22K"]["rate_per_gram"] == "12100.00"

    customer = await customer_sign_in(client, tenant="sri-gold")
    app_rate = (await client.get(f"{API}/app/rate", headers=customer)).json()
    assert app_rate["rate_per_gram"] == "12015.00"
    assert app_rate["buying_open"] is True


async def test_fetch_nebula_rates_sends_api_key_header(monkeypatch):
    monkeypatch.setenv("DG_LIVE_RATE_API_KEY", "test-nebula-jwt")
    get_settings.cache_clear()
    seen_auth: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_auth.append(request.headers.get("Authorization"))
        return httpx.Response(200, json=NEBULA_SAMPLE)

    try:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_http:
            parsed = await fetch_nebula_rates("madurai", http_client=mock_http, retry_delays=())
        assert seen_auth == ["Bearer test-nebula-jwt"]
        assert parsed.city == "madurai"
    finally:
        monkeypatch.delenv("DG_LIVE_RATE_API_KEY", raising=False)
        get_settings.cache_clear()
