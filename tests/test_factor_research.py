import numpy as np
import pandas as pd

from carry_agent.factor_research import FactorResearchAgent, build_factor_frame


def _market_frame(rows: int = 240) -> pd.DataFrame:
    rng = np.random.default_rng(7)
    timestamps = pd.date_range("2026-01-01", periods=rows, freq="h", tz="UTC")
    returns = rng.normal(0, 0.003, rows)
    perp = 10 * np.exp(np.cumsum(returns))
    spot = perp * (1 - rng.normal(0.001, 0.0005, rows))
    return pd.DataFrame(
        {
            "timestamp": timestamps,
            "spot_close": spot,
            "perp_close": perp,
            "perp_volume": rng.lognormal(12, 0.4, rows),
            "funding_rate": rng.normal(0.0001, 0.00005, rows),
        }
    )


def test_factor_registry_builds_many_candidates() -> None:
    factors, families = build_factor_frame(_market_frame())
    assert len(families) >= 50
    assert "forward_return" in factors


def test_agent_returns_constrained_hypotheses() -> None:
    report = FactorResearchAgent().discover(_market_frame())
    assert report["factor_count"] >= 50
    assert report["hypotheses"]
    assert len(report["hypotheses"][0]["factors"]) <= 4
