"""Round 1 trader – ASH_COATED_OSMIUM + INTARIAN_PEPPER_ROOT.

BASELINE = current 309801 (score 9231).
"""
from datamodel import OrderDepth, TradingState, Order
try:
    from datamodel import ProsperityEncoder
except ImportError:
    import json as _j
    class ProsperityEncoder(_j.JSONEncoder):
        def default(self, o):
            try: return o.__dict__
            except AttributeError: return str(o)

import json
from typing import Any, List


ASH = 'ASH_COATED_OSMIUM'
PEPPER = 'INTARIAN_PEPPER_ROOT'

POS_LIMITS = {ASH: 80, PEPPER: 80}
PEPPER_DRIFT_PER_TICK = 0.1

PARAMS = {
    ASH: {
        'fair_mode': 'kalman_reversion',
        'ema_alpha': 0.08,
        'reversion_coef': 0.40,
        'imb_coef': 0.0,
        'l2l1_coef': 0.0,
        'use_microprice': True,
        'ofi_coef': 0.0,
        'kf_Q': 3.0,
        'kf_R': 32.0,
        'take_width': 1,
        'clear_width': 1,
        'prevent_adverse': False,
        'adverse_volume': 20,
        'disregard_edge': 1,
        'join_edge': 0,
        'default_edge': 3,
        'soft_position_limit': 75,
        'levels': 2,
        'use_l2l1_signal': True,
        # VARIANT G: momentum-based quote skew to defend against adverse selection
        #   Measured: fills during trending periods (|mom|>1 over 200 ticks) bleed ~500 PnL/day.
        #   Fix: shift fair value in direction of recent mid momentum so we're less willing
        #        to trade against the trend.
        'mom_skew_enabled': False,
        'mom_skew_lookback': 200,
        'mom_skew_coef': 0.30,
        'mom_skew_cap': 2.0,
        # VARIANT M: denoised microprice + z-score + imbalance skew
        'zscore_enabled': True,
        'zscore_window': 100,
        'zscore_entry': 0.75,
        'zscore_skew_edge': 2,
        'imb_coef': 0.0,        # imbalance adds too much noise, keep off
        'default_edge': 5,
        'soft_position_limit': 75,
    },
    PEPPER: {
        'fair_mode': 'drift_plus_reversion',
        'ema_alpha': 0.05,
        'reversion_coef': 0.60,
        'imb_coef': 0,
        'l2l1_coef': 0,
        'take_width': -8,
        'clear_width': 1,
        'prevent_adverse': True,
        'adverse_volume': 15,
        'disregard_edge': 1,
        'join_edge': 0,
        'default_edge': -6,
        'soft_position_limit': 80,
        'levels': 4,
        'use_drift': True,
        'use_l2l1_signal': True,
        'buy_only': True,
        'spike_sell_threshold': 0,
        # Variant E asymmetric-ask was neutral in test; disabled in G to isolate momentum-skew change.
        'asym_ask_enabled': False,
        'asym_ask_edge': 8,
        'asym_ask_size': 10,
        'asym_ask_min_pos': 40,
    },
}


class Logger:
    def __init__(self) -> None:
        self.logs: str = ""
        self.max_log_length: int = 3750

    def print(self, *objects: Any, sep: str = " ", end: str = "\n") -> None:
        self.logs += sep.join(map(str, objects)) + end

    def flush(self, state: TradingState, orders: dict) -> None:
        payload = {
            "state": self._compress_state(state),
            "orders": self._compress_orders(orders),
            "logs": self.logs[: self.max_log_length],
        }
        try:
            print(json.dumps(payload, cls=ProsperityEncoder,
                              separators=(",", ":"), sort_keys=True))
        except Exception:
            print(str(payload)[: self.max_log_length])
        self.logs = ""

    def _compress_state(self, state: TradingState) -> dict:
        listings = []
        for listing in getattr(state, "listings", {}).values():
            try:
                listings.append([listing.symbol, listing.product, listing.denomination])
            except AttributeError:
                pass
        order_depths = {}
        for symbol, od in state.order_depths.items():
            order_depths[symbol] = [od.buy_orders, od.sell_orders]
        return {
            "t": state.timestamp, "l": listings, "od": order_depths,
            "ot": self._compress_trades(getattr(state, "own_trades", {})),
            "mt": self._compress_trades(getattr(state, "market_trades", {})),
            "p": state.position, "o": state.observations,
        }

    def _compress_trades(self, trades: dict) -> list:
        out = []
        for arr in trades.values():
            for t in arr:
                out.append([
                    getattr(t, "symbol", ""),
                    getattr(t, "buyer", ""),
                    getattr(t, "seller", ""),
                    getattr(t, "price", 0),
                    getattr(t, "quantity", 0),
                    getattr(t, "timestamp", 0),
                ])
        return out

    def _compress_orders(self, orders: dict) -> list:
        out = []
        for arr in orders.values():
            for o in arr:
                out.append([o.symbol, o.price, o.quantity])
        return out


logger = Logger()


class Trader:
    def __init__(self, params=None):
        if params is None:
            params = PARAMS
        self.params = params

    def bid(self):
        ASH_SANDBOX_PNL = 1700
        FINAL_SCALE = 9.23
        MAF_FLOW_BOOST = 0.25
        PEPPER_CAPPED = True
        ash_final = ASH_SANDBOX_PNL * FINAL_SCALE
        ash_boost = ash_final * MAF_FLOW_BOOST
        pep_boost = 0 if PEPPER_CAPPED else 500
        maf_value = ash_boost + pep_boost
        STRATEGY_MULTIPLIER = 1.8
        effective_value = maf_value * STRATEGY_MULTIPLIER
        TOP_10_PCT_BID = 6000
        MAX_BID_FRACTION = 0.90
        max_profitable = int(effective_value * MAX_BID_FRACTION)
        final_bid = min(TOP_10_PCT_BID, max_profitable)
        return max(0, int(final_bid))

    def take_best_orders(
        self, product, fair_value, take_width, orders, order_depth,
        position, buy_order_volume, sell_order_volume,
        prevent_adverse=False, adverse_volume=0, buy_only=False,
    ):
        limit = POS_LIMITS[product]

        if len(order_depth.sell_orders) != 0:
            best_ask = min(order_depth.sell_orders.keys())
            best_ask_amt = -1 * order_depth.sell_orders[best_ask]
            if not prevent_adverse or abs(best_ask_amt) <= adverse_volume:
                if best_ask <= fair_value - take_width:
                    qty = min(best_ask_amt, limit - (position + buy_order_volume))
                    if qty > 0:
                        orders.append(Order(product, best_ask, qty))
                        buy_order_volume += qty
                        order_depth.sell_orders[best_ask] += qty
                        if order_depth.sell_orders[best_ask] == 0:
                            del order_depth.sell_orders[best_ask]

        if not buy_only and len(order_depth.buy_orders) != 0:
            best_bid = max(order_depth.buy_orders.keys())
            best_bid_amt = order_depth.buy_orders[best_bid]
            if not prevent_adverse or abs(best_bid_amt) <= adverse_volume:
                if best_bid >= fair_value + take_width:
                    qty = min(best_bid_amt, limit + (position - sell_order_volume))
                    if qty > 0:
                        orders.append(Order(product, best_bid, -qty))
                        sell_order_volume += qty
                        order_depth.buy_orders[best_bid] -= qty
                        if order_depth.buy_orders[best_bid] == 0:
                            del order_depth.buy_orders[best_bid]

        return buy_order_volume, sell_order_volume

    def clear_position_order(
        self, product, fair_value, width, orders, order_depth,
        position, buy_order_volume, sell_order_volume,
    ):
        limit = POS_LIMITS[product]
        position_after_take = position + buy_order_volume - sell_order_volume
        fair_for_bid = round(fair_value - width)
        fair_for_ask = round(fair_value + width)

        buy_qty_cap = limit - (position + buy_order_volume)
        sell_qty_cap = limit + (position - sell_order_volume)

        if position_after_take > 0:
            clear_qty = sum(
                volume for price, volume in order_depth.buy_orders.items()
                if price >= fair_for_ask
            )
            clear_qty = min(clear_qty, position_after_take)
            sent = min(sell_qty_cap, clear_qty)
            if sent > 0:
                orders.append(Order(product, fair_for_ask, -abs(sent)))
                sell_order_volume += abs(sent)

        if position_after_take < 0:
            clear_qty = sum(
                abs(volume) for price, volume in order_depth.sell_orders.items()
                if price <= fair_for_bid
            )
            clear_qty = min(clear_qty, abs(position_after_take))
            sent = min(buy_qty_cap, clear_qty)
            if sent > 0:
                orders.append(Order(product, fair_for_bid, abs(sent)))
                buy_order_volume += abs(sent)

        return buy_order_volume, sell_order_volume

    def make_orders(
        self, product, order_depth, fair_value, position,
        buy_order_volume, sell_order_volume,
        disregard_edge, join_edge, default_edge,
        manage_position=False, soft_position_limit=0,
        soft_position_bias=0,
        bid_levels=1, ask_levels=1,
        bid_edge=None, ask_edge=None,
    ):
        orders = []
        limit = POS_LIMITS[product]

        asks_above_fair = [p for p in order_depth.sell_orders.keys()
                           if p > fair_value + disregard_edge]
        bids_below_fair = [p for p in order_depth.buy_orders.keys()
                           if p < fair_value - disregard_edge]

        best_ask_above_fair = min(asks_above_fair) if asks_above_fair else None
        best_bid_below_fair = max(bids_below_fair) if bids_below_fair else None

        _bid_edge = bid_edge if bid_edge is not None else default_edge
        _ask_edge = ask_edge if ask_edge is not None else default_edge

        ask = round(fair_value + _ask_edge)
        if best_ask_above_fair is not None:
            if abs(best_ask_above_fair - fair_value) <= join_edge:
                ask = best_ask_above_fair
            else:
                ask = best_ask_above_fair - 1

        bid = round(fair_value - _bid_edge)
        if best_bid_below_fair is not None:
            if abs(fair_value - best_bid_below_fair) <= join_edge:
                bid = best_bid_below_fair
            else:
                bid = best_bid_below_fair + 1

        if manage_position:
            effective_pos = position - soft_position_bias
            if effective_pos > soft_position_limit:
                ask -= 1
            elif effective_pos < -soft_position_limit:
                bid += 1

        buy_qty = limit - (position + buy_order_volume)
        if buy_qty > 0 and bid_levels > 0:
            base = buy_qty // bid_levels
            for lvl in range(bid_levels):
                q = base if lvl < bid_levels - 1 else buy_qty - base * (bid_levels - 1)
                if q > 0:
                    orders.append(Order(product, round(bid) - lvl, q))
        sell_qty = limit + (position - sell_order_volume)
        if sell_qty > 0 and ask_levels > 0:
            base = sell_qty // ask_levels
            for lvl in range(ask_levels):
                q = base if lvl < ask_levels - 1 else sell_qty - base * (ask_levels - 1)
                if q > 0:
                    orders.append(Order(product, round(ask) + lvl, -q))

        return orders, buy_order_volume, sell_order_volume

    def compute_fair(self, product, order_depth, trader_obj, state):
        p = self.params[product]
        mode = p.get('fair_mode', 'ema_reversion')

        ema_key = f'{product}_ema'
        last_fair_key = f'{product}_last_fair'

        if not order_depth.sell_orders or not order_depth.buy_orders:
            last_fair = trader_obj.get(last_fair_key)
            if last_fair is None:
                return None
            if p.get('use_drift', False):
                return last_fair + PEPPER_DRIFT_PER_TICK
            return last_fair

        best_bid = max(order_depth.buy_orders.keys())
        best_ask = min(order_depth.sell_orders.keys())
        l1_mid = (best_bid + best_ask) / 2

        bid_vol = abs(order_depth.buy_orders.get(best_bid, 0))
        ask_vol = abs(order_depth.sell_orders.get(best_ask, 0))
        total = bid_vol + ask_vol
        imb = (bid_vol - ask_vol) / total if total > 0 else 0

        MM_LO, MM_HI = 8, 20
        mm_mid_key = f'{product}_mm_mid'

        mm_bid = best_bid if MM_LO <= bid_vol <= MM_HI else None
        mm_ask = best_ask if MM_LO <= ask_vol <= MM_HI else None

        if mm_bid is None:
            for px_ in sorted(order_depth.buy_orders.keys(), reverse=True):
                if MM_LO <= abs(order_depth.buy_orders[px_]) <= MM_HI:
                    mm_bid = px_
                    break
        if mm_ask is None:
            for px_ in sorted(order_depth.sell_orders.keys()):
                if MM_LO <= abs(order_depth.sell_orders[px_]) <= MM_HI:
                    mm_ask = px_
                    break

        if mm_bid is not None and mm_ask is not None:
            current_mm_mid = (mm_bid + mm_ask) / 2
            trader_obj[mm_mid_key] = current_mm_mid
        else:
            current_mm_mid = trader_obj.get(mm_mid_key)

        if p.get('use_microprice', False) and total > 0:
            micro = (best_ask * bid_vol + best_bid * ask_vol) / total
        else:
            micro = l1_mid

        if mode == 'kalman_reversion' and current_mm_mid is not None:
            base = current_mm_mid
        else:
            base = micro

        if mode == 'kalman_reversion':
            kf_x_key = f'{product}_kf_x'
            kf_P_key = f'{product}_kf_P'

            Q = p.get('kf_Q', 1.0)
            R = p.get('kf_R', 64.0)

            x_prev = trader_obj.get(kf_x_key)
            P_prev = trader_obj.get(kf_P_key)

            if x_prev is None or abs(l1_mid - x_prev) > 50:
                x_prev = l1_mid
                P_prev = R

            x_pred = x_prev
            P_pred = P_prev + Q

            K = P_pred / (P_pred + R)
            x_new = x_pred + K * (base - x_pred)
            P_new = (1.0 - K) * P_pred

            trader_obj[kf_x_key] = x_new
            trader_obj[kf_P_key] = P_new

            fair = x_new

            l2l1_coef = p.get('l2l1_coef', 0.0)
            if l2l1_coef != 0.0:
                try:
                    sb = sorted(order_depth.buy_orders.items(), reverse=True)
                    sa = sorted(order_depth.sell_orders.items())
                    if len(sb) >= 2 and len(sa) >= 2:
                        l2m = (sb[1][0] + sa[1][0]) / 2
                        fair += l2l1_coef * (l2m - l1_mid)
                except Exception:
                    pass

            # VARIANT G: momentum-based quote skew.
            # Maintain a rolling history of l1_mid values and skew fair toward recent direction.
            if p.get('mom_skew_enabled', False):
                hist_key = f'{product}_mid_hist'
                hist = trader_obj.get(hist_key) or []
                # state.timestamp is in units of 100 per tick (0, 100, 200, ...).
                # Store (timestamp, mid) pairs; cap length to lookback+some buffer.
                now_ts = state.timestamp
                hist.append([now_ts, l1_mid])
                lookback = p.get('mom_skew_lookback', 200)
                # keep last 2*lookback of entries to bound memory
                max_keep = max(5, int(2 * lookback / 100) + 2)
                if len(hist) > max_keep:
                    hist = hist[-max_keep:]
                # find reference mid at now_ts - lookback (or earliest available)
                target_ts = now_ts - lookback
                ref_mid = None
                for ts_i, m_i in hist:
                    if ts_i <= target_ts:
                        ref_mid = m_i  # last one at or before target
                if ref_mid is None and len(hist) >= 2:
                    ref_mid = hist[0][1]  # earliest known
                if ref_mid is not None:
                    mom = l1_mid - ref_mid
                    # Skew is COUNTER-TREND: on up-momentum, lower fair (avoid bid-hits
                    # during rally exhaustion, catch top with ask). On down-momentum,
                    # raise fair (avoid sell-hits during capitulation bottom).
                    # Empirically: 500-tick future move after up-mom fills averaged -2.5
                    #              500-tick future move after dn-mom fills averaged +3.6
                    skew = -p.get('mom_skew_coef', 0.30) * mom
                    cap = p.get('mom_skew_cap', 2.0)
                    if skew > cap: skew = cap
                    elif skew < -cap: skew = -cap
                    fair += skew
                trader_obj[hist_key] = hist

            trader_obj[last_fair_key] = fair
            return fair

        alpha = p.get('ema_alpha', 0.10)
        prev_ema = trader_obj.get(ema_key)
        if prev_ema is None or abs(l1_mid - prev_ema) > 50:
            ema = l1_mid
        else:
            ema = alpha * l1_mid + (1 - alpha) * prev_ema
        trader_obj[ema_key] = ema

        residual = l1_mid - ema
        fair = base

        rev_coef = p.get('reversion_coef', 0.50)
        fair -= rev_coef * residual

        imb_coef = p.get('imb_coef', 0.0)
        fair += imb_coef * imb

        l2l1_coef = p.get('l2l1_coef', 0.0)
        if l2l1_coef != 0.0:
            try:
                sb = sorted(order_depth.buy_orders.items(), reverse=True)
                sa = sorted(order_depth.sell_orders.items())
                if len(sb) >= 2 and len(sa) >= 2:
                    l2m = (sb[1][0] + sa[1][0]) / 2
                    fair += l2l1_coef * (l2m - l1_mid)
            except Exception:
                pass

        ofi_coef = p.get('ofi_coef', 0.0)
        if ofi_coef != 0.0:
            ofi_key = f'{product}_prev_book'
            prev_book = trader_obj.get(ofi_key)
            ofi = 0.0
            if prev_book is not None:
                pb, pbv, pa, pav = prev_book
                if abs(best_bid - pb) + abs(best_ask - pa) < 50:
                    if best_bid > pb:
                        ofi += bid_vol
                    elif best_bid == pb:
                        ofi += (bid_vol - pbv)
                    else:
                        ofi -= pbv
                    if best_ask < pa:
                        ofi -= ask_vol
                    elif best_ask == pa:
                        ofi -= (ask_vol - pav)
                    else:
                        ofi += pav
            trader_obj[f'{product}_prev_book'] = [best_bid, bid_vol, best_ask, ask_vol]
            fair += ofi_coef * ofi

        if p.get('use_drift', False):
            fair += PEPPER_DRIFT_PER_TICK

        trader_obj[last_fair_key] = fair
        return fair

    def get_l2l1_signal(self, order_depth):
        try:
            sb = sorted(order_depth.buy_orders.items(), reverse=True)
            sa = sorted(order_depth.sell_orders.items())
            if len(sb) >= 2 and len(sa) >= 2:
                l1m = (sb[0][0] + sa[0][0]) / 2
                l2m = (sb[1][0] + sa[1][0]) / 2
                return l2m - l1m
        except Exception:
            pass
        return 0

    def run(self, state: TradingState):
        trader_obj = {}
        if state.traderData:
            try:
                trader_obj = json.loads(state.traderData)
            except Exception:
                trader_obj = {}

        result = {}

        for product in [ASH, PEPPER]:
            if product not in state.order_depths:
                continue
            p = self.params[product]
            pos = state.position.get(product, 0)
            od = state.order_depths[product]

            fair = self.compute_fair(product, od, trader_obj, state)
            if fair is None:
                continue

            orders: List[Order] = []
            bov = sov = 0
            buy_only = p.get('buy_only', False)

            bov, sov = self.take_best_orders(
                product, fair, p['take_width'], orders, od, pos, bov, sov,
                prevent_adverse=p.get('prevent_adverse', False),
                adverse_volume=p.get('adverse_volume', 0),
                buy_only=buy_only,
            )

            if not buy_only:
                skip_clear = False
                if product == ASH and od.buy_orders and od.sell_orders:
                    best_bid_c = max(od.buy_orders)
                    best_ask_c = min(od.sell_orders)
                    bv_c = abs(od.buy_orders[best_bid_c])
                    av_c = abs(od.sell_orders[best_ask_c])
                    tot_c = bv_c + av_c
                    if tot_c > 0:
                        imb_c = (bv_c - av_c) / tot_c
                        if pos > 5 and imb_c > 0.3:
                            skip_clear = True
                        elif pos < -5 and imb_c < -0.3:
                            skip_clear = True

                if not skip_clear:
                    bov, sov = self.clear_position_order(
                        product, fair, p['clear_width'], orders, od, pos, bov, sov,
                    )

            base_lvl = p.get('levels', 2)
            bid_lvl = ask_lvl = base_lvl
            if p.get('use_l2l1_signal', False):
                sig = self.get_l2l1_signal(od)
                if sig > 0:
                    bid_lvl = base_lvl + 1
                    ask_lvl = max(1, base_lvl - 1)
                elif sig < 0:
                    bid_lvl = max(1, base_lvl - 1)
                    ask_lvl = base_lvl + 1

            if buy_only:
                ask_lvl = 0
                spike_thresh = p.get('spike_sell_threshold', 0)
                if spike_thresh > 0 and product == PEPPER:
                    if pos >= POS_LIMITS[product] and od.buy_orders and od.sell_orders:
                        l1_mid = (max(od.buy_orders) + min(od.sell_orders)) / 2
                        best_bid = max(od.buy_orders)
                        if best_bid >= l1_mid + spike_thresh:
                            sell_qty = min(10, pos + sov)
                            if sell_qty > 0:
                                orders.append(Order(product, best_bid, -sell_qty))
                                sov += sell_qty

                # VARIANT E: asymmetric MM — post a small ask at fair + asym_ask_edge
                # when we're comfortably long (pos >= asym_ask_min_pos). This captures
                # upward spikes passively without sacrificing drift farming.
                # The ask only fills if market ticks up into our quote — we keep
                # most of our long position intact for drift.
                if p.get('asym_ask_enabled', False) and product == PEPPER:
                    min_pos = p.get('asym_ask_min_pos', 40)
                    asym_edge = p.get('asym_ask_edge', 8)
                    asym_size = p.get('asym_ask_size', 10)
                    if pos >= min_pos and od.buy_orders and od.sell_orders:
                        # Post ask at fair + asym_edge
                        best_ask_px = min(od.sell_orders)
                        target_ask_price = int(round(fair + asym_edge))
                        # Don't price inside best_ask; if our target is below,
                        # step one tick below best_ask for queue priority
                        if target_ask_price < best_ask_px:
                            target_ask_price = best_ask_px - 1
                        # Sizing: capped at asym_size, respecting position limit
                        # Max sellable = POS_LIMIT + pos - sov (how many more we can short)
                        max_sellable = POS_LIMITS[product] + pos - sov
                        actual_size = min(asym_size, max_sellable)
                        if actual_size > 0:
                            orders.append(Order(product, target_ask_price, -actual_size))
                            sov += actual_size


            effective_edge = p['default_edge']
            if product == ASH and od.buy_orders and od.sell_orders:
                current_spread = min(od.sell_orders) - max(od.buy_orders)
                if current_spread <= 12:
                    effective_edge = max(effective_edge, 5)

            bid_edge = effective_edge
            ask_edge = effective_edge
            if product == ASH and od.buy_orders and od.sell_orders:
                best_bid_ = max(od.buy_orders)
                best_ask_ = min(od.sell_orders)
                bv_ = abs(od.buy_orders[best_bid_])
                av_ = abs(od.sell_orders[best_ask_])
                tot_ = bv_ + av_
                if tot_ > 0:
                    imb_ = (bv_ - av_) / tot_
                    if imb_ > 0.5:
                        ask_edge = effective_edge + 2
                        bid_edge = effective_edge - 1
                    elif imb_ < -0.5:
                        bid_edge = effective_edge + 2
                        ask_edge = effective_edge - 1

            # VARIANT M: denoised microprice z-score skew for ASH
            if product == ASH and p.get('zscore_enabled', False):
                window = p.get('zscore_window', 100)
                entry_z = p.get('zscore_entry', 1.5)
                skew_edge = p.get('zscore_skew_edge', 2)

                # Compute denoised microprice (volume-weighted mid)
                if od.buy_orders and od.sell_orders:
                    best_bid_ = max(od.buy_orders)
                    best_ask_ = min(od.sell_orders)
                    bid_vol_ = sum(od.buy_orders.values())
                    ask_vol_ = sum(abs(v) for v in od.sell_orders.values())
                    tot_vol_ = bid_vol_ + ask_vol_
                    if tot_vol_ > 0:
                        cur_micro = (best_bid_ * ask_vol_ + best_ask_ * bid_vol_) / tot_vol_
                    else:
                        cur_micro = (best_bid_ + best_ask_) / 2
                else:
                    cur_micro = None

                # Backfill: use last known microprice on empty ticks
                micro_hist_key = 'ash_micro_hist'
                micro_hist = trader_obj.get(micro_hist_key, [])
                if cur_micro is not None:
                    micro_hist.append(cur_micro)
                elif micro_hist:
                    micro_hist.append(micro_hist[-1])  # forward fill

                if len(micro_hist) > window + 20:
                    micro_hist = micro_hist[-(window + 20):]
                trader_obj[micro_hist_key] = micro_hist

                if len(micro_hist) >= window:
                    # Rolling linear regression on denoised microprice
                    ys = micro_hist[-window:]
                    x_mean = (window - 1) / 2
                    y_mean = sum(ys) / window
                    ss_xx = sum((j - x_mean) ** 2 for j in range(window))
                    slope = sum((j - x_mean) * (ys[j] - y_mean) for j in range(window)) / ss_xx if ss_xx else 0
                    intercept = y_mean - slope * x_mean
                    rolling_fair = intercept + slope * window  # extrapolate 1 tick ahead

                    residual = (cur_micro if cur_micro else micro_hist[-1]) - rolling_fair

                    # Rolling z-score of residuals
                    res_hist_key = 'ash_res_hist'
                    res_hist = trader_obj.get(res_hist_key, [])
                    res_hist.append(residual)
                    if len(res_hist) > window:
                        res_hist = res_hist[-window:]
                    trader_obj[res_hist_key] = res_hist

                    if len(res_hist) >= 20:
                        res_mean = sum(res_hist) / len(res_hist)
                        res_std = (sum((r - res_mean) ** 2 for r in res_hist) / len(res_hist)) ** 0.5
                        if res_std > 0:
                            z = (residual - res_mean) / res_std
                            # Skew quotes based on z
                            if z > entry_z:
                                # Overpriced: tighten ask only, keep bid normal
                                ask_edge = max(1, ask_edge - skew_edge)
                            elif z < -entry_z:
                                # Underpriced: tighten bid only, keep ask normal
                                bid_edge = max(1, bid_edge - skew_edge)

            make_orders, _, _ = self.make_orders(
                product, od, fair, pos, bov, sov,
                p['disregard_edge'], p['join_edge'], effective_edge,
                manage_position=True,
                soft_position_limit=p['soft_position_limit'],
                soft_position_bias=0,
                bid_levels=bid_lvl,
                ask_levels=ask_lvl,
                bid_edge=bid_edge, ask_edge=ask_edge,
            )
            result[product] = orders + make_orders

        try:
            trader_data = json.dumps(trader_obj)
        except Exception:
            trader_data = ''

        logger.flush(state, result)
        return result, 0, trader_data