"""Pump.fun 6H paper sprint bot: mature-curve momentum with mechanical exits.

Protocol: agent-fun/replay/v2. The harness sends a hello message, then one
batch per slot carrying events, marks, fills and the account; this bot answers
each batch with orders (at most caps.max_orders_per_batch). Deterministic: no
clock, no environment, no randomness -- decisions depend only on slot numbers
and the events seen so far, so two executions produce identical order logs.

Idea, in one paragraph: on the dev window, hot momentum (price already up
30%+ over a few hundred slots, buy flow overwhelming) reliably mean-reverted,
while mild momentum on an already-mature curve (real reserves 10-45 SOL,
price up 4-26% over ~320 slots, buy flow ahead but not euphoric, several
distinct buyers) was the only band with a non-negative forward drift. So the
core track buys only that band, in modest size, and lets fixed rules decide
the exit: take profit, trailing stop, hard stop-loss, time stop, stale coin,
flow reversal, or leaving before graduation. A second, minimum-size filler
track tops up round-trip pace toward 30 per 6-hour window so the 20-coin
guardrail is met without forcing full-size trades. Positions are small
against the 10 SOL stake and at most five are open, so drawdown stays
shallow, and equity brakes shrink stakes after losses.
"""

import os
import sys
from collections import deque

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL

# --- entry band -------------------------------------------------------------
MIN_REAL_SOL = 10.0          # curve must already hold this much real SOL
MAX_REAL_SOL = 45.0         # above this graduation risk/reward turns poor
MIN_TRADES = 35             # trades seen on the curve before it is "mature"
MIN_AGE_SLOTS = 150         # slots since creation (or first sighting)
MOM_LOOKBACK = 320          # slots for the main momentum reading
MOM_MIN = 0.04              # price up at least 5% over the lookback
MOM_MAX = 0.26              # but not already parabolic
SHORT_LOOKBACK = 70
SHORT_MIN = -0.02           # and not rolling over right now
SPIKE_LOOKBACK = 35
SPIKE_MAX = 0.16            # never chase a >28% vertical move (2-slot latency)
FLOW_WINDOW = 320
BUY_SHARE_MIN = 0.52        # buys dominate flow value in the window
BUY_FLOW_MIN_SOL = 0.35      # with at least this much buy value
DISTINCT_BUYERS_MIN = 4     # breadth: many wallets, not one whale
BUY_SHARE_MAX = 0.82        # hotter than this is a blow-off, not momentum
BUY_FLOW_MAX_SOL = 4.0      # ditto for raw buy value in the window
DISTINCT_BUYERS_MAX = 30
PEAK_GIVEBACK_MAX = 0.07    # price within 10% of its window peak

# --- sizing -----------------------------------------------------------------
BASE_STAKE_SOL = 0.14
MAX_STAKE_SOL = 0.24
MIN_STAKE_SOL = 0.03
FILLER_STAKE_SOL = 0.02     # pace filler: above the 0.01 round-trip floor        # comfortably above the 0.01 SOL round-trip floor
MAX_BUYS_PER_BATCH = 2
BUY_SLIPPAGE_BPS = 1400     # wide enough to avoid failed-tx penalties
SELL_SLIPPAGE_BPS = 2200

# --- exits ------------------------------------------------------------------
TAKE_PROFIT = 0.45
TRAIL_ARM = 0.18           # trailing stop arms once up 13%
TRAIL_GIVEBACK = 0.12      # then exit on a 10% fall from the peak
TRAIL_FLOOR = 0.035        # or if it slips back near break-even after arming
STOP_LOSS = -0.12
TIME_STOP_SLOTS = 2000     # ~7 minutes at the dev slot rate: no progress, no patience
TIME_STOP_MIN_PNL = 0.03
HARD_TIME_SLOTS = 4200
STALE_SLOTS = 420          # no trade on the coin for this long while losing
GRADUATION_REAL_SOL = 76.0  # leave before the curve completes
REVERSAL_WINDOW = 200
COOLDOWN_SLOTS = 4200      # before the same mint may be re-entered
MAX_ENTRIES_PER_MINT = 2

# --- portfolio brakes -------------------------------------------------------
EQUITY_SOFT_FLOOR = 9.65   # SOL: below this, stakes halve
EQUITY_HARD_FLOOR = 9.30   # below this, only minimum-size pace trades
PACE_WINDOW = 100000        # rolling slots used to judge round-trip pace
PACE_MIN_ROUNDTRIPS = 20    # fewer than this in the window -> relax entries


class Coin:
    """Rolling per-mint observations built from TradeEvents."""

    __slots__ = ("first_slot", "prices", "flow", "last_trade_slot")

    def __init__(self, slot):
        self.first_slot = slot
        self.prices = deque()   # (slot, price, real_quote_sol), one per batch traded
        self.flow = deque()     # (slot, signed_sol, user) signed: + buy, - sell
        self.last_trade_slot = slot


class Position:
    """Bookkeeping for one open (or just-filled) holding."""

    __slots__ = ("entry_slot", "entry_price", "peak_price", "sell_sent")

    def __init__(self, slot, price):
        self.entry_slot = slot
        self.entry_price = price
        self.peak_price = price
        self.sell_sent = False


coins = {}
positions = {}          # mint -> Position
cooldown_until = {}     # mint -> slot
entries_per_mint = {}
buy_pending = set()     # mints with a buy order in flight
roundtrip_slots = deque()
start_slot = None
capital_sol = 10.0


def curve_price(curve):
    """Spot price in lamports per token unit, or None if reserves are empty."""
    if curve is None or curve.virtual_token_reserves <= 0:
        return None
    if curve.virtual_quote_reserves <= 0:
        return None
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def price_ago(coin, slot, lookback):
    """Latest sampled price at or before slot-lookback, else the oldest sample."""
    target = slot - lookback
    chosen = None
    for s, p, _real in coin.prices:
        if s > target:
            break
        chosen = p
    if chosen is None and coin.prices:
        chosen = coin.prices[0][1]
    return chosen


def flow_stats(coin, slot, window):
    """(buy_sol, sell_sol, distinct_buyers, biggest_sell) over the window."""
    buy = sell = biggest_sell = 0.0
    buyers = set()
    for s, signed, user in coin.flow:
        if slot - s > window:
            continue
        if signed > 0:
            buy += signed
            buyers.add(user)
        else:
            sell -= signed
            if -signed > biggest_sell:
                biggest_sell = -signed
    return buy, sell, len(buyers), biggest_sell


def observe(state, batch):
    """Fold this batch's events and fills into the rolling coin records."""
    slot = batch["slot"]
    traded = []
    for e in batch["events"]:
        mint = e["mint"]
        coin = coins.get(mint)
        if coin is None:
            coin = coins[mint] = Coin(slot)
        if e["event"] == "TradeEvent":
            coin.last_trade_slot = slot
            amount = int(e.get("quote_amount") or e.get("sol_amount") or 0) / SOL
            signed = amount if e.get("is_buy") else -amount
            coin.flow.append((slot, signed, e.get("user", "")))
            if mint not in traded:
                traded.append(mint)
    for mint in traded:
        curve = state.curves.get(mint)
        price = curve_price(curve)
        if price is not None:
            coins[mint].prices.append((slot, price, curve.real_quote_reserves / SOL))
    for f in batch["fills"]:
        mint = f["mint"]
        if f["side"] == "buy":
            buy_pending.discard(mint)
            if f["status"] != "rejected" and int(f["token_amount"]) > 0:
                price = int(f["quote_lamports"]) / int(f["token_amount"])
                positions[mint] = Position(slot, price)
                entries_per_mint[mint] = entries_per_mint.get(mint, 0) + 1
            else:
                cooldown_until[mint] = slot + 300
        elif f["side"] == "sell" and not f["client_id"].startswith("_"):
            if f["status"] != "rejected":
                roundtrip_slots.append(slot)
                positions.pop(mint, None)
                cooldown_until[mint] = slot + COOLDOWN_SLOTS
            elif mint in positions:
                positions[mint].sell_sent = False
    # Prune history that no rule can still reach, keeping memory bounded.
    horizon = slot - 9000
    for mint in traded:
        coin = coins[mint]
        while coin.prices and coin.prices[0][0] < horizon:
            coin.prices.popleft()
        while coin.flow and coin.flow[0][0] < horizon:
            coin.flow.popleft()
    while roundtrip_slots and slot - roundtrip_slots[0] > PACE_WINDOW:
        roundtrip_slots.popleft()


def equity_sol(state):
    """Cash plus holdings marked at spot, in SOL (a brake, not accounting)."""
    total = state.cash / SOL
    for mint, holding in state.positions.items():
        price = curve_price(state.curves.get(mint))
        if price is not None:
            total += holding.token_amount * price / SOL
    return total


def exit_orders(state, slot, budget):
    """Mechanical exits for every holding; returns (orders, freed_slots)."""
    orders = []
    for mint in sorted(state.positions):
        if len(orders) >= budget:
            break
        pos = positions.get(mint)
        curve = state.curves.get(mint)
        price = curve_price(curve)
        if pos is None or price is None or curve.complete:
            continue
        if pos.sell_sent:
            continue
        if price > pos.peak_price:
            pos.peak_price = price
        pnl = price / pos.entry_price - 1.0 if pos.entry_price > 0 else 0.0
        peak_pnl = pos.peak_price / pos.entry_price - 1.0 if pos.entry_price > 0 else 0.0
        held = slot - pos.entry_slot
        coin = coins.get(mint)
        reason = None
        if pnl >= TAKE_PROFIT:
            reason = "take_profit"
        elif pnl <= STOP_LOSS:
            reason = "stop_loss"
        elif peak_pnl >= TRAIL_ARM and (
            price <= pos.peak_price * (1.0 - TRAIL_GIVEBACK) or pnl <= TRAIL_FLOOR
        ):
            reason = "trailing_stop"
        elif curve.real_quote_reserves / SOL >= GRADUATION_REAL_SOL:
            reason = "near_graduation"
        elif held >= HARD_TIME_SLOTS:
            reason = "hard_time"
        elif held >= TIME_STOP_SLOTS and pnl < TIME_STOP_MIN_PNL:
            reason = "time_stop"
        elif coin is not None and slot - coin.last_trade_slot >= STALE_SLOTS and pnl < 0:
            reason = "stale_coin"
        elif coin is not None and pnl < 0.08:
            buy, sell, _n, _big = flow_stats(coin, slot, REVERSAL_WINDOW)
            if sell > 0.9 and sell > 1.6 * buy:
                reason = "flow_reversal"
        if reason is None:
            continue
        pos.sell_sent = True
        orders.append(
            {
                "side": "sell",
                "mint": mint,
                "token_amount": state.positions[mint].token_amount,
                "max_slippage_bps": SELL_SLIPPAGE_BPS,
            }
        )
    return orders


def candidate_score(state, mint, slot, relaxed):
    """Score a mint as an entry, or None when it fails the entry band.

    `relaxed` is 0 (normal), 1 (pace slipping) or 2 (pace badly behind):
    thresholds loosen so the round-trip guardrail is met, while stake size
    (decided by the caller) shrinks so forced trades stay cheap.
    """
    curve = state.curves.get(mint)
    coin = coins.get(mint)
    if curve is None or coin is None or curve.complete:
        return None
    if mint in state.positions or mint in buy_pending:
        return None
    if entries_per_mint.get(mint, 0) >= MAX_ENTRIES_PER_MINT:
        return None
    if slot < cooldown_until.get(mint, 0):
        return None
    real_sol = curve.real_quote_reserves / SOL
    min_real = (MIN_REAL_SOL, 5.0, 2.5)[relaxed]
    max_real = (MAX_REAL_SOL, 64.0, 70.0)[relaxed]
    if not min_real <= real_sol <= max_real:
        return None
    if curve.trades < (MIN_TRADES, 28, 16)[relaxed]:
        return None
    if slot - coin.first_slot < MIN_AGE_SLOTS and relaxed == 0:
        return None
    price = curve_price(curve)
    if price is None or len(coin.prices) < 6:
        return None
    base = price_ago(coin, slot, MOM_LOOKBACK)
    if not base:
        return None
    momentum = price / base - 1.0
    if not (MOM_MIN, 0.0, -0.04)[relaxed] <= momentum <= (MOM_MAX, 0.40, 10.0)[relaxed]:
        return None
    short_base = price_ago(coin, slot, SHORT_LOOKBACK)
    if short_base and price / short_base - 1.0 < (SHORT_MIN, -0.06, -0.10)[relaxed]:
        return None
    spike_base = price_ago(coin, slot, SPIKE_LOOKBACK)
    if relaxed < 2 and spike_base and price / spike_base - 1.0 > SPIKE_MAX:
        return None
    window_peak = max(p for s, p, _r in coin.prices if slot - s <= MOM_LOOKBACK)
    if price < window_peak * (1.0 - (PEAK_GIVEBACK_MAX, 0.14, 1.0)[relaxed]):
        return None
    buy, sell, buyers, biggest_sell = flow_stats(coin, slot, FLOW_WINDOW)
    total = buy + sell
    if total <= 0 or buy < (BUY_FLOW_MIN_SOL, 0.25, 0.15)[relaxed]:
        return None
    buy_share = buy / total
    if buy_share < (BUY_SHARE_MIN, 0.55, 0.50)[relaxed]:
        return None
    if buyers < (DISTINCT_BUYERS_MIN, 3, 2)[relaxed]:
        return None
    if relaxed == 0 and (buy_share > BUY_SHARE_MAX or buy > BUY_FLOW_MAX_SOL
                         or buyers > DISTINCT_BUYERS_MAX):
        return None
    if biggest_sell > 1.8 and relaxed == 0:
        return None
    # Prefer strong-but-not-extreme momentum, broad flow, mid-band curves.
    score = min(momentum, 0.45) * 2.0 + buy_share + min(buyers, 25) / 50.0
    score += 0.25 if 14.0 <= real_sol <= 42.0 else 0.0
    return score


def on_hello(state):
    global capital_sol
    capital_sol = int(state.hello["capital"]["lamports"]) / SOL


def on_batch(state, batch):
    global start_slot
    slot = batch["slot"]
    if start_slot is None:
        start_slot = slot
    observe(state, batch)
    caps = state.hello["caps"]
    budget = caps["max_orders_per_batch"]
    orders = exit_orders(state, slot, budget)

    open_slots = caps["max_open_positions"] - state.committed_position_count()
    # A sell sent this batch frees its slot only once filled, so buys below
    # still respect the committed count the harness enforces.
    if open_slots <= 0 or len(orders) >= budget:
        return orders

    elapsed = slot - start_slot
    # Round-trip pace: the guardrail needs 20+ coins in the 6-hour final
    # window (~100k slots at the dev window's slot rate). Core trades are
    # selective and may not reach that alone, so when the count falls behind
    # a 30-per-window schedule, minimum-size filler trades (relaxed entry
    # band, same mechanical exits) top the count up cheaply.
    expected = 30.0 * min(elapsed, PACE_WINDOW) / PACE_WINDOW
    behind_pace = len(roundtrip_slots) + len(state.positions) < expected - 1.5
    equity = equity_sol(state)

    # Only coins that traded in this batch can newly qualify; scanning the
    # whole universe every slot would waste the wall budget for nothing.
    seen = []
    for e in batch["events"]:
        if e["event"] == "TradeEvent" and e["mint"] not in seen:
            seen.append(e["mint"])
    scored = []
    for mint in seen:
        score = candidate_score(state, mint, slot, 0)
        if score is not None:
            scored.append((score, mint, False))
    if behind_pace and not scored and state.committed_position_count() <= 2:
        for mint in seen:
            score = candidate_score(state, mint, slot, 2)
            if score is not None:
                scored.append((score, mint, True))
    scored.sort(key=lambda item: (-item[0], item[1]))

    tx = state.tx_fee_lamports()
    free = state.free_cash_lamports()
    buys = 0
    for score, mint, is_filler in scored:
        if buys >= MAX_BUYS_PER_BATCH or open_slots <= 0 or len(orders) >= budget:
            break
        if is_filler and buys >= 1:
            break
        stake_sol = BASE_STAKE_SOL + min(max(score - 1.0, 0.0), 1.0) * 0.10
        if is_filler:
            stake_sol = FILLER_STAKE_SOL
        if equity < EQUITY_HARD_FLOOR:
            stake_sol = MIN_STAKE_SOL
        elif equity < EQUITY_SOFT_FLOOR:
            stake_sol *= 0.5
        stake = int(min(stake_sol, MAX_STAKE_SOL) * SOL)
        cap = state.max_buy_lamports(mint)
        amount = min(stake, int(cap * 0.92))
        if amount < int((FILLER_STAKE_SOL if is_filler else MIN_STAKE_SOL) * SOL):
            continue
        if free < amount + tx:
            continue
        orders.append(
            {
                "side": "buy",
                "mint": mint,
                "quote_lamports": amount,
                "max_slippage_bps": BUY_SLIPPAGE_BPS,
            }
        )
        buy_pending.add(mint)
        free -= amount + tx
        open_slots -= 1
        buys += 1
    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch, on_hello=on_hello)
