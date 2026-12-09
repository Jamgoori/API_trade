"""Listing shorts with the live entry (floored first-trading hour + 30 min, or 1 min after a later opening): which
take-profit, stop and holding time (README 49).

Entry at that minute's open from 1m klines. A take-profit or stop inside the rest of that hour is found on 1m bars
(first touch; a minute that touches both counts as the stop), the remaining path on 1h bars. The current exit
(TP −15%, stop +15%, 48h) is the baseline; a combination only counts as better if it beats it in both halves
(before / after 2025-07) and its bootstrap band against the baseline stays above zero.
"""

from pathlib import Path

import numpy as np
import pandas as pd

import tp_grid as g
from listing_entry_rule import open_minute
from listing_offset_min import SPLIT, minutes
from listing_tp_runup import listing_frame
from short_study import load, pct

TPS = (0.08, 0.10, 0.12, 0.15, 0.20, 0.25)
STOPS = (0.10, 0.15, 0.20, 0.30)
HOLDS = (1, 2, 3)   # days
BASE = (0.15, 0.15, 2)


def entries(syms, lst):
    cache = {}

    def bars(sym, t_ms):
        day = pd.Timestamp(t_ms, unit="ms").strftime("%Y-%m-%d")
        if (sym, day) not in cache:
            cache[(sym, day)] = minutes(sym, day)
        return cache[(sym, day)]

    om = np.array([open_minute(bars, r.sym, r.h0) for r in lst.itertuples()])
    rows, rests = [], []
    for r, m in zip(lst.itertuples(), om):
        k = max(30, int(m) + 1)
        t = int(r.h0) * 3_600_000 + k * 60_000
        b = bars(r.sym, t)
        if b is None or t not in b.index:
            rows.append(None); rests.append(None); continue
        nxt = (t // 3_600_000 + 1) * 3_600_000
        rows.append({"sym": r.sym, "entry_h": nxt // 3_600_000, "entry_px": float(b.at[t, "open"]), "day": r.day})
        rests.append(b.loc[t:nxt - 60_000, ["high", "low"]].astype(float).to_numpy())
    return rows, rests


def grid(syms, rows, rests):
    idx = [i for i, x in enumerate(rows) if x is not None]
    P = g.Paths(syms, pd.DataFrame([rows[i] for i in idx]), g.MAX_H)
    out = {}
    for tp in TPS:
        for stop in STOPS:
            for hold in HOLDS:
                ret = np.full(len(rows), np.nan)
                ret[idx] = P.outcome(tp, stop, hold)[0]
                for i in idx:
                    p0 = rows[i]["entry_px"] * (1 - g.SLIP)
                    hl = rests[i] / p0
                    s_hit = np.flatnonzero(hl[:, 0] >= 1 + stop)
                    t_hit = np.flatnonzero(hl[:, 1] <= 1 - tp)
                    js = s_hit[0] if len(s_hit) else 10**9
                    jt = t_hit[0] if len(t_hit) else 10**9
                    if js <= jt and js < 10**9:
                        x = (1 + stop) * (1 + g.STOP_SLIP)
                        ret[i] = (1 - x) - g.FEE - g.FEE * x
                    elif jt < 10**9:
                        ret[i] = tp - g.FEE - g.MAKER * (1 - tp)
                out[(tp, stop, hold)] = ret
    return out


def main():
    syms = load()
    lst = listing_frame(syms)
    lst["h0"] = lst.entry_h - 1
    rows, rests = entries(syms, lst)
    early = (lst.entry_h < SPLIT).to_numpy()
    hot = (lst.runup >= 0.10).to_numpy()
    rng = np.random.default_rng(0)
    out = ["## Listing shorts, live entry (+30 min): take-profit × stop × holding time\n",
           "Per trade on margin. Baseline = TP 15% / stop 15% / 48h (now). Better = beats the baseline in both halves "
           "and the 90% bootstrap band of the paired difference is above zero.\n"]
    for slip, ss in ((0.003, 0.01), (0.001, 0.005)):
        g.SLIP, g.STOP_SLIP = slip, ss
        res = grid(syms, rows, rests)
        ok = np.all([~np.isnan(v) for v in res.values()], axis=0)
        base = res[BASE]
        n = ok.sum()
        scored = []
        for key, r in res.items():
            d = (r - base)[ok]
            bs = np.array([d[rng.integers(0, len(d), len(d))].mean() for _ in range(2000)])
            scored.append((key, r[ok].mean(), np.mean(r[ok] > 0), r[ok & early].mean(), r[ok & ~early].mean(),
                           d.mean(), np.quantile(bs, 0.05), np.quantile(bs, 0.95), np.sort(r[ok])[5:-5].mean()))
        b = next(s for s in scored if s[0] == BASE)
        scored.sort(key=lambda s: -s[1])
        out += [f"### Slippage {slip:.1%}: {n} listings, top 15 and the baseline\n",
                "| TP | stop | hold | per trade | win | before / after 2025-07 | vs now (90% band) | trimmed | better? |",
                "|---|---|---|---|---|---|---|---|---|"]
        for s in scored[:15] + ([b] if b not in scored[:15] else []):
            (tp, stop, hold), m, w, e, l, dm, lo, hi, tr = s
            better = "now" if s[0] == BASE else ("yes" if e > b[3] and l > b[4] and lo > 0 else "no")
            out.append(f"| {tp:.0%} | {stop:.0%} | {hold * 24}h | {pct(m)} | {w:.0%} | {pct(e)} / {pct(l)} | "
                       f"{pct(dm)} ({pct(lo)} .. {pct(hi)}) | {pct(tr)} | {better} |")
        # one dimension at a time around the baseline
        out += ["", f"#### One setting at a time (others as now), slippage {slip:.1%}\n",
                "| setting | per trade | before / after 2025-07 | run-up < 10% / ≥ 10% |", "|---|---|---|---|"]
        for label, keys in (("take-profit", [(tp, 0.15, 2) for tp in TPS]), ("stop", [(0.15, s, 2) for s in STOPS]),
                            ("hold", [(0.15, 0.15, h) for h in HOLDS])):
            for key in keys:
                r = res[key]
                val = {"take-profit": f"TP {key[0]:.0%}", "stop": f"stop {key[1]:.0%}", "hold": f"{key[2] * 24}h"}[label]
                out.append(f"| {val}{' (now)' if key == BASE else ''} | {pct(r[ok].mean())} | {pct(r[ok & early].mean())} / "
                           f"{pct(r[ok & ~early].mean())} | {pct(r[ok & ~hot].mean())} / {pct(r[ok & hot].mean())} |")
        out.append("")
        print("\n".join(out[-40:]), flush=True)
    g.SLIP, g.STOP_SLIP = 0.001, 0.005
    (Path(__file__).resolve().parent / "results" / "listing_exit_grid.md").write_text("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
