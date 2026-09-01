"""Precise reusable domain types without implicit financial rounding."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import AfterValidator, Field, StringConstraints

from quantos.core.time import require_timezone_aware

NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
PositiveDecimal = Annotated[Decimal, Field(gt=0)]
NonNegativeDecimal = Annotated[Decimal, Field(ge=0)]
UnitDecimal = Annotated[Decimal, Field(ge=0, le=1)]
UtcDateTime = Annotated[datetime, AfterValidator(require_timezone_aware)]
