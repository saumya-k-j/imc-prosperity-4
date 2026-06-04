# Round 1 — Trading groundwork

Products: `ASH_COATED_OSMIUM` (ASH) and `INTARIAN_PEPPER_ROOT` (PEPPER). Position limit 80 each.

This was the round where the "look at the data first" rule paid off immediately. The two
products look superficially similar — both wiggle around in a band — but they have completely
different generating processes, and once we saw that, the strategies wrote themselves.

Submitted file: [`trader.py`](trader.py). Submission ID 273815. Full-day result: **97,765**
(PEPPER ~79,365, ASH ~18,400).

## The data analysis

We pulled the three sample days (-2, -1, 0) and ran the usual battery on each.

**ASH** turned out to be a clean AR(1) / Ornstein-Uhlenbeck process:

- Lag-1 autocorrelation of returns ≈ −0.499, with lag-2 and beyond basically zero. So it
  reverts hard on a one-tick horizon and carries no longer memory.
- Volume imbalance predicted the next tick's return with correlation +0.58 to +0.60 on all
  three days.
- The gap between the level-2 mid and the level-1 mid predicted the next return with
  correlation +0.62 to +0.65, and it was *independent* of the imbalance signal — combining the
  two pushed our fair-value R² from about 0.45 toward 0.55.
- The spread sat at 16 ticks 63% of the time, which told us the market maker was quoting at
  roughly ±8 from its own fair value.

**PEPPER** was almost funny once we detrended it:

- The mid drifts up by exactly +0.1 per tick. Not approximately — the linear fit had R² =
  1.0000 on all three days. Over a 10,000-tick day that's +1,000.
- After removing that drift, the residual had a lag-1 autocorrelation of −0.497 (same OU
  behaviour as ASH), but a half-life of about 0.1 ticks. The residual is gone in a single
  tick. There is no spread edge to capture.
- The ask sat 6-7 ticks above the trend line 98% of the time.

The conclusion for PEPPER was the important one: **all of the money is in holding it long and
letting the drift mark you up.** Eighty units times +1,000 a day is an 80,000 ceiling. Any unit
you sell is a unit that stops earning drift. Two-sided market making on PEPPER is actively
wrong, and we later proved that in Round 2 by trying it and losing money (see those notes).

## What we built

The engine is the standard three-phase market-making loop you'll recognise from the
Prosperity-3 writeups — take, clear, make — but the fair-value model is where the two products
diverge.

**ASH** uses a Kalman filter over the microprice instead of a fixed EMA. The microprice is the
volume-weighted mid (`(ask*bid_vol + bid*ask_vol)/total`), which leans toward the heavier side
of the book and naturally captures the imbalance signal. The filter's measurement noise is set
to roughly the square of the half-spread (R ≈ 64), and the gain adapts on its own: on a noisy
tick it stays put, on a trending tick it tracks faster. We then add the level-2-minus-level-1
signal on top, because it's independent of everything the filter already sees. A fixed EMA would
have done most of this, but the Kalman version stopped overreacting to single-tick spikes, which
was costing us money at day boundaries.

There's a small but important bug fix baked into the fair-value code: if the filter (or EMA)
ends up more than 50 away from the current mid, we hard-reset it to the mid. In v1, the day-0
state of ~13,000 was carrying into the day-1 open at ~14,000 and producing a 600-tick
fair-value error for the first dozen ticks of the day. That reset alone was worth real money.

**PEPPER** ignores almost all of that. It runs a buy-only strategy: it never posts an ask, it
takes any cheap ask it can find (`take_width = -8` means it'll lift offers up to trend+8), and
it bids aggressively to build to the +80 limit as fast as possible, then sits there collecting
drift. The one exception is a spike-sell: if we're already maxed long and someone is bidding
well above the real market price (not the drift-inflated fair value), we'll sell a little into
that spike, because that's free money that doesn't cost us much drift.

## Results and what we'd change

PEPPER captured 79,365 of a theoretical 80,000 — about 99% of the ceiling. We were very happy
with that and never really touched it again.

ASH only made ~18,400, and we knew at the time it was the weak side. We estimated ASH was
running at roughly a third of its achievable PnL, and it stayed the obvious improvement target
for the next two rounds. The honest reason it lagged: market making a fast-reverting product is
a game of fill quality, and our backtester couldn't tell us how the bots would actually respond
to our quotes, so we were tuning half-blind.

## Manual challenge — Dryland Flax and Ember Mushroom (rank 1)

The manual was a capacity-versus-price problem. For each good you pick a bid price and a volume.
The fill curve is a sawtooth: as you bid for more volume the per-unit edge after fees gets eaten
away, so PnL climbs, drops at a fee threshold, climbs again, and so on. The trick is finding the
volume that sits at the top of a tooth rather than just past one.

We bought **Dryland Flax** at +30 for 9,999 units (PnL +9,999, which was the cap on that good)
and **Ember Mushroom** at +17 for 19,999 units (PnL +77,996.10). Total **+87,995.10**, which
came in **1st** in the round.

This was our best individual result of the whole competition and it came from the simplest
challenge. We mostly got it by actually plotting the PnL-vs-volume curve from the round's
results page and reading the tooth heights off it, rather than guessing a round number.
