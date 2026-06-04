# A note on `datamodel`

Every `trader.py` here starts with:

```python
from datamodel import OrderDepth, TradingState, Order
```

`datamodel` is the module IMC ships with Prosperity. It defines the data structures the engine
hands your `Trader.run()` each tick (`OrderDepth`, `TradingState`, `Order`, `Listing`, `Trade`,
`Observation`) and the `ProsperityEncoder` used for logging. We deliberately aren't including a
copy of it in this repo, because it's IMC's file, not ours.

To run anything locally, the easy path is jmerle's backtester, which bundles a compatible
`datamodel`:

```bash
pip install -U prosperity4btest
prosperity4btest round_3/trader.py 3
```

Then drop the resulting log into <https://jmerle.github.io/imc-prosperity-visualizer/> to see
prices, your fills, positions and PnL.
