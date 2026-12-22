import asyncio
import unittest
from unittest.mock import AsyncMock, Mock, patch

from addon_server.audius_catalog import checksum, now_text, snapshot_bytes
from addon_server.catalog_runtime import CatalogRuntime


class PeriodicRecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_refresh_outage_then_recovery(self):
        runtime = CatalogRuntime()
        stamp = now_text()
        row = dict(source_id="audius", native_id="synthetic1",
                   title="Example Recording", artist="Example Artist",
                   state="server_qualified", updated_at=stamp,
                   server_verified_at=stamp, permitted_access=True,
                   identity="metadata_matched", integrity="verified_flac",
                   codec="flac", sample_rate=44100, bit_depth=16, channels=2)

        def restore(revision):
            data = snapshot_bytes([row], revision, stamp)
            store = Mock()
            store.latest.return_value = (data, dict(
                revision=revision, sha256=checksum(data),
                recovered_previous=False))
            return runtime.restore_once(store)

        attempts = 0

        def attempt():
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                return restore(1)
            if attempts == 2:
                raise OSError("Synthetic remote outage")
            self.assertEqual(runtime.status["revision"], 1)
            self.assertEqual(runtime.lookup("Example Recording")[0]["native_id"],
                             "synthetic1")
            return restore(2)

        sleep = AsyncMock(side_effect=[None, None, None, asyncio.CancelledError()])
        try:
            with patch("addon_server.catalog_runtime.asyncio.sleep", sleep), \
                 patch.object(runtime, "_attempt", side_effect=attempt):
                with self.assertRaises(asyncio.CancelledError):
                    await runtime._restore()
            self.assertEqual(attempts, 3)
            self.assertEqual(runtime.status["revision"], 2)
            self.assertEqual(runtime.lookup("Example Recording")[0]["native_id"],
                             "synthetic1")
        finally:
            if runtime._temp is not None:
                runtime._temp.cleanup()
