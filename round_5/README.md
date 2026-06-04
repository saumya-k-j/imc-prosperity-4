# Round 5 — The final stretch

The last round wiped every previous product and dropped 50 new ones on us, in 10 groups of five,
each with a position limit of 10. Everything starts each day at exactly 10,000. On top of that
there was the Ignith market with nine goods traded off an "Ashflow Alpha" news feed (the manual).

Submitted file: [`trader.py`](trader.py). Submission ID 580613. It's only 180 lines, and that
shortness is the whole story of the round.

## The neural network we didn't ship

Our first instinct, with 50 products and three days of history, was to train a model to predict
each product's full-day direction from its early price action. We built it. It got ~99-100%
accuracy in-sample and ~52% out-of-sample. Out-of-sample 52% on a binary direction call is a
coin flip with extra steps. The reason is simple and we should have seen it coming: only about
10 of the 50 products had a direction that was consistent day to day, so there was nothing for
the other 40 to learn except noise, and three days isn't enough data to tell signal from noise
anyway. The in-sample number was pure overfitting.

There was also a dumb practical problem on top of the statistical one: the trader with the NN
weights embedded as JSON was 214KB against a 15KB sample limit. We compressed the weights down
to about 21KB at 100% in-sample accuracy, then kept fighting the website's file reader, and
eventually concluded we were polishing something that didn't work anyway. So we cut it.

What we shipped instead is deliberately simple, and we think that's the right answer for this
round.

## What we actually shipped

Three direction signals, max position (±10) in whichever direction wins, and we just cross the
spread to get there each tick.

1. **Early momentum.** After tick 5, for each product, take the sign of its return from the
   day's starting price (with a small dead-band so we don't act on rounding). If it's up, lean
   long; if down, lean short.
2. **Within-group cross-section.** After tick 100, inside each group of five, compute each
   product's return relative to the group average. The two products that have lagged the group
   the most get a +1 (bet they catch up), the two that have run ahead the most get a −1 (bet they
   come back), provided the gap clears a threshold. This is a cross-sectional mean-reversion bet:
   products in the same group share a story, so extreme relative moves tend to converge.
3. **Fade early aggressors (non-active products).** For the products we didn't hand-pick as
   "active," we look at the first 20 ticks of market trades: if aggressors are lifting offers
   (trading above mid) we score it one way, then *fade* that flow. Early aggressive flow in this
   market tended to reverse.

For the ~38 products we flagged as `ACTIVE_PRODUCTS`, the cross-sectional signal takes priority
and the early-momentum signal is the fallback. For everything else, we use the fade-the-aggressor
signal. The active set was chosen by hand from which products showed any day-to-day consistency
in the analysis — the same ~10-of-50 finding that killed the NN, widened a bit.

The whole thing is rule-based, fits well under the file limit, and we can explain why every
signal should work. After Round 4, shipping something we understood mattered to us more than
shipping something clever.

## Result

Round 5's algo PnL is folded into the final on-screen total of 155,071. We don't have a clean
isolated algo number for the round captured from the results screen, so we won't make one up. The
honest summary is: the simple strategy did fine, it didn't blow up, and not shipping the
overfit NN was the correct call.

## Manual challenge — Ignith / Ashflow Alpha (+54,469)

The Ignith manual was an allocation problem: spread a 1,000,000 budget across nine fire-themed
goods (Volcanic incense, Thermalite core, Magma ink, Pyroflex cells, Obsidian cutlery, Scoria
paste, Sulfur reactor, Lava cake, Ashes of the Phoenix), each buy or sell, with a percentage of
budget on each and a fee scaling with the allocation. The Ashflow Alpha news feed gave you the
directional read on each good.

We went 100% invested, paid 151,000 in fees, and netted **+54,469**. The standout was a sell on
**Lava cake** (+78,801) which more than carried the book; **Thermalite core** (+7,488) and
**Pyroflex cells** (+7,748) were small winners, and the losers (Magma ink −14,005, Obsidian
cutlery −14,333, Ashes of the Phoenix −10,195, Sulfur reactor −1,037) ate into it. Net positive,
and a respectable way to close out the competition.

## Closing thought

If there's one thing to take from this round: the boring rule-based strategy beat the
sophisticated one, both here (NN vs. momentum) and in Round 4 (counterparty alpha vs. plain
market making). Three days of data is not enough to be clever with. We learned that the
expensive way, twice.
