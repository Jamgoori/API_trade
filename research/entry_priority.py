"""Which main signals to take first when more pass than the 90% margin cap can hold (README 48).

The live bot places the 09:00 KST orders in alphabetical order and skips the rest once 90% of equity is committed.
Here the same day's main signals are taken in other orders (L/S, pump size, volume rank, wick, funding), against
the spread of random orders, and against taking every signal at a smaller size when they do not all fit.

Main rule as in STRATEGY.md (L/S 1.5-3.0, 8% at or below 2.0, else 12%, fallback take-profit), listing sleeve at 12%
(one hour after the listing opens, as in the earlier portfolio studies). Listing shorts of the same day queue after
the main signals, as they do live. Equity marked daily, $10k start.
"""

from pathlib import Path

import numpy as np
import pandas as pd

import tp_grid as g
from combined import sleeve_trades
from fallback_tp import trades_with_tp
from funding_filter import funding_at_entry, skip_rule
from limit_entry import variant
from ls_tiered import WINDOWS
from majors_down import tp_rows
from short_study import H_DAY, load, pct, volume_ranks
from stop_and_hold import load_signals
from wick_filter import day_shape

HERE = Path(__file__).resolve().parent
CAP = 0.9


def run(main_by_day, list_by_day, day_a, day_b, order, scale_to_fit=False, stats=None):
    """main_by_day: day -> list of trade dicts; order(list) -> the same list in the order to take them."""
    cash, open_, curve = 1.0, [], []

    def val(p, d):
        if p["exit_day"] <= d:
            return p["ret"]
        k = d - p["entry_day"]
        return p["mtm"][k] if 0 <= k < len(p["mtm"]) and not np.isnan(p["mtm"][k]) else 0.0

    def take(t, m):
        nonlocal cash
        cash -= m
        open_.append({"m": m, "sym": t["sym"], "ret": t["ret"], "mtm": t["mtm"], "entry_day": t["entry_h"] // H_DAY,
                      "exit_day": t["exit_h"] // H_DAY})

    for day in range(day_a, day_b + 1):
        keep = []
        for p in open_:
            if p["exit_day"] < day:
                cash += p["m"] * (1 + p["ret"])
            else:
                keep.append(p)
        open_ = keep
        equity = cash + sum(p["m"] * (1 + val(p, day - 1)) for p in open_)
        todays = [t for t in main_by_day.get(day, []) if not any(p["sym"] == t["sym"] for p in open_)]
        room = CAP * equity - sum(p["m"] for p in open_)
        want = sum(equity * t["frac"] for t in todays)
        if todays and want > room * (1 + 1e-9) and stats is not None:
            stats["days"] += 1
        if scale_to_fit and todays and want > room * (1 + 1e-9):
            k = max(room, 0.0) / want
            for t in todays:
                take(t, equity * t["frac"] * k)
        else:
            for t in order(todays):
                m = equity * t["frac"]
                if sum(p["m"] for p in open_) + m > CAP * equity * (1 + 1e-9):
                    if stats is not None:
                        stats["skipped"] += 1
                        stats["skipped_ret"].append(t["ret"])
                    continue
                take(t, m)
                if stats is not None:
                    stats["taken_ret"].append(t["ret"])
        for t in list_by_day.get(day, []):
            m = equity * t["frac"]
            if sum(p["m"] for p in open_) + m > CAP * equity * (1 + 1e-9) or any(p["sym"] == t["sym"] for p in open_):
                continue
            take(t, m)
        curve.append(cash + sum(p["m"] * (1 + val(p, day)) for p in open_))
    eq = np.array(curve)
    return eq[-1] * 10_000, float((eq / np.maximum.accumulate(eq) - 1).min())


def by_day(trades):
    out = {}
    for t in trades:
        out.setdefault(t["entry_h"] // H_DAY, []).append(t)
    return out


ORDERS = {
    "alphabetical (now)": lambda ts: sorted(ts, key=lambda t: t["sym"]),
    "L/S high first": lambda ts: sorted(ts, key=lambda t: -t["ls"]),
    "L/S low first": lambda ts: sorted(ts, key=lambda t: t["ls"]),
    "bigger pump first": lambda ts: sorted(ts, key=lambda t: -t["day_ret"]),
    "smaller pump first": lambda ts: sorted(ts, key=lambda t: t["day_ret"]),
    "smaller coin first (volume rank)": lambda ts: sorted(ts, key=lambda t: -t["rank"]),
    "bigger coin first (volume rank)": lambda ts: sorted(ts, key=lambda t: t["rank"]),
    "smaller wick first": lambda ts: sorted(ts, key=lambda t: t["retrace"]),
    "higher funding first": lambda ts: sorted(ts, key=lambda t: -(t["fund"] if not np.isnan(t["fund"]) else -1)),
}


def main() -> None:
    syms = load()
    d0, ranks, _ = volume_ranks(syms)
    last = max(s.t0 + s.n for s in syms.values()) // H_DAY - 1
    da = int(pd.Timestamp("2024-01-01").timestamp() // 86400)
    sig = load_signals(syms, ranks, da, last)
    sig["retrace"] = [day_shape(syms[r.sym], r.day)[1] for r in sig.itertuples()]
    fa = [funding_at_entry(syms[r.sym], (r.day + 1) * H_DAY) for r in sig.itertuples()]
    sig["fund"] = [f[0] for f in fa]
    sig["skipf"] = [skip_rule(*f) for f in fa]
    sig = sig[(sig.ls > 1.5) & (sig.ls <= 3.0) & (sig.majors <= 0.07) & (sig.majors >= -0.03) & (sig.retrace <= 0.30)
              & ~sig.skipf].reset_index(drop=True)
    ls = pd.read_csv(HERE / "results" / "listings.csv", parse_dates=["listed"])
    lh = (ls.listed - pd.Timestamp(0, tz="UTC")) // pd.Timedelta(hours=1)
    lst = pd.DataFrame({"sym": ls.perp, "entry_h": lh.astype(int) + 1})
    lst = lst[[s in syms and syms[s].t0 <= h < syms[s].t0 + syms[s].n for s, h in zip(lst.sym, lst.entry_h)]]
    lst["day"] = lst.entry_h // H_DAY - 1
    rng = np.random.default_rng(7)
    out = ["## Which main signals first when they do not all fit under the 90% cap (main + listing, $10k)\n",
           "Per cell: final equity (max drawdown). Random: median of 300 random orders [5th–95th percentile].\n"]
    for slip, ss in ((0.001, 0.005), (0.003, 0.01)):
        g.SLIP, g.STOP_SLIP = slip, ss
        m, _ = variant(syms, sig, 0.005, 1, True, slip)
        tp = tp_rows(m, syms, slip)
        mt = trades_with_tp("main", m, syms, tp)
        attrs = {(r.sym, int(e)): r for r, e in zip(m.itertuples(), m.entry_h)}
        main = []
        for t in mt:
            a = attrs[(t[1], t[2])]
            main.append({"sym": t[1], "entry_h": t[2], "exit_h": t[3], "ret": t[4], "mtm": t[5],
                         "frac": 0.12 if a.ls > 2.0 else 0.08, "ls": a.ls, "day_ret": a.day_ret, "rank": a.rank,
                         "retrace": a.retrace, "fund": a.fund})
        listing = [{"sym": t[1], "entry_h": t[2], "exit_h": t[3], "ret": t[4], "mtm": t[5], "frac": 0.12}
                   for t in sleeve_trades("listing", lst, syms, 0.15, 0.15, 2, False)]
        mb = by_day(main)
        lb = {d: sorted(ts, key=lambda t: t["entry_h"]) for d, ts in by_day(listing).items()}
        out += [f"### Slippage {slip:.1%}\n", "| order | " + " | ".join(WINDOWS) + " |", "|---|" + "---|" * len(WINDOWS)]
        notes = []
        rows = {name: [] for name in list(ORDERS) + ["random order", "take all, smaller size when over the cap"]}
        for wname, (a0, b0) in WINDOWS.items():
            pa = int(pd.Timestamp(a0).timestamp() // 86400)
            pb = min(int(pd.Timestamp(b0).timestamp() // 86400), last)
            for name, fn in ORDERS.items():
                st = {"days": 0, "skipped": 0, "skipped_ret": [], "taken_ret": []}
                fin, dd = run(mb, lb, pa, pb, fn, stats=st)
                rows[name].append(f"${fin:,.0f} ({pct(dd, 0)})")
                if name == "alphabetical (now)":
                    n_days = len([d for d in mb if pa <= d <= pb])
                    notes.append(f"- {wname}: main signals on {n_days} days; on {st['days']} of them they did not all fit, "
                                 f"{st['skipped']} signals skipped (they averaged {pct(np.mean(st['skipped_ret'])) if st['skipped_ret'] else '—'}"
                                 f" vs {pct(np.mean(st['taken_ret']))} for the ones taken)")
            fins = []
            for _ in range(300):
                fin, _dd = run(mb, lb, pa, pb, lambda ts: [ts[i] for i in rng.permutation(len(ts))])
                fins.append(fin)
            q = np.percentile(fins, [5, 50, 95])
            rows["random order"].append(f"${q[1]:,.0f} [${q[0]:,.0f}–${q[2]:,.0f}]")
            fin, dd = run(mb, lb, pa, pb, ORDERS["alphabetical (now)"], scale_to_fit=True)
            rows["take all, smaller size when over the cap"].append(f"${fin:,.0f} ({pct(dd, 0)})")
        for name, cells in rows.items():
            out.append(f"| {name} | " + " | ".join(cells) + " |")
            print(out[-1], flush=True)
        out += [""] + notes + [""]
        print("\n".join(notes), flush=True)
    g.SLIP, g.STOP_SLIP = 0.001, 0.005
    (HERE / "results" / "entry_priority.md").write_text("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
