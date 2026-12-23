"""Shared helpers for tool modules: annotations, error mapping, validated parameter types."""

from __future__ import annotations

import dataclasses
import functools
import logging
from collections.abc import Awaitable, Callable
from typing import Annotated, Any, ParamSpec, TypeVar

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from sccm_mcp.context import AppContext
from sccm_mcp.errors import SccmMcpError, ValidationFailure
from sccm_mcp.safety.runner import OperationRunner, WriteOperation

log = logging.getLogger("sccm_mcp.tools")

P = ParamSpec("P")
R = TypeVar("R")

ResourceId = Annotated[
    int, Field(ge=1, le=2**31 - 1, description="ConfigMgr ResourceID of the device.")
]
CollectionId = Annotated[
    str, Field(pattern=r"^[A-Za-z0-9]{8}$", description="Collection ID, e.g. SMS00001.")
]
NameFragment = Annotated[
    str,
    Field(
        min_length=1,
        max_length=128,
        pattern=r"^[\w .\-@()+]+$",
        description="Letters, digits, space, _ . - @ ( ) +",
    ),
]
Site = Annotated[
    str | None,
    Field(
        pattern=r"^[a-z0-9][a-z0-9_-]{0,31}$",
        description="Site profile name (see list_sites). Required when several sites are configured.",
    ),
]
Limit = Annotated[int | None, Field(ge=1, le=200, description="Page size (server caps it).")]
Offset = Annotated[int, Field(ge=0, le=1_000_000, description="Number of rows to skip.")]

READ_ONLY = ToolAnnotations(
    read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False
)


def guarded(fn: Callable[P, Awaitable[R]]) -> Callable[P, Awaitable[R]]:
    """Map typed errors to clean MCP tool errors; never leak stack traces."""

    @functools.wraps(fn)
    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return await fn(*args, **kwargs)
        except SccmMcpError as exc:
            raise ToolError(str(exc)) from None
        except ToolError:
            raise
        except Exception:
            log.exception("Unexpected error in tool %s", fn.__name__)
            raise ToolError("Unexpected internal error; see the server log (stderr).") from None

    return wrapper


def register_tool(
    mcp: MCPServer[Any],
    ctx: AppContext,
    *,
    name: str,
    title: str,
    annotations: ToolAnnotations,
    verified: bool = True,
) -> Callable[[Callable[P, Awaitable[R]]], Callable[P, Awaitable[R]]]:
    """Decorator factory. Unverified tools are skipped (not registered) unless explicitly enabled."""

    def deco(fn: Callable[P, Awaitable[R]]) -> Callable[P, Awaitable[R]]:
        @functools.wraps(fn)
        async def limited(*args: P.args, **kwargs: P.kwargs) -> R:
            ctx.policy.check_call_rate()  # one budget for the whole server
            return await fn(*args, **kwargs)

        wrapped = guarded(limited)
        cfg = ctx.settings
        listed = not cfg.enabled_tools or name in cfg.enabled_tools
        if (verified or cfg.enable_unverified) and listed and name not in cfg.disabled_tools:
            desc = (fn.__doc__ or "").strip()
            if not verified:
                desc += "\n\n[UNVERIFIED: endpoint not yet confirmed against Microsoft docs.]"
            mcp.tool(name=name, title=title, description=desc, annotations=annotations)(wrapped)
        return wrapped

    return deco


async def two_step(
    runner: OperationRunner, op: WriteOperation, params: dict[str, Any], token: str | None
) -> dict[str, Any]:
    """Plan when no token is given, otherwise apply with it. The token binds the exact plan."""
    if not token:
        return {"status": "planned", **dataclasses.asdict(await runner.plan(op, params))}
    result = await runner.apply(op, params, confirm=True, confirmation_token=token, dry_run=False)
    return {"status": "applied", **dataclasses.asdict(result)}


async def resolve_device_ids(
    c: AppContext, resource_ids: list[int] | None, device_names: list[str] | None
) -> list[int]:
    """Device targets given as IDs or as exact names (names read better in approval dialogs)."""
    if (resource_ids is None) == (device_names is None):
        raise ValidationFailure("Provide exactly one of resource_ids or device_names.")
    if resource_ids is not None:
        return resource_ids
    assert device_names is not None  # noqa: S101 - narrowed above
    names = sorted({n.strip() for n in device_names if n.strip()}, key=str.lower)
    c.policy.check_target_count(len(names))  # before any lookups
    return [(await c.reader.get_device(name=n)).resource_id for n in names]
