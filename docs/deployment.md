# Deployment checklist

## Repository

- `.env` is ignored.
- Local virtual environments, logs, archives and scraped HTML are ignored.
- Research and backtest evidence under `data/research/` and
  `data/backtests/` stays in the repository for the public demo.
- `render.yaml` installs the backtest and dashboard dependencies and starts
  Streamlit on Render's assigned port.

## Render secrets

Configure these values in the Render dashboard:

```text
LLM_API_KEY=<TokenRouter key>
LLM_BASE_URL=https://api.tokenrouter.com/v1
LLM_MODEL=MiniMax-M3
TRADING_MODE=paper
```

Do not add Bitget private API credentials for the public hackathon demo. The
market radar uses public endpoints and the execution evidence is simulated.

## Acceptance test

1. The page loads without a login.
2. The research snapshot displays 60 factors and 125 holdout bars.
3. The four risk gates are visible.
4. The account chart and factor leaderboard render.
5. `Run live market scan` returns ranked Bitget markets.
6. The page explicitly states that real-money execution is disabled.
