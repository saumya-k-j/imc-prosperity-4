import math
import json
from datamodel import OrderDepth, TradingState, Order
from typing import List, Dict

# ═══════════════════════════════════════════════════════════════════════════════
# ROUND 4 v36 — "FULL COUNTERPARTY ALPHA"
#
# Built on v35 (519183.py), integrating ALL insights from 3-layer analysis:
#
#  1. Mark 67 FOLLOW signal: buy VF aggressively when Mark 67 buys
#     (t=+10.2, +2.0 ticks impact@100, 100% buy rate, buys into pullbacks)
#     - Also: momentum anticipation — tilt long when mom_5 in [-1.25, +0.75]
#       and VF slightly below fair (composite score from feature importances)
#
#  2. Mark 49 FADE signal: buy VF when Mark 49 sells
#     (t=-8.0, price rises +1.9 after they sell, 90% buy rate → Mark 67)
#     BUG FIX: v35 had this INVERTED (subtracted from signal instead of adding)
#
#  3. Mark 38 FRONT-RUN on HG: posts at exactly ±8 from mid (mean=7.9, var≈0)
#     - Post sell at mid+7 to get filled before Mark 38's mid+8 bid
#     - Post buy at mid-7 to get filled before Mark 38's mid-8 ask
#     - Use Mark 38 activity as EXIT signal (they're always late)
#
#  4. Mark 01/22 voucher interposition: Mark 01 buys from Mark 22 on
#     VEV_5300-6500 exclusively. Post between them to capture spread.
#     On 6000/6500 these expire worthless → pure premium selling.
#
#  5. VF directional from counterparty: take aggressive positions, not just
#     1-tick quote shifts. When Mark 67 buys + Mark 49 sells simultaneously
#     = highest conviction signal (two independent proofs, same direction).
#
#  6. Activity-window awareness: all bots are more active during high-vol
#     periods (synchronized dark columns in heatmap). Be more aggressive
#     during high-activity windows.
#
# ═══════════════════════════════════════════════════════════════════════════════

# ── Position Limits ──────────────────────────────────────────────────────────
HYDROGEL_LIMIT = 200
VEX_LIMIT = 200
VEV_LIMIT = 300

# ── HG Market Making (wall-mid strategy — proven $777K play) ────────────────
HG_FAIR_ALPHA = 0.01
HG_MM_SIZE = 8
HG_MM_MAX_POS = 40

# ── HG Mark 38 Front-Running ────────────────────────────────────────────────
# Mark 38 buys at exactly mid+8, sells at mid-8 (σ≈0, n=1022)
# Front-run by posting at ±7, capturing the spread before Mark 38
HG_M38_TRIGGER = 8       # Mark 38's fixed deviation from mid
HG_M38_FRONTRUN = 7      # Our quote: 1 tick inside Mark 38
HG_M38_SIZE = 10          # Size per front-run order
HG_M38_EXIT_WINDOW = 20   # Ticks to watch for Mark 38 as exit signal

# ── VF Market Making ────────────────────────────────────────────────────────
VF_FAIR_ANCHOR = 5250.0
VF_FAIR_ALPHA = 0.02
VF_EDGE = 1
VF_SOFT = 80
VF_HARD = 160
VF_SIZE = 20

# ── VF Taker Bot (Mark 67 hidden fill price) ────────────────────────────────
# Mark 67 fills at exactly best_bid+1 in 29/36 events (80.6%), zero variance
# when buying from SUBMISSION. Same as Macarons int(externalBid+0.5) pattern.
# Always post a dedicated ask at best_bid+1 to passively collect this edge.
VF_TAKER_ASK_OFFSET = 1    # ask = best_bid + this
VF_TAKER_SIZE = 10         # units per tick (Mark 67 buys ~8-13 per fill)
VF_TAKER_MAX_SHORT = -60   # don't short more than this from taker fills alone

# ── VF Counterparty Directional ─────────────────────────────────────────────
# Mark 67: t=+10.2, impact=+2.0@100 ticks, buy%=100%, 5.5 trades/day
# Mark 49: t=-8.0, impact=+1.9@100 (price RISES after they sell), buy%=10%
CP_TRADE_WINDOW = 50       # Look back N recent trades for signals
CP_SIGNAL_THRESHOLD = 2    # Min qty to trigger signal (lowered from 3)

# Directional VF position sizing when counterparty signals fire
CP_VF_DIR_SIZE = 30         # Aggressive entry size on strong signal
CP_VF_DIR_SIZE_LIGHT = 15   # Lighter entry on single signal
CP_VF_DIR_MAX_POS = 120     # Max position from counterparty signals alone
CP_VF_DECAY_TICKS = 100     # Signal decays after this many ticks (Mark 67 impact window)

# Momentum anticipation (from Layer 3 feature importances)
# Composite score: 0.625*(-mom_5) + 0.165*(-dev_from_fair) + 0.158*(-mom_20)
# Mark 67 buys when mom_5 is between -1.25 and +0.75 (quiet/slightly negative)
MOM_WINDOW_5 = 5
MOM_WINDOW_20 = 20
MOM_ANTICIPATION_SIZE = 10  # Small anticipatory position

# ── VF Volatility ────────────────────────────────────────────────────────────
VF_SIGMA_ANNUAL = 0.41

# ── Voucher Directional (from Round 3, proven) ──────────────────────────────
# ── Voucher Directional — VRP-weighted by MC edge ───────────────────────────
# MC edge per unit: VEV_5200=+72, VEV_5300=+58, VEV_5100=+53, VEV_5000=+48
# VEV_4500=+41, VEV_4000=+38, VEV_5400=+20, VEV_5500=+7
# All strikes → max -300. VEV_5500 raised from 200 (VRP still positive).
VEV_STRIKES = {
    "VEV_5000": 5000, "VEV_5100": 5100, "VEV_5200": 5200,
    "VEV_5300": 5300, "VEV_5400": 5400, "VEV_5500": 5500,
}
VEV_DIRECTIONAL_MAX = {
    "VEV_5000": 300, "VEV_5100": 300, "VEV_5200": 300,
    "VEV_5300": 300, "VEV_5400": 300, "VEV_5500": 300,  # raised from 200
}

# Per-strike VRP entry thresholds — highest edge strikes fire earliest
# VEV_5200/5300 fire at vf_dev >= 8 (vs 12 default) — VRP edge +72/+58
# VEV_5000/5100 fire at vf_dev >= 10 — VRP edge +48/+53
# Others fire at standard 12
VRP_ENTRY_LIGHT = {
    "VEV_5100": 8,  "VEV_5200": 8,  "VEV_5300": 8,
    "VEV_5000": 10, "VEV_4500": 10, "VEV_4000": 10,
}
VRP_ENTRY_DEEP = {
    "VEV_5100": 10, "VEV_5200": 10, "VEV_5300": 10,
    "VEV_5000": 12, "VEV_4500": 12, "VEV_4000": 12,
}
# High-edge strikes: hold position until much deeper VF drop before exiting
# VEV_5100/5200/5300 have +50-72 edge — don't exit on a 10-tick dip
VRP_EXIT = {
    "VEV_5100": -20, "VEV_5200": -20, "VEV_5300": -20,
}  # others use VF_DIR_EXIT = -10
VF_DIR_ENTRY_LIGHT = 12
VF_DIR_ENTRY_DEEP = 14
VF_DIR_EXIT = -10

# ── IV Market Making ────────────────────────────────────────────────────────
IV_WINDOW = 100
IV_MM_EDGE = 1
IV_MM_SIZE = 15
IV_MM_MAX_POS = 80

# ── Deep ITM ─────────────────────────────────────────────────────────────────
DEEP_ITM = {"VEV_4000": 4000, "VEV_4500": 4500}
DEEP_ITM_MM_HALF_SPREAD = 8
DEEP_ITM_MM_SIZE = 20
DEEP_ITM_MAX_POS = 300

# ── Deep OTM (Mark 01 → Mark 22 pipeline, expire worthless) ─────────────────
DEEP_OTM = {"VEV_6000": 6000, "VEV_6500": 6500}
DEEP_OTM_MAX_POS = 300

# ── Voucher Interposition (Mark 01 lifts Mark 22's asks on VEV_5300-5500) ───
# Post between Mark 22's ask and fair value; Mark 01 will lift us
INTERPOSE_STRIKES = {"VEV_5300": 5300, "VEV_5400": 5400, "VEV_5500": 5500}
INTERPOSE_SIZE = 20
INTERPOSE_MAX_POS = 100

# ── Time / Options ──────────────────────────────────────────────────────────
TTE_DAYS = 4
TICKS_PER_DAY = 10000

# ──── OPTION 3: Stop-loss + VF size-up ──────────────────────────────────────
# Backtest results (3-day historical):
#   - No stop:           +42k total (day1: -25k, day2: -39k, day3: +106k)
#   - Stop @ +10 from open: +75k total (day1: -15k, day2: -15k, day3: +106k)
#   - +200 VF short on top: +84k total (day1: -17k, day2: -17k, day3: +118k)
# Key insight: real-day execution adds slippage + position-build delay,
# so realistic targets are 55-75k on day3-like, capped -15-25k on day2-like.
STOP_LOSS_VF_THRESHOLD = 10  # If VF rises >= +10 from session-open, kill all directional shorts
VF_DIR_SHORT_SIZE = 200      # Max VF short to add when vf_dev triggers voucher shorts
VF_DIR_SHORT_TRIGGER = 14    # Same threshold as VF_DIR_ENTRY_DEEP — short VF when vouchers go short

# ══════════════════════════════════════════════════════════════════════════════
# Black-Scholes (corrected norm_cdf from v35)
# ══════════════════════════════════════════════════════════════════════════════

def norm_cdf(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))

def norm_pdf(x):
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)

def bs_call(S, K, T, sig):
    if T <= 0 or sig <= 0: return max(S - K, 0.0)
    try:
        d1 = (math.log(S / K) + 0.5 * sig * sig * T) / (sig * math.sqrt(T))
        d2 = d1 - sig * math.sqrt(T)
        return S * norm_cdf(d1) - K * norm_cdf(d2)
    except:
        return max(S - K, 0.0)

def bs_vega(S, K, T, sig):
    if T <= 0 or sig <= 0 or S <= 0: return 0.0
    try:
        d1 = (math.log(S / K) + 0.5 * sig * sig * T) / (sig * math.sqrt(T))
        return S * math.sqrt(T) * norm_pdf(d1)
    except:
        return 0.0

def newton_iv(mp, S, K, T, guess=0.3):
    if T <= 0 or mp <= 0: return guess
    if mp <= max(S - K, 0) + 0.01: return 0.01
    sig = max(0.01, min(guess, 5.0))
    for _ in range(20):
        p = bs_call(S, K, T, sig)
        v = bs_vega(S, K, T, sig)
        if v < 0.001: break
        sig -= (p - mp) / v
        sig = max(0.01, min(sig, 5.0))
        if abs(p - mp) < 0.01: break
    return sig

# ══════════════════════════════════════════════════════════════════════════════
# Micro-price (imbalance-weighted mid)
# ══════════════════════════════════════════════════════════════════════════════

def micro_price(od):
    if not od.buy_orders or not od.sell_orders:
        return None
    bb = max(od.buy_orders.keys())
    ba = min(od.sell_orders.keys())
    qb = od.buy_orders[bb]
    qa = abs(od.sell_orders[ba])
    if qb + qa == 0:
        return 0.5 * (bb + ba)
    I = qb / (qb + qa)
    return I * ba + (1 - I) * bb


# ══════════════════════════════════════════════════════════════════════════════
# TRADER CLASS
# ══════════════════════════════════════════════════════════════════════════════

class Trader:
    def __init__(self):
        self.tick = 0
        self.hg_ema = None
        self.vf_fair_ema = VF_FAIR_ANCHOR
        self.voucher_dir_mode = {}
        self.deep_itm_mode = {}
        self.iv_history = {}
        self.last_iv = {}
        self.day = 0

        # Counterparty signal state
        self.cp_vf_signal = 0          # +N = bullish (follow 67 / fade 49)
        self.cp_vf_signal_tick = -999  # When signal last fired
        self.cp_voucher_signal = {}    # per-voucher signal from Mark 01/22
        self.cp_voucher_signal_tick = {}  # When each voucher signal last fired
        self.cp_m38_last_buy_tick = -999   # When Mark 38 last bought HG
        self.cp_m38_last_sell_tick = -999  # When Mark 38 last sold HG
        self.cp_activity_window = []   # Recent trade counts for activity detection
        self.cp_m14_demand = {}        # {sym: ts} when M14 last bought this voucher

        # VF momentum tracking (ring buffer of recent mids)
        self.vf_mid_history = []       # list of recent VF mids
        self.vf_mid_max_len = 25       # keep 25 ticks of history

        # Counterparty directional position tracking
        self.cp_vf_dir_pos_target = 0  # Target position from CP signals

        # OPTION 3 state — session-open tracking + stop-loss kill flag
        self.session_open_vf = None    # VF mid at session open (per day)
        self.last_ts = -1              # Detect day rollover
        self.kill_switch = False       # Once tripped, stay flat for the day

    def run(self, state: TradingState):
        self.tick += 1
        result: Dict[str, List[Order]] = {}

        # ── Restore persisted state ──────────────────────────────────────
        td = state.traderData
        if td:
            try:
                s = json.loads(td)
                self.iv_history = s.get("ivh", {})
                self.last_iv = s.get("liv", {})
                self.day = s.get("d", 0)
                self.vf_mid_history = s.get("vmh", [])
                self.cp_vf_signal = s.get("cvs", 0)
                self.cp_vf_signal_tick = s.get("cvst", -999)
                self.cp_m38_last_buy_tick = s.get("m38b", -999)
                self.cp_m38_last_sell_tick = s.get("m38s", -999)
                self.cp_vf_dir_pos_target = s.get("cvdp", 0)
                self.cp_voucher_signal_tick = s.get("cvvt", {})
                self.cp_activity_window = s.get("caw", [])
                self.cp_m14_demand = s.get("m14d", {})
                # OPTION 3 state
                self.session_open_vf = s.get("sov", None)
                self.last_ts = s.get("lts", -1)
                self.kill_switch = s.get("ks", False)
            except:
                pass

        # ── Compute mids ─────────────────────────────────────────────────
        hg_mid = self._mid(state, "HYDROGEL_PACK")
        # Use microprice instead of arithmetic mid for VF
        # 67.4% directional accuracy from order book imbalance
        vf_od = state.order_depths.get("VELVETFRUIT_EXTRACT")
        vf_mid = micro_price(vf_od) if vf_od else None

        if self.hg_ema is None and hg_mid is not None:
            self.hg_ema = hg_mid
        if hg_mid is not None and self.hg_ema is not None:
            self.hg_ema = (1 - HG_FAIR_ALPHA) * self.hg_ema + HG_FAIR_ALPHA * hg_mid

        if vf_mid is not None:
            self.vf_fair_ema = (1 - VF_FAIR_ALPHA) * self.vf_fair_ema + VF_FAIR_ALPHA * vf_mid
            # Track VF mid history for momentum calculation
            self.vf_mid_history.append(vf_mid)
            if len(self.vf_mid_history) > self.vf_mid_max_len:
                self.vf_mid_history = self.vf_mid_history[-self.vf_mid_max_len:]

        vf_fair = 0.5 * VF_FAIR_ANCHOR + 0.5 * self.vf_fair_ema

        ts = getattr(state, 'timestamp', self.tick * 100) or self.tick * 100
        # OPTION 3: Use raw timestamp for day-rollover detection (handles ts=0).
        raw_ts = getattr(state, 'timestamp', None)
        if raw_ts is None:
            raw_ts = self.tick * 100
        T = max((TTE_DAYS * TICKS_PER_DAY - (self.day * TICKS_PER_DAY + ts)) / (TICKS_PER_DAY * 365.0), 0.0001)

        # ──── OPTION 3: Session open detection + Kill switch ─────────────
        # Detect day rollover: timestamp jumped backwards (real day boundary).
        # We do NOT use (raw_ts < 1000) alone — a fresh trader with last_ts=-1
        # would always trigger that on the first call, but subsequent low ts values
        # within the same day must not retrigger.
        if vf_mid is not None:
            # First-ever call (last_ts is sentinel -1) OR genuine backwards jump
            day_rolled = (self.last_ts == -1) or (raw_ts < self.last_ts)
            if day_rolled or self.session_open_vf is None:
                self.session_open_vf = vf_mid
                self.kill_switch = False  # Re-arm at start of each day
            self.last_ts = raw_ts

            # Check kill condition: VF rallied >= STOP_LOSS_VF_THRESHOLD from open
            if (not self.kill_switch
                and self.session_open_vf is not None
                and vf_mid - self.session_open_vf >= STOP_LOSS_VF_THRESHOLD):
                self.kill_switch = True

        # ── Update ALL counterparty signals ──────────────────────────────
        self._update_counterparty_signals(state, ts)

        # ──── If kill switch active: force-flatten directional shorts ────
        # Buy back vouchers and VF that are short. Skip everything else for
        # these products. HG is unaffected — it's not part of the directional bet.
        kill_orders = {}
        if self.kill_switch and vf_mid is not None:
            # Flatten voucher shorts on VEV_STRIKES (the directional voucher legs)
            for vev in VEV_STRIKES:
                if vev not in state.order_depths: continue
                pos = state.position.get(vev, 0)
                if pos < 0:
                    od = state.order_depths[vev]
                    if not od.sell_orders: continue
                    flat_orders = []
                    rem = -pos
                    for px in sorted(od.sell_orders.keys()):
                        if rem <= 0: break
                        avail = abs(od.sell_orders[px])
                        q = min(avail, rem)
                        flat_orders.append(Order(vev, px, q))
                        rem -= q
                    if flat_orders:
                        kill_orders[vev] = flat_orders
            # Also flatten deep ITM (VEV_4000, 4500) shorts
            for vev in DEEP_ITM:
                if vev not in state.order_depths: continue
                pos = state.position.get(vev, 0)
                if pos < 0:
                    od = state.order_depths[vev]
                    if not od.sell_orders: continue
                    flat_orders = []
                    rem = -pos
                    for px in sorted(od.sell_orders.keys()):
                        if rem <= 0: break
                        avail = abs(od.sell_orders[px])
                        q = min(avail, rem)
                        flat_orders.append(Order(vev, px, q))
                        rem -= q
                    if flat_orders:
                        kill_orders[vev] = flat_orders
            # Flatten VF short (only the directional portion — buy back to 0 if pos < 0)
            vf_pos = state.position.get("VELVETFRUIT_EXTRACT", 0)
            if vf_pos < 0 and vf_od and vf_od.sell_orders:
                flat_orders = []
                rem = -vf_pos
                for px in sorted(vf_od.sell_orders.keys()):
                    if rem <= 0: break
                    avail = abs(vf_od.sell_orders[px])
                    q = min(avail, rem)
                    flat_orders.append(Order("VELVETFRUIT_EXTRACT", px, q))
                    rem -= q
                if flat_orders:
                    kill_orders["VELVETFRUIT_EXTRACT"] = flat_orders

        # ── HG: Wall-mid MM + Mark 38 front-running (always runs) ────────
        if "HYDROGEL_PACK" in state.order_depths and self.hg_ema is not None:
            result["HYDROGEL_PACK"] = self._hg_combined(state, hg_mid, ts)

        # ── VF: Market making + counterparty directional ─────────────────
        # When kill_switch is on, skip MM/directional for VF and use kill_orders instead
        if "VELVETFRUIT_EXTRACT" in state.order_depths and vf_mid is not None:
            if self.kill_switch:
                if "VELVETFRUIT_EXTRACT" in kill_orders:
                    result["VELVETFRUIT_EXTRACT"] = kill_orders["VELVETFRUIT_EXTRACT"]
            else:
                vf_orders = self._vf_combined(state, vf_fair, vf_mid, ts)
                # OPTION 3: When vf_dev triggers voucher shorts, also short VF directly
                vf_dev = vf_mid - vf_fair
                vf_pos = state.position.get("VELVETFRUIT_EXTRACT", 0)
                if vf_dev >= VF_DIR_SHORT_TRIGGER and vf_pos > -VF_DIR_SHORT_SIZE:
                    if vf_od.buy_orders:
                        for px in sorted(vf_od.buy_orders.keys(), reverse=True):
                            if vf_pos <= -VF_DIR_SHORT_SIZE: break
                            avail = vf_od.buy_orders[px]
                            q = min(avail, VF_DIR_SHORT_SIZE + vf_pos, VEX_LIMIT + vf_pos)
                            if q > 0:
                                vf_orders.append(Order("VELVETFRUIT_EXTRACT", px, -q))
                                vf_pos -= q
                result["VELVETFRUIT_EXTRACT"] = vf_orders

        # ── Vouchers ─────────────────────────────────────────────────────
        if vf_mid is not None and self.tick > 10:
            vf_dev = vf_mid - vf_fair

            for vev, K in VEV_STRIKES.items():
                if vev not in state.order_depths: continue
                if self.kill_switch:
                    # Use kill orders if present, else skip
                    if vev in kill_orders:
                        result[vev] = kill_orders[vev]
                    continue
                od = state.order_depths[vev]
                pos = state.position.get(vev, 0)
                ords = self._voucher_combined(vev, K, vf_mid, vf_dev, od, pos, T)
                if ords: result[vev] = ords

            for vev, K in DEEP_ITM.items():
                if vev not in state.order_depths: continue
                if self.kill_switch:
                    if vev in kill_orders:
                        result[vev] = kill_orders[vev]
                    continue
                od = state.order_depths[vev]
                pos = state.position.get(vev, 0)
                ords = self._deep_itm_logic(vev, K, vf_mid, vf_dev, od, pos, T)
                if ords: result[vev] = ords

            # SURGICAL FIX 4: Deep OTM (VEV_6000, VEV_6500) disabled.
            # Verified: their mid is constant at 0.5 across 30k historical ticks.
            # Run 527802 produced exactly 0 PnL on both. Removing reduces variance
            # surface area and orders-per-tick budget.
            # for vev, K in DEEP_OTM.items():
            #     if vev not in state.order_depths: continue
            #     od = state.order_depths[vev]
            #     pos = state.position.get(vev, 0)
            #     ords = self._deep_otm_logic(vev, K, vf_mid, od, pos)
            #     if ords: result[vev] = ords

        # ── Persist state ────────────────────────────────────────────────
        trimmed_iv = {v: h[-(IV_WINDOW + 10):] for v, h in self.iv_history.items()}
        save = {
            "ivh": trimmed_iv,
            "liv": self.last_iv,
            "d": self.day,
            "vmh": self.vf_mid_history[-self.vf_mid_max_len:],
            "cvs": self.cp_vf_signal,
            "cvst": self.cp_vf_signal_tick,
            "m38b": self.cp_m38_last_buy_tick,
            "m38s": self.cp_m38_last_sell_tick,
            "cvdp": self.cp_vf_dir_pos_target,
            "cvvt": self.cp_voucher_signal_tick,
            "caw": self.cp_activity_window[-50:],
            "m14d": self.cp_m14_demand,
            # OPTION 3
            "sov": self.session_open_vf,
            "lts": self.last_ts,
            "ks": self.kill_switch,
        }
        return result, 0, json.dumps(save)

    # ══════════════════════════════════════════════════════════════════════
    # COUNTERPARTY SIGNAL ENGINE
    # ══════════════════════════════════════════════════════════════════════

    def _update_counterparty_signals(self, state, ts):
        """
        Scan recent market trades for counterparty signals.

        VF signals (directional):
          Mark 67 buying → BULLISH (t=+10.2, price rises +2.0 after)
          Mark 49 selling → BULLISH (t=-8.0, price rises +1.9 after; FADE them)
          Mark 22 selling VF → mild BULLISH confirming (t=-4.0, p=0.000)
          Combined = highest conviction

        HG signals (timing):
          Mark 38 buying → TOP signal (they chase at +8, price reverts)
          Mark 38 selling → BOTTOM signal (they sell at -8, price reverts)

        Voucher signals (interposition with persistence):
          Mark 01 buying + Mark 22 selling → bilateral flow, post between
          Signal persists for VOUCHER_SIGNAL_DECAY ts units after last activity

        Activity tracking:
          Count trades per tick to detect high-activity windows
        """
        VOUCHER_SIGNAL_DECAY = 20000  # 200 ticks * 100 ts units per tick

        market_trades = getattr(state, 'market_trades', {}) or {}
        new_vf_signal = 0
        new_voucher_signal = {}
        tick_trade_count = 0

        for sym, trades in market_trades.items():
            if not trades:
                continue

            tick_trade_count += len(trades)

            for tr in trades[-CP_TRADE_WINDOW:]:
                buyer = getattr(tr, 'buyer', None)
                seller = getattr(tr, 'seller', None)
                qty = getattr(tr, 'quantity', 0)

                # ── VF counterparty signals ──────────────────────────
                if sym == "VELVETFRUIT_EXTRACT":
                    # Mark 67 buys → BULLISH (follow the informed trader)
                    if buyer == 'Mark 67' and qty >= CP_SIGNAL_THRESHOLD:
                        new_vf_signal += 2

                    # Mark 49 sells → BULLISH (fade the dumb money)
                    if seller == 'Mark 49' and qty >= CP_SIGNAL_THRESHOLD:
                        new_vf_signal += 1

                    # Mark 67 buys FROM Mark 49 → MAXIMUM conviction
                    if buyer == 'Mark 67' and seller == 'Mark 49':
                        new_vf_signal += 1  # Extra on top of the two above

                    # Mark 22 sells VF → mild confirming bullish (t=-4.0, p=0.000)
                    if seller == 'Mark 22' and qty >= CP_SIGNAL_THRESHOLD:
                        new_vf_signal += 1

                # ── HG counterparty signals (Mark 38 timing) ─────────
                if sym == "HYDROGEL_PACK":
                    if buyer == 'Mark 38':
                        self.cp_m38_last_buy_tick = ts
                    if seller == 'Mark 38':
                        self.cp_m38_last_sell_tick = ts

                # ── Voucher counterparty signals (persistent) ─────────
                all_voucher = {**VEV_STRIKES, **DEEP_OTM, **INTERPOSE_STRIKES}
                if sym in all_voucher:
                    signal = new_voucher_signal.get(sym, 0)
                    if buyer == 'Mark 01' and qty >= CP_SIGNAL_THRESHOLD:
                        signal += 1
                        self.cp_voucher_signal_tick[sym] = ts
                    if seller == 'Mark 22' and qty >= CP_SIGNAL_THRESHOLD:
                        signal += 1
                        self.cp_voucher_signal_tick[sym] = ts
                    # Mark 14 demand signal: consistent buyer all day
                    # When M14 buys mid-day, confirmed demand — sell more aggressively
                    if buyer == 'Mark 14' and qty >= CP_SIGNAL_THRESHOLD:
                        self.cp_m14_demand[sym] = ts
                    if signal > 0:
                        new_voucher_signal[sym] = signal

        # Activity tracking: record trade count for this tick
        self.cp_activity_window.append(tick_trade_count)
        if len(self.cp_activity_window) > 50:
            self.cp_activity_window = self.cp_activity_window[-50:]

        # Update VF signal with decay
        if new_vf_signal != 0:
            self.cp_vf_signal = max(-4, min(4, new_vf_signal))
            self.cp_vf_signal_tick = ts
        else:
            age = ts - self.cp_vf_signal_tick
            if age > CP_VF_DECAY_TICKS * 100:
                self.cp_vf_signal = 0
                self.cp_vf_dir_pos_target = 0

        # Voucher signals: merge fresh detections with persisted window
        merged_voucher = {}
        all_syms = set(list(new_voucher_signal.keys()) + list(self.cp_voucher_signal_tick.keys()))
        for sym in all_syms:
            last_tick = self.cp_voucher_signal_tick.get(sym, -999)
            age = ts - last_tick
            if age <= VOUCHER_SIGNAL_DECAY:
                merged_voucher[sym] = new_voucher_signal.get(sym, 1)
            elif sym in new_voucher_signal:
                merged_voucher[sym] = new_voucher_signal[sym]
        self.cp_voucher_signal = merged_voucher

    # ══════════════════════════════════════════════════════════════════════
    # VF MOMENTUM CALCULATOR
    # ══════════════════════════════════════════════════════════════════════

    def _vf_momentum(self, lookback):
        """Compute VF price momentum over last `lookback` ticks."""
        h = self.vf_mid_history
        if len(h) < lookback + 1:
            return 0.0
        return h[-1] - h[-1 - lookback]

    def _mark67_anticipation_score(self, vf_dev):
        """
        Composite score predicting Mark 67's next buy.
        From Layer 3 feature importances:
          mom_5: 0.625, dev_from_fair: 0.165, mom_20: 0.158
        Mark 67 buys when mom_5 ∈ [-1.25, +0.75] (quiet/slightly negative)
        """
        mom5 = self._vf_momentum(MOM_WINDOW_5)
        mom20 = self._vf_momentum(MOM_WINDOW_20)

        # Higher score = more likely Mark 67 buys soon
        score = 0.625 * (-mom5) + 0.165 * (-vf_dev) + 0.158 * (-mom20)

        # Mark 67's sweet spot: mom_5 between -1.25 and +0.75
        in_zone = -1.25 <= mom5 <= 0.75
        return score, in_zone

    def _activity_multiplier(self):
        """
        Detect high-activity windows from synchronized bot behavior (Plot 3).
        Returns 1.0 (normal) to 1.5 (high activity) based on recent trade density.
        High-activity windows = when Mark 67 fires most + HG mean reversion peaks.
        """
        w = self.cp_activity_window
        if len(w) < 5:
            return 1.0
        recent = sum(w[-5:]) / 5.0
        overall = sum(w) / len(w)
        if overall == 0:
            return 1.0
        ratio = recent / max(overall, 1)
        # Scale: ratio >= 2x average → 1.5x aggression, below average → 0.8x
        if ratio >= 2.0:
            return 1.5
        elif ratio >= 1.5:
            return 1.25
        elif ratio <= 0.5:
            return 0.8
        return 1.0



    def _hg_combined(self, state, hg_mid, ts):
        """
        Two-layer HG strategy:
        Layer 1: Wall-mid market making (proven, unchanged from v35)
        Layer 2: Mark 38 front-running at ±7 (new)
        Layer 3: Mark 38 exit signal (new)
        """
        out = []
        od = state.order_depths["HYDROGEL_PACK"]
        pos = state.position.get("HYDROGEL_PACK", 0)
        if not od.buy_orders or not od.sell_orders:
            return out

        bid_wall = min(od.buy_orders.keys())
        ask_wall = max(od.sell_orders.keys())
        wall_mid = (bid_wall + ask_wall) / 2.0

        # ── Layer 1: Wall-mid MM (unchanged, proven $777K) ───────────
        cpos = pos

        # Buy below wall_mid
        for ask_price in sorted(od.sell_orders.keys()):
            if ask_price <= wall_mid - 1:
                vol = abs(od.sell_orders[ask_price])
                q = min(vol, HYDROGEL_LIMIT - cpos)
                if q > 0:
                    out.append(Order("HYDROGEL_PACK", ask_price, q))
                    cpos += q
            elif ask_price <= wall_mid and pos < 0:
                vol = min(abs(od.sell_orders[ask_price]), -pos)
                q = min(vol, HYDROGEL_LIMIT - cpos)
                if q > 0:
                    out.append(Order("HYDROGEL_PACK", ask_price, q))
                    cpos += q

        bid_price = int(bid_wall + 1)
        for bp in sorted(od.buy_orders.keys(), reverse=True):
            overbid = bp + 1
            if overbid < wall_mid:
                bid_price = max(bid_price, overbid)
                break
            elif bp < wall_mid:
                bid_price = max(bid_price, bp)
                break
        if cpos < HYDROGEL_LIMIT:
            q = min(HG_MM_SIZE, HYDROGEL_LIMIT - cpos)
            if q > 0:
                out.append(Order("HYDROGEL_PACK", bid_price, q))

        # Sell above wall_mid
        cpos = pos
        for bp in sorted(od.buy_orders.keys(), reverse=True):
            if bp >= wall_mid + 1:
                vol = od.buy_orders[bp]
                q = min(vol, HYDROGEL_LIMIT + cpos)
                if q > 0:
                    out.append(Order("HYDROGEL_PACK", bp, -q))
                    cpos -= q
            elif bp >= wall_mid and pos > 0:
                vol = min(od.buy_orders[bp], pos)
                q = min(vol, HYDROGEL_LIMIT + cpos)
                if q > 0:
                    out.append(Order("HYDROGEL_PACK", bp, -q))
                    cpos -= q

        ask_price_post = int(ask_wall - 1)
        for sp in sorted(od.sell_orders.keys()):
            undercut = sp - 1
            if undercut > wall_mid:
                ask_price_post = min(ask_price_post, undercut)
                break
            elif sp > wall_mid:
                ask_price_post = min(ask_price_post, sp)
                break
        if cpos > -HYDROGEL_LIMIT:
            q = min(HG_MM_SIZE, HYDROGEL_LIMIT + cpos)
            if q > 0:
                out.append(Order("HYDROGEL_PACK", ask_price_post, -q))

        # ── Layer 2: Mark 38 Front-Running ───────────────────────────
        # Mark 38 buys at mid+8 (mean 7.87, σ=0.7, n=515). We post at mid+7 to fill first.
        # Mark 38 sells at mid-8. We post at mid-7 to buy first.
        # SURGICAL FIX 2: Verified vs historical data — M38 forward HG impact is ~0
        # (mean -0.06 to -1.12 over horizons up to 5k ticks vs σ=4-13). The "exit signal"
        # was closing profitable positions on noise. Removed. Suppression also removed —
        # M38 trades 340 ticks/day, suppression silenced our +7 quote 60-70% of the time.
        if hg_mid is not None:
            hg_mid_int = int(round(hg_mid))
            act = self._activity_multiplier()
            m38_size = max(1, int(HG_M38_SIZE * act))

            # Always post sell at mid+7 (front-run M38's mid+8 buy)
            sell_frontrun = hg_mid_int + HG_M38_FRONTRUN
            if pos > -HYDROGEL_LIMIT:
                q = min(m38_size, HYDROGEL_LIMIT + pos)
                if q > 0:
                    out.append(Order("HYDROGEL_PACK", sell_frontrun, -q))

            # Always post buy at mid-7 (front-run M38's mid-8 sell)
            buy_frontrun = hg_mid_int - HG_M38_FRONTRUN
            if pos < HYDROGEL_LIMIT:
                q = min(m38_size, HYDROGEL_LIMIT - pos)
                if q > 0:
                    out.append(Order("HYDROGEL_PACK", buy_frontrun, q))

        return out

    # ══════════════════════════════════════════════════════════════════════
    # VF: MARKET MAKING + COUNTERPARTY DIRECTIONAL
    # ══════════════════════════════════════════════════════════════════════

    def _vf_combined(self, state, fair, mid, ts):
        """
        Three-layer VF strategy:
        Layer 1: Skew market making (proven from v35)
        Layer 2: Counterparty-driven directional (Mark 67 follow + Mark 49 fade)
        Layer 3: Momentum anticipation (predict Mark 67's next buy)
        """
        od = state.order_depths["VELVETFRUIT_EXTRACT"]
        pos = state.position.get("VELVETFRUIT_EXTRACT", 0)
        out = []
        if not od.buy_orders or not od.sell_orders:
            return out

        best_bid = max(od.buy_orders)
        best_ask = min(od.sell_orders)
        vf_dev = mid - fair

        # ── Layer 0: Taker Bot Capture (Mark 67 = ask lifter) ─────
        # SURGICAL FIX 3: Mark 67 fills at exactly best_ask (164/165 trades, mean px-ask=-0.02).
        # v36 posted at best_bid+1, which only filled when our level became the best ask
        # (i.e. inside the existing spread). Posting at best_ask captures M67 lifts at
        # full ask price — more edge per fill. Only post if it's strictly above bb (else
        # we'd be matching our own bid).
        taker_ask = best_ask
        if taker_ask > best_bid and pos > VF_TAKER_MAX_SHORT:
            q = min(VF_TAKER_SIZE, VEX_LIMIT + pos)
            if q > 0:
                out.append(Order("VELVETFRUIT_EXTRACT", taker_ask, -q))

        # ── Layer 2: Counterparty Directional (passive entry) ────────
        signal = self.cp_vf_signal
        signal_age = ts - self.cp_vf_signal_tick
        signal_active = signal != 0 and signal_age <= CP_VF_DECAY_TICKS * 100

        if signal_active:
            if signal >= 3:
                target = CP_VF_DIR_MAX_POS
            elif signal >= 2:
                target = CP_VF_DIR_SIZE
            elif signal >= 1:
                target = CP_VF_DIR_SIZE_LIGHT
            else:
                target = 0

            # PASSIVE ENTRY: post bid at best_bid+1 (same level taker bot fills at)
            # This costs 0 spread vs entry (vs paying best_ask = 3 ticks above mid).
            # We accumulate longs at the SAME price Mark 67 pays — not above it.
            if target > 0 and pos < target:
                dir_bid = best_bid + 1
                if dir_bid < best_ask:  # sanity check — don't cross the book
                    q = min(target - pos, CP_VF_DIR_SIZE, VEX_LIMIT - pos)
                    if q > 0:
                        out.append(Order("VELVETFRUIT_EXTRACT", dir_bid, q))
                self.cp_vf_dir_pos_target = target

            # Suppress taker ask when strong signal active so we stop creating shorts
            # that immediately fight the directional long we're building
            if signal >= 2:
                # Remove taker ask from out (it was added as first order above)
                out = [o for o in out if not (o.quantity < 0 and o.price == best_ask)]

            # Reset target once reached
            if pos >= self.cp_vf_dir_pos_target and self.cp_vf_dir_pos_target > 0:
                self.cp_vf_dir_pos_target = 0

        # ── Layer 3: Momentum Anticipation ───────────────────────────
        # Predict Mark 67's next buy using composite score
        if len(self.vf_mid_history) >= MOM_WINDOW_20 + 1:
            score, in_zone = self._mark67_anticipation_score(vf_dev)
            act = self._activity_multiplier()

            # When in Mark 67's sweet spot AND score is positive → tilt long
            if in_zone and score > 0.5 and pos < VEX_LIMIT:
                # Only if we don't already have a strong counterparty position
                if self.cp_vf_dir_pos_target == 0:
                    q = min(int(MOM_ANTICIPATION_SIZE * act), VEX_LIMIT - pos)
                    if q > 0:
                        # Place a limit buy just above best bid
                        buy_px = best_bid + 1
                        if buy_px < best_ask:
                            out.append(Order("VELVETFRUIT_EXTRACT", buy_px, q))

        # ── Layer 1: Skew Market Making ──────────────────────────────
        if best_ask - best_bid < 2 * VF_EDGE + 1:
            return out

        skew = int(pos / max(1, VF_SOFT / 4))

        # Order book imbalance skew (microprice signal: 67.4% accuracy)
        qb = od.buy_orders[best_bid]
        qa = abs(od.sell_orders[best_ask])
        total_q = qb + qa
        imb = (qb - qa) / total_q if total_q > 0 else 0.0
        imbalance_skew = round(imb * 1.5)  # ±1 tick max

        cp_bias = 0
        signal_active = signal != 0 and signal_age <= CP_VF_DECAY_TICKS * 100
        if signal_active:
            cp_bias = min(signal, 2)

        our_bid = best_bid + VF_EDGE - skew + cp_bias + imbalance_skew
        our_ask = best_ask - VF_EDGE - skew + cp_bias + imbalance_skew
        if our_bid >= our_ask:
            return out

        sz = max(1, int(VF_SIZE * (1.0 - abs(pos) / VEX_LIMIT)))

        # Bid side: always post
        if pos < VF_HARD:
            q = min(sz, VEX_LIMIT - pos)
            if q > 0:
                out.append(Order("VELVETFRUIT_EXTRACT", our_bid, q))

        # Ask side: post normal MM ask (taker layer handles bb+1 separately)
        # Suppress only when deeply long AND strong signal — avoid double posting
        ask_suppressed = signal_active and signal >= 2 and pos > CP_VF_DIR_SIZE
        if not ask_suppressed and pos > -VF_HARD:
            q = min(sz, VEX_LIMIT + pos)
            if q > 0:
                out.append(Order("VELVETFRUIT_EXTRACT", our_ask, -q))

        return out

    # ══════════════════════════════════════════════════════════════════════
    # VOUCHER: DIRECTIONAL + IV MM + INTERPOSITION
    # ══════════════════════════════════════════════════════════════════════

    def _voucher_combined(self, vev, K, vf_mid, vf_dev, od, pos, T):
        out = []
        if not od.buy_orders or not od.sell_orders:
            return out

        max_pos = VEV_DIRECTIONAL_MAX.get(vev, 300)
        bb = max(od.buy_orders)
        ba = min(od.sell_orders)
        v_mid = (bb + ba) / 2.0
        spread = ba - bb

        # IV tracking
        if v_mid > 0.5:
            prev = self.last_iv.get(vev, 0.3)
            iv = newton_iv(v_mid, vf_mid, K, T, guess=prev)
            self.last_iv[vev] = iv
            if vev not in self.iv_history:
                self.iv_history[vev] = []
            self.iv_history[vev].append(iv)

        if vev not in self.voucher_dir_mode:
            self.voucher_dir_mode[vev] = 'flat'
        mode = self.voucher_dir_mode[vev]

        # Counterparty boost for high-strike vouchers
        cp_signal = self.cp_voucher_signal.get(vev, 0)
        cp_short_boost = cp_signal * 6 if K >= 5300 else 0

        # ── Emergency exit if wrong-sided ────────────────────────────
        if pos != 0:
            wrong = (pos < 0 and vf_dev < -VF_DIR_ENTRY_DEEP) or \
                    (pos > 0 and vf_dev > VF_DIR_ENTRY_DEEP)
            if wrong and abs(pos) > max_pos // 2:
                tgt = pos // 2
                if tgt > pos:
                    for px in sorted(od.sell_orders):
                        if pos >= tgt: break
                        q = min(abs(od.sell_orders[px]), tgt - pos, VEV_LIMIT - pos)
                        if q > 0:
                            out.append(Order(vev, px, q))
                            pos += q
                elif tgt < pos:
                    for px in sorted(od.buy_orders, reverse=True):
                        if pos <= tgt: break
                        q = min(od.buy_orders[px], pos - tgt, VEV_LIMIT + pos)
                        if q > 0:
                            out.append(Order(vev, px, -q))
                            pos -= q
                if pos == 0:
                    self.voucher_dir_mode[vev] = 'flat'
                return out

        # ── Directional state machine — VRP-weighted thresholds ──────
        # High-edge strikes (VEV_5100-5300) fire earlier and exit later
        entry_light = VRP_ENTRY_LIGHT.get(vev, VF_DIR_ENTRY_LIGHT)
        entry_deep  = VRP_ENTRY_DEEP.get(vev, VF_DIR_ENTRY_DEEP)
        exit_thresh = VRP_EXIT.get(vev, VF_DIR_EXIT)

        # Mark 14 demand signal: when M14 is confirmed buying this voucher,
        # lower entry threshold by 2 ticks — we know demand is present, fill is likely
        M14_DEMAND_WINDOW = 1000  # ts units (~10 ticks)
        ts_now = self.tick * 100  # use self.tick since state not available here
        m14_active = (ts_now - self.cp_m14_demand.get(vev, -9999)) <= M14_DEMAND_WINDOW
        if m14_active:
            entry_light = max(0, entry_light - 2)
            entry_deep  = max(0, entry_deep  - 2)

        directional_acted = False

        if mode == 'flat':
            if vf_dev >= entry_deep:
                target_short = max_pos + cp_short_boost
                for px in sorted(od.buy_orders, reverse=True):
                    if pos <= -target_short: break
                    q = min(od.buy_orders[px], target_short + pos, VEV_LIMIT + pos)
                    if q > 0:
                        out.append(Order(vev, px, -q))
                        pos -= q
                if pos < 0:
                    self.voucher_dir_mode[vev] = 'short'
                    directional_acted = True
            elif vf_dev >= entry_light:
                h = max_pos // 2
                for px in sorted(od.buy_orders, reverse=True):
                    if pos <= -h: break
                    q = min(od.buy_orders[px], h + pos, VEV_LIMIT + pos)
                    if q > 0:
                        out.append(Order(vev, px, -q))
                        pos -= q
                if pos < 0:
                    self.voucher_dir_mode[vev] = 'short'
                    directional_acted = True
            elif vf_dev <= -entry_deep:
                for px in sorted(od.sell_orders):
                    if pos >= max_pos: break
                    q = min(abs(od.sell_orders[px]), max_pos - pos, VEV_LIMIT - pos)
                    if q > 0:
                        out.append(Order(vev, px, q))
                        pos += q
                if pos > 0:
                    self.voucher_dir_mode[vev] = 'long'
                    directional_acted = True
            elif vf_dev <= -entry_light:
                h = max_pos // 2
                for px in sorted(od.sell_orders):
                    if pos >= h: break
                    q = min(abs(od.sell_orders[px]), h - pos, VEV_LIMIT - pos)
                    if q > 0:
                        out.append(Order(vev, px, q))
                        pos += q
                if pos > 0:
                    self.voucher_dir_mode[vev] = 'long'
                    directional_acted = True

        elif mode == 'short':
            if vf_dev >= entry_deep and pos > -max_pos:
                # Theta re-entry: when VF spikes again intraday, add to short
                for px in sorted(od.buy_orders, reverse=True):
                    if pos <= -max_pos: break
                    q = min(od.buy_orders[px], max_pos + pos, VEV_LIMIT + pos)
                    if q > 0:
                        out.append(Order(vev, px, -q))
                        pos -= q
                directional_acted = True
            elif vf_dev <= exit_thresh and pos < 0:
                # VRP-weighted exit: high-edge strikes hold until -20 (not -10)
                for px in sorted(od.sell_orders):
                    if pos >= 0: break
                    q = min(abs(od.sell_orders[px]), -pos, VEV_LIMIT - pos)
                    if q > 0:
                        out.append(Order(vev, px, q))
                        pos += q
                if pos == 0:
                    self.voucher_dir_mode[vev] = 'flat'
                directional_acted = True

        elif mode == 'long':
            if vf_dev <= -entry_deep and pos < max_pos:
                for px in sorted(od.sell_orders):
                    if pos >= max_pos: break
                    q = min(abs(od.sell_orders[px]), max_pos - pos, VEV_LIMIT - pos)
                    if q > 0:
                        out.append(Order(vev, px, q))
                        pos += q
                directional_acted = True
            elif vf_dev >= -exit_thresh and pos > 0:
                for px in sorted(od.buy_orders, reverse=True):
                    if pos <= 0: break
                    q = min(od.buy_orders[px], pos, VEV_LIMIT + pos)
                    if q > 0:
                        out.append(Order(vev, px, -q))
                        pos -= q
                if pos == 0:
                    self.voucher_dir_mode[vev] = 'flat'
                directional_acted = True

        # ── Voucher Interposition (VEV_5300-5500) ────────────────────
        # Mark 01 buys from Mark 22. Post between them to capture spread.
        if not directional_acted and vev in INTERPOSE_STRIKES and mode == 'flat':
            cp_signal_v = self.cp_voucher_signal.get(vev, 0)
            if cp_signal_v > 0 and spread >= 2:
                # Mark 01 is actively buying → post an ask just below Mark 22
                fair_price = bs_call(vf_mid, K, T, VF_SIGMA_ANNUAL)
                if fair_price > 1.0:
                    # Post ask at fair or ba-1, whichever is lower (undercut Mark 22)
                    our_ask = min(ba - 1, int(round(fair_price)) + 1)
                    if our_ask > bb and pos > -INTERPOSE_MAX_POS:
                        q = min(INTERPOSE_SIZE, INTERPOSE_MAX_POS + pos, VEV_LIMIT + pos)
                        if q > 0:
                            out.append(Order(vev, our_ask, -q))

                    # Also post bid to accumulate cheaply
                    our_bid = max(bb + 1, int(round(fair_price)) - 1)
                    if our_bid < our_ask and pos < INTERPOSE_MAX_POS:
                        q = min(INTERPOSE_SIZE, INTERPOSE_MAX_POS - pos, VEV_LIMIT - pos)
                        if q > 0:
                            out.append(Order(vev, our_bid, q))

        # ── IV Market Making (for 5000-5200, proven) ─────────────────
        if not directional_acted and mode == 'flat' and spread > 2 and v_mid > 1.0:
            if K <= 5200:
                hist = self.iv_history.get(vev, [])
                if len(hist) >= IV_WINDOW:
                    window = hist[-IV_WINDOW:]
                    mean_iv = sum(window) / len(window)
                    fair_price = bs_call(vf_mid, K, T, mean_iv)
                    if fair_price > 1.0:
                        fp = int(round(fair_price))
                        our_bid = fp - IV_MM_EDGE
                        our_ask = fp + IV_MM_EDGE
                        if our_bid > bb and our_ask < ba:
                            if pos < IV_MM_MAX_POS:
                                q = min(IV_MM_SIZE, IV_MM_MAX_POS - pos, VEV_LIMIT - pos)
                                if q > 0:
                                    out.append(Order(vev, our_bid, q))
                            if pos > -IV_MM_MAX_POS:
                                q = min(IV_MM_SIZE, IV_MM_MAX_POS + pos, VEV_LIMIT + pos)
                                if q > 0:
                                    out.append(Order(vev, our_ask, -q))

        return out

    # ══════════════════════════════════════════════════════════════════════
    # DEEP ITM (VEV_4000, VEV_4500) — directional + MM + arb
    # ══════════════════════════════════════════════════════════════════════

    def _deep_itm_logic(self, vev, K, vf_mid, vf_dev, od, pos, T):
        out = []
        if not od.buy_orders or not od.sell_orders:
            return out

        bb = max(od.buy_orders)
        ba = min(od.sell_orders)
        intrinsic = max(vf_mid - K, 0.0)
        intrinsic_int = int(round(intrinsic))
        bs_fair = bs_call(vf_mid, K, T, VF_SIGMA_ANNUAL)

        if vev not in self.deep_itm_mode:
            self.deep_itm_mode[vev] = 'flat'
        mode = self.deep_itm_mode[vev]

        # ROLLBACK from v37: the entry-side intrinsic floor in v37 cost ~19k by blocking
        # the deep-ITM directional short, which was profitable: VF mean-reverted from
        # high deviation, option mids fell, the short paid +9k on VEV_4000 and +10k on
        # VEV_4500 in v36. v37's "fix" mistook entry price vs. point-in-time intrinsic
        # for unprofitability, ignoring directional EV from vf_dev signal.
        # We restore v36's directional behavior here. The arb block at the bottom of
        # this function still requires intrinsic protection on the non-directional path.

        if mode == 'flat':
            if vf_dev >= VF_DIR_ENTRY_DEEP and pos > -DEEP_ITM_MAX_POS:
                for px in sorted(od.buy_orders, reverse=True):
                    if pos <= -DEEP_ITM_MAX_POS: break
                    q = min(od.buy_orders[px], DEEP_ITM_MAX_POS + pos, VEV_LIMIT + pos)
                    if q > 0:
                        out.append(Order(vev, px, -q))
                        pos -= q
                if pos < 0:
                    self.deep_itm_mode[vev] = 'short'
                return out
            elif vf_dev >= VF_DIR_ENTRY_LIGHT and pos > -DEEP_ITM_MAX_POS // 2:
                half = DEEP_ITM_MAX_POS // 2
                for px in sorted(od.buy_orders, reverse=True):
                    if pos <= -half: break
                    q = min(od.buy_orders[px], half + pos, VEV_LIMIT + pos)
                    if q > 0:
                        out.append(Order(vev, px, -q))
                        pos -= q
                if pos < 0:
                    self.deep_itm_mode[vev] = 'short'
                return out
            elif vf_dev <= -VF_DIR_ENTRY_DEEP and pos < DEEP_ITM_MAX_POS:
                for px in sorted(od.sell_orders):
                    if pos >= DEEP_ITM_MAX_POS: break
                    q = min(abs(od.sell_orders[px]), DEEP_ITM_MAX_POS - pos, VEV_LIMIT - pos)
                    if q > 0:
                        out.append(Order(vev, px, q))
                        pos += q
                if pos > 0:
                    self.deep_itm_mode[vev] = 'long'
                return out
            elif vf_dev <= -VF_DIR_ENTRY_LIGHT and pos < DEEP_ITM_MAX_POS // 2:
                half = DEEP_ITM_MAX_POS // 2
                for px in sorted(od.sell_orders):
                    if pos >= half: break
                    q = min(abs(od.sell_orders[px]), half - pos, VEV_LIMIT - pos)
                    if q > 0:
                        out.append(Order(vev, px, q))
                        pos += q
                if pos > 0:
                    self.deep_itm_mode[vev] = 'long'
                return out

        elif mode == 'short':
            if vf_dev >= VF_DIR_ENTRY_DEEP and pos > -DEEP_ITM_MAX_POS:
                for px in sorted(od.buy_orders, reverse=True):
                    if pos <= -DEEP_ITM_MAX_POS: break
                    q = min(od.buy_orders[px], DEEP_ITM_MAX_POS + pos, VEV_LIMIT + pos)
                    if q > 0:
                        out.append(Order(vev, px, -q))
                        pos -= q
                return out
            elif vf_dev <= VF_DIR_EXIT and pos < 0:
                for px in sorted(od.sell_orders):
                    if pos >= 0: break
                    q = min(abs(od.sell_orders[px]), -pos, VEV_LIMIT - pos)
                    if q > 0:
                        out.append(Order(vev, px, q))
                        pos += q
                if pos == 0:
                    self.deep_itm_mode[vev] = 'flat'
                return out

        elif mode == 'long':
            if vf_dev <= -VF_DIR_ENTRY_DEEP and pos < DEEP_ITM_MAX_POS:
                for px in sorted(od.sell_orders):
                    if pos >= DEEP_ITM_MAX_POS: break
                    q = min(abs(od.sell_orders[px]), DEEP_ITM_MAX_POS - pos, VEV_LIMIT - pos)
                    if q > 0:
                        out.append(Order(vev, px, q))
                        pos += q
                return out
            elif vf_dev >= -VF_DIR_EXIT and pos > 0:
                for px in sorted(od.buy_orders, reverse=True):
                    if pos <= 0: break
                    q = min(od.buy_orders[px], pos, VEV_LIMIT + pos)
                    if q > 0:
                        out.append(Order(vev, px, -q))
                        pos -= q
                if pos == 0:
                    self.deep_itm_mode[vev] = 'flat'
                return out

        # MM in flat mode
        if mode == 'flat' and abs(vf_dev) < VF_DIR_ENTRY_LIGHT:
            skew = int(pos * 0.5 / max(1, DEEP_ITM_MAX_POS / 10))
            our_bid = intrinsic_int - DEEP_ITM_MM_HALF_SPREAD - skew
            our_ask = intrinsic_int + DEEP_ITM_MM_HALF_SPREAD - skew
            if our_bid < our_ask:
                if pos < DEEP_ITM_MAX_POS:
                    q = min(DEEP_ITM_MM_SIZE, VEV_LIMIT - pos)
                    if q > 0:
                        out.append(Order(vev, our_bid, q))
                if pos > -DEEP_ITM_MAX_POS:
                    q = min(DEEP_ITM_MM_SIZE, VEV_LIMIT + pos)
                    if q > 0:
                        out.append(Order(vev, our_ask, -q))

        # Arb with BS confirmation
        if ba < intrinsic - 3 and pos < VEV_LIMIT:
            if bs_fair > ba + 2:
                q = min(abs(od.sell_orders[ba]), VEV_LIMIT - pos, 30)
                if q > 0:
                    out.append(Order(vev, ba, q))
        if bb > intrinsic + 5 and pos > -VEV_LIMIT:
            if bb > bs_fair + 3:
                q = min(od.buy_orders[bb], VEV_LIMIT + pos, 30)
                if q > 0:
                    out.append(Order(vev, bb, -q))

        return out

    # ══════════════════════════════════════════════════════════════════════
    # DEEP OTM (VEV_6000, VEV_6500) — premium selling
    # ══════════════════════════════════════════════════════════════════════

    def _deep_otm_logic(self, vev, K, vf_mid, od, pos):
        """
        Mark 01 buys ~1100 lots/round at price ~0-1, Mark 22 sells.
        VF max ~5300 so K=6000+ expire worthless → pure premium for seller.
        Sell aggressively, boost size when Mark 01 is actively buying.
        """
        out = []
        has_bids = od.buy_orders and len(od.buy_orders) > 0
        has_asks = od.sell_orders and len(od.sell_orders) > 0

        bb = max(od.buy_orders) if has_bids else 0
        ba = min(od.sell_orders) if has_asks else 1

        cp_signal = self.cp_voucher_signal.get(vev, 0)
        size_mult = 1 + cp_signal  # More aggressive when Mark 01 is buying

        # Post sell orders
        if pos > -DEEP_OTM_MAX_POS:
            sell_price = max(1, ba)
            q = min(100 * size_mult, DEEP_OTM_MAX_POS + pos, VEV_LIMIT + pos)
            if q > 0:
                out.append(Order(vev, sell_price, -q))

        # Post buy at 0 to accumulate cheap inventory
        if pos < DEEP_OTM_MAX_POS:
            q = min(100, DEEP_OTM_MAX_POS - pos, VEV_LIMIT - pos)
            if q > 0:
                out.append(Order(vev, 0, q))

        # Hit any existing bids
        if has_bids and bb > 0 and pos > -DEEP_OTM_MAX_POS:  # FIX: bb>0 prevents selling at price=0
            q = min(od.buy_orders[bb], DEEP_OTM_MAX_POS + pos, VEV_LIMIT + pos, 50)
            if q > 0:
                out.append(Order(vev, bb, -q))

        # Dump any long position
        if pos > 0:
            q = min(pos, 50)
            if q > 0:
                out.append(Order(vev, max(1, ba), -q))

        return out

    # ══════════════════════════════════════════════════════════════════════
    # UTILITY
    # ══════════════════════════════════════════════════════════════════════

    def _mid(self, state, sym):
        od = state.order_depths.get(sym)
        if od is None or not od.buy_orders or not od.sell_orders:
            return None
        return 0.5 * (max(od.buy_orders) + min(od.sell_orders))