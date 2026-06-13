from carry_agent.config import Settings
from carry_agent.controller import DynamicCarryController
from carry_agent.models import (
    AgentAction,
    Decision,
    ExecutorState,
    MarketSnapshot,
    Opportunity,
    PoolStatus,
)


def opportunity(**overrides: float | str | bool) -> Opportunity:
    values = {
        "symbol": "ALPHAUSDT",
        "spot_price": 1.0,
        "perp_price": 1.001,
        "funding_rate": 0.001,
        "spot_volume_usdt": 2_000_000,
        "perp_volume_usdt": 10_000_000,
        "open_interest_usdt": 5_000_000,
        "spot_spread_bps": 5,
        "perp_spread_bps": 5,
        "entry_depth_usdt": 2_000,
        "exit_depth_usdt": 2_000,
        "data_age_seconds": 0.5,
        "estimated_hedge_seconds": 0.5,
    }
    values.update(overrides)
    snapshot = MarketSnapshot(**values)
    return Opportunity(
        snapshot=snapshot,
        pool_status=PoolStatus.ACTIVE,
        decision=Decision.ENTER,
        score=1,
        estimated_edge_pct=0.5,
        reasons=[],
    )


def test_four_gates_admit_healthy_candidate() -> None:
    controller = DynamicCarryController(Settings())
    candidate = opportunity()
    decision = controller.evaluate(
        candidate,
        current_exposure=0,
        open_positions=0,
    )
    assert decision.action == AgentAction.ADMIT
    assert all(gate.passed for gate in decision.gates)

    execution = controller.execute(candidate, decision, 50)
    assert execution is not None
    assert execution.state == ExecutorState.HEDGED
    assert execution.delta_drift_pct == 0
    assert len(execution.orders) == 2


def test_execution_gate_rejects_stale_market_data() -> None:
    controller = DynamicCarryController(Settings())
    decision = controller.evaluate(
        opportunity(data_age_seconds=3),
        current_exposure=0,
        open_positions=0,
    )
    assert decision.action == AgentAction.EVICT
    assert any("stale" in reason for reason in decision.reasons)


def test_reconciliation_detects_unhedged_position_mismatch() -> None:
    controller = DynamicCarryController(Settings())
    candidate = opportunity()
    decision = controller.evaluate(
        candidate,
        current_exposure=0,
        open_positions=0,
    )
    execution = controller.execute(candidate, decision, 50)
    assert execution is not None

    reconciled = controller.executor.reconcile(
        execution,
        spot_position_quantity=50,
        perp_position_quantity=-40,
        max_delta_drift_pct=0.5,
    )
    assert reconciled.state == ExecutorState.POSITION_MISMATCH
    assert reconciled.delta_drift_pct == 20


def test_daily_loss_triggers_global_pause() -> None:
    settings = Settings(max_daily_loss_pct=1)
    controller = DynamicCarryController(settings)
    decision = controller.evaluate(
        opportunity(),
        current_exposure=0,
        open_positions=0,
        daily_pnl_pct=-1,
    )
    assert decision.action == AgentAction.PAUSE
    assert decision.requires_human_confirmation
