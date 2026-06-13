from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    bitget_api_key: SecretStr | None = None
    bitget_secret_key: SecretStr | None = None
    bitget_passphrase: SecretStr | None = None
    getagent_access_key: SecretStr | None = None
    llm_api_key: SecretStr | None = None
    llm_base_url: str | None = None
    llm_model: str | None = None

    trading_mode: str = "paper"
    starting_cash_usdt: float = 10_000
    max_position_usdt: float = 500
    max_total_exposure_usdt: float = 2_000
    max_concurrent_positions: int = 3
    max_symbol_allocation_pct: float = 10
    max_small_cap_allocation_pct: float = 30
    max_daily_loss_pct: float = 1
    max_delta_drift_pct: float = 0.5
    min_spot_volume_usdt: float = 500_000
    min_perp_volume_usdt: float = 2_000_000
    min_open_interest_usdt: float = 2_000_000
    max_spread_bps: float = 15
    minimum_depth_multiple: float = 5
    max_depth_participation_pct: float = 10
    max_data_age_seconds: float = 2
    max_hedge_delay_seconds: float = 2
    excluded_symbols: tuple[str, ...] = ("BTCUSDT", "ETHUSDT")
    min_funding_rate: float = 0.0001
    max_abs_basis_pct: float = 1.0
    estimated_round_trip_cost_pct: float = 0.24
    expected_funding_payments: int = 12
    funding_persistence_factor: float = 0.5
    safety_margin_pct: float = 0.1
    decision_ttl_seconds: int = 300
    initial_pair_notional_usdt: float = 50
    evidence_path: Path = Field(default=Path("data/evidence.jsonl"))
    order_path: Path = Field(default=Path("data/orders.jsonl"))
