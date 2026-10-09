# M6-06 Local Provider User Checklist

## Windows QMT

1. Prepare a Windows machine.
2. Install the broker-provided QMT or MiniQMT client.
3. Confirm market-data permission in the broker UI.
4. Confirm the broker-supplied Python can import `xtquant.xtdata`.
5. Clone the same QuantOS commit or copy `tools/qmt_gateway` to Windows.
6. Configure the non-secret endpoint values from `config.example.env`.
7. For LAN access, configure TLS files and an `ENV:` security reference locally.
8. Run `python -m qmt_gateway.smoke` on Windows.
9. Start the gateway with `start.ps1`.
10. On the Mac, configure the existing `QUANTOS_QMT_*` variables and run:

    ```bash
    .venv/bin/python -m quantos provider doctor --provider qmt
    .venv/bin/python -m quantos provider doctor --provider qmt --smoke
    ```

Do not provide QuantOS with a broker password, trading account, or trading
permission. This gateway is market-data-only.

## Alpaca

1. Create or sign in to an Alpaca account.
2. Obtain API credentials in Alpaca's own UI.
3. Store credentials only in the Mac's local secure environment.
4. Configure the existing QuantOS Alpaca environment variables.
5. Explicitly choose `IEX_LIMITED`, or `SIP_CONSOLIDATED` only when entitled.
6. Run the offline provider doctor.
7. Explicitly run the read-only smoke.

Never paste credentials into chat or copy them into repository files.
