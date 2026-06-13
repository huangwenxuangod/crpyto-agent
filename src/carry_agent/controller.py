from .config import Settings
from .executor import PairExecution, PairedCarryExecutor
from .models import AgentAction, AgentDecision, Opportunity
from .risk_gates import FourGateRiskEngine


class DynamicCarryController:
    def __init__(
        self,
        settings: Settings,
        executor: PairedCarryExecutor | None = None,
    ) -> None:
        self.settings = settings
        self.risk_engine = FourGateRiskEngine(settings)
        self.executor = executor or PairedCarryExecutor()

    def evaluate(
        self,
        opportunity: Opportunity,
        *,
        current_exposure: float,
        open_positions: int,
        daily_pnl_pct: float = 0,
    ) -> AgentDecision:
        return self.risk_engine.evaluate(
            opportunity,
            current_exposure=current_exposure,
            open_positions=open_positions,
            daily_pnl_pct=daily_pnl_pct,
        )

    def execute(
        self,
        opportunity: Opportunity,
        decision: AgentDecision,
        notional: float | None = None,
    ) -> PairExecution | None:
        if decision.action != AgentAction.ADMIT:
            return None
        return self.executor.open_pair(
            opportunity,
            notional or self.settings.initial_pair_notional_usdt,
        )
