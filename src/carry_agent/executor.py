from dataclasses import dataclass, field
from uuid import uuid4

from .models import ExecutorState, Opportunity, PaperOrder


@dataclass
class PairExecution:
    execution_id: str
    symbol: str
    target_notional: float
    state: ExecutorState = ExecutorState.PRECHECK
    spot_filled_quantity: float = 0
    perp_filled_quantity: float = 0
    orders: list[PaperOrder] = field(default_factory=list)

    @property
    def delta_drift_pct(self) -> float:
        target = max(self.spot_filled_quantity, self.perp_filled_quantity)
        if target == 0:
            return 0.0
        return abs(self.spot_filled_quantity - self.perp_filled_quantity) / target * 100


class PaperExecutionAdapter:
    """Deterministic adapter matching the future Hummingbot connector boundary."""

    def fill(
        self,
        *,
        execution_id: str,
        symbol: str,
        market: str,
        side: str,
        notional: float,
        price: float,
    ) -> PaperOrder:
        quantity = notional / price
        return PaperOrder(
            run_id=execution_id,
            symbol=symbol,
            market=market,
            side=side,
            notional_usdt=notional,
            price=price,
            requested_quantity=quantity,
            filled_quantity=quantity,
            status="filled",
        )


class PairedCarryExecutor:
    def __init__(self, adapter: PaperExecutionAdapter | None = None) -> None:
        self.adapter = adapter or PaperExecutionAdapter()

    def open_pair(
        self,
        opportunity: Opportunity,
        notional: float,
    ) -> PairExecution:
        execution = PairExecution(
            execution_id=uuid4().hex,
            symbol=opportunity.snapshot.symbol,
            target_notional=notional,
        )
        snapshot = opportunity.snapshot
        execution.state = ExecutorState.OPENING_FIRST_LEG
        spot = self.adapter.fill(
            execution_id=execution.execution_id,
            symbol=snapshot.symbol,
            market="spot",
            side="buy",
            notional=notional,
            price=snapshot.spot_price,
        )
        execution.orders.append(spot)
        execution.spot_filled_quantity = spot.filled_quantity

        execution.state = ExecutorState.HEDGING_SECOND_LEG
        hedge_notional = execution.spot_filled_quantity * snapshot.perp_price
        perpetual = self.adapter.fill(
            execution_id=execution.execution_id,
            symbol=snapshot.symbol,
            market="usdt-perpetual",
            side="sell",
            notional=hedge_notional,
            price=snapshot.perp_price,
        )
        execution.orders.append(perpetual)
        execution.perp_filled_quantity = perpetual.filled_quantity
        execution.state = (
            ExecutorState.HEDGED
            if execution.delta_drift_pct == 0
            else ExecutorState.POSITION_MISMATCH
        )
        return execution

    def reconcile(
        self,
        execution: PairExecution,
        *,
        spot_position_quantity: float,
        perp_position_quantity: float,
        max_delta_drift_pct: float,
    ) -> PairExecution:
        """Reconcile local execution state against exchange position snapshots."""
        execution.spot_filled_quantity = max(spot_position_quantity, 0)
        execution.perp_filled_quantity = abs(perp_position_quantity)
        execution.state = (
            ExecutorState.HEDGED
            if execution.delta_drift_pct <= max_delta_drift_pct
            else ExecutorState.POSITION_MISMATCH
        )
        return execution
