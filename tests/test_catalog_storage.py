import os
import tempfile
import unittest
from pathlib import Path

from addon_server.catalog_storage import (
    StoragePreflightError, catalog_path, preflight, validate_root,
)

class CatalogStorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.root = self.base / "catalog"
        self.root.mkdir(mode=0o700)
        self.env = {"MYAUDIOSOURCES_CATALOG_ROOT": str(self.root),
                    "MYAUDIOSOURCES_CATALOG_STORAGE_MODE": "ephemeral-cache"}

    def test_preflight_is_read_only_and_does_not_claim_durability(self):
        result = preflight(self.env)
        self.assertEqual(result["status"], "path_preflight_passed")
        self.assertFalse(result["durability_verified"])
        self.assertFalse(result["database_opened"])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_configuration_is_explicit(self):
        for env in ({}, {**self.env, "MYAUDIOSOURCES_CATALOG_STORAGE_MODE": "invalid"}):
            with self.assertRaises(StoragePreflightError):
                preflight(env)

    def test_only_allowlisted_names(self):
        for name in ("../secrets.txt", "other.sqlite3", "folder/file", "audius-catalog.sqlite3/.."):
            with self.assertRaises(StoragePreflightError):
                catalog_path(self.root, name)
        self.assertEqual(catalog_path(self.root, "audius-catalog.sqlite3"),
                         self.root / "audius-catalog.sqlite3")

    def test_root_cannot_be_missing_relative_or_volume_root(self):
        for root in (self.base / "absent", Path("relative"), Path(self.root.anchor)):
            with self.assertRaises(StoragePreflightError):
                validate_root(root)

    def test_directory_masquerading_as_catalog(self):
        (self.root / "audius-catalog.sqlite3").mkdir()
        with self.assertRaises(StoragePreflightError):
            preflight(self.env)

    @unittest.skipUnless(os.name == "posix", "POSIX permissions")
    def test_rejects_broad_root_or_file_permissions(self):
        self.root.chmod(0o755)
        with self.assertRaises(StoragePreflightError):
            preflight(self.env)
        self.root.chmod(0o700)
        item = self.root / "audius-catalog.sqlite3"
        item.write_bytes(b"fixture")
        item.chmod(0o644)
        with self.assertRaises(StoragePreflightError):
            preflight(self.env)
        item.chmod(0o600)
        self.assertEqual(preflight(self.env)["status"], "path_preflight_passed")

    @unittest.skipUnless(os.name == "posix", "POSIX link fixture")
    def test_rejects_symlink_root_ancestor_and_file(self):
        alias = self.base / "alias"
        alias.symlink_to(self.root, target_is_directory=True)
        child = self.root / "child"
        child.mkdir(mode=0o700)
        for root in (alias, alias / "child"):
            with self.assertRaises(StoragePreflightError):
                validate_root(root)
        other = self.base / "private"
        other.write_bytes(b"not catalog")
        (self.root / "audius-catalog.sqlite3").symlink_to(other)
        with self.assertRaises(StoragePreflightError):
            preflight(self.env)

    @unittest.skipUnless(os.name == "posix", "POSIX link fixture")
    def test_rejects_hardlink_file(self):
        other = self.base / "private"
        other.write_bytes(b"not catalog")
        os.link(other, self.root / "audius-catalog.sqlite3")
        with self.assertRaises(StoragePreflightError):
            preflight(self.env)

if __name__ == "__main__":
    unittest.main()
