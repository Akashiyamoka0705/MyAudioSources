import os
import unittest
from unittest.mock import patch

import httpx

from addon_server.app import app


class LocalAgentHeartbeatTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        if hasattr(app.state, "local_agent_report"):
            delattr(app.state, "local_agent_report")
        if hasattr(app.state, "local_agent_received_at"):
            delattr(app.state, "local_agent_received_at")

    def report(self):
        return {
            "schema_version": 1,
            "agent_version": "0.1.0",
            "timestamp_utc": "2026-12-20T08:00:00+00:00",
            "status": "healthy",
            "storage": {
                "total_gib": 150, "used_gib": 0.1, "free_gib": 149.9,
                "free_percent": 99.9, "threshold_gib": 15,
            },
            "required_directories": {"agent": True, "watchdog": True},
            "warnings": [],
        }

    async def request(self, method, path, **kwargs):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.request(method, path, **kwargs)

    async def test_reporting_disabled_without_server_token(self):
        with patch.dict(os.environ, {}, clear=True):
            response = await self.request("POST", "/agent/heartbeat", json=self.report())
        self.assertEqual(response.status_code, 503)

    async def test_rejects_missing_or_wrong_bearer_token(self):
        with patch.dict(os.environ, {"AGENT_REPORT_TOKEN": "test-secret"}):
            missing = await self.request("POST", "/agent/heartbeat", json=self.report())
            wrong = await self.request(
                "POST", "/agent/heartbeat", json=self.report(),
                headers={"Authorization": "Bearer wrong"},
            )
        self.assertEqual(missing.status_code, 401)
        self.assertEqual(wrong.status_code, 401)

    async def test_accepts_valid_report_and_exposes_coarse_status(self):
        with patch.dict(os.environ, {"AGENT_REPORT_TOKEN": "test-secret"}):
            response = await self.request(
                "POST", "/agent/heartbeat", json=self.report(),
                headers={"Authorization": "Bearer test-secret"},
            )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["accepted"])
        status = await self.request("GET", "/agent/status")
        self.assertEqual(status.status_code, 200)
        self.assertEqual(status.json()["state"], "healthy")
        self.assertEqual(status.json()["storage"]["free_gib"], 149.9)
        self.assertNotIn("warnings", status.json())
        self.assertNotIn("required_directories", status.json())

    async def test_rejects_invalid_schema_and_out_of_range_storage(self):
        invalid_schema = self.report()
        invalid_schema["schema_version"] = 2
        invalid_measurement = self.report()
        invalid_measurement["storage"]["free_gib"] = 1_000_001
        with patch.dict(os.environ, {"AGENT_REPORT_TOKEN": "test-secret"}):
            first = await self.request(
                "POST", "/agent/heartbeat", json=invalid_schema,
                headers={"Authorization": "Bearer test-secret"},
            )
            second = await self.request(
                "POST", "/agent/heartbeat",
                content=__import__("json").dumps(invalid_measurement, allow_nan=True),
                headers={
                    "Authorization": "Bearer test-secret",
                    "Content-Type": "application/json",
                },
            )
        self.assertEqual(first.status_code, 400)
        self.assertEqual(second.status_code, 400)

    async def test_rejects_oversized_body(self):
        with patch.dict(os.environ, {"AGENT_REPORT_TOKEN": "test-secret"}):
            response = await self.request(
                "POST", "/agent/heartbeat", content=b"x" * (16 * 1024 + 1),
                headers={"Authorization": "Bearer test-secret"},
            )
        self.assertEqual(response.status_code, 413)

    async def test_rejects_invalid_json(self):
        with patch.dict(os.environ, {"AGENT_REPORT_TOKEN": "test-secret"}):
            response = await self.request(
                "POST", "/agent/heartbeat", content=b"{",
                headers={"Authorization": "Bearer test-secret"},
            )
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
