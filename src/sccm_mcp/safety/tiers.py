"""Capability tiers."""

from __future__ import annotations

from enum import StrEnum

from sccm_mcp.config import Settings
from sccm_mcp.errors import TierDisabledError


class Tier(StrEnum):
    READ = "read"
    WRITE = "write"
    DESTRUCTIVE = "destructive"


def enabled_tiers(settings: Settings) -> frozenset[Tier]:
    tiers = {Tier.READ}
    if settings.enable_write:
        tiers.add(Tier.WRITE)
    if settings.enable_destructive:
        tiers.add(Tier.DESTRUCTIVE)
    return frozenset(tiers)


def require_tier(settings: Settings, tier: Tier) -> None:
    if tier not in enabled_tiers(settings):
        raise TierDisabledError(f"The {tier.value} tier is not enabled on this server.")
