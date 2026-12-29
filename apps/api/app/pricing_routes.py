"""Administrator-managed append-only pricing catalog."""

import re
from datetime import datetime, timezone
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import AwareDatetime, Field, StringConstraints, field_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.credentials import Admin, DB
from app.event_schemas import Label, Metadata, Provider
from app.models import PriceVersion

router = APIRouter(prefix="/api/v1/pricing", tags=["pricing"])
Rate = Annotated[Decimal, Field(
    ge=0, max_digits=24, decimal_places=12, allow_inf_nan=False,
)]
Source = Annotated[str, StringConstraints(
    strip_whitespace=True, min_length=1, max_length=500, strict=True,
)]


class PriceCreate(Metadata):
    provider: Provider
    model: Label
    effective_at: AwareDatetime
    input_usd_per_million: Rate
    output_usd_per_million: Rate
    cached_input_usd_per_million: Rate | None = None
    cache_write_5m_usd_per_million: Rate | None = None
    cache_write_1h_usd_per_million: Rate | None = None
    source: Source

    @field_validator("input_usd_per_million", "output_usd_per_million",
                     "cached_input_usd_per_million", "cache_write_5m_usd_per_million",
                     "cache_write_1h_usd_per_million", mode="before")
    @classmethod
    def decimal_string(cls, value):
        if value is not None and (
            not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,12})?", value)
        ):
            raise ValueError("Rates must be decimal strings")
        return value

    @field_validator("effective_at")
    @classmethod
    def normalize_utc(cls, value: datetime) -> datetime:
        try:
            return value.astimezone(timezone.utc)
        except OverflowError as error:
            raise ValueError("Timestamp outside UTC range") from error

    @field_validator("effective_at", mode="before")
    @classmethod
    def timestamp_string(cls, value):
        if not isinstance(value, str) or "T" not in value:
            raise ValueError("Effective time must be ISO 8601")
        return value


class PriceInfo(Metadata):
    id: UUID
    provider: str
    model: str
    effective_at: datetime
    input_usd_per_million: Decimal
    output_usd_per_million: Decimal
    cached_input_usd_per_million: Decimal | None
    cache_write_5m_usd_per_million: Decimal | None
    cache_write_1h_usd_per_million: Decimal | None
    source: str


def info(row: PriceVersion) -> PriceInfo:
    # Pydantic serializes Decimal values as exact JSON strings.
    return PriceInfo(
        id=row.id, provider=row.provider, model=row.model,
        effective_at=row.effective_at,
        input_usd_per_million=row.input_usd_per_million,
        output_usd_per_million=row.output_usd_per_million,
        cached_input_usd_per_million=row.cached_input_usd_per_million,
        cache_write_5m_usd_per_million=row.cache_write_5m_usd_per_million,
        cache_write_1h_usd_per_million=row.cache_write_1h_usd_per_million,
        source=row.source,
    )


@router.post("", status_code=201, response_model=PriceInfo)
def create_price(body: PriceCreate, admin: Admin, session: DB):
    row = session.scalar(insert(PriceVersion).values(
        **body.model_dump()
    ).on_conflict_do_nothing(
        index_elements=["provider", "model", "effective_at"]
    ).returning(PriceVersion))
    if row is None:
        raise HTTPException(409, "Price version already exists")
    result = info(row)
    session.commit()
    return result


@router.get("", response_model=list[PriceInfo])
def list_prices(
    admin: Admin, session: DB,
    provider: Provider | None = None, model: Label | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
):
    query = select(PriceVersion)
    if provider is not None:
        query = query.where(PriceVersion.provider == provider)
    if model is not None:
        query = query.where(PriceVersion.model == model)
    rows = session.scalars(query.order_by(
        PriceVersion.provider, PriceVersion.model, PriceVersion.effective_at.desc(),
        PriceVersion.id,
    ).offset(offset).limit(limit))
    return [info(row) for row in rows]
