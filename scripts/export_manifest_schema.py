"""Regenerate the standalone extension manifest schema with an installed backend."""

import json
from pathlib import Path

from marketing_platform.extensions.protocol import ExtensionManifest
from pydantic import TypeAdapter

if __name__ == "__main__":
    path = Path(__file__).resolve().parents[1] / "extensions/v1/manifest.schema.json"
    schema = TypeAdapter(ExtensionManifest).json_schema()
    path.write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8", newline="\n")
