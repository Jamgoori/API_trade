"""Upbit / Bithumb KRW listings on a minute clock: short N minutes after the announcement vs N minutes after the
trading hour starts, on the same listings (README 50).

Announcement = the Blockmedia article time (results/krw_announcements.csv), a few minutes after the real notice.
Trading start = the listing's first trading hour, floored as the bot does. Entry at that minute's open from 1m
klines, a take-profit or stop in the rest of that hour on 1m bars, the remaining path on 1h bars.
Exits as now: TP −15% / stop +15% / 48h, slippage 0.3% (stop 1%). Listings announced 1h+ before trading.
"""

from pathlib import Path

import numpy as np
import pandas as pd

import tp_grid as g
from listing_offset_min import SPLIT, offset_returns
from short_study import H_DAY, load, pct

HERE = Path(__file__).resolve().parent
AFTER_ANN = (1, 5, 15, 30, 60, 90, 120, 180)
AFTER_OPEN = (0, 15, 30, 45, 60, 90, 120)


def main() -> None:
    syms = load()
    g.SLIP, g.STOP_SLIP = 0.003, 0.01
    a = pd.read_csv(HERE / "results" / "krw_announcements.csv")
    a = a[a.announced.notna() & a.perp.isin(syms.keys())].copy()
    for c in ("listed", "announced"):
        a[c] = pd.to_datetime(a[c], utc=True)
    epoch = pd.Timestamp(0, tz="UTC")
    a["h0"] = ((a.listed - epoch) // pd.Timedelta(hours=1)).astype(int)
    a["ha"] = ((a.announced - epoch) // pd.Timedelta(hours=1)).astype(int)
    a["am"] = a.announced.dt.minute
    a = a[(a.ha + 1 <= a.h0) & (a.listed - a.announced <= pd.Timedelta(hours=12))]
    a = a.rename(columns={"perp": "sym"}).reset_index(drop=True)
    a["day"] = a.h0 // H_DAY - 1
    lag = (a.listed - a.announced) / pd.Timedelta(minutes=1)

    ann = a.assign(h0=a.ha)
    res = {}
    r_ann, _ = offset_returns(syms, ann, tuple(tuple(int(m) + k for m in a.am) for k in AFTER_ANN))
    for k in AFTER_ANN:
        res[("ann", k)] = r_ann[tuple(int(m) + k for m in a.am)]
    r_open, _ = offset_returns(syms, a, AFTER_OPEN)
    for k in AFTER_OPEN:
        res[("open", k)] = r_open[k]
    ok = np.all([~np.isnan(v) for v in res.values()], axis=0)
    early = (a.h0 < SPLIT).to_numpy()
    up, bt = (a.venue == "upbit").to_numpy(), (a.venue == "bithumb").to_numpy()
    out = ["## KRW listings on a minute clock: after the announcement vs after trading starts (slippage 0.3%)\n",
           f"{ok.sum()} listings with both ({(ok & up).sum()} Upbit, {(ok & bt).sum()} Bithumb); minutes from the "
           f"announcement article to the trading hour: median {lag[ok].median():.0f}, "
           f"quartiles {lag[ok].quantile(.25):.0f}–{lag[ok].quantile(.75):.0f}\n",
           "| entry | per trade | win | upbit | bithumb | before / after 2025-07 | worst |", "|---|---|---|---|---|---|---|"]
    for (kind, k), r in res.items():
        label = f"announcement +{k} min" if kind == "ann" else f"trading hour +{k} min" + (" (now)" if k == 30 else "")
        out.append(f"| {label} | {pct(r[ok].mean())} | {np.mean(r[ok] > 0):.0%} | {pct(r[ok & up].mean())} | "
                   f"{pct(r[ok & bt].mean())} | {pct(r[ok & early].mean())} / {pct(r[ok & ~early].mean())} | "
                   f"{pct(r[ok].min(), 0)} |")
        print(out[-1], flush=True)
    rng = np.random.default_rng(0)
    base = res[("open", 30)][ok]
    out += ["\n### Against trading hour +30 min (now), same listings: mean difference and bootstrap 90% band\n",
            "| entry | diff | 90% band |", "|---|---|---|"]
    for (kind, k), r in res.items():
        d = r[ok] - base
        bs = [d[rng.integers(0, len(d), len(d))].mean() for _ in range(4000)]
        label = f"announcement +{k} min" if kind == "ann" else f"trading hour +{k} min"
        out.append(f"| {label} | {pct(d.mean())} | {pct(np.quantile(bs, .05))} .. {pct(np.quantile(bs, .95))} |")
    g.SLIP, g.STOP_SLIP = 0.001, 0.005
    (HERE / "results" / "listing_clock.md").write_text("\n".join(out) + "\n")
    print("\n".join(out[-len(res) - 3:]))


if __name__ == "__main__":
    main()
