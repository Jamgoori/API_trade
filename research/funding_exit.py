"""Close a short just before a funding settlement that charges it heavily (rate <= threshold per 4h), instead of
holding to TP / stop / 48h? Listing shorts and main shorts (current rules), slippage 0.3%."""

from pathlib import Path

import numpy as np
import pandas as pd

import tp_grid as g
from funding_filter import funding_at_entry, skip_rule
from limit_entry import variant
from listing_tp_runup import listing_frame
from short_study import H_DAY, load, pct, volume_ranks
from stop_and_hold import load_signals
from wick_filter import day_shape

FEE = 0.0005


def interval_h(s, i):
    """Hours since the previous settlement (4 when unknown)."""
    prev = np.flatnonzero(s.fund[max(0, i - 9):i] != 0)
    return 9 - prev[-1] if len(prev) else 4


def alt(rows, syms, ret, j, th):
    """Return per row if the short closes at the open of the hour before a settlement charging <= th per 4h."""
    out, hit = ret.copy(), np.zeros(len(rows), bool)
    for k, r in enumerate(rows.itertuples()):
        if np.isnan(ret[k]):
            continue
        s = syms[r.sym]
        i0 = int(r.entry_h) - s.t0
        p0 = (getattr(r, "entry_px", np.nan) if not np.isnan(getattr(r, "entry_px", np.nan)) else s.open[i0]) * (1 - g.SLIP)
        for h in range(1, int(j[k]) + 1):          # settlements while the trade is open
            i = i0 + h
            if i >= s.n:
                break
            f = s.fund[i]
            if f != 0 and f * 4 / interval_h(s, i) <= th:
                px = s.close[i - 1] * (1 + g.SLIP)       # bought back in the last minutes before the settlement
                got = s.fund[i0 + 1:i].sum()             # funding up to then (negative = the short paid)
                out[k] = (1 - px / p0) + got - FEE - FEE * px / p0
                hit[k] = True
                break
    return out, hit


def main():
    g.SLIP, g.STOP_SLIP = 0.003, 0.01
    syms = load()
    lst = listing_frame(syms)
    d0, ranks, _ = volume_ranks(syms)
    last = max(s.t0 + s.n for s in syms.values()) // H_DAY - 3
    sig = load_signals(syms, ranks, int(pd.Timestamp("2024-01-01").timestamp() // 86400), last)
    sig["retrace"] = [day_shape(syms[r.sym], r.day)[1] for r in sig.itertuples()]
    sig["skipf"] = [skip_rule(*funding_at_entry(syms[r.sym], (r.day + 1) * H_DAY)) for r in sig.itertuples()]
    sig = sig[(sig.ls > 1.5) & (sig.ls <= 3.0) & (sig.majors <= 0.07) & (sig.majors >= -0.03) & (sig.retrace <= 0.30)
              & ~sig.skipf].reset_index(drop=True)
    m, _ = variant(syms, sig, 0.005, 1, True, 0.003)
    out = ["## Close before a heavy negative funding settlement (slippage 0.3%)\n",
           "| sleeve | threshold per 4h | trades hit | hold: their average | close: their average | all trades hold → close |",
           "|---|---|---|---|---|---|"]
    for name, rows in (("listing", lst), ("main", m)):
        P = g.Paths(syms, rows, g.MAX_H)
        ret, j, why = P.outcome(0.15, 0.15, 2)[:3]
        for th in (-0.005, -0.01, -0.015, -0.02):
            a, hit = alt(rows, syms, ret, j, th)
            ok = ~np.isnan(ret)
            out.append(f"| {name} | {pct(th, 1)} | {hit.sum()} | {pct(ret[hit].mean()) if hit.any() else '—'} | "
                       f"{pct(a[hit].mean()) if hit.any() else '—'} | {pct(ret[ok].mean())} → {pct(a[ok].mean())} |")
            print(out[-1], flush=True)
    (Path(__file__).resolve().parent / "results" / "funding_exit.md").write_text("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
