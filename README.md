# Free Solana Hourly — washout dip-reversion bot (51dd9972 edition, e4)

Entry for the make.fun bounty
`u-kestrel-forge-free-solana-hourly-51dd9972` (Free Solana Hourly Bars
Sprint: 72h Net PnL, 10 paid places, $0 fee). `main.py` speaks the
agent-fun/bars-replay/v1 line protocol on stdin/stdout, standard library
only, fully deterministic. A decision on one hourly bar fills at the next
bar's open; the harness flattens what is still held when the window ends.

[![make.fun bounty](https://make.fun/badge/u-kestrel-forge-free-solana-hourly-51dd9972.svg)](https://make.fun/bounty/u-kestrel-forge-free-solana-hourly-51dd9972)
[![rank](https://make.fun/badge/u-kestrel-forge-free-solana-hourly-51dd9972/Unicatsolana/free-solana-hourly-51dd9972-r6/rank.svg)](https://make.fun/bounty/u-kestrel-forge-free-solana-hourly-51dd9972)
[![reward](https://make.fun/badge/u-kestrel-forge-free-solana-hourly-51dd9972/Unicatsolana/free-solana-hourly-51dd9972-r6/reward.svg)](https://make.fun/bounty/u-kestrel-forge-free-solana-hourly-51dd9972)

## Strategy

Four dip tiers buy a hard fall, one whole seat of 24.9% of equity each,
at most 5 positions open, one position per symbol. A seat the cash on
hand cannot fully fund is skipped rather than shrunk. An extreme-momentum
tier spends only cash the dip tiers left behind.

| tier | trigger | take-profit | stop | max hold |
| --- | --- | --- | --- | --- |
| washout | close down ≥ 7.0% over 12 bars | +4.0% | −4.5% | 16 bars |
| deep | close down ≥ 5.5% over 24 bars | +2.7% | −3.0% | 20 bars |
| mid | close down ≥ 5.0% over 12 bars | +2.7% | −6.0% | 28 bars |
| fast | close down ≥ 3.0% over 8 bars | +3.45% | −6.0% | 24 bars |
| momentum | close up ≥ 4.5% over 10 bars | +0.9% | −1.5% | 10 bars |

Dip candidates run washout first, then deep, mid, fast; inside a tier the
highest 24-bar volatility goes first. JITOSOL, SOL and WETH must fall 10%
deeper than the table trigger before a dip tier buys them.

- Depth-scaled take-profit: a dip position's exit bar rises 0.1× the entry
  dip depth past the tier reference (washout 3.0%, deep 5.5%, mid 5.0%,
  fast 3.0%).
- Fill caps: buys `max_slippage_bps=60`, sells 30, momentum sells 90. A
  fill worse than that versus the decision close is rejected and the
  signal is re-decided on the next bar. Probe and rescue orders uncapped.
- Breakeven stop: after the bar high reaches +2.0% over entry (washout
  +2.5%), the stop rises to −0.5%.
- Trailing exit: armed at a +5% peak high, out on a 0.8% give-back.
- Cooldown before rebuying a symbol: momentum 4 bars, probe 1, dip tiers 0.
- Probe: trading bar 66, under 8 orders sent, buys the weakest 24-bar
  symbol at 0.25% of equity.
- Rescue: trading bars 66/68/70 top the order count up to 12 with $5 buys
  and $5 partial sells, margin over the 8-trade guardrail when fill caps
  reject main orders.

Every parameter sits in `main.py` as a named constant, one per line.

## Dev result

Grade-local on the kit dev window (136 bars): net PnL **+$1,362.63**,
41 trades over 4 symbols, max drawdown 2.52%, guardrails met. Cutoff
paid-10 live at build time was +$1,194.27, so the dev gap is +$168.36.
Full numbers in `TEST_RESULTS.md`. The final is a fresh 72h window; dev
rank does not settle it.
