"""Read-only cold restore on ephemeral hosting, independent of stream routing."""
from __future__ import annotations

import asyncio
import os
import tempfile
from pathlib import Path

from .audius_catalog import AudiusCatalog
from .catalog_snapshot_store import CatalogSnapshotStore

CONFIG_KEYS = ("GOOGLE_DRIVE_CLIENT_ID", "GOOGLE_DRIVE_CLIENT_SECRET",
               "GOOGLE_DRIVE_REFRESH_TOKEN", "GOOGLE_DRIVE_FOLDER_ID")


class CatalogRuntime:
    def __init__(self):
        self.status = {"state": "not_started"}
        self.root = None
        self._temp = None
        self._task = None

    def restore_once(self, store):
        result = store.latest()
        if result is None:
            return {"state": "not_initialized"}
        data, receipt = result
        # Restore to a fresh index; keep it for the lifetime of this process.
        temp = tempfile.TemporaryDirectory(prefix="myaudiosources-catalog-")
        try:
            root = Path(temp.name).resolve()
            with AudiusCatalog(root) as index:
                index.restore(data, receipt["sha256"])
                count = index.count()
        except BaseException:
            temp.cleanup()
            raise
        previous = self._temp
        self._temp, self.root = temp, root
        if previous is not None:
            previous.cleanup()
        return {"state": "restored_previous" if receipt["recovered_previous"] else "ready",
                "revision": receipt["revision"], "record_count": count}

    def _attempt(self):
        store = CatalogSnapshotStore()
        try:
            return self.restore_once(store)
        finally:
            store.client.close()

    async def _restore(self):
        for delay in (0, 10, 30, 60):
            await asyncio.sleep(delay)
            try:
                self.status = await asyncio.to_thread(self._attempt)
            except Exception:
                self.status = {"state": "unavailable"}
            if self.status["state"] in ("ready", "restored_previous"):
                return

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
