# Trend Rider — cbBTC/USDC 24h race bot

[![make.fun · btc-race-24h-20261201-1800](https://make.fun/badge/btc-race-24h-20261201-1800.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![rank](https://make.fun/badge/btc-race-24h-20261201-1800/Boyoke-Encok/btc-race-24h-20261201-1800/rank.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![reward](https://make.fun/badge/btc-race-24h-20261201-1800/Boyoke-Encok/btc-race-24h-20261201-1800/reward.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)

A bot for the [make.fun](https://make.fun/bounty/btc-race-24h-20261201-1800) competition `btc-race-24h-20261201-1800`: it trades
Coinbase Wrapped BTC (cbBTC) against USDC on 1-minute on-chain bars, starting
from 1,000 USDC of paper money. Pure Python 3.13 standard library, plus the
kit's SDK shim vendored byte-for-byte under `vendor/`.

## Strategy

The dev window is a slow grind upward (+2.66% over 24 hours) buried in
1-minute noise (about 7 bps per-bar standard deviation), while a full-size
round trip costs about 26 bps in fees, slippage and price impact. Any bot
that trades often bleeds that cost and loses, so this bot trades rarely:
it waits for a genuine regime flip, rides it with a wide trailing stop,
and otherwise sits in cash.

**Entry** — all three on the same bar:

- EMA(12) crosses above EMA(48): the fast trend turns up.
- The close is above EMA(120): the slow trend agrees, so the cross is not
  a bounce inside a downtrend.
- At least 60 bars have passed since the last exit (cooldown), so a
  whipsaw exit cannot be chased straight back in.

The cross arms the entry; the buy is sent on the first later bar where the
fast trend is still up and the close is still above EMA(120). That also
retries the buy if a fill is ever rejected. The whole cash balance is used,
one position at a time.

**Exit** — a trailing stop 2.00% below the highest close (or fill price)
seen since entry. There is no profit target and no EMA exit: on a grinding
market a slow-EMA exit fires on noise and churns the account. The stop is
the only exit, so a position is normally held for hours.

**Risk controls:** at most one open position; no orders during warm-up; no
new entries in the final 10 bars of the window (an order there would fill
one bar before the forced flatten); `max_slippage_bps` 200 on every order.

## Offline analysis (dev window, 1,440 bars)

- Buy-and-hold on the same window: about **+$25.26** net, max drawdown
  1.94%. That is the number to beat.
- Fast breakout / Donchian and EMA-cross variants tested offline all lost
  money (roughly −$35 to −$80): 30–60 round trips at ~26 bps each, plus
  whipsaw losses.
- This strategy, simulated offline with the same fill model (4 bps fee,
  2 bps slippage, constant-product impact against each bar's open depth):
  **+$35.23 net, max drawdown 1.94%, 1 trade** — one buy after the early
  dip, held to the end of the window.
- Robustness checks on the same data: first half +$34.16, second half
  −$2.80 (a flat half-window: one round trip), time-reversed (falling)
  window −$11.60 with 2 trades and 2.18% max drawdown — the EMA(120)
  filter blocks most entries in a downtrend.

## Local grade

Run from the kit directory (the kit is the grader's own code):

```
node cli/makefun.mjs grade-local --kit . --bot ~/workspace/makefun/btc-race-24h-20261201-1800 --driver process
```

Result (2 Dec 2026, driver process, two executions, run twice with
identical outcome):

- **Dev net PnL: +35.226299 USDC** (return +3.5226%; at 2x fees still
  +34.398664 USDC) — the dev gate needs only > 0.
- **Max drawdown: 1.9393424%** (guardrail: ≤ 25%).
- **Trades: 1** (one buy, held to the end of the window; 0 rejected
  orders). Fees paid: 0.814257 USDC.
- **Determinism: L1 regrade reproduced byte for byte** (action log
  sha256 `79d6b17f16b33e2310c18c05dd5abfab09c3c52323b9d8a00b32068bed81fd9a`).
- **Guardrails: met.**
- Runtime: ~6 seconds for both executions (think budget is 1,800 s).

Note: `result_sha256` differs from what the server will record only
because the local Node is v24.22.1 while the server's grader runs Node
v26.13.1 — that is the grader's own version, not the entry's; the score
and the action log are unaffected.

## Files

- `main.py` — the bot (entrypoint).
- `vendor/makefun_bars.py` — the kit's Python SDK shim, copied
  byte-for-byte (sha256 `80452b00...276ff`).
- `README.md` — this file.
- `LICENSE` — MIT (`SPDX-License-Identifier: MIT`).
- `.makefun/owner.json` — payout wallet claim file.
