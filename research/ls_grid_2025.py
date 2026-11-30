"""Long/short ratio rules from 2025-01 to the end of November 2026: entry threshold x size of the weak band
(threshold..2.0) x upper cap, in the whole strategy as it runs now (fallback take-profit, listing shorts at 12%,
no second short on a coin within 72h). Each threshold/cap is simulated on its own (stops drop coins)."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

import tp_grid as g
from combined import sleeve_trades
from fallback_tp import trades_with_tp
from funding_filter import funding_at_entry, skip_rule
from limit_entry import variant
from listing_tp_runup import listing_frame
from ls_tiered import portfolio_w
from majors_down import tp_rows
from nov_extend import extended
from reentry_cooldown import cooldown
from short_study import H_DAY, pct, volume_ranks
from stop_and_hold import load_signals
from wick_filter import day_shape

HERE = Path(__file__).resolve().parent
LAST = sys.argv[1] if len(sys.argv) > 1 else "2026-11-29"
NOV_LISTINGS = [("ONUSDT", "2026-11-24 05:00", "upbit"), ("ONUSDT", "2026-11-24 06:00", "bithumb"),
                ("SQDUSDT", "2026-11-24 08:00", "bithumb"), ("HAEDALUSDT", "2026-11-27 03:00", "upbit")]
WIN = {"2025-01~": "2025-01-01", "2026-01~": "2026-01-01"}


def main() -> None:
    syms = extended(LAST)
    lst = listing_frame(syms)
    extra = pd.DataFrame([{"sym": s, "entry_h": int(pd.Timestamp(t, tz="UTC").timestamp() // 3600) + 1, "venue": v}
                          for s, t, v in NOV_LISTINGS if s in syms])
    extra["day"] = extra.entry_h // H_DAY - 1
    lst = pd.concat([lst, extra], ignore_index=True)
    end_h = max(s.t0 + s.n for s in syms.values())
    lst = lst[lst.entry_h < end_h - 48].reset_index(drop=True)
    d0, ranks, _ = volume_ranks(syms)
    last = end_h // H_DAY - 3                       # signals whose 48h hold fits in the data
    da = int(pd.Timestamp("2025-01-01").timestamp() // 86400)
    base = load_signals(syms, ranks, da, last)
    base["retrace"] = [day_shape(syms[r.sym], r.day)[1] for r in base.itertuples()]
    base["skipf"] = [skip_rule(*funding_at_entry(syms[r.sym], (r.day + 1) * H_DAY)) for r in base.itertuples()]
    base = base[(base.ls > 1.5) & (base.majors <= 0.07) & (base.majors >= -0.03) & (base.retrace <= 0.30)
                & ~base.skipf].reset_index(drop=True)
    end_day = pd.Timestamp(end_h * 3600, unit="s").strftime("%Y-%m-%d")
    out = [f"## Long/short ratio rules, 2025-01 to {end_day} (whole strategy, $10k, slippage 0.3%)\n"]

    g.SLIP, g.STOP_SLIP = 0.003, 0.01
    lt = [(t[1], t[2], t[3], t[4], t[5], 0.12) for t in sleeve_trades("listing", lst, syms, 0.15, 0.15, 2, False)]
    # per-band returns (threshold 1.5, no cap)
    m, _ = variant(syms, base, 0.005, 1, True, 0.003)
    mt = trades_with_tp("main", m, syms, tp_rows(m, syms, 0.003))
    ls_of = {(r.sym, int(e)): r.ls for r, e in zip(m.itertuples(), m.entry_h)}
    yr = lambda h: pd.Timestamp(h * 3600, unit="s").year
    out += ["### Per trade by ratio band (all signals above 1.5)\n", "| ratio | 2025 | 2026 | both, win |", "|---|---|---|---|"]
    for lo, hi in ((1.5, 2.0), (2.0, 2.5), (2.5, 3.0), (3.0, 4.0), (4.0, 99)):
        rs = [(t[4], yr(t[2])) for t in mt if lo < ls_of[(t[1], t[2])] <= hi]
        cell = lambda y: (f"{pct(np.mean([r for r, yy in rs if yy == y]))} ({sum(yy == y for _, yy in rs)})"
                          if any(yy == y for _, yy in rs) else "—")
        out.append(f"| {lo}~{'' if hi == 99 else hi} | {cell(2025)} | {cell(2026)} | "
                   f"{pct(np.mean([r for r, _ in rs]))} ({len(rs)}), {np.mean([r > 0 for r, _ in rs]):.0%} |")
    out.append("")
    print("\n".join(out), flush=True)

    out += ["### Whole strategy\n", "| entry above | weak band size | cap | main trades | " +
            " | ".join(f"{k} (drawdown)" for k in WIN) + " |", "|---|---|---|---|" + "---|" * len(WIN)]
    res = []
    for lo in (1.5, 1.75, 2.0):
        for cap in (2.5, 3.0, 4.0, None):
            sig = base[(base.ls > lo) & ((base.ls <= cap) if cap else True)].reset_index(drop=True)
            m, _ = variant(syms, sig, 0.005, 1, True, 0.003)
            mt = trades_with_tp("main", m, syms, tp_rows(m, syms, 0.003))
            ls_of = {(r.sym, int(e)): r.ls for r, e in zip(m.itertuples(), m.entry_h)}
            for small in ((0.04, 0.06, 0.08, 0.12) if lo < 2.0 else (0.12,)):
                main_tr = [(t[1], t[2], t[3], t[4], t[5], 0.12 if ls_of[(t[1], t[2])] > 2.0 else small) for t in mt]
                trades, _ = cooldown(main_tr + lt, 72)
                cells, fins = [], []
                for a0 in WIN.values():
                    pa = int(pd.Timestamp(a0).timestamp() // 86400)
                    fin, dd = portfolio_w(trades, pa, end_h // H_DAY)
                    cells.append(f"${fin:,.0f} ({pct(dd, 0)})")
                    fins.append((fin, dd))
                now = lo == 1.5 and cap == 3.0 and small == 0.06
                label = f"| {lo} | {'—' if lo >= 2.0 else f'{small:.0%}'} | {cap or 'none'} | {len(mt)} | "
                out.append(("**" if now else "") + label.strip("| ").join(["| ", " |"]) if False else
                           label + " | ".join(cells) + (" | ← now" if now else " |"))
                res.append((lo, small, cap, fins))
                print(out[-1], flush=True)
    out.append("")
    (HERE / "results" / "ls_grid_2025.md").write_text("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
