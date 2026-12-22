import json
import sys
import unittest
from dataclasses import replace
from pathlib import Path

from pydantic import TypeAdapter

sys.path.insert(0, str(Path(__file__).parents[2] / "src"))

from marketing_platform.extensions.protocol import ExtensionManifest, ExtensionRegistry


class ExtensionProtocolTests(unittest.TestCase):
    def test_incompatible_extension_and_unknown_feature_never_enter_registry(self):
        original = ExtensionManifest("example.demo", "1.0", "Example", "Example", ">=0.1")
        for changes in (
            {"core_version": ">=99"},
            {"core_version": "???"},
            {"core_version": ""},
            {"required_features": ("ghost.flag",)},
            {"extension_id": "../outside"},
            {"version": "bad.version"},
            {"capabilities": ("geo.probe", "geo.probe")},
            {"required_features": ("geo.probe", "geo.probe")},
            {"provider": "  "},
            {"protocol_version": 2},
        ):
            with self.subTest(changes=changes):
                registry = ExtensionRegistry()
                with self.assertRaises(ValueError):
                    registry.register(replace(original, **changes))
                self.assertFalse(registry.list())

    def test_standalone_schema_and_example_match_the_core(self):
        root = Path(__file__).parents[3] / "extensions/v1"
        self.assertTrue((root / "manifest.schema.json").is_file())
        schema = json.loads((root / "manifest.schema.json").read_text(encoding="utf-8"))
        adapter = TypeAdapter(ExtensionManifest)
        self.assertEqual(adapter.json_schema(), schema)
        example = adapter.validate_json((root / "example.json").read_bytes())
        registry = ExtensionRegistry()
        registry.register(example)
        self.assertIn("lead.enrich", example.capabilities)

    def test_registry_keeps_manifest_without_loading_private_code(self):
        registry = ExtensionRegistry()
        manifest = ExtensionManifest(
            extension_id="commercial.example",
            version="0.1.0",
            provider="Example Provider",
            license_name="Commercial",
            core_version=">=0.1.0",
            capabilities=("channel.probe",),
            required_features=("channel.xhs",),
        )
        registry.register(manifest)
        self.assertEqual(registry.get("commercial.example"), manifest)
        self.assertEqual(registry.list(), (manifest,))

    def test_registry_rejects_duplicate_extension(self):
        registry = ExtensionRegistry()
        manifest = ExtensionManifest(
            "commercial.example", "0.1.0", "Example", "Commercial", ">=0.1.0"
        )
        registry.register(manifest)
        with self.assertRaises(ValueError):
            registry.register(manifest)


if __name__ == "__main__":
    unittest.main()
