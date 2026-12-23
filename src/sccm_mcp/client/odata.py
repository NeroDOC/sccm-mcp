"""OData query builder.

``$filter`` is never assembled from raw input: callers pass typed clauses, field names must be in
the entity's allow-list, string values must match a strict character set (and have quotes doubled
as defence in depth), numbers must be integers, and ``$top`` is capped.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sccm_mcp.errors import ValidationFailure

# No quotes or slashes. ( ) + are common in software names and inert inside a quoted literal.
_SAFE_VALUE = re.compile(r"[\w .\-@{}:\\()+]{1,128}")
_FIELD = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}")
COLLECTION_ID = re.compile(r"[A-Za-z0-9]{8}")
MAX_INT = 2**31 - 1


@dataclass(frozen=True)
class Entity:
    """An AdminService entity set and the properties we are willing to query."""

    path: str  # e.g. "wmi/SMS_R_System"
    fields: frozenset[str]
    verified: bool = True  # False => only exposed when SCCM_MCP_ENABLE_UNVERIFIED=true
    expandable: frozenset[str] = field(default_factory=frozenset)


Scalar = str | int | bool


def quote_string(value: str) -> str:
    """Validate and render a string literal."""
    if not _SAFE_VALUE.fullmatch(value):
        raise ValidationFailure(
            "Value contains unsupported characters; allowed: letters, digits, space, '_', '.', "
            "'-', '@', '{', '}', ':', '\\', '(', ')', '+' (max 128 characters)."
        )
    # AdminService reads the literal as WQL, where a backslash escapes: a single one is HTTP 404.
    return "'" + value.replace("\\", "\\\\").replace("'", "''") + "'"


def render_literal(value: Scalar) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        if not 0 <= value <= MAX_INT:
            raise ValidationFailure("Integer value out of range.")
        return str(value)
    return quote_string(value)


def validate_id(value: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= MAX_INT:
        raise ValidationFailure("Resource ID must be a positive integer.")
    return value


def validate_collection_id(value: str) -> str:
    if not COLLECTION_ID.fullmatch(value):
        raise ValidationFailure("Collection ID must be 8 alphanumeric characters, e.g. 'SMS00001'.")
    return value


@dataclass(frozen=True)
class Eq:
    field: str
    value: Scalar


@dataclass(frozen=True)
class StartsWith:
    field: str
    value: str


@dataclass(frozen=True)
class Contains:
    field: str
    value: str


@dataclass(frozen=True)
class Gt:
    """Strictly above a number or after a point in time."""

    field: str
    value: datetime | int


@dataclass(frozen=True)
class Lt:
    """Strictly below a number or before a point in time (an OData DateTimeOffset literal)."""

    field: str
    value: datetime | int


@dataclass(frozen=True)
class AnyOf:
    clauses: tuple[Clause, ...]


Clause = Eq | StartsWith | Contains | Gt | Lt | AnyOf


def _check_field(entity: Entity, name: str) -> str:
    if not _FIELD.fullmatch(name) or name not in entity.fields:
        raise ValidationFailure(f"Field {name!r} is not allowed for {entity.path}.")
    return name


def render_clause(entity: Entity, clause: Clause) -> str:
    if isinstance(clause, AnyOf):
        return "(" + " or ".join(render_clause(entity, c) for c in clause.clauses) + ")"
    f = _check_field(entity, clause.field)
    if isinstance(clause, Gt | Lt):
        op = "gt" if isinstance(clause, Gt) else "lt"
        if isinstance(clause.value, int):
            return f"{f} {op} {render_literal(clause.value)}"
        if clause.value.tzinfo is None:
            raise ValidationFailure("Timestamps must be timezone-aware.")
        return f"{f} {op} {clause.value.astimezone(UTC).strftime('%Y-%m-%dT%H:%M:%SZ')}"
    if isinstance(clause, Eq):
        return f"{f} eq {render_literal(clause.value)}"
    if isinstance(clause, StartsWith):
        return f"startswith({f},{quote_string(clause.value)}) eq true"
    return f"contains({f},{quote_string(clause.value)}) eq true"


def build_params(
    entity: Entity,
    *,
    select: list[str] | None = None,
    where: list[Clause] | None = None,
    expand: list[str] | None = None,
    top: int | None = None,
    skip: int | None = None,
    max_top: int = 200,
) -> dict[str, str]:
    """Return query parameters (unencoded; httpx encodes them)."""
    params: dict[str, str] = {}
    if select:
        params["$select"] = ",".join(_check_field(entity, f) for f in select)
    if expand:
        for e in expand:
            if e not in entity.expandable:
                raise ValidationFailure(f"Cannot expand {e!r} on {entity.path}.")
        params["$expand"] = ",".join(expand)
    if where:
        params["$filter"] = " and ".join(render_clause(entity, c) for c in where)
    if top is not None:
        if not 1 <= top <= max_top:
            raise ValidationFailure(f"limit must be between 1 and {max_top}.")
        params["$top"] = str(top)
    if skip:
        if not 0 < skip <= MAX_INT:
            raise ValidationFailure("offset out of range.")
        params["$skip"] = str(skip)
    return params


def entity_key_path(entity: Entity, key: int) -> str:
    """``wmi/SMS_R_System(123)`` - key is a validated positive integer."""
    return f"{entity.path}({validate_id(key)})"
