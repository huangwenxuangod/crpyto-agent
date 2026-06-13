from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class Decision(StrEnum):
    ENTER = "enter"
    WATCH = "watch"
    REJECT = "reject"


class AgentAction(StrEnum):
    ADMIT = "admit"
    WATCH = "watch"
    EVICT = "evict"
    PAUSE = "pause"


class PoolStatus(StrEnum):
    ACTIVE = "active"
    WATCH = "watch"
    EXCLUDED = "excluded"


class GateName(StrEnum):
    MARKET = "market"
    ALPHA = "alpha"
    EXECUTION = "execution"
    PORTFOLIO = "portfolio"


class ExecutorState(StrEnum):
    PRECHECK = "precheck"
    OPENING_FIRST_LEG = "opening_first_leg"
    HEDGING_SECOND_LEG = "hedging_second_leg"
    HEDGED = "hedged"
    REBALANCING = "rebalancing"
    CLOSING = "closing"
    CLOSED = "closed"
    PARTIAL_FILL = "partial_fill"
    LEG_TIMEOUT = "leg_timeout"
    HEDGE_FAILED = "hedge_failed"
    POSITION_MISMATCH = "position_mismatch"
    EMERGENCY_CLOSE = "emergency_close"


class MarketSnapshot(BaseModel):
    symbol: str
    spot_price: float = Field(gt=0)
    perp_price: float = Field(gt=0)
    funding_rate: float
    spot_volume_usdt: float = Field(ge=0)
    perp_volume_usdt: float = Field(ge=0)
    open_interest_usdt: float = Field(default=0, ge=0)
    spot_spread_bps: float = Field(default=0, ge=0)
    perp_spread_bps: float = Field(default=0, ge=0)
    entry_depth_usdt: float = Field(default=0, ge=0)
    exit_depth_usdt: float = Field(default=0, ge=0)
    data_age_seconds: float = Field(default=0, ge=0)
    estimated_hedge_seconds: float = Field(default=0, ge=0)
    maintenance_margin_rate: float = Field(default=0.05, ge=0)
    funding_interval_hours: int = Field(default=8, gt=0)
    contract_status: str = "normal"
    is_rwa: bool = False
    observed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @property
    def basis_pct(self) -> float:
        return (self.perp_price / self.spot_price - 1) * 100


class Opportunity(BaseModel):
    snapshot: MarketSnapshot
    pool_status: PoolStatus
    decision: Decision
    score: float
    estimated_edge_pct: float
    reasons: list[str]


class GateResult(BaseModel):
    gate: GateName
    passed: bool
    reasons: list[str] = Field(default_factory=list)
    metrics: dict[str, float | str | bool] = Field(default_factory=dict)


class AgentDecision(BaseModel):
    symbol: str
    action: AgentAction
    current_status: PoolStatus
    target_status: PoolStatus
    estimated_edge_pct: float
    risk_score: float = Field(ge=0, le=1)
    valid_until: datetime
    gates: list[GateResult]
    reasons: list[str]
    requires_human_confirmation: bool = False
    decided_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class PaperOrder(BaseModel):
    run_id: str
    symbol: str
    market: str
    side: str
    notional_usdt: float
    price: float
    requested_quantity: float = Field(default=0, ge=0)
    filled_quantity: float = Field(default=0, ge=0)
    status: str = "pending"
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class RunEvidence(BaseModel):
    run_id: str
    scanned_markets: int
    accepted_markets: int
    opportunities: list[Opportunity]
    decisions: list[AgentDecision] = Field(default_factory=list)
    orders: list[PaperOrder]
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
