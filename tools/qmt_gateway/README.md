# QuantOS Windows QMT Market-Data Gateway

This is a thin, read-only Windows gateway. It imports only the broker-supplied
`xtquant.xtdata` market-data module. It has no strategy, risk, portfolio,
account, order, cancel, or trading capability.

## Prerequisites

1. Use a dedicated Windows machine with the broker-provided QMT/MiniQMT client.
2. Confirm that market-data permission is enabled in the broker UI.
3. Confirm that the broker-supplied Python can import `xtquant.xtdata`.
4. Copy this `tools/qmt_gateway` directory or clone the same QuantOS commit.
5. Configure the variables listed in `config.example.env` in the Windows process
   environment. Do not store broker passwords or tokens in this repository.

The default bind is `127.0.0.1`. A non-loopback address is rejected unless
`TLS_SHARED_SECRET`, a TLS certificate/key, and an `ENV:` credential reference
are configured. Never expose this gateway directly to the public Internet.

## Safe local smoke

From PowerShell in this directory:

```powershell
$env:PYTHONPATH = (Get-Location).Path
python -m qmt_gateway.smoke
```

The smoke imports XtData, connects only to market data, subscribes to
`510300.SH` and `159915.SZ`, waits for quote/bar data, unsubscribes, and exits.
It never queries a trading account and never sends or cancels an order.

## Start the gateway

```powershell
.\start.ps1
```

Read-only endpoints are `/health`, `/ready`, `/heartbeat`, `/quote`, and `/bar`.
Health means that the process and provider boundary are alive. Readiness also
requires XtData loaded, provider connected, both subscriptions active, and
market data received in the current boot. Every process restart creates a new
boot identity; the Mac validator rejects stale boot identities and sequences.
