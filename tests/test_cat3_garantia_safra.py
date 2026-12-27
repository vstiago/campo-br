"""Testes de regressão e paridade para WBS 12.4 (Split Garantia-Safra + Cat 3 reativa)."""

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


def test_wbs124_garantia_safra_engine_all_five_ui_inputs() -> None:
    node = _require_node()
    muni = get_municipio(2303501)
    assert muni is not None and muni.sudene
    muni_json = json.dumps(muni.model_dump(mode="json"), ensure_ascii=False)
    script = f"""
import assert from "node:assert/strict";
import fs from "node:fs";
import {{ calcularCreditoSafra }} from "./web/js/credito-safra.js";

const params = JSON.parse(fs.readFileSync("./web/data/params.json", "utf8"));
const cascavelCe = {muni_json};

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
    renda_familiar_mensal_brl: "2200.00",
    aposentadoria_rural_mensal_brl: "0.00",
    cultura_garantia_safra: "Feijão",
    perda_municipal_estimada_pct: "45",
  }},
  cascavelCe,
  params,
  "2027-01",
);
assert.equal(res.garantia_safra.status_elegibilidade, "elegivel");
assert.equal(res.garantia_safra.elegivel, true);
assert.equal(res.garantia_safra.gatilho_acionado, true);
assert.equal(res.garantia_safra.beneficio_valor_brl, "1200.00");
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
    for slug in (
        "credito-safra",
        "garantia-safra",
        "renegociacao-credito",
        "pgpm-pgpaf",
        "compras-publicas",
    ):
        assert f'slug: "{slug}"' in app_src, f"Painel Cat 3 {slug} não migrado"
