"""Daily sync of live retail gold rates from the Nebula Metals API."""

import asyncio
import logging
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

import httpx
from pydantic import BaseModel, Field
from sqlalchemy import select, text

from app.core.clock import local_date, local_now
from app.core.config import get_settings
from app.core.db import SessionLocal, bypass_tenant_scope
from app.models import GoldRate, Tenant
from app.schemas.tenant_config import SchemeSettings, merged
from app.services import audit
from app.services.gold_math import PAISA, change_pct
from app.services.rates import latest_rate

log = logging.getLogger("digigold.live_rates")

_LOCK_KEY = 72_002
_PURITY_MAP = {
    "gold22k": "22K",
    "gold24k": "24K",
}


class LiveRateError(Exception):
    """Raised when the upstream gold-rate response is missing, invalid, or unreachable."""


class _NebulaPrice(BaseModel):
    basePricePerGram: Decimal = Field(gt=0)
    gstAmountPerGram: Decimal = Field(ge=0)
    finalPricePerGram: Decimal | None = Field(default=None, gt=0)
    pricePerGram: Decimal | None = Field(default=None, gt=0)
    priceFor10g: Decimal | None = Field(default=None, gt=0)
    priceFor100g: Decimal | None = Field(default=None, gt=0)
    currency: str = "INR"


class _NebulaResponse(BaseModel):
    success: bool
    date: str | None = None
    level: str | None = None
    rate: str | None = None
    city: str | None = None
    prices: dict[str, _NebulaPrice]
    market: str | None = None
    timestamp: datetime | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    validation_notes: str = ""


@dataclass(frozen=True)
class FormattedPurityRate:
    purity: str
    base_price_per_gram: Decimal
    gst_amount_per_gram: Decimal
    rate_per_gram: Decimal
    price_for_10g: Decimal | None
    price_for_100g: Decimal | None


@dataclass(frozen=True)
class ParsedNebulaRates:
    city: str
    market_timestamp: datetime | None
    items: tuple[FormattedPurityRate, ...]
    rate_metadata: dict[str, Any]


def _money(value: Decimal | None) -> Decimal | None:
    return None if value is None else value.quantize(PAISA)


def parse_nebula_response(payload: dict[str, Any], requested_city: str) -> ParsedNebulaRates:
    """Validate and map a Nebula gold_price payload into our GoldRate structure."""
    try:
        parsed = _NebulaResponse.model_validate(payload)
    except Exception as exc:
        raise LiveRateError(f"invalid Nebula payload: {exc}") from exc

    if not parsed.success:
        raise LiveRateError("Nebula API returned success=false")
    if parsed.metadata.get("validation_passed") is False:
        raise LiveRateError("Nebula API returned validation_passed=false")

    items: list[FormattedPurityRate] = []
    for key, purity in _PURITY_MAP.items():
        price = parsed.prices.get(key)
        if price is None:
            continue
        final_price = price.finalPricePerGram or price.pricePerGram
        if final_price is None:
            raise LiveRateError(f"missing finalPricePerGram for {key}")
        items.append(
            FormattedPurityRate(
                purity=purity,
                base_price_per_gram=price.basePricePerGram.quantize(PAISA),
                gst_amount_per_gram=price.gstAmountPerGram.quantize(PAISA),
                rate_per_gram=final_price.quantize(PAISA),
                price_for_10g=_money(price.priceFor10g),
                price_for_100g=_money(price.priceFor100g),
            )
        )

    if not items:
        raise LiveRateError("Nebula API returned neither gold22k nor gold24k")

    extra_prices = {
        k: v.model_dump(mode="json") for k, v in parsed.prices.items() if k not in _PURITY_MAP
    }
    city_label = (parsed.city or requested_city).strip()
    rate_metadata = {
        "provider": "nebula",
        "date": parsed.date,
        "level": parsed.level,
        "rate_type": parsed.rate,
        "city": city_label,
        "market": parsed.market,
        "validation_notes": parsed.validation_notes,
        "metadata": parsed.metadata,
        "other_purities": extra_prices,
    }
    return ParsedNebulaRates(
        city=requested_city.strip().lower(),
        market_timestamp=parsed.timestamp,
        items=tuple(items),
        rate_metadata=rate_metadata,
    )


async def fetch_nebula_rates(
    city: str,
    *,
    http_client: httpx.AsyncClient | None = None,
    retry_delays: tuple[float, ...] = (5.0, 15.0),
) -> ParsedNebulaRates:
    """Fetch live retail rates for one city from Nebula, retrying transient errors."""
    settings = get_settings()
    city_norm = city.strip().lower()
    params = {"level": settings.live_rate_level, "city": city_norm}
    headers: dict[str, str] = {}
    if settings.live_rate_api_key:
        scheme = settings.live_rate_api_auth_scheme.strip()
        value = (
            f"{scheme} {settings.live_rate_api_key}" if scheme else settings.live_rate_api_key
        )
        headers[settings.live_rate_api_auth_header] = value

    async def _request(client: httpx.AsyncClient) -> dict[str, Any]:
        last_exc: Exception | None = None
        attempts = len(retry_delays) + 1
        for attempt in range(attempts):
            try:
                resp = await client.get(
                    settings.live_rate_api_url, params=params, headers=headers
                )
                resp.raise_for_status()
                return resp.json()
            except httpx.HTTPStatusError as exc:
                last_exc = exc
                retryable = exc.response.status_code >= 500 or exc.response.status_code == 429
                if retryable and attempt < len(retry_delays):
                    await asyncio.sleep(retry_delays[attempt])
                    continue
                break
            except (httpx.HTTPError, ValueError) as exc:
                last_exc = exc
                if attempt < len(retry_delays):
                    await asyncio.sleep(retry_delays[attempt])
        raise LiveRateError(
            f"failed to fetch Nebula rates for {city_norm}: {last_exc}"
        ) from last_exc

    if http_client is not None:
        raw = await _request(http_client)
    else:
        async with httpx.AsyncClient(timeout=settings.live_rate_timeout_seconds) as client:
            raw = await _request(client)
    return parse_nebula_response(raw, city_norm)


async def sync_live_rates(
    *,
    tenant_id: UUID | None = None,
    force: bool = False,
    http_client: httpx.AsyncClient | None = None,
    retry_delays: tuple[float, ...] = (5.0, 15.0),
) -> dict[str, int]:
    """Fetch and store today's live rates for all active tenants (or one tenant).

    Tenants sharing the same configured `rate_city` share a single upstream API request.
    Safe to run multiple times a day: skips tenants that already have today's live rate
    for their configured city unless `force=True`.
    """
    settings = get_settings()
    today = local_now().date()
    tenants_updated = rates_created = skipped = failed_cities = 0

    async with SessionLocal() as session, session.begin():
        got_lock = await session.scalar(text(f"SELECT pg_try_advisory_xact_lock({_LOCK_KEY})"))
        if not got_lock:
            return {"tenants": 0, "rates": 0, "skipped": 0, "failed_cities": 0}
        await bypass_tenant_scope(session)

        q = select(Tenant).where(Tenant.status == "active")
        if tenant_id is not None:
            q = q.where(Tenant.id == tenant_id)
        tenants = list(await session.scalars(q))

        by_city: dict[str, list[tuple[Tenant, SchemeSettings, dict[str, GoldRate | None]]]] = (
            defaultdict(list)
        )
        for tenant in tenants:
            scheme = merged(SchemeSettings, tenant.settings)
            city = (scheme.rate_city or settings.live_rate_default_city).strip().lower()
            previous = {
                purity: await latest_rate(session, tenant.id, purity)
                for purity in _PURITY_MAP.values()
            }
            if not force and all(
                prev is not None
                and prev.source == "nebula"
                and (prev.city or "").lower() == city
                and local_date(prev.created_at) == today
                for prev in previous.values()
            ):
                skipped += 1
                continue
            by_city[city].append((tenant, scheme, previous))

        fetched: dict[str, ParsedNebulaRates] = {}
        for city in by_city:
            try:
                fetched[city] = await fetch_nebula_rates(
                    city, http_client=http_client, retry_delays=retry_delays
                )
            except LiveRateError as exc:
                failed_cities += 1
                if "401" in str(exc) or "403" in str(exc):
                    log.warning(
                        "live gold rate auth failed for city=%s (check DG_LIVE_RATE_API_KEY): %s",
                        city,
                        exc,
                    )
                else:
                    log.warning("live gold rate fetch failed for city=%s: %s", city, exc)
            except Exception:
                failed_cities += 1
                log.exception("live gold rate fetch failed for city=%s", city)

        for city, group in by_city.items():
            parsed = fetched.get(city)
            if parsed is None:
                continue
            for tenant, scheme, previous in group:
                created_for_tenant = 0
                for item in parsed.items:
                    prev = previous.get(item.purity)
                    if (
                        not force
                        and prev is not None
                        and prev.source == "nebula"
                        and (prev.city or "").lower() == city
                        and local_date(prev.created_at) == today
                        and prev.market_timestamp == parsed.market_timestamp
                    ):
                        continue
                    pct = change_pct(prev.rate_per_gram, item.rate_per_gram) if prev else None
                    large = pct is not None and abs(pct) > scheme.rate_change_confirm_pct
                    rate = GoldRate(
                        tenant_id=tenant.id,
                        purity=item.purity,
                        rate_per_gram=item.rate_per_gram,
                        source="nebula",
                        city=parsed.city,
                        base_price_per_gram=item.base_price_per_gram,
                        gst_amount_per_gram=item.gst_amount_per_gram,
                        price_for_10g=item.price_for_10g,
                        price_for_100g=item.price_for_100g,
                        market_timestamp=parsed.market_timestamp,
                        rate_metadata=parsed.rate_metadata,
                        entered_by=None,
                        change_pct=pct,
                        large_change_confirmed=large,
                    )
                    session.add(rate)
                    await session.flush()
                    audit.record(
                        session,
                        tenant_id=tenant.id,
                        actor_id=None,
                        action="rate.synced",
                        entity_type="gold_rate",
                        entity_id=rate.id,
                        changes={
                            "source": "nebula",
                            "city": parsed.city,
                            "purity": item.purity,
                            "base_price_per_gram": str(item.base_price_per_gram),
                            "gst_amount_per_gram": str(item.gst_amount_per_gram),
                            "rate_per_gram": str(item.rate_per_gram),
                            "previous": str(prev.rate_per_gram) if prev else None,
                        },
                    )
                    rates_created += 1
                    created_for_tenant += 1
                if created_for_tenant:
                    tenants_updated += 1

    log.info(
        "live rate sync: tenants=%s rates=%s skipped=%s failed_cities=%s",
        tenants_updated,
        rates_created,
        skipped,
        failed_cities,
    )
    return {
        "tenants": tenants_updated,
        "rates": rates_created,
        "skipped": skipped,
        "failed_cities": failed_cities,
    }


async def run_daily_rate_sync(hour: int) -> None:
    """Startup catch-up plus a daily loop at `hour`:00 local time."""
    await asyncio.sleep(2)
    try:
        await sync_live_rates()
    except Exception:
        log.exception("startup live rate sync failed")

    while True:
        current = local_now()
        next_run = current.replace(hour=hour, minute=0, second=0, microsecond=0)
        if next_run <= current:
            next_run += timedelta(days=1)
        await asyncio.sleep((next_run - current).total_seconds())
        try:
            await sync_live_rates()
        except Exception:
            log.exception("daily live rate sync failed")
