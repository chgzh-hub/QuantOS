# M6-06 Alpaca Local Market-Data Setup

This setup is for read-only U.S. market data. It does not configure or call the
Alpaca Trading API and does not enable QuantOS Paper or Live trading.

## Beginner-safe steps

1. Create or sign in to your Alpaca account in Alpaca's own website.
2. Generate or retrieve API credentials in Alpaca's UI.
3. Keep the values only in your Mac's local shell environment or an approved
   local secret mechanism. Never paste them into chat, documentation, Git, or
   `.env.example`.
4. Set the existing QuantOS variables locally:

   ```bash
   export QUANTOS_ALPACA_API_KEY="<set-locally>"
   export QUANTOS_ALPACA_API_SECRET="<set-locally>"
   export QUANTOS_ALPACA_FEED="IEX_LIMITED"
   export QUANTOS_ALPACA_MARKET_DATA_ENDPOINT="https://data.alpaca.markets"
   ```

5. Choose the feed explicitly. Use `IEX_LIMITED` unless the Alpaca account is
   confirmed to have SIP access; use `SIP_CONSOLIDATED` only with that confirmed
   entitlement. QuantOS never silently selects SIP.
6. From the repository, inspect configuration without networking:

   ```bash
   .venv/bin/python -m quantos provider doctor --provider alpaca
   ```

7. Only after all fields show `PRESENT`, explicitly run the read-only smoke:

   ```bash
   .venv/bin/python -m quantos provider doctor --provider alpaca --smoke
   ```

The command reports sanitized PASS/FAIL states only. It does not print raw
responses, prices, credentials, credential fingerprints, or account data.

macOS Keychain is not yet integrated with the existing settings mechanism.
Adding a credential manager is deferred rather than improvised in M6-06.
