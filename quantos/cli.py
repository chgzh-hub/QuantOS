"""Minimal QuantOS command line interface."""

from __future__ import annotations

import argparse
import asyncio
import os
from datetime import datetime, timezone
from uuid import UUID

from quantos.providers.alpaca.adapter import AlpacaCredentials, AlpacaFeedClass
from quantos.providers.alpaca.read_only_validator import (
    AlpacaMarketDataHttpClient,
    AlpacaReadOnlyValidator,
)
from quantos.providers.doctor import (
    ProviderSelection,
    doctor_exit_code,
    provider_doctor,
)
from quantos.providers.qmt.read_only_validator import (
    QmtGatewayHttpClient,
    QmtGatewayReadOnlyValidator,
)
from quantos.providers.smoke import SmokeCheckState


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="quantos")
    commands = parser.add_subparsers(dest="command", required=True)
    provider = commands.add_parser("provider", help="provider utilities")
    provider_commands = provider.add_subparsers(dest="provider_command", required=True)
    doctor = provider_commands.add_parser("doctor", help="safe provider inspection")
    doctor.add_argument(
        "--provider",
        choices=tuple(item.value for item in ProviderSelection),
        default=ProviderSelection.ALL.value,
    )
    doctor.add_argument(
        "--smoke",
        action="store_true",
        help="explicitly run configured read-only market-data smoke",
    )
    return parser


def _feed(value: str) -> AlpacaFeedClass:
    mapping = {
        "IEX_LIMITED": AlpacaFeedClass.IEX_LIMITED,
        "SIP_CONSOLIDATED": AlpacaFeedClass.SIP_CONSOLIDATED,
    }
    if value not in mapping:
        raise ValueError("ALPACA_FEED_SELECTION_REQUIRED")
    return mapping[value]


async def _smoke(selection: ProviderSelection, discovery: object) -> tuple[str, ...]:
    lines: list[str] = []
    if selection in {ProviderSelection.ALPACA, ProviderSelection.ALL}:
        configured = bool(getattr(discovery, "alpaca_configured"))
        if not configured:
            lines.append("Alpaca smoke: NOT_RUN_CONFIGURATION_MISSING")
        else:
            credentials = AlpacaCredentials.from_environment()
            assert credentials is not None
            feed = _feed(os.environ["QUANTOS_ALPACA_FEED"])
            alpaca_client = AlpacaMarketDataHttpClient(
                endpoint=os.environ["QUANTOS_ALPACA_MARKET_DATA_ENDPOINT"],
                feed=feed,
                credentials=credentials,
            )
            report = await AlpacaReadOnlyValidator(
                client=alpaca_client,
                feed=feed,
                clock=lambda: datetime.now(timezone.utc),
            ).validate_report()
            result = report.result
            lines.extend(
                (
                    f"Alpaca auth: {result.authentication.value}",
                    f"Feed: {result.capability}",
                )
            )
            for evidence in report.instrument_evidence:
                availability = (
                    evidence.quote_availability.value
                    if evidence.quote_availability is not None
                    else SmokeCheckState.NOT_RUN.value
                )
                lines.extend(
                    (
                        f"{evidence.symbol} quote parse: {evidence.quote_parse.value}",
                        f"{evidence.symbol} quote usability: {availability}",
                        f"{evidence.symbol} bar: {evidence.bar_parse.value}",
                        f"{evidence.symbol} quote freshness: "
                        f"{evidence.quote_freshness.value}",
                        f"{evidence.symbol} bar freshness: "
                        f"{evidence.bar_freshness.value}",
                        f"{evidence.symbol} mapping: {evidence.mapping.value}",
                    )
                )
            lines.extend(
                (
                    f"Freshness: {result.freshness.value}",
                    f"Mapping: {result.mapping.value}",
                    f"Alpaca smoke: {result.outcome.value}",
                    f"Trading API calls: {result.trading_calls}",
                )
            )
            if result.reason_codes:
                lines.append(f"Alpaca failure: {','.join(result.reason_codes)}")
    if selection in {ProviderSelection.QMT, ProviderSelection.ALL}:
        configured = bool(getattr(discovery, "qmt_configured"))
        if not configured:
            lines.append("QMT smoke: NOT_RUN_CONFIGURATION_MISSING")
        else:
            identity = UUID(os.environ["QUANTOS_QMT_GATEWAY_ID"])
            qmt_client = QmtGatewayHttpClient(
                host=os.environ["QUANTOS_QMT_GATEWAY_HOST"],
                port=int(os.environ["QUANTOS_QMT_GATEWAY_PORT"]),
                expected_gateway_id=identity,
                security_reference=os.environ[
                    "QUANTOS_QMT_GATEWAY_CREDENTIAL_REFERENCE"
                ],
            )
            result = await QmtGatewayReadOnlyValidator(
                client=qmt_client,
                expected_gateway_id=identity,
                clock=lambda: datetime.now(timezone.utc),
            ).validate()
            lines.extend(
                (
                    f"QMT connectivity: {result.connectivity.value}",
                    f"QMT smoke: {result.outcome.value}",
                    f"Trading API calls: {result.trading_calls}",
                )
            )
    return tuple(lines)


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "provider" and args.provider_command == "doctor":
        selection = ProviderSelection(args.provider)
        discovery, lines = provider_doctor(selection)
        for line in lines:
            print(line)
        if args.smoke:
            try:
                smoke_lines = asyncio.run(_smoke(selection, discovery))
            except Exception:
                print("Provider smoke: FAILED")
                print("Trading API calls: 0")
                return 1
            for line in smoke_lines:
                print(line)
        return doctor_exit_code(discovery)
    return 2
