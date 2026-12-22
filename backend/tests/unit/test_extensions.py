import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[2] / "src"))

from marketing_platform.extensions.protocol import ExtensionManifest, ExtensionRegistry


class ExtensionProtocolTests(unittest.TestCase):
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
        manifest = ExtensionManifest("commercial.example", "0.1.0", "Example", "Commercial", ">=0.1.0")
        registry.register(manifest)
        with self.assertRaises(ValueError):
            registry.register(manifest)


if __name__ == "__main__":
    unittest.main()
