from .config import Settings
from .models import Opportunity


class RiskManager:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def position_notional(self, opportunity: Opportunity, current_exposure: float) -> float:
        remaining = self.settings.max_total_exposure_usdt - current_exposure
        if remaining <= 0:
            return 0.0
        liquidity_cap = min(
            opportunity.snapshot.spot_volume_usdt * 0.001,
            opportunity.snapshot.perp_volume_usdt * 0.0001,
        )
        return max(
            0.0,
            min(self.settings.max_position_usdt, remaining, liquidity_cap),
        )

