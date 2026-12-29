"""Versioned token pricing; no floats or implicit missing-token defaults."""

from datetime import datetime
from decimal import ROUND_HALF_EVEN, Decimal, localcontext

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import PriceVersion

MILLION = Decimal(1_000_000)
QUANTUM = Decimal("0.000000000001")
MAX_COST = Decimal("999999999999.999999999999")


def resolve_price(
    session: Session, provider: str, model: str, occurred_at: datetime,
) -> PriceVersion | None:
    return session.scalar(select(PriceVersion).where(
        PriceVersion.provider == provider,
        PriceVersion.model == model,
        PriceVersion.effective_at <= occurred_at,
    ).order_by(PriceVersion.effective_at.desc()).limit(1))


def estimate_cost(
    price: PriceVersion | None,
    input_tokens: int | None,
    output_tokens: int | None,
    cached_input_tokens: int | None,
) -> Decimal | None:
    """Input includes cached input; cached count must be explicitly known.

    Only normalized input/output/cached-read token billing is supported.
    Unknown counts, unsupported splits and unrepresentable totals stay unknown.
    """
    if price is None or input_tokens is None or output_tokens is None:
        return None
    if min(input_tokens, output_tokens) < 0:
        return None
    if cached_input_tokens is None:
        # No ambiguity if zero input or both rates are identical.
        if input_tokens == 0 or price.cached_input_usd_per_million == price.input_usd_per_million:
            cached_input_tokens = 0
        else:
            return None
    if not 0 <= cached_input_tokens <= input_tokens:
        return None
    cached_rate = price.cached_input_usd_per_million
    if cached_input_tokens and cached_rate is None:
        return None
    with localcontext() as ctx:
        # Numeric(24,12) rates times signed bigint counts require > 43 digits.
        ctx.prec = 64
        total = (
            Decimal(input_tokens - cached_input_tokens) * price.input_usd_per_million
            + Decimal(output_tokens) * price.output_usd_per_million
            + Decimal(cached_input_tokens) * (cached_rate or Decimal(0))
        ) / MILLION
        rounded = total.quantize(QUANTUM, rounding=ROUND_HALF_EVEN)
        if rounded < 0 or rounded > MAX_COST:
            return None
        return rounded
