# Checks

All run locally against the competition kit
(`u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815`).

## Syntax / import

```
PYTHONHASHSEED=0 ~/bin/python3.13 -P -s -c "import ast; ast.parse(open('main.py').read())"
# syntax ok
```

`main.py` is standard-library only and imports the vendored SDK shim
(`vendor/makefun_bot.py`, copied unchanged from the kit's `sdk/python/`),
inserting `vendor/` on `sys.path` itself because the grader runs with
`python3 -P -s`.

## grade-local (dev window)

Command (docker unavailable on this machine, so the process driver;
`~/bin/python3.13` is a shim to python3.12):

```
PATH="$HOME/bin:$PATH" node cli/makefun.mjs grade-local --kit . \
  --bot ~/workspace/makefun-micro/pump-sprint-dec15 \
  --driver process --worktree
```

Final shipped parameters, dev result:

```
status    finished
net PnL   -0.015938551 SOL  (return -0.001593855, 90% interval -0.212896839 .. 0.194274673 SOL)
top coins 3 coins made 70% of the gains; without them net PnL is -0.20 SOL
trading   165 fills over 69 coins, 84 round trips, win rate 0.273809523, max drawdown 0.027009341, 1 rejected, 5 failed
fees      0.103409492 SOL curve + 0.018165000 SOL tx; at 2x fees net PnL -0.136275778 SOL
guardrails met (coins ok: 69 hold a round trip of at least 0.010000000 SOL, over 84 such round trips, drawdown ok)
eligible  ranked yes, prize no, efficiency no (no_transcripts, cost_unpriced, below_hold_cash)
L1 regrade reproduced byte for byte
```

Guardrails on dev: **met** (69 coins with a qualifying round trip, well
over the 20-coin minimum; max drawdown 2.7%, well under 50%). Net PnL is
marginally negative on dev, so the entry is below hold-cash there — stated
plainly rather than tuned away. `no_transcripts` / `cost_unpriced` are
expected at this stage: transcripts and usage lines are attached by the
coordinator at bundle/submit time, not by the bot.

Earlier iterations for comparison: first version -0.585 SOL (91 round
trips, 78 coins, drawdown 5.9%); pace-schedule and exit variants after the
final parameter set graded -0.12 to -0.18 SOL and were reverted.

## Repository shape

- Commit 1: `.makefun/freshness.json` only (drand quicknet beacon, 287
  bytes including the trailing newline).
- Commit 2: `main.py`, `vendor/makefun_bot.py`, `README.md` (linked
  make.fun competition/rank/reward badges), `LICENSE` (SPDX MIT),
  `STRATEGY.md`, `CHECK.md`, `.gitignore`, `.makefun/owner.json`.
- Determinism: no clock, environment, or randomness in `main.py`;
  decisions depend only on slot numbers and events seen. The local
  grader's two executions reproduced byte for byte.
