# First Governed Real-Market OOS Research

M1-10 executed the first fixed chronological real-market experiment entirely from
the frozen M1-10A Dataset Snapshot. It did not call Tiingo, Alpha Vantage, or any
other Provider. The experiment is research evidence only: it does not approve,
rank, recommend, or make the strategy eligible for live use.

## Frozen protocol

- Base Snapshot: `7f2681d2-0617-4dd8-a032-43f7feb6a74e`
- Base hash: `600c86c8a8a93c7f6856464b6066f9ac844c85aa81e34819ded705de03b726a3`
- Dataset: 775 SPY/ARCX raw/NONE daily Bars, 775 sessions, 13 cash dividends
- DEV: `[2022-01-01T00:00:00Z, 2023-01-01T00:00:00Z)`
- Validation: `[2023-01-01T00:00:00Z, 2024-01-01T00:00:00Z)`
- OOS: `[2024-01-01T00:00:00Z, 2025-01-01T00:00:00Z)`
- Strategy: `SimpleTrendFilterResearch`, `sma_period=5`, `quantity=1`
- Benchmark: `BuyAndHoldBenchmark`, `quantity=1`
- Every run: 10,000 USD, 1d, raw/NONE, NEXT_BAR_CLOSE, seed 0
- Accounting: `EXPLICIT_RAW_ACTIONS`, version 1
- Synthetic research costs: 0.001 proportional commission and 5 bps slippage
- Plan hash: `b9327445b66192f0057cfb58b2e61449f6d6f1da8f10947dfc84ad745ed99980`

The execution order is DEV Benchmark, DEV Strategy, Validation Benchmark,
Validation Strategy, OOS Benchmark, OOS Strategy. OOS cannot begin until the
Base, plan, three child Snapshots, both runtime provenances, costs, accounting,
and execution assumptions pass the immutable OOS seal.

## Evaluation facts

| Split | Run | Bars | Trades | Ending equity | Total return | CAGR | Max drawdown | Volatility | Sharpe | Turnover | Cost | Dividend income | Actions |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| DEV | Benchmark | 251 | 1 | 9910.484114225 | -0.0089515885775 | -0.009056310543724688 | -0.0117167285775 | 0.009898995311059734 | -0.9106848568545038 | 0.048100631501550130 | 0.716563775 | 6.320678 | 4 |
| DEV | Strategy | 251 | 77 | 9870.618960085 | -0.0129381039915 | -0.013089154147848836 | -0.0129381039915 | 0.006836519831151291 | -1.9166318420490405 | 3.164362985239177144 | 47.128448915 | 3.147409 | 4 |
| Validation | Benchmark | 250 | 1 | 10097.607981120 | 0.009760798112 | 0.009903641298767418 | -0.004518075213539356 | 0.005453141596086597 | 1.8054728361162233 | 0.038220594404467833 | 0.575831880 | 6.633813 | 4 |
| Validation | Strategy | 250 | 69 | 10020.505234320 | 0.002050523432 | 0.002080415219491982 | -0.003743533800021149 | 0.004149137444983961 | 0.5017150796255165 | 2.938081933225667488 | 44.078578680 | 6.633813 | 4 |
| OOS | Benchmark | 252 | 1 | 10123.651620605 | 0.0123651620605 | 0.012407630841801076 | -0.004701585691414128 | 0.006762865885350474 | 1.8278318218036080 | 0.046554852568279037 | 0.703419395 | 7.065040 | 4 |
| OOS | Strategy | 252 | 70 | 9966.234105925 | -0.0033765894075 | -0.003388095718167339 | -0.004971872507145678 | 0.004931411598001546 | -0.6861405600668967 | 3.800864341376883660 | 56.969855075 | 3.353961 | 4 |

The unfavorable results are retained. They did not cause parameter, cost,
range, strategy-rule, or Benchmark changes.

## Reproducibility and observation

Two complete rounds produced 12 distinct persisted Backtest Run IDs. Matching
run input, result, metrics, comparison, and child Snapshot hashes were identical.
Both rounds produced experiment result hash
`998a05c2ee5c40a5ce158390fffd69dd78cd56d631211b767dbf5057cd0d776a`.

After the first successful sealed OOS execution, QuantOS persisted the fact:

> 2024 has now been observed

Future research influenced by M1-10 must not describe this 2024 interval as
strict unseen OOS.

## Safe execution

The resumable local command is:

```bash
uv run python -m scripts.run_real_market_oos_research
```

`QUANTOS_DB_PASSWORD` may be supplied only as a runtime environment variable.
It must not be printed, stored in `.env`, written into artifacts, or committed.
The script uses only the frozen Snapshot and PostgreSQL research persistence;
Provider calls remain zero.
