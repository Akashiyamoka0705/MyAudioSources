#!/usr/bin/env python3
"""Deterministic, offline provider retry/fallback and cooldown simulation.

This module accepts injected callables; it contains no HTTP client and cannot
contact provider endpoints. State is scoped by client and provider ID.
"""
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple


TRANSIENT = {"timeout", "network_error", "http_429", "http_5xx"}
PERMANENT = {"http_401", "http_403", "http_404", "invalid_response", "policy_denied"}


@dataclass(frozen=True)
class ProviderResult:
    ok: bool
    category: str = "ok"
    value: object = None


@dataclass(frozen=True)
class ProviderPolicy:
    retries: int = 1
    cooldown_seconds: int = 60
    failure_threshold: int = 2

    def __post_init__(self):
        if not 0 <= self.retries <= 3:
            raise ValueError("retries must be between 0 and 3")
        if not 1 <= self.cooldown_seconds <= 3600:
            raise ValueError("cooldown_seconds must be between 1 and 3600")
        if not 1 <= self.failure_threshold <= 10:
            raise ValueError("failure_threshold must be between 1 and 10")


class ReliabilityRouter:
    def __init__(self, policy=None, clock=None):
        self.policy = policy or ProviderPolicy()
        self.clock = clock or (lambda: 0.0)
        self._failures: Dict[Tuple[str, str], int] = {}
        self._cooldowns: Dict[Tuple[str, str], float] = {}

    def is_cooling_down(self, client, provider_id):
        until = self._cooldowns.get((client, provider_id), 0.0)
        return self.clock() < until

    def _record_failure(self, key):
        count = self._failures.get(key, 0) + 1
        self._failures[key] = count
        if count >= self.policy.failure_threshold:
            self._cooldowns[key] = self.clock() + self.policy.cooldown_seconds

    def _record_success(self, key):
        self._failures[key] = 0
        self._cooldowns.pop(key, None)

    def resolve(self, client, providers, invoke):
        """Try providers in order; invoke(client, provider_id, attempt_index).

        Each provider gets at most retries+1 attempts. Only transient failures
        are retried. Permanent failures immediately fall through to the backup.
        """
        if client not in ("rechord", "bitchord"):
            raise ValueError("client must be rechord or bitchord")
        attempts: List[dict] = []
        for provider_id in providers:
            if not isinstance(provider_id, str) or not provider_id.strip():
                raise ValueError("provider IDs must be non-empty strings")
            key = (client, provider_id)
            if self.is_cooling_down(client, provider_id):
                attempts.append({"provider": provider_id, "status": "skipped_cooldown"})
                continue
            for index in range(self.policy.retries + 1):
                try:
                    result = invoke(client, provider_id, index)
                    if not isinstance(result, ProviderResult):
                        result = ProviderResult(False, "invalid_response")
                except TimeoutError:
                    result = ProviderResult(False, "timeout")
                except OSError:
                    result = ProviderResult(False, "network_error")
                attempts.append({"provider": provider_id, "attempt": index + 1,
                                 "status": "success" if result.ok else result.category})
                if result.ok:
                    self._record_success(key)
                    return {"client": client, "status": "success",
                            "provider": provider_id, "value": result.value,
                            "attempts": attempts}
                if result.category in PERMANENT:
                    self._record_failure(key)
                    break
                if result.category not in TRANSIENT:
                    self._record_failure(key)
                    break
                self._record_failure(key)
                if self.is_cooling_down(client, provider_id):
                    break
        return {"client": client, "status": "all_sources_failed",
                "provider": None, "value": None, "attempts": attempts}

