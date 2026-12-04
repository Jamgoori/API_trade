"""Listing shorts: enter 0 / 15 / 30 / 45 / 60 (now) / 90 / 120 minutes after the first trading hour starts
(the hour the bot floors the first trade to). Entry at that minute's open from 1m klines; a take-profit or stop
inside the rest of that hour is checked on 1m bars, the remaining path on 1h bars. TP −15% / stop +15% / 48h."""

from pathlib import Path

import numpy as np
import pandas as pd

import tp_grid as g
from binance_data import KLINE_COLS, _fetch, _read_zip_csv
from listing_tp_runup import listing_frame
from short_study import load, pct

OFFSETS = (0, 15, 30, 45, 60, 90, 120)
SPLIT = pd.Timestamp("2025-07-01").timestamp() // 3600


def minutes(sym, day):
    p = _fetch(f"data/futures/um/daily/klines/{sym}/1m/{sym}-1m-{day}.zip")
    return None if p is None else _read_zip_csv(p, KLINE_COLS).set_index("open_time")


def offset_returns(syms, lst, offsets=OFFSETS):
    """Per-listing return for each entry offset (minutes after the floored first-trading hour); NaN = no 1m data."""
    cache = {}

    def bars(sym, t_ms):
        day = pd.Timestamp(t_ms, unit="ms").strftime("%Y-%m-%d")
        if (sym, day) not in cache:
            cache[(sym, day)] = minutes(sym, day)
        return cache[(sym, day)]

    stop_ret = lambda: (1 - 1.15 * (1 + g.STOP_SLIP)) - g.FEE - g.FEE * 1.15 * (1 + g.STOP_SLIP)
    tp_ret = lambda: 0.15 - g.FEE - g.MAKER * 0.85
    res = {}
    for key in offsets:
        rows, pre = [], []
        for i, r in enumerate(lst.itertuples()):
            k = int(key[i]) if isinstance(key, tuple) else key   # a tuple gives each listing its own offset
            t = int(r.h0) * 3_600_000 + k * 60_000
            b = bars(r.sym, t)
            if b is None or t not in b.index:
                rows.append(None); pre.append(np.nan); continue
            px = float(b.at[t, "open"])
            nxt = (t // 3_600_000 + 1) * 3_600_000
            rest = b.loc[t:nxt - 60_000]
            p0 = px * (1 - g.SLIP)
            hi, lo = float(rest.high.max()) / p0, float(rest.low.min()) / p0
            if k % 60 and hi >= 1.15:
                pre.append(stop_ret())
            elif k % 60 and lo <= 0.85:
                pre.append(tp_ret())
            else:
                pre.append(np.nan)
            rows.append({"sym": r.sym, "entry_h": (t if k % 60 == 0 else nxt) // 3_600_000, "entry_px": px, "day": r.day})
            if k < 0:
                rows[-1] = None; pre[-1] = np.nan
        idx = [i for i, x in enumerate(rows) if x is not None]
        frame = pd.DataFrame([rows[i] for i in idx])
        ret = np.full(len(lst), np.nan)
        rr = g.Paths(syms, frame, g.MAX_H).outcome(0.15, 0.15, 2)[0]
        ret[idx] = rr
        pre = np.array(pre)
        ret = np.where(~np.isnan(pre), pre, ret)
        res[key] = ret
    return res, cache


def spike_minute(b, h0):
    """Minute of the hour with the heaviest perp volume: where the spot listing actually opened."""
    t = int(h0) * 3_600_000
    w = b.loc[t:t + 59 * 60_000, "volume"].astype(float)
    return int((w.idxmax() - t) // 60_000) if len(w) else -1


def main():
    syms = load()
    lst = listing_frame(syms)
    lst["h0"] = lst.entry_h - 1                      # first trading hour (floored)
    g.SLIP, g.STOP_SLIP = 0.003, 0.01
    res, cache = offset_returns(syms, lst)
    out = ["## Listing shorts: minutes after the first trading hour starts (slippage 0.3%)\n",
           "| entry | trades | per trade | win | early / late | upbit | bithumb | binance spot |", "|---|---|---|---|---|---|---|---|"]
    ok = np.all([~np.isnan(res[k]) for k in OFFSETS], axis=0)   # same listings for every offset
    early = (lst.entry_h < SPLIT).to_numpy()
    for k in OFFSETS:
        r = res[k]
        cells = [f"{pct(r[ok & (lst.venue == v).to_numpy()].mean())}" for v in ("upbit", "bithumb", "binance_spot")]
        out.append(f"| +{k} min{' (now)' if k == 60 else ''} | {ok.sum()} | {pct(r[ok].mean())} | {np.mean(r[ok] > 0):.0%} | "
                   f"{pct(r[ok & early].mean())} / {pct(r[ok & ~early].mean())} | " + " | ".join(cells) + " |")
        print(out[-1], flush=True)
    # robustness: paired difference against +60, bootstrap 90% band, median, without the 5 best/worst per offset
    rng = np.random.default_rng(0)
    base = res[60][ok]
    out += ["\n### Against +60 min (same listings): mean difference, bootstrap 90% band, median trade, mean without 5 best and 5 worst\n",
            "| entry | diff vs +60 | 90% band | median | trimmed mean |", "|---|---|---|---|---|"]
    for k in OFFSETS:
        r = res[k][ok]
        d = r - base
        bs = [d[rng.integers(0, len(d), len(d))].mean() for _ in range(4000)]
        tr = np.sort(r)[5:-5].mean()
        out.append(f"| +{k} min | {pct(d.mean())} | {pct(np.quantile(bs, .05))} .. {pct(np.quantile(bs, .95))} | {pct(np.median(r))} | {pct(tr)} |")
        print(out[-1], flush=True)
    # where in the floored hour the listing really opened (perp volume spike), and the result by that minute
    sm = np.array([spike_minute(cache[(s, pd.Timestamp(int(h) * 3_600_000, unit="ms").strftime("%Y-%m-%d"))], h)
                   if cache.get((s, pd.Timestamp(int(h) * 3_600_000, unit="ms").strftime("%Y-%m-%d"))) is not None else -1
                   for s, h in zip(lst.sym, lst.h0)])
    out += ["\n### By the minute the perp volume spiked in the listing hour (≈ real opening minute)\n",
            "| spike minute | trades | " + " | ".join(f"+{k}" for k in OFFSETS) + " |", "|---|---|" + "---|" * len(OFFSETS)]
    for lo, hi in ((0, 5), (5, 20), (20, 40), (40, 60)):
        m = ok & (sm >= lo) & (sm < hi)
        out.append(f"| {lo}-{hi - 1} | {m.sum()} | " + " | ".join(pct(res[k][m].mean()) for k in OFFSETS) + " |")
        print(out[-1], flush=True)
    (Path(__file__).resolve().parent / "results" / "listing_offset_min.md").write_text("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
