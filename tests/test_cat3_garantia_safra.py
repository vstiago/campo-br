"""Testes de regressão e paridade para WBS 12.4 (Split Garantia-Safra + Cat 3 reativa)."""

from __future__ import annotations

import json
import shutil
import subprocess
from decimal import Decimal
from pathlib import Path

import pytest

from campo_br.catalog.municipios import get_municipio
from campo_br.models.credito_safra import CreditoSafraInput
from campo_br.rules.credito_safra import calcular_credito_safra

ROOT = Path(__file__).resolve().parent.parent


def _require_node() -> str:
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js não disponível no ambiente")
    return node


def test_wbs124_garantia_safra_engine_parity_and_edge_cases() -> None:
    node = _require_node()
    cascavel = get_municipio(2303501)
    manaus = get_municipio(1302603)
    bh = get_municipio(3106200)
    assert cascavel is not None and cascavel.sudene
    assert manaus is not None and manaus.uf == "AM"
    assert bh is not None and not bh.sudene

    # Paridade Python ↔ JS com os 5 inputs de Garantia-Safra + exclusão de aposentadoria rural
    py_inp = CreditoSafraInput(
        code_muni=2303501,
        area_total_ha=Decimal("12"),
        renda_bruta_anual_brl=Decimal("30000"),
        pct_renda_agropecuaria=Decimal("100"),
        possui_caf_ativo=True,
        valor_financiado_brl=Decimal("5000"),
        prazo_total_meses=12,
        carencia_meses=0,
        sistema_amortizacao="sac",
        juros_na_carencia="pagar",
        area_plantada_garantia_safra_ha=Decimal("2.5"),
        renda_familiar_mensal_brl=Decimal("3500.00"),
        aposentadoria_rural_mensal_brl=Decimal("1518.00"),
        cultura_garantia_safra="Feijão",
        perda_municipal_estimada_pct=Decimal("45"),
    )
    py_out = calcular_credito_safra(py_inp, version_or_date="2027-01")
    py_gs = py_out.garantia_safra

    cascavel_json = json.dumps(cascavel.model_dump(mode="json"), ensure_ascii=False)
    manaus_json = json.dumps(manaus.model_dump(mode="json"), ensure_ascii=False)
    bh_json = json.dumps(bh.model_dump(mode="json"), ensure_ascii=False)
    expected_renda_considerada = str(py_gs.renda_considerada_mensal_brl)
    expected_renda_max = str(py_gs.renda_max_mensal_brl)
    expected_beneficio = str(py_gs.beneficio_valor_brl)

    script = f"""
import assert from "node:assert/strict";
import fs from "node:fs";
import {{ calcularCreditoSafra }} from "./web/js/credito-safra.js";
import {{ simularPgpmPgpaf }} from "./web/js/pgpm-pgpaf.js";
import {{ syncConditionalFields }} from "./web/js/reactive-shell.js";
import {{ humanizeSlug }} from "./web/js/ui-formatters.js";

const params = JSON.parse(fs.readFileSync("./web/data/params.json", "utf8"));
const cascavelCe = {cascavel_json};
const manausAm = {manaus_json};
const bhMg = {bh_json};

// 1) Paridade Python ↔ JS com os 5 inputs + exclusão de aposentadoria rural
const res = calcularCreditoSafra(
  {{
    code_muni: 2303501,
    area_total_ha: "12",
    renda_bruta_anual_brl: "30000",
    pct_renda_agropecuaria: "100",
    possui_caf_ativo: true,
    valor_financiado_brl: "5000",
    prazo_total_meses: 12,
    carencia_meses: 0,
    sistema_amortizacao: "sac",
    juros_na_carencia: "pagar",
    area_plantada_garantia_safra_ha: "2.5",
    renda_familiar_mensal_brl: "3500.00",
    aposentadoria_rural_mensal_brl: "1518.00",
    cultura_garantia_safra: "Feijão",
    perda_municipal_estimada_pct: "45",
  }},
  cascavelCe,
  params,
  "2027-01",
);
assert.equal(res.garantia_safra.status_elegibilidade, "{py_gs.status_elegibilidade}");
assert.equal(res.garantia_safra.elegivel, {str(py_gs.elegivel).lower()});
assert.equal(res.garantia_safra.gatilho_acionado, true);
assert.equal(res.garantia_safra.renda_considerada_mensal_brl, "{expected_renda_considerada}");
assert.equal(res.garantia_safra.renda_max_mensal_brl, "{expected_renda_max}");
assert.equal(res.garantia_safra.beneficio_valor_brl, "{expected_beneficio}");

// 2) Erro quando aposentadoria rural > renda familiar mensal
assert.throws(
  () =>
    calcularCreditoSafra(
      {{
        code_muni: 2303501,
        area_total_ha: "12",
        renda_bruta_anual_brl: "30000",
        pct_renda_agropecuaria: "100",
        possui_caf_ativo: true,
        valor_financiado_brl: "5000",
        prazo_total_meses: 12,
        carencia_meses: 0,
        sistema_amortizacao: "sac",
        juros_na_carencia: "pagar",
        renda_familiar_mensal_brl: "1200.00",
        aposentadoria_rural_mensal_brl: "1500.00",
      }},
      cascavelCe,
      params,
      "2027-01",
    ),
  /aposentadoria/i,
);

// 3) Amazonas (AM) elegível fora da SUDENE e Belo Horizonte/MG inelegível fora da SUDENE
const resAm = calcularCreditoSafra(
  {{
    code_muni: 1302603,
    area_total_ha: "12",
    renda_bruta_anual_brl: "30000",
    pct_renda_agropecuaria: "100",
    possui_caf_ativo: true,
    valor_financiado_brl: "5000",
    prazo_total_meses: 12,
    carencia_meses: 0,
    sistema_amortizacao: "sac",
    juros_na_carencia: "pagar",
    area_plantada_garantia_safra_ha: "2.0",
    renda_familiar_mensal_brl: "1800.00",
    aposentadoria_rural_mensal_brl: "0",
    cultura_garantia_safra: "Mandioca",
    perda_municipal_estimada_pct: "45",
  }},
  manausAm,
  params,
  "2027-01",
);
assert.equal(resAm.garantia_safra.municipio_elegivel, true);
assert.equal(resAm.garantia_safra.elegivel, true);

const resMg = calcularCreditoSafra(
  {{
    code_muni: 3106200,
    area_total_ha: "12",
    renda_bruta_anual_brl: "30000",
    pct_renda_agropecuaria: "100",
    possui_caf_ativo: true,
    valor_financiado_brl: "5000",
    prazo_total_meses: 12,
    carencia_meses: 0,
    sistema_amortizacao: "sac",
    juros_na_carencia: "pagar",
    area_plantada_garantia_safra_ha: "2.0",
    renda_familiar_mensal_brl: "1800.00",
  }},
  bhMg,
  params,
  "2027-01",
);
assert.equal(resMg.garantia_safra.municipio_elegivel, false);
assert.equal(resMg.garantia_safra.elegivel, false);

// 4) humanizeSlug("pgpm_status", res.pgpm.situacao) mapeia "abaixo"|"acima"|"igual" reais
const resPgpm = simularPgpmPgpaf(
  {{
    uf: "MT",
    modalidade: "custeio",
    linha_pronaf: "tradicional",
    produto_pgpaf: "milho",
    valor_parcela_brl: "10000.00",
    possui_caf_ativo: true,
    pagamento_ate_vencimento: true,
    pessoa_fisica: true,
    produto_pgpm: "milho",
    preco_recebido_pgpm_brl: "20.00",
    quantidade_unidades_pgpm: "100",
  }},
  params,
  "2027-01",
);
assert.equal(resPgpm.pgpm.situacao, "abaixo");
assert.equal(humanizeSlug("pgpm_status", resPgpm.pgpm.situacao), "Abaixo do preço mínimo");
assert.equal(humanizeSlug("pgpm_status", "acima"), "Acima do preço mínimo");
assert.equal(humanizeSlug("pgpm_status", "igual"), "Igual ao preço mínimo");

// 5) syncConditionalFields para grupo_formal (Compras Públicas) e investimento (PGPM/PGPAF)
function makeMockForm(ctrlValues, blocks) {{
  const ctrls = Object.entries(ctrlValues).map(([name, value]) => ({{
    name,
    type: "select-one",
    value,
    disabled: false,
  }}));
  return {{
    querySelector(sel) {{
      const m = /^\\[name="([^"]+)"\\]$/.exec(sel);
      return m ? ctrls.find((c) => c.name === m[1]) || null : null;
    }},
    querySelectorAll(sel) {{
      if (sel.includes("data-show-when")) return blocks;
      return [];
    }},
  }};
}}

function makeBlock(expr) {{
  const input = {{
    disabled: false,
    getAttribute() {{
      return null;
    }},
  }};
  return {{
    hidden: false,
    ariaHidden: "false",
    input,
    getAttribute(k) {{
      return k === "data-show-when" ? expr : null;
    }},
    setAttribute(k, v) {{
      if (k === "aria-hidden") this.ariaHidden = v;
    }},
    querySelectorAll() {{
      return [input];
    }},
  }};
}}

const blocoCaf = makeBlock("perfil_fornecedor=grupo_informal,grupo_formal");
syncConditionalFields(makeMockForm({{ perfil_fornecedor: "individual" }}, [blocoCaf]));
assert.equal(blocoCaf.hidden, true);
assert.equal(blocoCaf.input.disabled, true);

syncConditionalFields(makeMockForm({{ perfil_fornecedor: "grupo_formal" }}, [blocoCaf]));
assert.equal(blocoCaf.hidden, false);
assert.equal(blocoCaf.input.disabled, false);

const blocoInv = makeBlock("modalidade=investimento");
syncConditionalFields(makeMockForm({{ modalidade: "investimento" }}, [blocoInv]));
assert.equal(blocoInv.hidden, false);
assert.equal(blocoInv.input.disabled, false);
"""
    proc = subprocess.run(
        [node, "--input-type=module", "-e", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"


def test_wbs124_cat3_panels_and_garantia_safra_split_wired() -> None:
    app_src = (ROOT / "web" / "js" / "app.js").read_text(encoding="utf-8")
    assert "function buildPanelGarantiaSafra()" in app_src
    for field in (
        "area_plantada_garantia_safra_ha",
        "renda_familiar_mensal_brl",
        "aposentadoria_rural_mensal_brl",
        "cultura_garantia_safra",
        "perda_municipal_estimada_pct",
    ):
        assert field in app_src, f"Campo {field} ausente na UI de Garantia-Safra"
    assert '"perfil_fornecedor=grupo_informal,grupo_formal"' in app_src
    for slug in (
        "credito-safra",
        "garantia-safra",
        "renegociacao-credito",
        "pgpm-pgpaf",
        "compras-publicas",
    ):
        assert f'slug: "{slug}"' in app_src, f"Painel Cat 3 {slug} não migrado"
