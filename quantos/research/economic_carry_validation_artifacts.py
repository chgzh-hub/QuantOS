"""Atomic immutable storage for the M1-44 Validation Protocol and Seal."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from quantos.research.economic_carry_validation_models import (
    EconomicCarryValidationProtocol,
    EconomicCarryValidationSeal,
    compute_protocol_hash,
    compute_seal_hash,
)
from quantos.research.exceptions import ResearchProtocolError

_Model = TypeVar("_Model", bound=BaseModel)


class EconomicCarryValidationProtocolStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    @property
    def protocol_path(self) -> Path:
        return self._root / "validation_protocol.json"

    @property
    def seal_path(self) -> Path:
        return self._root / "validation_seal.json"

    def write_protocol(self, value: EconomicCarryValidationProtocol) -> Path:
        return self._write(self.protocol_path, value)

    def write_seal(
        self,
        protocol: EconomicCarryValidationProtocol,
        seal: EconomicCarryValidationSeal,
    ) -> Path:
        if not self.protocol_path.is_file() or self.load_protocol() != protocol:
            raise ResearchProtocolError("Exact Protocol must be durable before Seal.")
        if seal.protocol_hash != protocol.protocol_hash:
            raise ResearchProtocolError("Seal references another Protocol.")
        return self._write(self.seal_path, seal)

    def load_protocol(self) -> EconomicCarryValidationProtocol:
        protocol = self._load(
            self.protocol_path,
            EconomicCarryValidationProtocol,
        )
        if protocol.protocol_hash != compute_protocol_hash(protocol):
            raise ResearchProtocolError("Validation Protocol hash differs.")
        return protocol

    def load_seal(
        self,
        protocol: EconomicCarryValidationProtocol,
    ) -> EconomicCarryValidationSeal:
        seal = self._load(self.seal_path, EconomicCarryValidationSeal)
        if (
            self.load_protocol() != protocol
            or seal.protocol_hash != protocol.protocol_hash
            or seal.validation_snapshot_id != protocol.validation_snapshot_id
            or seal.validation_snapshot_hash != protocol.validation_snapshot_hash
            or seal.selected_parameter_hash
            != protocol.selected_candidate.parameter_hash
            or seal.comparator_parameter_hash != protocol.comparator.parameter_hash
            or seal.forbidden_parameter_hash
            != protocol.forbidden_candidate.parameter_hash
            or seal.strategy_version_id != protocol.strategy_version_id
            or seal.corporate_action_qualification_hash
            != protocol.corporate_action_qualification_hash
            or seal.corporate_action_binding_hash
            != protocol.corporate_action_binding_hash
            or seal.validation_revision_binding_hash
            != protocol.validation_revision_binding_hash
            or seal.corporate_action_component_hashes
            != protocol.corporate_action_component_hashes
            or seal.corporate_action_accounting
            != protocol.corporate_action_accounting
            or seal.execution_cost_hash != protocol.execution_cost_hash
            or seal.future_strategy_run_matrix
            != protocol.future_strategy_run_matrix
            or seal.future_benchmark_runs != protocol.future_benchmark_runs
            or seal.seal_hash != compute_seal_hash(seal)
        ):
            raise ResearchProtocolError("Validation Protocol and Seal differ.")
        return seal

    def _write(self, path: Path, value: BaseModel) -> Path:
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root) or path.is_symlink():
            raise ResearchProtocolError("Unsafe Economic Carry artifact path.")
        content = value.model_dump_json(indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            if path.read_bytes() != content:
                raise ResearchProtocolError("Validation artifact identity conflict.")
            return path
        temporary = path.with_suffix(".tmp")
        if temporary.exists():
            raise ResearchProtocolError("Validation artifact staging conflict.")
        try:
            with temporary.open("xb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except OSError as error:
            raise ResearchProtocolError("Validation artifact write failed.") from error
        return path

    def _load(self, path: Path, model: type[_Model]) -> _Model:
        resolved = path.resolve()
        if (
            not resolved.is_relative_to(self._root)
            or path.is_symlink()
            or not path.is_file()
        ):
            raise ResearchProtocolError("Validation artifact is absent or unsafe.")
        try:
            return model.model_validate_json(path.read_bytes())
        except (OSError, ValidationError, ValueError) as error:
            raise ResearchProtocolError(
                "Validation artifact failed integrity validation."
            ) from error
