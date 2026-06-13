from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from carry_agent.bitget import BitgetPublicClient
from carry_agent.config import Settings
from carry_agent.strategy import FundingCarryStrategy


ROOT = Path(__file__).resolve().parent
RESEARCH_REPORT = ROOT / "data" / "research" / "factor-agent-report.json"
BACKTEST_REPORT = ROOT / "data" / "backtests" / "alpha-summary.json"
ACCOUNT_REPORT = ROOT / "data" / "backtests" / "alpha-account.csv"
POSITIONS_REPORT = ROOT / "data" / "backtests" / "alpha-positions.csv"
SETTINGS = Settings()


@st.cache_data(ttl=120)
def live_scan() -> list[dict]:
    with BitgetPublicClient() as client:
        snapshots = client.market_snapshots(probe_depth=False)
    opportunities = FundingCarryStrategy(Settings()).rank(snapshots)
    return [
        {
            "symbol": item.snapshot.symbol,
            "pool": item.pool_status.value,
            "funding_pct": item.snapshot.funding_rate * 100,
            "basis_pct": item.snapshot.basis_pct,
            "spot_volume_usdt": item.snapshot.spot_volume_usdt,
            "perp_volume_usdt": item.snapshot.perp_volume_usdt,
            "estimated_edge_pct": item.estimated_edge_pct,
            "reason": item.reasons[0],
        }
        for item in opportunities[:20]
    ]


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def metric_card(label: str, value: str, detail: str, tone: str = "cyan") -> None:
    st.markdown(
        f"""
        <div class="metric-card {tone}">
          <div class="metric-label">{label}</div>
          <div class="metric-value">{value}</div>
          <div class="metric-detail">{detail}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def pill(text: str, tone: str = "cyan") -> str:
    return f'<span class="pill {tone}">{text}</span>'


st.set_page_config(
    page_title="Alpha Forge | Crypto Perp Research",
    page_icon="◫",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&family=Manrope:wght@400;500;600;700;800&display=swap');

    :root {
      --ink: #070b0d;
      --panel: #0c1215;
      --panel-2: #10191d;
      --line: rgba(149, 180, 187, .16);
      --muted: #789097;
      --text: #e7f3f4;
      --cyan: #39f5df;
      --orange: #ff9e57;
      --red: #ff666e;
    }

    html, body, [class*="css"] {
      font-family: "Manrope", sans-serif;
    }

    .stApp {
      color: var(--text);
      background:
        linear-gradient(rgba(57, 245, 223, .025) 1px, transparent 1px),
        linear-gradient(90deg, rgba(57, 245, 223, .025) 1px, transparent 1px),
        radial-gradient(circle at 83% 5%, rgba(57, 245, 223, .10), transparent 26rem),
        var(--ink);
      background-size: 32px 32px, 32px 32px, auto, auto;
    }

    [data-testid="stSidebar"] {
      background: #090f12;
      border-right: 1px solid var(--line);
    }

    [data-testid="stSidebar"] > div:first-child {
      padding: 2rem 1.25rem;
    }

    [data-testid="stHeader"] {
      background: rgba(7, 11, 13, .72);
      backdrop-filter: blur(12px);
    }

    .block-container {
      max-width: 1480px;
      padding: 2.2rem 3rem 5rem;
    }

    h1, h2, h3 {
      font-family: "Manrope", sans-serif !important;
      letter-spacing: -.035em;
    }

    .brand-mark {
      display: inline-flex;
      align-items: center;
      gap: .65rem;
      font-family: "IBM Plex Mono", monospace;
      font-size: .78rem;
      font-weight: 600;
      letter-spacing: .13em;
      color: var(--cyan);
      text-transform: uppercase;
    }

    .brand-dot {
      width: .72rem;
      height: .72rem;
      background: var(--cyan);
      box-shadow: 0 0 18px rgba(57, 245, 223, .72);
      transform: rotate(45deg);
    }

    .side-note {
      margin-top: 2.1rem;
      padding-top: 1.25rem;
      border-top: 1px solid var(--line);
      font-size: .76rem;
      line-height: 1.7;
      color: var(--muted);
    }

    .side-label, .eyebrow, .metric-label, .section-index {
      font-family: "IBM Plex Mono", monospace;
      text-transform: uppercase;
      letter-spacing: .12em;
    }

    .side-label {
      color: #51666c;
      font-size: .68rem;
      margin: 2rem 0 .65rem;
    }

    .hero {
      position: relative;
      overflow: hidden;
      min-height: 310px;
      padding: 2.6rem 3rem;
      border: 1px solid rgba(57, 245, 223, .22);
      background:
        linear-gradient(120deg, rgba(57, 245, 223, .085), transparent 42%),
        #0a1013;
      box-shadow: inset 0 1px 0 rgba(255,255,255,.03), 0 26px 80px rgba(0,0,0,.28);
    }

    .hero:after {
      content: "";
      position: absolute;
      width: 390px;
      height: 390px;
      right: -150px;
      top: -170px;
      border: 1px solid rgba(57,245,223,.28);
      border-radius: 50%;
      box-shadow: 0 0 0 42px rgba(57,245,223,.025), 0 0 0 92px rgba(57,245,223,.018);
    }

    .eyebrow {
      color: var(--cyan);
      font-size: .72rem;
      margin-bottom: 1.25rem;
    }

    .hero h1 {
      max-width: 850px;
      margin: 0;
      font-size: clamp(2.8rem, 5.4vw, 5.3rem);
      line-height: .96;
      font-weight: 700;
    }

    .hero h1 em {
      color: var(--cyan);
      font-style: normal;
    }

    .hero-copy {
      max-width: 690px;
      margin-top: 1.5rem;
      color: #91a7ad;
      font-size: 1rem;
      line-height: 1.75;
    }

    .hero-status {
      display: flex;
      gap: .7rem;
      flex-wrap: wrap;
      margin-top: 1.8rem;
    }

    .pill {
      display: inline-flex;
      align-items: center;
      padding: .36rem .62rem;
      border: 1px solid var(--line);
      font-family: "IBM Plex Mono", monospace;
      font-size: .66rem;
      letter-spacing: .05em;
      text-transform: uppercase;
      background: rgba(255,255,255,.025);
    }

    .pill.cyan { color: var(--cyan); border-color: rgba(57,245,223,.3); }
    .pill.orange { color: var(--orange); border-color: rgba(255,158,87,.34); }
    .pill.red { color: var(--red); border-color: rgba(255,102,110,.34); }

    .metric-card {
      min-height: 142px;
      padding: 1.25rem 1.35rem;
      border: 1px solid var(--line);
      border-top: 2px solid #405157;
      background: linear-gradient(145deg, rgba(255,255,255,.025), transparent), var(--panel);
      transition: transform .2s ease, border-color .2s ease;
    }

    .metric-card:hover {
      transform: translateY(-3px);
      border-color: rgba(57,245,223,.3);
    }

    .metric-card.cyan { border-top-color: var(--cyan); }
    .metric-card.orange { border-top-color: var(--orange); }
    .metric-label { color: var(--muted); font-size: .66rem; }
    .metric-value {
      margin: .55rem 0 .25rem;
      font-family: "IBM Plex Mono", monospace;
      font-size: 2rem;
      font-weight: 600;
      letter-spacing: -.06em;
    }
    .metric-detail { color: #60777d; font-size: .76rem; }

    .section-head {
      display: flex;
      align-items: end;
      justify-content: space-between;
      gap: 1rem;
      margin: 3.4rem 0 1.1rem;
      padding-bottom: .85rem;
      border-bottom: 1px solid var(--line);
    }

    .section-index { color: var(--cyan); font-size: .67rem; }
    .section-title { margin: .24rem 0 0; font-size: 1.65rem; }
    .section-copy { color: var(--muted); font-size: .78rem; }

    .terminal-panel {
      height: 100%;
      min-height: 310px;
      padding: 1.6rem;
      border: 1px solid var(--line);
      background: var(--panel);
    }

    .panel-kicker {
      font-family: "IBM Plex Mono", monospace;
      color: var(--cyan);
      font-size: .68rem;
      letter-spacing: .11em;
      text-transform: uppercase;
    }

    .thesis {
      margin: 1rem 0 1.4rem;
      font-size: 1.5rem;
      line-height: 1.35;
      letter-spacing: -.025em;
    }

    .factor-line {
      display: grid;
      grid-template-columns: 1fr auto;
      gap: 1rem;
      padding: .78rem 0;
      border-top: 1px solid var(--line);
      font-family: "IBM Plex Mono", monospace;
      font-size: .76rem;
    }

    .factor-line span:last-child { color: var(--cyan); }

    .gate {
      display: grid;
      grid-template-columns: 1.2rem 1fr;
      gap: .75rem;
      padding: .9rem 0;
      border-top: 1px solid var(--line);
    }
    .gate-light {
      width: .62rem;
      height: .62rem;
      margin-top: .26rem;
      border-radius: 50%;
      background: var(--cyan);
      box-shadow: 0 0 12px rgba(57,245,223,.6);
    }
    .gate.fail .gate-light {
      background: var(--red);
      box-shadow: 0 0 12px rgba(255,102,110,.5);
    }
    .gate-name {
      font-family: "IBM Plex Mono", monospace;
      font-size: .77rem;
      text-transform: uppercase;
    }
    .gate-reason { color: var(--muted); font-size: .75rem; margin-top: .18rem; }

    [data-testid="stDataFrame"] {
      border: 1px solid var(--line);
      background: var(--panel);
    }

    .stButton > button {
      width: 100%;
      min-height: 3.2rem;
      border: 1px solid var(--cyan);
      border-radius: 0;
      background: var(--cyan);
      color: #03100f;
      font-family: "IBM Plex Mono", monospace;
      font-weight: 600;
      letter-spacing: .06em;
      text-transform: uppercase;
      transition: all .2s ease;
    }

    .stButton > button:hover {
      color: var(--cyan);
      background: transparent;
      box-shadow: 0 0 24px rgba(57,245,223,.16);
    }

    [data-testid="stMetric"] {
      padding: 1rem;
      border: 1px solid var(--line);
      background: var(--panel);
    }

    .disclaimer {
      margin-top: 3rem;
      padding: 1rem 1.15rem;
      border-left: 2px solid var(--orange);
      background: rgba(255,158,87,.06);
      color: #c8a485;
      font-size: .78rem;
      line-height: 1.65;
    }

    @media (max-width: 800px) {
      .block-container { padding: 1.4rem 1rem 3rem; }
      .hero { padding: 2rem 1.35rem; min-height: auto; }
      .hero h1 { font-size: 2.65rem; }
      .section-head { align-items: start; flex-direction: column; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)

research = load_json(RESEARCH_REPORT)
backtest = load_json(BACKTEST_REPORT)
hypothesis = research["selected_hypothesis"]
risk_gates = backtest["risk_gates"]
passed_gates = sum(gate["passed"] for gate in risk_gates)
llm_configured = bool(
    SETTINGS.llm_api_key and SETTINGS.llm_base_url and SETTINGS.llm_model
)

with st.sidebar:
    st.markdown(
        '<div class="brand-mark"><span class="brand-dot"></span>Alpha Forge</div>',
        unsafe_allow_html=True,
    )
    st.markdown('<div class="side-label">System state</div>', unsafe_allow_html=True)
    st.markdown(
        pill("Research online")
        + " "
        + pill("Paper only", "orange"),
        unsafe_allow_html=True,
    )
    st.markdown('<div class="side-label">Pipeline</div>', unsafe_allow_html=True)
    st.markdown(
        """
        **01 / Sense**  
        Bitget public market data

        **02 / Hypothesize**  
        60-factor candidate library

        **03 / Validate**  
        NautilusTrader holdout simulation

        **04 / Govern**  
        Four deterministic risk gates
        """
    )
    st.markdown(
        f"""
        <div class="side-note">
          MODEL REVIEWER<br>
          <strong style="color:#e7f3f4">{SETTINGS.llm_model or "Not configured"}</strong><br><br>
          LLM status: {"connected" if llm_configured else "key required"}<br>
          Execution: disabled<br>
          Capital mode: simulated
        </div>
        """,
        unsafe_allow_html=True,
    )

st.markdown(
    f"""
    <section class="hero">
      <div class="eyebrow">Autonomous crypto-perp research system / v0.1</div>
      <h1>Find alpha that survives <em>contact with the market.</em></h1>
      <div class="hero-copy">
        The Agent senses market structure, ranks auditable factors, proposes a bounded
        hypothesis, then submits it to event-driven simulation and deterministic risk gates.
      </div>
      <div class="hero-status">
        {pill(f"{research['factor_count']} factors")}
        {pill(f"{backtest['holdout_bars']} holdout bars")}
        {pill(f"{passed_gates}/4 gates passed")}
        {pill("No real funds", "orange")}
      </div>
    </section>
    """,
    unsafe_allow_html=True,
)

st.markdown(
    '<div class="section-head"><div><div class="section-index">01 / Signal deck</div>'
    '<h2 class="section-title">Research snapshot</h2></div>'
    '<div class="section-copy">Current sample-out evidence, not a performance promise.</div></div>',
    unsafe_allow_html=True,
)

metric_columns = st.columns(4)
with metric_columns[0]:
    metric_card(
        "Net return",
        f"{float(backtest['net_return_on_strategy_capital_pct']):+.2f}%",
        "on 100 USDT strategy capital",
    )
with metric_columns[1]:
    metric_card(
        "Sharpe",
        f"{backtest['stats_returns']['Sharpe Ratio (252 days)']:.2f}",
        "annualized from hourly holdout",
    )
with metric_columns[2]:
    metric_card(
        "Profit factor",
        f"{backtest['stats_returns']['Profit Factor']:.2f}",
        f"{backtest['positions']} completed positions",
    )
with metric_columns[3]:
    metric_card(
        "Expected edge",
        f"{hypothesis['expected_edge_bps']:.0f} bps",
        f"{hypothesis['estimated_cost_bps']:.0f} bps modeled cost",
        "orange",
    )

st.markdown(
    '<div class="section-head"><div><div class="section-index">02 / Agent reasoning</div>'
    '<h2 class="section-title">Bounded intelligence, explicit controls</h2></div>'
    '<div class="section-copy">The model may review or reject; it cannot bypass execution policy.</div></div>',
    unsafe_allow_html=True,
)

reasoning_col, gates_col = st.columns([1.35, 1], gap="large")
with reasoning_col:
    factor_rows = "".join(
        f'<div class="factor-line"><span>{name}</span><span>{weight:.1%}</span></div>'
        for name, weight in zip(hypothesis["factors"], hypothesis["weights"])
    )
    st.markdown(
        f"""
        <div class="terminal-panel">
          <div class="panel-kicker">Selected market hypothesis</div>
          <div class="thesis">{hypothesis["thesis"]}</div>
          <div style="margin-bottom:1.2rem">
            {pill(research["regime"])}
            {pill(hypothesis["direction"], "orange")}
            {pill(f'{hypothesis["holding_hours"]}h hold')}
          </div>
          {factor_rows}
          <div class="factor-line"><span>entry_quantile</span>
          <span>{hypothesis["entry_quantile"]:.0%}</span></div>
        </div>
        """,
        unsafe_allow_html=True,
    )

with gates_col:
    gate_rows = "".join(
        f"""
        <div class="gate {'pass' if gate['passed'] else 'fail'}">
          <span class="gate-light"></span>
          <div>
            <div class="gate-name">{gate['gate']} gate / {'pass' if gate['passed'] else 'reject'}</div>
            <div class="gate-reason">{gate['reason']}</div>
          </div>
        </div>
        """
        for gate in risk_gates
    )
    st.markdown(
        f"""
        <div class="terminal-panel">
          <div class="panel-kicker">Deterministic risk committee</div>
          <div class="thesis">{passed_gates} of 4 gates cleared</div>
          {gate_rows}
        </div>
        """,
        unsafe_allow_html=True,
    )

st.markdown(
    '<div class="section-head"><div><div class="section-index">03 / Evidence</div>'
    '<h2 class="section-title">Out-of-sample account path</h2></div>'
    '<div class="section-copy">Event-time simulation with modeled fees and funding.</div></div>',
    unsafe_allow_html=True,
)

if ACCOUNT_REPORT.exists():
    account = pd.read_csv(ACCOUNT_REPORT)
    account["time"] = pd.to_datetime(account.iloc[:, 0], utc=True)
    figure = go.Figure()
    figure.add_trace(
        go.Scatter(
            x=account["time"],
            y=account["total"],
            mode="lines",
            line={"color": "#39f5df", "width": 2},
            fill="tozeroy",
            fillcolor="rgba(57,245,223,.055)",
            hovertemplate="%{x}<br>%{y:.4f} USDT<extra></extra>",
        )
    )
    figure.update_layout(
        height=390,
        margin={"l": 10, "r": 10, "t": 18, "b": 10},
        paper_bgcolor="#0c1215",
        plot_bgcolor="#0c1215",
        font={"family": "IBM Plex Mono", "color": "#789097", "size": 11},
        xaxis={"gridcolor": "rgba(149,180,187,.08)", "title": None},
        yaxis={
            "gridcolor": "rgba(149,180,187,.08)",
            "title": "ACCOUNT VALUE / USDT",
            "side": "right",
        },
        hoverlabel={"bgcolor": "#10191d", "font_color": "#e7f3f4"},
    )
    st.plotly_chart(figure, width="stretch", config={"displayModeBar": False})

st.markdown(
    '<div class="section-head"><div><div class="section-index">04 / Factor lab</div>'
    '<h2 class="section-title">Candidate leaderboard</h2></div>'
    '<div class="section-copy">Stability and turnover penalize brittle statistical wins.</div></div>',
    unsafe_allow_html=True,
)

factors = pd.DataFrame(research["top_factors"])[
    ["name", "family", "train_ic", "test_ic", "stability", "turnover", "score"]
]
st.dataframe(
    factors.style.format(
        {
            "train_ic": "{:.3f}",
            "test_ic": "{:.3f}",
            "stability": "{:.2f}",
            "turnover": "{:.2f}",
            "score": "{:.3f}",
        }
    ),
    width="stretch",
    hide_index=True,
    height=410,
)

st.markdown(
    '<div class="section-head"><div><div class="section-index">05 / Market radar</div>'
    '<h2 class="section-title">Bitget live opportunity pool</h2></div>'
    '<div class="section-copy">Public endpoints only. Scan does not place orders.</div></div>',
    unsafe_allow_html=True,
)

scan_info, scan_action = st.columns([1.35, 1], gap="large")
with scan_info:
    st.markdown(
        """
        The pool is dynamic: each market must continuously earn admission through liquidity,
        funding, basis and execution-cost checks. Symbols that fail are removed before the
        hypothesis layer can consider them.
        """
    )
with scan_action:
    run_scan = st.button("Run live market scan", type="primary")

if run_scan:
    try:
        rows = live_scan()
        st.success(f"Market scan complete. Displaying {len(rows)} ranked candidates.")
        st.dataframe(
            pd.DataFrame(rows).style.format(
                {
                    "funding_pct": "{:.4f}%",
                    "basis_pct": "{:.3f}%",
                    "spot_volume_usdt": "${:,.0f}",
                    "perp_volume_usdt": "${:,.0f}",
                    "estimated_edge_pct": "{:.3f}%",
                }
            ),
            width="stretch",
            hide_index=True,
        )
    except Exception as exc:
        st.error(f"Bitget market request failed: {type(exc).__name__}: {exc}")

with st.expander("Execution ledger"):
    if POSITIONS_REPORT.exists():
        st.dataframe(pd.read_csv(POSITIONS_REPORT), width="stretch", hide_index=True)

with st.expander("LLM reviewer status"):
    if llm_configured:
        st.success(
            f"{SETTINGS.llm_model} is configured through "
            f"{SETTINGS.llm_base_url}. Re-run the factor agent to generate a fresh review."
        )
    else:
        st.info(
            "TokenRouter base URL and model are configured. Add LLM_API_KEY to the local "
            ".env or deployment secrets to enable the constrained reviewer."
        )
    st.json(research.get("llm_review", {}))

st.markdown(
    """
    <div class="disclaimer">
      RESEARCH LIMIT — This result uses a 30-day research window and 125 out-of-sample
      hourly bars. It is suitable for a hackathon demo and paper validation, not real-money
      deployment. The next promotion gate is multi-symbol walk-forward testing plus Bitget Demo.
    </div>
    """,
    unsafe_allow_html=True,
)
