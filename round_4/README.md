# Round 4 — Counterparty alpha (and where it went wrong)

This is the round we lost money on the algo: **−17,891**, rank 2372. It's also the most
technically ambitious thing we built, which is not a coincidence. Same product family as Round 3
(`HYDROGEL_PACK`, `VELVETFRUIT_EXTRACT`, and the VEV vouchers).

Submitted file: [`trader.py`](trader.py). Submission ID 542538, version v36, internally named
"Full Counterparty Alpha." It's 1,277 lines, by far our largest trader.

## The idea

Round 3 had taught us the market wasn't random noise — it was a web of bots with consistent
behaviour. So in Round 4 we went deep on counterparty analysis: we pulled the trade logs,
attributed every trade to its counterparty ("Mark 01" through "Mark 67"), and profiled each one.
What we found genuinely looked like alpha:

- **Mark 38** posts on HG at exactly ±8 from the mid, every time, with essentially zero
  variance over a thousand-plus observations. That's completely mechanical and front-runnable:
  post at ±7 to get filled one tick ahead of it.
- **Mark 67** is an informed buyer of VF. When it bought, the price rose within the next ~10
  ticks the large majority of the time. Following Mark 67 looked like a clean directional
  signal.
- **Mark 49** sells VF right before the price *rises*. So fading Mark 49 (buying when it sells)
  pointed the same direction as following Mark 67, which felt like two independent confirmations
  of the same trade.
- **Mark 01 and Mark 22** ran a voucher pipeline — Mark 01 sourced most of its vouchers from
  Mark 22 on specific strikes — so we tried to interpose between them and capture the spread.

The v36 trader wired all of this together: front-run Mark 38 on HG, follow Mark 67 and fade Mark
49 on VF, interpose on the Mark 01/22 voucher flow, take bigger directional positions when two
signals agreed, and lean in harder during the high-activity windows when all the bots were busy.
On the backtester it looked great.

## Why it lost money

A few reasons, and they're worth being blunt about because this is the most useful lesson in the
repo.

1. **We overfit to the backtester.** The bot profiles were fit on the same historical data the
   backtester replays, so of course the strategy looked profitable against it. The backtester
   can't simulate how the bots would actually react to our front-running and interposing — it
   just assumes the historical fills still happen. The thinner and more bot-specific our edge
   got, the more the gap between backtest and live mattered, and in Round 4 that gap went
   negative.
2. **A real, late-caught sign error.** v35 had the Mark 49 signal *inverted* — it was
   subtracting from the directional score when it should have been adding. We caught and fixed
   it in v36, but the fact that a sign bug survived several versions tells you how hard it is to
   sanity-check a signal you can only validate against an optimistic simulator. If the "edge" is
   small enough that a flipped sign isn't obviously catastrophic in backtest, the edge probably
   isn't real.
3. **We violated our own rule.** Our Round 1 lesson was: if you can't explain why an edge exists
   from first principles, a good backtest is noise. "Mark 67 is informed" is a story we fit *to*
   the data, not a mechanism we understood independently. We should have treated the whole
   counterparty layer with far more suspicion.

The HG front-running of Mark 38 was the part with the soundest first-principles case (a bot
posting at a fixed offset really is exploitable), and we suspect that piece was fine; it was the
VF directional counterparty signals that bled. We didn't have clean enough attribution in the
live environment to separate the two after the fact.

## What we'd do differently

Trade less. The version of this strategy that only front-ran the genuinely mechanical bot (Mark
38) and otherwise market-made normally would almost certainly have done better than the
everything-and-the-kitchen-sink v36. We let backtest enthusiasm talk us into shipping the
ambitious version, and that's the whole story of the −15,064 round total.

## Manual challenge — AC options grid

The manual was a small options-position game on an underlying "AC" and a grid of related
contracts — calls and puts at a 50 strike, a couple of second-series contracts, a binary/knockout
(`AC_40_BP`, `AC_45_KO`), and a covered position (`AC_50_CO`). You pick buy/sell and size on each.

Our fills: a winning short on `AC_50_CO` (+54,354) and `AC_40_BP` (+15,000) more than offset
losing longs on the second-series put and call (`AC_50_P_2` −14,120, `AC_50_C_2` −23,442) and the
knockout (`AC_45_KO` −28,966). Net **+2,826.16** (rank 888). This was close to flat — the
profitable shorts and the losing longs nearly cancelled. We didn't have a strong read on the
underlying's distribution here and it shows; this was our weakest manual of the competition.
