# Fee-Aware Carry Agent

## 策略

This Playbook manages a dynamic pool of small-cap Bitget markets. At every
funding settlement it recalculates funding persistence, positive-rate ratio,
average funding and basis health. Eligible symbols enter the active pool;
temporary failures move back to watch. Trades are allowed only while a symbol
is active and its projected carry covers fees, slippage and the safety margin.

## 开仓

The strategy opens only when the Agent has admitted the symbol to the active
pool and recent funding remains positive. Every entry represents an
equal-notional spot purchase and perpetual short.

## 平仓

The pair closes when the Agent removes the symbol from the active pool, funding
turns non-positive, basis moves beyond the adverse limit, or the holding limit
is reached.

## 参数

Margin budget caps the portfolio allocation. Notional per pair determines the
capital assigned to each independent spot and perpetual hedge. The symbol list
controls which Bitget markets the Agent compares.

## 风险

Funding reversals, basis expansion, fees, slippage, thin liquidity and
asynchronous fills can remove the expected edge. Hourly closing prices cannot
reproduce exact order-book execution, so the model includes an explicit
slippage charge and safety margin. Historical performance is evidence for the
decision logic, not a guarantee of future profit.
