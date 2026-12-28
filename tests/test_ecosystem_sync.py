"""Drift guard para garantir sincronia do ecosystem.json vendorizado com campo-br."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from campo_br import __version__

ROOT = Path(__file__).resolve().parent.parent
ECOSYSTEM_JSON = ROOT / "web" / "vendor" / "ecobr" / "ecosystem.json"
REQUIRED_SITE_IDS = frozenset({"portal", "direitos", "mei", "estudante", "saude", "campo", "atlas"})


def _load_ecosystem() -> dict[str, Any]:
    raw = json.loads(ECOSYSTEM_JSON.read_text(encoding="utf-8"))
    assert isinstance(raw, dict)
    return raw


def test_ecosystem_json_contains_expected_sites() -> None:
    data = _load_ecosystem()
    sites = data["sites"]
    assert isinstance(sites, list)
    assert len(sites) >= 6

    site_ids = {site["id"] for site in sites if isinstance(site, dict) and "id" in site}
    assert REQUIRED_SITE_IDS.issubset(site_ids)


def test_ecosystem_json_campo_matches_release_metadata() -> None:
    data = _load_ecosystem()
    sites = data["sites"]
    assert isinstance(sites, list)

    matches = [site for site in sites if isinstance(site, dict) and site.get("id") == "campo"]
    assert len(matches) == 1
    campo = matches[0]

    assert campo["version"] == __version__
    assert campo["modulesCount"] == 26
    assert campo["mcpToolsCount"] == 26
    assert campo["url"] == "https://vstiago.github.io/campo-br/"
    assert campo["repoUrl"] == "https://github.com/vstiago/campo-br"

    description = campo["description"]
    assert isinstance(description, str)
    assert "26 ferramentas" in description
