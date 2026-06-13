# Crypto Perp Alpha Agent

Crypto Perp Alpha Agent is a hackathon-ready research system for finding
execution-aware perpetual-market alpha. It combines a reviewed factor library,
a constrained LLM reviewer, event-driven NautilusTrader validation, a dynamic
Bitget opportunity pool, and four deterministic risk gates.

1. Buy the spot asset.
2. Short the same notional in the perpetual contract.
3. Collect positive funding while remaining approximately delta neutral.
4. Exit when funding disappears, basis risk expands, liquidity falls, or a
   portfolio limit is reached.

This is not a promise of risk-free profit. Funding can reverse, spot and
perpetual prices can diverge, orders can fill at different prices, and thin
markets can make an apparent edge untradeable.

## Why this fits the hackathon

The project exposes the complete Track 1 loop required by the official judging
criteria:

- **Perception:** Bitget spot/perpetual prices, volume, funding and basis.
- **Decision:** Agent-managed active/watch/excluded pool with explicit reasons.
- **Execution:** paired spot-long/perpetual-short paper orders.
- **Risk:** liquidity, basis, position and total-exposure limits.
- **Evidence:** append-only JSONL run and simulated order logs.

The local application uses Bitget public APIs so it runs without credentials.
`playbooks/funding-carry-signal/` is a separate GetAgent-compatible package for
official validation and sandbox backtesting. Agent Hub integration instructions
are in `docs/agenthub.md`.

## Quick start

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\carry-agent.exe scan
.\.venv\Scripts\carry-agent.exe run-once
.\.venv\Scripts\python -m pytest
```

## Factor Agent and Nautilus demo

```powershell
uv python install 3.13
uv venv .venv-nautilus --python 3.13
uv pip install --python .venv-nautilus\Scripts\python.exe -e ".[backtest,demo,dev]"
.\.venv-nautilus\Scripts\python scripts\run_factor_agent.py
.\.venv-nautilus\Scripts\python scripts\run_nautilus_alpha_backtest.py
.\.venv-nautilus\Scripts\python -m streamlit run app.py
```

Open `http://127.0.0.1:8501/` to view the Alpha Forge dashboard.

## TokenRouter reviewer

The LLM is an optional reviewer, not the execution engine. It can inspect only
the supplied factor scores and bounded hypotheses through a strict JSON
contract. The strategy and dashboard still run when no key is configured.

```dotenv
LLM_API_KEY=your-tokenrouter-key
LLM_BASE_URL=https://api.tokenrouter.com/v1
LLM_MODEL=MiniMax-M3
```

Keep the key in local `.env` or the deployment provider's secret manager.
Never commit it.

## Public deployment

`render.yaml` is ready for a Render web service. After pushing the repository:

1. Create a Render Blueprint from the repository.
2. Add `LLM_API_KEY` as a secret environment variable.
3. Add `LLM_BASE_URL=https://api.tokenrouter.com/v1`.
4. Add `LLM_MODEL=MiniMax-M3`.
5. Deploy and use the generated HTTPS URL as the hackathon demo link.

The Factor Agent searches a reviewed factor DSL, detects the current market
regime, proposes constrained combinations, and rejects hypotheses that fail
validation stability or the 2x execution-cost hurdle. NautilusTrader receives
only holdout signals and performs the simulated matching.

`run-once` creates verifiable records under `data/`. Live trading is deliberately
not implemented in the first scaffold; `TRADING_MODE` must remain `paper`.

## Current scope

- Bitget spot and USDT perpetual public market discovery
- Dynamic pool admission and removal using funding, spread, OI and depth
- Four independent market, alpha, execution and portfolio risk gates
- Strict Agent decisions: ADMIT, WATCH, EVICT and PAUSE
- Hummingbot-style Controller and paired Executor lifecycle
- Funding/basis/liquidity opportunity ranking
- Conservative fee-aware entry filter
- Discounted multi-settlement funding projection
- Two-leg in-memory paper broker
- Append-only decision and order evidence
- GetAgent Playbook package and validator command

## Non-scope

- Real-money order placement
- Claims of guaranteed or risk-free returns
- Cross-exchange transfers
- Automated borrowing or leverage management
- World Cup-specific token predictions

## Official references

- [Hackathon rules and judging criteria](https://bitget-ai.gitbook.io/hackathon/untitled#ping-shen-biao-zhun)
- [Bitget spot tickers](https://api.bitget.com/api/v2/spot/market/tickers)
- [Bitget USDT futures tickers](https://api.bitget.com/api/v2/mix/market/tickers?productType=USDT-FUTURES)
