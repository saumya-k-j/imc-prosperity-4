# IMC Prosperity 4 — Team SATORU

This is our writeup and code dump from IMC Prosperity 4. We finished **1423rd** out of the
field with a final on-screen total of **155,071 XIRECs**. We were nowhere near the top of the
global board, but we had a genuinely good time, learned a stupid amount about market
microstructure, and won the Round 1 manual challenge outright (1st place), so we figured the
work was worth writing down.

Everything here is the actual code we submitted, plus notes on how we got to each version —
including the things that didn't work, which in hindsight is most of where the learning was.
If you're doing a future Prosperity and you found this by searching, please fork it, steal the
parts that help, and ignore the parts where we clearly overthought it. That's what we did with
the writeups from the teams before us.

A quick honesty note up front, because it shaped a lot of our decisions: the in-game
backtester is optimistic. It can't model how the bots would have reacted to *your* orders, so
it assumes a fill whenever a historical trade crossed your price. Our live results were
consistently lower than our backtests, and the rounds where we overfit to the backtester are
exactly the rounds we did worst. More on that in the Round 4 notes, which is where it bit us
hardest.

## Results by round

| Round | Algorithmic | Manual | Round total | Position after |
|-------|-------------|--------|-------------|----------------|
| 1 | +97,765 (rank 1060) | +87,995 (**rank 1**) | 185,760 | 789 |
| 2 | +93,622 (rank 1051) | +122,362 (rank 405) | 215,984 | 1695 |
| 3 | +70,731 (rank 461) | +73,586 (rank 321) | 144,317 | 469 |
| 4 | −17,891 (rank 2372) | +2,826 (rank 888) | −15,064 | 1399 |
| 5 | included in final | +54,469 | — | **1423** |

Final standing: **1423rd, 155,071 XIRECs.**

The numbers above are taken straight off the post-game results screens. Round 4 is the one
that hurts — our algo lost money for the first time, and it lost it precisely because we'd
built something clever and overfit. Round 3 was our best algo finish (461st) and the round we
were proudest of, even though by then we'd slid down the global board because everyone else
was also figuring out options.

## What we traded each round

- **Round 1 — Trading groundwork.** `ASH_COATED_OSMIUM` and `INTARIAN_PEPPER_ROOT`. ASH is a
  mean-reverting (Ornstein-Uhlenbeck) price; PEPPER has a dead-straight upward drift. Two
  completely different products, two completely different strategies.
- **Round 2 — Market Access Fee.** Same two products, but now there's a sealed-bid auction for
  extra order-book volume, plus a Research/Scale/Speed budget meta-game on the manual side.
- **Round 3 — Options.** `HYDROGEL_PACK`, `VELVETFRUIT_EXTRACT`, and ten `VELVETFRUIT_EXTRACT`
  vouchers (European calls). Black-Scholes, a fitted vol smile, and a lot of risk management.
- **Round 4 — More options, plus counterparty analysis.** Same product family. We profiled the
  individual bots ("Mark 01" through "Mark 67") and built signals around them. This is the
  round we lost money on.
- **Round 5 — The final stretch.** 50 brand-new products in 10 groups of five, position limit
  10 each, plus the Ignith market driven by an "Ashflow Alpha" news feed. We shipped a lean
  momentum + cross-sectional strategy after a neural-network attempt collapsed.

Each round folder has the submitted `trader.py` and a `README.md` with the reasoning, the dead
ends, and the manual-challenge writeup.

## Repository layout

```
round_1/   trader.py + notes   ASH (OU + Kalman) and PEPPER (pure drift)
round_2/   trader.py + notes   same products, MAF auction, z-score skew on ASH
round_3/   trader.py + notes   options: HG, VF, VEV vouchers, BS + vol smile
round_4/   trader.py + notes   counterparty alpha (the Marks), and where it went wrong
round_5/   trader.py + notes   50-product momentum/cross-section, the NN we cut
```

## Running the code

The traders import from `datamodel`, which is the module IMC ships with the competition (it
defines `OrderDepth`, `TradingState`, `Order`, and `ProsperityEncoder`). We're not
redistributing it here; grab it from the official Prosperity materials, or just use
[jmerle's backtester](https://github.com/jmerle/imc-prosperity-4-backtester), which bundles it.

```bash
pip install -U prosperity4btest
prosperity4btest round_1/trader.py 1
```

The visualizer that pairs with it is at <https://jmerle.github.io/imc-prosperity-visualizer/> —
drop a backtest log into it and you get prices, fills, positions, and PnL over time. We used it
constantly. It's the single best free tool in this competition.

## How we actually worked

The thing that mattered most wasn't the code, it was the order of operations. For every product
we forced ourselves to look at the data *before* writing a strategy: plot the mid over time,
compute the lag-1 autocorrelation of returns (negative means mean reversion, positive means
trend), look at the spread distribution, and check the volume on each side of the book. Roughly
nine tenths of the useful work was in that analysis, and the code at the end was usually a few
dozen lines of if/else. We didn't really believe that until Round 1, when the analysis told us
PEPPER had an autocorrelation of basically zero once you remove the drift, which meant
spread-trading it was pointless and the entire edge was just holding it long. That one finding
was worth more than any amount of parameter tuning.

The other rule we wish we'd followed more strictly: if you can't explain *why* an edge exists
from first principles, a good backtest is probably noise. We broke this rule in Round 4 and paid
for it.

## Thanks

To the Prosperity moderators, to everyone who open-sourced their Prosperity 3 writeups (we read
all of them), and to jmerle for the backtester and visualizer. License is MIT — see `LICENSE`.

## Contributors

- @saumya-k-j
- Jihan Mankani (@Jihan-5)
