import unittest
from unittest.mock import patch

from addon_server import app as gateway


VALID_DB = {
    "schemaVersion": 1,
    "updatedAt": "2026-12-19T00:00:00Z",
    "providers": [{"id": "test-provider", "name": "Test Provider"}],
}


class FakeDriveStore:
    def __init__(self, primary=None, backup=None, error=None):
        self.primary = primary
        self.backup = backup
        self.error = error
        self.reads = []

    def read_json(self, name, *, category):
        self.reads.append((name, category))
        if self.error:
            raise self.error
        if category == "database":
            return self.primary
        if category == "backup":
            return self.backup
        return None


class ProviderDatabaseRefreshTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        for name in (
            "database_last_attempt", "provider_database", "database_source",
            "database_loaded_at", "database_status", "drive_store",
        ):
            if hasattr(gateway.app.state, name):
                delattr(gateway.app.state, name)

    async def test_loads_primary_database_from_drive(self):
        store = FakeDriveStore(primary=VALID_DB)
        with patch.object(gateway, "_drive_is_configured", return_value=True), \
             patch.object(gateway, "GoogleDriveStore", return_value=store):
            await gateway._refresh_provider_database(force=True)

        self.assertEqual(gateway.app.state.provider_database, VALID_DB)
        self.assertEqual(gateway.app.state.database_source, "google_drive")
        self.assertEqual(gateway.app.state.database_status, "connected")
        self.assertEqual(store.reads, [("providers.json", "database")])

    async def test_uses_last_known_good_backup_when_primary_is_missing(self):
        store = FakeDriveStore(backup=VALID_DB)
        with patch.object(gateway, "_drive_is_configured", return_value=True), \
             patch.object(gateway, "GoogleDriveStore", return_value=store):
            await gateway._refresh_provider_database(force=True)

        self.assertEqual(gateway.app.state.provider_database, VALID_DB)
        self.assertEqual(gateway.app.state.database_source, "google_drive")
        self.assertEqual(gateway.app.state.database_status, "connected")
        self.assertEqual(store.reads, [
            ("providers.json", "database"),
            ("last_known_good.json", "backup"),
        ])

    async def test_empty_drive_keeps_local_seed(self):
        store = FakeDriveStore()
        with patch.object(gateway, "_drive_is_configured", return_value=True), \
             patch.object(gateway, "GoogleDriveStore", return_value=store):
            await gateway._refresh_provider_database(force=True)

        self.assertEqual(gateway.app.state.database_source, "local_seed")
        self.assertEqual(gateway.app.state.database_status, "empty_drive_using_local_seed")
        self.assertIsInstance(gateway.app.state.provider_database.get("providers"), list)

    async def test_drive_failure_preserves_last_known_good_memory_catalog(self):
        known_good = {"schemaVersion": 1, "providers": [{"id": "kept"}]}
        store = FakeDriveStore(error=RuntimeError("simulated Drive outage"))
        gateway.app.state.provider_database = known_good
        gateway.app.state.database_source = "google_drive"
        with patch.object(gateway, "_drive_is_configured", return_value=True), \
             patch.object(gateway, "GoogleDriveStore", return_value=store):
            await gateway._refresh_provider_database(force=True)

        self.assertIs(gateway.app.state.provider_database, known_good)
        self.assertEqual(gateway.app.state.database_source, "google_drive")
        self.assertEqual(
            gateway.app.state.database_status,
            "unavailable_using_last_known_good",
        )

    async def test_invalid_drive_schema_does_not_replace_known_good_catalog(self):
        known_good = {"schemaVersion": 1, "providers": [{"id": "kept"}]}
        store = FakeDriveStore(primary={"schemaVersion": 99, "providers": []})
        gateway.app.state.provider_database = known_good
        gateway.app.state.database_source = "google_drive"
        with patch.object(gateway, "_drive_is_configured", return_value=True), \
             patch.object(gateway, "GoogleDriveStore", return_value=store):
            await gateway._refresh_provider_database(force=True)

        self.assertIs(gateway.app.state.provider_database, known_good)
        self.assertEqual(
            gateway.app.state.database_status,
            "unavailable_using_last_known_good",
        )

    async def test_missing_credentials_keeps_local_seed_without_creating_drive_client(self):
        with patch.object(gateway, "_drive_is_configured", return_value=False), \
             patch.object(gateway, "GoogleDriveStore") as drive_factory:
            await gateway._refresh_provider_database(force=True)

        drive_factory.assert_not_called()
        self.assertEqual(gateway.app.state.database_source, "local_seed")
        self.assertEqual(gateway.app.state.database_status, "not_configured")


if __name__ == "__main__":
    unittest.main()
