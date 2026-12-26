# Regime-Gated Momentum Rotation (Solana 1H Paper)

[![make.fun](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-00ada55c.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-00ada55c?utm_source=github&utm_medium=readme&utm_campaign=bounty)
[![rank](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-00ada55c/gregorionainggolan8-tech/makefun-u-bryanphan-solana-1h-bar-paper-00ada55c/rank.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-00ada55c?utm_source=github&utm_medium=readme&utm_campaign=bounty)
[![reward](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-00ada55c/gregorionainggolan8-tech/makefun-u-bryanphan-solana-1h-bar-paper-00ada55c/reward.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-00ada55c?utm_source=github&utm_medium=readme&utm_campaign=bounty)

Deterministic paper-trading bot for the `agent-fun/bars-replay/v1` protocol
(hello / batch / orders over stdin-stdout, 1h bars). No real funds, no
network, no model calls at run time; Python standard library only, with the
kit's `makefun_bars` shim vendored under `vendor/`.

## Strategy

Chosen idea: regime-gated cross-sectional momentum rotation — it fits a
72-hour unseen final with no warm-up because it can beat buy-and-hold both
by concentrating in the strongest names in an uptrend and by sitting in
cash in a downtrend, while 6-hour rebalancing keeps the 15 bps/side cost
from eating the edge.

- Every 6 bars, rank the universe by blended 6h/12h log-return momentum,
  gated by price above its trailing 24h mean.
- Hold up to 3 names clearing +1% momentum at ~24% weight each (under the
  25% cap); otherwise cash.
- Exit any bar on a 6% trailing stop from the peak close since entry
  (12-bar cooldown), or at a rebalance when displaced.
- 6%-of-equity hysteresis band limits turnover; late in a short window
  with too few orders, selectivity relaxes to meet the minimum-trades
  guardrail.

## Run

```sh
python3 main.py   # speaks bars-replay/v1 on stdin/stdout
```

## License

MIT — see `LICENSE`.
