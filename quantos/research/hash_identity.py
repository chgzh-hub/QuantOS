"""Explicit vocabulary and frozen identities for historical research hashes."""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType
from typing import Annotated, Self

from pydantic import StringConstraints, model_validator

from quantos.core.models.base import DomainModel
from quantos.core.types import NonEmptyStr

Sha256Hex = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class HistoricalHashKind(StrEnum):
    BUSINESS_HASH = "BUSINESS_HASH"
    ARTIFACT_HASH = "ARTIFACT_HASH"
    FILE_SHA256 = "FILE_SHA256"
    SNAPSHOT_HASH = "SNAPSHOT_HASH"
    REGISTRY_HASH = "REGISTRY_HASH"
    MANIFEST_HASH = "MANIFEST_HASH"


HASH_FIELD_VOCABULARY: Mapping[str, HistoricalHashKind] = MappingProxyType(
    {
        "protocol_hash": HistoricalHashKind.BUSINESS_HASH,
        "bound_dataset_hash": HistoricalHashKind.BUSINESS_HASH,
        "formal_result_hash": HistoricalHashKind.BUSINESS_HASH,
        "attribution_hash": HistoricalHashKind.BUSINESS_HASH,
        "ledger_hash": HistoricalHashKind.BUSINESS_HASH,
        "artifact_hash": HistoricalHashKind.ARTIFACT_HASH,
        "file_sha256": HistoricalHashKind.FILE_SHA256,
        "snapshot_hash": HistoricalHashKind.SNAPSHOT_HASH,
        "registry_hash": HistoricalHashKind.REGISTRY_HASH,
        "manifest_hash": HistoricalHashKind.MANIFEST_HASH,
    }
)

FROZEN_RESEARCH_BUSINESS_HASHES: Mapping[str, str] = MappingProxyType(
    {
        "protocol_hash": (
            "cdbd159e17191172f9926b83a373a466c7322757a85c0134bbdba71f1c631fa8"
        ),
        "bound_dataset_hash": (
            "b2c34392e4b2f8352cac70fbcfb085b0159ae30f49e23dc278e48c8e195e2a62"
        ),
        "formal_result_hash": (
            "c12d400db41a373314b0a1fb41d223fe505eb44d7b07cd800fe8720d6a5f4ffb"
        ),
        "attribution_hash": (
            "1cda1b0c0e2ea7402119f670a04efa12822e3de186fbed590b97931dc5c6b898"
        ),
        "ledger_hash": (
            "5f7f5edaa58d4decb5034140788f2932f3e53fb818166f7d55893a01eb1df7eb"
        ),
    }
)


class HistoricalHashIdentity(DomainModel):
    """A hash whose field name and semantic kind cannot be conflated."""

    field_name: NonEmptyStr
    kind: HistoricalHashKind
    value: Sha256Hex

    @classmethod
    def create(cls, *, field_name: str, value: str) -> HistoricalHashIdentity:
        kind = HASH_FIELD_VOCABULARY.get(field_name)
        if kind is None:
            raise ValueError("Hash field name is outside the explicit vocabulary.")
        return cls(field_name=field_name, kind=kind, value=value)

    @model_validator(mode="after")
    def validate_semantics(self) -> Self:
        expected = HASH_FIELD_VOCABULARY.get(self.field_name)
        if expected is None:
            raise ValueError("Hash field name is outside the explicit vocabulary.")
        if self.kind is not expected:
            raise ValueError("Hash kind does not match its explicit field name.")
        return self


def validate_frozen_research_business_hashes(
    observed: Mapping[str, str],
) -> tuple[HistoricalHashIdentity, ...]:
    """Fail closed unless every authoritative business identity matches exactly."""

    if set(observed) != set(FROZEN_RESEARCH_BUSINESS_HASHES):
        raise ValueError("Frozen research business hash set is incomplete.")
    identities = tuple(
        HistoricalHashIdentity.create(field_name=name, value=observed[name])
        for name in FROZEN_RESEARCH_BUSINESS_HASHES
    )
    if any(
        identity.value != FROZEN_RESEARCH_BUSINESS_HASHES[identity.field_name]
        for identity in identities
    ):
        raise ValueError("Frozen research business hash identity changed.")
    return identities
