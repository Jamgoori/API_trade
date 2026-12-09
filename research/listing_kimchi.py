"""KRW listings by the kimchi premium at the open: does the live bot's same-coin check skip good trades? (README 54)

The live bot compares the KRW last price with the perp price when it first sees the listing's first trade and skips
the listing when KRW price / perp USD price is outside 1,100..1,800 ("price mismatch", meant to catch a different coin
with the same ticker). A big premium at the open trips the same check, as IOTX did on 2026-12-09 (about 3,000 KRW
per USD). The backtest never applied it.

Here: the first 1m KRW candle of each Upbit / Bithumb listing in results/listings.csv against the perp's 1m close at
that minute (ratio = KRW per USD of the coin, what the bot checks) and against Bithumb KRW-USDT at that hour
(premium). Trades as in listing_size.py (+30 min entry, TP −15% / stop +15% / 48h, 1m bars in the entry hour).
"""

import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests

import tp_grid as g
from listing_exit_grid import entries
from listing_offset_min import minutes
from listing_tp_runup import listing_frame
from short_study import load, pct

HERE = Path(__file__).resolve().parent
CACHE = HERE / "results" / "krw_open_prices.csv"
URL = {"upbit": "https://api.upbit.com", "bithumb": "https://api.bithumb.com"}
S = requests.Session()
S.headers["User-Agent"] = "research/0.1"


def get(base, path, params):
    for attempt in range(5):
        try:
            r = S.get(base + path, params=params, timeout=20)
            if r.status_code == 200 and isinstance(r.json(), list):
                return r.json()
        except (requests.RequestException, ValueError):
            pass
        time.sleep(1 + attempt)
    return []


def to_param(venue, t):
    return (t + pd.Timedelta(hours=9)).strftime("%Y-%m-%d %H:%M:%S") if venue == "bithumb" else t.strftime("%Y-%m-%dT%H:%M:%SZ")


def krw_open(venue, base, h0):
    """(first minute ms, its close, close at +30 min) of KRW-<base> in the two hours from the listing hour."""
    t = pd.Timestamp(h0 * 3_600_000, unit="ms", tz="UTC")
    rows = get(URL[venue], "/v1/candles/minutes/1", {"market": f"KRW-{base}", "count": 120,
                                                     "to": to_param(venue, t + pd.Timedelta(hours=2))})
    if not rows:
        return np.nan, np.nan, np.nan
    rows = sorted(rows, key=lambda r: r["candle_date_time_utc"])
    first = rows[0]
    ms = int(pd.Timestamp(first["candle_date_time_utc"], tz="UTC").timestamp() * 1000)
    t30 = h0 * 3_600_000 + 30 * 60_000
    later = [r for r in rows if pd.Timestamp(r["candle_date_time_utc"], tz="UTC").timestamp() * 1000 <= max(t30, ms)]
    return ms, float(first["trade_price"]), float(later[-1]["trade_price"])


def usdt_krw(h0):
    """KRW-USDT at the listing hour (Bithumb: Upbit's KRW-USDT history starts in 2025)."""
    t = pd.Timestamp((h0 + 1) * 3_600_000, unit="ms", tz="UTC")
    rows = get(URL["bithumb"], "/v1/candles/minutes/60", {"market": "KRW-USDT", "count": 1, "to": to_param("bithumb", t)})
    return float(rows[0]["trade_price"]) if rows else np.nan


def prices(lst):
    if CACHE.exists():
        return pd.read_csv(CACHE)
    ls = pd.read_csv(HERE / "results" / "listings.csv", parse_dates=["listed"])
    ls["h0"] = ((ls.listed - pd.Timestamp(0, tz="UTC")) // pd.Timedelta(hours=1)).astype(int)
    base_of = {(r.perp, r.h0): r.base for r in ls.itertuples()}
    out = []
    for r in lst.itertuples():
        if r.venue not in URL:
            continue
        base = base_of[(r.sym, int(r.h0))]
        ms, px, px30 = krw_open(r.venue, base, int(r.h0))
        out.append({"sym": r.sym, "h0": int(r.h0), "venue": r.venue, "base": base, "first_ms": ms, "krw_first": px,
                    "krw_30": px30, "usdtkrw": usdt_krw(int(r.h0))})
        time.sleep(0.15)
        print(out[-1], flush=True)
    d = pd.DataFrame(out)
    d.to_csv(CACHE, index=False)
    return d


def perp_close(sym, ms):
    if np.isnan(ms):
        return np.nan
    b = minutes(sym, pd.Timestamp(int(ms), unit="ms").strftime("%Y-%m-%d"))
    if b is None or int(ms) not in b.index:
        return np.nan
    mult = 1_000_000 if sym.startswith("1000000") else 1000 if sym.startswith("1000") else 1
    return float(b.at[int(ms), "close"]) / mult


def listing_returns(syms, rows, rests):
    """listing_size.listing_trades, but per row (nan where the coin was still held or data is missing)."""
    idx = [i for i, x in enumerate(rows) if x is not None]
    P = g.Paths(syms, pd.DataFrame([rows[i] for i in idx]), g.MAX_H)
    ret, j, _why, _mtm = P.outcome(0.15, 0.15, 2)
    out, free = np.full(len(rows), np.nan), {}
    for n in np.argsort(P.entry_h, kind="stable"):
        i = idx[n]
        p0 = rows[i]["entry_px"] * (1 - g.SLIP)
        hl = rests[i] / p0
        s_hit, t_hit = np.flatnonzero(hl[:, 0] >= 1.15), np.flatnonzero(hl[:, 1] <= 0.85)
        js = s_hit[0] if len(s_hit) else 10**9
        jt = t_hit[0] if len(t_hit) else 10**9
        r, jj = ret[n], j[n]
        if js <= jt and js < 10**9:
            x = 1.15 * (1 + g.STOP_SLIP)
            r, jj = (1 - x) - g.FEE - g.FEE * x, 0
        elif jt < 10**9:
            r, jj = 0.15 - g.FEE - g.MAKER * 0.85, 0
        sym, eh = rows[i]["sym"], int(P.entry_h[n])
        if np.isnan(r) or free.get(sym, -1) >= eh:
            continue
        free[sym] = eh + int(jj)
        out[i] = r
    return out


def main() -> None:
    syms = load()
    lst = listing_frame(syms)
    lst["h0"] = lst.entry_h - 1
    d = prices(lst)
    d["perp_usd"] = [perp_close(r.sym, r.first_ms) for r in d.itertuples()]
    d["ratio"] = d.krw_first / d.perp_usd
    d["premium"] = d.ratio / d.usdtkrw - 1
    rows, rests = entries(syms, lst)
    out = ["## KRW listings by the kimchi premium at the first trade (+30 min entry, TP −15% / stop +15% / 48h)\n",
           "ratio = KRW price of the first 1m candle / perp USD price at that minute (the live bot's check skips "
           "outside 1,100..1,800); premium = ratio / Bithumb KRW-USDT − 1.\n"]
    for slip, ss in ((0.001, 0.005), (0.003, 0.01)):
        g.SLIP, g.STOP_SLIP = slip, ss
        ret = listing_returns(syms, rows, rests)
        key = {(r.sym, int(r.h0)): ret[i] for i, r in enumerate(lst.itertuples())}
        d["ret"] = [key.get((r.sym, int(r.h0)), np.nan) for r in d.itertuples()]
        x = d[d.ret.notna() & d.ratio.notna()]
        out += [f"### Slippage {slip:.1%}: {len(x)} KRW listings with prices and a trade\n",
                "| group | trades | per trade | win | worst | upbit / bithumb |", "|---|---|---|---|---|---|"]

        def line(lab, m):
            y = x[m]
            if not len(y):
                return
            u, b = y[y.venue == "upbit"].ret, y[y.venue == "bithumb"].ret
            out.append(f"| {lab} | {len(y)} | {pct(y.ret.mean())} | {np.mean(y.ret > 0):.0%} | {pct(y.ret.min(), 0)} | "
                       f"{pct(u.mean()) if len(u) else '-'} ({len(u)}) / {pct(b.mean()) if len(b) else '-'} ({len(b)}) |")

        line("all", x.ret.notna())
        line("**bot takes (ratio 1,100..1,800)**", x.ratio.between(1100, 1800))
        line("**bot skips (ratio > 1,800)**", x.ratio > 1800)
        line("bot skips (ratio < 1,100)", x.ratio < 1100)
        for lo, hi in ((-1, 0.05), (0.05, 0.15), (0.15, 0.30), (0.30, 0.60), (0.60, 99)):
            line(f"premium {lo:+.0%}..{hi:+.0%}" if hi < 99 else f"premium {lo:+.0%} or more", x.premium.between(lo, hi, "left"))
        out.append("")
        if slip == 0.001:
            print("\n".join(out), flush=True)
    g.SLIP, g.STOP_SLIP = 0.001, 0.005
    big = d[d.ratio > 1800].sort_values("h0")
    out += ["### Listings the bot's check would skip (ratio > 1,800)\n", "| listing (UTC) | venue | coin | ratio | premium | return (0.3%) |",
            "|---|---|---|---|---|---|"]
    for r in big.itertuples():
        out.append(f"| {pd.Timestamp(r.h0 * 3_600_000, unit='ms'):%Y-%m-%d %H:00} | {r.venue} | {r.base} | {r.ratio:,.0f} | "
                   f"{pct(r.premium, 0)} | {pct(r.ret) if not np.isnan(r.ret) else '-'} |")
    (HERE / "results" / "listing_kimchi.md").write_text("\n".join(out) + "\n")
    print("\n".join(out[-len(big) - 3:]))


if __name__ == "__main__":
    main()
