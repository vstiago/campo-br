"""Testes Node v22 diretos para catalog-ui, session-share e reactive-shell (WBS 12.2)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _require_node() -> str:
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js não disponível no ambiente")
    return node


def test_wbs122_catalog_session_and_reactive_shell_direct_node() -> None:
    node = _require_node()
    script = r"""
import assert from "node:assert/strict";
import {
  EMERGENCY_LINKS,
  HUB_CATEGORIES,
  HUB_TOOLS,
  HUB_TRIAGE_SHORTCUTS,
  buildCommandPaletteItems,
  filterHubTools,
  resolveLegacyHash,
} from "./web/js/catalog-ui.js";
import {
  createCampoSessionStore,
  createMemoryStorageAdapter,
  decodeToolShareHash,
  encodeToolShareUrl,
  isLegacyRaioXShareHash,
} from "./web/js/session-share.js";
import {
  createReactiveController,
  syncConditionalFields,
} from "./web/js/reactive-shell.js";

// 1) Catálogo do Hub: 5 categorias balanceadas (5/5/5/6/5 = 26 ferramentas) e 6 triagens
assert.equal(HUB_CATEGORIES.length, 5);
assert.equal(HUB_TOOLS.length, 26);
assert.equal(HUB_TRIAGE_SHORTCUTS.length, 6);
const counts = HUB_CATEGORIES.map((c) => HUB_TOOLS.filter((t) => t.category === c.id).length);
assert.deepEqual(counts, [5, 5, 5, 6, 5]);
assert.ok(EMERGENCY_LINKS.some((l) => l.href === "tel:199"));
assert.ok(EMERGENCY_LINKS.some((l) => l.href === "tel:135"));
assert.ok(EMERGENCY_LINKS.some((l) => l.href === "tel:167"));

// 2) LEGACY_HASH_MAP & busca / filtro não-excludente de Trilha
assert.deepEqual(resolveLegacyHash("#pgpm"), { slug: "pgpm-pgpaf", mode: "pgpm" });
assert.deepEqual(resolveLegacyHash("#pncp"), { slug: "compras-publicas", mode: "pncp" });
assert.deepEqual(
  resolveLegacyHash("#campo-util"),
  { slug: "campo-util", hubCategory: "manejo-balanca" },
);
assert.deepEqual(resolveLegacyHash("#zarc"), { slug: "zarc" });
assert.equal(resolveLegacyHash("#s=m=5107925"), null);

const familiarHighlighted = filterHubTools(HUB_TOOLS, { track: "familiar" });
assert.equal(familiarHighlighted.length, 26, "Trilha destaca sem ocultar ferramentas");
assert.ok(familiarHighlighted.some((t) => t.slug === "garantia-safra" && t.recommendedForTrack));
assert.ok(familiarHighlighted.some((t) => t.slug === "pf-vs-pj-rural" && !t.recommendedForTrack));

const searchBalanca = filterHubTools(HUB_TOOLS, { query: "balanca soja" });
assert.equal(searchBalanca[0]?.slug, "romaneio-graos");

const palette = buildCommandPaletteItems();
assert.equal(palette.length, 26);

// 3) Sessão estritamente em memória (Map) + bloqueio Zero-PII rural
const mem = createMemoryStorageAdapter();
mem.setItem("k", "v");
assert.equal(mem.getItem("k"), "v");
mem.removeItem("k");
assert.equal(mem.getItem("k"), null);

const store = createCampoSessionStore();
store.setMany({
  municipio_ibge: "5107925",
  uf: "MT",
  area_total_ha: "50",
  cpf: "123.456.789-01",
  cultura_principal: "CPF 123.456.789-01",
});
const snap = store.getAll();
assert.equal(snap.municipio_ibge, "5107925");
assert.equal(snap.uf, "MT");
assert.equal(snap.area_total_ha, "50");
assert.equal(snap.cpf, undefined);
assert.equal(snap.cultura_principal, undefined);
store.clear();
assert.equal(store.get("municipio_ibge"), "");

// 4) Codec duplo #s=: legado Raio-X v1/v2 + módulos sem m= + ecobr-v1 com bloqueio PII rural
const legacyHash = "#s=m=5107925&a=80&r=450000&f=90000&t=familiar&v=2027-01";
assert.equal(isLegacyRaioXShareHash(legacyHash), true);
const decLegacy = decodeToolShareHash(legacyHash);
assert.equal(decLegacy?.format, "raio-x-legacy");
assert.equal(decLegacy?.slug, "", "hash legado não deve sequestrar rota de outro módulo");
assert.equal(decLegacy?.params.m, "5107925");
assert.equal(decLegacy?.params.a, "80");

const legacyFunrural =
  "#s=pf=pf_contribuinte_individual&r=500000&yr=2027&t=medio_empresarial&v=2027-01";
assert.equal(isLegacyRaioXShareHash(legacyFunrural), true);
const decFunrural = decodeToolShareHash(legacyFunrural);
assert.equal(decFunrural?.format, "raio-x-legacy");
assert.equal(decFunrural?.slug, "");
assert.equal(decFunrural?.params.pf, "pf_contribuinte_individual");
assert.equal(decFunrural?.params.r, "500000");

const built = encodeToolShareUrl("https://vstiago.github.io/campo-br/funrural/", "funrural", {
  receita_bruta_anual_brl: "500000",
  cpf: "123.456.789-01",
  nota: "CAR MT-5107925-1A2B3C4D5E6F78901234567890ABCDEF",
});
assert.ok(built && built.url.includes("#funrural&s="));
assert.ok(built.strippedCount >= 2);
const decV1 = decodeToolShareHash(built.url.slice(built.url.indexOf("#")));
assert.equal(decV1?.format, "ecobr-v1");
assert.equal(decV1?.slug, "funrural");
assert.equal(decV1?.fields.receita_bruta_anual_brl, "500000");
assert.equal(decV1?.fields.cpf, undefined);
assert.equal(decV1?.fields.nota, undefined);

// 5) Reactive controller: init imediato, select via change (sem disparo duplo), texto com debounce
const listeners = new Map();
const fakeForm = {
  addEventListener(ev, fn) {
    listeners.set(ev, fn);
  },
  removeEventListener(ev) {
    listeners.delete(ev);
  },
};
const calls = [];
const ctrl = createReactiveController({
  form: fakeForm,
  mode: "hybrid",
  debounceMs: 25,
  runImmediately: true,
  onCompute: (src) => calls.push(src),
});
assert.deepEqual(calls, ["init"]);
listeners.get("input")({ target: { tagName: "SELECT", type: "select-one" } });
assert.deepEqual(calls, ["init"], "select no evento input não deve disparar duplicado");
listeners.get("change")({ target: { tagName: "SELECT", type: "select-one" } });
assert.deepEqual(calls, ["init", "change"]);
listeners.get("input")({ target: { tagName: "INPUT", type: "text" } });
assert.equal(calls.length, 2, "input texto deve aguardar debounce");
await new Promise((r) => setTimeout(r, 45));
assert.deepEqual(calls, ["init", "change", "input"]);
ctrl.destroy();

// 6) syncConditionalFields oculta/desabilita campo condicional
const hiddenChild = { disabled: false, getAttribute: () => null };
const condNode = {
  hidden: false,
  attrs: { "data-show-when": "tipo=parceria", "aria-hidden": "false" },
  getAttribute(k) { return this.attrs[k] ?? null; },
  setAttribute(k, v) { this.attrs[k] = v; },
  querySelectorAll: () => [hiddenChild],
};
const mockCondForm = {
  querySelectorAll: () => [condNode],
  querySelector: () => ({ value: "arrendamento" }),
};
syncConditionalFields(mockCondForm);
assert.equal(condNode.hidden, true);
assert.equal(condNode.attrs["aria-hidden"], "true");
assert.equal(hiddenChild.disabled, true);
"""
    proc = subprocess.run(
        [node, "--input-type=module", "-e", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"


def test_wbs122_zero_storage_and_emergency_tel_invariants() -> None:
    index_html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert "Zero-PII" not in index_html
    assert 'target="_blank"' not in index_html
    for tel in ("tel:199", "tel:193", "tel:192", "tel:135", "tel:167"):
        assert tel in index_html, f"Link clicável {tel} ausente em web/index.html"
    assert 'data-initial-tab="hub"' in index_html

    # Zero localStorage/sessionStorage em módulos de sessão e app.js (prefs.js cuida de tema/fonte)
    for rel in (
        "web/js/app.js",
        "web/js/catalog-ui.js",
        "web/js/session-share.js",
        "web/js/reactive-shell.js",
    ):
        src = (ROOT / rel).read_text(encoding="utf-8")
        assert "localStorage" not in src, f"localStorage encontrado em {rel}"
        assert "sessionStorage" not in src, f"sessionStorage encontrado em {rel}"


def test_eco_footer_grouped_directory_and_sibling_portals() -> None:
    index_html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert '<footer class="site-footer eco-footer no-print">' in index_html
    assert 'class="tool-directory"' in index_html
    assert index_html.count('class="tool-directory-group"') == 5
    assert index_html.count('data-tool="') == 26
    for portal_url in (
        "https://vstiago.github.io/",
        "https://vstiago.github.io/direitos-br/",
        "https://vstiago.github.io/mei-br/",
        "https://vstiago.github.io/estudante-br/",
        "https://vstiago.github.io/saude-br/",
        "https://vstiago.github.io/atlas-risco-br/",
        "https://vstiago.github.io/dev/",
        "https://github.com/vstiago/campo-br",
    ):
        assert portal_url in index_html, f"Link de portal ausente no rodapé: {portal_url}"
    assert '<a href="./" aria-current="page">Campo</a>' in index_html
    assert 'href="./llms.txt"' in index_html
    assert 'href="./llms-full.txt"' in index_html

    sub_html = (ROOT / "web" / "raio-x" / "index.html").read_text(encoding="utf-8")
    assert '<footer class="site-footer eco-footer no-print">' in sub_html
    assert '<a href="../" aria-current="page">Campo</a>' in sub_html
    assert 'href="../calagem/" data-tool="calagem"' in sub_html
    assert 'href="../llms-full.txt"' in sub_html


def test_contextual_ecosystem_companion_links() -> None:
    node = _require_node()
    script = r"""
import assert from "node:assert/strict";
import {
  ECOSYSTEM_COMPANION_BY_TOOL,
  getCompanionEcosystemLinks,
} from "./web/js/catalog-ui.js";

const expectedTools = [
  "pf-vs-pj-rural",
  "reforma-rural",
  "funrural",
  "compras-publicas",
  "renegociacao-credito",
  "garantia-safra",
  "delta-t-clima",
  "zarc",
  "segurado-especial",
  "irpf-lcdpr",
  "trabalho-rural",
  "energia-irrigacao",
  "contratos-agrarios",
  "credito-safra",
];

for (const slug of expectedTools) {
  assert.ok(ECOSYSTEM_COMPANION_BY_TOOL[slug]?.length >= 1, `Missing companion links for ${slug}`);
  const links = getCompanionEcosystemLinks(slug);
  for (const item of links) {
    assert.ok(item.url.startsWith("https://vstiago.github.io/"), `Invalid URL ${item.url}`);
    assert.ok(item.title.length > 0 && item.subtitle.length > 0);
  }
}

// Export intersection with mei-br
const pvp = getCompanionEcosystemLinks("pf-vs-pj-rural");
assert.ok(pvp.some((l) => l.url === "https://vstiago.github.io/mei-br/exportacao-produtos/"));
assert.ok(pvp.some((l) => l.url === "https://vstiago.github.io/mei-br/simples-vs-presumido/"));

// PNAE/PAA intersection with direitos-br, mei-br, and estudante-br
const cp = getCompanionEcosystemLinks("compras-publicas");
assert.ok(cp.some((l) => l.url === "https://vstiago.github.io/direitos-br/paa/"));
assert.ok(cp.some((l) => l.url === "https://vstiago.github.io/mei-br/vender-governo/"));
assert.ok(cp.some((l) => l.url === "https://vstiago.github.io/estudante-br/creche-transporte/"));

// Zero-PII IBGE municipality hash appended to atlas-risco-br when valid 7-digit code is provided
const renegWithMuni = getCompanionEcosystemLinks("renegociacao-credito", { muniCode: "5107925" });
assert.ok(renegWithMuni.some((l) => l.url === "https://vstiago.github.io/atlas-risco-br/#muni=5107925"));
const renegBadMuni = getCompanionEcosystemLinks("renegociacao-credito", { muniCode: "123" });
assert.ok(renegBadMuni.some((l) => l.url === "https://vstiago.github.io/atlas-risco-br/"));

console.log("OK");
"""
    proc = subprocess.run(
        [node, "--input-type=module", "-e", script],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.stdout.strip() == "OK"
