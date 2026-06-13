from .executor import PairedCarryExecutor
from .models import Opportunity, PaperOrder


class PaperBroker:
    def __init__(self) -> None:
        self.executor = PairedCarryExecutor()

    def execute_pair(self, opportunity: Opportunity, notional_usdt: float) -> list[PaperOrder]:
        if notional_usdt <= 0:
            return []
        return self.executor.open_pair(opportunity, notional_usdt).orders
