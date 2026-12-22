"""Generate the package's static requirements only. Never export simulated grants."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "contracts" / "feature-catalog.json"
OUTPUT = ROOT / "backend/src/marketing_platform/domain/feature_requirements.json"


def main() -> None:
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    rows = [flag for group in catalog["groups"] for flag in group["flags"]]
    requirements = {row["key"]: row["requires"] for row in rows}
    if not rows or len(requirements) != len(rows):
        raise ValueError("Empty catalog or duplicate feature keys")
    OUTPUT.write_text(
        json.dumps(requirements, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"Exported {len(rows)} feature keys and their prerequisites")


if __name__ == "__main__":
    main()
