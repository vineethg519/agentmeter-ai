"""Add nullable cache write accounting; preserve historical usage and costs."""
from alembic import op
import sqlalchemy as sa

revision = "0002_cache_writes"
down_revision = "0001_telemetry"
branch_labels = None
depends_on = None


def upgrade():
    for ttl in ("5m", "1h"):
        op.add_column("usage", sa.Column(f"cache_write_{ttl}_tokens", sa.BigInteger()))
        op.add_column("price_versions", sa.Column(
            f"cache_write_{ttl}_usd_per_million", sa.Numeric(24, 12)))
    op.create_check_constraint(op.f("ck_usage_cache_write_nonnegative"), "usage",
                               "cache_write_5m_tokens >= 0 AND cache_write_1h_tokens >= 0")
    op.create_check_constraint(op.f("ck_price_versions_cache_write_nonnegative"),
                               "price_versions", "cache_write_5m_usd_per_million >= 0 AND "
                               "cache_write_1h_usd_per_million >= 0")


def downgrade():
    # Downgrade loses the new breakdown columns; existing historical costs remain.
    op.drop_constraint(op.f("ck_usage_cache_write_nonnegative"), "usage", type_="check")
    op.drop_constraint(op.f("ck_price_versions_cache_write_nonnegative"),
                       "price_versions", type_="check")
    for ttl in ("5m", "1h"):
        op.drop_column("usage", f"cache_write_{ttl}_tokens")
        op.drop_column("price_versions", f"cache_write_{ttl}_usd_per_million")
