# Strategy — mild momentum on mature curves, mechanical exits, pace filler

Paper trading only, on the `pumpfun-replay/v2` harness (`agent-fun/replay/v2`):
10 SOL capital, at most 5 open positions, order cap 1% of a curve's real
reserves, 2-slot latency, ~1.25% curve fees per side plus a fixed tx fee.
Ranked by net PnL; guardrails are 20+ coins with a round trip of at least
0.01 SOL, max drawdown at most 50%, and net PnL above 0 to take a prize.

## What the dev data said

Bucketing the dev window (24 h, 1/16 mint sample) by features at entry and
measuring forward returns showed a consistent pattern: hot momentum was
toxic. Coins already up 30%+ over ~320 slots, or with buy share above ~0.75
and dozens of buyers in the window, fell hard over the next 30 minutes
(mean forward return roughly -20% to -40%). The only band with a
non-negative forward drift was mild momentum on a curve that already held
real SOL: price up roughly 5-20% over a few hundred slots, buy flow ahead
but not euphoric. That is the band the core track trades; everything else
is either ignored or traded only at minimum size for pace.

## Core entries

A coin qualifies when all of these hold on the batch it trades in:

- Real quote reserves between 10 and 45 SOL (mature, not newborn, not yet
  in the graduation scramble), at least 35 trades seen, at least 150 slots
  old.
- Momentum over 320 slots between +4% and +26%; not rolling over on the
  70-slot reading; no vertical spike (>16% in 35 slots) to chase through
  the 2-slot latency; price within 7% of its window peak.
- Buy flow over 320 slots at least 0.35 SOL and at most 4 SOL, buy share
  between 0.52 and 0.82, between 4 and 30 distinct buyers, and no single
  sell above 1.8 SOL in the window.
- At most 2 entries per mint per run, with a 4200-slot cooldown after an
  exit. Candidates are scored (capped momentum, buy share, breadth,
  mid-band bonus) and at most 2 buys are sent per batch.

Stake is about 0.14-0.24 SOL scaled by score, capped at 92% of the
harness size cap, so a typical fill is near 0.09-0.16 SOL. Slippage limits
are wide (1400 bps buy / 2200 bps sell) because a failed transaction costs
more than a slightly worse fill at this size.

## Exits (all mechanical, checked every batch)

- Take profit at +45%.
- Trailing stop: arms at +18%, exits on a 12% fall from the peak or a slip
  back to +3.5%.
- Hard stop-loss at -12%.
- Time stop after 2000 slots if PnL is under +3%; hard exit at 4200 slots.
- Stale coin: no trade for 420 slots while losing.
- Flow reversal: sell flow over 130 slots above 0.9 SOL and 1.6x buy flow
  while PnL is under +8%.
- Leave before graduation once real reserves reach 76 SOL.

## Pace filler and risk brakes

Selective core trades alone may not reach 20 distinct coins in a 6-hour
final window, so round-trip pace is tracked against a schedule of 30 per
~100k slots. When the count falls behind and no core candidate qualifies
that batch (and at most 2 positions are committed), one minimum-size
filler trade (0.02 SOL, still above the 0.01 round-trip floor) is taken
from a relaxed band — real reserves 2.5-70 SOL, momentum -4% or better,
buy share at least 0.50 — under the same mechanical exits. Filler exists
to buy guardrail eligibility cheaply, not to make money.

Equity brakes: below 9.65 SOL marked equity, stakes halve; below 9.30 SOL
only minimum-size trades are taken. With at most five small positions,
drawdown is structurally shallow (2.7% on dev).

## Honest dev results

Local grading (`grade-local --driver process --worktree`, dev window):

- First version (hot momentum, wide band): net PnL **-0.585 SOL**,
  91 round trips over 78 coins, win rate 27%, max drawdown 5.9%,
  fees 0.213 SOL. Guardrails met, below hold-cash.
- Final version (this strategy): net PnL **-0.016 SOL** (90% interval
  -0.213 to +0.194), 84 round trips over 69 coins, win rate 27.4%,
  max drawdown 2.7%, fees 0.122 SOL. Guardrails met on dev, still
  marginally below hold-cash — the interval straddles zero, so this is
  noise-level, not a proven edge.
- Variants tried after that (faster pace schedule, wider take-profit,
  smaller stakes) all graded worse on dev (-0.12 to -0.18 SOL) and were
  reverted; the shipped parameters are the best-graded set, not a
  curve-fit optimum.

The final window is a fresh 6 hours, so the dev score is a sanity check on
behaviour and guardrails, not a forecast. The main risks are a quiet final
window (filler drag, fewer core setups) and the usual pump.fun tail: most
coins die, and the payoff depends on a few winners being allowed to run to
the trailing stop rather than being cut early.
