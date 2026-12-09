"""KRW listings that opened with an overheated kimchi premium: short later, once the premium has come down? (README 55)

Listings whose first-trade premium (listing_kimchi.py) was above +30% or whose KRW / perp ratio was above 1,800
(the ones the live bot skips). From the listing hour on, the premium is read at each hourly close (KRW 60m candle
close / (perp close × KRW-USDT at the listing)) and the short opens at the next hour's open once it is at or below
the target. TP −15% / stop +15% / 48h, slippage 0.3% (stop 1%). Compared with shorting all of them at +30 min.
"""

import time
from pathlib import Path

import numpy as np
import pandas as pd

import tp_grid as g
from listing_exit_grid import entries
from listing_kimchi import URL, get, listing_returns, perp_close, prices, to_param
from listing_tp_runup import listing_frame
from short_study import load, pct

HERE = Path(__file__).resolve().parent
TARGETS = (0.30, 0.20, 0.10, 0.05)
WAIT_H = 72


def krw_hourly(venue, base, h0):
    t = pd.Timestamp((h0 + WAIT_H) * 3_600_000, unit="ms", tz="UTC")
    rows = get(URL[venue], "/v1/candles/minutes/60", {"market": f"KRW-{base}", "count": WAIT_H, "to": to_param(venue, t)})
    out = {}
    for r in rows:
        h = int(pd.Timestamp(r["candle_date_time_utc"], tz="UTC").timestamp() // 3600)
        out[h] = float(r["trade_price"])
    return out


def main() -> None:
    syms = load()
    lst = listing_frame(syms)
    lst["h0"] = lst.entry_h - 1
    d = prices(lst)
    d["perp_usd"] = [perp_close(r.sym, r.first_ms) for r in d.itertuples()]
    d["ratio"] = d.krw_first / d.perp_usd
    d["premium"] = d.ratio / d.usdtkrw - 1
    g.SLIP, g.STOP_SLIP = 0.003, 0.01
    rows, rests = entries(syms, lst)
    ret = listing_returns(syms, rows, rests)
    key = {(r.sym, int(r.h0)): ret[i] for i, r in enumerate(lst.itertuples())}
    d["ret_now"] = [key.get((r.sym, int(r.h0)), np.nan) for r in d.itertuples()]
    hot = d[(d.premium > 0.30) | (d.ratio > 1800)].reset_index(drop=True)
    paths = []
    for r in hot.itertuples():
        kh = krw_hourly(r.venue, r.base, int(r.h0))
        s = syms[r.sym]
        mult = 1_000_000 if r.sym.startswith("1000000") else 1000 if r.sym.startswith("1000") else 1
        prem = {}
        for h, krw in kh.items():
            i = h - s.t0
            if 0 <= i < s.n and h - r.h0 < WAIT_H:
                prem[h - int(r.h0)] = krw / (s.close[i] / mult * r.usdtkrw) - 1
        paths.append(prem)
        time.sleep(0.15)
    out = ["## Overheated KRW listings: short once the kimchi premium has come down (slippage 0.3%)\n",
           f"{len(hot)} listings opened above +30% premium or above 1,800 KRW per USD (the live bot skips the latter). "
           "Premium read at hourly closes for 72h; short at the next hour's open once it is at or below the target.\n",
           "| listing | venue | coin | premium at open | +30 min short (now) | " +
           " | ".join(f"first ≤{t:+.0%}: hour / return" for t in TARGETS) + " |",
           "|---|---|---|---|---|" + "---|" * len(TARGETS)]
    res = {t: [] for t in TARGETS}
    for r, prem in zip(hot.itertuples(), paths):
        cells = []
        for t in TARGETS:
            hit = sorted(k for k, p in prem.items() if p <= t and k >= 0)
            if not hit:
                cells.append("never"); res[t].append(np.nan); continue
            k = hit[0]
            P = g.Paths(syms, pd.DataFrame([{"sym": r.sym, "entry_h": int(r.h0) + k + 1, "day": int(r.h0 + k) // 24}]),
                        g.MAX_H)
            rr, _j, _w, _m = P.outcome(0.15, 0.15, 2)
            res[t].append(float(rr[0]))
            cells.append(f"{k + 1}h / {pct(rr[0]) if not np.isnan(rr[0]) else '-'}")
        out.append(f"| {pd.Timestamp(r.h0 * 3_600_000, unit='ms'):%Y-%m-%d} | {r.venue} | {r.base} | {pct(r.premium, 0)} | "
                   f"{pct(r.ret_now) if not np.isnan(r.ret_now) else '-'} | " + " | ".join(cells) + " |")
    now = hot.ret_now.to_numpy()
    out += ["", "| entry | trades | per trade | win |", "|---|---|---|---|",
            f"| +30 min (as the backtest; the live bot skips ratio > 1,800) | {np.sum(~np.isnan(now))} | "
            f"{pct(np.nanmean(now))} | {np.nanmean(now[~np.isnan(now)] > 0):.0%} |"]
    for t in TARGETS:
        a = np.array(res[t])
        ok = ~np.isnan(a)
        out.append(f"| first hourly premium ≤ {t:+.0%} | {ok.sum()} | {pct(a[ok].mean()) if ok.any() else '-'} | "
                   f"{np.mean(a[ok] > 0):.0%} |" if ok.any() else f"| first hourly premium ≤ {t:+.0%} | 0 | - | - |")
    g.SLIP, g.STOP_SLIP = 0.001, 0.005
    (HERE / "results" / "listing_kimchi_wait.md").write_text("\n".join(out) + "\n")
    print("\n".join(out))


if __name__ == "__main__":
    main()
