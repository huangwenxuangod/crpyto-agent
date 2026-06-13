import math
from pathlib import Path
from typing import Any

import pandas as pd
from getagent import data, runtime

from .simulator import (
    CarryConfig,
    simulate_symbol,
)


def _finite(value: Any) -> Any:
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _signal_summary(result: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value
        for key, value in result.items()
        if key not in {"trades", "pool_status_events"}
    }


def _bundled_funding(symbol: str, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    path = Path(__file__).resolve().parent / "bitget_funding.csv"
    frame = pd.read_csv(path)
    frame = frame[frame["symbol"] == symbol].copy()
    frame["timestamp"] = pd.to_datetime(frame["timestamp"], utc=True)
    return frame[
        (frame["timestamp"] >= start) & (frame["timestamp"] <= end)
    ][["timestamp", "funding_rate"]]


def run() -> None:
    config = runtime.manifest.get("strategy_config", {}) or {}
    symbols = config.get("trading_symbols") or ["SKYAIUSDT"]
    carry = CarryConfig(
        notional=float(config.get("notional_per_pair", 100)),
        minimum_funding_rate=float(config.get("minimum_funding_rate", 0.0001)),
        persistence_lookback=int(config.get("persistence_lookback", 3)),
        expected_payments=int(config.get("expected_payments", 12)),
        spot_fee_rate=float(config.get("spot_fee_rate", 0.001)),
        perpetual_fee_rate=float(config.get("perpetual_fee_rate", 0.0002)),
        round_trip_slippage_rate=float(
            config.get("round_trip_slippage_rate", 0.0004)
        ),
        safety_margin_rate=float(config.get("safety_margin_rate", 0.001)),
        maximum_holding_payments=int(
            config.get("maximum_holding_payments", 24)
        ),
        maximum_adverse_basis_rate=float(
            config.get("maximum_adverse_basis_rate", 0.003)
        ),
        pool_lookback=int(config.get("pool_lookback", 18)),
        minimum_positive_ratio=float(
            config.get("minimum_positive_ratio", 0.85)
        ),
        minimum_average_funding_rate=float(
            config.get("minimum_average_funding_rate", 0.00008)
        ),
    )
    spec = runtime.backtest_spec or {}
    execution = spec.get("execution", {})
    end = pd.Timestamp(execution.get("end", pd.Timestamp.now(tz="UTC")))
    start = pd.Timestamp(
        execution.get("start", end - pd.Timedelta(days=30))
    )
    start_ms = int(start.timestamp() * 1000)
    end_ms = int(end.timestamp() * 1000)

    results: list[dict[str, Any]] = []
    curves: list[pd.DataFrame] = []
    skipped: dict[str, str] = {}
    for symbol in symbols:
        base_symbol = symbol.removesuffix("USDT")
        try:
            spot = data.crypto.spot.kline(
                symbol=symbol,
                exchange="bitget",
                interval="1h",
                start_time=start_ms,
                end_time=end_ms,
                limit=1000,
            )
            spot = data.to_dataframe(spot)
            perpetual = data.crypto.futures.kline(
                symbol=symbol,
                exchange="bitget",
                interval="1h",
                start_time=start_ms,
                end_time=end_ms,
                limit=1000,
            )
            perpetual = data.to_dataframe(perpetual)
            try:
                funding = data.crypto.futures.funding_rate(
                    symbol=base_symbol,
                    exchange="bitget",
                    interval="4h",
                    start_time=start_ms,
                    end_time=end_ms,
                    limit=200,
                )
                funding = data.to_dataframe(funding)
            except Exception:
                funding = _bundled_funding(symbol, start, end)
            result, curve = simulate_symbol(
                symbol,
                spot,
                perpetual,
                funding,
                carry,
            )
            results.append(result)
            curve = curve.rename(
                columns={
                    "value": f"{symbol}_value",
                    "nav": f"{symbol}_nav",
                }
            )
            curves.append(curve)
        except Exception as exc:
            skipped[symbol] = f"{type(exc).__name__}: {exc}"

    if not results:
        runtime.emit_signal(
            action="watch",
            symbol="PORTFOLIO",
            confidence=0.0,
            metrics={"symbols_loaded": 0},
            meta={"skipped": skipped},
        )
        return

    merged = curves[0]
    for curve in curves[1:]:
        merged = pd.merge(merged, curve, on="timestamp", how="outer")
    merged = merged.sort_values("timestamp").ffill().fillna(carry.notional)
    value_columns = [column for column in merged.columns if column.endswith("_value")]
    initial_capital = carry.notional * len(value_columns)
    merged["value"] = merged[value_columns].sum(axis=1)
    merged["nav"] = merged["value"] / initial_capital

    total_pnl = sum(float(result["total_pnl"]) for result in results)
    returns = merged["nav"].pct_change().dropna()
    sharpe = 0.0
    if not returns.empty and float(returns.std()) > 0:
        sharpe = float(returns.mean() / returns.std() * math.sqrt(365 * 6))
    drawdown = merged["nav"] / merged["nav"].cummax() - 1.0
    total_trades = sum(int(result["total_trades"]) for result in results)
    wins = sum(
        sum(trade["pnl"] > 0 for trade in result["trades"])
        for result in results
    )
    metrics = {
        "metrics_basis": "strategy",
        "starting_balance": initial_capital,
        "net_pnl": total_pnl,
        "total_return_pct": total_pnl / initial_capital * 100.0,
        "max_drawdown_pct": abs(float(drawdown.min())) * 100.0,
        "sharpe_ratio": _finite(sharpe),
        "win_rate": wins / total_trades if total_trades else 0.0,
        "total_trades": total_trades,
        "symbols_requested": len(symbols),
        "symbols_loaded": len(results),
        "active_pool_symbols": sum(
            result["final_pool_status"] == "active" for result in results
        ),
        "pool_entries": sum(int(result["pool_entries"]) for result in results),
        "pool_exits": sum(int(result["pool_exits"]) for result in results),
    }
    best = max(results, key=lambda item: item["return_pct"])
    signal_results = [_signal_summary(result) for result in results]
    runtime.emit_signal(
        action="short" if total_pnl > 0 else "hold",
        symbol=best["symbol"],
        confidence=min(1.0, max(0.0, best["win_rate"])),
        metrics=metrics,
        meta={
            "best_symbol": best["symbol"],
            "best_symbol_return_pct": best["return_pct"],
            "per_symbol": signal_results,
            "skipped": skipped,
        },
    )


if __name__ == "__main__":
    run()
