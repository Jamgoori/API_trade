"""Listing short size by the kimchi premium at the first trade, in the whole strategy (README 56).

Main rule as in STRATEGY.md (L/S 1.5-3.0: 8% / 12%, fallback take-profit) + listing shorts at 19% (+30 min entry,
TP −15% / stop +15% / 48h, 1m bars in the entry hour), 90% total cap, $10k, marked daily. Listings without a KRW
price at the open (Binance spot listings, missing candles) keep 19%. Premium and ratio from listing_kimchi.py.
"""

from pathlib import Path

import numpy as np
import pandas as pd

import tp_grid as g
from entry_priority import by_day
from fallback_tp import trades_with_tp
from funding_filter import funding_at_entry, skip_rule
from limit_entry import variant
from listing_exit_grid import entries
from listing_kimchi import perp_close, prices
from listing_tp_runup import listing_frame
from ls_tiered import WINDOWS
from majors_down import tp_rows
from short_study import H_DAY, load, pct, volume_ranks
from size_scale import run
from stop_and_hold import load_signals
from wick_filter import day_shape

HERE = Path(__file__).resolve().parent
BASE = 0.19


def listing_trades(syms, rows, rests):
    """listing_size.listing_trades with the row index kept."""
    idx = [i for i, x in enumerate(rows) if x is not None]
    P = g.Paths(syms, pd.DataFrame([rows[i] for i in idx]), g.MAX_H)
    ret, j, why, mtm = P.outcome(0.15, 0.15, 2)
    out, free = [], {}
    for n in np.argsort(P.entry_h, kind="stable"):
        i = idx[n]
        p0 = rows[i]["entry_px"] * (1 - g.SLIP)
        hl = rests[i] / p0
        s_hit, t_hit = np.flatnonzero(hl[:, 0] >= 1.15), np.flatnonzero(hl[:, 1] <= 0.85)
        js = s_hit[0] if len(s_hit) else 10**9
        jt = t_hit[0] if len(t_hit) else 10**9
        r, jj, m = ret[n], j[n], mtm[n]
        if js <= jt and js < 10**9:
            x = 1.15 * (1 + g.STOP_SLIP)
            r, jj = (1 - x) - g.FEE - g.FEE * x, 0
        elif jt < 10**9:
            r, jj = 0.15 - g.FEE - g.MAKER * 0.85, 0
        if np.isnan(r):
            continue
        sym, eh = rows[i]["sym"], int(P.entry_h[n])
        if free.get(sym, -1) >= eh:
            continue
        free[sym] = eh + int(jj)
        out.append({"i": i, "sym": sym, "entry_h": eh, "exit_h": eh + int(jj), "ret": float(r), "mtm": m.copy()})
    return out


def rule(skip, boost_lo, boost_hi, boost):
    """frac(premium, ratio): None = skip."""
    def f(prem, ratio):
        if np.isnan(prem):
            return BASE
        if skip == "ratio" and not 1100 <= ratio <= 1800:
            return None
        if skip == "premium" and prem > 0.30:
            return None
        if boost_lo <= prem < boost_hi:
            return BASE * boost
        return BASE
    return f


RULES = {
    "all listings 19% (backtest so far)": rule(None, 0, 0, 1),
    "**live now: skip ratio > 1,800, 19%**": rule("ratio", 0, 0, 1),
    "live + premium +10..30% ×1.25 (24%)": rule("ratio", 0.10, 0.30, 1.25),
    "live + premium +10..30% ×1.5 (28.5%)": rule("ratio", 0.10, 0.30, 1.5),
    "live + premium +10..30% ×2 (38%)": rule("ratio", 0.10, 0.30, 2.0),
    "live + premium +15..30% ×1.5": rule("ratio", 0.15, 0.30, 1.5),
    "skip premium > +30% instead, +10..30% ×1.5": rule("premium", 0.10, 0.30, 1.5),
    "skip premium > +30% instead, 19%": rule("premium", 0, 0, 1),
}


def main() -> None:
    syms = load()
    d0, ranks, _ = volume_ranks(syms)
    last = max(s.t0 + s.n for s in syms.values()) // H_DAY - 1
    da = int(pd.Timestamp("2024-01-01").timestamp() // 86400)
    sig = load_signals(syms, ranks, da, last)
    sig["retrace"] = [day_shape(syms[r.sym], r.day)[1] for r in sig.itertuples()]
    sig["skipf"] = [skip_rule(*funding_at_entry(syms[r.sym], (r.day + 1) * H_DAY)) for r in sig.itertuples()]
    sig = sig[(sig.ls > 1.5) & (sig.ls <= 3.0) & (sig.majors <= 0.07) & (sig.majors >= -0.03) & (sig.retrace <= 0.30)
              & ~sig.skipf].reset_index(drop=True)
    lst = listing_frame(syms)
    lst["h0"] = lst.entry_h - 1
    pr = prices(lst)
    pr["perp_usd"] = [perp_close(r.sym, r.first_ms) for r in pr.itertuples()]
    pr["ratio"] = pr.krw_first / pr.perp_usd
    pr["premium"] = pr.ratio / pr.usdtkrw - 1
    by_key = {(r.sym, int(r.h0)): (r.premium, r.ratio) for r in pr.itertuples()}
    keys = [(r.sym, int(r.h0)) for r in lst.itertuples()]
    rows, rests = entries(syms, lst)
    out = ["## Listing size by the kimchi premium at the first trade (main 8% / 12% + listing, 90% cap, $10k)\n",
           "Per cell: final equity (max drawdown). Listings without a KRW price at the open keep 19%.\n"]
    for slip, ss in ((0.001, 0.005), (0.003, 0.01)):
        g.SLIP, g.STOP_SLIP = slip, ss
        m, _ = variant(syms, sig, 0.005, 1, True, slip)
        tp = tp_rows(m, syms, slip)
        ls_of = {(r.sym, int(e)): r.ls for r, e in zip(m.itertuples(), m.entry_h)}
        main_t = [{"sym": t[1], "entry_h": t[2], "exit_h": t[3], "ret": t[4], "mtm": t[5],
                   "frac": 0.12 if ls_of[(t[1], t[2])] > 2.0 else 0.08} for t in trades_with_tp("main", m, syms, tp)]
        mb = by_day(main_t)
        lt = listing_trades(syms, rows, rests)
        out += [f"### Slippage {slip:.1%}\n", "| rule | listing trades | per listing trade | " + " | ".join(WINDOWS) + " |",
                "|---|---|---|" + "---|" * len(WINDOWS)]
        for label, f in RULES.items():
            sel = []
            for t in lt:
                prem, ratio = by_key.get(keys[t["i"]], (np.nan, np.nan))
                fr = f(prem, ratio)
                if fr is not None:
                    sel.append({k: v for k, v in t.items() if k != "i"} | {"frac": fr})
            lb = {dd: sorted(ts, key=lambda t: t["entry_h"]) for dd, ts in by_day(sel).items()}
            cells = []
            for a0, b0 in WINDOWS.values():
                pa = int(pd.Timestamp(a0).timestamp() // 86400)
                pb = min(int(pd.Timestamp(b0).timestamp() // 86400), last)
                fin, dd, _deep, _wt = run(mb, lb, pa, pb, 1.0, 0.9)
                cells.append(f"${fin:,.0f} ({pct(dd, 0)})")
            rr = np.array([t["ret"] for t in sel])
            out.append(f"| {label} | {len(sel)} | {pct(rr.mean())} | " + " | ".join(cells) + " |")
            print(out[-1], flush=True)
        out.append("")
    g.SLIP, g.STOP_SLIP = 0.001, 0.005
    (HERE / "results" / "listing_kimchi_size.md").write_text("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
