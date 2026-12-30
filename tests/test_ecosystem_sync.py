"""Drift guard para garantir sincronia do ecosystem.json vendorizado com campo-br."""

from __future__ import annotations

import html as html_lib
import importlib.util
import json
import re
import sys
import tomllib
from pathlib import Path
from types import ModuleType
from typing import Any

from campo_br import __version__
from campo_br.mcp_server import MCP_TOOL_NAMES

ROOT = Path(__file__).resolve().parent.parent
ECOSYSTEM_JSON = ROOT / "web" / "vendor" / "ecobr" / "ecosystem.json"
SERVER_JSON = ROOT / "server.json"
PYPROJECT_TOML = ROOT / "pyproject.toml"
STYLES_CSS = ROOT / "web" / "styles.css"
REQUIRED_SITE_IDS = frozenset({"portal", "direitos", "mei", "estudante", "saude", "campo", "atlas"})


def _load_json_dict(path: Path) -> dict[str, Any]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(raw, dict), f"{path.name} deve conter um objeto JSON"
    return raw


def _load_build_web_module() -> ModuleType:
    if "build_web" in sys.modules:
        return sys.modules["build_web"]
    spec = importlib.util.spec_from_file_location("build_web", ROOT / "scripts" / "build_web.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["build_web"] = mod
    spec.loader.exec_module(mod)
    return mod


def _extract_css_var(css: str, selector_pattern: str, var_name: str) -> str:
    block_match = re.search(rf"{selector_pattern}\s*\{{([^}}]+)\}}", css)
    assert block_match is not None, f"Seletor não encontrado em styles.css: {selector_pattern}"
    var_match = re.search(rf"{re.escape(var_name)}\s*:\s*([^;\s]+)\s*;", block_match.group(1))
    assert var_match is not None, f"Variável {var_name} ausente em {selector_pattern}"
    return var_match.group(1).lower()


def test_ecosystem_json_top_level_and_site_hygiene() -> None:
    data = _load_json_dict(ECOSYSTEM_JSON)

    schema_version = data.get("schemaVersion")
    assert isinstance(schema_version, str) and schema_version.strip() != ""
    for url_key in ("hubUrl", "devHubUrl", "kitRepoUrl"):
        val = data.get(url_key)
        assert isinstance(val, str) and val.startswith("https://"), f"{url_key} inválido: {val!r}"

    sites = data.get("sites")
    assert isinstance(sites, list)
    assert len(sites) >= len(REQUIRED_SITE_IDS)

    seen_ids: list[str] = []
    for idx, site in enumerate(sites):
        assert isinstance(site, dict), f"sites[{idx}] deve ser um objeto JSON"

        site_id = site.get("id")
        assert isinstance(site_id, str) and site_id.strip() != "", f"sites[{idx}].id inválido"
        seen_ids.append(site_id)

        nav_label = site.get("navLabel")
        assert isinstance(nav_label, str) and nav_label.strip() != "", (
            f"sites[{site_id}].navLabel inválido"
        )

        site_url = site.get("url")
        assert isinstance(site_url, str) and site_url.startswith("https://"), (
            f"sites[{site_id}].url inválido: {site_url!r}"
        )

        repo_url = site.get("repoUrl")
        if repo_url is not None:
            assert isinstance(repo_url, str) and repo_url.startswith("https://"), (
                f"sites[{site_id}].repoUrl inválido: {repo_url!r}"
            )

        description = site.get("description")
        if description is not None:
            assert isinstance(description, str), f"sites[{site_id}].description deve ser string"
            assert "zero-pii" not in description.lower(), (
                f"sites[{site_id}].description não deve expor jargão 'Zero-PII'"
            )

    assert len(seen_ids) == len(set(seen_ids)), f"IDs duplicados em ecosystem.json: {seen_ids}"
    assert REQUIRED_SITE_IDS.issubset(seen_ids)


def test_ecosystem_json_campo_matches_release_metadata() -> None:
    data = _load_json_dict(ECOSYSTEM_JSON)
    server = _load_json_dict(SERVER_JSON)
    pyproject = tomllib.loads(PYPROJECT_TOML.read_text(encoding="utf-8"))
    project = pyproject["project"]
    urls = project["urls"]
    build_web = _load_build_web_module()
    css = STYLES_CSS.read_text(encoding="utf-8")

    sites = data["sites"]
    assert isinstance(sites, list)
    matches = [site for site in sites if isinstance(site, dict) and site.get("id") == "campo"]
    assert len(matches) == 1
    campo = matches[0]

    expected_modules = len(build_web.ROUTES)
    expected_mcp_tools = len(MCP_TOOL_NAMES)

    pkg = server["packages"][0]
    arg_value = pkg["packageArguments"][0]["value"]
    expected_mcp_cmd = f"{pkg['runtimeHint']} {pkg['identifier']} {arg_value}"

    expected_accent_light = _extract_css_var(css, r":root", "--accent")
    expected_accent_dark = _extract_css_var(css, r':root\[data-theme="dark"\]', "--accent")

    assert campo["name"] == project["name"]
    assert campo["navLabel"] == "Campo"
    assert campo["version"] == __version__ == project["version"] == server["version"]
    assert campo["version"] == pkg["version"]
    assert campo["modulesCount"] == expected_modules
    assert campo["modulesUnit"] == "ferramentas"
    assert campo["mcpToolsCount"] == expected_mcp_tools
    assert campo["mcpRegistryName"] == server["name"]
    assert campo["mcpCommand"] == expected_mcp_cmd
    assert campo["url"] == server["websiteUrl"] == urls["Documentation"]
    assert campo["repoUrl"] == server["repository"]["url"] == urls["Repository"] == urls["Homepage"]
    assert str(campo["accentLight"]).lower() == expected_accent_light
    assert str(campo["accentDark"]).lower() == expected_accent_dark

    description = campo["description"]
    assert isinstance(description, str)
    assert f"{campo['modulesCount']} {campo['modulesUnit']}" in description


def _static_microbar_pills(html_text: str) -> list[dict[str, str]]:
    nav_match = re.search(
        r'<nav class="eco-microbar-nav"[^>]*>(.*?)</nav>', html_text, flags=re.DOTALL
    )
    assert nav_match is not None, "Micro-Bar estática (.eco-microbar-nav) ausente"
    pills: list[dict[str, str]] = []
    for attrs, label in re.findall(
        r'<a\s+([^>]*class="eco-pill"[^>]*)>(.*?)</a>', nav_match.group(1), flags=re.DOTALL
    ):
        parsed = dict(re.findall(r'([\w-]+)="([^"]*)"', attrs))
        parsed["label"] = html_lib.unescape(label.strip())
        pills.append(parsed)
    return pills


def test_static_microbar_matches_ecosystem_json() -> None:
    """A Micro-Bar é renderizada estaticamente (primeiro paint); deve espelhar o ecosystem.json."""
    registry = _load_json_dict(ECOSYSTEM_JSON)
    index_html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    pills = _static_microbar_pills(index_html)

    expected = [(s["navLabel"], s["url"]) for s in registry["sites"]]
    expected.append(("Dev & MCP", registry["devHubUrl"]))

    campo_url = next(s["url"] for s in registry["sites"] if s["id"] == "campo")
    normalized = [
        (p["label"], campo_url if p.get("id") == "eco-pill-current" else p["href"]) for p in pills
    ]
    assert normalized == expected, "Micro-Bar estática fora de sincronia com ecosystem.json"

    current = [p for p in pills if p.get("aria-current") == "page"]
    assert len(current) == 1, "Exatamente uma pill deve ter aria-current=page"
    assert current[0]["label"] == "Campo"
    assert current[0]["href"] == "./"
    assert current[0].get("id") == "eco-pill-current"

    for btn_id in ("btn-font-dec", "btn-font-reset", "btn-font-inc", "btn-theme-toggle"):
        count = index_html.count(f'id="{btn_id}"')
        assert count == 1, f"#{btn_id} deve aparecer exatamente uma vez"


def test_static_microbar_propagated_to_all_routes() -> None:
    index_html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    root_pills = _static_microbar_pills(index_html)
    expected = [
        {**p, "href": "../"} if p.get("id") == "eco-pill-current" else p for p in root_pills
    ]
    route_pages = sorted(
        p for p in (ROOT / "web").glob("*/index.html") if p.parent.name not in {"vendor"}
    )
    assert len(route_pages) >= 26
    for page in route_pages:
        html_text = page.read_text(encoding="utf-8")
        assert _static_microbar_pills(html_text) == expected, (
            f"Micro-Bar divergente em {page.relative_to(ROOT)} — rode scripts/build_web.py"
        )


def test_header_bar_order_matches_ecosystem_layout() -> None:
    """Ordem: Micro-Bar → site-header → emergency-bar → active-tool-bar (como saude-br)."""
    pages = [ROOT / "web" / "index.html", *sorted((ROOT / "web").glob("*/index.html"))]
    for page in pages:
        html_text = page.read_text(encoding="utf-8")
        if 'id="eco-microbar-host"' not in html_text:
            continue
        microbar = html_text.index('id="eco-microbar-host"')
        header_open = html_text.index('<header class="site-header"')
        header_close = html_text.index("</header>")
        emergency = html_text.index('<aside class="emergency-bar"')
        tool_bar = html_text.index('id="active-tool-bar"')
        assert microbar < header_open < header_close < emergency < tool_bar, (
            f"Ordem das barras do topo incorreta em {page.relative_to(ROOT)}"
        )
