## KRW listings by the kimchi premium at the first trade (+30 min entry, TP −15% / stop +15% / 48h)

ratio = KRW price of the first 1m candle / perp USD price at that minute (the live bot's check skips outside 1,100..1,800); premium = ratio / Bithumb KRW-USDT − 1.

### Slippage 0.1%: 175 KRW listings with prices and a trade

| group | trades | per trade | win | worst | upbit / bithumb |
|---|---|---|---|---|---|
| all | 175 | +3.4% | 70% | -19% | +4.3% (83) / +2.7% (92) |
| **bot takes (ratio 1,100..1,800)** | 161 | +3.5% | 71% | -17% | +4.9% (73) / +2.4% (88) |
| **bot skips (ratio > 1,800)** | 14 | +2.3% | 64% | -19% | +0.1% (10) / +7.7% (4) |
| premium -100%..+5% | 127 | +3.7% | 72% | -16% | +5.4% (44) / +2.7% (83) |
| premium +5%..+15% | 23 | +2.0% | 61% | -17% | +2.3% (20) / +0.2% (3) |
| premium +15%..+30% | 12 | +9.5% | 92% | -16% | +9.1% (11) / +13.8% (1) |
| premium +30%..+60% | 8 | -1.1% | 62% | -19% | -1.6% (7) / +2.3% (1) |
| premium +60% or more | 3 | -0.3% | 33% | -16% | -15.7% (1) / +7.3% (2) |

### Slippage 0.3%: 175 KRW listings with prices and a trade

| group | trades | per trade | win | worst | upbit / bithumb |
|---|---|---|---|---|---|
| all | 175 | +3.1% | 69% | -20% | +4.0% (83) / +2.3% (92) |
| **bot takes (ratio 1,100..1,800)** | 161 | +3.2% | 70% | -18% | +4.6% (73) / +2.0% (88) |
| **bot skips (ratio > 1,800)** | 14 | +2.1% | 64% | -20% | -0.1% (10) / +7.5% (4) |
| premium -100%..+5% | 127 | +3.3% | 70% | -17% | +5.1% (44) / +2.3% (83) |
| premium +5%..+15% | 23 | +1.8% | 61% | -18% | +2.1% (20) / -0.2% (3) |
| premium +15%..+30% | 12 | +9.4% | 92% | -16% | +9.0% (11) / +13.8% (1) |
| premium +30%..+60% | 8 | -1.4% | 62% | -20% | -1.9% (7) / +2.0% (1) |
| premium +60% or more | 3 | -0.7% | 33% | -16% | -16.3% (1) / +7.1% (2) |

### Listings the bot's check would skip (ratio > 1,800)

| listing (UTC) | venue | coin | ratio | premium | return (0.3%) |
|---|---|---|---|---|---|
| 2023-12-18 10:00 | upbit | ASTR | 1,813 | +33% | +14.9% |
| 2024-01-25 07:00 | bithumb | ARK | 2,279 | +66% | +14.9% |
| 2024-02-07 05:00 | upbit | ID | 2,015 | +47% | -19.5% |
| 2024-03-14 05:00 | bithumb | CVC | 2,608 | +84% | -0.6% |
| 2024-09-13 10:00 | upbit | CKB | 4,131 | +207% | -16.3% |
| 2024-11-14 02:00 | upbit | PEPE | 1,847 | +30% | +15.0% |
| 2025-03-21 08:00 | upbit | ORCA | 2,179 | +47% | +3.6% |
| 2025-04-04 07:00 | upbit | FIL | 2,059 | +40% | +9.7% |
| 2025-09-05 08:00 | upbit | RED | 2,066 | +48% | -18.8% |
| 2025-10-15 05:00 | upbit | YGG | 1,837 | +22% | +13.4% |
| 2025-11-24 15:00 | bithumb | MON | 1,800 | +19% | - |
| 2025-11-26 06:00 | upbit | PLUME | 1,992 | +33% | +13.1% |
| 2025-12-16 08:00 | bithumb | EDEN | 1,857 | +25% | +13.8% |
| 2026-06-16 05:00 | bithumb | SPACE | 2,153 | +43% | +2.0% |
| 2026-10-06 11:00 | upbit | NMR | 1,859 | +38% | -16.3% |
