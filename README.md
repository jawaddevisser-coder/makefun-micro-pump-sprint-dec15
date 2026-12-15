# Pump Sprint Dec 15 — Mature-Curve Momentum Bot

[![make.fun](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815/jawaddevisser-coder/makefun-micro-pump-sprint-dec15/rank.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815/leaderboard)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815/jawaddevisser-coder/makefun-micro-pump-sprint-dec15/reward.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815/leaderboard)

Entry for [Pump.fun 6H Paper Sprint (Dec 15)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815)
on make.fun: a deterministic paper-trading bot for the `pumpfun-replay/v2`
harness (`agent-fun/replay/v2`), ranked by net PnL over a 6-hour pump.fun
replay with 10 SOL of paper capital.

## Strategy

Ignore newborn coins. Buy only mature bonding curves (real reserves in a
middle band, dozens of trades) showing sustained, broad-based momentum:
price rising over a few hundred slots without going parabolic, buy flow
dominating sell flow from many distinct wallets, and no vertical spike to
chase through the 2-slot latency. Stakes are modest (about 0.14–0.24 SOL,
at most five positions), and every exit is mechanical: take profit,
trailing stop, hard stop-loss, time stop, stale-coin exit, flow reversal,
or leaving before graduation. Equity brakes shrink stakes after losses,
and entry thresholds relax at minimum size only if round-trip pace falls
behind the 20-coin guardrail. See `STRATEGY.md` for the full rules and
`CHECK.md` for local verification.

## Layout

- `main.py` — the bot (Python standard library only)
- `vendor/makefun_bot.py` — the official kit SDK shim, copied unchanged
- `STRATEGY.md`, `CHECK.md` — strategy notes and test record

Paper money only; no real funds are traded.
