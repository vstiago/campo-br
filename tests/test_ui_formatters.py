"""Testes unitários diretos (Node v22) para web/js/ui-formatters.js e regressões P0 (WBS 12.1)."""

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


def test_ui_formatters_direct_node_helpers_and_report_core_integration() -> None:
    node = _require_node()
    script = r"""
import assert from "node:assert/strict";
import {
  classifyUiError,
  createKpiElement,
  createResponsiveTable,
  humanizeErrorFields,
  humanizeSlug,
} from "./web/js/ui-formatters.js";
import { extractResultLines } from "./web/vendor/ecobr/report-core.js";

// 1) humanizeSlug mapeia slugs internos para rótulos cidadãos acentuados
assert.equal(humanizeSlug("track", "familiar"), "Agricultura familiar");
assert.equal(humanizeSlug("porte", "minifundio"), "Minifúndio (< 1 MF)");
assert.equal(humanizeSlug("porte", "media"), "Média propriedade (4 a 15 MF)");
assert.equal(humanizeSlug("funrural", "folha"), "Folha de pagamento");
assert.equal(humanizeSlug("funrural", "comercializacao"), "Comercialização");
assert.equal(
  humanizeSlug("reforma_status", "nao_contribuinte"),
  "Não contribuinte (isento até R$ 3,6M)",
);
assert.equal(humanizeSlug("reforma_rec", "avaliar_opcao_voluntaria"), "Avaliar opção voluntária");
assert.equal(humanizeSlug("garantia_safra", "inelegivel"), "Inelegível");
assert.equal(
  humanizeSlug("calendar_profile", "pf_contribuinte"),
  "Produtor PF (Contribuinte Individual)",
);
assert.equal(humanizeSlug("calendar_priority", "critica"), "Crítica");
assert.equal(humanizeSlug("calendar_priority", "info"), "Informativa");
assert.equal(humanizeSlug("pgpm_status", "abaixo_do_minimo"), "Abaixo do preço mínimo");
assert.equal(humanizeSlug("contract_risk", "medio"), "Médio");
assert.equal(humanizeSlug("module", "renegociacao-credito"), "Renegociação Rural (MCR 2-6-4)");
assert.equal(humanizeSlug("track", ""), "—");

// 2) classifyUiError separa privacidade/PII de erros de validação numérica e humaniza snake_case
const piiErr = classifyUiError(new Error("O campo contém CPF detectado no texto."));
assert.equal(piiErr.kind, "pii");
assert.match(piiErr.prefix, /privacidade/i);

const carPiiErr = classifyUiError(new Error("Código CAR não permitido."));
assert.equal(carPiiErr.kind, "pii");

const valErr = classifyUiError(new Error("peso_bruto_kg deve ser estritamente maior que tara_kg."));
assert.equal(valErr.kind, "validation");
assert.match(valErr.prefix, /Verifique os dados/i);
assert.equal(
  valErr.message,
  "Peso bruto (kg) deve ser estritamente maior que Tara do caminhão (kg).",
);
assert.equal(humanizeErrorFields("umidade_pct fora da faixa"), "Umidade (%) fora da faixa");

// Falsos positivos evitados com word boundaries (CAR em carencia/carregar/carcaca)
const fpCarencia = classifyUiError(
  new Error("carencia_anos deve ser estritamente menor que prazo_anos."),
);
assert.equal(fpCarencia.kind, "validation");
assert.equal(fpCarencia.message, "Carência (anos) deve ser estritamente menor que Prazo (anos).");

const fpCarregar = classifyUiError(
  new Error("Não foi possível carregar zarc-manifest.json (HTTP 503)."),
);
assert.equal(fpCarregar.kind, "validation");

const fpCarcaca = classifyUiError(new Error("rendimento_carcaca_pct fora da faixa"));
assert.equal(fpCarcaca.kind, "validation");
assert.equal(fpCarcaca.message, "Rendimento de carcaça (%) fora da faixa");

// 3) DOM mínimo para testar createKpiElement + report-core.js e createResponsiveTable
function makeMockNode(tagName) {
  const attrs = new Map();
  const children = [];
  const node = {
    tagName: tagName.toUpperCase(),
    nodeType: 1,
    className: "",
    children,
    parentNode: null,
    _text: "",
    get textContent() {
      if (children.length === 0) return this._text;
      return children.map((c) => c.textContent).join(" ");
    },
    set textContent(v) {
      this._text = String(v);
    },
    setAttribute(k, v) {
      attrs.set(k, String(v));
    },
    getAttribute(k) {
      return attrs.has(k) ? attrs.get(k) : null;
    },
    appendChild(child) {
      child.parentNode = this;
      children.push(child);
      return child;
    },
    get classList() {
      return {
        contains: (cls) => this.className.split(/\s+/).includes(cls),
      };
    },
    matches(selector) {
      return selector.split(",").some((part) => {
        const s = part.trim();
        if (!s) return false;
        if (s.startsWith(".")) return this.classList.contains(s.slice(1));
        if (s.startsWith("[") && s.endsWith("]")) {
          const inner = s.slice(1, -1);
          const [k, v] = inner.split("=");
          if (v !== undefined) return this.getAttribute(k) === v.replace(/^"|"$/g, "");
          return this.getAttribute(k) !== null;
        }
        return this.tagName === s.toUpperCase();
      });
    },
    closest(selector) {
      let cur = this;
      while (cur) {
        if (cur.matches(selector)) return cur;
        cur = cur.parentNode;
      }
      return null;
    },
    querySelector(selector) {
      return this.querySelectorAll(selector)[0] || null;
    },
    querySelectorAll(selector) {
      const out = [];
      const walk = (n) => {
        for (const ch of n.children) {
          if (ch.matches(selector)) out.push(ch);
          walk(ch);
        }
      };
      walk(this);
      return out;
    },
  };
  return node;
}

const mockDoc = { createElement: (tag) => makeMockNode(tag) };
const container = mockDoc.createElement("div");
const kpi = createKpiElement(
  mockDoc,
  "Opção mais econômica",
  "Folha de pagamento",
  "Economia: R$ 4.200,00/ano",
  true,
);
container.appendChild(kpi);

assert.ok(kpi.classList.contains("kpi-card"));
assert.ok(kpi.classList.contains("kpi-box"));
assert.ok(kpi.classList.contains("is-highlight"));
assert.equal(kpi.getAttribute("data-share-highlight"), "true");
assert.equal(kpi.querySelector("[data-share-label]")?.textContent, "Opção mais econômica");
assert.equal(kpi.querySelector("[data-share-value]")?.textContent, "Folha de pagamento");
assert.equal(kpi.querySelector("[data-share-sub]")?.textContent, "Economia: R$ 4.200,00/ano");

const extracted = extractResultLines(container);
assert.deepEqual(extracted, ["Opção mais econômica: Folha de pagamento"]);

const tblWrap = createResponsiveTable(
  mockDoc,
  ["Cultura", "Peso líquido"],
  [["Soja", "29.400,00 kg"]],
  { caption: "Resumo do romaneio" },
);
assert.ok(tblWrap.classList.contains("table-wrap"));
assert.equal(tblWrap.querySelector("table")?.tagName, "TABLE");
assert.equal(tblWrap.querySelector("caption")?.textContent, "Resumo do romaneio");
"""
    proc = subprocess.run(
        [node, "--input-type=module", "-e", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"


def test_wbs121_p0_regressions_in_app_and_footer() -> None:
    app_src = (ROOT / "web" / "js" / "app.js").read_text(encoding="utf-8")
    index_html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")

    # P0 #1: formatDecBr importado de ./money.js para romaneio-graos
    assert "formatDecBr" in app_src.split('from "./money.js"')[0]
    # P0 #2: picker.element inexistente removido de renegociacao-credito
    assert "picker.element" not in app_src
    # Classes CSS quebradas ou indefinidas removidas
    broken_classes = (
        '"panel-card"',
        '"card form-card"',
        '"alerts-box',
        '"check-row"',
        "is-warning",
        "result-card",
        "result-header",
        "result-region",
        "btn-row",
        "form-actions",
    )
    for broken_cls in broken_classes:
        assert broken_cls not in app_src, f"Classe CSS quebrada encontrada: {broken_cls}"
    # Nenhum município faltante ou boot deve passar por showPiiError
    assert 'showPiiError(resultBox, "Selecione' not in app_src
    assert "showPiiError(panelsHost," not in app_src
    # PF vs. PJ usa makeKpi (não <strong className="kpi-value"> manual)
    assert 'el("strong", { className: "kpi-value"' not in app_src
    # Footer inclui /delta-t-clima/
    assert "./delta-t-clima/" in index_html
    # Todos os 20 painéis de formulário usam guardFormTextInputs
    assert app_src.count("guardFormTextInputs(form)") >= 20
