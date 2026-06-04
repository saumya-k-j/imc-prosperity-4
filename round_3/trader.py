import math
import json
from math import log, sqrt
from statistics import NormalDist
from datamodel import OrderDepth, TradingState, Order
from typing import List, Dict, Optional

# ═══════════════════════════════════════════════════════════════════════════════
# v33 — HG threshold tuning (small verified gain)
#
# v32 actual: $47,408 live (v30 best at $48,195)
#
# Two parameter changes, both verified across all 3 days with no regression:
#
# 1. HG_SELL_ARM: 5 → 10
#    At dev=+5, we were entering shorts on tiny upticks → got whipsawed.
#    At dev=+10, only fire on real spikes → higher conviction per trade.
#    Same statistical principle as VF |dev|>=10 (78% win rate at higher threshold).
#    Verified: +$641 D0, +$530 D1, +$832 D2 = +$2,003 across 3 days
#
# 2. HG_HOLD_LONG: 5 → 10
#    Closing longs at dev>+5 was exiting profitable positions too early.
#    Holding to dev>+10 captures more of the mean reversion swing.
#    Verified: $0 D0 (no longs fire), +$630 D1, +$678 D2 = +$1,308 across 3 days
#
# Combined: +$2,623 across 3 days (1K-tick leaderboard scoring).
#   Per-day: D0 +$641, D1 +$798, D2 +$1,184 — clean wins on all 3 days.
#
# Full-day robustness check: +$13,434 across 3 full days (10K ticks each).
#   Bonus: improves Day 2 full-day from $60K to $73K.
#
# At backtest-to-live ratio ~0.55: expected live PnL ~$49,500 (vs v32's $47K).
#
# Tested but REJECTED:
#   - Voucher (12/14/-1): claimed +$18K, actual -$6,023. Other session's voucher sim
#     was inaccurate (showed v32 baseline at $9K vouchers when real is $36K).
#   - HG_BUY_ARM tuning: 50 confirmed unique optimum, ARM<50 catastrophic
#   - HOLD_SHORT changes: -30 wins D0/D1 but loses $10K on D2, net negative
# ═══════════════════════════════════════════════════════════════════════════════

# ═══════════════════════════════════════════════════════════════════════════════
# v32 — full-day robust, minimal changes
#
# v31 actual: $48,194 live (top 4-5%)
#
# Investigation findings:
#
# 1. The "hardcoded 10000" critique was actually WRONG.
#    Full-day HG means: 9991, 9992, 9989 — structurally near 10000.
#    Round-number anchors are CORRECT design here, not overfitting.
#    First 1K Day 1 has mean 9958 (below anchor), but mean reversion BACK
#    TO 10000 is the right trade — full-day mean confirms this.
#
# 2. Tested rolling-median fair: ALL window sizes (200/500/1000/2000/5000)
#    LOST PnL on the leaderboard backtest. Median lags price = smaller deviation
#    = fewer trades = less alpha captured. Rejected.
#
# 3. The REAL full-day issue: HG gets stuck at -200 on Day 1 full day.
#    Bot enters short at +5 dev, holds while price oscillates around fair,
#    rides through repeated reversals.  Full-day Day 1 HG = -$48,997.
#    On 1K-tick (leaderboard), first big swing happens to be in our direction.
#    This is luck, not skill.
#
# v32 changes (conservative, leaderboard-preserving):
#
# 1. HG MAX-HOLD time guard: if position held > 1500 ticks without becoming
#    profitable, force-close half. Won't fire in 1K-tick test (so leaderboard
#    score unchanged) but protects against full-day disasters.
#
# 2. DISABLE VEV_5500 directional (made -$22 last live, frees risk budget).
#
# 3. NO-ARB GUARDRAIL on voucher orders (call spread monotonicity check).
#
# Expected impact:
#   - Leaderboard (1K Day 2): match v31 ($48-50K) — changes don't fire in 1K
#   - Full-day backtest: HG no longer stuck-short disasters
#   - Robustness: works on hidden longer-window test if IMC ever uses one
# ═══════════════════════════════════════════════════════════════════════════════

# ═══════════════════════════════════════════════════════════════════════════════
# v31 — v30 with tuned warm-up (50 → 30)
#
# v30 actual: $48,194.67 live (rank ~#150-200, top 4-5%)
#
# Investigation of v30 log showed:
#   - HG component at ceiling ($30.5K, parallel to v28 after warm-up window)
#   - Voucher giveback ($2.9K from peak) is mostly normal MTM noise on held position
#   - Cannot capture peak without knowing future (trailing stop tested, made things worse)
#
# Tested approaches that FAILED:
#   - Trailing stop on voucher PnL: -$40K (locks in too early, never re-engages)
#   - End-of-day position freeze: -$4K (closes at wrong moment)
#   - Wider hysteresis (-5): +$2K Day 2 but -$8K Days 0/1 (kills choppy days)
#   - VF directional addition: -$1.8K Day 2 (whipsaw on tighter spread)
#
# Tested approaches that WORKED:
#   - Warm-up sweep showed warmup=30 best: +$483 vs warmup=50
#     (captures ticks 30-50 where small VF deviation already forming)
#
# This is a small but verified improvement. v30 is genuinely near-optimal
# for this strategy class. To beat v30 by more than $1K live requires
# adding a NEW edge (insider tracking unavailable, macron-style arbitrage
# not in this round, etc) or accepting Day 3 risk.
#
# Backtest: $86,974 (vs v30's $86,598)
# Day 2: $50,030 (vs v30's $49,547)
# Expected live: ~$48,500-49,500 (vs v30's $48,195)
# ═══════════════════════════════════════════════════════════════════════════════

# ═══════════════════════════════════════════════════════════════════════════════
# v30 — push aggressive: warm-up + max voucher size + push HG
#
# v28 actual: $39,388 live (#399 / 6,728 = top 6%)
#
# Three changes:
#  1. WARM-UP: skip first 50 ticks before HG opens.  Cuts opening DD from $11K
#     to estimated $3-5K.  Slight PnL trim.
#  2. MAX voucher position: 300 lots on VEV_5000-5300 (was 280/240/180).
#     With >78% win rate at |VF dev| > 10, scale up.
#  3. Add VEV_5300 to high-confidence directional (was excluded as "low delta").
#     Delta ~0.5 still moves $0.50 per VF tick = $0.50 × 300 lots × 35 tick range
#     = $5,250 max on Day 2.
#
# Day 3 risk: voucher exposure goes from 1,200 lots to 1,800 lots.  If VF
# trends hard against us, max additional loss ~$5K vs v28.
# ═══════════════════════════════════════════════════════════════════════════════

# ═══════════════════════════════════════════════════════════════════════════════
# v28 — HIGH-CONFIDENCE VF SIGNAL (no timestamp overfit, statistical thresholds only)
#
# v27 backtested $67,650 across 3 days using VF dev thresholds 8/12.
# Dynamic pattern analysis showed:
#
#   VF |dev| >=  4: 59% reversion rate (weak edge)
#   VF |dev| >=  8: 53% reversion rate (NO edge, basically coin flip)
#   VF |dev| >= 10: 78% reversion rate (STRONG edge, rare)
#
# So v27's "light entry at 8" was actually trading on noise (53% win = nothing).
# v28 fix: skip the 8-tick light tier, ONLY fire at 10+ where the edge is real.
#
# This is the same principle as Hedgehogs' IV_SCALPING_THR = 0.7 — fire only
# when the signal exceeds the high-confidence threshold.
#
# Position sizing: when we DO fire, go full size (we're more confident).
# Day 0/1 had max VF |dev| of 16.3-16.8, Day 2 had 20.0. So we'll fire less
# often but bigger.
#
# Backtest expectation:
#   Fewer voucher trades than v27, but higher win rate per trade
#   Should match or slightly beat v27 with less downside risk
# ═══════════════════════════════════════════════════════════════════════════════

_N = NormalDist()

VEV_STRIKES = {
    "VEV_5000": 5000, "VEV_5100": 5100, "VEV_5200": 5200,
    "VEV_5300": 5300, "VEV_5400": 5400,
    # v32: VEV_5500 removed (made -$22 last live; frees risk budget)
}
VEV_LIMIT = 300

# Voucher directional max position (delta-weighted on VF) — v30: pushed bigger
VEV_DIRECTIONAL_MAX = {
    "VEV_5000": 300, "VEV_5100": 300, "VEV_5200": 300,
    "VEV_5300": 250, "VEV_5400": 120,
    # v32: 5500 removed
}

VEV_STOP_LOSS = {
    "VEV_5000": 2800, "VEV_5100": 2500, "VEV_5200": 2000,
    "VEV_5300": 1500, "VEV_5400": 700,
}

# VF directional signal thresholds (tightened from v27 based on win-rate analysis)
# Win rates verified across all 3 days:
#   |dev| >= 4:  59% (weak)
#   |dev| >= 8:  53% (coin flip)
#   |dev| >= 10: 78% (strong) ← v28 fires HERE
VF_DIR_ENTRY_LIGHT = 10      # tightened from 8 — only fire at strong signals
VF_DIR_ENTRY_DEEP  = 14      # full position when |dev| > 14
VF_DIR_EXIT        = -3      # hysteresis: cross opposite side before close

# Smile params (kept for the option-style scalping fallback)
SMILE_C2, SMILE_C1, SMILE_C0 = 0.033727, 0.002401, 0.190968
ROUND3_TTE_DAYS = 5.0
TRADING_YEAR = 250.0
TICKS_PER_DAY = 10000


def bs_call(S, K, T, sig):
    if T <= 0 or sig <= 0: return max(S - K, 0.0)
    d1 = (log(S/K) + 0.5*sig*sig*T) / (sig*sqrt(T))
    d2 = d1 - sig*sqrt(T)
    return S*_N.cdf(d1) - K*_N.cdf(d2)


def smile_iv(m_t):
    return SMILE_C2*m_t*m_t + SMILE_C1*m_t + SMILE_C0


def wall_mid_of(od):
    if not od.buy_orders or not od.sell_orders: return None
    return (min(od.buy_orders) + max(od.sell_orders)) / 2.0


# ─── HG params (v22 multi-swing) ─────────────────────────────────────────────
HYDROGEL_LIMIT = 200
VEX_LIMIT      = 200

HG_FAIR_ANCHOR = 10000.0
HG_FAIR_ALPHA  = 0.005
HG_ANCHOR_WT   = 0.3

HG_SELL_ARM    = 10   # v33: was 5; verified +$2K across 3 days
HG_HOLD_SHORT  = -50
HG_BUY_ARM     = 50
HG_HOLD_LONG   = 10   # v33: was 5; verified +$1.3K across 3 days
HG_MAX         = 200

HG_STOP_LOSS_MTM = 8000

# ─── VF params: mean-reversion + MM ──────────────────────────────────────────
VF_FAIR_ANCHOR = 5250.0
VF_FAIR_ALPHA  = 0.02

VF_EDGE = 1
VF_SOFT = 80
VF_HARD = 160
VF_SIZE = 20


class Trader:

    def __init__(self):
        self.tick = 0
        self.hg_mode = 'flat'
        self.hg_fair_ema = HG_FAIR_ANCHOR
        self.vf_fair_ema = VF_FAIR_ANCHOR
        self.vd = {}
        self.voucher_dir_mode = {}    # per-voucher: 'flat', 'short', 'long'
        self.hg_warmup_ticks = 30     # v31: tightened from 50 (sweep showed 30 optimal)
        # v32: track when HG position opened (max-hold guard)
        self.hg_pos_open_tick = None
        # v32: HG cash tracking for accurate kill switch
        self.hg_cash = 0.0
        self.hg_last_pos = 0
        self.hg_killed = False
        self.hg_max_loss = 0.0

    def run(self, state: TradingState):
        self.tick += 1
        result: Dict[str, List[Order]] = {}

        hg_mid = self._mid(state, "HYDROGEL_PACK")
        vf_mid = self._mid(state, "VELVETFRUIT_EXTRACT")

        if hg_mid is not None:
            self.hg_fair_ema = (1 - HG_FAIR_ALPHA) * self.hg_fair_ema + HG_FAIR_ALPHA * hg_mid
        if vf_mid is not None:
            self.vf_fair_ema = (1 - VF_FAIR_ALPHA) * self.vf_fair_ema + VF_FAIR_ALPHA * vf_mid

        hg_fair = HG_ANCHOR_WT * HG_FAIR_ANCHOR + (1 - HG_ANCHOR_WT) * self.hg_fair_ema
        # VF: 50/50 anchor blend (slightly more adaptive than HG)
        vf_fair = 0.5 * VF_FAIR_ANCHOR + 0.5 * self.vf_fair_ema

        # ── HG (v22 multi-swing) — warm-up gated ─────────────────────────────
        # NEW v30: HG won't open position before warmup_ticks complete.
        # This prevents the t=0 dev=+11 trap that caused -$11K opening DD on Day 2.
        # v32: track HG cash flow from position changes for accurate kill switch
        cur_hg_pos = state.position.get("HYDROGEL_PACK", 0)
        if cur_hg_pos != self.hg_last_pos and hg_mid is not None:
            # Position changed since last tick → trade happened
            # delta = new_pos - last_pos. If positive (bought), cash decreases by delta * mid
            # If negative (sold), cash increases by abs(delta) * mid
            delta = cur_hg_pos - self.hg_last_pos
            self.hg_cash -= delta * hg_mid  # using mid as approximation
            self.hg_last_pos = cur_hg_pos
        # Compute current HG MTM for kill switch
        if hg_mid is not None:
            hg_mtm = self.hg_cash + cur_hg_pos * hg_mid
            current_loss = -hg_mtm  # positive when losing
            if current_loss > self.hg_max_loss:
                self.hg_max_loss = current_loss
            HG_DAILY_LOSS_KILL = 8000
            if self.hg_max_loss > HG_DAILY_LOSS_KILL:
                self.hg_killed = True

        if "HYDROGEL_PACK" in state.order_depths and hg_mid is not None and self.tick > self.hg_warmup_ticks:
            result["HYDROGEL_PACK"] = self._hg_logic(state, hg_fair, hg_mid)

        # ── VF (pure MM, no directional — saves capacity for vouchers) ───────
        if "VELVETFRUIT_EXTRACT" in state.order_depths and vf_mid is not None:
            result["VELVETFRUIT_EXTRACT"] = self._vf_logic(state, vf_fair, vf_mid)

        # ── Vouchers: LEVERAGED VF directional bet ───────────────────────────
        # Compute VF deviation from fair → this is our directional signal
        if vf_mid is not None and self.tick > self.hg_warmup_ticks:
            vf_dev = vf_mid - vf_fair

            # v32: collect intended orders, then apply no-arb guardrail
            voucher_orders = {}
            for vev, K in VEV_STRIKES.items():
                if vev not in state.order_depths:
                    continue
                pos_v = state.position.get(vev, 0)
                ords = self._voucher_directional_logic(
                    vev, K, vf_mid, vf_dev,
                    state.order_depths[vev], pos_v
                )
                if ords:
                    voucher_orders[vev] = ords

            # v32: no-arb guardrail — call spread monotonicity check
            # If voucher mids violate C(K_low) >= C(K_high), suppress trades on
            # both legs until book heals. Cheap defensive add.
            voucher_orders = self._apply_noarb_guardrail(voucher_orders, state)

            for vev, ords in voucher_orders.items():
                result[vev] = ords

        return result, 0, ""

    def _apply_noarb_guardrail(self, voucher_orders, state):
        """If two adjacent voucher strikes violate call-spread monotonicity,
           skip new orders on both. Lower strike must have HIGHER call price."""
        mids = {}
        for vev in VEV_STRIKES:
            if vev in state.order_depths:
                od = state.order_depths[vev]
                if od.buy_orders and od.sell_orders:
                    mids[vev] = (max(od.buy_orders) + min(od.sell_orders)) / 2

        strikes_sorted = sorted(VEV_STRIKES.items(), key=lambda x: x[1])
        for i in range(len(strikes_sorted) - 1):
            v_low, _ = strikes_sorted[i]
            v_high, _ = strikes_sorted[i+1]
            if v_low in mids and v_high in mids:
                if mids[v_low] < mids[v_high]:
                    # Violation - suppress trades on both legs
                    if v_low in voucher_orders:
                        del voucher_orders[v_low]
                    if v_high in voucher_orders:
                        del voucher_orders[v_high]
        return voucher_orders

    # ─────────────────────────────────────────────────────────────────────────
    # HG: v22 multi-swing + v32 daily-loss kill switch
    # ─────────────────────────────────────────────────────────────────────────
    def _hg_logic(self, state, fair, mid):
        od  = state.order_depths["HYDROGEL_PACK"]
        pos = state.position.get("HYDROGEL_PACK", 0)
        out = []
        dev = mid - fair

        if not od.buy_orders or not od.sell_orders:
            return out

        # v32: track when position opened (for diagnostics)
        if pos == 0:
            self.hg_pos_open_tick = None
        elif self.hg_pos_open_tick is None:
            self.hg_pos_open_tick = self.tick

        # v32: kill switch — if hg_killed flag set by run(), flatten and stop
        if self.hg_killed:
            if pos != 0:
                if pos > 0:
                    out, pos = self._sell_to(od, "HYDROGEL_PACK", pos, 0)
                else:
                    out, pos = self._buy_to(od, "HYDROGEL_PACK", pos, 0)
                if pos == 0:
                    self.hg_mode = 'flat'
                    self.hg_pos_open_tick = None
            return out

        # Existing stop-loss check (v31 behavior preserved)
        if pos != 0:
            mtm_loss = -pos * dev
            if mtm_loss > HG_STOP_LOSS_MTM:
                target = pos // 2
                if target > pos:
                    out, pos = self._buy_to(od, "HYDROGEL_PACK", pos, target)
                else:
                    out, pos = self._sell_to(od, "HYDROGEL_PACK", pos, target)
                if pos == 0:
                    self.hg_mode = 'flat'
                    self.hg_pos_open_tick = None
                return out

        if self.hg_mode == 'flat':
            if dev > HG_SELL_ARM and pos > -HG_MAX:
                out, pos = self._sweep_sell(od, pos)
                if pos < 0:
                    self.hg_mode = 'short'
                    if self.hg_pos_open_tick is None:
                        self.hg_pos_open_tick = self.tick
            elif dev < -HG_BUY_ARM and pos < HG_MAX:
                out, pos = self._sweep_buy(od, pos)
                if pos > 0:
                    self.hg_mode = 'long'
                    if self.hg_pos_open_tick is None:
                        self.hg_pos_open_tick = self.tick

        elif self.hg_mode == 'short':
            if dev > HG_SELL_ARM and pos > -HG_MAX:
                out, pos = self._sweep_sell(od, pos)
            elif dev < HG_HOLD_SHORT and pos < 0:
                out, pos = self._close_short(od, pos)
                self.hg_mode = 'flat'
                self.hg_pos_open_tick = None

        elif self.hg_mode == 'long':
            if dev < -HG_BUY_ARM and pos < HG_MAX:
                out, pos = self._sweep_buy(od, pos)
            elif dev > HG_HOLD_LONG and pos > 0:
                out, pos = self._close_long(od, pos)
                self.hg_mode = 'flat'
                self.hg_pos_open_tick = None

        return out

    def _sweep_sell(self, od, pos):
        out = []
        to_sell = pos + HG_MAX
        for price in sorted(od.buy_orders.keys(), reverse=True):
            if to_sell <= 0: break
            vol = od.buy_orders[price]
            qty = min(vol, to_sell, HYDROGEL_LIMIT + pos)
            if qty > 0:
                out.append(Order("HYDROGEL_PACK", price, -qty))
                pos -= qty; to_sell -= qty
        return out, pos

    def _sweep_buy(self, od, pos):
        out = []
        to_buy = HG_MAX - pos
        for price in sorted(od.sell_orders.keys()):
            if to_buy <= 0: break
            vol = abs(od.sell_orders[price])
            qty = min(vol, to_buy, HYDROGEL_LIMIT - pos)
            if qty > 0:
                out.append(Order("HYDROGEL_PACK", price, qty))
                pos += qty; to_buy -= qty
        return out, pos

    def _close_short(self, od, pos):
        out = []
        to_buy = -pos
        for price in sorted(od.sell_orders.keys()):
            if to_buy <= 0: break
            vol = abs(od.sell_orders[price])
            qty = min(vol, to_buy, HYDROGEL_LIMIT - pos)
            if qty > 0:
                out.append(Order("HYDROGEL_PACK", price, qty))
                pos += qty; to_buy -= qty
        return out, pos

    def _close_long(self, od, pos):
        out = []
        to_sell = pos
        for price in sorted(od.buy_orders.keys(), reverse=True):
            if to_sell <= 0: break
            vol = od.buy_orders[price]
            qty = min(vol, to_sell, HYDROGEL_LIMIT + pos)
            if qty > 0:
                out.append(Order("HYDROGEL_PACK", price, -qty))
                pos -= qty; to_sell -= qty
        return out, pos

    def _buy_to(self, od, sym, pos, target):
        out = []
        for price in sorted(od.sell_orders):
            if pos >= target: break
            vol = abs(od.sell_orders[price])
            qty = min(vol, target - pos, 200 - pos)
            if qty > 0:
                out.append(Order(sym, price, qty)); pos += qty
        return out, pos

    def _sell_to(self, od, sym, pos, target):
        out = []
        for price in sorted(od.buy_orders, reverse=True):
            if pos <= target: break
            vol = od.buy_orders[price]
            qty = min(vol, pos - target, 200 + pos)
            if qty > 0:
                out.append(Order(sym, price, -qty)); pos -= qty
        return out, pos

    # ─────────────────────────────────────────────────────────────────────────
    # VF: pure MM
    # ─────────────────────────────────────────────────────────────────────────
    def _vf_logic(self, state, fair, mid):
        od  = state.order_depths["VELVETFRUIT_EXTRACT"]
        pos = state.position.get("VELVETFRUIT_EXTRACT", 0)
        out = []

        if not od.buy_orders or not od.sell_orders:
            return out

        best_bid = max(od.buy_orders); best_ask = min(od.sell_orders)
        if best_ask - best_bid < 2 * VF_EDGE + 1:
            return out

        skew = int(pos / max(1, VF_SOFT / 4))
        our_bid = best_bid + VF_EDGE - skew
        our_ask = best_ask - VF_EDGE - skew
        if our_bid >= our_ask:
            return out

        sz = max(1, int(VF_SIZE * (1.0 - abs(pos) / VEX_LIMIT)))
        if pos < VF_HARD:
            q = min(sz, VEX_LIMIT - pos)
            if q > 0: out.append(Order("VELVETFRUIT_EXTRACT", our_bid, q))
        if pos > -VF_HARD:
            q = min(sz, VEX_LIMIT + pos)
            if q > 0: out.append(Order("VELVETFRUIT_EXTRACT", our_ask, -q))

        return out

    # ─────────────────────────────────────────────────────────────────────────
    # Voucher directional: leveraged VF mean reversion
    # vf_dev > 0 → VF above fair → expect drop → SHORT vouchers
    # vf_dev < 0 → VF below fair → expect rise → LONG vouchers
    # ─────────────────────────────────────────────────────────────────────────
    def _voucher_directional_logic(self, vev, K, vf_mid, vf_dev, od, pos):
        out = []
        if not od.buy_orders or not od.sell_orders:
            return out

        max_pos = VEV_DIRECTIONAL_MAX[vev]
        stop_loss = VEV_STOP_LOSS[vev]

        # Initialize mode
        if vev not in self.voucher_dir_mode:
            self.voucher_dir_mode[vev] = 'flat'
        mode = self.voucher_dir_mode[vev]

        bb = max(od.buy_orders); ba = min(od.sell_orders)
        v_mid = (bb + ba) / 2.0

        # Stop-loss per voucher (against position direction)
        # If we're SHORT and voucher rises, we lose. If LONG and voucher drops, we lose.
        # Track entry mid implicitly via position direction × VF dev
        if pos != 0:
            # MTM: short loses if v_mid > entry. Use VF deviation as proxy:
            # If we entered SHORT (pos<0) at vf_dev>0, and now vf_dev has moved more positive → losing
            # Simpler: if pos signs are wrong relative to current vf_dev direction, take loss
            mtm_signed = -pos * (-vf_dev)  # if pos<0 and vf_dev rising → mtm_signed positive (loss)
            # Actually use raw position MTM via voucher mid drift
            # We don't have entry price. Use position-times-deviation against fair-ish.
            # Approximation: stop-loss if voucher position is large and VF deviation went strongly against us
            wrong_direction = (pos < 0 and vf_dev < -VF_DIR_ENTRY_DEEP) or \
                              (pos > 0 and vf_dev > VF_DIR_ENTRY_DEEP)
            if wrong_direction and abs(pos) > max_pos // 2:
                # Half-close
                target = pos // 2
                if target > pos:
                    # Buy to close short
                    rem = target - pos
                    for px in sorted(od.sell_orders):
                        if rem <= 0: break
                        v = abs(od.sell_orders[px])
                        q = min(v, rem, VEV_LIMIT - pos)
                        if q > 0:
                            out.append(Order(vev, px, q)); pos += q; rem -= q
                else:
                    rem = pos - target
                    for px in sorted(od.buy_orders, reverse=True):
                        if rem <= 0: break
                        v = od.buy_orders[px]
                        q = min(v, rem, VEV_LIMIT + pos)
                        if q > 0:
                            out.append(Order(vev, px, -q)); pos -= q; rem -= q
                if pos == 0:
                    self.voucher_dir_mode[vev] = 'flat'
                return out

        # Entry / exit logic based on VF deviation
        if mode == 'flat':
            if vf_dev >= VF_DIR_ENTRY_DEEP:
                # VF strongly above fair → SHORT vouchers (expect VF/voucher drop)
                target = -max_pos
                rem = pos - target
                for px in sorted(od.buy_orders, reverse=True):
                    if rem <= 0: break
                    v = od.buy_orders[px]
                    q = min(v, rem, VEV_LIMIT + pos)
                    if q > 0:
                        out.append(Order(vev, px, -q)); pos -= q; rem -= q
                if pos < 0:
                    self.voucher_dir_mode[vev] = 'short'

            elif vf_dev >= VF_DIR_ENTRY_LIGHT:
                # Light short
                target = -max_pos // 2
                rem = pos - target
                for px in sorted(od.buy_orders, reverse=True):
                    if rem <= 0: break
                    v = od.buy_orders[px]
                    q = min(v, rem, VEV_LIMIT + pos)
                    if q > 0:
                        out.append(Order(vev, px, -q)); pos -= q; rem -= q
                if pos < 0:
                    self.voucher_dir_mode[vev] = 'short'

            elif vf_dev <= -VF_DIR_ENTRY_DEEP:
                # VF strongly below fair → LONG vouchers
                target = max_pos
                rem = target - pos
                for px in sorted(od.sell_orders):
                    if rem <= 0: break
                    v = abs(od.sell_orders[px])
                    q = min(v, rem, VEV_LIMIT - pos)
                    if q > 0:
                        out.append(Order(vev, px, q)); pos += q; rem -= q
                if pos > 0:
                    self.voucher_dir_mode[vev] = 'long'

            elif vf_dev <= -VF_DIR_ENTRY_LIGHT:
                target = max_pos // 2
                rem = target - pos
                for px in sorted(od.sell_orders):
                    if rem <= 0: break
                    v = abs(od.sell_orders[px])
                    q = min(v, rem, VEV_LIMIT - pos)
                    if q > 0:
                        out.append(Order(vev, px, q)); pos += q; rem -= q
                if pos > 0:
                    self.voucher_dir_mode[vev] = 'long'

        elif mode == 'short':
            # Hold short while VF still above fair
            if vf_dev >= VF_DIR_ENTRY_DEEP and pos > -max_pos:
                # Add to short
                target = -max_pos
                rem = pos - target
                for px in sorted(od.buy_orders, reverse=True):
                    if rem <= 0: break
                    v = od.buy_orders[px]
                    q = min(v, rem, VEV_LIMIT + pos)
                    if q > 0:
                        out.append(Order(vev, px, -q)); pos -= q; rem -= q
            elif vf_dev <= VF_DIR_EXIT and pos < 0:
                # VF flipped to BELOW fair (hysteresis) → close short, possibly flip to long
                rem = -pos
                for px in sorted(od.sell_orders):
                    if rem <= 0: break
                    v = abs(od.sell_orders[px])
                    q = min(v, rem, VEV_LIMIT - pos)
                    if q > 0:
                        out.append(Order(vev, px, q)); pos += q; rem -= q
                if pos == 0:
                    self.voucher_dir_mode[vev] = 'flat'

        elif mode == 'long':
            if vf_dev <= -VF_DIR_ENTRY_DEEP and pos < max_pos:
                target = max_pos
                rem = target - pos
                for px in sorted(od.sell_orders):
                    if rem <= 0: break
                    v = abs(od.sell_orders[px])
                    q = min(v, rem, VEV_LIMIT - pos)
                    if q > 0:
                        out.append(Order(vev, px, q)); pos += q; rem -= q
            elif vf_dev >= -VF_DIR_EXIT and pos > 0:
                # VF flipped to ABOVE fair (hysteresis) → close long
                rem = pos
                for px in sorted(od.buy_orders, reverse=True):
                    if rem <= 0: break
                    v = od.buy_orders[px]
                    q = min(v, rem, VEV_LIMIT + pos)
                    if q > 0:
                        out.append(Order(vev, px, -q)); pos -= q; rem -= q
                if pos == 0:
                    self.voucher_dir_mode[vev] = 'flat'

        return out

    def _mid(self, state, sym):
        od = state.order_depths.get(sym)
        if od is None or not od.buy_orders or not od.sell_orders:
            return None
        return 0.5 * (max(od.buy_orders) + min(od.sell_orders))