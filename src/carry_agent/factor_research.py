from __future__ import annotations

import itertools
import json
import math
import os
from dataclasses import dataclass
from typing import Any

import httpx
import numpy as np
import pandas as pd
from pydantic import BaseModel, Field


class FactorScore(BaseModel):
    name: str
    family: str
    window: int
    train_ic: float
    test_ic: float
    stability: float
    turnover: float
    score: float


class MarketHypothesis(BaseModel):
    hypothesis_id: str
    thesis: str
    regime: str
    factors: list[str] = Field(min_length=1, max_length=4)
    weights: list[float] = Field(min_length=1, max_length=4)
    direction: str
    entry_quantile: float = Field(ge=0.5, le=0.99)
    holding_hours: int = Field(ge=1, le=24)
    expected_edge_bps: float
    estimated_cost_bps: float
    accepted: bool
    rejection_reason: str = ""


@dataclass(frozen=True)
class ResearchConfig:
    forward_hours: int = 4
    train_ratio: float = 0.6
    validation_ratio: float = 0.2
    estimated_round_trip_cost_bps: float = 14.0
    minimum_test_ic: float = 0.025
    minimum_stability: float = 0.35
    maximum_factors: int = 4


def _zscore(series: pd.Series, window: int) -> pd.Series:
    mean = series.rolling(window).mean()
    std = series.rolling(window).std().replace(0, np.nan)
    return (series - mean) / std


def _rank_pct(series: pd.Series, window: int) -> pd.Series:
    return series.rolling(window).apply(
        lambda values: pd.Series(values).rank(pct=True).iloc[-1],
        raw=False,
    )


def build_factor_frame(frame: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, str]]:
    data = frame.copy().sort_values("timestamp").set_index("timestamp")
    spot = data["spot_close"]
    perp = data["perp_close"]
    volume = data["perp_volume"].replace(0, np.nan)
    funding = data["funding_rate"].fillna(0.0)
    basis = perp / spot - 1.0
    returns = perp.pct_change()
    factors: dict[str, pd.Series] = {}
    families: dict[str, str] = {}

    for window in (3, 6, 12, 24, 48, 72):
        candidates = {
            f"momentum_{window}h": perp.pct_change(window),
            f"spot_momentum_{window}h": spot.pct_change(window),
            f"basis_z_{window}h": _zscore(basis, window),
            f"funding_z_{window}h": _zscore(funding, window),
            f"volatility_{window}h": returns.rolling(window).std(),
            f"volume_z_{window}h": _zscore(np.log1p(volume), window),
            f"range_position_{window}h": (
                perp - perp.rolling(window).min()
            ) / (perp.rolling(window).max() - perp.rolling(window).min()),
            f"return_reversal_{window}h": -returns.rolling(window).sum(),
        }
        family_map = {
            "momentum": "momentum",
            "spot_momentum": "momentum",
            "basis_z": "basis",
            "funding_z": "funding",
            "volatility": "volatility",
            "volume_z": "volume",
            "range_position": "technical",
            "return_reversal": "reversal",
        }
        for name, values in candidates.items():
            factors[name] = values.replace([np.inf, -np.inf], np.nan)
            prefix = name.rsplit("_", 1)[0]
            families[name] = family_map[prefix]

    for window in (12, 24, 48):
        factors[f"basis_change_{window}h"] = basis.diff(window)
        factors[f"funding_persistence_{window}h"] = (
            funding.gt(0).rolling(window).mean()
        )
        factors[f"funding_rank_{window}h"] = _rank_pct(funding, window)
        factors[f"volume_price_divergence_{window}h"] = (
            _zscore(np.log1p(volume), window)
            - _zscore(perp.pct_change(window), window)
        )
        families[f"basis_change_{window}h"] = "basis"
        families[f"funding_persistence_{window}h"] = "funding"
        families[f"funding_rank_{window}h"] = "funding"
        families[f"volume_price_divergence_{window}h"] = "crowding"

    factor_frame = pd.DataFrame(factors, index=data.index)
    factor_frame["forward_return"] = perp.shift(-4) / perp - 1.0
    factor_frame["basis"] = basis
    factor_frame["funding_rate"] = funding
    return factor_frame, families


def detect_regime(frame: pd.DataFrame) -> str:
    returns = frame["perp_close"].pct_change()
    recent_vol = returns.tail(24).std()
    baseline_vol = returns.tail(24 * 7).std()
    trend = frame["perp_close"].pct_change(24).iloc[-1]
    funding_z = _zscore(frame["funding_rate"].fillna(0.0), 48).iloc[-1]
    if abs(funding_z) >= 2:
        return "crowded"
    if recent_vol > baseline_vol * 1.5:
        return "volatile"
    if abs(trend) >= recent_vol * math.sqrt(24) * 1.5:
        return "trending"
    return "range"


def _safe_corr(left: pd.Series, right: pd.Series) -> float:
    aligned = pd.concat([left, right], axis=1).dropna()
    if len(aligned) < 30 or aligned.iloc[:, 0].nunique() < 3:
        return 0.0
    value = aligned.iloc[:, 0].rank().corr(aligned.iloc[:, 1].rank())
    return float(value) if pd.notna(value) else 0.0


def score_factors(
    factor_frame: pd.DataFrame,
    families: dict[str, str],
    config: ResearchConfig,
) -> list[FactorScore]:
    usable = factor_frame.dropna(subset=["forward_return"])
    train_end = max(30, int(len(usable) * config.train_ratio))
    validation_end = max(
        train_end + 30,
        int(len(usable) * (config.train_ratio + config.validation_ratio)),
    )
    train = usable.iloc[:train_end]
    test = usable.iloc[train_end:validation_end]
    scores: list[FactorScore] = []
    for name, family in families.items():
        train_ic = _safe_corr(train[name], train["forward_return"])
        test_ic = _safe_corr(test[name], test["forward_return"])
        stability = (
            min(abs(train_ic), abs(test_ic)) / max(abs(train_ic), abs(test_ic))
            if train_ic and test_ic and train_ic * test_ic > 0
            else 0.0
        )
        turnover = float(
            factor_frame[name].rank(pct=True).diff().abs().mean()
        )
        score = abs(test_ic) * 0.6 + abs(train_ic) * 0.2 + stability * 0.2
        scores.append(
            FactorScore(
                name=name,
                family=family,
                window=int(name.split("_")[-1].removesuffix("h")),
                train_ic=train_ic,
                test_ic=test_ic,
                stability=stability,
                turnover=turnover,
                score=score,
            )
        )
    return sorted(scores, key=lambda item: item.score, reverse=True)


def _combination_edge_bps(
    factor_frame: pd.DataFrame,
    factors: list[str],
    weights: list[float],
    quantile: float,
    config: ResearchConfig,
) -> tuple[float, str]:
    values = factor_frame[factors].copy()
    for column in values:
        values[column] = _zscore(values[column], 48)
    signal = sum(values[name] * weight for name, weight in zip(factors, weights))
    target = factor_frame["forward_return"]
    aligned = pd.concat([signal.rename("signal"), target], axis=1).dropna()
    if len(aligned) < 120:
        return 0.0, "long"
    calibration_end = int(
        len(aligned) * (config.train_ratio + config.validation_ratio)
    )
    calibration = aligned.iloc[:calibration_end]
    holdout = aligned.iloc[calibration_end:]
    threshold = calibration["signal"].quantile(quantile)
    inverse = calibration["signal"].quantile(1 - quantile)
    long_edge = holdout.loc[
        holdout["signal"] >= threshold, "forward_return"
    ].mean()
    short_edge = -holdout.loc[
        holdout["signal"] <= inverse, "forward_return"
    ].mean()
    long_edge = 0.0 if pd.isna(long_edge) else float(long_edge)
    short_edge = 0.0 if pd.isna(short_edge) else float(short_edge)
    if float(short_edge) > float(long_edge):
        return float(short_edge) * 10_000, "short"
    return float(long_edge) * 10_000, "long"


class FactorResearchAgent:
    def __init__(self, config: ResearchConfig | None = None) -> None:
        self.config = config or ResearchConfig()

    def discover(self, market_frame: pd.DataFrame) -> dict[str, Any]:
        factor_frame, families = build_factor_frame(market_frame)
        scores = score_factors(factor_frame, families, self.config)
        regime = detect_regime(market_frame)
        finalists = []
        used_families: set[str] = set()
        for score in scores:
            if score.family not in used_families:
                finalists.append(score)
                used_families.add(score.family)
            if len(finalists) == 8:
                break

        hypotheses: list[MarketHypothesis] = []
        for size in (2, 3):
            for combo in itertools.combinations(finalists[:6], size):
                names = [item.name for item in combo]
                raw_weights = [max(abs(item.test_ic), 0.01) for item in combo]
                total = sum(raw_weights)
                weights = [value / total for value in raw_weights]
                edge_bps, direction = _combination_edge_bps(
                    factor_frame,
                    names,
                    weights,
                    0.9,
                    self.config,
                )
                stable = all(
                    item.stability >= self.config.minimum_stability
                    and abs(item.test_ic) >= self.config.minimum_test_ic
                    for item in combo
                )
                accepted = (
                    stable
                    and edge_bps
                    >= self.config.estimated_round_trip_cost_bps * 2
                )
                hypotheses.append(
                    MarketHypothesis(
                        hypothesis_id="-".join(names),
                        thesis=(
                            f"{regime} regime: combine "
                            + ", ".join(names)
                            + f" for a {direction} setup"
                        ),
                        regime=regime,
                        factors=names,
                        weights=weights,
                        direction=direction,
                        entry_quantile=0.9,
                        holding_hours=self.config.forward_hours,
                        expected_edge_bps=edge_bps,
                        estimated_cost_bps=self.config.estimated_round_trip_cost_bps,
                        accepted=accepted,
                        rejection_reason=(
                            ""
                            if accepted
                            else "failed IC stability or 2x cost hurdle"
                        ),
                    )
                )
        hypotheses.sort(
            key=lambda item: (
                item.accepted,
                item.expected_edge_bps - item.estimated_cost_bps,
            ),
            reverse=True,
        )
        llm_review = self._optional_llm_review(regime, scores[:12], hypotheses[:5])
        return {
            "regime": regime,
            "factor_count": len(scores),
            "top_factors": [item.model_dump() for item in scores[:20]],
            "hypotheses": [item.model_dump() for item in hypotheses[:20]],
            "selected_hypothesis": (
                hypotheses[0].model_dump() if hypotheses else None
            ),
            "llm_review": llm_review,
        }

    def _optional_llm_review(
        self,
        regime: str,
        factors: list[FactorScore],
        hypotheses: list[MarketHypothesis],
    ) -> dict[str, Any]:
        api_key = os.getenv("LLM_API_KEY")
        base_url = os.getenv("LLM_BASE_URL")
        model = os.getenv("LLM_MODEL")
        if not api_key or not base_url or not model:
            return {
                "enabled": False,
                "reason": "LLM_API_KEY, LLM_BASE_URL and LLM_MODEL are not configured",
            }
        payload = {
            "model": model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You are a crypto factor research reviewer. You may only "
                        "select or reject supplied hypotheses. Return JSON with "
                        "selected_hypothesis_id, confidence, risks, rationale. "
                        "Never invent factors or trading code."
                    ),
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "regime": regime,
                            "factors": [item.model_dump() for item in factors],
                            "hypotheses": [
                                item.model_dump() for item in hypotheses
                            ],
                        }
                    ),
                },
            ],
        }
        response = httpx.post(
            f"{base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json=payload,
            timeout=60,
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]
        review = json.loads(content)
        return {"enabled": True, **review}
