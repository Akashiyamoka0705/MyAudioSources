"""Read-only cold restore on ephemeral hosting, independent of stream routing."""
from __future__ import annotations

import asyncio
import os
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path

from .audius_catalog import AudiusCatalog
from .catalog_snapshot_store import CatalogSnapshotStore

REFRESH_SECONDS = 1800
CONFIG_KEYS = ("GOOGLE_DRIVE_CLIENT_ID", "GOOGLE_DRIVE_CLIENT_SECRET",
               "GOOGLE_DRIVE_REFRESH_TOKEN", "GOOGLE_DRIVE_FOLDER_ID")


class CatalogRuntime:
    def __init__(self):
        self.status = {"state": "not_started"}
        self.root = None
        self._temp = None
        self._task = None
        self._lock = threading.RLock()
        self._checksum = None
        self.refresh = {"last_attempt_at": None, "last_success_at": None,
                        "consecutive_failures": 0, "outcome": "not_attempted"}

    def restore_once(self, store):
        result = store.latest()
        if result is None:
            return {"state": "not_initialized"}
        data, receipt = result
        # A valid previous snapshot can serve a cold start but must never
        # displace a newer active index. Avoid rehousing identical snapshots.
        with self._lock:
            if self.root is not None:
                active = self.status.get("revision",0)
                if receipt["revision"] < active or (receipt["revision"] == active and receipt["sha256"] != self._checksum):
                    raise RuntimeError("Refusing catalog rollback or conflicting revision")
                if receipt["revision"] == active:
                    return dict(self.status)
        # Restore to a fresh index before publishing it to readers.
        temp = tempfile.TemporaryDirectory(prefix="myaudiosources-catalog-")
        try:
            root = Path(temp.name).resolve()
            with AudiusCatalog(root) as index:
                index.restore(data, receipt["sha256"])
                count = index.count()
        except BaseException:
            temp.cleanup()
            raise
        with self._lock:
            previous = self._temp
            self._temp, self.root = temp, root
            self._checksum = receipt["sha256"]
            self.status = {"state": "restored_previous" if receipt["recovered_previous"] else "ready",
                           "revision": receipt["revision"], "record_count": count}
            if previous is not None:
                previous.cleanup()
            return dict(self.status)

    def lookup(self, query):
        # Serialize short local reads with directory replacement, not remote I/O.
        with self._lock:
            if self.root is None:
                return []
            with AudiusCatalog(self.root) as index:
                return index.search(query, limit=25)

    def _attempt(self):
        store = CatalogSnapshotStore()
        try:
            return self.restore_once(store)
        finally:
            store.client.close()

    async def _refresh_once(self):
        self.refresh = {**self.refresh, "last_attempt_at": datetime.now(timezone.utc).isoformat(),
                        "outcome": "checking"}
        try:
            status = await asyncio.to_thread(self._attempt)
            if status["state"] not in ("ready", "restored_previous"):
                if self.root is None:
                    self.status = status
                raise RuntimeError("No verified snapshot")
        except Exception:
            self.refresh = {**self.refresh, "outcome": "failed",
                            "consecutive_failures": self.refresh["consecutive_failures"] + 1}
            if self.root is None and self.status["state"] != "not_initialized":
                self.status = {"state": "unavailable"}
            return False
        self.status = status
        self.refresh = {**self.refresh, "outcome": "verified",
                        "last_success_at": datetime.now(timezone.utc).isoformat(),
                        "consecutive_failures": 0}
        return True

    async def _restore(self):
        for delay in (0, 10, 30, 60):
            await asyncio.sleep(delay)
            if await self._refresh_once():
                break
        # Retain the last verified local index on remote failures.
        while True:
            await asyncio.sleep(REFRESH_SECONDS)
            await self._refresh_once()

    def start(self):
        if self._task is not None and not self._task.done():
            return
        if not all(os.getenv(key) for key in CONFIG_KEYS):
            self.status = {"state": "not_configured"}
            return
        if os.getenv("MYAUDIOSOURCES_CATALOG_ENABLED", "true").lower() == "false":
            self.status = {"state": "disabled"}
            return
        self.status = {"state": "restoring"}
        self._task = asyncio.create_task(self._restore())

    async def stop(self):
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        # In-progress thread may finish after cancellation, but it never changes
        # permanent storage; temporary paths are cleaned at process exit.


def install_catalog_runtime(app):
    runtime = CatalogRuntime()
    app.state.audius_catalog = runtime

    @app.on_event("startup")
    async def start_catalog():
        runtime.start()

    @app.on_event("shutdown")
    async def stop_catalog():
        await runtime.stop()

    @app.get("/discovery/catalog/status")
    def catalog_status():
        return dict(runtime.status)

    @app.get("/discovery/catalog/refresh-status")
    def catalog_refresh_status():
        return dict(runtime.refresh)
