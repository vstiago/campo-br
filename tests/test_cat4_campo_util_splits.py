"""Testes Node v22 diretos para split Canivete Agronômico (1 → 4) e Cat 4 reativa (WBS 12.5)."""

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


def test_wbs125_campo_util_four_splits_use_real_engine() -> None:
    node = _require_node()
    script = r"""
import assert from "node:assert/strict";
import fs from "node:fs";
import { calcularCampoUtil } from "./web/js/campo-util.js";
import { conferirRomaneioGraos } from "./web/js/romaneio-graos.js";
import { calcularEnergiaIrrigacao } from "./web/js/energia-irrigacao.js";

const params = JSON.parse(fs.readFileSync("./web/data/params.json", "utf-8"));

// 1) Calagem isolada (IAC e 5ª Aproximação)
const resCalIac = calcularCampoUtil(
  {
    calagem: {
      metodo: "saturacao_bases",
      v1_pct: "35,00",
      v2_pct: "60,00",
      ctc_cmolc_dm3: "8,00",
      prnt_pct: "80,00",
      area_ha: "50,00",
    },
  },
  params,
  "2027-01",
);
assert.equal(resCalIac.calagem.necessidade_t_ha, "2.5000");
assert.equal(resCalIac.calagem.necessidade_total_t, "125.0000");
assert.equal(resCalIac.semeadura, null);

const resCalAl = calcularCampoUtil(
  {
    calagem: {
      metodo: "aluminio_ca_mg",
      al_cmolc_dm3: "1,20",
      ca_mg_cmolc_dm3: "1,00",
      prnt_pct: "80,00",
      area_ha: "10,00",
    },
  },
  params,
  "2027-01",
);
assert.equal(resCalAl.calagem.necessidade_t_ha, "4.2500");

// 2) Semeadura isolada (população/ha e sementes/metro)
const resSemPop = calcularCampoUtil(
  {
    semeadura: {
      populacao_desejada_plantas_ha: "280000",
      espacamento_linhas_m: "0,45",
      germinacao_pct: "90,00",
      pureza_pct: "98,00",
      pms_gramas: "150,00",
      area_ha: "50,00",
    },
  },
  params,
  "2027-01",
);
assert.equal(resSemPop.semeadura.valor_cultural_pct, "88.20");
assert.ok(Number(resSemPop.semeadura.kg_por_ha) > 40);

const resSemMetro = calcularCampoUtil(
  {
    semeadura: {
      sementes_por_metro_linear: "15",
      espacamento_linhas_m: "0,45",
      germinacao_pct: "90,00",
      pureza_pct: "98,00",
      pms_gramas: "150,00",
    },
  },
  params,
  "2027-01",
);
assert.equal(resSemMetro.semeadura.sementes_brutas_m, "15.0000");

// 3) Calibração hidráulica isolada (estritamente físico/hidráulico — Lei 14.785/2023)
const resCalib = calcularCampoUtil(
  {
    calibracao: {
      vazao_bico_l_min: "0,80",
      velocidade_km_h: "6,00",
      espacamento_bicos_m: "0,50",
      volume_tanque_l: "2000",
      area_ha: "50",
    },
  },
  params,
  "2027-01",
);
assert.equal(resCalib.calibracao.volume_calda_l_ha, "160.0000");
assert.equal(resCalib.calibracao.autonomia_ha_tanque, "12.5000");
assert.equal(resCalib.calibracao.tanques_viagens_inteiras, 4);

// 4) Medidas agrárias isoladas (área e massa)
const resMedArea = calcularCampoUtil(
  { conversao: { categoria: "area", unidade_origem: "alqueire_paulista", valor: "10" } },
  params,
  "2027-01",
);
assert.equal(resMedArea.conversao.conversoes.hectare, "24.200000");

const resMedMassa = calcularCampoUtil(
  { conversao: { categoria: "massa", unidade_origem: "saca_60kg", valor: "100" } },
  params,
  "2027-01",
);
assert.equal(resMedMassa.conversao.conversoes.quilograma, "6000.000000");

// 5) Romaneio de grãos & Energia/Irrigação (motores intactos)
const resRom = conferirRomaneioGraos(
  {
    cultura: "soja",
    peso_bruto_kg: "42000,00",
    tara_kg: "12000,00",
    umidade_pct: "18,50",
    impureza_pct: "2,20",
    avariados_pct: "9,00",
    modo_desconto: "cascata",
    ordem_aplicacao: "umidade_impureza_avariados",
    meses_armazenagem: 0,
  },
  params,
  "2027-01",
);
assert.ok(Number(resRom.peso_liquido_kg) > 25000);

const resEnergia = calcularEnergiaIrrigacao(
  {
    potencia_valor: "10",
    unidade_potencia: "cv",
    rendimento_motor_pct: "85,00",
    horas_diarias_totais: "10,00",
    dias_mes: 30,
    atividade: "irrigacao",
    regiao_tarifaria: "demais_regioes",
    grupo_tarifario: "grupo_b",
  },
  params,
  "2027-01",
);
assert.ok(Number(resEnergia.economia_mensal_brl) > 0);
"""
    proc = subprocess.run(
        [node, "--input-type=module", "-e", script],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"


def test_wbs125_cat4_panels_split_and_reactive() -> None:
    app_src = (ROOT / "web" / "js" / "app.js").read_text(encoding="utf-8")
    for fn in (
        "function buildPanelCalagem()",
        "function buildPanelSemeadura()",
        "function buildPanelCalibracaoPulverizador()",
        "function buildPanelMedidasAgrarias()",
        "function buildPanelCampoUtil()",
        "function buildPanelRomaneioGraos()",
        "function buildPanelEnergiaIrrigacao()",
    ):
        assert fn in app_src, f"Função ausente: {fn}"

    for slug in (
        "calagem",
        "semeadura",
        "calibracao-pulverizador",
        "medidas-agrarias",
        "romaneio-graos",
        "energia-irrigacao",
    ):
        assert f'slug: "{slug}"' in app_src, f"Painel {slug} não migrado para wrapReactivePanel"

    # Compatibilidade do Canivete Agronômico e guardrails
    assert "agora em 4 ferramentas dedicadas" in app_src
    assert 'href: "tel:167"' in app_src
    assert "Lei nº 14.785/2023" in app_src
