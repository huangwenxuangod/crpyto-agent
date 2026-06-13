from datetime import UTC, datetime, timedelta

from .config import Settings
from .models import (
    AgentAction,
    AgentDecision,
    GateName,
    GateResult,
    Opportunity,
    PoolStatus,
)


class FourGateRiskEngine:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def evaluate(
        self,
        opportunity: Opportunity,
        *,
        current_exposure: float = 0,
        open_positions: int = 0,
        daily_pnl_pct: float = 0,
    ) -> AgentDecision:
        gates = [
            self._market_gate(opportunity),
            self._alpha_gate(opportunity),
            self._execution_gate(opportunity),
            self._portfolio_gate(
                opportunity,
                current_exposure=current_exposure,
                open_positions=open_positions,
                daily_pnl_pct=daily_pnl_pct,
            ),
        ]
        failed = [gate for gate in gates if not gate.passed]
        reasons = [reason for gate in failed for reason in gate.reasons]
        current = opportunity.pool_status

        if daily_pnl_pct <= -self.settings.max_daily_loss_pct:
            action = AgentAction.PAUSE
            target = PoolStatus.WATCH
        elif all(gate.passed for gate in gates):
            action = AgentAction.ADMIT
            target = PoolStatus.ACTIVE
        elif current == PoolStatus.ACTIVE:
            action = AgentAction.EVICT
            target = PoolStatus.WATCH
        else:
            action = AgentAction.WATCH
            target = (
                PoolStatus.EXCLUDED
                if current == PoolStatus.EXCLUDED
                else PoolStatus.WATCH
            )

        risk_score = min(1.0, len(failed) / len(gates))
        return AgentDecision(
            symbol=opportunity.snapshot.symbol,
            action=action,
            current_status=current,
            target_status=target,
            estimated_edge_pct=opportunity.estimated_edge_pct,
            risk_score=risk_score,
            valid_until=datetime.now(UTC)
            + timedelta(seconds=self.settings.decision_ttl_seconds),
            gates=gates,
            reasons=reasons or ["all four risk gates passed"],
            requires_human_confirmation=action == AgentAction.PAUSE,
        )

    def _market_gate(self, opportunity: Opportunity) -> GateResult:
        snapshot = opportunity.snapshot
        reasons = []
        if snapshot.contract_status != "normal":
            reasons.append("contract is not active")
        if snapshot.is_rwa:
            reasons.append("RWA contracts are excluded")
        if snapshot.spot_volume_usdt < self.settings.min_spot_volume_usdt:
            reasons.append("spot volume below minimum")
        if snapshot.perp_volume_usdt < self.settings.min_perp_volume_usdt:
            reasons.append("perpetual volume below minimum")
        if snapshot.open_interest_usdt < self.settings.min_open_interest_usdt:
            reasons.append("open interest below minimum")
        return GateResult(
            gate=GateName.MARKET,
            passed=not reasons,
            reasons=reasons,
            metrics={
                "spot_volume_usdt": snapshot.spot_volume_usdt,
                "perp_volume_usdt": snapshot.perp_volume_usdt,
                "open_interest_usdt": snapshot.open_interest_usdt,
            },
        )

    def _alpha_gate(self, opportunity: Opportunity) -> GateResult:
        reasons = []
        if opportunity.snapshot.funding_rate < self.settings.min_funding_rate:
            reasons.append("funding below minimum")
        if opportunity.estimated_edge_pct <= self.settings.safety_margin_pct:
            reasons.append("net edge does not clear safety margin")
        if abs(opportunity.snapshot.basis_pct) > self.settings.max_abs_basis_pct:
            reasons.append("basis outside risk limit")
        return GateResult(
            gate=GateName.ALPHA,
            passed=not reasons,
            reasons=reasons,
            metrics={
                "funding_rate": opportunity.snapshot.funding_rate,
                "estimated_edge_pct": opportunity.estimated_edge_pct,
                "basis_pct": opportunity.snapshot.basis_pct,
            },
        )

    def _execution_gate(self, opportunity: Opportunity) -> GateResult:
        snapshot = opportunity.snapshot
        reasons = []
        notional = self.settings.initial_pair_notional_usdt
        maximum_participation = (
            snapshot.entry_depth_usdt
            * self.settings.max_depth_participation_pct
            / 100
        )
        if max(snapshot.spot_spread_bps, snapshot.perp_spread_bps) > (
            self.settings.max_spread_bps
        ):
            reasons.append("spread exceeds limit")
        if notional > maximum_participation:
            reasons.append("order exceeds allowed depth participation")
        if snapshot.exit_depth_usdt and notional > (
            snapshot.exit_depth_usdt
            * self.settings.max_depth_participation_pct
            / 100
        ):
            reasons.append("exit liquidity is insufficient")
        if snapshot.data_age_seconds > self.settings.max_data_age_seconds:
            reasons.append("market data is stale")
        if (
            snapshot.estimated_hedge_seconds
            > self.settings.max_hedge_delay_seconds
        ):
            reasons.append("estimated hedge delay exceeds limit")
        return GateResult(
            gate=GateName.EXECUTION,
            passed=not reasons,
            reasons=reasons,
            metrics={
                "entry_depth_usdt": snapshot.entry_depth_usdt,
                "exit_depth_usdt": snapshot.exit_depth_usdt,
                "data_age_seconds": snapshot.data_age_seconds,
                "estimated_hedge_seconds": snapshot.estimated_hedge_seconds,
            },
        )

    def _portfolio_gate(
        self,
        opportunity: Opportunity,
        *,
        current_exposure: float,
        open_positions: int,
        daily_pnl_pct: float,
    ) -> GateResult:
        reasons = []
        proposed = self.settings.initial_pair_notional_usdt
        if open_positions >= self.settings.max_concurrent_positions:
            reasons.append("maximum concurrent positions reached")
        if current_exposure + proposed > self.settings.max_total_exposure_usdt:
            reasons.append("total exposure limit exceeded")
        symbol_cap = (
            self.settings.starting_cash_usdt
            * self.settings.max_symbol_allocation_pct
            / 100
        )
        if proposed > symbol_cap:
            reasons.append("symbol allocation limit exceeded")
        small_cap_limit = (
            self.settings.starting_cash_usdt
            * self.settings.max_small_cap_allocation_pct
            / 100
        )
        if current_exposure + proposed > small_cap_limit:
            reasons.append("small-cap portfolio limit exceeded")
        if daily_pnl_pct <= -self.settings.max_daily_loss_pct:
            reasons.append("daily loss circuit breaker triggered")
        return GateResult(
            gate=GateName.PORTFOLIO,
            passed=not reasons,
            reasons=reasons,
            metrics={
                "current_exposure": current_exposure,
                "proposed_notional": proposed,
                "open_positions": open_positions,
                "daily_pnl_pct": daily_pnl_pct,
            },
        )
