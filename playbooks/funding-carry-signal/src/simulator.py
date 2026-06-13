from dataclasses import dataclass
from typing import Any

import pandas as pd


@dataclass
class CarryConfig:
    notional: float
    minimum_funding_rate: float
    persistence_lookback: int
    expected_payments: int
    spot_fee_rate: float
    perpetual_fee_rate: float
    round_trip_slippage_rate: float
    safety_margin_rate: float
    maximum_holding_payments: int
    maximum_adverse_basis_rate: float
    pool_lookback: int
    minimum_positive_ratio: float
    minimum_average_funding_rate: float

    @property
    def round_trip_fee_rate(self) -> float:
        return 2.0 * (self.spot_fee_rate + self.perpetual_fee_rate)

    @property
    def required_edge_rate(self) -> float:
        return (
            self.round_trip_fee_rate
            + self.round_trip_slippage_rate
            + self.safety_margin_rate
        )


def to_frame(value: Any) -> pd.DataFrame:
    if isinstance(value, pd.DataFrame):
        return value.copy()
    if hasattr(value, "to_dataframe"):
        return value.to_dataframe()
    if hasattr(value, "to_records"):
        return pd.DataFrame(value.to_records())
    if hasattr(value, "to_dict"):
        raw = value.to_dict()
        return pd.DataFrame(raw if isinstance(raw, list) else [raw])
    return pd.DataFrame(value)


def normalize_prices(value: Any, prefix: str) -> pd.DataFrame:
    frame = to_frame(value)
    timestamp = _first_column(frame, ("date", "timestamp", "time", "datetime"))
    close = _first_column(frame, ("close", "price", "value"))
    normalized = frame[[timestamp, close]].copy()
    normalized[timestamp] = _to_datetime(normalized[timestamp])
    normalized[close] = pd.to_numeric(normalized[close], errors="coerce")
    return (
        normalized.dropna()
        .drop_duplicates(timestamp)
        .sort_values(timestamp)
        .rename(columns={timestamp: "timestamp", close: f"{prefix}_close"})
    )


def normalize_funding(value: Any) -> pd.DataFrame:
    frame = to_frame(value)
    timestamp = _first_column(frame, ("timestamp", "date", "time", "datetime"))
    rate = _first_column(
        frame,
        ("funding_rate", "fundingRate", "rate", "funding"),
    )
    normalized = frame[[timestamp, rate]].copy()
    normalized[timestamp] = _to_datetime(normalized[timestamp])
    normalized[rate] = pd.to_numeric(normalized[rate], errors="coerce")
    return (
        normalized.dropna()
        .drop_duplicates(timestamp)
        .sort_values(timestamp)
        .rename(columns={timestamp: "timestamp", rate: "funding_rate"})
    )


def simulate_symbol(
    symbol: str,
    spot_data: Any,
    perpetual_data: Any,
    funding_data: Any,
    config: CarryConfig,
) -> tuple[dict[str, Any], pd.DataFrame]:
    spot = normalize_prices(spot_data, "spot")
    perpetual = normalize_prices(perpetual_data, "perpetual")
    funding = normalize_funding(funding_data)
    prices = pd.merge_asof(
        spot,
        perpetual,
        on="timestamp",
        direction="nearest",
        tolerance=pd.Timedelta("2h"),
    ).dropna()
    events = pd.merge_asof(
        funding,
        prices,
        on="timestamp",
        direction="backward",
        tolerance=pd.Timedelta("8h"),
    ).dropna()
    if len(events) < config.persistence_lookback + 2:
        raise ValueError(f"{symbol}: insufficient aligned funding events")

    cash = 0.0
    position: dict[str, float] | None = None
    funding_history: list[float] = []
    trades: list[dict[str, Any]] = []
    curve: list[dict[str, Any]] = []
    rejected = 0
    pool_status = "watch"
    pool_entries = 0
    pool_exits = 0
    active_events = 0
    status_events: list[dict[str, Any]] = []

    event_rows = list(events.itertuples(index=False))
    for index, row in enumerate(event_rows):
        is_last_event = index == len(event_rows) - 1
        spot_price = float(row.spot_close)
        perpetual_price = float(row.perpetual_close)
        rate = float(row.funding_rate)
        basis = perpetual_price / spot_price - 1.0
        funding_history.append(rate)
        pool_window = funding_history[-config.pool_lookback :]
        positive_ratio = (
            sum(item > 0 for item in pool_window) / len(pool_window)
            if pool_window
            else 0.0
        )
        average_rate = (
            sum(pool_window) / len(pool_window) if pool_window else 0.0
        )
        enough_history = len(pool_window) == config.pool_lookback
        should_be_active = (
            enough_history
            and positive_ratio >= config.minimum_positive_ratio
            and average_rate >= config.minimum_average_funding_rate
            and basis >= -config.maximum_adverse_basis_rate
        )
        next_pool_status = "active" if should_be_active else "watch"
        if next_pool_status != pool_status:
            if next_pool_status == "active":
                pool_entries += 1
            else:
                pool_exits += 1
            status_events.append(
                {
                    "timestamp": row.timestamp,
                    "from": pool_status,
                    "to": next_pool_status,
                    "positive_ratio": positive_ratio,
                    "average_funding_rate": average_rate,
                    "basis": basis,
                }
            )
            pool_status = next_pool_status
        if pool_status == "active":
            active_events += 1

        if position is None and not is_last_event and pool_status == "active":
            recent = funding_history[-config.persistence_lookback :]
            persistence_ok = len(recent) == config.persistence_lookback and all(
                item > 0 for item in recent
            )
            conservative_rate = min(recent) if recent else 0.0
            projected_funding = conservative_rate * config.expected_payments
            adverse_basis = max(0.0, -basis)
            required = config.required_edge_rate + adverse_basis
            if (
                rate >= config.minimum_funding_rate
                and persistence_ok
                and basis >= -config.maximum_adverse_basis_rate
                and projected_funding > required
            ):
                quantity = config.notional / spot_price
                position = {
                    "entry_spot": spot_price,
                    "entry_perpetual": perpetual_price,
                    "quantity": quantity,
                    "funding_pnl": 0.0,
                    "payments": 0.0,
                    "entry_basis": basis,
                }
            else:
                rejected += 1
        elif position is not None:
            position["funding_pnl"] += config.notional * rate
            position["payments"] += 1
            should_close = (
                rate <= 0
                or pool_status != "active"
                or basis < -config.maximum_adverse_basis_rate
                or position["payments"] >= config.maximum_holding_payments
                or is_last_event
            )
            if should_close:
                spot_pnl = position["quantity"] * (spot_price - position["entry_spot"])
                perpetual_pnl = position["quantity"] * (
                    position["entry_perpetual"] - perpetual_price
                )
                close_cost = config.notional * (
                    config.round_trip_fee_rate
                    + config.round_trip_slippage_rate
                )
                trade_pnl = (
                    spot_pnl
                    + perpetual_pnl
                    + position["funding_pnl"]
                    - close_cost
                )
                cash += trade_pnl
                trades.append(
                    {
                        "symbol": symbol,
                        "pnl": trade_pnl,
                        "funding_pnl": position["funding_pnl"],
                        "spot_pnl": spot_pnl,
                        "perpetual_pnl": perpetual_pnl,
                        "payments": int(position["payments"]),
                        "entry_basis": position["entry_basis"],
                        "exit_basis": basis,
                    }
                )
                position = None

        curve.append(
            {
                "timestamp": row.timestamp,
                "value": config.notional + cash,
                "nav": 1.0 + cash / config.notional,
            }
        )

    wins = sum(trade["pnl"] > 0 for trade in trades)
    total_pnl = sum(trade["pnl"] for trade in trades)
    return (
        {
            "symbol": symbol,
            "total_pnl": total_pnl,
            "return_pct": total_pnl / config.notional * 100.0,
            "total_trades": len(trades),
            "win_rate": wins / len(trades) if trades else 0.0,
            "funding_events": len(events),
            "rejected_events": rejected,
            "open_position_at_end": position is not None,
            "final_pool_status": pool_status,
            "pool_entries": pool_entries,
            "pool_exits": pool_exits,
            "active_events": active_events,
            "active_event_ratio": active_events / len(events),
            "pool_status_events": status_events,
            "trades": trades,
        },
        pd.DataFrame(curve),
    )


def _first_column(frame: pd.DataFrame, candidates: tuple[str, ...]) -> str:
    lower = {str(column).lower(): str(column) for column in frame.columns}
    for candidate in candidates:
        if candidate.lower() in lower:
            return lower[candidate.lower()]
    raise ValueError(
        f"required column not found; candidates={candidates}, columns={list(frame.columns)}"
    )


def _to_datetime(series: pd.Series) -> pd.Series:
    numeric = pd.to_numeric(series, errors="coerce")
    if numeric.notna().all() and not numeric.empty:
        magnitude = float(numeric.abs().median())
        if magnitude >= 1e17:
            converted = pd.to_datetime(numeric, unit="ns", utc=True)
        elif magnitude >= 1e14:
            converted = pd.to_datetime(numeric, unit="us", utc=True)
        elif magnitude >= 1e11:
            converted = pd.to_datetime(numeric, unit="ms", utc=True)
        elif magnitude >= 1e9:
            converted = pd.to_datetime(numeric, unit="s", utc=True)
        else:
            converted = pd.to_datetime(series, utc=True, errors="coerce")
    else:
        converted = pd.to_datetime(series, utc=True, errors="coerce")
    return converted.astype("datetime64[ns, UTC]")
