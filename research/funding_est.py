"""Binance funding from the archive: the monthly fundingRate files where they exist, and for days not yet in a
monthly file an estimate from the 1h premium-index klines (daily files):
    rate = clamp((P + clamp(0.01% - P, -0.05%, +0.05%)) * N / 8, floor, cap)
P = mean premium index over the N-hour interval before the settlement. N, floor and cap come from the latest
monthly file (floor/cap default ±2% for 4h and 1h symbols, ±0.75% for 8h)."""

import zipfile

import numpy as np
import pandas as pd

from binance_data import _fetch


def month_file(sym, month):
    p = _fetch(f"data/futures/um/monthly/fundingRate/{sym}/{sym}-fundingRate-{month}.zip")
    if p is None:
        return None
    with zipfile.ZipFile(p) as z:
        df = pd.read_csv(z.open(z.namelist()[0]))
    df.columns = [c.lower() for c in df.columns]
    return df


def premium_hours(sym, days):
    parts = []
    for d in days:
        p = _fetch(f"data/futures/um/daily/premiumIndexKlines/{sym}/1h/{sym}-1h-{d}.zip")
        if p is None:
            continue
        with zipfile.ZipFile(p) as z:
            df = pd.read_csv(z.open(z.namelist()[0]), header=None)
        if not str(df.iloc[0, 0]).isdigit():
            df = df.iloc[1:]
        parts.append(pd.Series(df[4].astype(float).to_numpy(), index=df[0].astype("int64").to_numpy() // 3_600_000))
    return pd.concat(parts).sort_index() if parts else pd.Series(dtype=float)


def estimate(prem, N, start_h, end_h, floor, cap):
    """Settlement hour -> estimated rate for every N-hour settlement in [start_h, end_h)."""
    out = {}
    first = -(-start_h // N) * N
    for T in range(first, end_h, N):
        w = prem.reindex(range(T - N, T)).dropna()
        if len(w) < N / 2:
            continue
        P = float(w.mean())
        out[T] = float(np.clip((P + np.clip(1e-4 - P, -5e-4, 5e-4)) * N / 8, floor, cap))
    return out


def calibrate(syms_list, month="2026-11", days=None):
    days = days or [d.strftime("%Y-%m-%d") for d in pd.date_range(f"{month}-15", f"{month}-30")]
    est_all, act_all = [], []
    for s in syms_list:
        f = month_file(s, month)
        if f is None:
            continue
        N = int(round(f.funding_interval_hours.iloc[-1]))
        prem = premium_hours(s, days)
        if prem.empty:
            continue
        e = estimate(prem, N, int(prem.index.min()) + N, int(prem.index.max()) + 1, -0.02, 0.02)
        act = dict(zip(f.calc_time.to_numpy() // 3_600_000 + 0, f.last_funding_rate.to_numpy()))
        for T, v in e.items():
            for k in (T, T - 1):
                if k in act:
                    est_all.append(v); act_all.append(act[k]); break
    e, a = np.array(est_all), np.array(act_all)
    return len(e), float(np.corrcoef(e, a)[0, 1]), np.polyfit(e, a, 1), float(np.mean(np.abs(e - a)))
