# M6-05 Runtime Provider Configuration

M6-05 separates runtime configuration presence from provider validation and from
trading authorization. The current process has no complete QMT or Alpaca
configuration, so both providers remain `CONFIGURATION_PENDING` and no network
smoke was attempted.

## Safe configuration contract

The following names are documented in `.env.example` with empty values:

### QMT gateway

- `QUANTOS_QMT_GATEWAY_HOST`
- `QUANTOS_QMT_GATEWAY_PORT`
- `QUANTOS_QMT_GATEWAY_ID`
- `QUANTOS_QMT_GATEWAY_SECURITY_MODE`
- `QUANTOS_QMT_GATEWAY_CREDENTIAL_REFERENCE`
- `QUANTOS_QMT_EXPECTED_PROVIDER_FAMILY`

The credential field must be a reference such as an environment, Keychain, or
file reference. It must not contain the credential itself. QMT/XtData remains a
Windows-gateway-only dependency; the macOS QuantOS process must not import its
Windows SDK.

### Alpaca market data

- `QUANTOS_ALPACA_API_KEY`
- `QUANTOS_ALPACA_API_SECRET`
- `QUANTOS_ALPACA_FEED`
- `QUANTOS_ALPACA_MARKET_DATA_ENDPOINT`

These values belong only in a secure local runtime environment. They must not be
entered in chat, committed, written to artifacts, or persisted in PostgreSQL.

## Discovery behavior

Discovery reduces every value immediately to `PRESENT`, `ABSENT`, or
`INVALID_FORMAT`. The result retains no secret, performs no network call, and
cannot authorize Paper or Live trading.
