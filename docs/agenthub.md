# Agent Hub integration

Install the official package manager and MCP server:

```powershell
npx bitget-hub upgrade-all --target codex
```

The hackathon documentation describes Agent Hub as:

- 58 trading and account tools
- five analysis Skills
- MCP access for Claude, Cursor and Codex

Use Agent Hub during the next implementation phase for authenticated account
reads and Bitget demo execution. Do not put credentials in this repository.
Create a Bitget API key with the smallest required permissions and keep live
trading disabled until the paper evidence is reviewed.

The core strategy should use:

- `sentiment-analyst` for funding and positioning context
- `technical-analysis` only as a basis-volatility risk filter
- MCP trading tools for paired demo orders and post-trade position checks

