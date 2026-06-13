from carry_agent.config import Settings
from carry_agent.models import Decision, MarketSnapshot, PoolStatus
from carry_agent.strategy import FundingCarryStrategy


def test_rejects_negative_funding() -> None:
    strategy = FundingCarryStrategy(Settings())
    opportunity = strategy.evaluate(
        MarketSnapshot(
            symbol="CHZUSDT",
            spot_price=1,
            perp_price=1,
            funding_rate=-0.0001,
            spot_volume_usdt=2_000_000,
            perp_volume_usdt=20_000_000,
            open_interest_usdt=5_000_000,
            entry_depth_usdt=5_000,
        )
    )
    assert opportunity.decision == Decision.REJECT


def test_accepts_liquid_positive_carry_when_cost_threshold_is_lowered() -> None:
    settings = Settings(
        min_funding_rate=0.0001,
        estimated_round_trip_cost_pct=0.01,
        expected_funding_payments=3,
        funding_persistence_factor=0.5,
    )
    opportunity = FundingCarryStrategy(settings).evaluate(
        MarketSnapshot(
            symbol="ALPHAUSDT",
            spot_price=100,
            perp_price=100.1,
            funding_rate=0.0005,
            spot_volume_usdt=20_000_000,
            perp_volume_usdt=200_000_000,
            open_interest_usdt=20_000_000,
            entry_depth_usdt=5_000,
        )
    )
    assert opportunity.decision == Decision.ENTER
    assert opportunity.pool_status == PoolStatus.ACTIVE


def test_rejects_wide_basis() -> None:
    opportunity = FundingCarryStrategy(Settings()).evaluate(
        MarketSnapshot(
            symbol="TESTUSDT",
            spot_price=100,
            perp_price=103,
            funding_rate=0.001,
            spot_volume_usdt=20_000_000,
            perp_volume_usdt=200_000_000,
            open_interest_usdt=20_000_000,
            entry_depth_usdt=5_000,
        )
    )
    assert opportunity.decision == Decision.REJECT


def test_keeps_temporarily_untradeable_symbol_in_watch_pool() -> None:
    opportunity = FundingCarryStrategy(Settings()).evaluate(
        MarketSnapshot(
            symbol="THINUSDT",
            spot_price=1,
            perp_price=1,
            funding_rate=0.001,
            spot_volume_usdt=600_000,
            perp_volume_usdt=3_000_000,
            open_interest_usdt=3_000_000,
            spot_spread_bps=25,
            perp_spread_bps=5,
            entry_depth_usdt=5_000,
        )
    )
    assert opportunity.pool_status == PoolStatus.WATCH
    assert opportunity.decision == Decision.REJECT


def test_excludes_rwa_contract() -> None:
    opportunity = FundingCarryStrategy(Settings()).evaluate(
        MarketSnapshot(
            symbol="RWAUSDT",
            spot_price=1,
            perp_price=1,
            funding_rate=0.001,
            spot_volume_usdt=2_000_000,
            perp_volume_usdt=10_000_000,
            open_interest_usdt=5_000_000,
            entry_depth_usdt=5_000,
            is_rwa=True,
        )
    )
    assert opportunity.pool_status == PoolStatus.EXCLUDED
