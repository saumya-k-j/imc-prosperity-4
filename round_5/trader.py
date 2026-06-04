import json
from datamodel import OrderDepth, TradingState, Order
from typing import Dict, List

POS_LIMIT = 10
EARLY_TICK = 5
GROUP_TICK = 100
MARKET_TICK = 20
EARLY_THRESHOLD = 0.0005
GROUP_THRESHOLD = 0.02

GROUPS = [
    ["GALAXY_SOUNDS_DARK_MATTER", "GALAXY_SOUNDS_BLACK_HOLES", "GALAXY_SOUNDS_PLANETARY_RINGS", "GALAXY_SOUNDS_SOLAR_WINDS", "GALAXY_SOUNDS_SOLAR_FLAMES"],
    ["SLEEP_POD_SUEDE", "SLEEP_POD_LAMB_WOOL", "SLEEP_POD_POLYESTER", "SLEEP_POD_NYLON", "SLEEP_POD_COTTON"],
    ["MICROCHIP_CIRCLE", "MICROCHIP_OVAL", "MICROCHIP_SQUARE", "MICROCHIP_RECTANGLE", "MICROCHIP_TRIANGLE"],
    ["PEBBLES_XS", "PEBBLES_S", "PEBBLES_M", "PEBBLES_L", "PEBBLES_XL"],
    ["ROBOT_VACUUMING", "ROBOT_MOPPING", "ROBOT_DISHES", "ROBOT_LAUNDRY", "ROBOT_IRONING"],
    ["UV_VISOR_YELLOW", "UV_VISOR_AMBER", "UV_VISOR_ORANGE", "UV_VISOR_RED", "UV_VISOR_MAGENTA"],
    ["TRANSLATOR_SPACE_GRAY", "TRANSLATOR_ASTRO_BLACK", "TRANSLATOR_ECLIPSE_CHARCOAL", "TRANSLATOR_GRAPHITE_MIST", "TRANSLATOR_VOID_BLUE"],
    ["PANEL_1X2", "PANEL_2X2", "PANEL_1X4", "PANEL_2X4", "PANEL_4X4"],
    ["OXYGEN_SHAKE_MORNING_BREATH", "OXYGEN_SHAKE_EVENING_BREATH", "OXYGEN_SHAKE_MINT", "OXYGEN_SHAKE_CHOCOLATE", "OXYGEN_SHAKE_GARLIC"],
    ["SNACKPACK_CHOCOLATE", "SNACKPACK_VANILLA", "SNACKPACK_PISTACHIO", "SNACKPACK_STRAWBERRY", "SNACKPACK_RASPBERRY"],
]

PRODUCTS = set()
for group in GROUPS:
    for product in group:
        PRODUCTS.add(product)

ACTIVE_PRODUCTS = {
    "GALAXY_SOUNDS_BLACK_HOLES",
    "GALAXY_SOUNDS_DARK_MATTER",
    "GALAXY_SOUNDS_PLANETARY_RINGS",
    "GALAXY_SOUNDS_SOLAR_FLAMES",
    "GALAXY_SOUNDS_SOLAR_WINDS",
    "MICROCHIP_CIRCLE",
    "MICROCHIP_RECTANGLE",
    "MICROCHIP_SQUARE",
    "MICROCHIP_TRIANGLE",
    "OXYGEN_SHAKE_CHOCOLATE",
    "OXYGEN_SHAKE_EVENING_BREATH",
    "OXYGEN_SHAKE_GARLIC",
    "OXYGEN_SHAKE_MINT",
    "OXYGEN_SHAKE_MORNING_BREATH",
    "PANEL_1X4",
    "PANEL_2X2",
    "PANEL_2X4",
    "PANEL_4X4",
    "PEBBLES_M",
    "PEBBLES_S",
    "PEBBLES_XL",
    "PEBBLES_XS",
    "ROBOT_DISHES",
    "ROBOT_IRONING",
    "ROBOT_MOPPING",
    "SLEEP_POD_NYLON",
    "SLEEP_POD_POLYESTER",
    "SLEEP_POD_SUEDE",
    "SNACKPACK_PISTACHIO",
    "TRANSLATOR_ASTRO_BLACK",
    "TRANSLATOR_ECLIPSE_CHARCOAL",
    "TRANSLATOR_GRAPHITE_MIST",
    "TRANSLATOR_SPACE_GRAY",
    "TRANSLATOR_VOID_BLUE",
    "UV_VISOR_MAGENTA",
    "UV_VISOR_ORANGE",
    "UV_VISOR_RED",
    "UV_VISOR_YELLOW",
}


def best_prices(order_depth: OrderDepth):
    if not order_depth.buy_orders or not order_depth.sell_orders:
        return None
    bid = max(order_depth.buy_orders)
    ask = min(order_depth.sell_orders)
    return bid, ask, (bid + ask) / 2


def sign(x: float, threshold: float) -> int:
    if x > threshold:
        return 1
    if x < -threshold:
        return -1
    return 0


class Trader:
    def run(self, state: TradingState):
        result: Dict[str, List[Order]] = {}
        try:
            data = json.loads(state.traderData) if state.traderData else {}
        except Exception:
            data = {}

        starts = data.setdefault("starts", {})
        early_dirs = data.setdefault("early_dirs", {})
        group_dirs = data.setdefault("group_dirs", {})
        market_scores = data.setdefault("market_scores", {})
        market_dirs = data.setdefault("market_dirs", {})
        tick = state.timestamp // 100

        mids = {}
        quotes = {}
        for product, order_depth in state.order_depths.items():
            if product not in PRODUCTS:
                continue
            prices = best_prices(order_depth)
            if prices is None:
                continue
            bid, ask, mid = prices
            mids[product] = mid
            quotes[product] = (bid, ask)
            if product not in starts:
                starts[product] = mid

        if tick <= MARKET_TICK:
            for product, trades in state.market_trades.items():
                if product in ACTIVE_PRODUCTS or product not in mids:
                    continue
                score = market_scores.get(product, 0)
                mid = mids[product]
                for trade in trades:
                    if trade.price > mid:
                        score += trade.quantity
                    elif trade.price < mid:
                        score -= trade.quantity
                market_scores[product] = score

        if tick >= MARKET_TICK:
            for product, score in market_scores.items():
                if product not in market_dirs:
                    if score > 0:
                        market_dirs[product] = -1
                    elif score < 0:
                        market_dirs[product] = 1

        if tick >= EARLY_TICK:
            for product, mid in mids.items():
                if product in early_dirs:
                    continue
                start = starts.get(product, mid)
                early_dirs[product] = sign(mid / start - 1, EARLY_THRESHOLD)

        if tick >= GROUP_TICK and not group_dirs:
            for group in GROUPS:
                returns = []
                for product in group:
                    if product in mids and product in starts:
                        returns.append((product, mids[product] / starts[product] - 1))
                if len(returns) < 5:
                    continue
                average = sum(value for _, value in returns) / len(returns)
                residuals = sorted((value - average, product) for product, value in returns)

                for residual, product in residuals[:2]:
                    if abs(residual) > GROUP_THRESHOLD:
                        group_dirs[product] = 1
                for residual, product in residuals[-2:]:
                    if abs(residual) > GROUP_THRESHOLD:
                        group_dirs[product] = -1

        for product, (bid, ask) in quotes.items():
            if product in ACTIVE_PRODUCTS:
                direction = group_dirs.get(product, early_dirs.get(product, 0))
            else:
                direction = market_dirs.get(product, 0)
            target = direction * POS_LIMIT
            position = state.position.get(product, 0)
            quantity = target - position
            if quantity > 0:
                result[product] = [Order(product, ask, quantity)]
            elif quantity < 0:
                result[product] = [Order(product, bid, quantity)]

        data["starts"] = starts
        data["early_dirs"] = early_dirs
        data["group_dirs"] = group_dirs
        data["market_scores"] = market_scores
        data["market_dirs"] = market_dirs
        return result, 0, json.dumps(data)