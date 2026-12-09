"""Cut a main short before the +15% stop when price grinds back up against it (README 53).

Main rule as in STRATEGY.md (L/S 1.5-3.0: 8% / 12%, fallback take-profit, TP −15% / stop +15% / 48h) with one extra
exit checked at every hourly close, executed at that close (market, taker fee + slippage):

- tighter fixed stop (+8 / +10 / +12%), touched intrabar like the +15% one;
- "losing at hour N": at hour N (6 / 12 / 24) the close is X% or more above the entry;
- "grinding up": from hour 6 on, the close is X% or more above the entry AND higher than 6h and 12h before;
- "gave the drop back": once the short was A% in profit, the close is back above the entry (or B% off the low).

Listing shorts unchanged (19%). 90% total cap, $10k, marked daily.
"""

from pathlib import Path

import numpy as np
import pandas as pd

import tp_grid as g
from entry_priority import by_day
from funding_filter import funding_at_entry, skip_rule
from limit_entry import variant
from listing_exit_grid import entries
from listing_size import listing_trades
from listing_tp_runup import listing_frame
from ls_tiered import WINDOWS
from majors_down import tp_rows
from short_study import H_DAY, load, pct, volume_ranks
from size_scale import run
from stop_and_hold import load_signals
from wick_filter import day_shape

HERE = Path(__file__).resolve().parent
HOLD = 48


def sim(P, r, tp, rule):
    """One main short on hourly bars: stop +15%, take-profit tp, 48h, plus `rule(k, c, low, closes)` at each close.

    Returns (ret, exit bar, reason) with reason 1 TP, 2 stop, 4 early exit, 0 time; ret nan where data runs out.
    """
    n = int(P.valid[r])
    if n < HOLD and not (P.delisted[r] and n >= 2):
        return np.nan, 0, 0
    end = min(HOLD, n)
    O, H, L, C, FC = P.O[r], P.H[r], P.L[r], P.C[r], P.FC[r]
    stop = 0.15
    low = 1.0
    for k in range(end):
        st = rule.get("stop", stop)
        if H[k] >= 1 + st:
            x = max(1 + st, O[k]) * (1 + g.STOP_SLIP)
            return (1 - x) + FC[k] - g.FEE - g.FEE * x, k, 2 if st == stop else 4
        if not np.isnan(L[k]) and L[k] <= 1 - tp:
            x = min(1 - tp, O[k])
            return (1 - x) + FC[k] - g.FEE - g.MAKER * x, k, 1
        if not np.isnan(L[k]):
            low = min(low, L[k])
        f = rule.get("fn")
        if f is not None and k < end - 1 and f(k, C, low):
            x = C[k] * (1 + g.SLIP)
            return (1 - x) + FC[k] - g.FEE - g.FEE * x, k, 4
    k = end - 1
    x = C[k] * (1 + g.SLIP)
    return (1 - x) + FC[k] - g.FEE - g.FEE * x, k, 0


def losing_at(hour, x):
    return {"fn": lambda k, C, low: k == hour - 1 and C[k] >= 1 + x}


def grinding(x):
    return {"fn": lambda k, C, low: k >= 12 and C[k] >= 1 + x and C[k] > C[k - 6] > C[k - 12]}


def gave_back(a, b=None):
    if b is None:
        return {"fn": lambda k, C, low: low <= 1 - a and C[k] >= 1.0}
    return {"fn": lambda k, C, low: low <= 1 - a and C[k] >= low * (1 + b)}


RULES = {
    "now (stop +15%)": {},
    "stop +8%": {"stop": 0.08},
    "stop +10%": {"stop": 0.10},
    "stop +12%": {"stop": 0.12},
    "losing ≥5% at hour 6": losing_at(6, 0.05),
    "losing ≥5% at hour 12": losing_at(12, 0.05),
    "losing ≥8% at hour 12": losing_at(12, 0.08),
    "losing ≥5% at hour 24": losing_at(24, 0.05),
    "losing ≥8% at hour 24": losing_at(24, 0.08),
    "losing ≥10% at hour 24": losing_at(24, 0.10),
    "grinding up, ≥5% above entry": grinding(0.05),
    "grinding up, ≥8% above entry": grinding(0.08),
    "grinding up, ≥10% above entry": grinding(0.10),
    "was 8% in profit, back at entry": gave_back(0.08),
    "was 10% in profit, back at entry": gave_back(0.10),
    "was 8% in profit, 10% off the low": gave_back(0.08, 0.10),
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
    rows, rests = entries(syms, lst)
    out = ["## Early exit for main shorts that grind back up (main 8% / 12%, listing 19%, 90% cap, $10k)\n",
           "Per cell: final equity (max drawdown). 'cut' = trades the extra exit closed; 'they would have' = how those "
           "same trades ended under the current rule (TP / stop / 48h) and their mean then vs when cut.\n"]
    for slip, ss in ((0.001, 0.005), (0.003, 0.01)):
        g.SLIP, g.STOP_SLIP = slip, ss
        m, _ = variant(syms, sig, 0.005, 1, True, slip)
        tp = tp_rows(m, syms, slip)
        P = g.Paths(syms, m, g.MAX_H)
        _, _, _, mtm15 = P.outcome(0.15, 0.15, 2)
        lt = [dict(t, frac=0.19) for t in listing_trades(syms, rows, rests)]
        lb = {d: sorted(ts, key=lambda t: t["entry_h"]) for d, ts in by_day(lt).items()}
        base = {r: sim(P, r, tp[r], {}) for r in range(len(m)) if not np.isnan(tp[r])}
        out += [f"### Slippage {slip:.1%}\n",
                "| rule | per trade | cut | they would have (TP / stop / 48h) | then → cut | "
                + " | ".join(WINDOWS) + " |", "|---|---|---|---|---|" + "---|" * len(WINDOWS)]
        for label, rule in RULES.items():
            res = {r: sim(P, r, tp[r], rule) for r in base}
            trades, state = [], {}
            for r in np.argsort(P.entry_h, kind="stable"):
                if r not in res or np.isnan(res[r][0]):
                    continue
                sym = m.sym.iat[r]
                free, banned = state.get(sym, (-1, False))
                if banned or P.entry_h[r] <= free:
                    continue
                ret, j, why = res[r]
                state[sym] = (P.entry_h[r] + j, why == 2 or (why == 4 and "stop" in rule))   # stops ban the coin, a close-based cut does not
                trades.append({"sym": sym, "entry_h": int(P.entry_h[r]), "exit_h": int(P.entry_h[r] + j),
                               "ret": float(ret), "mtm": mtm15[r].copy(), "frac": 0.12 if m.ls.iat[r] > 2.0 else 0.08,
                               "r": r})
            rr = np.array([t["ret"] for t in trades])
            cut = [t["r"] for t in trades if res[t["r"]][2] == 4]
            if cut:
                then = np.array([base[r][0] for r in cut])
                why0 = np.array([base[r][2] for r in cut])
                now_ = np.array([res[r][0] for r in cut])
                info = (f"{len(cut)} ({len(cut) / len(trades):.0%}) | {np.mean(why0 == 1):.0%} / {np.mean(why0 == 2):.0%} / "
                        f"{np.mean(why0 == 0):.0%} | {pct(then.mean())} → {pct(now_.mean())}")
            else:
                info = "0 | | "
            mb = by_day(trades)
            cells = []
            for a0, b0 in WINDOWS.values():
                pa = int(pd.Timestamp(a0).timestamp() // 86400)
                pb = min(int(pd.Timestamp(b0).timestamp() // 86400), last)
                fin, dd, _deep, _wt = run(mb, lb, pa, pb, 1.0, 0.9)
                cells.append(f"${fin:,.0f} ({pct(dd, 0)})")
            out.append(f"| {label} | {pct(rr.mean())} ({len(rr)}) | {info} | " + " | ".join(cells) + " |")
            print(out[-1], flush=True)
        out.append("")
    g.SLIP, g.STOP_SLIP = 0.001, 0.005
    (HERE / "results" / "early_exit.md").write_text("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
