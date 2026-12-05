"""Short ideas for a falling market, tested on the hourly panel (2021-02 .. 2026-11).

Regime (known at the daily close): BTC below its 50-day average. Every idea enters at the next 00:00 UTC open,
coins ranked 30..150 by 30-day volume with 45+ days of history.

  weakest   the 10 coins with the worst 14-day return (trend / momentum short)
  breakdown daily close below the lowest low of the previous 30 days
  bounce    down 25%+ over the 14 days before, then +8..+20% on the day (dead-cat bounce, below the +20% rule)
  random    10 random coins from the same universe (what any short earned)
  relief    on a bear-regime day the majors (BTC/ETH/SOL average) rose 4%+: the 10 coins that rose most
  crash     the majors fell 4%+ on the day: the 10 coins that fell most (continuation)
"Deep bear" = BTC down 15%+ over 30 days.
"""

from pathlib import Path

import numpy as np
import pandas as pd

import tp_grid as g
from nov_extend import extended
from short_study import H_DAY, pct, volume_ranks

EXITS = ((0.15, 0.15, 2), (0.30, 0.20, 7), (0.99, 0.30, 7))   # take-profit, stop, days


def daily(syms):
    d0 = min(s.t0 for s in syms.values()) // H_DAY
    d1 = max(s.t0 + s.n for s in syms.values()) // H_DAY
    idx = range(d0, d1)
    close = pd.DataFrame(np.nan, index=idx, columns=list(syms))
    low = close.copy()
    for k, s in syms.items():
        days = (s.t0 + np.arange(s.n)) // H_DAY
        last = ((s.t0 + np.arange(s.n)) % H_DAY) == H_DAY - 1
        close.loc[days[last], k] = s.close[last]
        lo = pd.Series(s.low).groupby(days).min()
        low.loc[lo.index[lo.index < d1], k] = lo[lo.index < d1].to_numpy()
    return close, low


def main():
    syms = extended("2026-11-30")
    d0, ranks, _ = volume_ranks(syms)
    close, low = daily(syms)
    btc = close["BTCUSDT"]
    bear = (btc < btc.rolling(50).mean()).to_dict()
    deep = (btc / btc.shift(30) - 1 < -0.15).to_dict()
    majors = (close[["BTCUSDT", "ETHUSDT", "SOLUSDT"]] / close[["BTCUSDT", "ETHUSDT", "SOLUSDT"]].shift(1) - 1).mean(axis=1)
    r14 = close / close.shift(14) - 1
    r1 = close / close.shift(1) - 1
    prev14 = close.shift(1) / close.shift(15) - 1
    low30 = low.shift(1).rolling(30).min()
    old = close.shift(45).notna()
    rng = np.random.default_rng(0)
    rows = []
    for d in close.index[60:-1]:
        if d not in ranks.index:
            continue
        rk = ranks.loc[d]
        uni = [c for c in close.columns if 30 < rk.get(c, np.nan) <= 150 and old.at[d, c] and not np.isnan(close.at[d, c])
               and c not in ("BTCUSDT", "ETHUSDT", "SOLUSDT")]
        if len(uni) < 20:
            continue
        reg = bool(bear[d])
        w = r14.loc[d, uni].dropna().nsmallest(10).index
        rows += [(c, d, "weakest", reg) for c in w]
        rows += [(c, d, "breakdown", reg) for c in uni if close.at[d, c] < low30.at[d, c]]
        rows += [(c, d, "bounce", reg) for c in uni if prev14.at[d, c] < -0.25 and 0.08 <= r1.at[d, c] < 0.20]
        rows += [(c, d, "random", reg) for c in rng.choice(uni, 10, replace=False)]
        if reg and majors[d] >= 0.04:
            rows += [(c, d, "relief", reg) for c in r1.loc[d, uni].dropna().nlargest(10).index]
        if majors[d] <= -0.04:
            rows += [(c, d, "crash", reg) for c in r1.loc[d, uni].dropna().nsmallest(10).index]
    sig = pd.DataFrame(rows, columns=["sym", "day", "idea", "bear"])
    sig["year"] = pd.to_datetime(sig.day * 86400, unit="s").dt.year
    sig["deep"] = sig.day.map(deep).fillna(False).astype(bool)
    g.SLIP, g.STOP_SLIP = 0.003, 0.01
    P = g.Paths(syms, sig, 7 * H_DAY + 24)
    out = ["## Short ideas by BTC regime (BTC below its 50-day average = bear), slippage 0.3%\n",
           f"Bear days: {sum(bear[d] for d in sig.day.unique())} of {sig.day.nunique()}.\n"]
    for tp, stop, hold in EXITS:
        ret = P.outcome(tp, stop, hold)[0]
        sig["ret"] = ret
        tpl = "none" if tp > 0.9 else f"−{tp:.0%}"
        out += [f"### Take-profit {tpl}, stop +{stop:.0%}, {hold} days: per trade (trades)\n",
                "| idea | bear | not bear | deep bear | bear by year: " + " / ".join(str(y) for y in range(2021, 2027)) + " |",
                "|---|---|---|---|---|"]
        for idea in ("weakest", "breakdown", "bounce", "random", "relief", "crash"):
            s = sig[(sig.idea == idea) & sig.ret.notna()]
            b, nb = s[s.bear], s[~s.bear]
            yrs = " / ".join(f"{pct(b[b.year == y].ret.mean())} ({(b.year == y).sum()})" for y in range(2021, 2027))
            out.append(f"| {idea} | {pct(b.ret.mean())} ({len(b)}), win {np.mean(b.ret > 0):.0%} | "
                       f"{pct(nb.ret.mean())} ({len(nb)}) | {pct(s[s.deep].ret.mean())} ({s.deep.sum()}) | {yrs} |")
            print(out[-1], flush=True)
        out.append("")
        r = sig[(sig.idea == "relief") & sig.deep & sig.ret.notna()]
        per_day = r.groupby("day").ret.mean()
        out.append(f"Relief in deep bear by event day ({len(per_day)} days, {np.mean(per_day > 0):.0%} positive): " + ", ".join(
            f"{pd.Timestamp(d * 86400, unit='s'):%Y-%m-%d} {pct(v)}" for d, v in per_day.items()) + "\n")
        print(out[-1], flush=True)
    (Path(__file__).resolve().parent / "results" / "bear_shorts.md").write_text("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
