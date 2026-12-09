"""Bigger positions: every size × 1.1 / 1.3 / 1.5 / 2 (README 51).

Binance only takes whole-number leverage, so "1.3x" means notional × 1.3 per signal. Two ways to cap the total:
- cap 90% of equity in notional (still possible at 1x leverage): more days hit the cap;
- cap scaled with the size (90% × scale), which needs 2x leverage on the exchange once it passes 100%.
Main rule as in STRATEGY.md (L/S 1.5-3.0: 8% / 12%, fallback take-profit) + listing sleeve 12%, $10k, marked daily.
The live drawdown brakes (size × 2/3 below −25%, stop at −35%) are not simulated; the drawdown column shows how
close each size gets to them.
"""

from pathlib import Path

import numpy as np
import pandas as pd

import tp_grid as g
from combined import sleeve_trades
from entry_priority import by_day
from fallback_tp import trades_with_tp
from funding_filter import funding_at_entry, skip_rule
from limit_entry import variant
from ls_tiered import WINDOWS
from majors_down import tp_rows
from short_study import H_DAY, load, pct, volume_ranks
from stop_and_hold import load_signals
from wick_filter import day_shape

HERE = Path(__file__).resolve().parent
SCALES = (1.0, 1.1, 1.3, 1.5, 2.0)


def run(mb, lb, day_a, day_b, scale, cap):
    cash, open_, curve = 1.0, [], []

    def val(p, d):
        if p["exit_day"] <= d:
            return p["ret"]
        k = d - p["entry_day"]
        return p["mtm"][k] if 0 <= k < len(p["mtm"]) and not np.isnan(p["mtm"][k]) else 0.0

    worst_trade = 0.0
    for day in range(day_a, day_b + 1):
        keep = []
        for p in open_:
            if p["exit_day"] < day:
                cash += p["m"] * (1 + p["ret"])
            else:
                keep.append(p)
        open_ = keep
        equity = cash + sum(p["m"] * (1 + val(p, day - 1)) for p in open_)
        for t in sorted(mb.get(day, []), key=lambda t: t["sym"]) + lb.get(day, []):
            m = equity * t["frac"] * scale
            if sum(p["m"] for p in open_) + m > cap * equity * (1 + 1e-9) or any(p["sym"] == t["sym"] for p in open_):
                continue
            cash -= m
            worst_trade = min(worst_trade, t["frac"] * scale * t["ret"])
            open_.append({"m": m, "sym": t["sym"], "ret": t["ret"], "mtm": t["mtm"], "entry_day": t["entry_h"] // H_DAY,
                          "exit_day": t["exit_h"] // H_DAY})
        curve.append(cash + sum(p["m"] * (1 + val(p, day)) for p in open_))
    eq = np.array(curve)
    dd = eq / np.maximum.accumulate(eq) - 1
    return eq[-1] * 10_000, float(dd.min()), float(np.mean(dd <= -0.25)), worst_trade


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
    ls = pd.read_csv(HERE / "results" / "listings.csv", parse_dates=["listed"])
    lh = (ls.listed - pd.Timestamp(0, tz="UTC")) // pd.Timedelta(hours=1)
    lst = pd.DataFrame({"sym": ls.perp, "entry_h": lh.astype(int) + 1})
    lst = lst[[s in syms and syms[s].t0 <= h < syms[s].t0 + syms[s].n for s, h in zip(lst.sym, lst.entry_h)]]
    lst["day"] = lst.entry_h // H_DAY - 1
    out = ["## Bigger positions: size × scale (main + listing, $10k, marked daily)\n",
           "Per cell: final equity (max drawdown, share of days at −25% or worse). The live bot cuts size below −25% "
           "and stops at −35%; that is not simulated.\n"]
    for slip, ss in ((0.001, 0.005), (0.003, 0.01)):
        g.SLIP, g.STOP_SLIP = slip, ss
        m, _ = variant(syms, sig, 0.005, 1, True, slip)
        tp = tp_rows(m, syms, slip)
        ls_of = {(r.sym, int(e)): r.ls for r, e in zip(m.itertuples(), m.entry_h)}
        main = [{"sym": t[1], "entry_h": t[2], "exit_h": t[3], "ret": t[4], "mtm": t[5],
                 "frac": 0.12 if ls_of[(t[1], t[2])] > 2.0 else 0.08} for t in trades_with_tp("main", m, syms, tp)]
        listing = [{"sym": t[1], "entry_h": t[2], "exit_h": t[3], "ret": t[4], "mtm": t[5], "frac": 0.12}
                   for t in sleeve_trades("listing", lst, syms, 0.15, 0.15, 2, False)]
        mb = by_day(main)
        lb = {d: sorted(ts, key=lambda t: t["entry_h"]) for d, ts in by_day(listing).items()}
        out += [f"### Slippage {slip:.1%}\n", "| size | total cap | exchange leverage | " + " | ".join(WINDOWS) + " | worst single trade |",
                "|---|---|---|" + "---|" * len(WINDOWS) + "---|"]
        for scale in SCALES:
            caps = [(0.9, "1x")] + ([(0.9 * scale, "1x" if 0.9 * scale <= 1.0 else "2x")] if scale > 1.0 else [])
            for cap, lev in caps:
                cells, worst = [], 0.0
                for a0, b0 in WINDOWS.values():
                    pa = int(pd.Timestamp(a0).timestamp() // 86400)
                    pb = min(int(pd.Timestamp(b0).timestamp() // 86400), last)
                    fin, dd, deep, wt = run(mb, lb, pa, pb, scale, cap)
                    worst = min(worst, wt)
                    yrs = (pb - pa + 1) / 365.25
                    cells.append(f"${fin:,.0f} ({pct(dd, 0)}, {deep:.0%}; {pct((fin / 10000) ** (1 / yrs) - 1, 0)}/yr)")
                out.append(f"| ×{scale:g}{' (now)' if scale == 1.0 else ''} | {cap:.0%} | {lev} | " + " | ".join(cells)
                           + f" | {pct(worst)} of equity |")
                print(out[-1], flush=True)
        out.append("")
    g.SLIP, g.STOP_SLIP = 0.001, 0.005
    (HERE / "results" / "size_scale.md").write_text("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
