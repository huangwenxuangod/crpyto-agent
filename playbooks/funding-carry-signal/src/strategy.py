from decimal import Decimal
from typing import Optional

from nautilus_trader.config import StrategyConfig
from nautilus_trader.model.data import Bar, BarType
from nautilus_trader.model.enums import OrderSide, TimeInForce
from nautilus_trader.model.identifiers import InstrumentId
from nautilus_trader.model.instruments import Instrument
from nautilus_trader.model.objects import Quantity
from nautilus_trader.trading.strategy import Strategy


class CarryCompatibilityStrategyConfig(StrategyConfig):
    instrument_id: Optional[InstrumentId] = None
    bar_type: Optional[BarType] = None
    instrument_ids: tuple[InstrumentId, ...] = ()
    bar_types: tuple[BarType, ...] = ()
    trade_size: str = "1.0"
    minimum_funding_rate: float = 0.0001
    maximum_adverse_basis_rate: float = 0.003


class CarryCompatibilityStrategy(Strategy):
    def __init__(self, config: CarryCompatibilityStrategyConfig) -> None:
        super().__init__(config)
        self.cfg = config
        self.feature_frames = {}
        self._row_indexes: dict[str, int] = {}
        self._positions: dict[str, str] = {}
        self._instruments: dict[str, Instrument] = {}

    def set_feature_frames(self, feature_frames) -> None:
        self.feature_frames = feature_frames

    def on_start(self) -> None:
        bar_types = self.cfg.bar_types or (
            (self.cfg.bar_type,) if self.cfg.bar_type is not None else ()
        )
        if not bar_types:
            raise RuntimeError("at least one bar type must be set")
        for bar_type in bar_types:
            instrument_id = bar_type.instrument_id
            instrument = self.cache.instrument(instrument_id)
            if instrument is None:
                raise RuntimeError(f"instrument not found: {instrument_id}")
            key = str(instrument_id)
            self._instruments[key] = instrument
            self._row_indexes[key] = 0
            self._positions[key] = "NONE"
            self.subscribe_bars(bar_type)

    def on_bar(self, bar: Bar) -> None:
        instrument_id = bar.bar_type.instrument_id
        key = str(instrument_id)
        frame = self.feature_frames.get(key)
        if frame is None:
            return
        index = self._row_indexes.get(key, 0)
        if index >= len(frame):
            return
        row = frame.iloc[index]
        self._row_indexes[key] = index + 1

        funding_rate = float(row.get("funding_rate", 0.0))
        spot_close = float(row.get("spot_close", 0.0))
        perpetual_close = float(bar.close)
        if spot_close <= 0:
            return
        basis = perpetual_close / spot_close - 1.0
        state = self._positions.get(key, "NONE")
        should_open = (
            funding_rate >= self.cfg.minimum_funding_rate
            and basis >= -self.cfg.maximum_adverse_basis_rate
        )
        should_close = (
            funding_rate <= 0
            or basis < -self.cfg.maximum_adverse_basis_rate
        )

        if state == "NONE" and should_open:
            self._submit(instrument_id, OrderSide.SELL)
            self._positions[key] = "SHORT"
        elif state == "SHORT" and should_close:
            self._close_open(instrument_id)
            self._positions[key] = "NONE"

    def _submit(self, instrument_id: InstrumentId, side: OrderSide) -> None:
        instrument = self._instruments[str(instrument_id)]
        quantity = Quantity(
            Decimal(self.cfg.trade_size),
            instrument.size_precision,
        )
        order = self.order_factory.market(
            instrument_id=instrument_id,
            order_side=side,
            quantity=quantity,
            time_in_force=TimeInForce.GTC,
        )
        self.submit_order(order)

    def _close_open(self, instrument_id: InstrumentId) -> None:
        for position in self.cache.positions_open(instrument_id=instrument_id):
            self._submit(instrument_id, OrderSide.BUY)

    def on_stop(self) -> None:
        for instrument_id in self.cfg.instrument_ids:
            self.cancel_all_orders(instrument_id)
            self.close_all_positions(instrument_id)
