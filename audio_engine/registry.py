"""Explicit registry for reviewed, in-process source adapters.

This module intentionally does not import modules named by config or execute
third-party code. Adapters must be registered by trusted application code.
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Iterable
from uuid import uuid4

from .core import SourceAdapter

VALID_TIERS = ("discovery", "curated", "last_resort")


class RegistryError(ValueError):
    pass


@dataclass(frozen=True)
class RegistryEntry:
    source_id: str
    source_name: str
    tier: str
    enabled: bool = True


class SourceRegistry:
    def __init__(self) -> None:
        self._adapters: dict[str, SourceAdapter] = {}

    def register(self, adapter: SourceAdapter) -> None:
        source_id = str(getattr(adapter, "source_id", "")).strip()
        source_name = str(getattr(adapter, "source_name", "")).strip()
        tier = str(getattr(adapter, "tier", "")).strip()
        if not source_id or len(source_id) > 80 or not source_id.replace("-", "").replace("_", "").isalnum():
            raise RegistryError("invalid_source_id")
        if not source_name or len(source_name) > 120:
            raise RegistryError("invalid_source_name")
        if tier not in VALID_TIERS:
            raise RegistryError("invalid_source_tier")
        if source_id in self._adapters:
            raise RegistryError("duplicate_source_id")
        if not callable(getattr(adapter, "search", None)) or not callable(getattr(adapter, "resolve", None)):
            raise RegistryError("adapter_contract_incomplete")
        self._adapters[source_id] = adapter

    def unregister(self, source_id: str) -> None:
        self._adapters.pop(source_id, None)

    def get(self, source_id: str) -> SourceAdapter | None:
        return self._adapters.get(source_id)

    def adapters_for(self, tier: str) -> tuple[SourceAdapter, ...]:
        if tier not in VALID_TIERS:
            raise RegistryError("invalid_source_tier")
        return tuple(adapter for adapter in self._adapters.values()
                     if adapter.tier == tier and getattr(adapter, "enabled", True) is True)

    def entries(self) -> tuple[RegistryEntry, ...]:
        return tuple(RegistryEntry(adapter.source_id, adapter.source_name, adapter.tier,
                                   getattr(adapter, "enabled", True) is True)
                     for adapter in self._adapters.values())

    async def find_best_audio(self, request, probe_candidate=None, minimum_match: float = 0.78,
                              metadata_enricher=None, report_trigger: str = "manual",
                              report_run_id: str | None = None, deadline=None, early_accept=None):
        """Search the registered tiers and attach a privacy-safe evidence report.

        Reporting is additive: selected candidate ranking and fallback order are
        unchanged. Callers can persist the returned discoveryReport separately.
        """
        from .core import find_best_audio
        from .reporting import build_discovery_run_report

        result = await find_best_audio(
            request,
            self.adapters_for("discovery"),
            self.adapters_for("curated"),
            self.adapters_for("last_resort"),
            probe_candidate=probe_candidate,
            minimum_match=minimum_match,
            metadata_enricher=metadata_enricher,
            deadline=deadline,
            early_accept=early_accept,
        )
        configured = {tier: [adapter.source_id for adapter in self.adapters_for(tier)] for tier in VALID_TIERS}
        result["discoveryReport"] = build_discovery_run_report(
            result,
            run_id=report_run_id or str(uuid4()),
            trigger=report_trigger,
            configured_sources=configured,
        )
        return result
