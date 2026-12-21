"""CI must not trigger anonymous Openverse smoke on every commit."""
from pathlib import Path
import unittest

import yaml


class OpenverseWorkflowBudgetTests(unittest.TestCase):
    def test_live_index_probe_is_manual_and_serialized(self):
        path = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "openverse-leads-smoke.yml"
        workflow = yaml.load(path.read_text(), Loader=yaml.BaseLoader)
        self.assertEqual(set(workflow["on"]), {"workflow_dispatch"})
        self.assertEqual(workflow["concurrency"]["group"], "openverse-qualification")
        self.assertEqual(workflow["concurrency"]["cancel-in-progress"], "false")
