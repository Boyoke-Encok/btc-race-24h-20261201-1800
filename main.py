"""Slow-trend rider for cbBTC/USDC on 1-minute bars (agent-fun/bars-replay/v1).

Strategy, in one paragraph: the dev window is a slow grind upward
(+2.66% over 24h) buried in 1-minute noise (~7 bps per-bar stdev), so any
bot that trades often bleeds the ~26 bps round-trip cost and loses. This bot
therefore trades rarely: it waits for a genuine regime flip, rides it with a
wide trailing stop, and otherwise sits in cash.

Entry (all three must hold on the same bar):
  * EMA(12) crosses above EMA(48) -- the fast trend turns up;
  * the close is above EMA(120) -- the slow trend agrees, so the cross is
    not a bounce inside a downtrend;
  * at least 60 bars have passed since the last exit (cooldown), so a
    whipsaw exit cannot be chased straight back in.
The cross arms the entry; the buy itself is sent on the first later bar
where the fast trend is still up and the close is still above EMA(120),
which also retries the buy if a fill is rejected. An arm goes stale after
120 bars without an entry and is dropped. The whole cash balance
is used, one position at a time.

Exit: a trailing stop 2.00% below the highest close (or fill price) seen
since entry. No profit target, no EMA exit: on a grinding market the
slow-EMA exit fires on noise and churns the account. The stop is the only
exit, so a position is normally held for hours.

Risk controls: at most one open position, full size only when flat, no
orders during warm-up, no new entries in the final 10 bars of the window
(an order there would fill one bar before the forced flatten), and
max_slippage_bps 200 on every order.

Determinism: every indicator is integer fixed-point arithmetic (EMAs are
kept scaled by 1,000,000 and updated with integer division), there is no
randomness, no wall clock, no environment read and no file read. The only
inputs are the bars and fills the harness sends, so two runs on the same
data produce byte-identical replies.
"""

import os
import sys

sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor")
)
import makefun_bars

SYMBOL = "CBBTC"

# Fixed-point scale for the exponential moving averages.
SCALE = 1_000_000
FAST_N = 12
SLOW_N = 48
FILTER_N = 120
# Trailing stop: sell when the close falls this far below the peak close
# seen since entry, in basis points (200 bps = 2.00%).
STOP_BPS = 200
# Bars that must pass after an exit before a new cross can arm an entry.
COOLDOWN_BARS = 60
# Largest fill move (from the latest close) an order tolerates, in bps.
MAX_SLIPPAGE_BPS = 200
# Do not open a new position this close to the end of the 1440-bar window.
LATE_BAR_GUARD = 1430


class TrendRider:
    """Per-run state. All of it derives from the bars the harness sends."""

    def __init__(self):
        self.ema_fast = None
        self.ema_slow = None
        self.ema_filter = None
        self.prev_fast_above_slow = None
        self.armed = False
        self.armed_seq = None
        self.peak_close = None
        self.last_exit_seq = -10 ** 9
        self.exit_sent = False

    def _ema_step(self, ema, close, n):
        # ema += (close - ema) * 2 / (n + 1), in fixed point.
        return ema + (close * SCALE - ema) * 2 // (n + 1)

    def on_batch(self, state, batch):
        # Fills first: they tell us a buy landed (peak starts at its price)
        # or a sell landed (the position is gone).
        for fill in batch.get("fills", []):
            if fill.get("symbol") != SYMBOL or fill.get("status") != "filled":
                continue
            if fill.get("side") == "buy":
                self.peak_close = int(fill["price"])
            elif fill.get("side") == "sell":
                self.peak_close = None
                self.exit_sent = False

        bar = None
        for candidate in batch.get("bars", []):
            if candidate.get("symbol") == SYMBOL:
                bar = candidate
                break
        if bar is None:
            # A minute with no bar for CBBTC: nothing to decide on.
            return []

        close = int(bar["c"])

        if self.ema_fast is None:
            self.ema_fast = close * SCALE
            self.ema_slow = close * SCALE
            self.ema_filter = close * SCALE
        else:
            self.ema_fast = self._ema_step(self.ema_fast, close, FAST_N)
            self.ema_slow = self._ema_step(self.ema_slow, close, SLOW_N)
            self.ema_filter = self._ema_step(self.ema_filter, close, FILTER_N)

        holding = state.positions.get(SYMBOL)
        qty = holding.qty if holding is not None else 0
        if qty > 0 and self.peak_close is not None:
            if close > self.peak_close:
                self.peak_close = close

        fast_above_slow = self.ema_fast > self.ema_slow
        crossed_up = (
            fast_above_slow
            and self.prev_fast_above_slow is not None
            and not self.prev_fast_above_slow
        )
        self.prev_fast_above_slow = fast_above_slow

        if state.warming_up:
            return []

        # A fresh cross-up arms the entry, but only outside the cooldown
        # after an exit, so a stop-out cannot re-arm on the same chop.
        # An arm goes stale after 120 bars: a cross that old is no longer
        # the regime flip it looked like, so it must not fire an entry.
        if crossed_up and state.seq - self.last_exit_seq >= COOLDOWN_BARS:
            self.armed = True
            self.armed_seq = state.seq
        if not fast_above_slow:
            self.armed = False
            self.armed_seq = None
        elif (
            self.armed
            and self.armed_seq is not None
            and state.seq - self.armed_seq > 120
        ):
            self.armed = False
            self.armed_seq = None

        if qty == 0:
            if (
                self.armed
                and fast_above_slow
                and close * SCALE > self.ema_filter
                and state.seq - self.last_exit_seq >= COOLDOWN_BARS
                and state.seq < LATE_BAR_GUARD
                and state.cash > 0
            ):
                return [
                    {
                        "side": "buy",
                        "symbol": SYMBOL,
                        "notional_quote_units": state.cash,
                        "max_slippage_bps": MAX_SLIPPAGE_BPS,
                    }
                ]
            return []

        # Holding: the trailing stop is the only exit.
        if (
            not self.exit_sent
            and self.peak_close is not None
            and close * 10_000 < self.peak_close * (10_000 - STOP_BPS)
        ):
            self.exit_sent = True
            self.last_exit_seq = state.seq
            self.armed = False
            return [
                {
                    "side": "sell",
                    "symbol": SYMBOL,
                    "qty": qty,
                    "max_slippage_bps": MAX_SLIPPAGE_BPS,
                }
            ]
        return []


def on_done(state, done):
    equity = state.equity / 1_000_000
    sys.stderr.write("trend-rider done: final equity %.6f USDC\n" % equity)


RIDER = TrendRider()


def main():
    makefun_bars.run(RIDER.on_batch, on_done=on_done)


if __name__ == "__main__":
    main()
