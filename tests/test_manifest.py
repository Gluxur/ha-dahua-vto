"""Manifest and HACS metadata checks."""

import json
from pathlib import Path

ROOT = Path(__file__).parent.parent


def test_manifest():
    manifest = json.loads(
        (ROOT / "custom_components" / "dahua_vto" / "manifest.json").read_text()
    )
    assert manifest["domain"] == "dahua_vto"
    assert manifest["config_flow"] is True
    assert manifest["version"] == "2.0.0"
    assert manifest["iot_class"] == "local_push"
    assert manifest["requirements"] == []

    hacs = json.loads((ROOT / "hacs.json").read_text())
    assert hacs["homeassistant"] == "2025.12.0"
