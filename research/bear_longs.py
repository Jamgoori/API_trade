"""Long ideas for a falling market: buy what holds up or rises while BTC is below its 50-day average.

Every idea buys at the next 00:00 UTC (09:00 KST) open, market; coins ranked 1..150 by 30-day volume with 45+
days of history, BTC/ETH/SOL excluded.

  strongest  the 10 coins with the best 14-day return (relative strength)
  breakout   daily close above the highest high of the previous 30 days
  resilient  the majors (BTC/ETH/SOL average) fell 4%+ on the day: the 10 coins that fell least / rose most
  up_on_red  the majors fell 3%+ and the coin rose +5..+20% (smaller than the +20% pumps of README 30)
  random     10 random coins from the same universe
"""

from pathlib import Path

import numpy as np
import pandas as pd

import tp_grid as g
from bear_shorts import daily
from long_side import long_outcome
from nov_extend import extended
from short_study import H_DAY, pct, volume_ranks

EXITS = ((0.08, 0.30, 7), (0.15, 0.15, 2), (0.30, 0.20, 7))   # take-profit, stop, days
IDEAS = ("strongest", "breakout", "resilient", "up_on_red", "random")
SLIP, STOP_SLIP = 0.003, 0.01


def main():
    syms = extended("2026-11-30")
    d0, ranks, _ = volume_ranks(syms)
    close, low = daily(syms)
    high = pd.DataFrame(np.nan, index=close.index, columns=close.columns)
    for k, s in syms.items():
        days = (s.t0 + np.arange(s.n)) // H_DAY
        hi = pd.Series(s.high).groupby(days).max()
        hi = hi[hi.index.isin(high.index)]
        high.loc[hi.index, k] = hi.to_numpy()
    btc = close["BTCUSDT"]
    bear = (btc < btc.rolling(50).mean()).to_dict()
    deep = (btc / btc.shift(30) - 1 < -0.15).to_dict()
    mj = ["BTCUSDT", "ETHUSDT", "SOLUSDT"]
    majors = (close[mj] / close[mj].shift(1) - 1).mean(axis=1)
    r14 = close / close.shift(14) - 1
    r1 = close / close.shift(1) - 1
    high30 = high.shift(1).rolling(30).max()
    old = close.shift(45).notna()
    rng = np.random.default_rng(0)
    rows = []
    for d in close.index[60:-1]:
        if d not in ranks.index:
            continue
        rk = ranks.loc[d]
        uni = [c for c in close.columns if rk.get(c, np.nan) <= 150 and old.at[d, c] and not np.isnan(close.at[d, c])
               and c not in mj]
        if len(uni) < 20:
            continue
        reg = bool(bear[d])
        rows += [(c, d, "strongest", reg) for c in r14.loc[d, uni].dropna().nlargest(10).index]
        rows += [(c, d, "breakout", reg) for c in uni if close.at[d, c] > high30.at[d, c]]
        if majors[d] <= -0.04:
            rows += [(c, d, "resilient", reg) for c in r1.loc[d, uni].dropna().nlargest(10).index]
        if majors[d] < -0.03:
            rows += [(c, d, "up_on_red", reg) for c in uni if 0.05 <= r1.at[d, c] < 0.20]
        rows += [(c, d, "random", reg) for c in rng.choice(uni, 10, replace=False)]
    sig = pd.DataFrame(rows, columns=["sym", "day", "idea", "bear"])
    sig["year"] = pd.to_datetime(sig.day * 86400, unit="s").dt.year
    sig["deep"] = sig.day.map(deep).fillna(False).astype(bool)
    g.SLIP = 0.0  # Paths divides by (1 - SLIP); entry_px already holds the long's fill
    sig["entry_px"] = [syms[r.sym].open[(r.day + 1) * H_DAY - syms[r.sym].t0] * (1 + SLIP)
                       if (r.day + 1) * H_DAY - syms[r.sym].t0 < syms[r.sym].n else np.nan for r in sig.itertuples()]
    sig = sig[sig.entry_px.notna()].reset_index(drop=True)
    P = g.Paths(syms, sig, 7 * H_DAY + 1)
    out = ["## Long ideas by BTC regime (BTC below its 50-day average = bear), slippage 0.3%\n"]
    for tp, stop, hold in EXITS:
        sig["ret"] = long_outcome(P, tp, stop, hold * H_DAY, SLIP, STOP_SLIP)
        out += [f"### Take-profit +{tp:.0%}, stop −{stop:.0%}, {hold} days: per trade (trades)\n",
                "| idea | bear | not bear | deep bear | bear by year: " + " / ".join(str(y) for y in range(2021, 2027)) + " |",
                "|---|---|---|---|---|"]
        for idea in IDEAS:
            s = sig[(sig.idea == idea) & sig.ret.notna()]
            b, nb = s[s.bear], s[~s.bear]
            yrs = " / ".join(f"{pct(b[b.year == y].ret.mean())} ({(b.year == y).sum()})" for y in range(2021, 2027))
            out.append(f"| {idea} | {pct(b.ret.mean())} ({len(b)}), win {np.mean(b.ret > 0):.0%} | "
                       f"{pct(nb.ret.mean())} ({len(nb)}) | {pct(s[s.deep].ret.mean())} ({s.deep.sum()}) | {yrs} |")
            print(out[-1], flush=True)
        out.append("")
    (Path(__file__).resolve().parent / "results" / "bear_longs.md").write_text("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
