# Round 2 — Market Access Fee

Same two products as Round 1 (`ASH_COATED_OSMIUM`, `INTARIAN_PEPPER_ROOT`), but the round
introduced a sealed-bid auction for extra order-book volume on the algo side, and a
Research / Scale / Speed budget game on the manual side.

Submitted file: [`trader.py`](trader.py). Submission ID 363196. Full-day result: **~99,621**
(PEPPER ~79,361, ASH ~20,261).

## What changed on the algo side

Honestly, not as much as we expected. PEPPER was already at ~99% of its ceiling, so we left it
almost entirely alone. The whole round on the algo side was about trying to squeeze ASH, which
was still the laggard.

The main new piece is a **z-score mean-reversion skew on ASH** layered on top of the Round 1
Kalman engine. The idea: run a rolling linear regression on the denoised microprice over the
last 100 ticks, extrapolate one tick ahead to get a "rolling fair", take the residual of the
current microprice against that line, and z-score the residual over the window. When the
residual is stretched (|z| past a threshold) we skew our quotes to lean into the reversion. ASH
is an OU process, so being more aggressive exactly when price is far from its mean is the right
instinct, and the regression-based fair handled the slow level changes better than the raw
Kalman estimate alone.

We also tightened the Kalman noise parameters for this round (Q up, R down) so the filter
tracked a bit faster, since the regression layer was now smoothing on the longer horizon.

### Things we tried and threw out

- **Momentum quote-skew (`mom_skew`).** The theory was that during trending stretches our
  passive fills were getting adversely selected (we'd buy right before more downside), bleeding
  maybe ~500/day, so we'd shift fair value in the direction of recent momentum to be less
  willing to trade against the trend. It didn't clearly help in testing on an OU product —
  trend "stretches" on a mean-reverting series are mostly noise — so we left it in the params
  but switched it off (`mom_skew_enabled = False`).
- **Two-sided market making on PEPPER.** We finally tested whether quoting both sides of PEPPER
  could add anything on top of the pure long-drift play. It *lost* about 811 XIRECs. That
  confirmed the Round 1 conclusion the hard way: every ask you post on PEPPER gives up drift,
  and there's no spread edge to make up for it. Buy-only is correct. We disabled the
  asymmetric-ask experiment (`asym_ask_enabled = False`).

## The MAF auction (game theory)

The Market Access Fee was a first-price sealed-bid auction: bid for the right to extra
order-book volume, and the top half of bidders win a chunk of additional capacity. Standard
first-price auction logic says you shade your bid below your true value, and the right
reference point is the estimated *median* bid, since the cutoff is the 50th percentile. We
landed on bidding just above where we thought the median would sit — enough to clear the cutoff
without overpaying. We didn't have great data on the field's bidding behaviour, so this was more
reasoning than calibration, and it's an area a sharper team would have modelled properly.

## Manual challenge — Research / Scale / Speed

The manual was a budget-allocation game across three named investments, with the payoff formula
shown on the results screen as:

```
RESEARCH(x) * SCALE(y) * HIT_RATE(rank(z)) - BUDGET = PnL
```

Research feeds a logarithmic "strategy XIRECs" term, Scale is a linear multiplier, and Speed
buys you a better hit rate via your rank against every other team's speed spend. Because Speed's
payoff depends on where you land in the *distribution* of everyone's speed investment, it's the
crowded, competitive lever; Research and Scale are more like solo dials.

We split it 21% Research / 64% Scale / 15% Speed. That gave us strategy XIRECs of 133,953, a
×4.5 multiplier, and a hit rate of 0.29 at rank #3297 — total 172,362, minus the 50,000 budget,
for **+122,362** (rank 405). Putting most of the budget into the linear Scale multiplier was the
right call for us; our Speed spend was low and our rank in the speed distribution was middling,
which is exactly what you'd expect from underinvesting in the crowded lever. If we ran it again
we'd have studied the speed-investment histogram (it was right there on the results page) before
committing, instead of treating Speed as an afterthought.
