"""Exercise the live order path against Binance (testnet by default) before trusting it with money.

Without --fill nothing can execute: a far-away limit order and a far-away stop are placed and cancelled.
With --fill (default on testnet) a minimum-size short is opened with an IOC sell, protected with the same
closePosition STOP_MARKET / TAKE_PROFIT_MARKET algo orders the bot uses, then closed at market and cleaned up.
"""

from __future__ import annotations

import time
from decimal import ROUND_UP, Decimal

from .trader import BinanceTrader, avg_fill_price, collateral


def diagnose(trader, equity: float | None, out=print) -> bool:
    """Key permissions and where the money is, before any order is sent. False when trading cannot work."""
    good = True
    if getattr(trader, "spot_http", None) is not None:
        try:
            perms = trader.api_restrictions()
        except Exception as exc:
            perms = None
            out(f"  SKIP key permissions could not be read: {exc}")
        if perms is not None:
            on = {k: bool(perms.get(k)) for k in ("enableReading", "enableFutures", "enableWithdrawals", "ipRestrict",
                                                  "permitsUniversalTransfer", "enableInternalTransfer")}
            if on["enableFutures"]:
                out("  OK   key permission: Enable Futures is on")
            else:
                good = False
                out("  FAIL key permission: Enable Futures is OFF -> Binance API Management, Edit restrictions, "
                    "tick Enable Futures, Save")
            if on["enableWithdrawals"]:
                good = False
                out("  FAIL key permission: withdrawals are ON -> turn Enable Withdrawals off")
            if on["permitsUniversalTransfer"] or on["enableInternalTransfer"]:
                out("  WARN key permission: transfers are allowed; the bot does not need them, turn them off")
            out("  OK   key is IP-restricted" if on["ipRestrict"] else
                "  WARN key is not IP-restricted; restrict it to this computer's public IP")
        try:
            out(f"  INFO spot wallet of this key's account: {trader.spot_balance('USDT'):,.2f} USDT")
        except Exception:
            pass
    if equity is not None and equity <= 0:
        good = False
        out("  FAIL the futures wallet of this key's account is empty -> move USDT into the USDⓈ-M Futures wallet "
            "of the account the key belongs to (a key made on the master account cannot see the sub-account)")
    return good


def algo_status(res) -> str:
    if not res:
        return "not found"
    return res.get("algoStatus") or f"unexpected response {str(res)[:300]}"


def expect_algos(trader, symbol: str, n: int) -> str:
    rows = trader.open_algos(symbol)
    if len(rows) != n:
        raise AssertionError(f"expected {n} open conditional orders, found {len(rows)}: {str(rows)[:300]}")
    return f"{n} open"


def probe_qty(f, bid: float) -> Decimal:
    """The smallest size whose value at the bid clears the exchange minimum by 20%, rounded UP to the step.

    Rounding down could undo the margin: BTC near $48k with a 0.001 step and a $50 minimum gives 0.001 BTC = $48,
    which Binance rejects (-4164) for the test orders placed at or below the bid.
    """
    want = max(Decimal(str(float(f.min_notional) * 1.2 / bid)), f.min_qty)
    return ((want / f.step).quantize(Decimal(1), rounding=ROUND_UP) * f.step).normalize()


def close_position(trader, symbol: str, out=print) -> float:
    """Cancel the symbol's orders and buy back a short at market. Returns what is left."""
    for fn in (trader.cancel_all_algos, trader.cancel_all_orders):
        try:
            fn(symbol)
        except Exception as exc:
            out(f"  WARN cleanup: {exc}")
    amt = trader.positions().get(symbol, 0.0)
    if amt:
        f = trader.filters(symbol)
        try:
            trader.new_order(symbol=symbol, side="BUY" if amt < 0 else "SELL", type="MARKET",
                             quantity=f.qty(abs(amt)), reduceOnly="true",
                             newClientOrderId=f"pf-selftest-X{int(time.time()) % 100000}")
        except Exception as exc:
            out(f"  WARN closing {symbol}: {exc}")
        time.sleep(1)
        amt = trader.positions().get(symbol, 0.0)
    return amt


def run(trader: BinanceTrader, symbol: str, fill: bool, out=print, close_leftover: bool = False) -> bool:
    ok = True

    def step(name, fn):
        nonlocal ok
        try:
            res = fn()
            out(f"  OK   {name}" + (f": {res}" if res not in (None, "") else ""))
            return res
        except Exception as exc:
            ok = False
            out(f"  FAIL {name}: {exc}")
            return None

    out(f"selftest on {trader.base_url} with {symbol}")
    step("server time", lambda: trader.sync_time() or f"clock offset {trader.offset_ms} ms")
    dual = step("position mode", lambda: "hedge mode (switch to one-way!)" if trader.dual_side_position() else "one-way")
    if dual and "hedge" in dual:
        ok = False
    equity = None

    def read_equity():
        nonlocal equity
        acct = trader.account()
        equity = float(acct["totalMarginBalance"])
        coll = collateral(acct)
        if not any(a != "USDT" for a in coll):
            return f"equity {equity:,.2f} USDT"
        usdt = coll.get("USDT", 0.0)
        if usdt < -3000:
            out(f"  WARN USDT is {usdt:,.2f}: losses, fees and funding come out of USDT, and at about -5,000 Binance "
                f"auto-converts the other collateral at market; convert some of it to USDT first")
        return f"equity ${equity:,.2f} (" + ", ".join(f"{a} {v:,.2f}" for a, v in coll.items()) + ")"

    step("asset mode", lambda: "Multi-Assets (cross margin; BFUSD etc. count as margin)" if trader.multi_assets()
         else "Single-Asset (isolated margin, only USDT counts)")
    step("futures wallet", read_equity)
    if not diagnose(trader, equity, out):
        out("SOMETHING FAILED: fix the items above, then run the selftest again (no orders were sent)")
        return False
    f = step("symbol filters", lambda: trader.filters(symbol))
    if f is None:
        return False
    if fill:
        before = trader.positions().get(symbol, 0.0)
        if before and close_leftover:
            left = close_position(trader, symbol, out)
            out(f"  {'OK  ' if not left else 'FAIL'} closed the leftover {symbol} position {before}: left {left}")
            if left:
                return False
        elif before:
            out(f"  FAIL a {symbol} position ({before}) is already open, probably left by an earlier selftest. "
                f"Close it in the Binance app, or run the selftest again with --close-leftover")
            return False
    step("margin type, 1x", lambda: trader.prepare_symbol(symbol, 1))
    bid, ask = trader.book_top(symbol)
    qty = probe_qty(f, bid)
    tag = int(time.time()) % 100000
    far = f.price(ask * 1.03, up=True)
    step(f"place far limit sell {qty} @ {far}", lambda: trader.new_order(
        symbol=symbol, side="SELL", type="LIMIT", timeInForce="GTC", quantity=qty, price=far,
        newClientOrderId=f"pf-selftest-L{tag}")["status"])
    step("query it by client id", lambda: (trader.query_order(symbol, f"pf-selftest-L{tag}") or {}).get("status", "not found"))
    step("cancel it", lambda: (trader.cancel_order(symbol, f"pf-selftest-L{tag}") or {}).get("status"))
    stop_far = f.price(ask * 1.10, up=True)
    step(f"place algo STOP_MARKET (reduce-only) @ {stop_far}", lambda: trader.new_algo(
        symbol=symbol, side="BUY", type="STOP_MARKET", triggerPrice=stop_far, quantity=qty, reduceOnly="true",
        workingType="CONTRACT_PRICE", clientAlgoId=f"pf-selftest-A{tag}").get("algoStatus"))
    step("query it", lambda: algo_status(trader.query_algo(f"pf-selftest-A{tag}")))
    step("open conditional orders list it", lambda: expect_algos(trader, symbol, 1))
    step("cancel it", lambda: trader.cancel_algo(f"pf-selftest-A{tag}"))
    step("none left after cancel", lambda: expect_algos(trader, symbol, 0))
    if fill:
        try:
            ok = fill_test(trader, symbol, f, qty, bid, tag, step, out) and ok
        finally:
            left = trader.positions().get(symbol, 0.0)
            if left:  # never leave a test position behind, whatever failed above
                left = close_position(trader, symbol, out)
            out(f"  {'OK  ' if not left else 'FAIL'} position after close: {left}")
            ok = ok and not left
        step("fills are readable", lambda: f"{len(trader.user_trades(symbol, int(time.time() * 1000) - 600_000))} fills")
    out("ALL OK" if ok else "SOMETHING FAILED: do not run live until it passes")
    return ok


def fill_test(trader, symbol, f, qty, bid, tag, step, out) -> bool:
    """Open a minimum short, protect it like the bot does, then close it. False when the short did not open."""
    price = f.price(bid * 0.997, up=True)
    cid = f"pf-selftest-O{tag}"
    got = {}

    def open_short():
        got["res"] = trader.new_order(symbol=symbol, side="SELL", type="LIMIT", timeInForce="IOC", quantity=qty,
                                      price=price, newClientOrderId=cid)
        return f"{got['res'].get('status')}, filled {got['res'].get('executedQty')}"

    step(f"open a minimum short: IOC sell {qty} @ {price}", open_short)
    res = got.get("res") or {}
    filled = float(res.get("executedQty") or 0)
    if filled <= 0:
        out("  FAIL nothing filled; skipping the protection and close checks")
        return False
    entry = avg_fill_price(trader, symbol, res, cid)
    out(f"  {'OK  ' if entry else 'FAIL'} fill price read back: {entry}")
    if not entry:
        return False
    step("protect: STOP_MARKET closePosition +15%", lambda: trader.new_algo(
        symbol=symbol, side="BUY", type="STOP_MARKET", triggerPrice=f.price(entry * 1.15, up=True),
        closePosition="true", workingType="CONTRACT_PRICE", clientAlgoId=f"pf-selftest-S{tag}").get("algoStatus"))
    step("protect: TAKE_PROFIT_MARKET closePosition −15%", lambda: trader.new_algo(
        symbol=symbol, side="BUY", type="TAKE_PROFIT_MARKET", triggerPrice=f.price(entry * 0.85, up=False),
        closePosition="true", workingType="CONTRACT_PRICE", clientAlgoId=f"pf-selftest-T{tag}").get("algoStatus"))
    step("position shows up", lambda: trader.positions().get(symbol))
    step("both are listed", lambda: expect_algos(trader, symbol, 2))
    step("cancel protection", lambda: (trader.cancel_algo(f"pf-selftest-S{tag}"),
                                       trader.cancel_algo(f"pf-selftest-T{tag}")) and "")
    step("none left after cancel", lambda: expect_algos(trader, symbol, 0))
    step("close at market (reduce-only)", lambda: trader.new_order(
        symbol=symbol, side="BUY", type="MARKET", quantity=f.qty(filled), reduceOnly="true",
        newClientOrderId=f"pf-selftest-C{tag}")["status"])
    time.sleep(1)
    return True
