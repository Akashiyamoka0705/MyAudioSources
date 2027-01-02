"""Run a small, explicit selection of existing offline repair tests."""
import argparse
import sys
import unittest
from pathlib import Path

DOMAINS = {
    "discovery": (
        "test_browse_catalog_regressions.py",
        "test_intent_gateway_integration.py",
        "test_discovery_search_expansion.py",
        "test_query_intent.py",
        "test_search_transport.py",
        "test_sparse_browse_expansion.py",
        "test_registry_routing.py",
        "test_discovery_reporting.py",
        "test_catalog_discovery_recovery.py",
        "test_discovery_deployment_smoke.py",
        "test_discovery_scoped_acceptance.py",
        "test_recording_qualification.py",
        "test_compressed_recording_media.py",
        "test_media_probe.py",
        "test_media_range_probe.py",
        "test_media_transport.py",
        "test_recording_dedup.py",
        "test_discovery_fixture.py",
        "test_discovery_control.py",
        "test_discovery_testbench.py",
    ),
    "provider": (
        "test_unified_gateway.py",
        "test_ordered_provider_fallback.py",
        "test_provider_cooldown.py",
        "test_provider_lifecycle.py",
        "test_provider_lifecycle_store.py",
        "test_registry_routing.py",
    ),
    "quota": ("test_han_config.py", "test_han_quota.py"),
    "storage": (
        "test_drive_store.py",
        "test_catalog_snapshot_store.py",
        "test_catalog_periodic_recovery.py",
        "test_catalog_refresh_health.py",
        "test_local_agent_heartbeat.py",
        "test_agent_identity.py",
        "test_agent_relay.py",
        "test_catalog_replica_read.py",
        "test_agent_integration_recovery.py",
        "test_agent_offline_handoff.py",
        "test_agent_http_contract.py",
    ),
    "watchdog": (
        "test_watchdog_evidence.py",
        "test_watchdog_provider_incidents.py",
        "test_watchdog_credential_expiry.py",
        "test_scoped_fixture_escalation.py",
        "test_watchdog_report.py",
        "test_watchdog_report_v2.py",
        "test_watchdog_archive.py",
        "test_watchdog_archive_active.py",
        "test_watchdog_restore.py",
        "test_watchdog_drive_probe.py",
        "test_instant_repair_check.py",
    ),
}


def selected(domain):
    if domain == "all":
        return tuple(dict.fromkeys(name for names in DOMAINS.values()
                                   for name in names))
    return DOMAINS[domain]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("domain", nargs="?", default="all",
                        choices=("all", *DOMAINS))
    parser.add_argument("--list", action="store_true", help="list selected test modules")
    args = parser.parse_args(argv)
    names = selected(args.domain)
    if args.list:
        for name in names:
            print(name)
        return 0
    root = Path(__file__).resolve().parents[1] / "tests"
    suite = unittest.TestSuite()
    loader = unittest.TestLoader()
    for name in names:
        if not (root / name).is_file():
            print(f"Missing repair test module: {name}", file=sys.stderr)
            return 2
        found = loader.discover(str(root), pattern=name)
        if not found.countTestCases():
            print(f"Empty repair test module: {name}", file=sys.stderr)
            return 2
        suite.addTests(found)
    print(f"Offline repair domain: {args.domain}; {suite.countTestCases()} tests", flush=True)
    return 0 if unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
