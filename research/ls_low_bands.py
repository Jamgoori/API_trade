"""Main-rule shorts by long/short account ratio, including the bands below the 1.5 entry threshold, with today's
exits and filters (majors -3..+7%, wick <= 30%, funding floors, +0.5% limit / 10:00 IOC, fallback take-profit,
TP -15% / stop +15% / 48h), 2024-01 to the end of November 2026, slippage 0.3%. Per signal, no portfolio."""

from pathlib import Path

import numpy as np
import pandas as pd

import tp_grid as g
from fallback_tp import trades_with_tp
from funding_filter import funding_at_entry, skip_rule
from limit_entry import variant
from majors_down import tp_rows
from nov_extend import extended
from short_study import H_DAY, pct, volume_ranks
from stop_and_hold import load_signals
from wick_filter import day_shape

BANDS = ((0, 0.7), (0.7, 1.0), (1.0, 1.25), (1.25, 1.5), (1.5, 2.0), (2.0, 3.0), (3.0, 99))


def main():
    syms = extended("2026-11-29")
    d0, ranks, _ = volume_ranks(syms)
    end_h = max(s.t0 + s.n for s in syms.values())
    da = int(pd.Timestamp("2024-01-01").timestamp() // 86400)
    base = load_signals(syms, ranks, da, end_h // H_DAY - 3)
    base["retrace"] = [day_shape(syms[r.sym], r.day)[1] for r in base.itertuples()]
    base["skipf"] = [skip_rule(*funding_at_entry(syms[r.sym], (r.day + 1) * H_DAY)) for r in base.itertuples()]
    base = base[base.ls.notna() & (base.majors <= 0.07) & (base.majors >= -0.03) & (base.retrace <= 0.30)
                & ~base.skipf].reset_index(drop=True)
    g.SLIP, g.STOP_SLIP = 0.003, 0.01
    m, _ = variant(syms, base, 0.005, 1, True, 0.003)
    mt = trades_with_tp("main", m, syms, tp_rows(m, syms, 0.003))
    ls_of = {(r.sym, int(e)): r.ls for r, e in zip(m.itertuples(), m.entry_h)}
    yr = lambda h: pd.Timestamp(h * 3600, unit="s").year
    out = ["## Main-rule shorts by long/short account ratio, 2024-01 to 2026-11 (today's exits and filters, "
           "slippage 0.3%, per signal)\n", "| ratio | 2024 | 2025 | 2026 | all, win |", "|---|---|---|---|---|"]
    for lo, hi in BANDS:
        rs = [(t[4], yr(t[2])) for t in mt if lo < ls_of[(t[1], t[2])] <= hi]
        cell = lambda y: (f"{pct(np.mean([r for r, yy in rs if yy == y]))} ({sum(yy == y for _, yy in rs)})"
                          if any(yy == y for _, yy in rs) else "—")
        out.append(f"| {lo}~{'' if hi == 99 else hi} | {cell(2024)} | {cell(2025)} | {cell(2026)} | "
                   f"{pct(np.mean([r for r, _ in rs]))} ({len(rs)}), {np.mean([r > 0 for r, _ in rs]):.0%} |")
        print(out[-1], flush=True)
    (Path(__file__).resolve().parent / "results" / "ls_low_bands.md").write_text("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
