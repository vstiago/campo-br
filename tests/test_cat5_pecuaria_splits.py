"""Testes Node v22 diretos para split Pecuária (1 → 3) e Cat 5 reativa (WBS 12.6)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from campo_br.catalog.municipios import get_municipio

ROOT = Path(__file__).resolve().parent.parent


def _require_node() -> str:
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js não disponível no ambiente")
    return node


def test_wbs126_pecuaria_three_splits_and_cat5_engines() -> None:
    node = _require_node()
    sorriso = get_municipio(5107925)
    assert sorriso is not None
    sorriso_json = json.dumps(sorriso.model_dump(mode="json"), ensure_ascii=False)

    script = f"""
import assert from "node:assert/strict";
import fs from "node:fs";
import {{ calcularPecuaria }} from "./web/js/pecuaria.js";
import {{ avaliarSeguradoEspecial }} from "./web/js/segurado-especial.js";
import {{ calcularTrabalhoRural }} from "./web/js/trabalho-rural.js";
import {{ syncConditionalFields }} from "./web/js/reactive-shell.js";

const params = JSON.parse(fs.readFileSync("./web/data/params.json", "utf-8"));
const sorrisoMt = {sorriso_json};

// 1) Lotação de Pastagem & ITR isolada (/pecuaria/)
const resLot = calcularPecuaria(
  {{
    code_muni: 5107925,
    area_pastagem_ha: "400,00",
    zona_pecuaria: "zp3",
    touros: 2,
    vacas: 60,
    bois_terminacao: 20,
    novilhos_recria: 0,
    bezerros: 0,
    equinos: 0,
    bubalinos: 0,
    ovinos_caprinos: 20,
    competencia: "2027-01",
  }},
  params,
  sorrisoMt,
  "2027-01",
);
assert.equal(resLot.boi_gordo, null);
assert.equal(resLot.leite, null);
assert.ok(Number(resLot.ua_por_ha) > 0);
assert.equal(resLot.lotacao_itr.area_pastagem_declarada_ha, "400.00");

// 2) Boi Gordo isolado (/boi-gordo/)
const resBoi = calcularPecuaria(
  {{
    area_pastagem_ha: "100.00",
    bois_terminacao: 30,
    boi_gordo: {{
      quantidade_cabecas_venda: 30,
      peso_vivo_medio_kg: "540,00",
      quebra_transporte_pct: "6,00",
      rendimento_carcaca_pct: "52,00",
      preco_arroba_brl: "320,00",
      custo_total_lote_brl: "150000,00",
    }},
    competencia: "2027-01",
  }},
  params,
  null,
  "2027-01",
);
assert.ok(resBoi.boi_gordo !== null);
assert.equal(resBoi.leite, null);
assert.equal(resBoi.boi_gordo.quantidade_cabecas_venda, 30);
assert.ok(Number(resBoi.boi_gordo.arrobas_liquidas_lote) > 500);
assert.ok(Number(resBoi.boi_gordo.margem_lote_brl) > 0);

// 3) Pecuária Leiteira isolada (/pecuaria-leite/)
const resLeite = calcularPecuaria(
  {{
    area_pastagem_ha: "100.00",
    vacas: 20,
    leite: {{
      producao_diaria_litros: "500,00",
      custo_por_litro_brl: "1,80",
      preco_recebido_litro_brl: "2,50",
      custo_fixo_mensal_brl: "4200,00",
    }},
    competencia: "2027-01",
  }},
  params,
  null,
  "2027-01",
);
assert.ok(resLeite.leite !== null);
assert.equal(resLeite.boi_gordo, null);
assert.equal(resLeite.leite.producao_mensal_litros, "15000.00");
assert.equal(resLeite.leite.margem_mensal_brl, "6300.00");
assert.equal(resLeite.leite.ponto_equilibrio_litros_dia, "200.00");

// 4) Segurado Especial e Trabalho Rural (motores intactos)
const resSe = avaliarSeguradoEspecial(
  {{
    codigo_ibge: "5107925",
    area_total_ha: "100",
    pessoas_dia_eventual_ano: 0,
    possui_empregado_permanente: false,
    dias_atividade_urbana_ano: 0,
    possui_cnpj_ou_empresa: false,
    outra_fonte_renda_descaracterizante: false,
    sexo: "F",
    idade_anos: 55,
    anos_atividade_rural: 15,
    possui_caf_ativa: true,
    versao_normativa: "2027-01",
  }},
  sorrisoMt,
  params,
  "2027-01",
);
assert.equal(resSe.enquadrado, true);
assert.equal(resSe.elegivel_aposentadoria_rural, true);

const resTr = calcularTrabalhoRural(
  {{
    tipo_atividade: "lavoura",
    salario_base_mensal: "2200,00",
    horas_noturnas_mes: "40",
    divisor_horas_mes: 220,
    contrato_safra: true,
    meses_safra: 4,
    desconto_moradia_pct: "0,00",
    desconto_alimentacao_pct: "0,00",
    versao_normativa: "2027-01",
  }},
  params,
  "2027-01",
);
assert.equal(resTr.adicional_noturno_pct, "25.00");
assert.ok(resTr.estimativa_safra !== null);
assert.equal(resTr.estimativa_safra.meses_safra, 4);

// 5) Condicional data-show-when-checked="contrato_safra"
const safraInput = {{ disabled: false, getAttribute: () => null }};
const safraBlock = {{
  hidden: false,
  getAttribute: (k) => (k === "data-show-when-checked" ? "contrato_safra" : null),
  setAttribute: () => {{}},
  querySelectorAll: () => [safraInput],
}};
const makeForm = (checked) => ({{
  querySelector: (sel) => (sel === '[name="contrato_safra"]' ? {{ checked }} : null),
  querySelectorAll: () => [safraBlock],
}});
syncConditionalFields(makeForm(false));
assert.equal(safraBlock.hidden, true);
assert.equal(safraInput.disabled, true);
syncConditionalFields(makeForm(true));
assert.equal(safraBlock.hidden, false);
assert.equal(safraInput.disabled, false);
"""
    proc = subprocess.run(
        [node, "--input-type=module", "-e", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"


def test_wbs126_cat5_panels_split_and_jargon_free() -> None:
    app_src = (ROOT / "web" / "js" / "app.js").read_text(encoding="utf-8")
    for fn in (
        "function buildPanelPecuaria()",
        "function buildPanelBoiGordo()",
        "function buildPanelPecuariaLeite()",
        "function buildPanelSeguradoEspecial()",
        "function buildPanelTrabalhoRural()",
    ):
        assert fn in app_src, f"Função ausente: {fn}"

    for slug in (
        "pecuaria",
        "boi-gordo",
        "pecuaria-leite",
        "segurado-especial",
        "trabalho-rural",
    ):
        assert f'slug: "{slug}"' in app_src, f"Painel Cat 5 {slug} não migrado"

    # Linguagem cidadã (sem jargões técnicos em Pecuária) e link clicável 135 INSS
    assert "fallback sem município" not in app_src
    assert "Sobrescreve ZP1-ZP5" not in app_src
    assert 'href: "tel:135"' in app_src
    assert '"data-show-when-checked": "contrato_safra"' in app_src
