"""Regression tests for discovery smoke CLI exit criteria."""
import unittest
from unittest.mock import AsyncMock, patch

from scripts import discovery_gateway_smoke as smoke


class DiscoveryStrictSmokeTests(unittest.TestCase):
    def test_exit_criteria(self):
        for outcome, default, strict in (
            ("failed", 1, 1),
            ("no_qualified_match", 0, 1),
            ("qualified_stream", 0, 0),
        ):
            for require, expected in ((False, default), (True, strict)):
                with self.subTest(outcome=outcome, strict=require):
                    argv = ["smoke"]
                    if require:
                        argv.append("--require-qualified-stream")
                    with patch("sys.argv", argv), patch.object(
                        smoke, "check", new=AsyncMock(return_value={"outcome": outcome})
                    ), patch("builtins.print"):
                        self.assertEqual(smoke.main(), expected)
