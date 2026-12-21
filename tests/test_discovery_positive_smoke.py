"""Offline regression coverage for the bounded positive discovery probe."""
import unittest
from unittest.mock import AsyncMock, patch

from scripts import discovery_positive_smoke as smoke


class PositiveDiscoverySmokeTests(unittest.IsolatedAsyncioTestCase):
    async def test_fixture_and_gateway_outcomes(self):
        record = {"id": "123", "title": "Fixture title", "artist": "Fixture creator"}
        for eligible, outcome, expected in (
            (False, "qualified_stream", 1),
            (True, "no_qualified_match", 1),
            (True, "failed", 1),
            (True, "qualified_stream", 0),
        ):
            with self.subTest(eligible=eligible, outcome=outcome):
                with patch.object(smoke, "WikimediaSourceAdapter") as adapter, patch.object(
                    smoke, "_record", return_value=record if eligible else None
                ), patch.object(smoke, "check", new=AsyncMock(return_value={
                    "outcome": outcome, "url": "private"
                })) as check, patch("builtins.print") as output:
                    adapter.return_value._pages = AsyncMock(return_value=[{}])
                    self.assertEqual(await smoke.main(), expected)
                    adapter.return_value._pages.assert_awaited_once_with({"titles": smoke.FIXTURES[0]})
                    if eligible:
                        self.assertEqual(check.await_count, 2 if outcome == "qualified_stream" else 1)
                        args = check.await_args_list[0].args[0]
                        self.assertEqual(args.expected_source_page, "https://commons.wikimedia.org/?curid=123")
                        if outcome == "qualified_stream":
                            query_args = check.await_args_list[1].args[0]
                            self.assertTrue(query_args.query_only)
                            self.assertEqual(query_args.expected_source_page, args.expected_source_page)
                            self.assertFalse(hasattr(query_args, "title"))
                            self.assertFalse(hasattr(query_args, "artist"))
                            self.assertEqual(query_args.query, "Goldberg Variations BWV 988 Aria")
                        self.assertEqual((args.title, args.artist), (record["title"], record["artist"]))
                    else:
                        check.assert_not_awaited()
                    self.assertNotIn("private", str(output.call_args_list))

    async def test_metadata_failure_does_not_probe_gateway(self):
        with patch.object(smoke, "WikimediaSourceAdapter") as adapter, patch.object(
            smoke, "check", new=AsyncMock()
        ) as check, patch("builtins.print") as output:
            adapter.return_value._pages = AsyncMock(side_effect=RuntimeError("private"))
            self.assertEqual(await smoke.main(), 1)
            check.assert_not_awaited()
            self.assertNotIn("private", str(output.call_args_list))
