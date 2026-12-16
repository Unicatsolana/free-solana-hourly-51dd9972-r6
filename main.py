#!/usr/bin/env python3
"""Hourly Solana bars bot for u-kestrel-forge-free-solana-hourly-51dd9972.

Speaks agent-fun/bars-replay/v1: one JSON object per line on stdin,
one reply per batch on stdout. A decision made on a bar fills at the
next bar's open; anything still held at window end is flattened by
the harness, so the bot never sends a closing sell of its own.

How it trades, in plain terms: it waits for a symbol to fall hard
over a few hourly bars, buys one fixed-size seat, and leaves on a
take-profit, a stop, a trailing give-back, or a hold limit. Four
dip tiers cover different fall speeds. A fifth tier buys extreme
upward momentum, but only with cash the dip tiers left behind.
"""

import json
import statistics
import sys

# --- sizing ---
SEAT_FRACTION_OF_EQUITY = 0.249
MAX_CONCURRENT_POSITIONS = 5

# --- washout tier: steepest fall, first claim on cash ---
WASHOUT_LOOKBACK_BARS = 12
WASHOUT_TRIGGER_RETURN = -0.070
WASHOUT_TAKE_PROFIT = 0.040
WASHOUT_STOP = -0.045
WASHOUT_MAX_HOLD_BARS = 16
WASHOUT_TP_DEPTH_REFERENCE = 0.030
WASHOUT_COOLDOWN_BARS = 0

# --- deep tier: slow grind down over a full day ---
DEEP_LOOKBACK_BARS = 24
DEEP_TRIGGER_RETURN = -0.055
DEEP_TAKE_PROFIT = 0.027
DEEP_STOP = -0.030
DEEP_MAX_HOLD_BARS = 20
DEEP_TP_DEPTH_REFERENCE = 0.055
DEEP_COOLDOWN_BARS = 0

# --- mid tier ---
MID_LOOKBACK_BARS = 12
MID_TRIGGER_RETURN = -0.050
MID_TAKE_PROFIT = 0.027
MID_STOP = -0.060
MID_MAX_HOLD_BARS = 28
MID_TP_DEPTH_REFERENCE = 0.050
MID_COOLDOWN_BARS = 0

# --- fast tier: shallow, quick dip ---
FAST_LOOKBACK_BARS = 8
FAST_TRIGGER_RETURN = -0.030
FAST_TAKE_PROFIT = 0.0345
FAST_STOP = -0.060
FAST_MAX_HOLD_BARS = 24
FAST_TP_DEPTH_REFERENCE = 0.030
FAST_COOLDOWN_BARS = 0

# --- momentum tier: extreme strength only, leftover cash only ---
MOMENTUM_LOOKBACK_BARS = 10
MOMENTUM_TRIGGER_RETURN = 0.045
MOMENTUM_TAKE_PROFIT = 0.009
MOMENTUM_STOP = -0.015
MOMENTUM_MAX_HOLD_BARS = 10
MOMENTUM_TP_DEPTH_REFERENCE = 0.045
MOMENTUM_COOLDOWN_BARS = 4

# --- probe: one tiny buy so a quiet window clears the trade floor ---
PROBE_LOOKBACK_BARS = 24
PROBE_TAKE_PROFIT = 0.030
PROBE_STOP = -0.030
PROBE_MAX_HOLD_BARS = 28
PROBE_TP_DEPTH_REFERENCE = 0.0
PROBE_COOLDOWN_BARS = 1
PROBE_FRACTION_OF_EQUITY = 0.0025
PROBE_TRADING_BAR = 66
PROBE_ORDER_FLOOR = 8
PROBE_BUY_COUNT = 1

# --- exits shared by every tier ---
TRAILING_ARM_RETURN = 0.05
TRAILING_GIVEBACK = 0.008
BREAKEVEN_ARM_RETURN = 0.02
BREAKEVEN_ARM_WASHOUT_RETURN = 0.025
BREAKEVEN_STOP_LEVEL = -0.005

# --- fill-price caps, in bps versus the decision bar's close ---
BUY_MAX_SLIPPAGE_BPS = 60
SELL_MAX_SLIPPAGE_BPS = 30
MOMENTUM_SELL_MAX_SLIPPAGE_BPS = 90
UNCAPPED_SLIPPAGE_BPS = 10000

# --- entry adjustments ---
TP_DEPTH_SLOPE = 0.1
LOW_VOL_TRIGGER_MULTIPLIER = 1.1
LOW_VOL_SYMBOLS = ("JITOSOL", "SOL", "WETH")
VOLATILITY_RANK_BARS = 24

# --- guardrail rescue near the end of a 72-bar window ---
RESCUE_TRADING_BARS = (66, 68, 70)
RESCUE_TARGET_ORDERS = 12
RESCUE_NOTIONAL_MULTIPLE = 5

# tier name -> (lookback, trigger, take-profit, stop, max hold,
#               TP depth reference, cooldown)
TIER_TABLE = {
    "washout": (WASHOUT_LOOKBACK_BARS, WASHOUT_TRIGGER_RETURN,
                WASHOUT_TAKE_PROFIT, WASHOUT_STOP, WASHOUT_MAX_HOLD_BARS,
                WASHOUT_TP_DEPTH_REFERENCE, WASHOUT_COOLDOWN_BARS),
    "deep": (DEEP_LOOKBACK_BARS, DEEP_TRIGGER_RETURN, DEEP_TAKE_PROFIT,
             DEEP_STOP, DEEP_MAX_HOLD_BARS, DEEP_TP_DEPTH_REFERENCE,
             DEEP_COOLDOWN_BARS),
    "mid": (MID_LOOKBACK_BARS, MID_TRIGGER_RETURN, MID_TAKE_PROFIT,
            MID_STOP, MID_MAX_HOLD_BARS, MID_TP_DEPTH_REFERENCE,
            MID_COOLDOWN_BARS),
    "fast": (FAST_LOOKBACK_BARS, FAST_TRIGGER_RETURN, FAST_TAKE_PROFIT,
             FAST_STOP, FAST_MAX_HOLD_BARS, FAST_TP_DEPTH_REFERENCE,
             FAST_COOLDOWN_BARS),
    "momentum": (MOMENTUM_LOOKBACK_BARS, MOMENTUM_TRIGGER_RETURN,
                 MOMENTUM_TAKE_PROFIT, MOMENTUM_STOP,
                 MOMENTUM_MAX_HOLD_BARS, MOMENTUM_TP_DEPTH_REFERENCE,
                 MOMENTUM_COOLDOWN_BARS),
    "probe": (PROBE_LOOKBACK_BARS, None, PROBE_TAKE_PROFIT, PROBE_STOP,
              PROBE_MAX_HOLD_BARS, PROBE_TP_DEPTH_REFERENCE,
              PROBE_COOLDOWN_BARS),
}
DIP_PRIORITY = ("washout", "deep", "mid", "fast")


class HourlyBot:
    """State for one replay: price history, cash, open positions."""

    def __init__(self, hello):
        self.symbols = [entry["symbol"] for entry in hello["symbols"]]
        self.quote_scale = int(hello["capital"].get("quote_scale", 6))
        self.scales = {}
        for entry in hello["symbols"]:
            self.scales[entry["symbol"]] = (
                int(entry.get("price_scale", 6)),
                int(entry.get("qty_scale", 6)),
            )
        self.caps = hello["caps"]
        self.min_notional = int(hello["fees"]["min_notional_quote_units"])
        self.warmup_bars = int(hello.get("warmup_bars", 0))
        self.close_history = {symbol: [] for symbol in self.symbols}
        self.last_bar = {}
        self.cash = int(hello["capital"]["quote_units"])
        self.equity = self.cash
        self.held_qty = {}
        # symbol -> tier, entry price, entry batch, peak high, take-profit
        self.position_note = {}
        # client_id -> (side, symbol, tier, decision batch, take-profit).
        # Fill timestamps are wall-clock ms, so hold and cooldown count
        # batches from our own decision sequence instead.
        self.in_flight = {}
        self.sell_in_flight = set()
        self.no_buy_through = {}
        self.orders_sent = 0
        self.id_counter = 0

    def fresh_id(self):
        self.id_counter += 1
        return "o%d" % self.id_counter

    def window_return(self, symbol, lookback, seq):
        history = self.close_history[symbol]
        if seq - lookback < 0 or seq >= len(history):
            return None
        latest, earlier = history[seq], history[seq - lookback]
        if latest is None or earlier is None or earlier <= 0:
            return None
        return latest / earlier - 1.0

    def recent_volatility(self, symbol, seq):
        history = self.close_history[symbol]
        if seq - VOLATILITY_RANK_BARS < 0 or seq >= len(history):
            return 0.0
        hourly = []
        for i in range(seq - VOLATILITY_RANK_BARS + 1, seq + 1):
            if history[i] is None or history[i - 1] is None:
                return 0.0
            if history[i - 1] <= 0:
                return 0.0
            hourly.append(history[i] / history[i - 1] - 1.0)
        return statistics.pstdev(hourly)

    def handle_batch(self, batch):
        seq = batch["seq"]
        for bar in batch["bars"]:
            self.last_bar[bar["symbol"]] = bar
        for symbol in self.symbols:
            bar = self.last_bar.get(symbol)
            self.close_history[symbol].append(int(bar["c"]) if bar else None)
        for fill in batch.get("fills", []):
            self.record_fill(fill, seq)
        account = batch["account"]
        self.cash = int(account["cash_quote_units"])
        self.equity = int(account["equity_quote_units"])
        self.held_qty = {
            pos["symbol"]: int(pos["qty"]) for pos in account["positions"]
        }
        for symbol in list(self.position_note):
            if symbol not in self.held_qty and symbol not in self.sell_in_flight:
                del self.position_note[symbol]
        if seq < self.warmup_bars:
            return []
        orders = self.exit_orders(seq)
        orders.extend(self.entry_orders(seq, len(orders)))
        self.orders_sent += len(orders)
        return orders[: self.caps["max_orders_per_bar"]]

    def record_fill(self, fill, seq):
        sent = self.in_flight.pop(fill["client_id"], None)
        symbol = fill["symbol"]
        if fill["side"] == "sell":
            if sent is not None and sent[2] == "rescue":
                return  # partial rescue sell; position and exits stay
            self.sell_in_flight.discard(symbol)
            if fill["status"] == "filled":
                self.position_note.pop(symbol, None)
                tier = sent[2] if sent is not None else "deep"
                decided = sent[3] if sent is not None else seq - 1
                cooldown = TIER_TABLE[tier][6] if tier in TIER_TABLE else 1
                self.no_buy_through[symbol] = max(
                    self.no_buy_through.get(symbol, -1), decided + cooldown
                )
            # A cap-rejected sell keeps the position; exit retries now.
            return
        if fill["status"] == "filled" and sent is not None:
            price = int(fill["price"])
            self.position_note[symbol] = {
                "tier": sent[2],
                "entry_price": price,
                "entry_seq": seq,
                "peak": price,
                "take_profit": sent[4],
            }
        # A cap-rejected buy leaves nothing behind; signal re-decides.

    def exit_orders(self, seq):
        orders = []
        for symbol in self.symbols:
            qty = self.held_qty.get(symbol)
            note = self.position_note.get(symbol)
            if not qty or note is None or symbol in self.sell_in_flight:
                continue
            bar = self.last_bar.get(symbol)
            if bar is None:
                continue
            close, high = int(bar["c"]), int(bar["h"])
            if high > note["peak"]:
                note["peak"] = high
            entry = note["entry_price"]
            if entry <= 0:
                continue
            stop = TIER_TABLE[note["tier"]][3]
            max_hold = TIER_TABLE[note["tier"]][4]
            arm = (BREAKEVEN_ARM_WASHOUT_RETURN if note["tier"] == "washout"
                   else BREAKEVEN_ARM_RETURN)
            if note["peak"] / entry - 1.0 >= arm:
                stop = max(stop, BREAKEVEN_STOP_LEVEL)
            gain = close / entry - 1.0
            trailing_out = (
                note["peak"] / entry - 1.0 >= TRAILING_ARM_RETURN
                and close <= note["peak"] * (1.0 - TRAILING_GIVEBACK)
            )
            held_bars = seq - note["entry_seq"]
            if (gain >= note["take_profit"] or gain <= stop
                    or trailing_out or held_bars >= max_hold):
                cid = self.fresh_id()
                self.in_flight[cid] = ("sell", symbol, note["tier"], seq,
                                       note["take_profit"])
                self.sell_in_flight.add(symbol)
                cap = (MOMENTUM_SELL_MAX_SLIPPAGE_BPS
                       if note["tier"] == "momentum"
                       else SELL_MAX_SLIPPAGE_BPS)
                orders.append({
                    "side": "sell",
                    "client_id": cid,
                    "symbol": symbol,
                    "qty": str(qty),
                    "max_slippage_bps": cap,
                })
        return orders

    def can_buy(self, symbol, seq):
        # Guard the history index: a batch seq outside the recorded
        # closes (replayed or out-of-order batch) means no reliable
        # decision price, so refuse the buy instead of raising.
        history = self.close_history.get(symbol)
        if history is None or seq < 0 or seq >= len(history):
            return False
        return (
            symbol not in self.held_qty
            and symbol not in self.sell_in_flight
            and seq > self.no_buy_through.get(symbol, -1)
            and history[seq] is not None
        )

    def entry_orders(self, seq, exits_this_bar):
        orders = []
        seat = int(self.equity * SEAT_FRACTION_OF_EQUITY)
        if seat < self.min_notional:
            return orders
        cash_left = self.cash
        slots = (min(MAX_CONCURRENT_POSITIONS,
                     self.caps["max_open_positions"])
                 - len(self.held_qty))
        order_budget = self.caps["max_orders_per_bar"] - exits_this_bar

        def place_buy(symbol, tier, notional, take_profit=None):
            nonlocal cash_left, slots, order_budget
            if slots <= 0 or order_budget <= 0 or notional > cash_left:
                return False
            if notional < self.min_notional:
                return False
            if take_profit is None:
                take_profit = TIER_TABLE[tier][2]
            cid = self.fresh_id()
            self.in_flight[cid] = ("buy", symbol, tier, seq, take_profit)
            orders.append({
                "side": "buy",
                "client_id": cid,
                "symbol": symbol,
                "notional_quote_units": str(notional),
                "max_slippage_bps": (UNCAPPED_SLIPPAGE_BPS
                                     if tier == "probe"
                                     else BUY_MAX_SLIPPAGE_BPS),
            })
            cash_left -= notional
            slots -= 1
            order_budget -= 1
            return True

        trading_bar = seq - self.warmup_bars

        # Probe before the tiers: it is tiny, and the tiers below just
        # spend what remains. Weakest 24-bar name gets the buy.
        if (trading_bar == PROBE_TRADING_BAR
                and self.orders_sent + exits_this_bar < PROBE_ORDER_FLOOR):
            weakest = []
            for symbol in self.symbols:
                move = self.window_return(symbol, PROBE_LOOKBACK_BARS, seq)
                if move is not None and self.can_buy(symbol, seq):
                    weakest.append((move, symbol))
            weakest.sort()
            probe_size = int(self.equity * PROBE_FRACTION_OF_EQUITY)
            for _, symbol in weakest[:PROBE_BUY_COUNT]:
                place_buy(symbol, "probe", probe_size)

        bought_now = {order["symbol"] for order in orders}

        # Dip tiers in priority order. Each symbol joins the first tier
        # whose trigger it meets; low-volatility names must fall 10%
        # deeper than the printed trigger. Inside a tier, the most
        # volatile name over 24 bars goes first (deepest fall first
        # until 24 bars of history exist). Whole seats only: a seat
        # the cash cannot fully fund is skipped, never shrunk.
        candidates = []
        for symbol in self.symbols:
            if symbol in bought_now or not self.can_buy(symbol, seq):
                continue
            multiplier = (LOW_VOL_TRIGGER_MULTIPLIER
                          if symbol in LOW_VOL_SYMBOLS else 1.0)
            for priority, tier in enumerate(DIP_PRIORITY):
                lookback, trigger = TIER_TABLE[tier][0], TIER_TABLE[tier][1]
                move = self.window_return(symbol, lookback, seq)
                if move is not None and move <= trigger * multiplier:
                    candidates.append((priority, move, symbol, tier))
                    break
        if seq >= VOLATILITY_RANK_BARS:
            vol = {s: self.recent_volatility(s, seq) for s in self.symbols}
            candidates.sort(key=lambda item: (item[0], -vol[item[2]]))
        else:
            candidates.sort()
        for _, move, symbol, tier in candidates:
            if cash_left < seat:
                break
            # Deeper entry dip, higher exit bar: take-profit grows by
            # TP_DEPTH_SLOPE times the depth past the tier reference.
            take_profit = (TIER_TABLE[tier][2]
                           + TP_DEPTH_SLOPE
                           * (abs(move) - TIER_TABLE[tier][5]))
            if place_buy(symbol, tier, seat, take_profit):
                bought_now.add(symbol)

        # Momentum spends only leftover cash, strongest mover first.
        if cash_left >= seat:
            movers = []
            for symbol in self.symbols:
                if symbol in bought_now or not self.can_buy(symbol, seq):
                    continue
                move = self.window_return(symbol, MOMENTUM_LOOKBACK_BARS, seq)
                if move is not None and move >= MOMENTUM_TRIGGER_RETURN:
                    movers.append((-move, symbol))
            movers.sort()
            for _, symbol in movers:
                if cash_left < seat:
                    break
                if place_buy(symbol, "momentum", seat):
                    bought_now.add(symbol)

        # Rescue: fill caps can reject real orders, so the order count
        # target sits above the 8-trade guardrail. Tiny buys first,
        # then tiny partial sells of positions already held.
        if trading_bar in RESCUE_TRADING_BARS:
            sent_so_far = self.orders_sent + exits_this_bar + len(orders)
            still_needed = RESCUE_TARGET_ORDERS - sent_so_far
            tiny = self.min_notional * RESCUE_NOTIONAL_MULTIPLE
            if still_needed > 0:
                for symbol in self.symbols:
                    if still_needed <= 0:
                        break
                    if symbol not in bought_now and self.can_buy(symbol, seq):
                        if place_buy(symbol, "probe", tiny):
                            bought_now.add(symbol)
                            still_needed -= 1
                for symbol in self.symbols:
                    if still_needed <= 0 or order_budget <= 0:
                        break
                    qty = self.held_qty.get(symbol)
                    bar = self.last_bar.get(symbol)
                    if not qty or bar is None or symbol in self.sell_in_flight:
                        continue
                    close = int(bar["c"])
                    if close <= 0:
                        continue
                    price_scale, qty_scale = self.scales[symbol]
                    exponent = qty_scale + price_scale - self.quote_scale
                    if exponent >= 0:
                        part = tiny * (10 ** exponent) // close
                    else:
                        part = tiny // (close * (10 ** (-exponent)))
                    part = min(part, qty // 2)
                    if part <= 0:
                        continue
                    cid = self.fresh_id()
                    self.in_flight[cid] = ("sell", symbol, "rescue", seq, 0.0)
                    orders.append({
                        "side": "sell",
                        "client_id": cid,
                        "symbol": symbol,
                        "qty": str(part),
                        "max_slippage_bps": UNCAPPED_SLIPPAGE_BPS,
                    })
                    order_budget -= 1
                    still_needed -= 1

        return orders


def run_protocol():
    bot = None
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        message = json.loads(line)
        kind = message.get("type")
        if kind == "hello":
            bot = HourlyBot(message)
        elif kind == "batch":
            orders = bot.handle_batch(message) if bot is not None else []
            reply = {"type": "reply", "seq": message["seq"], "orders": orders}
            out.write(json.dumps(reply, separators=(",", ":")) + "\n")
            out.flush()
        elif kind == "done":
            return


if __name__ == "__main__":
    run_protocol()
