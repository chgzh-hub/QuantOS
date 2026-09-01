"""Strategy metadata and non-approval lifecycle operations."""

from uuid import UUID

from quantos.core.correlation import new_correlation_id
from quantos.core.enums import AuditAction, AuditEntityType, StrategyStatus
from quantos.core.models import (
    AuditRecord,
    Strategy,
    StrategySpecification,
    StrategyVersion,
)
from quantos.core.strategy_exceptions import (
    ImmutableStrategyVersionError,
    InvalidStrategyTransitionError,
    StrategyGovernanceError,
    StrategyVersionNotFoundError,
)
from quantos.core.strategy_hashing import (
    hash_strategy_code,
    hash_strategy_specification,
)
from quantos.persistence.repositories import (
    StrategyRepository,
    StrategyVersionRepository,
)
from quantos.persistence.uow import StrategyGovernanceUnitOfWork

NON_APPROVAL_TRANSITIONS: dict[StrategyStatus, frozenset[StrategyStatus]] = {
    StrategyStatus.DRAFT: frozenset({StrategyStatus.TESTING}),
    StrategyStatus.TESTING: frozenset(
        {StrategyStatus.DRAFT, StrategyStatus.BACKTESTED}
    ),
    StrategyStatus.BACKTESTED: frozenset(
        {StrategyStatus.TESTING, StrategyStatus.PAPER}
    ),
    StrategyStatus.PAPER: frozenset({StrategyStatus.BACKTESTED}),
}


def require_complete_provenance(version: StrategyVersion) -> None:
    missing = [
        name
        for name, value in (
            ("spec_hash", version.spec_hash),
            ("code_hash", version.code_hash),
            ("git_commit", version.git_commit),
        )
        if value is None
    ]
    if missing:
        raise InvalidStrategyTransitionError(
            f"Strategy provenance is incomplete: {', '.join(missing)}."
        )


class StrategyVersionService:
    """Create governed metadata and perform only non-approval transitions."""

    def __init__(
        self,
        strategies: StrategyRepository,
        versions: StrategyVersionRepository,
        unit_of_work: StrategyGovernanceUnitOfWork,
    ) -> None:
        self._strategies = strategies
        self._versions = versions
        self._unit_of_work = unit_of_work

    async def create_strategy(
        self, strategy_code: str, name: str, description: str | None = None
    ) -> Strategy:
        return await self._strategies.add(
            Strategy(
                strategy_code=strategy_code,
                name=name,
                description=description,
            )
        )

    async def create_version(
        self,
        strategy_id: UUID,
        version: str,
        *,
        code_source: str | bytes | None = None,
        git_commit: str | None = None,
        notes: str | None = None,
    ) -> StrategyVersion:
        if await self._strategies.get_by_id(strategy_id) is None:
            raise StrategyGovernanceError("Strategy was not found.")
        entity = StrategyVersion(
            strategy_id=strategy_id,
            version=version,
            code_hash=(
                hash_strategy_code(code_source) if code_source is not None else None
            ),
            git_commit=git_commit,
            notes=notes,
        )
        return await self._versions.add(entity)

    async def save_specification(
        self,
        strategy_version_id: UUID,
        specification: StrategySpecification,
    ) -> StrategyVersion:
        version = await self._get_version(strategy_version_id)
        if version.status is not StrategyStatus.DRAFT:
            raise ImmutableStrategyVersionError(
                "Only a draft version can receive its formal specification."
            )
        if (
            specification.strategy_id != version.strategy_id
            or specification.version != version.version
        ):
            raise StrategyGovernanceError(
                "Specification identity does not match the strategy version."
            )
        specification_hash = hash_strategy_specification(specification)
        return await self._unit_of_work.attach_specification(
            strategy_version_id,
            StrategyStatus.DRAFT,
            specification,
            specification_hash,
        )

    async def set_code_provenance(
        self,
        strategy_version_id: UUID,
        source: str | bytes,
        git_commit: str,
    ) -> StrategyVersion:
        version = await self._get_version(strategy_version_id)
        if version.status is not StrategyStatus.DRAFT:
            raise ImmutableStrategyVersionError(
                "Code provenance cannot be changed after draft status."
            )
        code_hash = hash_strategy_code(source)
        if version.code_hash is not None or version.git_commit is not None:
            if version.code_hash == code_hash and version.git_commit == git_commit:
                return version
            raise ImmutableStrategyVersionError(
                "Code provenance is already fixed; create a new version."
            )
        validated = StrategyVersion.model_validate(
            {
                **version.model_dump(),
                "code_hash": code_hash,
                "git_commit": git_commit,
            }
        )
        assert validated.code_hash is not None
        assert validated.git_commit is not None
        return await self._unit_of_work.set_provenance(
            strategy_version_id,
            StrategyStatus.DRAFT,
            validated.code_hash,
            validated.git_commit,
        )

    async def transition(
        self, strategy_version_id: UUID, new_status: StrategyStatus
    ) -> StrategyVersion:
        version = await self._get_version(strategy_version_id)
        allowed = NON_APPROVAL_TRANSITIONS.get(version.status, frozenset())
        if new_status not in allowed:
            raise InvalidStrategyTransitionError(
                "Transition "
                f"{version.status.value} -> {new_status.value} is not allowed."
            )
        if new_status is not StrategyStatus.DRAFT:
            require_complete_provenance(version)
        correlation_id = new_correlation_id()
        audit = AuditRecord(
            correlation_id=correlation_id,
            entity_type=AuditEntityType.STRATEGY_VERSION,
            entity_id=str(strategy_version_id),
            action=AuditAction.STATE_CHANGE,
            source="strategy-version-service",
            message="Strategy version lifecycle state changed.",
            metadata={
                "from_status": version.status.value,
                "to_status": new_status.value,
            },
        )
        return await self._unit_of_work.transition(
            strategy_version_id,
            version.status,
            new_status,
            audit,
        )

    async def _get_version(self, strategy_version_id: UUID) -> StrategyVersion:
        version = await self._versions.get_by_id(strategy_version_id)
        if version is None:
            raise StrategyVersionNotFoundError("Strategy version was not found.")
        return version
