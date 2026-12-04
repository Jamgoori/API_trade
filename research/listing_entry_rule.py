"""The live listing entry: floored first-trading hour + 30 min, or right after the market opens when that is later
(the bot only learns of a listing once it trades); also tried with a 15-min-after-opening floor. The opening minute is taken as the first minute of that hour whose perp volume is 5x the median minute of
the hour before (known at that minute, no look-ahead). Compared with the plain +30 and +60 min entries."""

from pathlib import Path

import numpy as np
import pandas as pd

import tp_grid as g
from listing_offset_min import SPLIT, offset_returns
from listing_tp_runup import listing_frame
from short_study import load, pct


def open_minute(bars, sym, h0):
    t = int(h0) * 3_600_000
    frames = [bars(sym, t - 60_000), bars(sym, t)]
    b = pd.concat([f for f in frames if f is not None])
    b = b[~b.index.duplicated()]
    before = b.loc[t - 3_600_000:t - 60_000, "volume"].astype(float)
    now = b.loc[t:t + 59 * 60_000, "volume"].astype(float)
    if len(before) < 30 or not len(now):
        return 0
    hit = now[now >= 5 * max(before.median(), 1e-12)]
    return int((hit.index[0] - t) // 60_000) if len(hit) else 0


def main():
    syms = load()
    lst = listing_frame(syms)
    lst["h0"] = lst.entry_h - 1
    g.SLIP, g.STOP_SLIP = 0.003, 0.01
    base, cache = offset_returns(syms, lst, (30, 60))

    def bars(sym, t_ms):
        day = pd.Timestamp(t_ms, unit="ms").strftime("%Y-%m-%d")
        if (sym, day) not in cache:
            from listing_offset_min import minutes
            cache[(sym, day)] = minutes(sym, day)
        return cache[(sym, day)]

    om = np.array([open_minute(bars, r.sym, r.h0) for r in lst.itertuples()])
    rule = tuple(max(30, m + 1) for m in om)
    floor15 = tuple(max(30, m + 15) for m in om)
    res, _ = offset_returns(syms, lst, (rule, floor15))
    res.update(base)
    ok = np.all([~np.isnan(v) for v in res.values()], axis=0)
    early = (lst.entry_h < SPLIT).to_numpy()
    moved = ok & (om >= 15)
    out = ["## Listing shorts: the live +30 min entry (slippage 0.3%)\n",
           f"Opening minute (volume 5x the hour before): {np.bincount(np.minimum(om // 15, 3), minlength=4).tolist()} "
           "listings in :00-14 / :15-29 / :30-44 / :45-59.\n",
           "| entry | trades | per trade | win | early / late | opened at :15 or later |", "|---|---|---|---|---|---|"]
    for key, name in ((60, "+60 min (old)"), (30, "+30 min, even before a late opening (not possible live)"),
                      (rule, "+30 min, or 1 min after a later opening (new live rule)"),
                      (floor15, "+30 min, but ≥15 min after opening")):
        r = res[key]
        out.append(f"| {name} | {ok.sum()} | {pct(r[ok].mean())} | {np.mean(r[ok] > 0):.0%} | "
                   f"{pct(r[ok & early].mean())} / {pct(r[ok & ~early].mean())} | {pct(r[moved].mean())} ({moved.sum()}) |")
        print(out[-1], flush=True)
    out.insert(1, f"Opening-minute list stored for reference: {om.tolist()}\n")
    (Path(__file__).resolve().parent / "results" / "listing_entry_rule.md").write_text("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
