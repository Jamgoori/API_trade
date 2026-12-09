"""Listing shorts at a bigger size than the main rule: 12% (now) / 15 / 18 / 20 / 25% of equity (README 52).

Main rule as in STRATEGY.md (L/S 1.5-3.0: 8% / 12%, fallback take-profit), listing shorts with the live entry
(floored first-trading hour + 30 min, or 1 min after a later opening; 1m bars inside the entry hour, see
listing_exit_grid.py), TP −15% / stop +15% / 48h. 90% total cap, $10k, marked daily.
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
from listing_tp_runup import listing_frame
from ls_tiered import WINDOWS
from majors_down import tp_rows
from short_study import H_DAY, load, pct, volume_ranks
from size_scale import run
from stop_and_hold import load_signals
from wick_filter import day_shape

HERE = Path(__file__).resolve().parent
SIZES = (0.12, 0.15, 0.18, 0.20, 0.25)


def listing_trades(syms, rows, rests):
    """One trade per listing (a coin already shorted and still open is skipped), with the 1m first-hour exits."""
    idx = [i for i, x in enumerate(rows) if x is not None]
    frame = pd.DataFrame([rows[i] for i in idx])
    P = g.Paths(syms, frame, g.MAX_H)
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
        out.append({"sym": sym, "entry_h": eh, "exit_h": eh + int(jj), "ret": float(r), "mtm": m.copy(), "frac": 0.12})
    return out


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
    rows, rests = entries(syms, lst)
    out = ["## Listing shorts at a bigger size (main 8% / 12% as now, 90% cap, $10k, marked daily)\n",
           "Per cell: final equity (max drawdown; yearly growth).\n"]
    for slip, ss in ((0.001, 0.005), (0.003, 0.01)):
        g.SLIP, g.STOP_SLIP = slip, ss
        m, _ = variant(syms, sig, 0.005, 1, True, slip)
        tp = tp_rows(m, syms, slip)
        ls_of = {(r.sym, int(e)): r.ls for r, e in zip(m.itertuples(), m.entry_h)}
        main = [{"sym": t[1], "entry_h": t[2], "exit_h": t[3], "ret": t[4], "mtm": t[5],
                 "frac": 0.12 if ls_of[(t[1], t[2])] > 2.0 else 0.08} for t in trades_with_tp("main", m, syms, tp)]
        lt = listing_trades(syms, rows, rests)
        mr, lr = np.array([t["ret"] for t in main]), np.array([t["ret"] for t in lt])
        out += [f"### Slippage {slip:.1%}\n",
                f"Per trade: main {pct(mr.mean())} (sd {pct(mr.std(), 0)}, worst {pct(mr.min(), 0)}, {len(mr)}), "
                f"listing {pct(lr.mean())} (sd {pct(lr.std(), 0)}, worst {pct(lr.min(), 0)}, {len(lr)})\n",
                "| listing size | " + " | ".join(WINDOWS) + " |", "|---|" + "---|" * len(WINDOWS)]
        mb = by_day(main)
        for size in SIZES:
            lb = {d: sorted([dict(t, frac=size) for t in ts], key=lambda t: t["entry_h"]) for d, ts in by_day(lt).items()}
            cells = []
            for a0, b0 in WINDOWS.values():
                pa = int(pd.Timestamp(a0).timestamp() // 86400)
                pb = min(int(pd.Timestamp(b0).timestamp() // 86400), last)
                fin, dd, _deep, _wt = run(mb, lb, pa, pb, 1.0, 0.9)
                yrs = (pb - pa + 1) / 365.25
                cells.append(f"${fin:,.0f} ({pct(dd, 0)}; {pct((fin / 10000) ** (1 / yrs) - 1, 0)}/yr)")
            out.append(f"| {size:.0%}{' (now)' if size == 0.12 else ''} | " + " | ".join(cells) + " |")
            print(out[-1], flush=True)
        out.append("")
    g.SLIP, g.STOP_SLIP = 0.001, 0.005
    (HERE / "results" / "listing_size.md").write_text("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
