## Overheated KRW listings: short once the kimchi premium has come down (slippage 0.3%)

15 listings opened above +30% premium or above 1,800 KRW per USD (the live bot skips the latter). Premium read at hourly closes for 72h; short at the next hour's open once it is at or below the target.

| listing | venue | coin | premium at open | +30 min short (now) | first ≤+30%: hour / return | first ≤+20%: hour / return | first ≤+10%: hour / return | first ≤+5%: hour / return |
|---|---|---|---|---|---|---|---|---|
| 2023-12-18 | upbit | ASTR | +33% | +14.9% | 1h / +14.3% | 1h / +14.3% | 1h / +14.3% | 2h / +14.3% |
| 2024-01-25 | bithumb | ARK | +66% | +14.9% | 3h / +14.8% | 3h / +14.8% | 3h / +14.8% | 3h / +14.8% |
| 2024-02-07 | upbit | ID | +47% | -19.5% | 2h / -22.8% | 2h / -22.8% | 3h / -19.4% | 9h / -21.4% |
| 2024-03-14 | bithumb | CVC | +84% | -0.6% | 68h / -0.6% | never | never | never |
| 2024-09-13 | upbit | CKB | +207% | -16.3% | 4h / -21.9% | 5h / -21.9% | 5h / -21.9% | 5h / -21.9% |
| 2024-11-14 | upbit | PEPE | +30% | +15.0% | 1h / +15.0% | 1h / +15.0% | 1h / +15.0% | 1h / +15.0% |
| 2025-03-21 | upbit | ORCA | +47% | +3.6% | 4h / +7.6% | 4h / +7.6% | 8h / -30.2% | 8h / -30.2% |
| 2025-04-04 | upbit | FIL | +40% | +9.7% | 1h / +7.5% | 1h / +7.5% | 1h / +7.5% | 1h / +7.5% |
| 2025-09-05 | upbit | RED | +48% | -18.8% | 1h / -19.3% | 2h / -16.3% | 2h / -16.3% | 2h / -16.3% |
| 2025-10-15 | upbit | YGG | +22% | +13.4% | 1h / +13.7% | 1h / +13.7% | 2h / +13.4% | 2h / +13.4% |
| 2025-11-24 | bithumb | MON | +19% | - | 1h / -16.3% | 1h / -16.3% | 1h / -16.3% | 1h / -16.3% |
| 2025-11-26 | upbit | PLUME | +33% | +13.1% | 1h / +12.2% | 2h / +14.2% | 12h / +9.8% | 46h / +9.3% |
| 2025-12-16 | bithumb | EDEN | +25% | +13.8% | 1h / +14.1% | 1h / +14.1% | 5h / +9.9% | 5h / +9.9% |
| 2026-06-16 | bithumb | SPACE | +43% | +2.0% | 1h / +5.1% | 1h / +5.1% | 2h / +12.5% | 2h / +12.5% |
| 2026-10-06 | upbit | NMR | +38% | -16.3% | 1h / +5.3% | 2h / +7.8% | 2h / +7.8% | 4h / +10.7% |

| entry | trades | per trade | win |
|---|---|---|---|
| +30 min (as the backtest; the live bot skips ratio > 1,800) | 14 | +2.1% | 64% |
| first hourly premium ≤ +30% | 15 | +1.9% | 67% |
| first hourly premium ≤ +20% | 14 | +2.6% | 71% |
| first hourly premium ≤ +10% | 14 | +0.1% | 64% |
| first hourly premium ≤ +5% | 14 | +0.1% | 64% |
