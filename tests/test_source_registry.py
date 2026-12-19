import unittest
from unittest.mock import AsyncMock, patch
from audio_engine.registry import SourceRegistry, RegistryError

class FakeAdapter:
    def __init__(self, source_id="sample", tier="discovery", enabled=True):
        self.source_id = source_id
        self.source_name = "Sample"
        self.tier = tier
        self.enabled = enabled
    async def search(self, request): return []
    async def resolve(self, candidate): return {}

class RegistryTests(unittest.TestCase):
    def test_registers_reviewed_adapter_and_lists_tier(self):
        registry = SourceRegistry()
        adapter = FakeAdapter()
        registry.register(adapter)
        self.assertEqual(registry.adapters_for("discovery"), (adapter,))
        self.assertEqual(registry.entries()[0].source_id, "sample")
    def test_duplicate_source_ids_rejected(self):
        registry = SourceRegistry()
        registry.register(FakeAdapter())
        with self.assertRaisesRegex(RegistryError, "duplicate_source_id"):
            registry.register(FakeAdapter())
    def test_invalid_tier_rejected(self):
        with self.assertRaisesRegex(RegistryError, "invalid_source_tier"):
            SourceRegistry().register(FakeAdapter(tier="unreviewed"))
    def test_disabled_adapter_is_not_selected(self):
        registry = SourceRegistry()
        registry.register(FakeAdapter(enabled=False))
        self.assertEqual(registry.adapters_for("discovery"), ())
    def test_incomplete_adapter_contract_rejected(self):
        class Broken:
            source_id = "broken"
            source_name = "Broken"
            tier = "discovery"
            async def search(self, request): return []
        with self.assertRaisesRegex(RegistryError, "adapter_contract_incomplete"):
            SourceRegistry().register(Broken())
    def test_registry_rejects_dynamic_untrusted_names(self):
        class Invalid(FakeAdapter):
            source_id = "../external.module"
        with self.assertRaisesRegex(RegistryError, "invalid_source_id"):
            SourceRegistry().register(Invalid(source_id="../external.module"))


class RegistryAsyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_metadata_enricher_is_forwarded_to_engine(self):
        registry = SourceRegistry()
        request = object()
        enricher = object()
        expected = {"status": "no_verified_match"}
        with patch("audio_engine.core.find_best_audio", new_callable=AsyncMock,
                   return_value=expected) as engine:
            result = await registry.find_best_audio(request, metadata_enricher=enricher)
        self.assertEqual(result, expected)
        engine.assert_awaited_once()
        self.assertIs(engine.await_args.kwargs["metadata_enricher"], enricher)


if __name__ == "__main__": unittest.main()
