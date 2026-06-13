from .config import Settings
from .models import Decision, MarketSnapshot, Opportunity, PoolStatus


class FundingCarryStrategy:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def evaluate(self, snapshot: MarketSnapshot) -> Opportunity:
        reasons: list[str] = []
        exclusion_reasons: list[str] = []
        if snapshot.symbol in self.settings.excluded_symbols:
            exclusion_reasons.append("symbol is outside the small-cap mandate")
        if snapshot.contract_status != "normal":
            exclusion_reasons.append("contract is not active")
        if snapshot.is_rwa:
            exclusion_reasons.append("RWA contracts are excluded")
        if snapshot.funding_rate < self.settings.min_funding_rate:
            reasons.append("funding rate is below the entry threshold")
        if snapshot.spot_volume_usdt < self.settings.min_spot_volume_usdt:
            reasons.append("spot liquidity is too low")
        if snapshot.perp_volume_usdt < self.settings.min_perp_volume_usdt:
            reasons.append("perpetual liquidity is too low")
        if snapshot.open_interest_usdt < self.settings.min_open_interest_usdt:
            reasons.append("open interest is too low")
        if max(snapshot.spot_spread_bps, snapshot.perp_spread_bps) > (
            self.settings.max_spread_bps
        ):
            reasons.append("top-of-book spread is too wide")
        required_depth = (
            self.settings.max_position_usdt * self.settings.minimum_depth_multiple
        )
        if snapshot.entry_depth_usdt < required_depth:
            reasons.append("top-of-book depth is too low")
        if abs(snapshot.basis_pct) > self.settings.max_abs_basis_pct:
            reasons.append("absolute basis exceeds the risk limit")

        gross_funding_pct = (
            snapshot.funding_rate
            * 100
            * self.settings.expected_funding_payments
            * self.settings.funding_persistence_factor
        )
        edge_pct = gross_funding_pct - self.settings.estimated_round_trip_cost_pct
        score = (
            gross_funding_pct * 100
            - abs(snapshot.basis_pct)
            + min(snapshot.spot_volume_usdt / 1_000_000, 5)
            + min(snapshot.perp_volume_usdt / 10_000_000, 5)
        )

        if exclusion_reasons:
            pool_status = PoolStatus.EXCLUDED
            decision = Decision.REJECT
            reasons = exclusion_reasons + reasons
        elif reasons:
            pool_status = PoolStatus.WATCH
            decision = Decision.REJECT
        elif edge_pct <= 0:
            pool_status = PoolStatus.WATCH
            decision = Decision.WATCH
            reasons.append("discounted holding-period funding does not cover estimated costs")
        else:
            pool_status = PoolStatus.ACTIVE
            decision = Decision.ENTER
            reasons.append("discounted carry covers costs with acceptable basis and liquidity")

        return Opportunity(
            snapshot=snapshot,
            pool_status=pool_status,
            decision=decision,
            score=round(score, 6),
            estimated_edge_pct=round(edge_pct, 6),
            reasons=reasons,
        )

    def rank(self, snapshots: list[MarketSnapshot]) -> list[Opportunity]:
        opportunities = [self.evaluate(snapshot) for snapshot in snapshots]
        priority = {
            PoolStatus.ACTIVE: 2,
            PoolStatus.WATCH: 1,
            PoolStatus.EXCLUDED: 0,
        }
        return sorted(
            opportunities,
            key=lambda item: (priority[item.pool_status], item.score),
            reverse=True,
        )
