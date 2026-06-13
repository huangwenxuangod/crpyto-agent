from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from carry_agent.factor_research import FactorResearchAgent  # noqa: E402
from run_nautilus_backtest import load_candles, load_funding  # noqa: E402

load_dotenv(ROOT / ".env")


def main() -> None:
    spot = load_candles("spot").rename(
        columns={"close": "spot_close"}
    )[["timestamp", "spot_close"]]
    perpetual = load_candles("perp").rename(
        columns={
            "close": "perp_close",
            "volume": "perp_volume",
        }
    )[["timestamp", "perp_close", "perp_volume"]]
    funding = load_funding()[["timestamp", "rate"]].rename(
        columns={"rate": "funding_rate"}
    )
    funding["funding_rate"] = funding["funding_rate"].astype(float)
    for frame in (spot, perpetual, funding):
        frame["timestamp"] = pd.to_datetime(frame["timestamp"], unit="ms", utc=True)
    market = pd.merge_asof(
        perpetual.sort_values("timestamp"),
        spot.sort_values("timestamp"),
        on="timestamp",
        direction="nearest",
        tolerance=pd.Timedelta("2h"),
    )
    market = pd.merge_asof(
        market.sort_values("timestamp"),
        funding.sort_values("timestamp"),
        on="timestamp",
        direction="backward",
        tolerance=pd.Timedelta("8h"),
    ).dropna()
    report = FactorResearchAgent().discover(market)
    report["symbol"] = "LABUSDT"
    report["rows"] = len(market)
    output = ROOT / "data" / "research"
    output.mkdir(parents=True, exist_ok=True)
    path = output / "factor-agent-report.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report["selected_hypothesis"], indent=2))
    print(f"report={path}")


if __name__ == "__main__":
    main()
