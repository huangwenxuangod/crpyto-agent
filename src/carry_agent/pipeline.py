from uuid import uuid4

from .bitget import BitgetPublicClient
from .config import Settings
from .controller import DynamicCarryController
from .evidence import append_jsonl
from .models import RunEvidence
from .risk import RiskManager
from .strategy import FundingCarryStrategy


def run_once(settings: Settings) -> RunEvidence:
    if settings.trading_mode != "paper":
        raise RuntimeError("The scaffold only supports TRADING_MODE=paper")

    with BitgetPublicClient() as client:
        snapshots = client.market_snapshots()

    strategy = FundingCarryStrategy(settings)
    risk = RiskManager(settings)
    controller = DynamicCarryController(settings)
    opportunities = strategy.rank(snapshots)
    decisions = []
    orders = []
    exposure = 0.0
    open_positions = 0

    for opportunity in opportunities:
        decision = controller.evaluate(
            opportunity,
            current_exposure=exposure,
            open_positions=open_positions,
        )
        decisions.append(decision)
        notional = min(
            settings.initial_pair_notional_usdt,
            risk.position_notional(opportunity, exposure),
        )
        execution = controller.execute(opportunity, decision, notional)
        if execution and notional > 0:
            orders.extend(execution.orders)
            exposure += execution.target_notional
            open_positions += 1

    evidence = RunEvidence(
        run_id=uuid4().hex,
        scanned_markets=len(snapshots),
        accepted_markets=sum(
            decision.action.value == "admit" for decision in decisions
        ),
        opportunities=opportunities[:25],
        decisions=decisions[:25],
        orders=orders,
    )
    append_jsonl(settings.evidence_path, [evidence])
    append_jsonl(settings.order_path, orders)
    return evidence
