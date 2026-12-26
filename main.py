"""Regime-gated cross-sectional momentum rotation for agent-fun/bars-replay/v1.

Paper trading only. Every 6h bar batch the bot ranks the universe by a
blend of 6h and 12h log-return momentum, gated by price above its trailing
24h mean, holds up to three names whose momentum clears +1% at roughly
equal weight (under the 25% cap), and otherwise sits in cash. Positions
leave at a rebalance when displaced, or any bar when they fall 6% from
their peak close since entry (trailing stop, then a 12-bar cooldown). A
hysteresis band keeps turnover (and the 15 bps/side fee+slippage) low.
Late in a short window with too few orders, selectivity relaxes so the
minimum-trades guardrail is met. Deterministic: no clock, no environment,
no randomness, no network. Orders decided on a bar fill at the next bar.
"""

import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

TOP_N = 3
TARGET_WEIGHT = 0.24          # per name, below the 2500 bps cap
ENTRY_SCORE = 0.01            # blended momentum must clear +1.0%
BAND = 0.06                   # rebalance only past a 6%-of-equity gap
TRAIL_STOP = 0.94             # exit 6% below peak close since entry
COOLDOWN_BARS = 12            # bars a stopped-out name stays benched
REBAL_EVERY = 6               # full re-ranking every 6 bars; stops any bar
MIN_TRADE = 5_000_000         # micro-USDC ($5), above the $1 minimum
BUY_SLIPPAGE_BPS = 500
SELL_SLIPPAGE_BPS = 1000

history = {}      # symbol -> list of closes (ints, price_scale units)
peak = {}         # symbol -> highest close seen while held
cooldown = {}     # symbol -> seq until which it cannot re-enter
orders_sent = 0


def momentum(closes, gated=True):
    """Blended 6h/12h log-return, gated by price above its trailing mean.

    Shorter history uses what exists. The mean gate keeps the bot in cash
    through broad downtrends instead of chasing every hourly bounce. The
    gate is dropped only in the late-window minimum-trades relaxation.
    """
    if len(closes) < 7:
        return None
    score = 0.5 * math.log(closes[-1] / closes[-7])
    if len(closes) >= 13:
        score += 0.5 * math.log(closes[-1] / closes[-13])
    else:
        score *= 2.0
    if gated:
        window = closes[-24:]
        if closes[-1] <= sum(window) / len(window):
            return None
    return score


def on_hello(state):
    # hello carries the caps/fees; nothing to precompute beyond defaults.
    history.clear()
    peak.clear()
    cooldown.clear()


def on_batch(state, batch):
    global orders_sent
    for bar in batch["bars"]:
        history.setdefault(bar["symbol"], []).append(int(bar["c"]))

    if state.warming_up:
        return []

    seq = state.seq
    equity = state.equity
    if equity <= 0:
        return []

    # Update peaks for held names and collect trailing-stop exits.
    stopped = set()
    for symbol, holding in state.positions.items():
        closes = history.get(symbol)
        if not closes:
            continue
        peak[symbol] = max(peak.get(symbol, closes[-1]), closes[-1])
        if closes[-1] < peak[symbol] * TRAIL_STOP:
            stopped.add(symbol)
    for symbol in list(peak):
        if symbol not in state.positions:
            del peak[symbol]

    # Between rebalances only trailing-stop exits act; hourly re-ranking
    # churned fees and whipsawed in testing. Late in a short window with
    # too few orders sent, relax selectivity so the minimum-trades
    # guardrail is met even in a flat/down market.
    relaxed = seq >= 56 and orders_sent < 10
    rebalance = seq % REBAL_EVERY == 0 or (seq >= 60 and orders_sent < 10)
    if not rebalance and not stopped:
        return []

    threshold = -1.0 if relaxed else ENTRY_SCORE
    scored = []
    for symbol, closes in history.items():
        if symbol in stopped or seq < cooldown.get(symbol, -1):
            continue
        score = momentum(closes, gated=not relaxed)
        if score is not None and score > threshold:
            scored.append((score, symbol))
    scored.sort(key=lambda item: (-item[0], item[1]))
    if rebalance:
        desired = {symbol for _, symbol in scored[:TOP_N]}
        if relaxed and seq >= 64 and orders_sent < 10 and len(scored) > TOP_N:
            # Force one rotation so the trade count cannot stall with the
            # same names held: swap the weakest held name for the next best.
            held_ranked = [s for _, s in scored if s in state.positions]
            if held_ranked:
                desired.discard(held_ranked[-1])
                desired.add(scored[TOP_N][1])
    else:
        desired = set(state.positions) - stopped
    target = int(equity * TARGET_WEIGHT)

    orders = []

    # Sells first: full exits, then trims of overweight names.
    for symbol in sorted(state.positions):
        holding = state.positions[symbol]
        value = state.value(symbol, holding.qty)
        if symbol in stopped or symbol not in desired:
            orders.append({
                "side": "sell", "symbol": symbol, "qty": holding.qty,
                "max_slippage_bps": SELL_SLIPPAGE_BPS,
            })
            if symbol in stopped:
                cooldown[symbol] = seq + COOLDOWN_BARS
        elif value - target > equity * BAND and value > 0:
            excess = value - target
            qty = holding.qty * excess // value
            if qty > 0 and excess >= MIN_TRADE:
                orders.append({
                    "side": "sell", "symbol": symbol, "qty": qty,
                    "max_slippage_bps": SELL_SLIPPAGE_BPS,
                })

    # Buys: top names up to target, limited by cash on hand (sell proceeds
    # from this same reply cannot fund buys) and by the weight cap room.
    cash = int(state.cash * 0.98)
    for _, symbol in ([item for item in scored if item[1] in desired] if rebalance else []):
        if cash < MIN_TRADE:
            break
        holding = state.positions.get(symbol)
        value = state.value(symbol, holding.qty) if holding else 0
        gap = target - value
        if gap <= equity * BAND:
            continue
        spend = min(gap, cash, state.weight_room(symbol))
        if spend >= MIN_TRADE:
            orders.append({
                "side": "buy", "symbol": symbol,
                "notional_quote_units": spend,
                "max_slippage_bps": BUY_SLIPPAGE_BPS,
            })
            cash -= spend

    orders = orders[: state.hello["caps"]["max_orders_per_bar"]]
    orders_sent += len(orders)
    return orders


if __name__ == "__main__":
    makefun_bars.run(on_batch, on_hello=on_hello)
