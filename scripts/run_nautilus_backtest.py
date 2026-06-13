from __future__ import annotations

import json
import time
from collections import deque
from decimal import Decimal
from pathlib import Path

import httpx
import pandas as pd
from nautilus_trader.backtest.config import BacktestEngineConfig
from nautilus_trader.backtest.engine import BacktestEngine
from nautilus_trader.config import LoggingConfig, StrategyConfig
from nautilus_trader.model.currencies import USDT
from nautilus_trader.model.data import Bar, BarType, FundingRateUpdate
from nautilus_trader.model.enums import AccountType, OmsType, OrderSide, TimeInForce
from nautilus_trader.model.identifiers import InstrumentId, Symbol, Venue
from nautilus_trader.model.instruments import CryptoPerpetual, CurrencyPair
from nautilus_trader.model.objects import Currency, Money, Price, Quantity
from nautilus_trader.trading.strategy import Strategy


BASE_URL = "https://api.bitget.com"
SYMBOL = "LABUSDT"
VENUE = Venue("BITGET")
SPOT_ID = InstrumentId.from_str(f"{SYMBOL}-SPOT.BITGET")
PERP_ID = InstrumentId.from_str(f"{SYMBOL}-PERP.BITGET")
SPOT_BAR_TYPE = BarType.from_str(f"{SPOT_ID}-1-HOUR-LAST-EXTERNAL")
PERP_BAR_TYPE = BarType.from_str(f"{PERP_ID}-1-HOUR-LAST-EXTERNAL")


class CarryStrategyConfig(StrategyConfig, frozen=True):
    notional_usdt: Decimal = Decimal("100")
    minimum_funding_rate: Decimal = Decimal("0.0001")
    maximum_adverse_basis: Decimal = Decimal("0.003")
    pool_lookback: int = 18
    minimum_positive_ratio: Decimal = Decimal("0.85")
    minimum_average_rate: Decimal = Decimal("0.00008")
    maximum_holding_payments: int = 24


class CarryStrategy(Strategy):
    def __init__(
        self,
        config: CarryStrategyConfig,
        funding_by_timestamp: dict[int, Decimal],
    ) -> None:
        super().__init__(config)
        self.funding_by_timestamp = funding_by_timestamp
        self.spot = None
        self.perp = None
        self.spot_bar = None
        self.perp_bar = None
        self.funding_history: deque[Decimal] = deque(maxlen=config.pool_lookback)
        self.current_rate = Decimal("0")
        self.opened_at_payments = 0
        self.payment_count = 0
        self.active = False
        self.pool_entries = 0
        self.pool_exits = 0
        self.funding_pnl = Decimal("0")

    def on_start(self) -> None:
        self.spot = self.cache.instrument(SPOT_ID)
        self.perp = self.cache.instrument(PERP_ID)
        if self.spot is None or self.perp is None:
            raise RuntimeError("instruments missing")
        self.subscribe_bars(SPOT_BAR_TYPE)
        self.subscribe_bars(PERP_BAR_TYPE)

    def on_bar(self, bar: Bar) -> None:
        if bar.bar_type == SPOT_BAR_TYPE:
            self.spot_bar = bar
            return
        if bar.bar_type != PERP_BAR_TYPE:
            return
        self.perp_bar = bar
        if self.spot_bar is None or self.spot_bar.ts_event != bar.ts_event:
            return

        spot_positions = self.cache.positions_open(instrument_id=SPOT_ID)
        perp_positions = self.cache.positions_open(instrument_id=PERP_ID)
        is_open = bool(spot_positions or perp_positions)
        rate = self.funding_by_timestamp.get(bar.ts_event)
        if rate is not None:
            self.current_rate = rate
            self.funding_history.append(rate)
            self.payment_count += 1
            if perp_positions:
                self.funding_pnl += self.config.notional_usdt * rate

        if len(self.funding_history) < self.config.pool_lookback:
            return

        positive_ratio = Decimal(
            sum(value > 0 for value in self.funding_history)
        ) / Decimal(len(self.funding_history))
        average_rate = sum(self.funding_history, Decimal("0")) / Decimal(
            len(self.funding_history)
        )
        spot_price = Decimal(str(self.spot_bar.close))
        perp_price = Decimal(str(self.perp_bar.close))
        basis = perp_price / spot_price - Decimal("1")
        should_be_active = (
            positive_ratio >= self.config.minimum_positive_ratio
            and average_rate >= self.config.minimum_average_rate
            and basis >= -self.config.maximum_adverse_basis
        )
        if should_be_active and not self.active:
            self.active = True
            self.pool_entries += 1
        elif not should_be_active and self.active:
            self.active = False
            self.pool_exits += 1

        recent = list(self.funding_history)[-3:]
        projected = min(recent) * Decimal("12")
        required = Decimal("0.0038") + max(Decimal("0"), -basis)

        if (
            not is_open
            and self.active
            and all(rate > 0 for rate in recent)
            and self.current_rate >= self.config.minimum_funding_rate
            and projected > required
        ):
            spot_qty = self.spot.make_qty(self.config.notional_usdt / spot_price)
            perp_qty = self.perp.make_qty(self.config.notional_usdt / perp_price)
            self.submit_order(
                self.order_factory.market(
                    SPOT_ID, OrderSide.BUY, spot_qty, TimeInForce.GTC
                )
            )
            self.submit_order(
                self.order_factory.market(
                    PERP_ID, OrderSide.SELL, perp_qty, TimeInForce.GTC
                )
            )
            self.opened_at_payments = self.payment_count
        elif is_open and (
            self.current_rate <= 0
            or not self.active
            or basis < -self.config.maximum_adverse_basis
            or self.payment_count - self.opened_at_payments
            >= self.config.maximum_holding_payments
        ):
            self.close_all_positions(SPOT_ID)
            self.close_all_positions(PERP_ID)

    def on_stop(self) -> None:
        self.close_all_positions(SPOT_ID)
        self.close_all_positions(PERP_ID)


def get_data(path: str, params: dict[str, str]) -> list:
    for attempt in range(4):
        try:
            response = httpx.get(
                f"{BASE_URL}{path}",
                params=params,
                timeout=30,
            )
            response.raise_for_status()
            payload = response.json()
            if payload["code"] != "00000":
                raise RuntimeError(payload)
            return payload["data"]
        except httpx.HTTPError:
            if attempt == 3:
                raise
            time.sleep(2**attempt)
    raise RuntimeError("unreachable")


def load_candles(market: str) -> pd.DataFrame:
    end = pd.Timestamp.now(tz="UTC")
    start = end - pd.Timedelta(days=30)
    if market == "spot":
        path = "/api/v2/spot/market/candles"
        params = {
            "symbol": SYMBOL,
            "granularity": "1h",
            "startTime": str(int(start.timestamp() * 1000)),
            "endTime": str(int(end.timestamp() * 1000)),
            "limit": "1000",
        }
    else:
        path = "/api/v2/mix/market/candles"
        params = {
            "symbol": SYMBOL,
            "productType": "USDT-FUTURES",
            "granularity": "1H",
            "startTime": str(int(start.timestamp() * 1000)),
            "endTime": str(int(end.timestamp() * 1000)),
            "limit": "1000",
        }
    rows = get_data(path, params)
    frame = pd.DataFrame(rows).iloc[:, :6]
    frame.columns = ["timestamp", "open", "high", "low", "close", "volume"]
    for column in frame.columns:
        frame[column] = pd.to_numeric(frame[column])
    return frame.sort_values("timestamp")


def load_funding() -> pd.DataFrame:
    rows = []
    for page in range(1, 6):
        batch = get_data(
            "/api/v2/mix/market/history-fund-rate",
            {
                "symbol": SYMBOL,
                "productType": "USDT-FUTURES",
                "pageSize": "100",
                "pageNo": str(page),
            },
        )
        rows.extend(batch)
        if len(batch) < 100:
            break
    frame = pd.DataFrame(rows)
    frame["timestamp"] = pd.to_numeric(frame["fundingTime"])
    frame["rate"] = frame["fundingRate"].map(Decimal)
    cutoff = int((pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=30)).timestamp() * 1000)
    return frame[frame["timestamp"] >= cutoff].sort_values("timestamp")


def make_instruments() -> tuple[CurrencyPair, CryptoPerpetual]:
    base = Currency.from_str("LAB")
    common = {
        "raw_symbol": Symbol(SYMBOL),
        "base_currency": base,
        "quote_currency": USDT,
        "price_precision": 6,
        "size_precision": 1,
        "price_increment": Price.from_str("0.000001"),
        "size_increment": Quantity.from_str("0.1"),
        "ts_event": 0,
        "ts_init": 0,
        "maker_fee": Decimal("0.001"),
        "taker_fee": Decimal("0.001"),
    }
    spot = CurrencyPair(instrument_id=SPOT_ID, **common)
    perp = CryptoPerpetual(
        instrument_id=PERP_ID,
        settlement_currency=USDT,
        is_inverse=False,
        lot_size=Quantity.from_str("0.1"),
        **{**common, "maker_fee": Decimal("0.0002"), "taker_fee": Decimal("0.0006")},
    )
    return spot, perp


def to_bars(frame: pd.DataFrame, bar_type: BarType) -> list[Bar]:
    return [
        Bar(
            bar_type=bar_type,
            open=Price.from_str(f"{row.open:.6f}"),
            high=Price.from_str(f"{row.high:.6f}"),
            low=Price.from_str(f"{row.low:.6f}"),
            close=Price.from_str(f"{row.close:.6f}"),
            volume=Quantity.from_str(f"{row.volume:.1f}"),
            ts_event=int(row.timestamp) * 1_000_000,
            ts_init=int(row.timestamp) * 1_000_000,
        )
        for row in frame.itertuples(index=False)
    ]


def main() -> None:
    spot_frame = load_candles("spot")
    perp_frame = load_candles("perp")
    funding_frame = load_funding()
    funding_by_timestamp = {
        int(row.timestamp) * 1_000_000: row.rate
        for row in funding_frame.itertuples(index=False)
    }
    funding_updates = [
        FundingRateUpdate(
            instrument_id=PERP_ID,
            rate=row.rate,
            interval=240,
            ts_event=int(row.timestamp) * 1_000_000,
            ts_init=int(row.timestamp) * 1_000_000,
        )
        for row in funding_frame.itertuples(index=False)
    ]

    engine = BacktestEngine(
        BacktestEngineConfig(
            logging=LoggingConfig(log_level="ERROR"),
        )
    )
    engine.add_venue(
        venue=VENUE,
        oms_type=OmsType.HEDGING,
        account_type=AccountType.MARGIN,
        starting_balances=[Money(10_000, USDT)],
        default_leverage=Decimal("1"),
    )
    spot, perp = make_instruments()
    engine.add_instrument(spot)
    engine.add_instrument(perp)
    engine.add_data(to_bars(spot_frame, SPOT_BAR_TYPE), sort=False)
    engine.add_data(to_bars(perp_frame, PERP_BAR_TYPE), sort=False)
    engine.add_data(funding_updates, sort=False)
    engine.sort_data()
    strategy = CarryStrategy(CarryStrategyConfig(), funding_by_timestamp)
    engine.add_strategy(strategy)
    engine.run()

    result = engine.get_result()
    account = engine.trader.generate_account_report(VENUE)
    fills = engine.trader.generate_fills_report()
    positions = engine.trader.generate_positions_report()
    execution_pnl = Decimal(str(result.stats_pnls["USDT"]["PnL (total)"]))
    net_pnl = execution_pnl + strategy.funding_pnl
    output = Path("data/backtests")
    output.mkdir(parents=True, exist_ok=True)
    account.to_csv(output / "nautilus-account.csv")
    fills.to_csv(output / "nautilus-fills.csv")
    positions.to_csv(output / "nautilus-positions.csv")
    summary = {
        "engine": "NautilusTrader 1.228.0",
        "symbol": SYMBOL,
        "bars": min(len(spot_frame), len(perp_frame)),
        "funding_updates": len(funding_updates),
        "pool_entries": strategy.pool_entries,
        "pool_exits": strategy.pool_exits,
        "orders": int(result.total_orders),
        "positions": int(result.total_positions),
        "execution_pnl_usdt": execution_pnl,
        "funding_pnl_usdt": strategy.funding_pnl,
        "net_pnl_usdt": net_pnl,
        "net_return_pct": net_pnl / Decimal("10000") * Decimal("100"),
        "stats_pnls": result.stats_pnls,
        "stats_returns": result.stats_returns,
    }
    (output / "nautilus-summary.json").write_text(
        json.dumps(summary, indent=2, default=str),
        encoding="utf-8",
    )
    print(json.dumps(summary, indent=2, default=str))
    engine.dispose()


if __name__ == "__main__":
    main()
