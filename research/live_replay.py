"""Replay of the live period with the rules as they stand now, as if the bot never missed anything.

Start: the first live entry, 2026-11-17 09:00 KST, with START_EQUITY. Main rule: L/S 1.5-3.0 (8% if <= 2.0, else 12%),
majors -3..+7%, wick <= 30%, funding floors, +0.5% limit at 09:00 then 10:00 IOC, fallback take-profit; a main-rule
stop bans the coin from later main entries. Listing shorts: 12%, at the floored first-trading hour + 30 min (or one
minute after the market opened when that is later), 1m prices inside the entry hour. Both: TP -15% / stop +15% /
48h, max $10k per trade, 90% margin cap, no second short on a coin within 72h. Funding: monthly archive files, then
an estimate from the premium index (funding_est.py) for days not yet archived. Positions still open at the end of
the data are marked at the last hourly close."""

import sys

import numpy as np
import pandas as pd

import tp_grid as g
from binance_data import KLINE_COLS, _fetch, _read_zip_csv
from funding_est import estimate, month_file, premium_hours
from funding_filter import funding_at_entry, skip_rule
from limit_entry import variant
from majors_down import tp_rows
from nov_extend import extended
from short_study import H_DAY, pct, volume_ranks
from stop_and_hold import load_signals
from wick_filter import day_shape

LAST = sys.argv[1] if len(sys.argv) > 1 else "2026-12-04"
START_EQUITY = float(sys.argv[2]) if len(sys.argv) > 2 else 15_000.0
LISTING_DELAY_MIN = int(sys.argv[3]) if len(sys.argv) > 3 else 30   # 60 = the rule before 2026-12-05
FIRST_SIGNAL = "2026-11-16"            # entry 2026-11-17 00:00 UTC (09:00 KST)
# first trade on the venue, UTC minute (results of the KRW/spot market scan; KNTQ, SANC, RITUAL, MEME2 have no
# Binance perp 30+ days old)
LISTINGS = [("ONUSDT", "2026-11-24 05:05", "upbit"), ("ONUSDT", "2026-11-24 06:05", "bithumb"),
            ("SQDUSDT", "2026-11-24 14:05", "bithumb"), ("BTWUSDT", "2026-11-27 13:05", "bithumb"),
            ("BLESSUSDT", "2026-12-02 09:05", "bithumb"), ("MONUSDT", "2026-12-02 10:00", "binance_spot"),
            ("FIGHTUSDT", "2026-12-03 05:05", "bithumb"), ("STABLEUSDT", "2026-12-04 06:05", "upbit")]
# the live account shorted these, so their real funding passed the floor even where the estimate says otherwise
FUNDING_PASSED = {("VANAUSDT", "2026-12-01")}


def add_funding(syms, names, last_day):
    """Replace the zero funding of the extended panel from November on with archived / estimated rates."""
    nov0 = int(pd.Timestamp("2026-11-01", tz="UTC").timestamp() // 3600)
    dec0 = int(pd.Timestamp("2026-12-01", tz="UTC").timestamp() // 3600)
    days = [d.strftime("%Y-%m-%d") for d in pd.date_range("2026-11-30", last_day)]
    for name in names:
        s = syms[name]
        f = month_file(name, "2026-11")
        if f is None:
            continue
        idx = ((f.calc_time.to_numpy() + 1_800_000) // 3_600_000) - s.t0
        ok = (idx >= nov0 - s.t0) & (idx < s.n)
        s.fund[max(nov0 - s.t0, 0):] = 0.0
        s.fund[idx[ok]] = f.last_funding_rate.to_numpy()[ok]
        N = int(round(f.funding_interval_hours.iloc[-1]))
        lim = 0.0075 if N == 8 else 0.02
        prem = premium_hours(name, days)
        for T, v in estimate(prem, N, dec0, s.t0 + s.n, -lim, lim).items():
            if 0 <= T - s.t0 < s.n:
                s.fund[T - s.t0] = v


def minute_bars(sym, t_ms):
    day = pd.Timestamp(t_ms, unit="ms").strftime("%Y-%m-%d")
    p = _fetch(f"data/futures/um/daily/klines/{sym}/1m/{sym}-1m-{day}.zip")
    return None if p is None else _read_zip_csv(p, KLINE_COLS).set_index("open_time")


def run(slip):
    g.SLIP, g.STOP_SLIP = slip, 0.01
    syms = extended(LAST)
    d0, ranks, _ = volume_ranks(syms)
    end_h = max(s.t0 + s.n for s in syms.values())
    da = int(pd.Timestamp(FIRST_SIGNAL).timestamp() // 86400)
    db = end_h // H_DAY - 1
    sig = load_signals(syms, ranks, da, db)
    add_funding(syms, set(sig.sym) | {x[0] for x in LISTINGS}, LAST)
    sig["retrace"] = [day_shape(syms[r.sym], r.day)[1] for r in sig.itertuples()]
    sig["fund"] = [funding_at_entry(syms[r.sym], (r.day + 1) * H_DAY)[0] for r in sig.itertuples()]
    sig["skipf"] = [skip_rule(*funding_at_entry(syms[r.sym], (r.day + 1) * H_DAY))
                    and (r.sym, pd.Timestamp((r.day + 1) * 86400, unit="s").strftime("%Y-%m-%d")) not in FUNDING_PASSED
                    for r in sig.itertuples()]
    allsig = sig.copy()
    sig = sig[(sig.ls > 1.5) & (sig.ls <= 3.0) & (sig.majors <= 0.07) & (sig.majors >= -0.03) & (sig.retrace <= 0.30)
              & ~sig.skipf].reset_index(drop=True)
    m, _ = variant(syms, sig, 0.005, 1, True, slip)
    m["tp"] = tp_rows(m, syms, slip)
    m = m[~np.isnan(m.tp)].reset_index(drop=True)
    m["sleeve"] = "main"
    m["frac"] = np.where(m.ls > 2.0, 0.12, 0.08)
    lrows, patch = [], {}
    for sym, start, venue in LISTINGS:
        t0 = pd.Timestamp(start, tz="UTC")
        entry = max(t0.floor("h") + pd.Timedelta(minutes=LISTING_DELAY_MIN), t0 + pd.Timedelta(minutes=1))
        ms = int(entry.timestamp() * 1000)
        b = minute_bars(sym, ms)
        if b is None or ms not in b.index:
            continue
        px = float(b.at[ms, "open"])
        h = ms // 3_600_000
        rest = b.loc[ms:(h + 1) * 3_600_000 - 60_000]
        lrows.append({"sym": sym, "entry_h": h, "entry_px": px, "partial": True, "venue": venue,
                      "entry_min": entry})
        patch[len(lrows) - 1] = (float(rest.high.max()), float(rest.low.min()))
    lst = pd.DataFrame(lrows)
    lst["day"] = lst.entry_h // H_DAY - 1
    lst["tp"], lst["sleeve"], lst["frac"] = 0.15, "listing", 0.12
    m["partial"] = m["partial"].astype(object) if "partial" in m else False
    rows = pd.concat([m, lst], ignore_index=True)
    rows = rows[rows.entry_h < end_h].reset_index(drop=True)
    P = g.Paths(syms, rows, g.MAX_H)
    for k, (hi, lo) in patch.items():   # inside the entry hour only the minutes after the entry count
        r = len(m) + k
        p0 = rows.entry_px[r] * (1 - g.SLIP)
        P.H[r, 0], P.L[r, 0] = hi / p0, lo / p0
    ret, j, why = np.full(len(rows), np.nan), np.zeros(len(rows), int), np.zeros(len(rows), int)
    for t in sorted(set(rows.tp)):
        r, jj, w, _ = P.outcome(float(t), 0.15, 2, truncate=True)
        sel = (rows.tp == t).to_numpy()
        ret[sel], j[sel], why[sel] = r[sel], jj[sel], w[sel]
    rows["ret"], rows["exit_h"], rows["why"] = ret, rows.entry_h + j, why
    rows["open_at_end"] = (rows.exit_h >= end_h - 1) & (rows.why == 0)
    rows["fund_paid"] = [P.FC[i, j[i]] for i in range(len(rows))]
    rows = rows.sort_values("entry_h", kind="stable").reset_index(drop=True)

    cash, open_, last_short, banned, log = START_EQUITY, [], {}, {}, []
    for r in rows.itertuples():
        for p in sorted([p for p in open_ if p["exit_h"] <= r.entry_h], key=lambda p: p["exit_h"]):
            cash += p["m"] * p["ret"]
            open_.remove(p)
        eq = cash
        if any(p["sym"] == r.sym for p in open_):
            log.append((r, "skip: holding", 0)); continue
        if r.sym in last_short and r.entry_h - last_short[r.sym] < 72:
            log.append((r, "skip: shorted in 72h", 0)); continue
        if r.sleeve == "main" and banned.get(r.sym, 10**12) <= r.entry_h:
            log.append((r, "skip: banned after a stop", 0)); continue
        mgn = min(eq * r.frac, 10_000)
        if sum(p["m"] for p in open_) + mgn > 0.9 * eq:
            log.append((r, "skip: margin", 0)); continue
        if np.isnan(r.ret):
            log.append((r, "no data", 0)); continue
        open_.append({"sym": r.sym, "m": mgn, "ret": r.ret, "exit_h": r.exit_h})
        last_short[r.sym] = r.entry_h
        if r.sleeve == "main" and r.why in (2, 3):
            banned[r.sym] = r.exit_h
        log.append((r, f"${mgn:,.0f}", mgn))
    final = cash + sum(p["m"] * p["ret"] for p in open_)
    return rows, log, final, allsig, end_h


def main():
    names = {0: "48h", 1: "TP", 2: "stop", 3: "liq"}
    for slip in (0.001, 0.003):
        rows, log, final, allsig, end_h = run(slip)
        print(f"\n## slippage {slip:.1%}: ${START_EQUITY:,.0f} -> ${final:,.0f} ({final / START_EQUITY - 1:+.1%}), data to "
              f"{pd.Timestamp(end_h * 3600, unit='s', tz='Asia/Seoul'):%m-%d %H:%M} KST")
        for r, note, mgn in log:
            kst = pd.Timestamp(r.entry_h * 3600, unit="s", tz="Asia/Seoul")
            if r.sleeve == "listing":
                kst = r.entry_min.tz_convert("Asia/Seoul")
            res = "" if np.isnan(r.ret) else f"{pct(r.ret)} {'open (marked)' if r.open_at_end else names[r.why]}"
            ls = f" L/S {r.ls:.2f}" if r.sleeve == "main" else f" ({r.venue})"
            pnl = f" ${mgn * r.ret:+,.0f}" if mgn and not np.isnan(r.ret) else ""
            print(f"{kst:%m-%d %H:%M} {r.sym:<14} {r.sleeve:<8}{ls:<16} {res:<20} funding {pct(r.fund_paid)} {note}{pnl}")
    print("\nall +20% signals in the window (before filters):")
    print(allsig[["sym", "day", "ls", "majors", "retrace", "rank", "fund"]].assign(
        day=lambda d: pd.to_datetime((d.day + 1) * 86400, unit="s").dt.strftime("%m-%d")).to_string(index=False))


if __name__ == "__main__":
    main()
