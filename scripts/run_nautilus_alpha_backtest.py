from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path

import pandas as pd
from nautilus_trader.backtest.config import BacktestEngineConfig
from nautilus_trader.backtest.engine import BacktestEngine
from nautilus_trader.config import LoggingConfig, StrategyConfig
from nautilus_trader.model.enums import AccountType, OmsType, OrderSide, TimeInForce
from nautilus_trader.model.identifiers import Venue
from nautilus_trader.model.objects import Money
from nautilus_trader.trading.strategy import Strategy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from carry_agent.factor_research import build_factor_frame
from run_nautilus_backtest import (
    PERP_BAR_TYPE,
    PERP_ID,
    SYMBOL,
    USDT,
    load_candles,
    load_funding,
    make_instruments,
    to_bars,
)


class AlphaStrategyConfig(StrategyConfig, frozen=True):
    notional_usdt: Decimal = Decimal("100")
    holding_hours: int = 4


class AlphaStrategy(Strategy):
    def __init__(
        self,
        config: AlphaStrategyConfig,
        signals: dict[int, str],
        funding: dict[int, Decimal],
    ) -> None:
        super().__init__(config)
        self.signals = signals
        self.funding = funding
        self.instrument = None
        self.opened_at_ns = 0
        self.open_side = ""
        self.funding_pnl = Decimal("0")

    def on_start(self) -> None:
        self.instrument = self.cache.instrument(PERP_ID)
        if self.instrument is None:
            raise RuntimeError("perpetual instrument missing")
        self.subscribe_bars(PERP_BAR_TYPE)

    def on_bar(self, bar) -> None:
        positions = self.cache.positions_open(instrument_id=PERP_ID)
        if positions:
            rate = self.funding.get(bar.ts_event)
            if rate is not None:
                sign = Decimal("1") if self.open_side == "short" else Decimal("-1")
                self.funding_pnl += self.config.notional_usdt * rate * sign
            held_ns = bar.ts_event - self.opened_at_ns
            if held_ns >= self.config.holding_hours * 3_600_000_000_000:
                self.close_all_positions(PERP_ID)
                self.open_side = ""
            return

        side = self.signals.get(bar.ts_event)
        if not side:
            return
        price = Decimal(str(bar.close))
        quantity = self.instrument.make_qty(self.config.notional_usdt / price)
        order_side = OrderSide.SELL if side == "short" else OrderSide.BUY
        self.submit_order(
            self.order_factory.market(
                PERP_ID,
                order_side,
                quantity,
                TimeInForce.GTC,
            )
        )
        self.opened_at_ns = bar.ts_event
        self.open_side = side

    def on_stop(self) -> None:
        self.close_all_positions(PERP_ID)


def prepare_signals() -> tuple[pd.DataFrame, dict[int, str], dict[int, Decimal], dict]:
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
        frame["timestamp"] = pd.to_datetime(
            frame["timestamp"], unit="ms", utc=True
        )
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

    research = json.loads(
        Path("data/research/factor-agent-report.json").read_text(encoding="utf-8")
    )
    hypothesis = research["selected_hypothesis"]
    factors, _ = build_factor_frame(market)
    names = hypothesis["factors"]
    weights = hypothesis["weights"]
    normalized = pd.DataFrame(index=factors.index)
    for name in names:
        mean = factors[name].rolling(48).mean()
        std = factors[name].rolling(48).std().replace(0, pd.NA)
        normalized[name] = (factors[name] - mean) / std
    normalized["signal"] = sum(
        normalized[name] * weight for name, weight in zip(names, weights)
    )
    clean = normalized["signal"].dropna()
    calibration_end = int(len(clean) * 0.8)
    calibration = clean.iloc[:calibration_end]
    holdout = clean.iloc[calibration_end:]
    upper = calibration.quantile(hypothesis["entry_quantile"])
    lower = calibration.quantile(1 - hypothesis["entry_quantile"])
    selected = (
        holdout[holdout <= lower]
        if hypothesis["direction"] == "short"
        else holdout[holdout >= upper]
    )
    signals = {
        int(timestamp.timestamp() * 1_000_000_000): hypothesis["direction"]
        for timestamp in selected.index
    }
    funding_map = {
        int(row.timestamp.timestamp() * 1_000_000_000): Decimal(
            str(row.funding_rate)
        )
        for row in funding.itertuples(index=False)
    }
    holdout_start = holdout.index.min()
    perp_bars = load_candles("perp")
    perp_bars["datetime"] = pd.to_datetime(
        perp_bars["timestamp"], unit="ms", utc=True
    )
    perp_bars = perp_bars[perp_bars["datetime"] >= holdout_start]
    return perp_bars, signals, funding_map, hypothesis


def main() -> None:
    bars_frame, signals, funding, hypothesis = prepare_signals()
    engine = BacktestEngine(
        BacktestEngineConfig(logging=LoggingConfig(log_level="ERROR"))
    )
    venue = Venue("BITGET")
    engine.add_venue(
        venue=venue,
        oms_type=OmsType.HEDGING,
        account_type=AccountType.MARGIN,
        starting_balances=[Money(10_000, USDT)],
        default_leverage=Decimal("1"),
    )
    _, perpetual = make_instruments()
    engine.add_instrument(perpetual)
    engine.add_data(to_bars(bars_frame, PERP_BAR_TYPE))
    strategy = AlphaStrategy(AlphaStrategyConfig(), signals, funding)
    engine.add_strategy(strategy)
    engine.run()

    result = engine.get_result()
    execution_pnl = Decimal(str(result.stats_pnls["USDT"]["PnL (total)"]))
    net_pnl = execution_pnl + strategy.funding_pnl
    profit_factor = result.stats_returns["Profit Factor"]
    risk_gates = [
        {
            "gate": "market",
            "passed": len(bars_frame) >= 100,
            "reason": f"{len(bars_frame)} holdout bars available",
        },
        {
            "gate": "alpha",
            "passed": bool(hypothesis["accepted"]),
            "reason": "validation stability and 2x cost hurdle",
        },
        {
            "gate": "execution",
            "passed": bool(net_pnl > 0 and profit_factor > 1.2),
            "reason": f"net_pnl={net_pnl}, profit_factor={profit_factor:.2f}",
        },
        {
            "gate": "portfolio",
            "passed": True,
            "reason": "100 USDT notional within 10,000 USDT paper account cap",
        },
    ]
    output = Path("data/backtests")
    output.mkdir(parents=True, exist_ok=True)
    engine.trader.generate_account_report(venue).to_csv(
        output / "alpha-account.csv"
    )
    engine.trader.generate_fills_report().to_csv(output / "alpha-fills.csv")
    engine.trader.generate_positions_report().to_csv(
        output / "alpha-positions.csv"
    )
    summary = {
        "engine": "NautilusTrader 1.228.0",
        "symbol": SYMBOL,
        "hypothesis": hypothesis,
        "holdout_bars": len(bars_frame),
        "candidate_signals": len(signals),
        "orders": int(result.total_orders),
        "positions": int(result.total_positions),
        "execution_pnl_usdt": execution_pnl,
        "funding_pnl_usdt": strategy.funding_pnl,
        "net_pnl_usdt": net_pnl,
        "net_return_on_strategy_capital_pct": net_pnl / Decimal("100") * 100,
        "risk_gates": risk_gates,
        "stats_pnls": result.stats_pnls,
        "stats_returns": result.stats_returns,
    }
    (output / "alpha-summary.json").write_text(
        json.dumps(summary, indent=2, default=str),
        encoding="utf-8",
    )
    print(json.dumps(summary, indent=2, default=str))
    engine.dispose()


if __name__ == "__main__":
    main()
