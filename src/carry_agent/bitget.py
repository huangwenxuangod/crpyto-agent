from typing import Any

import httpx

from .models import MarketSnapshot

BASE_URL = "https://api.bitget.com"


class BitgetPublicClient:
    def __init__(self, timeout: float = 20.0) -> None:
        self._client = httpx.Client(base_url=BASE_URL, timeout=timeout)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "BitgetPublicClient":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _get_data(self, path: str, params: dict[str, str] | None = None) -> Any:
        response = self._client.get(path, params=params)
        response.raise_for_status()
        payload = response.json()
        if payload.get("code") != "00000":
            raise RuntimeError(f"Bitget API error: {payload.get('code')} {payload.get('msg')}")
        return payload["data"]

    def market_snapshots(
        self,
        *,
        probe_depth: bool = True,
    ) -> list[MarketSnapshot]:
        spot = self._get_data("/api/v2/spot/market/tickers")
        perp = self._get_data(
            "/api/v2/mix/market/tickers",
            params={"productType": "USDT-FUTURES"},
        )
        funding = self._get_data(
            "/api/v2/mix/market/current-fund-rate",
            params={"productType": "USDT-FUTURES"},
        )
        contracts = self._get_data(
            "/api/v2/mix/market/contracts",
            params={"productType": "USDT-FUTURES"},
        )
        spot_by_symbol = {row["symbol"]: row for row in spot}
        funding_by_symbol = {row["symbol"]: row for row in funding}
        contracts_by_symbol = {row["symbol"]: row for row in contracts}
        snapshots: list[MarketSnapshot] = []

        for contract in perp:
            symbol = contract["symbol"]
            cash = spot_by_symbol.get(symbol)
            rate = funding_by_symbol.get(symbol)
            config = contracts_by_symbol.get(symbol)
            if not cash or not rate or not config:
                continue
            spot_price = _number(cash.get("lastPr"))
            perp_price = _number(contract.get("lastPr"))
            if spot_price <= 0 or perp_price <= 0:
                continue
            snapshot = MarketSnapshot(
                symbol=symbol,
                spot_price=spot_price,
                perp_price=perp_price,
                funding_rate=_number(rate.get("fundingRate")),
                spot_volume_usdt=_number(
                    cash.get("usdtVolume") or cash.get("quoteVolume")
                ),
                perp_volume_usdt=_number(contract.get("quoteVolume")),
                open_interest_usdt=(
                    _number(contract.get("holdingAmount")) * perp_price
                ),
                spot_spread_bps=_spread_bps(cash),
                perp_spread_bps=_spread_bps(contract),
                entry_depth_usdt=min(
                    _number(cash.get("askSz")) * _number(cash.get("askPr")),
                    _number(contract.get("bidSz"))
                    * _number(contract.get("bidPr")),
                ),
                funding_interval_hours=int(
                    _number(rate.get("fundingRateInterval")) or 8
                ),
                contract_status=str(config.get("symbolStatus") or ""),
                is_rwa=str(config.get("isRwa") or "").upper() == "YES",
            )
            if probe_depth and _needs_depth_probe(snapshot):
                entry_depth, exit_depth = self._pair_depth_usdt(snapshot)
                snapshot.entry_depth_usdt = entry_depth
                snapshot.exit_depth_usdt = exit_depth
            snapshots.append(snapshot)
        return snapshots

    def _pair_depth_usdt(self, snapshot: MarketSnapshot) -> tuple[float, float]:
        spot = self._get_data(
            "/api/v2/spot/market/orderbook",
            params={"symbol": snapshot.symbol, "type": "step0", "limit": "100"},
        )
        perpetual = self._get_data(
            "/api/v2/mix/market/orderbook",
            params={
                "symbol": snapshot.symbol,
                "productType": "USDT-FUTURES",
                "limit": "100",
            },
        )
        spot_middle = _book_middle(spot)
        perpetual_middle = _book_middle(perpetual)
        entry_spot_depth = _depth_within_bps(
            spot.get("asks") or [],
            spot_middle,
            25,
            side="ask",
        )
        entry_perpetual_depth = _depth_within_bps(
            perpetual.get("bids") or [],
            perpetual_middle,
            25,
            side="bid",
        )
        exit_spot_depth = _depth_within_bps(
            spot.get("bids") or [],
            spot_middle,
            25,
            side="bid",
        )
        exit_perpetual_depth = _depth_within_bps(
            perpetual.get("asks") or [],
            perpetual_middle,
            25,
            side="ask",
        )
        return (
            min(entry_spot_depth, entry_perpetual_depth),
            min(exit_spot_depth, exit_perpetual_depth),
        )


def _number(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _spread_bps(row: dict[str, Any]) -> float:
    bid = _number(row.get("bidPr"))
    ask = _number(row.get("askPr"))
    middle = (bid + ask) / 2
    return (ask - bid) / middle * 10_000 if middle > 0 else 10_000


def _needs_depth_probe(snapshot: MarketSnapshot) -> bool:
    return (
        snapshot.funding_rate > 0
        and snapshot.spot_volume_usdt >= 500_000
        and snapshot.perp_volume_usdt >= 2_000_000
        and snapshot.open_interest_usdt >= 2_000_000
        and max(snapshot.spot_spread_bps, snapshot.perp_spread_bps) <= 15
        and snapshot.contract_status == "normal"
        and not snapshot.is_rwa
    )


def _depth_within_bps(
    levels: list[list[str]],
    middle: float,
    bps: float,
    *,
    side: str,
) -> float:
    boundary = middle * (1 + bps / 10_000) if side == "ask" else middle * (
        1 - bps / 10_000
    )
    total = 0.0
    for price, quantity, *_ in levels:
        numeric_price = _number(price)
        within = numeric_price <= boundary if side == "ask" else numeric_price >= boundary
        if within:
            total += numeric_price * _number(quantity)
    return total


def _book_middle(book: dict[str, Any]) -> float:
    bids = book.get("bids") or []
    asks = book.get("asks") or []
    if not bids or not asks:
        return 0.0
    return (_number(bids[0][0]) + _number(asks[0][0])) / 2
