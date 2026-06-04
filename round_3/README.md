# Round 3 — Options

This was the first round with options, and our best algo finish: **rank 461** with **+70,731**.
Products were `HYDROGEL_PACK` (HG) and `VELVETFRUIT_EXTRACT` (VF), both delta-1, plus ten
`VELVETFRUIT_EXTRACT` vouchers (VEV) — European calls at strikes from 5000 to 5400, expiring in
five days.

Submitted file: [`trader.py`](trader.py). Submission ID 487498, version v33. This is the most
iterated piece of code we wrote all competition; the comment block at the top of `trader.py` is
the actual version log from v22 through v33, kept verbatim because the dead ends are the useful
part.

## The three things we traded

**HYDROGEL_PACK** trades as mean reversion around 10,000. HG structurally lives right at the
round number — full-day means came in at 9989-9992 — so we anchor fair value at 10,000 with a
slow EMA blended in (`HG_FAIR_ANCHOR = 10000`, weighted 30% anchor / 70% EMA). We arm a short
when price deviates above fair by a threshold and a long when it deviates below, hold through
the swing, and unwind on the way back. The single best tuning change in the whole file was
raising the arm/hold thresholds from 5 to 10 (v33): at +5 we were entering on tiny upticks and
getting whipsawed; at +10 we only fire on real spikes and the per-trade win rate jumps. That one
change was a verified +2K across the three sample days.

**VELVETFRUIT_EXTRACT** is also mean-reverting, anchored around 5,250, traded with a tight
market-making edge plus a directional overlay. The directional overlay only fires when the
deviation from fair is large: we measured win rates of 59% at |dev|≥4, basically a coin flip
(53%) at |dev|≥8, and a strong 78% at |dev|≥10. So we set the entry threshold at 10 and only
take meaningful directional size when the signal is genuinely stretched. Trading the weak
signals was strictly worse than not trading them.

**The VEV vouchers** are the options. We priced them with Black-Scholes and a fitted volatility
smile (a quadratic in moneyness/time), and traded them directionally — buying when VF's
deviation pointed our way and the option had positive expected edge, sizing bigger on the
in-the-money strikes where the per-unit edge was highest. Every voucher position has a hard
stop-loss, and there's a no-arbitrage guardrail that checks call-spread monotonicity before
sending voucher orders so we never quote an obviously arbitrageable set of prices against
ourselves.

## What the version log teaches

A few of the entries we think are worth reading even if you never touch this product:

- **Delta-hedging the underlying was a disaster in v1.** Aggressively hedging the voucher delta
  on VF cost about 49,000 a day because the hedge churned more than the voucher edge was worth.
  The fix was to stop trying to be delta-neutral and instead separate the voucher trade from the
  VF market-making trade entirely.
- **Rolling-median fair value lost on every window we tried** (200 through 5000). A median lags
  the price, which shrinks the measured deviation, which means fewer trades and less captured
  edge. The round-number anchor at 10,000 beat all of them, and we had to talk ourselves out of
  the instinct that "hardcoding 10,000 is overfitting" — on this product it was just correct.
- **Trailing stops on voucher PnL lost ~40K.** They locked in too early and never re-engaged.
  We could not find a way to capture the peak of a held voucher position without knowing the
  future, so we stopped trying and accepted the mark-to-market giveback as normal.
- **A claimed "+18K" voucher tweak was actually −6K live.** Another analysis session had a
  voucher simulator that turned out to be inaccurate (it showed our baseline at 9K vouchers when
  the real number was 36K). We rejected the change. This is the recurring theme of the whole
  competition: trust the live number over the simulator.

We also added a max-hold time guard on HG (force-close half a position held more than 1500 ticks
without becoming profitable) and a daily-loss kill switch. Neither fires on the 1000-tick
leaderboard slice, so they don't change the scored result, but they exist to stop a full-day
disaster where HG gets stuck short and rides through repeated reversals — which is exactly what
happened to it on one of the full-day backtests.

## Result

v30 scored ~$48K live (top 4-5% on the algo board at the time), and the small verified tweaks in
v31-v33 nudged it up from there. The official round result was **+70,731**, our best algo finish
of the competition. We slid down the global *board* during this round even while doing well,
because options were where everyone made their jump and the field got sharper.

## Manual challenge — sealed-bid auction (two bids)

The manual was a two-shot first-price sealed-bid auction. You submit two bid prices; each is
accepted by some fraction of the counterparties and rejected by the rest, and your buy/sell fills
flow from whatever clears.

We bid **795** (accepted by 476, rejected by 524) and **855** (accepted by 263, rejected by
737). That produced a buy book of 603,285 against a sell book of 679,880, for **P&L +73,585.80**
(rank 321). For reference the field's average first bid was 768 and average second bid was 859,
so our first bid was a touch above the crowd and our second was right on the average. Sitting
slightly above the average-first-bid cluster is roughly where you want to be in a first-price
auction like this — high enough to clear, not so high you give away the surplus.
