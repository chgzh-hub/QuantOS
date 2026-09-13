"""M1-17R2 historical hash identity vocabulary tests."""

import pytest
from pydantic import ValidationError

from quantos.research.hash_identity import (
    FROZEN_RESEARCH_BUSINESS_HASHES,
    HistoricalHashIdentity,
    HistoricalHashKind,
    validate_frozen_research_business_hashes,
)


def test_business_hash_and_file_sha256_have_distinct_names_and_kinds() -> None:
    business = HistoricalHashIdentity.create(
        field_name="protocol_hash",
        value=FROZEN_RESEARCH_BUSINESS_HASHES["protocol_hash"],
    )
    file_identity = HistoricalHashIdentity.create(
        field_name="file_sha256",
        value="1cbb858f71e15dcf1fb395205d65d10115ae87291385e00b69eaaf8ae23b8c40",
    )
    assert business.kind is HistoricalHashKind.BUSINESS_HASH
    assert file_identity.kind is HistoricalHashKind.FILE_SHA256
    assert business.field_name != file_identity.field_name


def test_wrong_or_ambiguous_hash_label_fails_closed() -> None:
    with pytest.raises(ValueError, match="explicit vocabulary"):
        HistoricalHashIdentity.create(field_name="M1-12 Hash", value="1" * 64)
    with pytest.raises(ValueError, match="explicit vocabulary"):
        HistoricalHashIdentity.create(field_name="historical_hash", value="1" * 64)
    with pytest.raises(ValidationError, match="does not match"):
        HistoricalHashIdentity(
            field_name="protocol_hash",
            kind=HistoricalHashKind.FILE_SHA256,
            value="1" * 64,
        )


def test_frozen_business_hashes_match_exact_authoritative_identities() -> None:
    identities = validate_frozen_research_business_hashes(
        FROZEN_RESEARCH_BUSINESS_HASHES
    )
    assert len(identities) == 5
    assert all(item.kind is HistoricalHashKind.BUSINESS_HASH for item in identities)


def test_changed_or_incomplete_frozen_business_hashes_fail_closed() -> None:
    changed = dict(FROZEN_RESEARCH_BUSINESS_HASHES)
    changed["ledger_hash"] = "0" * 64
    with pytest.raises(ValueError, match="identity changed"):
        validate_frozen_research_business_hashes(changed)
    incomplete = dict(FROZEN_RESEARCH_BUSINESS_HASHES)
    incomplete.pop("ledger_hash")
    with pytest.raises(ValueError, match="incomplete"):
        validate_frozen_research_business_hashes(incomplete)
