import unittest
from addon_server.drive_store import DriveConfigurationError, GoogleDriveStore, PROTECTED_NAMES

class DriveStoreTests(unittest.TestCase):
    def test_missing_credentials_fail_closed(self):
        with self.assertRaises(DriveConfigurationError):
            GoogleDriveStore(environ={}).quota()
    def test_folder_id_is_required(self):
        store=GoogleDriveStore(environ={"GOOGLE_DRIVE_CLIENT_ID":"id","GOOGLE_DRIVE_CLIENT_SECRET":"secret","GOOGLE_DRIVE_REFRESH_TOKEN":"refresh"})
        with self.assertRaises(DriveConfigurationError): store._require_config()
    def test_only_simple_json_names_are_accepted(self):
        store=GoogleDriveStore(environ={})
        for name in ("../secret.json","a/b.json","a\\b.json","catalog.txt"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                store.save_json(name,{},category="report")
    def test_storage_categories_are_allowlisted(self):
        with self.assertRaises(ValueError):
            GoogleDriveStore(environ={}).save_json("x.json",{},category="personal")
    def test_database_and_rollback_files_are_protected(self):
        self.assertEqual(PROTECTED_NAMES,{"providers.json","last_known_good.json"})

if __name__ == "__main__": unittest.main()
