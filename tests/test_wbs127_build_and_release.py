"""Testes rápidos e regressão E2E para build estático (26+1 rotas), OG, SW e release v0.7.0."""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

import pytest

from campo_br import __version__

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"

EXPECTED_26_ROUTES = (
    "raio-x",
    "zarc",
    "funrural",
    "reforma-rural",
    "credito-safra",
    "garantia-safra",
    "terra-itr",
    "irpf-lcdpr",
    "calendario-campo",
    "segurado-especial",
    "trabalho-rural",
    "compras-publicas",
    "pgpm-pgpaf",
    "contratos-agrarios",
    "pf-vs-pj-rural",
    "renegociacao-credito",
    "romaneio-graos",
    "pecuaria",
    "boi-gordo",
    "pecuaria-leite",
    "calagem",
    "semeadura",
    "calibracao-pulverizador",
    "medidas-agrarias",
    "energia-irrigacao",
    "delta-t-clima",
)


def _load_build_web_module() -> ModuleType:
    if "build_web" in sys.modules:
        return sys.modules["build_web"]
    spec = importlib.util.spec_from_file_location("build_web", ROOT / "scripts" / "build_web.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["build_web"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_wbs127_build_web_fast_mocked_og(tmp_path: Path) -> None:
    """Executa build_web.py com mock de render_og_card_png para loop local ultrarrápido."""
    bw = _load_build_web_module()
    assert len(bw.ROUTES) == 26
    assert {r.slug for r in bw.ROUTES} == set(EXPECTED_26_ROUTES)
    assert [r.slug for r in bw.COMPAT_ROUTES] == ["campo-util"]

    base_html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    gs_route = next(r for r in bw.ROUTES if r.slug == "garantia-safra")
    gs_html = bw._build_route_html(base_html, gs_route, noindex=False)
    assert 'data-initial-tab="garantia-safra" class="is-tool-mode"' in gs_html
    assert '<meta name="robots" content="index,follow,max-image-preview:large" />' in gs_html
    assert "noindex" not in gs_html
    assert "og/garantia-safra.png" in gs_html
    assert "aria-selected" not in gs_html

    compat_html = bw._build_route_html(base_html, bw.COMPAT_ROUTES[0], noindex=True)
    assert '<meta name="robots" content="noindex, follow" />' in compat_html
    assert "index,follow,max-image-preview:large" not in compat_html
    assert "og-image.png" in compat_html

    llms_txt = bw._build_llms_txt()
    assert "v0.7.0" in llms_txt
    assert "26 módulos / rotas SEO" in llms_txt
    assert "27 imagens OG" in llms_txt
    assert "/garantia-safra/" in llms_txt
    assert "/boi-gordo/" in llms_txt
    assert "/calagem/" in llms_txt

    # Simula _generate_og_images em tmp_path sem renderização PIL lenta
    fake_png = (WEB_DIR / "og-image.png").read_bytes()
    with (
        patch.object(bw, "WEB_DIR", tmp_path),
        patch.object(bw, "OG_DIR", tmp_path / "og"),
        patch.object(bw, "render_og_card_png", return_value=fake_png) as mock_render,
        patch.object(bw, "inspect_png_dimensions", return_value=(1200, 630)),
    ):
        og_files = bw._generate_og_images()
    assert len(og_files) == 27
    assert mock_render.call_count == 27


def test_wbs127_static_artifacts_zero_pii_and_compat_page() -> None:
    """Valida todos os 26 HTMLs ativos, compat /campo-util/, 27 OGs, sitemap e higiene Zero-PII."""
    assert __version__ == "0.7.0"

    # 26 rotas SEO ativas + 26 OGs de rota + og-image.png = 27 OGs
    assert (WEB_DIR / "og-image.png").exists()
    assert (WEB_DIR / "favicon.ico").exists()
    og_dir_pngs = sorted(p.stem for p in (WEB_DIR / "og").glob("*.png"))
    assert len(og_dir_pngs) == 26
    assert set(og_dir_pngs) == set(EXPECTED_26_ROUTES)

    for slug in EXPECTED_26_ROUTES:
        html_path = WEB_DIR / slug / "index.html"
        assert html_path.exists(), f"Rota estática ausente: {html_path}"
        html = html_path.read_text(encoding="utf-8")
        assert "Zero-PII" not in html, f"Jargão 'Zero-PII' em {slug}/index.html"
        assert 'target="_blank"' not in html, f"target='_blank' em {slug}/index.html"
        assert f'data-initial-tab="{slug}"' in html
        assert '<meta name="robots" content="index,follow,max-image-preview:large" />' in html
        assert "noindex" not in html

    # Página de compatibilidade /campo-util/
    compat_html = (WEB_DIR / "campo-util" / "index.html").read_text(encoding="utf-8")
    assert '<meta name="robots" content="noindex, follow" />' in compat_html
    assert "Zero-PII" not in compat_html
    assert 'target="_blank"' not in compat_html

    # sitemap.xml com 27 entradas (home + 26 rotas ativas; sem campo-util)
    sitemap = (WEB_DIR / "sitemap.xml").read_text(encoding="utf-8")
    assert sitemap.count("<loc>") == 27
    assert "/campo-util/" not in sitemap
    for slug in EXPECTED_26_ROUTES:
        assert f"/{slug}/</loc>" in sitemap

    # 404.html e sw.js v0.7.0
    html_404 = (WEB_DIR / "404.html").read_text(encoding="utf-8")
    assert "/garantia-safra/" in html_404
    assert "/calagem/" in html_404
    sw_js = (WEB_DIR / "sw.js").read_text(encoding="utf-8")
    assert f'CACHE_NAME = "campo-br-v{__version__}-' in sw_js


def test_seo_metadata_h1_jsonld_and_social_cards() -> None:
    """Garante H1 único por rota, title<=60, description<=160, JSON-LD, OG e Twitter Cards."""
    import json
    from html.parser import HTMLParser

    class _Inspector(HTMLParser):
        def __init__(self) -> None:
            super().__init__(convert_charrefs=True)
            self._in_title = False
            self._in_h1 = False
            self._in_ld = False
            self.title = ""
            self.h1s: list[str] = []
            self._h1_buf = ""
            self.ld_blocks: list[str] = []
            self._ld_buf = ""
            self.metas: dict[str, str] = {}
            self.links: list[dict[str, str]] = []

        def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            d = {k.lower(): (v or "") for k, v in attrs}
            if tag == "title":
                self._in_title = True
            elif tag == "h1":
                self._in_h1 = True
                self._h1_buf = ""
            elif tag == "script" and d.get("type") == "application/ld+json":
                self._in_ld = True
                self._ld_buf = ""
            elif tag == "meta":
                key = d.get("name") or d.get("property")
                if key:
                    self.metas[key.lower()] = d.get("content", "")
            elif tag == "link":
                self.links.append(d)

        def handle_endtag(self, tag: str) -> None:
            if tag == "title":
                self._in_title = False
            elif tag == "h1":
                self._in_h1 = False
                self.h1s.append(" ".join(self._h1_buf.split()))
            elif tag == "script" and self._in_ld:
                self._in_ld = False
                self.ld_blocks.append(self._ld_buf.strip())

        def handle_data(self, data: str) -> None:
            if self._in_title:
                self.title += data
            if self._in_h1:
                self._h1_buf += data
            if self._in_ld:
                self._ld_buf += data

    pages = [("", WEB_DIR / "index.html")] + [
        (slug, WEB_DIR / slug / "index.html") for slug in EXPECTED_26_ROUTES
    ]
    seen_h1s: set[str] = set()
    seen_titles: set[str] = set()

    for slug, path in pages:
        insp = _Inspector()
        insp.feed(path.read_text(encoding="utf-8"))
        title = " ".join(insp.title.split())
        desc = insp.metas.get("description", "")
        assert 20 <= len(title) <= 60, f"{path}: title ({len(title)}c) fora do limite: {title}"
        assert 120 <= len(desc) <= 160, f"{path}: description ({len(desc)}c) fora do limite"
        assert title not in seen_titles, f"Title duplicado: {title}"
        seen_titles.add(title)

        assert len(insp.h1s) == 1, f"{path}: esperado 1 <h1>, obtido {insp.h1s}"
        h1 = insp.h1s[0]
        assert h1 != "campo-br", f"{path}: <h1> genérico 'campo-br'"
        assert h1 not in seen_h1s, f"{path}: <h1> duplicado: {h1}"
        seen_h1s.add(h1)

        for meta_key in (
            "og:site_name",
            "og:title",
            "og:description",
            "og:url",
            "og:image",
            "og:image:type",
            "og:image:alt",
            "twitter:card",
            "twitter:title",
            "twitter:description",
            "twitter:image",
            "twitter:image:alt",
        ):
            assert insp.metas.get(meta_key), f"{path}: meta {meta_key} ausente"
        assert insp.metas["twitter:card"] == "summary_large_image"

        rels = {link.get("rel", "") for link in insp.links}
        for req_rel in ("canonical", "sitemap", "alternate", "apple-touch-icon"):
            assert req_rel in rels, f"{path}: link rel={req_rel} ausente"

        assert len(insp.ld_blocks) == 1, f"{path}: esperado 1 bloco JSON-LD"
        ld_obj = json.loads(insp.ld_blocks[0])
        types = {node.get("@type") for node in ld_obj.get("@graph", [])}
        if slug == "":
            assert {"WebSite", "WebApplication", "FAQPage"}.issubset(types)
        else:
            assert {"WebApplication", "BreadcrumbList", "FAQPage"}.issubset(types)


def test_wbs127_catalog_has_no_fallback_panels_and_legacy_hashes_work() -> None:
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js não disponível")
    script = r"""
import assert from "node:assert/strict";
import { HUB_TOOLS, resolveLegacyHash } from "./web/js/catalog-ui.js";
import { encodeToolShareUrl, decodeToolShareHash } from "./web/js/session-share.js";

assert.equal(HUB_TOOLS.length, 26);
for (const t of HUB_TOOLS) {
  assert.equal(t.fallbackPanel, undefined, `fallbackPanel residual em ${t.slug}`);
}

assert.deepEqual(resolveLegacyHash("#garantia-safra"), {
  slug: "garantia-safra",
  mode: "garantia-safra",
});
assert.deepEqual(resolveLegacyHash("#calagem"), { slug: "calagem", mode: "calagem" });
assert.deepEqual(resolveLegacyHash("#boi-gordo"), { slug: "boi-gordo", mode: "boi-gordo" });
assert.deepEqual(resolveLegacyHash("#pecuaria-leite"), {
  slug: "pecuaria-leite",
  mode: "leite",
});
assert.deepEqual(resolveLegacyHash("#campo-util"), {
  slug: "campo-util",
  hubCategory: "manejo-balanca",
});

// Round-trip #s= ecobr-v1 na rota definitiva /medidas-agrarias/
const built = encodeToolShareUrl(
  "https://vstiago.github.io/campo-br/medidas-agrarias/",
  "medidas-agrarias",
  { conv_categoria: "massa", conv_origem: "arroba", conv_valor: "20" },
);
assert.equal(built.tooLong, false);
const hash = built.url.slice(built.url.indexOf("#"));
const decoded = decodeToolShareHash(hash);
assert.equal(decoded.format, "ecobr-v1");
assert.equal(decoded.slug, "medidas-agrarias");
assert.equal(decoded.fields.conv_origem, "arroba");
"""
    proc = subprocess.run(
        [node, "--input-type=module", "-e", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"
