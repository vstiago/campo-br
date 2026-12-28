"""Suíte de paridade matemática exata Python (`Decimal`) ↔ Node/JS (`BigInt`).

Cobre todos os motores determinísticos (`terra-itr`, `funrural`, `reforma-rural`,
`credito-safra`, `zarc`, `raio-x`, `irpf-lcdpr`, `calendario-campo`), deep-links
`#s=` e geração offline de QR SVG.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from decimal import Decimal
from pathlib import Path
from typing import Any

from campo_br.catalog.municipios import get_municipio
from campo_br.models.calendario_campo import CalendarioCampoInput
from campo_br.models.campo_util import CampoUtilInput
from campo_br.models.contratos_agrarios import ContratoAgrarioInput
from campo_br.models.credito_safra import CreditoSafraInput
from campo_br.models.delta_t_clima import DeltaTClimaInput, DeltaTHoraInput
from campo_br.models.energia_irrigacao import EnergiaIrrigacaoInput
from campo_br.models.funrural import FunruralInput
from campo_br.models.irpf_lcdpr import IrpfLcdprInput
from campo_br.models.municipio import MunicipioAgro
from campo_br.models.pecuaria import PecuariaInput
from campo_br.models.pf_vs_pj_rural import PfVsPjRuralInput
from campo_br.models.pgpm_pgpaf import PgpmPgpafInput
from campo_br.models.pnae_paa import PnaePaaInput
from campo_br.models.raio_x import RaioXProdutorInput
from campo_br.models.reforma_rural import ReformaRuralInput
from campo_br.models.renegociacao_credito import RenegociacaoCreditoInput
from campo_br.models.romaneio_graos import RomaneioGraosInput
from campo_br.models.segurado_especial import SeguradoEspecialInput
from campo_br.models.terra_itr import TerraItrInput
from campo_br.models.trabalho_rural import TrabalhoRuralInput
from campo_br.models.zarc import ZarcInput
from campo_br.rules.calendario_campo import gerar_calendario_campo
from campo_br.rules.campo_util import calcular_campo_util
from campo_br.rules.contratos_agrarios import analisar_contrato_agrario
from campo_br.rules.credito_safra import calcular_credito_safra
from campo_br.rules.delta_t_clima import calcular_delta_t_clima, classificar_serie_delta_t
from campo_br.rules.energia_irrigacao import calcular_energia_irrigacao
from campo_br.rules.funrural import calcular_funrural
from campo_br.rules.irpf_lcdpr import calcular_irpf_lcdpr
from campo_br.rules.pecuaria import calcular_pecuaria
from campo_br.rules.pf_vs_pj_rural import comparar_pf_vs_pj_rural
from campo_br.rules.pgpm_pgpaf import simular_pgpm_pgpaf
from campo_br.rules.pnae_paa import simular_pnae_paa
from campo_br.rules.raio_x import calcular_raio_x
from campo_br.rules.reforma_rural import calcular_reforma_rural
from campo_br.rules.renegociacao_credito import avaliar_renegociacao_credito
from campo_br.rules.romaneio_graos import conferir_romaneio_graos
from campo_br.rules.segurado_especial import avaliar_segurado_especial
from campo_br.rules.terra_itr import calcular_terra_itr
from campo_br.rules.trabalho_rural import calcular_trabalho_rural
from campo_br.rules.zarc import consultar_zarc, descrever_decendio, obter_guia_solos_ad

ROOT = Path(__file__).resolve().parent.parent
WEB_DATA_DIR = ROOT / "web" / "data"
ZARC_DIR = WEB_DATA_DIR / "zarc"
PARAMS_PAYLOAD: dict[str, Any] = json.loads((WEB_DATA_DIR / "params.json").read_text("utf-8"))


def _muni_to_js(muni: MunicipioAgro) -> dict[str, Any]:
    return muni.model_dump(mode="json")


def _run_node(js_code: str, payload: Any) -> Any:
    node = shutil.which("node")
    assert node is not None, "Node.js (v22+) não encontrado no PATH."
    proc = subprocess.run(
        [node, "--input-type=module", "-e", js_code],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=True,
        cwd=ROOT,
    )
    return json.loads(proc.stdout)


def _norm_dec(val: Decimal | str | None, places: int | None = None) -> str | None:
    if val is None:
        return None
    d = Decimal(str(val))
    if places is not None:
        return f"{d:.{places}f}"
    return format(d.normalize(), "f") if d != 0 else "0"


def _assert_same_dec(py_val: Decimal | str | None, js_val: str | None, label: str) -> None:
    if py_val is None or js_val is None:
        assert py_val is None and js_val is None, f"{label}: py={py_val!r} js={js_val!r}"
        return
    py_d = Decimal(str(py_val))
    js_d = Decimal(str(js_val))
    assert py_d == js_d, f"{label}: divergência py={py_d!r} vs js={js_d!r}"


# ---------------------------------------------------------------------------
# 1. terra-itr
# ---------------------------------------------------------------------------
def test_parity_terra_itr() -> None:
    cases: list[tuple[str, dict[str, Any], str]] = [
        (
            "small_gleba_min_itr_10",
            {
                "code_muni": 5003207,  # Corumbá/MS (mf=110)
                "area_total_ha": "0.005",
                "vtn_total_brl": "100000",
                "possui_outro_imovel": True,
                "exploracao_proprietario_ou_familia": True,
            },
            "2026-12",
        ),
        (
            "small_gleba_imune",
            {
                "code_muni": 5003207,
                "area_total_ha": "50",
                "vtn_total_brl": "500000",
                "possui_outro_imovel": False,
                "exploracao_proprietario_ou_familia": True,
            },
            "2026-12",
        ),
        (
            "app_rl_100_pct",
            {
                "code_muni": 5107925,  # Sorriso/MT
                "area_total_ha": "500",
                "area_app_rl_protegida_ha": "500",
                "vtn_total_brl": "5000000",
                "possui_outro_imovel": True,
            },
            "2026-12",
        ),
        (
            "large_farm_gu_aliquota",
            {
                "code_muni": 5107925,
                "area_total_ha": "2500",
                "area_app_rl_protegida_ha": "875",
                "area_outras_nao_tributaveis_ha": "25",
                "area_utilizada_ha": "1100",
                "vtn_total_brl": "25000000",
                "possui_outro_imovel": True,
            },
            "2027-01",
        ),
        (
            "mf_fallback_noronha",
            {
                "code_muni": 2605459,
                "area_total_ha": "10",
                "vtn_total_brl": "200000",
                "possui_outro_imovel": False,
            },
            "2026-12",
        ),
        (
            "mf_fallback_boa_esperanca_norte",
            {
                "code_muni": 5101837,
                "area_total_ha": "400",
                "area_app_rl_protegida_ha": "140",
                "area_utilizada_ha": "220",
                "vtn_total_brl": "4000000",
            },
            "2026-12",
        ),
    ]

    js_inputs = []
    py_results = []
    for name, raw, ver in cases:
        muni = get_municipio(raw["code_muni"])
        py_res = calcular_terra_itr(TerraItrInput.model_validate(raw), version_or_date=ver)
        py_results.append((name, py_res))
        js_inputs.append({"name": name, "input": raw, "muni": _muni_to_js(muni), "ver": ver})

    js_code = """
    import fs from "node:fs";
    import { calcularTerraItr } from "./web/js/terra-itr.js";

    const { params, cases } = JSON.parse(fs.readFileSync(0, "utf8"));
    const out = cases.map((c) => ({
      name: c.name,
      res: calcularTerraItr(c.input, c.muni, params, c.ver),
    }));
    console.log(JSON.stringify(out));
    """
    js_results = _run_node(js_code, {"params": PARAMS_PAYLOAD, "cases": js_inputs})

    for (name, py_r), js_row in zip(py_results, js_results, strict=True):
        js_r = js_row["res"]
        _assert_same_dec(py_r.modulos_fiscais, js_r["modulos_fiscais"], f"{name}.modulos_fiscais")
        assert py_r.porte_fundiario == js_r["porte_fundiario"], f"{name}.porte"
        assert py_r.mf_source == js_r["mf_source"], f"{name}.mf_source"
        _assert_same_dec(
            py_r.rl_percentual_obrigatorio, js_r["rl_percentual_obrigatorio"], f"{name}.rl_pct"
        )
        _assert_same_dec(
            py_r.rl_area_obrigatoria_ha, js_r["rl_area_obrigatoria_ha"], f"{name}.rl_area"
        )
        assert py_r.rl_art67_elegivel == js_r["rl_art67_elegivel"], f"{name}.art67"
        assert py_r.pequena_gleba_imune == js_r["pequena_gleba_imune"], f"{name}.imune"
        _assert_same_dec(py_r.area_tributavel_ha, js_r["area_tributavel_ha"], f"{name}.area_trib")
        _assert_same_dec(
            py_r.area_aproveitavel_ha, js_r["area_aproveitavel_ha"], f"{name}.area_aprov"
        )
        _assert_same_dec(py_r.vtnt_brl, js_r["vtnt_brl"], f"{name}.vtnt")
        _assert_same_dec(py_r.grau_utilizacao_pct, js_r["grau_utilizacao_pct"], f"{name}.gu")
        _assert_same_dec(py_r.aliquota_itr_pct, js_r["aliquota_itr_pct"], f"{name}.aliquota")
        _assert_same_dec(py_r.itr_bruto_brl, js_r["itr_bruto_brl"], f"{name}.itr_bruto")
        _assert_same_dec(py_r.itr_devido_brl, js_r["itr_devido_brl"], f"{name}.itr_devido")
        assert py_r.itr_minimo_aplicado == js_r["itr_minimo_aplicado"], f"{name}.min_aplicado"
        if name in {"mf_fallback_noronha", "mf_fallback_boa_esperanca_norte"}:
            assert any("fallback" in a.lower() for a in py_r.alertas)
            assert any("fallback" in a.lower() for a in js_r["alertas"])


# ---------------------------------------------------------------------------
# 2. funrural
# ---------------------------------------------------------------------------
def test_parity_funrural() -> None:
    cases: list[tuple[str, dict[str, Any], str]] = [
        (
            "pf_2026_12_default",
            {
                "perfil": "pf_contribuinte_individual",
                "receita_bruta_anual_brl": "1200000.00",
                "folha_salarial_anual_brl": "80000.00",
            },
            "2026-12",
        ),
        *[
            (
                f"pf_2027_01_split_{pct}",
                {
                    "perfil": "pf_contribuinte_individual",
                    "receita_bruta_anual_brl": "1500000.33",
                    "folha_salarial_anual_brl": "100000.00",
                    "percentual_receita_jan_fev_pct": pct,
                },
                "2027-01",
            )
            for pct in ["0", "30", "50", "100", None]
        ],
        (
            "pj_rural_2027_senar",
            {
                "perfil": "pj_rural",
                "receita_bruta_anual_brl": "5000000.00",
                "folha_salarial_anual_brl": "450000.00",
                "percentual_receita_jan_fev_pct": "25",
            },
            "2027-01",
        ),
        (
            "segurado_especial_2027",
            {
                "perfil": "segurado_especial",
                "receita_bruta_anual_brl": "180000.00",
                "folha_salarial_anual_brl": "0",
            },
            "2027-01",
        ),
    ]

    py_results = [
        (name, calcular_funrural(FunruralInput.model_validate(raw), version_or_date=ver))
        for name, raw, ver in cases
    ]
    js_code = """
    import fs from "node:fs";
    import { calcularFunrural } from "./web/js/funrural.js";

    const { params, cases } = JSON.parse(fs.readFileSync(0, "utf8"));
    console.log(JSON.stringify(cases.map((c) => ({
      name: c.name,
      res: calcularFunrural(c.input, params, c.ver),
    }))));
    """
    js_results = _run_node(
        js_code,
        {
            "params": PARAMS_PAYLOAD,
            "cases": [{"name": n, "input": r, "ver": v} for n, r, v in cases],
        },
    )

    for (name, py_r), js_row in zip(py_results, js_results, strict=True):
        js_r = js_row["res"]
        assert py_r.ano_referencia == js_r["ano_referencia"], f"{name}.ano_referencia"
        assert py_r.provisional == js_r["provisional"], f"{name}.provisional"
        assert py_r.aliquota_mar_dez_provisoria == js_r["aliquota_mar_dez_provisoria"]
        _assert_same_dec(py_r.receita_jan_fev_brl, js_r["receita_jan_fev_brl"], f"{name}.r_jf")
        _assert_same_dec(py_r.receita_mar_dez_brl, js_r["receita_mar_dez_brl"], f"{name}.r_md")
        _assert_same_dec(py_r.aliquota_jan_fev_pct, js_r["aliquota_jan_fev_pct"], f"{name}.a_jf")
        _assert_same_dec(py_r.aliquota_mar_dez_pct, js_r["aliquota_mar_dez_pct"], f"{name}.a_md")
        _assert_same_dec(
            py_r.aliquota_efetiva_comercializacao_pct,
            js_r["aliquota_efetiva_comercializacao_pct"],
            f"{name}.a_efet",
        )
        _assert_same_dec(
            py_r.comercializacao_prev_rat_brl,
            js_r["comercializacao_prev_rat_brl"],
            f"{name}.com_prev_rat",
        )
        _assert_same_dec(
            py_r.comercializacao_senar_brl, js_r["comercializacao_senar_brl"], f"{name}.com_senar"
        )
        _assert_same_dec(
            py_r.comercializacao_total_brl, js_r["comercializacao_total_brl"], f"{name}.com_total"
        )
        _assert_same_dec(
            py_r.folha_prev_rat_brl, js_r["folha_prev_rat_brl"], f"{name}.fol_prev_rat"
        )
        _assert_same_dec(
            py_r.folha_senar_sobre_comercializacao_brl,
            js_r["folha_senar_sobre_comercializacao_brl"],
            f"{name}.fol_senar",
        )
        _assert_same_dec(py_r.folha_total_brl, js_r["folha_total_brl"], f"{name}.fol_total")
        _assert_same_dec(
            py_r.ponto_equilibrio_folha_brl, js_r["ponto_equilibrio_folha_brl"], f"{name}.pe_brl"
        )
        _assert_same_dec(
            py_r.ponto_equilibrio_folha_pct_receita,
            js_r["ponto_equilibrio_folha_pct_receita"],
            f"{name}.pe_pct",
        )
        assert py_r.opcao_mais_economica == js_r["opcao_mais_economica"], f"{name}.opcao"
        _assert_same_dec(py_r.economia_anual_brl, js_r["economia_anual_brl"], f"{name}.economia")
        if name == "pj_rural_2027_senar":
            assert py_r.prazo_opcao is not None
            assert str(py_r.prazo_opcao.data_limite) == "2027-02-19"
            assert js_r["prazo_opcao"]["data_limite"] == "2027-02-19"
            # PJ rural mantém SENAR 0,25% sobre a receita mesmo na opção pela folha
            assert py_r.folha_senar_sobre_comercializacao_brl == Decimal("12500.00")


# ---------------------------------------------------------------------------
# 3. reforma-rural
# ---------------------------------------------------------------------------
def test_parity_reforma_rural() -> None:
    cases: list[tuple[str, dict[str, Any], str]] = [
        (
            "abaixo_3_6m_unrounded_rates",
            {
                "tipo_pessoa": "pf",
                "receita_bruta_anual_brl": "1000000.00",
                "credito_presumido_c_pct": "2.455",
                "valor_operacao_credito_presumido_brl": "1000000.00",
                "insumos_tributados_anual_brl": "1000000.00",
                "aliquota_media_insumos_pct": "4.12345",
                "regime_produto": "redutor_60",
                "percentual_vendas_b2b_coop_pct": "80",
            },
            "2027-01",
        ),
        (
            "exato_3_6m_obrigatorio",
            {
                "tipo_pessoa": "pf",
                "receita_bruta_anual_brl": "3600000.00",
                "regime_produto": "cesta_basica_zero",
            },
            "2027-01",
        ),
        (
            "acima_3_6m_padrao",
            {
                "tipo_pessoa": "pj",
                "receita_bruta_anual_brl": "5000000.00",
                "insumos_tributados_anual_brl": "2000000.00",
                "regime_produto": "aliquota_padrao",
                "custo_conformidade_anual_brl": "12000.00",
            },
            "2027-01",
        ),
        (
            "optante_voluntario_redutor60",
            {
                "tipo_pessoa": "pf",
                "receita_bruta_anual_brl": "2000000.00",
                "optar_regime_regular": True,
                "percentual_vendas_b2b_coop_pct": "100",
                "insumos_tributados_anual_brl": "1200000.00",
                "credito_presumido_c_pct": "2.4",
                "custo_conformidade_anual_brl": "8000.00",
                "regime_produto": "redutor_60",
            },
            "2027-01",
        ),
        *(
            (
                f"portaria_17_{codigo}",
                {
                    "tipo_pessoa": "pf",
                    "receita_bruta_anual_brl": "2500000.00",
                    "percentual_vendas_b2b_coop_pct": "80",
                    "insumos_tributados_anual_brl": "500000.00",
                    "credito_presumido_c_pct": rate,
                    "valor_operacao_credito_presumido_brl": "100000.00",
                    "regime_produto": "redutor_60",
                },
                "2027-01",
            )
            for codigo, rate in (
                ("grupo_1", "2.342"),
                ("grupo_2", "2.615"),
                ("grupo_3", "4.400"),
                ("grupo_4", "4.118"),
                ("integrado", "1.595"),
                ("geral", "3.149"),
            )
        ),
        (
            "versao_2026_12_sem_portaria_17",
            {
                "tipo_pessoa": "pf",
                "receita_bruta_anual_brl": "2000000.00",
                "percentual_vendas_b2b_coop_pct": "80",
                "insumos_tributados_anual_brl": "500000.00",
                "regime_produto": "redutor_60",
            },
            "2026-12",
        ),
    ]

    py_results = [
        (name, calcular_reforma_rural(ReformaRuralInput.model_validate(raw), version_or_date=ver))
        for name, raw, ver in cases
    ]
    js_code = """
    import fs from "node:fs";
    import { calcularReformaRural } from "./web/js/reforma-rural.js";

    const { params, cases } = JSON.parse(fs.readFileSync(0, "utf8"));
    console.log(JSON.stringify(cases.map((c) => ({
      name: c.name,
      res: calcularReformaRural(c.input, params, c.ver),
    }))));
    """
    js_results = _run_node(
        js_code,
        {
            "params": PARAMS_PAYLOAD,
            "cases": [{"name": n, "input": r, "ver": v} for n, r, v in cases],
        },
    )

    for (name, py_r), js_row in zip(py_results, js_results, strict=True):
        js_r = js_row["res"]
        py_p17 = [c for c in py_r.citacoes if "17/2026" in c.norma]
        js_p17 = [c for c in js_r["citacoes"] if "17/2026" in c["norma"]]
        if py_r.versao_parametros == "2027-01":
            assert len(py_p17) == len(js_p17) == 1, f"{name}.portaria_17_citation"
            assert py_p17[0].provisional is False, f"{name}.py_p17_provisional"
            assert js_p17[0]["provisional"] is False, f"{name}.js_p17_provisional"
        else:
            assert py_p17 == [] and js_p17 == [], f"{name}.unexpected_portaria_17"
        if py_r.enquadramento == "nao_contribuinte":
            assert py_r.checklist_mensal[3].acao == js_r["checklist_mensal"][3]["acao"], (
                f"{name}.checklist_step4_parity"
            )
        assert py_r.provisional == js_r["provisional"], f"{name}.provisional"
        assert py_r.enquadramento == js_r["enquadramento"], f"{name}.enquadramento"
        assert py_r.recomendacao_regime == js_r["recomendacao_regime"], f"{name}.recomendacao"
        assert py_r.dispensa_cnpj_aplicavel == js_r["dispensa_cnpj_aplicavel"]
        assert py_r.exige_cnpj_tecnico == js_r["exige_cnpj_tecnico"]
        assert js_r["credito_presumido_c_pct"] == _norm_dec(py_r.credito_presumido_c_pct)
        assert js_r["aliquota_media_insumos_pct"] == _norm_dec(py_r.aliquota_media_insumos_pct)
        _assert_same_dec(
            py_r.credito_presumido_operacao_brl,
            js_r["credito_presumido_operacao_brl"],
            f"{name}.cp_op",
        )
        _assert_same_dec(
            py_r.credito_presumido_b2b_anual_brl,
            js_r["credito_presumido_b2b_anual_brl"],
            f"{name}.cp_b2b",
        )
        _assert_same_dec(
            py_r.credito_insumos_estimado_brl,
            js_r["credito_insumos_estimado_brl"],
            f"{name}.cred_insumos",
        )
        _assert_same_dec(py_r.debito_saida_total_brl, js_r["debito_saida_total_brl"], f"{name}.deb")
        _assert_same_dec(
            py_r.imposto_liquido_a_recolher_regular_brl,
            js_r["imposto_liquido_a_recolher_regular_brl"],
            f"{name}.imp_liq",
        )
        _assert_same_dec(
            py_r.credito_acumulado_regular_brl,
            js_r["credito_acumulado_regular_brl"],
            f"{name}.cred_acum",
        )
        _assert_same_dec(
            py_r.impacto_liquido_opcao_brl,
            js_r["impacto_liquido_opcao_brl"],
            f"{name}.impacto_liq",
        )
        if name == "abaixo_3_6m_unrounded_rates":
            assert js_r["credito_presumido_c_pct"] == "2.455"
            assert js_r["credito_presumido_operacao_brl"] == "23961.74"
            assert js_r["aliquota_media_insumos_pct"] == "4.12345"
            assert js_r["credito_insumos_estimado_brl"] == "41234.50"


# ---------------------------------------------------------------------------
# 4. credito-safra
# ---------------------------------------------------------------------------
def test_parity_credito_safra() -> None:
    cases: list[tuple[str, dict[str, Any], str]] = [
        (
            "pronaf_limite_4mf_manaus_excedido",
            {
                "code_muni": 1302603,  # Manaus/AM (mf=10)
                "area_total_ha": "40.0004",
                "renda_bruta_anual_brl": "250000",
                "pct_renda_agropecuaria": "90",
                "possui_caf_ativo": True,
                "valor_financiado_brl": "100000",
                "prazo_total_meses": 12,
                "carencia_meses": 2,
                "sistema_amortizacao": "sac",
                "juros_na_carencia": "pagar",
                "area_plantada_garantia_safra_ha": "2.0",
                "proagro_regime_hidrico": "sequeiro",
                "renda_familiar_mensal_brl": "1500",
                "aposentadoria_rural_mensal_brl": "0",
            },
            "2026-12",
        ),
        (
            "pronaf_grupo_b_piso_zero_price_capitalizar",
            {
                "code_muni": 2200053,  # Acauã/PI (SUDENE/Semiárido)
                "area_total_ha": "20",
                "renda_bruta_anual_brl": "40000",
                "pct_renda_agropecuaria": "90",
                "possui_caf_ativo": True,
                "possui_car_validado": True,
                "adota_praticas_sustentaveis": True,
                "valor_financiado_brl": "15000",
                "prazo_total_meses": 12,
                "carencia_meses": 3,
                "sistema_amortizacao": "price",
                "juros_na_carencia": "capitalizar",
                "proagro_valor_custeio_brl": "15000",
                "proagro_aliquota_pct": "3.0",
                "area_plantada_garantia_safra_ha": "3.0",
                "proagro_regime_hidrico": "sequeiro",
                "renda_familiar_mensal_brl": "3800",
                "aposentadoria_rural_mensal_brl": "1600",
                "perda_municipal_estimada_pct": "40",
            },
            "2027-01",
        ),
        (
            "gs_inelegivel_sem_caf",
            {
                "code_muni": 2200053,
                "area_total_ha": "10",
                "renda_bruta_anual_brl": "30000",
                "pct_renda_agropecuaria": "90",
                "possui_caf_ativo": False,
                "area_plantada_garantia_safra_ha": "2.0",
                "valor_financiado_brl": "20000",
                "prazo_total_meses": 6,
                "carencia_meses": 0,
                "sistema_amortizacao": "sac",
                "juros_na_carencia": "capitalizar",
            },
            "2026-12",
        ),
        (
            "pronamp_price_sem_carencia_proagro",
            {
                "code_muni": 5107925,
                "area_total_ha": "500",
                "renda_bruta_anual_brl": "2000000",
                "pct_renda_agropecuaria": "85",
                "possui_caf_ativo": False,
                "possui_car_validado": True,
                "valor_financiado_brl": "500000",
                "prazo_total_meses": 10,
                "carencia_meses": 0,
                "sistema_amortizacao": "price",
                "juros_na_carencia": "pagar",
                "proagro_valor_custeio_brl": "500000",
            },
            "2026-12",
        ),
        (
            "empresarial_sac_capitalizar_carencia",
            {
                "code_muni": 5107925,
                "area_total_ha": "1500",
                "renda_bruta_anual_brl": "8000000",
                "pct_renda_agropecuaria": "95",
                "possui_caf_ativo": False,
                "valor_financiado_brl": "1200000",
                "prazo_total_meses": 8,
                "carencia_meses": 2,
                "sistema_amortizacao": "sac",
                "juros_na_carencia": "capitalizar",
            },
            "2026-12",
        ),
    ]

    py_results = []
    js_inputs = []
    for name, raw, ver in cases:
        muni = get_municipio(raw["code_muni"])
        py_res = calcular_credito_safra(CreditoSafraInput.model_validate(raw), version_or_date=ver)
        py_results.append((name, py_res))
        js_inputs.append({"name": name, "input": raw, "muni": _muni_to_js(muni), "ver": ver})

    js_code = """
    import fs from "node:fs";
    import { calcularCreditoSafra } from "./web/js/credito-safra.js";

    const { params, cases } = JSON.parse(fs.readFileSync(0, "utf8"));
    console.log(JSON.stringify(cases.map((c) => ({
      name: c.name,
      res: calcularCreditoSafra(c.input, c.muni, params, c.ver),
    }))));
    """
    js_results = _run_node(js_code, {"params": PARAMS_PAYLOAD, "cases": js_inputs})

    for (name, py_r), js_row in zip(py_results, js_results, strict=True):
        js_r = js_row["res"]
        assert py_r.enquadramento_plano_safra == js_r["enquadramento_plano_safra"], f"{name}.enq"
        assert py_r.elegivel_pronaf_grupo_b == js_r["elegivel_pronaf_grupo_b"], f"{name}.grupo_b"
        _assert_same_dec(py_r.modulos_fiscais, js_r["modulos_fiscais"], f"{name}.mf")
        assert py_r.simulacao.linha_codigo == js_r["simulacao"]["linha_codigo"]
        _assert_same_dec(
            py_r.simulacao.taxa_efetiva_anual_pct,
            js_r["simulacao"]["taxa_efetiva_anual_pct"],
            f"{name}.taxa_anual",
        )
        _assert_same_dec(
            py_r.simulacao.desconto_total_aplicado_pp,
            js_r["simulacao"]["desconto_total_aplicado_pp"],
            f"{name}.desc_pp",
        )
        _assert_same_dec(
            py_r.simulacao.total_juros_brl, js_r["simulacao"]["total_juros_brl"], f"{name}.juros"
        )
        _assert_same_dec(
            py_r.simulacao.total_pago_brl, js_r["simulacao"]["total_pago_brl"], f"{name}.total_pago"
        )
        # Paridade exata parcela por parcela (SAC e Price, pagar e capitalizar, com/sem carência)
        py_cron = py_r.simulacao.parcelas
        js_cron = js_r["simulacao"]["parcelas"]
        assert len(py_cron) == len(js_cron), f"{name}.cron_len"
        for py_p, js_p in zip(py_cron, js_cron, strict=True):
            assert py_p.mes == js_p["mes"]
            _assert_same_dec(py_p.prestacao_brl, js_p["prestacao_brl"], f"{name}.m{py_p.mes}.prest")
            _assert_same_dec(py_p.juros_mes_brl, js_p["juros_mes_brl"], f"{name}.m{py_p.mes}.juros")
            _assert_same_dec(
                py_p.amortizacao_brl, js_p["amortizacao_brl"], f"{name}.m{py_p.mes}.amort"
            )
            _assert_same_dec(
                py_p.saldo_devedor_final_brl,
                js_p["saldo_devedor_final_brl"],
                f"{name}.m{py_p.mes}.saldo",
            )
        # PROAGRO
        _assert_same_dec(
            py_r.proagro.adicional_estimado_min_brl,
            js_r["proagro"]["adicional_estimado_min_brl"],
            f"{name}.proagro_min",
        )
        _assert_same_dec(
            py_r.proagro.adicional_estimado_max_brl,
            js_r["proagro"]["adicional_estimado_max_brl"],
            f"{name}.proagro_max",
        )
        _assert_same_dec(
            py_r.proagro.adicional_estimado_brl,
            js_r["proagro"]["adicional_estimado_brl"],
            f"{name}.proagro_adic",
        )
        # Garantia-Safra
        assert (
            py_r.garantia_safra.status_elegibilidade
            == js_r["garantia_safra"]["status_elegibilidade"]
        ), f"{name}.gs_status"
        assert py_r.garantia_safra.elegivel == js_r["garantia_safra"]["elegivel"], (
            f"{name}.gs_elegivel"
        )
        _assert_same_dec(
            py_r.garantia_safra.gatilho_perda_pct,
            js_r["garantia_safra"]["gatilho_perda_pct"],
            f"{name}.gs_gatilho",
        )
        _assert_same_dec(
            py_r.garantia_safra.beneficio_valor_brl,
            js_r["garantia_safra"]["beneficio_valor_brl"],
            f"{name}.gs_beneficio",
        )
        assert py_r.garantia_safra.provisional == js_r["garantia_safra"]["provisional"]
        if name == "pronaf_limite_4mf_manaus_excedido":
            # Manaus/AM é elegível via estados_fora_sudene, mas >4 MF torna inelegível
            assert py_r.garantia_safra.uf_elegivel is True
            assert js_r["garantia_safra"]["uf_elegivel"] is True
            assert py_r.garantia_safra.area_imovel_elegivel is False
            assert js_r["garantia_safra"]["area_imovel_elegivel"] is False
        if name == "pronaf_grupo_b_piso_zero_price_capitalizar":
            assert py_r.garantia_safra.renda_elegivel is True
            assert py_r.garantia_safra.gatilho_acionado is True
            assert py_r.garantia_safra.provisional is False
            assert js_r["garantia_safra"]["provisional"] is False
            assert py_r.simulacao.taxa_piso_zero_aplicado is True
        if name == "gs_inelegivel_sem_caf":
            assert py_r.garantia_safra.elegivel is False
            assert js_r["garantia_safra"]["elegivel"] is False


# ---------------------------------------------------------------------------
# 5. zarc (real shard decoding via DecompressionStream("gzip") + SHA-256)
# ---------------------------------------------------------------------------
def test_parity_zarc_real_shards_and_guides() -> None:
    muni_mt = get_municipio(5107925)  # Sorriso/MT
    muni_ac = get_municipio(1200401)  # Rio Branco/AC

    py_mt = consultar_zarc(
        ZarcInput(code_muni=5107925, cultura="Soja", solo="AD3"),
        local_dir=ZARC_DIR,
        offline=True,
    )
    py_ac = consultar_zarc(
        ZarcInput(code_muni=1200401, cultura="Milho"),
        local_dir=ZARC_DIR,
        offline=True,
    )
    manifest = json.loads((ZARC_DIR / "zarc-manifest.json").read_text("utf-8"))

    js_code = """
    import fs from "node:fs";
    import { verifyAndGunzipJson } from "./web/js/catalogs.js";
    import {
      GUIA_SOLOS_AD,
      consultarZarcOffline,
      descreverDecendio,
    } from "./web/js/zarc.js";

    const data = JSON.parse(fs.readFileSync(0, "utf8"));
    const loadShard = async (uf) => {
      const entry = data.manifest.ufs[uf];
      const bytes = fs.readFileSync(data.zarcDir + "/" + entry.filename);
      const buf = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);
      return verifyAndGunzipJson(buf, {
        expectedSha256: entry.sha256,
        expectedSizeBytes: entry.size_bytes,
        label: entry.filename,
      });
    };
    const shardMT = await loadShard("MT");
    const shardAC = await loadShard("AC");
    const resMT = consultarZarcOffline(data.muniMT, shardMT, { cultura: "Soja", solo: "AD3" });
    const resAC = consultarZarcOffline(data.muniAC, shardAC, { cultura: "Milho" });
    console.log(JSON.stringify({
      resMT,
      resAC,
      dec6: descreverDecendio(6),
      guiaCount: GUIA_SOLOS_AD.length,
    }));
    """
    js_out = _run_node(
        js_code,
        {
            "manifest": manifest,
            "zarcDir": str(ZARC_DIR),
            "muniMT": _muni_to_js(muni_mt),
            "muniAC": _muni_to_js(muni_ac),
        },
    )

    assert js_out["dec6"] == descrever_decendio(6)
    assert "21-28/29 fev" in js_out["dec6"]
    assert js_out["guiaCount"] == len(obter_guia_solos_ad()) == 6

    for label, py_r, js_r in [
        ("MT_Soja_AD3", py_mt, js_out["resMT"]),
        ("AC_Milho", py_ac, js_out["resAC"]),
    ]:
        assert py_r.status == js_r["status"], f"{label}.status"
        assert py_r.contem_safra_fallback == js_r["contem_safra_fallback"]
        assert len(py_r.janelas) == len(js_r["janelas"]), f"{label}.len"
        if py_r.janelas:
            py_sigs = sorted(
                (j.cultura, j.safra, j.ciclo, j.solo_code, j.decendios_raw) for j in py_r.janelas
            )
            js_sigs = sorted(
                (j["cultura"], j["safra"], j["ciclo"], j["solo_code"], j["decendios_raw"])
                for j in js_r["janelas"]
            )
            assert py_sigs == js_sigs, f"{label}.janelas mismatch"


# ---------------------------------------------------------------------------
# 6. raio-x (4 archetypes + default year + alerts + #s= deep-link + QR SVG)
# ---------------------------------------------------------------------------
def test_parity_raio_x_archetypes_and_offline_qr() -> None:
    archetypes: list[tuple[str, dict[str, Any], str]] = [
        (
            "semiarido_familiar",
            {
                "code_muni": 2200053,  # Acauã/PI
                "area_total_ha": "25",
                "receita_bruta_anual_brl": "45000",
                "perfil_produtor": "pf_familiar_caf",
                "cultura_principal": "Milho",
            },
            "2026-12",
        ),
        (
            "sul_medio_pf",
            {
                "code_muni": 4314902,  # Porto Alegre/RS
                "area_total_ha": "80",
                "receita_bruta_anual_brl": "900000",
                "folha_salarial_anual_brl": "60000",
                "perfil_produtor": "pf_produtor",
            },
            "2027-01",
        ),
        (
            "centro_oeste_grande_pf",
            {
                "code_muni": 5107925,  # Sorriso/MT (excesso hídrico = 11)
                "area_total_ha": "2000",
                "receita_bruta_anual_brl": "12000000",
                "folha_salarial_anual_brl": "400000",
                "perfil_produtor": "pf_produtor",
                "cultura_principal": "Soja",
            },
            "2027-01",
        ),
        (
            "pj_rural_2027",
            {
                "code_muni": 5107925,
                "area_total_ha": "1200",
                "receita_bruta_anual_brl": "4500000",
                "folha_salarial_anual_brl": "500000",
                "perfil_produtor": "pj_rural",
            },
            "2027-01",
        ),
        (
            "reforma_proximidade_80_pct_2027",
            {
                "code_muni": 4314902,  # Porto Alegre/RS
                "area_total_ha": "200",
                "receita_bruta_anual_brl": "3000000",
                "folha_salarial_anual_brl": "120000",
                "perfil_produtor": "pf_produtor",
            },
            "2027-01",
        ),
    ]

    py_results = []
    js_inputs = []
    for name, raw, ver in archetypes:
        muni = get_municipio(raw["code_muni"])
        py_res = calcular_raio_x(
            RaioXProdutorInput.model_validate(raw),
            version_or_date=ver,
            zarc_local_dir=ZARC_DIR,
        )
        py_results.append((name, py_res))
        js_inputs.append({"name": name, "input": raw, "muni": _muni_to_js(muni), "ver": ver})

    js_code = """
    import fs from "node:fs";
    import { calcularRaioX, parseSafeDeeplinkHash } from "./web/js/raio-x.js";
    import { createQrSvgElement } from "./web/vendor/ecobr/qrcode.js";

    const { params, cases } = JSON.parse(fs.readFileSync(0, "utf8"));
    const results = cases.map((c) => {
      const r = calcularRaioX(c.input, c.muni, params, null, { versionOrDate: c.ver });
      return { name: c.name, res: r, parsedHash: parseSafeDeeplinkHash(r.share_hash) };
    });

    // Offline QR Code SVG smoke test com mock minimalista de Document
    const makeEl = (tag) => {
      const attrs = {};
      const children = [];
      return {
        tagName: tag,
        attrs,
        children,
        setAttribute(k, v) { attrs[k] = String(v); },
        getAttribute(k) { return attrs[k]; },
        appendChild(ch) { children.push(ch); return ch; },
      };
    };
    const mockDoc = { createElementNS: (_ns, tag) => makeEl(tag) };
    const sampleUrl = "https://vstiago.github.io/campo-br/" + results[0].res.share_hash;
    const svg = createQrSvgElement(mockDoc, sampleUrl, { size: 120, label: "QR teste" });
    console.log(JSON.stringify({
      results,
      qr: {
        tagName: svg.tagName,
        width: svg.attrs.width,
        viewBox: svg.attrs.viewBox,
        childrenCount: svg.children.length,
        pathLen: (svg.children[1]?.attrs?.d || "").length,
      },
    }));
    """
    js_out = _run_node(js_code, {"params": PARAMS_PAYLOAD, "cases": js_inputs})

    for (name, py_r), js_row in zip(py_results, js_out["results"], strict=True):
        js_r = js_row["res"]
        assert py_r.trilha_recomendada == js_r["trilha_recomendada"], f"{name}.trilha"
        assert py_r.funrural.ano_referencia == js_r["funrural"]["ano_referencia"]
        assert py_r.reforma_rural.enquadramento == js_r["reforma_rural"]["enquadramento"]
        assert (
            py_r.credito_safra.enquadramento_plano_safra
            == js_r["credito_safra"]["enquadramento_plano_safra"]
        )
        _assert_same_dec(
            py_r.terra_itr.modulos_fiscais, js_r["terra_itr"]["modulos_fiscais"], f"{name}.mf"
        )
        _assert_same_dec(
            py_r.funrural.comercializacao_total_brl,
            js_r["funrural"]["comercializacao_total_brl"],
            f"{name}.funrural_com",
        )
        assert js_row["parsedHash"] is not None
        assert js_row["parsedHash"]["m"] == str(py_r.code_muni)
        assert js_row["parsedHash"]["t"] == py_r.trilha_recomendada

        # Verifica paridade de (severidade, titulo, provisional, data_limite)
        py_alerts = {
            (
                a.severidade,
                a.titulo,
                a.provisional,
                str(a.data_limite) if a.data_limite is not None else None,
            )
            for a in py_r.alertas_priorizados
            if a.modulo != "zarc" or a.titulo.startswith("Histórico S2iD/DOU:")
        }
        js_alerts = {
            (a["severidade"], a["titulo"], a["provisional"], a["data_limite"])
            for a in js_r["alertas"]
            if a["modulo"] != "zarc" or a["titulo"].startswith("Histórico S2iD/DOU:")
        }
        assert py_alerts == js_alerts, (
            f"{name}.alertas divergência:\nPY={py_alerts}\nJS={js_alerts}"
        )

        if name == "semiarido_familiar":
            assert py_r.funrural.ano_referencia == 2026
            assert js_r["funrural"]["ano_referencia"] == 2026
        if name == "centro_oeste_grande_pf":
            assert any("excesso hídrico" in a["titulo"].lower() for a in js_r["alertas"])
        if name == "reforma_proximidade_80_pct_2027":
            expected_prox = (
                "medio",
                "Receita próxima ao corte de contribuinte IBS/CBS",
                False,
                None,
            )
            assert expected_prox in py_alerts
            assert expected_prox in js_alerts

    # Offline QR SVG assertion
    assert js_out["qr"]["tagName"] == "svg"
    assert js_out["qr"]["width"] == "120"
    assert js_out["qr"]["childrenCount"] == 2
    assert js_out["qr"]["pathLen"] > 100


def test_parity_raio_x_v2_legacy_and_full() -> None:
    from campo_br.catalog.municipios import search_municipios
    from campo_br.params import load_pgpm_pgpaf_params

    catalog = load_pgpm_pgpaf_params()
    pg_sample = next(
        e for e in catalog.pgpaf if e.bonus_pct > Decimal("0") and e.produto != "Cesta de produtos"
    )
    pg_muni = search_municipios("", uf=pg_sample.uf, limit=1)[0]

    cases: list[tuple[str, dict[str, Any], str]] = [
        (
            "legacy_v01_minimal",
            {
                "code_muni": 3550308,  # São Paulo/SP
                "area_total_ha": "10",
                "receita_bruta_anual_brl": "80000",
                "perfil_produtor": "pf_familiar_caf",
            },
            "2026-12",
        ),
        (
            "full_v2_all_modules",
            {
                "code_muni": pg_muni.code_muni,
                "area_total_ha": "200",
                "receita_bruta_anual_brl": "150000",
                "perfil_produtor": "pf_familiar_caf",
                "cultura_principal": pg_sample.produto,
                "folha_salarial_anual_brl": "0",
                "tem_contrato_parceria": True,
                "cota_parte_parceria_pct": "35",
                "modalidade_parceria": "terra_nua",
                "incluir_pf_vs_pj": True,
                "despesas_dedutiveis_anual_brl": "90000",
                "saldo_devedor_rural_brl": "80000",
                "taxa_contratual_anual_pct": "8.00",
                "area_pastagem_ha": "100",
                "vacas_adultas": 10,
                "bois_terminacao": 5,
                "potencia_irrigacao_cv": "30",
                "horas_irrigacao_dia": "10",
            },
            "2027-01",
        ),
    ]

    py_rows = []
    js_cases = []
    for name, raw, ver in cases:
        muni = get_municipio(raw["code_muni"])
        py_res = calcular_raio_x(
            RaioXProdutorInput.model_validate(raw),
            version_or_date=ver,
            zarc_local_dir=ZARC_DIR,
        )
        py_rows.append((name, py_res))
        js_cases.append({"name": name, "input": raw, "muni": _muni_to_js(muni), "ver": ver})

    js_code = """
    import fs from "node:fs";
    import { calcularRaioX, parseSafeDeeplinkHash } from "./web/js/raio-x.js";

    const { params, cases } = JSON.parse(fs.readFileSync(0, "utf8"));
    const legacyHash = parseSafeDeeplinkHash(
      "#s=m=3550308&a=10&r=80000.00&pr=100&pf=segurado_especial" +
        "&tp=pf&cfv=1&crv=0&yr=2026&v=2026-12&t=familiar",
    );
    const results = cases.map((c) => {
      const r = calcularRaioX(c.input, c.muni, params, null, { versionOrDate: c.ver });
      return { name: c.name, res: r, parsedHash: parseSafeDeeplinkHash(r.share_hash) };
    });
    console.log(JSON.stringify({ legacyHash, results }));
    """
    js_out = _run_node(js_code, {"params": PARAMS_PAYLOAD, "cases": js_cases})

    assert js_out["legacyHash"]["m"] == "3550308"
    assert js_out["legacyHash"]["t"] == "familiar"

    for (name, py_r), js_row in zip(py_rows, js_out["results"], strict=True):
        js_r = js_row["res"]
        py_v2 = {
            (
                op.modulo,
                op.severidade,
                op.titulo,
                str(op.data_limite) if op.data_limite is not None else None,
                op.provisional,
                op.regime_sugerido,
            )
            for op in py_r.modulos_complementares_v2
        }
        js_v2 = {
            (
                op["modulo"],
                op["severidade"],
                op["titulo"],
                op["data_limite"],
                op["provisional"],
                op["regime_sugerido"],
            )
            for op in js_r["modulos_complementares_v2"]
        }
        assert py_v2 == js_v2, f"{name}.v2 divergência:\nPY={py_v2}\nJS={js_v2}"

        py_by_mod = {op.modulo: op for op in py_r.modulos_complementares_v2}
        js_by_mod = {op["modulo"]: op for op in js_r["modulos_complementares_v2"]}
        for mod, py_op in py_by_mod.items():
            if py_op.economia_estimada_brl is not None:
                _assert_same_dec(
                    py_op.economia_estimada_brl,
                    js_by_mod[mod]["economia_estimada_brl"],
                    f"{name}.{mod}.economia",
                )
        if name == "full_v2_all_modules":
            assert {
                "contratos-agrarios",
                "pf-vs-pj-rural",
                "renegociacao-credito",
                "pecuaria",
                "pgpm-pgpaf",
                "energia-irrigacao",
            } == set(py_by_mod)
            assert py_by_mod["contratos-agrarios"].provisional is True
            assert py_by_mod["pf-vs-pj-rural"].provisional is True
            assert py_by_mod["pecuaria"].provisional is True

    pii_script = r"""
import assert from "node:assert/strict";
import fs from "node:fs";
import { calcularRaioX } from "./web/js/raio-x.js";
const params = JSON.parse(fs.readFileSync("./web/data/params.json", "utf8"));
const muni = {
  code_muni: 5107925, name: "Sorriso", uf: "MT", mf_ha: 80, bioma: "cerrado",
  amazonia_legal: true, is_semiarido: false, centroid_lat: -12.6681, centroid_lon: -55.7229,
  s2id_seca_count: 0, s2id_chuva_count: 0,
};
const base = { code_muni: 5107925, area_total_ha: "100", receita_bruta_anual_brl: "500000.00" };
for (const extra of [
  { cota_parte_proprietario_pct: "20" },
  { receituario_agronomico: "x" },
  { cpf: "12345678901" },
]) {
  assert.throws(() => calcularRaioX({ ...base, ...extra }, muni, params, null));
}
// Não deve dar falso positivo em RBA numérica com >= 11 dígitos inteiros
const bigRba = calcularRaioX(
  { ...base, receita_bruta_anual_brl: "10000000000.00", params_version: "2027-01" },
  muni, params, null, { versionOrDate: "2027-01" },
);
assert.ok(
  bigRba.modulos_complementares_v2.some(
    (op) => op.modulo === "pf-vs-pj-rural" && op.provisional === true,
  ),
);
"""
    import shutil
    import subprocess
    from pathlib import Path

    node = shutil.which("node")
    assert node is not None
    proc = subprocess.run(
        [node, "--input-type=module", "-e", pii_script],
        cwd=Path(__file__).resolve().parent.parent,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"


# ---------------------------------------------------------------------------
# 7. irpf-lcdpr
# ---------------------------------------------------------------------------
def test_parity_irpf_lcdpr() -> None:
    cases: list[tuple[str, dict[str, Any]]] = [
        (
            "zerado",
            {
                "receita_bruta_anual": "0.00",
                "despesas_custeio_investimento": "0.00",
                "versao_normativa": "2027-01",
            },
        ),
        (
            "real_menor_arbitrado",
            {
                "receita_bruta_anual": "500000.00",
                "despesas_custeio_investimento": "450000.00",
                "versao_normativa": "2027-01",
            },
        ),
        (
            "arbitrado_menor_real_com_prejuizo",
            {
                "receita_bruta_anual": "400000.00",
                "despesas_custeio_investimento": "100000.00",
                "prejuizo_acumulado_anterior": "50000.00",
                "versao_normativa": "2027-01",
            },
        ),
        (
            "prejuizo_sem_trava_30_pct",
            {
                "receita_bruta_anual": "400000.00",
                "despesas_custeio_investimento": "200000.00",
                "prejuizo_acumulado_anterior": "150000.00",
                "versao_normativa": "2026-12",
            },
        ),
        (
            "parceria_sub_centavo",
            {
                "receita_bruta_anual": "10.00",
                "despesas_custeio_investimento": "5.00",
                "exploracao_em_parceria_ou_condominio": True,
                "percentual_participacao_pct": "33.33",
                "versao_normativa": "2027-01",
            },
        ),
        (
            "lcdpr_exato_4800000",
            {
                "receita_bruta_anual": "4800000.00",
                "despesas_custeio_investimento": "1000000.00",
                "versao_normativa": "2027-01",
            },
        ),
        (
            "lcdpr_acima_4800000_01",
            {
                "receita_bruta_anual": "4800000.01",
                "despesas_custeio_investimento": "1000000.00",
                "versao_normativa": "2027-01",
            },
        ),
        *[
            (
                f"lei_15270_{val}",
                {
                    "receita_bruta_anual": val,
                    "despesas_custeio_investimento": "0.00",
                    "versao_normativa": "2026-12",
                },
            )
            for val in ("60000.00", "70000.00", "88200.00", "88200.01")
        ],
        (
            "outras_rendas_combinado",
            {
                "receita_bruta_anual": "100000.00",
                "despesas_custeio_investimento": "80000.00",
                "outras_rendas_tributaveis_anuais": "80000.00",
                "versao_normativa": "2027-01",
            },
        ),
    ]

    py_results = [
        (name, calcular_irpf_lcdpr(IrpfLcdprInput.model_validate(raw))) for name, raw in cases
    ]
    js_code = """
    import fs from "node:fs";
    import { calcularIrpfLcdpr } from "./web/js/irpf-lcdpr.js";

    const { params, cases } = JSON.parse(fs.readFileSync(0, "utf8"));
    const out = cases.map((c) => ({
      name: c.name,
      res: calcularIrpfLcdpr(c.input, params, c.input.versao_normativa),
    }));
    console.log(JSON.stringify(out));
    """
    js_results = _run_node(
        js_code,
        {"params": PARAMS_PAYLOAD, "cases": [{"name": n, "input": r} for n, r in cases]},
    )

    for (name, py_r), js_row in zip(py_results, js_results, strict=True):
        js_r = js_row["res"]
        _assert_same_dec(py_r.receita_produtor_brl, js_r["receita_produtor_brl"], f"{name}.rec")
        _assert_same_dec(py_r.despesas_produtor_brl, js_r["despesas_produtor_brl"], f"{name}.desp")
        _assert_same_dec(
            py_r.resultado_bruto_real_brl, js_r["resultado_bruto_real_brl"], f"{name}.res_bruto"
        )
        _assert_same_dec(
            py_r.prejuizo_exercicio_real_brl,
            js_r["prejuizo_exercicio_real_brl"],
            f"{name}.prej_ex",
        )
        _assert_same_dec(
            py_r.prejuizo_compensado_real_brl,
            js_r["prejuizo_compensado_real_brl"],
            f"{name}.prej_comp",
        )
        _assert_same_dec(
            py_r.novo_prejuizo_acumulado_real_brl,
            js_r["novo_prejuizo_acumulado_real_brl"],
            f"{name}.novo_prej",
        )
        _assert_same_dec(
            py_r.base_tributavel_real_brl, js_r["base_tributavel_real_brl"], f"{name}.base_real"
        )
        _assert_same_dec(
            py_r.base_tributavel_arbitrada_brl,
            js_r["base_tributavel_arbitrada_brl"],
            f"{name}.base_arb",
        )
        _assert_same_dec(
            py_r.irpf_real.imposto_tabela_brl,
            js_r["irpf_real"]["imposto_tabela_brl"],
            f"{name}.irpf_real.tab",
        )
        _assert_same_dec(
            py_r.irpf_real.reducao_lei_15270_brl,
            js_r["irpf_real"]["reducao_lei_15270_brl"],
            f"{name}.irpf_real.red",
        )
        _assert_same_dec(
            py_r.irpf_real.imposto_devido_brl,
            js_r["irpf_real"]["imposto_devido_brl"],
            f"{name}.irpf_real.dev",
        )
        _assert_same_dec(
            py_r.irpf_arbitrado.imposto_devido_brl,
            js_r["irpf_arbitrado"]["imposto_devido_brl"],
            f"{name}.irpf_arb.dev",
        )
        _assert_same_dec(
            py_r.irpf_rural_isolado_real_brl,
            js_r["irpf_rural_isolado_real_brl"],
            f"{name}.iso_real",
        )
        _assert_same_dec(
            py_r.irpf_rural_isolado_arbitrado_brl,
            js_r["irpf_rural_isolado_arbitrado_brl"],
            f"{name}.iso_arb",
        )
        _assert_same_dec(
            py_r.economia_estimada_irpf_brl, js_r["economia_estimada_irpf_brl"], f"{name}.econ"
        )
        _assert_same_dec(
            py_r.diferenca_base_tributavel_brl,
            js_r["diferenca_base_tributavel_brl"],
            f"{name}.dif_base",
        )
        assert py_r.opcao_mais_vantajosa == js_r["opcao_mais_vantajosa"], f"{name}.opcao"
        assert py_r.lcdpr_obrigatorio == js_r["lcdpr_obrigatorio"], f"{name}.lcdpr"
        assert py_r.acima_referencia_daa_rural == js_r["acima_referencia_daa_rural"], f"{name}.daa"


# ---------------------------------------------------------------------------
# 8. calendario-campo (paridade byte-a-byte do .ics RFC 5545)
# ---------------------------------------------------------------------------
def test_parity_calendario_campo() -> None:
    cases: list[tuple[str, dict[str, Any]]] = [
        (
            "pf_2027_completo",
            {
                "ano_calendario": 2027,
                "perfil_produtor": "pf_contribuinte",
                "receita_bruta_anual": "5000000.00",
                "possui_empregados": True,
                "participa_garantia_safra": True,
                "uf": "CE",
                "dias_antecedencia": 7,
                "incluir_vespera": True,
                "versao_normativa": "2027-01",
            },
        ),
        (
            "segurado_especial_2026",
            {
                "ano_calendario": 2026,
                "perfil_produtor": "segurado_especial",
                "receita_bruta_anual": "80000.00",
                "possui_empregados": False,
                "participa_garantia_safra": True,
                "uf": "RS",
                "dias_antecedencia": 3,
                "incluir_vespera": False,
                "versao_normativa": "2026-12",
            },
        ),
        (
            "pf_2027_fronteira_cbs_3600000",
            {
                "ano_calendario": 2027,
                "perfil_produtor": "pf_contribuinte",
                "receita_bruta_anual": "3600000.00",
                "possui_empregados": True,
                "participa_garantia_safra": False,
                "uf": "MG",
                "dias_antecedencia": 7,
                "incluir_vespera": True,
                "versao_normativa": "2027-01",
            },
        ),
        (
            "pj_rural_2027",
            {
                "ano_calendario": 2027,
                "perfil_produtor": "pj_rural",
                "receita_bruta_anual": "4000000.00",
                "possui_empregados": True,
                "participa_garantia_safra": False,
                "uf": "MT",
                "dias_antecedencia": 10,
                "incluir_vespera": True,
                "versao_normativa": "2027-01",
            },
        ),
    ]

    py_results = [
        (name, gerar_calendario_campo(CalendarioCampoInput.model_validate(raw)))
        for name, raw in cases
    ]
    js_code = """
    import fs from "node:fs";
    import { gerarCalendarioCampo } from "./web/js/calendario-campo.js";

    const { params, cases } = JSON.parse(fs.readFileSync(0, "utf8"));
    const out = cases.map((c) => ({
      name: c.name,
      res: gerarCalendarioCampo(c.input, params, c.input.versao_normativa),
    }));
    console.log(JSON.stringify(out));
    """
    js_results = _run_node(
        js_code,
        {"params": PARAMS_PAYLOAD, "cases": [{"name": n, "input": r} for n, r in cases]},
    )

    for (name, py_r), js_row in zip(py_results, js_results, strict=True):
        js_r = js_row["res"]
        assert py_r.total_eventos == js_r["total_eventos"], f"{name}.total_eventos"
        assert py_r.eventos_criticos == js_r["eventos_criticos"], f"{name}.eventos_criticos"
        assert py_r.ics_filename == js_r["ics_filename"], f"{name}.ics_filename"
        assert py_r.ics_content == js_r["ics_content"], f"{name}.ics_content divergiu byte-a-byte"


# ---------------------------------------------------------------------------
# 9. segurado-especial
# ---------------------------------------------------------------------------
def test_parity_segurado_especial() -> None:
    muni_ce = get_municipio(2311306)  # Quixadá/CE
    limite_4_mf = muni_ce.mf_ha * Decimal("4")
    cases: list[tuple[str, dict[str, Any]]] = [
        (
            "exato_4_mf_120_limites",
            {
                "codigo_ibge": "2311306",
                "area_total_ha": str(limite_4_mf),
                "pessoas_dia_eventual_ano": 120,
                "possui_empregado_permanente": False,
                "dias_atividade_urbana_ano": 120,
                "possui_cnpj_ou_empresa": False,
                "outra_fonte_renda_descaracterizante": False,
                "sexo": "F",
                "idade_anos": 55,
                "anos_atividade_rural": 15,
                "possui_caf_ativa": True,
                "versao_normativa": "2027-01",
            },
        ),
        (
            "borda_4_mf_mais_0001",
            {
                "codigo_ibge": "2311306",
                "area_total_ha": str(limite_4_mf + Decimal("0.0001")),
                "pessoas_dia_eventual_ano": 121,
                "possui_empregado_permanente": True,
                "dias_atividade_urbana_ano": 121,
                "possui_cnpj_ou_empresa": True,
                "outra_fonte_renda_descaracterizante": True,
                "sexo": "M",
                "idade_anos": 59,
                "anos_atividade_rural": 14,
                "possui_caf_ativa": False,
                "versao_normativa": "2026-12",
            },
        ),
    ]

    py_results = [
        (name, avaliar_segurado_especial(SeguradoEspecialInput.model_validate(raw)))
        for name, raw in cases
    ]
    js_code = """
    import fs from "node:fs";
    import { avaliarSeguradoEspecial } from "./web/js/segurado-especial.js";

    const { params, muni, cases } = JSON.parse(fs.readFileSync(0, "utf8"));
    const out = cases.map((c) => ({
      name: c.name,
      res: avaliarSeguradoEspecial(c.input, muni, params, c.input.versao_normativa),
    }));
    const rejects = [];
    for (const [label, patch] of [
      ["bool_pessoas_dia", { pessoas_dia_eventual_ano: true }],
      ["empty_idade", { idade_anos: "" }],
      ["bad_sexo", { sexo: "X" }],
      ["bad_ibge", { codigo_ibge: "12345" }],
    ]) {
      let threw = false;
      try {
        avaliarSeguradoEspecial({ ...cases[0].input, ...patch }, muni, params);
      } catch {
        threw = true;
      }
      rejects.push([label, threw]);
    }
    console.log(JSON.stringify({ out, rejects }));
    """
    res_node = _run_node(
        js_code,
        {
            "params": PARAMS_PAYLOAD,
            "muni": _muni_to_js(muni_ce),
            "cases": [{"name": n, "input": r} for n, r in cases],
        },
    )

    for label, threw in res_node["rejects"]:
        assert threw is True, f"JS segurado-especial deveria rejeitar {label}"

    for (name, py_r), js_row in zip(py_results, res_node["out"], strict=True):
        js_r = js_row["res"]
        _assert_same_dec(py_r.modulo_fiscal_ha, js_r["modulo_fiscal_ha"], f"{name}.mf")
        _assert_same_dec(py_r.limite_4_mf_ha, js_r["limite_4_mf_ha"], f"{name}.limite_4_mf")
        _assert_same_dec(
            py_r.modulos_fiscais_exibicao,
            js_r["modulos_fiscais_exibicao"],
            f"{name}.modulos_fiscais_exibicao",
        )
        assert py_r.dentro_limite_4_mf == js_r["dentro_limite_4_mf"], f"{name}.dentro_limite_4_mf"
        assert py_r.enquadrado == js_r["enquadrado"], f"{name}.enquadrado"
        assert py_r.status_enquadramento == js_r["status_enquadramento"], f"{name}.status"
        assert py_r.riscos_descaracterizacao == js_r["riscos_descaracterizacao"], f"{name}.riscos"
        assert py_r.elegivel_aposentadoria_rural == js_r["elegivel_aposentadoria_rural"]
        assert py_r.idade_minima_aposentadoria == js_r["idade_minima_aposentadoria"]
        assert py_r.meses_carencia_exigidos == js_r["meses_carencia_exigidos"]
        assert py_r.meses_carencia_estimados == js_r["meses_carencia_estimados"]
        assert py_r.anos_faltantes_idade == js_r["anos_faltantes_idade"]
        assert py_r.anos_faltantes_tempo == js_r["anos_faltantes_tempo"]
        assert py_r.compatibilidade_politicas == js_r["compatibilidade_politicas"]
        assert py_r.alertas == js_r["alertas"]
        assert py_r.cross_link_direitos_br == js_r["cross_link_direitos_br"]


# ---------------------------------------------------------------------------
# 10. trabalho-rural
# ---------------------------------------------------------------------------
def test_parity_trabalho_rural() -> None:
    cases: list[tuple[str, dict[str, Any]]] = [
        (
            "lavoura_fracao_centavo_safra",
            {
                "tipo_atividade": "lavoura",
                "salario_base_mensal": "1000.00",
                "horas_noturnas_mes": "10",
                "divisor_horas_mes": 220,
                "contrato_safra": True,
                "meses_safra": 5,
                "desconto_moradia_pct": "20.00",
                "desconto_alimentacao_pct": "25.00",
                "versao_normativa": "2026-12",
            },
        ),
        (
            "pecuaria_2027_excesso_descontos",
            {
                "tipo_atividade": "pecuaria",
                "salario_base_mensal": "2200.00",
                "horas_noturnas_mes": "40",
                "divisor_horas_mes": 220,
                "contrato_safra": True,
                "meses_safra": 5,
                "desconto_moradia_pct": "20.01",
                "desconto_alimentacao_pct": "25.01",
                "versao_normativa": "2027-01",
            },
        ),
    ]

    py_results = [
        (name, calcular_trabalho_rural(TrabalhoRuralInput.model_validate(raw)))
        for name, raw in cases
    ]
    js_code = """
    import fs from "node:fs";
    import { calcularTrabalhoRural } from "./web/js/trabalho-rural.js";

    const { params, cases } = JSON.parse(fs.readFileSync(0, "utf8"));
    const out = cases.map((c) => ({
      name: c.name,
      res: calcularTrabalhoRural(c.input, params, c.input.versao_normativa),
    }));
    const rejects = [];
    for (const [label, patch] of [
      ["bool_divisor", { divisor_horas_mes: true }],
      ["empty_meses", { meses_safra: "" }],
      ["bad_atividade", { tipo_atividade: "pesca" }],
      ["empty_salario", { salario_base_mensal: "" }],
    ]) {
      let threw = false;
      try {
        calcularTrabalhoRural({ ...cases[0].input, ...patch }, params);
      } catch {
        threw = true;
      }
      rejects.push([label, threw]);
    }
    console.log(JSON.stringify({ out, rejects }));
    """
    res_node = _run_node(
        js_code,
        {"params": PARAMS_PAYLOAD, "cases": [{"name": n, "input": r} for n, r in cases]},
    )

    for label, threw in res_node["rejects"]:
        assert threw is True, f"JS trabalho-rural deveria rejeitar {label}"

    for (name, py_r), js_row in zip(py_results, res_node["out"], strict=True):
        js_r = js_row["res"]
        assert py_r.provisional == js_r["provisional"], f"{name}.provisional"
        assert py_r.janela_noturna_label == js_r["janela_noturna_label"]
        assert py_r.hora_noturna_minutos == js_r["hora_noturna_minutos"]
        _assert_same_dec(py_r.valor_hora_normal, js_r["valor_hora_normal"], f"{name}.hora_normal")
        _assert_same_dec(
            py_r.valor_adicional_por_hora,
            js_r["valor_adicional_por_hora"],
            f"{name}.adicional_hora",
        )
        _assert_same_dec(
            py_r.total_adicional_noturno_mes,
            js_r["total_adicional_noturno_mes"],
            f"{name}.total_adicional",
        )
        _assert_same_dec(
            py_r.valor_hora_noturna_total,
            js_r["valor_hora_noturna_total"],
            f"{name}.hora_noturna_total",
        )
        _assert_same_dec(
            py_r.teto_moradia_valor,
            js_r["teto_moradia_valor"],
            f"{name}.teto_moradia",
        )
        _assert_same_dec(
            py_r.desconto_moradia_valor,
            js_r["desconto_moradia_valor"],
            f"{name}.desc_moradia",
        )
        assert py_r.desconto_moradia_excede_limite == js_r["desconto_moradia_excede_limite"]
        _assert_same_dec(
            py_r.teto_alimentacao_valor,
            js_r["teto_alimentacao_valor"],
            f"{name}.teto_alim",
        )
        _assert_same_dec(
            py_r.desconto_alimentacao_valor,
            js_r["desconto_alimentacao_valor"],
            f"{name}.desc_alim",
        )
        assert py_r.desconto_alimentacao_excede_limite == js_r["desconto_alimentacao_excede_limite"]
        assert py_r.estimativa_safra is not None and js_r["estimativa_safra"] is not None
        py_s = py_r.estimativa_safra
        js_s = js_r["estimativa_safra"]
        _assert_same_dec(py_s.fgts_mensal_brl, js_s["fgts_mensal_brl"], f"{name}.fgts_mensal")
        _assert_same_dec(
            py_s.fgts_total_safra_brl,
            js_s["fgts_total_safra_brl"],
            f"{name}.fgts_tot",
        )
        _assert_same_dec(
            py_s.decimo_terceiro_prop_brl,
            js_s["decimo_terceiro_prop_brl"],
            f"{name}.decimo_terceiro",
        )
        _assert_same_dec(
            py_s.ferias_mais_terco_prop_brl,
            js_s["ferias_mais_terco_prop_brl"],
            f"{name}.ferias_terco",
        )
        _assert_same_dec(
            py_s.total_estimado_rescisao_normal_brl,
            js_s["total_estimado_rescisao_normal_brl"],
            f"{name}.total_safra",
        )
        assert py_r.alertas == js_r["alertas"], f"{name}.alertas"


# ---------------------------------------------------------------------------
# 11. pnae-paa
# ---------------------------------------------------------------------------
def test_parity_pnae_paa() -> None:
    cases: list[tuple[str, dict[str, Any], str]] = [
        (
            "individual_organico_2_entidades",
            {
                "perfil_fornecedor": "individual",
                "numero_agricultores_caf": 3,
                "num_entidades_executoras": 2,
                "recurso_federal_entidade_anual": "200000.00",
                "preco_convencional_kg": "10.00",
                "producao_organica_agroecologica": True,
                "uf": "MG",
                "versao_normativa": "2027-01",
            },
            "2027-01",
        ),
        (
            "grupo_informal_convencional",
            {
                "perfil_fornecedor": "grupo_informal",
                "numero_agricultores_caf": 7,
                "num_entidades_executoras": 3,
                "recurso_federal_entidade_anual": "155555.55",
                "preco_convencional_kg": "12.35",
                "producao_organica_agroecologica": False,
                "uf": "SP",
                "versao_normativa": "2026-12",
            },
            "2026-12",
        ),
        (
            "grupo_formal_organico_arredondamento",
            {
                "perfil_fornecedor": "grupo_formal",
                "numero_agricultores_caf": 15,
                "num_entidades_executoras": 2,
                "recurso_federal_entidade_anual": "123456.78",
                "preco_convencional_kg": "7.77",
                "producao_organica_agroecologica": True,
                "uf": "RS",
                "versao_normativa": "2027-01",
            },
            "2027-01",
        ),
    ]

    py_results = [
        (name, simular_pnae_paa(PnaePaaInput.model_validate(raw), version_or_date=ver))
        for name, raw, ver in cases
    ]
    js_code = """
    import fs from "node:fs";
    import { simularPnaePaa } from "./web/js/pnae-paa.js";

    const { params, cases } = JSON.parse(fs.readFileSync(0, "utf8"));
    console.log(JSON.stringify(cases.map((c) => ({
      name: c.name,
      res: simularPnaePaa(c.input, params, c.ver),
    }))));
    """
    js_results = _run_node(
        js_code,
        {
            "params": PARAMS_PAYLOAD,
            "cases": [{"name": n, "input": r, "ver": v} for n, r, v in cases],
        },
    )

    for (name, py_r), js_row in zip(py_results, js_results, strict=True):
        js_r = js_row["res"]
        assert py_r.numero_agricultores_considerado == js_r["numero_agricultores_considerado"]
        assert py_r.cross_link_direitos_br == js_r["cross_link_direitos_br"]
        _assert_same_dec(py_r.pnae_cota_minima_pct, js_r["pnae_cota_minima_pct"], f"{name}.pct")
        _assert_same_dec(
            py_r.pnae_cota_historica_pct,
            js_r["pnae_cota_historica_pct"],
            f"{name}.pct_hist",
        )
        _assert_same_dec(py_r.pnae_evolucao_pp, js_r["pnae_evolucao_pp"], f"{name}.ev_pp")
        _assert_same_dec(py_r.pnae_cota_minima_brl, js_r["pnae_cota_minima_brl"], f"{name}.cota")
        _assert_same_dec(
            py_r.pnae_cota_historica_brl,
            js_r["pnae_cota_historica_brl"],
            f"{name}.cota_hist",
        )
        _assert_same_dec(
            py_r.pnae_diferenca_evolucao_brl,
            js_r["pnae_diferenca_evolucao_brl"],
            f"{name}.dif_ev",
        )
        _assert_same_dec(
            py_r.pnae_teto_venda_total_brl,
            js_r["pnae_teto_venda_total_brl"],
            f"{name}.teto",
        )
        _assert_same_dec(
            py_r.preco_max_referencial_kg_brl,
            js_r["preco_max_referencial_kg_brl"],
            f"{name}.preco_max",
        )
        _assert_same_dec(
            py_r.paa_teto_cds_individual_anual_brl,
            js_r["paa_teto_cds_individual_anual_brl"],
            f"{name}.paa_cds",
        )
        assert py_r.alertas == js_r["alertas"], f"{name}.alertas"
        assert py_r.checklist_documental == js_r["checklist_documental"], (
            f"{name}.checklist_documental"
        )


# ---------------------------------------------------------------------------
# 12. pgpm-pgpaf
# ---------------------------------------------------------------------------
def test_parity_pgpm_pgpaf() -> None:
    cases: list[tuple[str, dict[str, Any]]] = [
        (
            "custeio_proagro_adimplencia",
            {
                "uf": "CE",
                "modalidade": "custeio",
                "produto_pgpaf": "BANANA",
                "valor_parcela_brl": "10000.00",
                "reducao_proagro_mais_brl": "2500.00",
                "reducao_bonus_adimplencia_brl": "500.00",
                "preco_recebido_pgpaf_brl": "18.00",
            },
        ),
        (
            "custeio_teto_parcial",
            {
                "uf": "SE",
                "modalidade": "custeio",
                "produto_pgpaf": "LARANJA",
                "valor_parcela_brl": "10000.00",
                "bonus_ja_utilizado_ano_brl": "3500.00",
            },
        ),
        (
            "investimento_principal_teto_total",
            {
                "uf": "SP",
                "modalidade": "investimento",
                "produto_pgpaf": "MANGA",
                "valor_parcela_brl": "5000.00",
                "participacao_produto_renda_pct": "35.00",
            },
        ),
        (
            "investimento_cesta_rn",
            {
                "uf": "RN",
                "modalidade": "investimento",
                "produto_pgpaf": "BANANA",
                "valor_parcela_brl": "8000.00",
                "participacao_produto_renda_pct": "20.00",
            },
        ),
        (
            "investimento_cesta_ba",
            {
                "uf": "BA",
                "modalidade": "investimento",
                "usar_cesta_investimento": True,
                "valor_parcela_brl": "7777.77",
            },
        ),
        (
            "inelegivel_caf_e_atraso",
            {
                "uf": "BA",
                "modalidade": "custeio",
                "produto_pgpaf": "MANGA",
                "valor_parcela_brl": "5000.00",
                "possui_caf_ativo": False,
                "pagamento_ate_vencimento": False,
            },
        ),
        (
            "pgpm_abaixo_com_qtd",
            {
                "uf": "MT",
                "modalidade": "custeio",
                "produto_pgpaf": "FEIJÃO CAUPI",
                "valor_parcela_brl": "6000.00",
                "produto_pgpm": "Soja",
                "preco_recebido_pgpm_brl": "70.00",
                "quantidade_unidades_pgpm": "123.5",
            },
        ),
        (
            "pgpm_oeste_ba_acima",
            {
                "uf": "BA",
                "modalidade": "custeio",
                "produto_pgpaf": "MILHO",
                "valor_parcela_brl": "4000.00",
                "produto_pgpm": "Milho",
                "preco_recebido_pgpm_brl": "55.00",
                "quantidade_unidades_pgpm": "50",
                "oeste_ba": True,
            },
        ),
        (
            "custeio_teto_excedido_ja_utilizado",
            {
                "uf": "SE",
                "modalidade": "custeio",
                "produto_pgpaf": "LARANJA",
                "valor_parcela_brl": "5000.00",
                "bonus_ja_utilizado_ano_brl": "5500.00",
            },
        ),
        (
            "investimento_cesta_uf_ausente",
            {
                "uf": "SP",
                "modalidade": "investimento",
                "usar_cesta_investimento": True,
                "valor_parcela_brl": "5000.00",
            },
        ),
        (
            "custeio_cesta_explicita_alerta",
            {
                "uf": "BA",
                "modalidade": "custeio",
                "produto_pgpaf": "Cesta de produtos",
                "valor_parcela_brl": "5000.00",
            },
        ),
        (
            "empate_round_half_up_0405",
            {
                "uf": "BA",
                "modalidade": "custeio",
                "produto_pgpaf": "ALHO",
                "valor_parcela_brl": "25.00",
            },
        ),
    ]

    py_results = [(n, simular_pgpm_pgpaf(PgpmPgpafInput.model_validate(r))) for n, r in cases]
    js_code = """
    import fs from "node:fs";
    import { simularPgpmPgpaf } from "./web/js/pgpm-pgpaf.js";

    const { params, cases } = JSON.parse(fs.readFileSync(0, "utf8"));
    console.log(JSON.stringify(cases.map((c) => ({
      name: c.name,
      res: simularPgpmPgpaf(c.input, params),
    }))));
    """
    js_results = _run_node(
        js_code,
        {"params": PARAMS_PAYLOAD, "cases": [{"name": n, "input": r} for n, r in cases]},
    )

    for (name, py_r), js_row in zip(py_results, js_results, strict=True):
        js_r = js_row["res"]
        p_py = py_r.pgpaf
        p_js = js_r["pgpaf"]
        assert p_py.elegivel == p_js["elegivel"], f"{name}.elegivel"
        assert p_py.criterio_calculo == p_js["criterio_calculo"], f"{name}.criterio"
        assert p_py.limitado_pelo_teto == p_js["limitado_pelo_teto"], f"{name}.limitado"
        _assert_same_dec(p_py.bonus_pct_tabela, p_js["bonus_pct_tabela"], f"{name}.bonus_tab")
        _assert_same_dec(p_py.bonus_pct_aplicado, p_js["bonus_pct_aplicado"], f"{name}.bonus_apl")
        _assert_same_dec(
            p_py.base_calculo_apos_abatimentos_brl,
            p_js["base_calculo_apos_abatimentos_brl"],
            f"{name}.base",
        )
        _assert_same_dec(
            p_py.bonus_bruto_calculado_brl,
            p_js["bonus_bruto_calculado_brl"],
            f"{name}.bruto",
        )
        _assert_same_dec(p_py.teto_anual_brl, p_js["teto_anual_brl"], f"{name}.teto")
        _assert_same_dec(
            p_py.teto_anual_remanescente_brl,
            p_js["teto_anual_remanescente_brl"],
            f"{name}.rem",
        )
        _assert_same_dec(p_py.bonus_estimado_brl, p_js["bonus_estimado_brl"], f"{name}.est")
        _assert_same_dec(
            p_py.parcela_liquida_estimada_brl,
            p_js["parcela_liquida_estimada_brl"],
            f"{name}.liq",
        )
        assert p_py.motivos_inelegibilidade == p_js["motivos_inelegibilidade"], f"{name}.motivos"
        assert py_r.alertas == js_r["alertas"], f"{name}.alertas"

        if py_r.pgpm is None:
            assert js_r["pgpm"] is None, f"{name}.pgpm_none"
        else:
            g_py = py_r.pgpm
            g_js = js_r["pgpm"]
            assert g_py.situacao == g_js["situacao"], f"{name}.pgpm_sit"
            assert g_py.abaixo_do_minimo == g_js["abaixo_do_minimo"], f"{name}.pgpm_abaixo"
            _assert_same_dec(g_py.preco_minimo_brl, g_js["preco_minimo_brl"], f"{name}.pgpm_min")
            _assert_same_dec(
                g_py.diferenca_unitaria_brl,
                g_js["diferenca_unitaria_brl"],
                f"{name}.pgpm_dif",
            )
            _assert_same_dec(g_py.diferenca_pct, g_js["diferenca_pct"], f"{name}.pgpm_pct")
            if g_py.valor_total_diferenca_brl is not None:
                _assert_same_dec(
                    g_py.valor_total_diferenca_brl,
                    g_js["valor_total_diferenca_brl"],
                    f"{name}.pgpm_tot_dif",
                )
                _assert_same_dec(
                    g_py.valor_total_recebido_brl,
                    g_js["valor_total_recebido_brl"],
                    f"{name}.pgpm_tot_rec",
                )
                _assert_same_dec(
                    g_py.valor_total_minimo_brl,
                    g_js["valor_total_minimo_brl"],
                    f"{name}.pgpm_tot_min",
                )


def test_js_pgpm_pgpaf_ptbr_quantity_and_negative_validation() -> None:
    js_code = """
    import fs from "node:fs";
    import { simularPgpmPgpaf } from "./web/js/pgpm-pgpaf.js";

    const { params } = JSON.parse(fs.readFileSync(0, "utf8"));
    const ptbrRes = simularPgpmPgpaf({
      uf: "MT",
      modalidade: "custeio",
      produto_pgpaf: "FEIJÃO CAUPI",
      valor_parcela_brl: "1.000,00",
      produto_pgpm: "Soja",
      preco_recebido_pgpm_brl: "70,00",
      quantidade_unidades_pgpm: "1.000,50",
    }, params);

    const invalidInputs = [
      ["float_parcela", { uf: "BA", produto_pgpaf: "MANGA", valor_parcela_brl: 100.5 }],
      ["negativo_parcela", { uf: "BA", produto_pgpaf: "MANGA", valor_parcela_brl: "-10.00" }],
      [
        "participacao_gt_100",
        { uf: "BA", produto_pgpaf: "MANGA", participacao_produto_renda_pct: "100.01" },
      ],
      [
        "qtd_zero",
        {
          uf: "MT",
          produto_pgpaf: "FEIJÃO CAUPI",
          produto_pgpm: "Soja",
          preco_recebido_pgpm_brl: "70.00",
          quantidade_unidades_pgpm: "0",
        },
      ],
      ["custeio_sem_produto", { uf: "BA", modalidade: "custeio", valor_parcela_brl: "100.00" }],
    ];
    const errors = invalidInputs.map(([name, inp]) => {
      try {
        simularPgpmPgpaf(inp, params);
        return { name, threw: false, msg: "" };
      } catch (err) {
        return { name, threw: true, msg: String(err.message) };
      }
    });

    console.log(JSON.stringify({ pgpm: ptbrRes.pgpm, errors }));
    """
    out = _run_node(js_code, {"params": PARAMS_PAYLOAD})
    assert out["pgpm"]["quantidade_unidades"] == "1000.50"
    assert out["pgpm"]["valor_total_diferenca_brl"] == "-6343.17"
    assert out["pgpm"]["valor_total_recebido_brl"] == "70035.00"
    assert out["pgpm"]["valor_total_minimo_brl"] == "76378.17"

    py_check = simular_pgpm_pgpaf(
        PgpmPgpafInput.model_validate(
            {
                "uf": "MT",
                "modalidade": "custeio",
                "produto_pgpaf": "FEIJÃO CAUPI",
                "valor_parcela_brl": "1000.00",
                "produto_pgpm": "Soja",
                "preco_recebido_pgpm_brl": "70.00",
                "quantidade_unidades_pgpm": "1000.50",
            }
        )
    )
    assert py_check.pgpm is not None
    assert str(py_check.pgpm.quantidade_unidades) == out["pgpm"]["quantidade_unidades"]
    _assert_same_dec(
        py_check.pgpm.valor_total_diferenca_brl,
        out["pgpm"]["valor_total_diferenca_brl"],
        "ptbr_qtd.dif",
    )

    for row in out["errors"]:
        assert row["threw"] is True, f"JS não rejeitou '{row['name']}'"
        if row["name"] == "custeio_sem_produto":
            assert "usar_cesta_investimento" not in row["msg"]


# ---------------------------------------------------------------------------
# contratos-agrarios
# ---------------------------------------------------------------------------
def test_parity_contratos_agrarios() -> None:
    cases: list[tuple[str, dict[str, Any]]] = [
        (
            "parceria_terra_nua_regular",
            {
                "tipo_contrato": "parceria",
                "modalidade_parceria": "terra_nua",
                "cota_parte_pct": "20.00",
                "atividade_contrato": "lavoura_temporaria",
                "data_inicio": "2027-01-01",
                "receita_anual_brl": "200000.00",
                "despesas_anuais_brl": "50000.00",
                "versao_normativa": "2026-12",
            },
        ),
        (
            "parceria_excesso_e_bissexto",
            {
                "tipo_contrato": "parceria",
                "modalidade_parceria": "terra_preparada_moradia",
                "cota_parte_pct": "35.75",
                "atividade_contrato": "lavoura_permanente",
                "data_inicio": "2025-08-31",
                "data_fim_prevista": "2028-08-31",
                "receita_anual_brl": "300000.00",
                "despesas_anuais_brl": "270000.00",
                "outras_rendas_tributaveis_anuais_brl": "40000.00",
                "partilha_prejuizo_caso_fortuito": False,
                "versao_normativa": "2027-01",
            },
        ),
        (
            "arrendamento_teto_15_e_31_ago_nao_bissexto",
            {
                "tipo_contrato": "arrendamento",
                "modalidade_parceria": "pecuaria_ultra_extensiva",
                "cota_parte_pct": "75.00",
                "atividade_contrato": "exploracao_florestal",
                "data_inicio": "2027-08-31",
                "data_fim_prevista": "2030-08-31",
                "valor_imovel_cadastral_brl": "1000000.00",
                "arrendamento_parcial_intensivo": False,
                "valor_arrendamento_anual_brl": "180000.00",
                "receita_anual_brl": "180000.00",
                "despesas_anuais_brl": "20000.00",
                "pagamento_fixo_sem_risco": True,
                "subordinacao_trabalhista": True,
                "versao_normativa": "2026-12",
            },
        ),
        (
            "arrendamento_intensivo_30_e_29_fev",
            {
                "tipo_contrato": "arrendamento",
                "modalidade_parceria": "conjunto_benfeitorias",
                "cota_parte_pct": "40.00",
                "atividade_contrato": "pecuaria_grande_porte",
                "data_inicio": "2028-02-29",
                "valor_imovel_cadastral_brl": "1000000.00",
                "arrendamento_parcial_intensivo": True,
                "valor_arrendamento_anual_brl": "250000.00",
                "receita_anual_brl": "250000.00",
                "despesas_anuais_brl": "195000.00",
                "prejuizo_acumulado_anterior_brl": "15000.00",
                "versao_normativa": "2027-01",
            },
        ),
    ]

    js_code = """
    import fs from "node:fs";
    import { analisarContratoAgrario } from "./web/js/contratos-agrarios.js";
    const { params, cases } = JSON.parse(fs.readFileSync(0, "utf8"));
    const results = cases.map(([name, input]) => [name, analisarContratoAgrario(input, params)]);
    console.log(JSON.stringify(results));
    """
    js_results = dict(_run_node(js_code, {"params": PARAMS_PAYLOAD, "cases": cases}))

    for name, raw in cases:
        py_res = analisar_contrato_agrario(ContratoAgrarioInput.model_validate(raw))
        js_res = js_results[name]

        assert js_res["versao_parametros"] == py_res.versao_parametros, name
        assert js_res["provisional"] == py_res.provisional, name
        assert js_res["teto_parceria"]["excede_teto"] == py_res.teto_parceria.excede_teto, name
        _assert_same_dec(
            py_res.teto_parceria.teto_legal_pct,
            js_res["teto_parceria"]["teto_legal_pct"],
            f"{name}.teto_parceria",
        )
        _assert_same_dec(
            py_res.teto_parceria.excesso_pp,
            js_res["teto_parceria"]["excesso_pp"],
            f"{name}.excesso_pp",
        )
        assert js_res["teto_arrendamento"]["excede_teto"] == py_res.teto_arrendamento.excede_teto, (
            name
        )
        _assert_same_dec(
            py_res.teto_arrendamento.teto_anual_brl,
            js_res["teto_arrendamento"]["teto_anual_brl"],
            f"{name}.teto_arr",
        )
        _assert_same_dec(
            py_res.teto_arrendamento.excesso_brl,
            js_res["teto_arrendamento"]["excesso_brl"],
            f"{name}.excesso_arr",
        )
        assert js_res["prazo"]["prazo_minimo_anos"] == py_res.prazo.prazo_minimo_anos, name
        assert (
            js_res["prazo"]["data_fim_minima_legal"]
            == py_res.prazo.data_fim_minima_legal.isoformat()
        ), name
        assert (
            js_res["prazo"]["data_limite_notificacao"]
            == py_res.prazo.data_limite_notificacao.isoformat()
        ), name
        assert (
            js_res["prazo"]["data_lembrete_antecipado"]
            == py_res.prazo.data_lembrete_antecipado.isoformat()
        ), name
        assert js_res["prazo"]["cumpre_prazo_minimo"] == py_res.prazo.cumpre_prazo_minimo, name
        assert (
            js_res["risco_falsa_parceria"]["nivel_risco"] == py_res.risco_falsa_parceria.nivel_risco
        ), name
        assert (
            js_res["risco_falsa_parceria"]["pontuacao_fatores"]
            == py_res.risco_falsa_parceria.pontuacao_fatores
        ), name
        py_cp = py_res.comparativo_irpf
        js_cp = js_res["comparativo_irpf"]
        _assert_same_dec(
            py_cp.arrendamento_irpf_combinado.imposto_devido_brl,
            js_cp["arrendamento_irpf_combinado"]["imposto_devido_brl"],
            f"{name}.arr_irpf",
        )
        _assert_same_dec(
            py_cp.parceria_melhor_imposto_combinado_brl,
            js_cp["parceria_melhor_imposto_combinado_brl"],
            f"{name}.parc_irpf",
        )
        _assert_same_dec(
            py_cp.economia_parceria_legitima_brl,
            js_cp["economia_parceria_legitima_brl"],
            f"{name}.economia",
        )
        assert js_cp["regime_mais_economico"] == py_cp.regime_mais_economico, name
        assert js_res["ics_filename"] == py_res.ics_filename, name
        assert js_res["ics_content"] == py_res.ics_content, name


# ---------------------------------------------------------------------------
# pf-vs-pj-rural
# ---------------------------------------------------------------------------
def test_parity_pf_vs_pj_rural() -> None:
    cases: list[tuple[str, dict[str, Any]]] = [
        (
            "2026_abaixo_3_6m_presumido",
            {
                "receita_bruta_anual_brl": "3000000.00",
                "despesas_dedutiveis_anual_brl": "2100000.00",
                "folha_salarial_anual_brl": "200000.00",
                "insumos_creditaveis_anual_brl": "1000000.00",
                "num_socios": 1,
                "pro_labore_mensal_por_socio_brl": "5000.00",
                "versao_normativa": "2026-12",
            },
        ),
        (
            "2027_abaixo_3_6m_perda_isencao",
            {
                "receita_bruta_anual_brl": "3000000.00",
                "despesas_dedutiveis_anual_brl": "2100000.00",
                "folha_salarial_anual_brl": "200000.00",
                "insumos_creditaveis_anual_brl": "1000000.00",
                "num_socios": 1,
                "pro_labore_mensal_por_socio_brl": "5000.00",
                "versao_normativa": "2027-01",
            },
        ),
        (
            "2027_acima_3_6m_abaixo_5m",
            {
                "receita_bruta_anual_brl": "4000000.00",
                "despesas_dedutiveis_anual_brl": "3800000.00",
                "folha_salarial_anual_brl": "50000.00",
                "insumos_creditaveis_anual_brl": "2000000.00",
                "num_socios": 2,
                "pro_labore_mensal_por_socio_brl": "5000.00",
                "versao_normativa": "2027-01",
            },
        ),
        (
            "2026_lc224_acima_5m_com_dividendos",
            {
                "receita_bruta_anual_brl": "6000000.00",
                "despesas_dedutiveis_anual_brl": "3000000.00",
                "folha_salarial_anual_brl": "500000.00",
                "insumos_creditaveis_anual_brl": "1500000.00",
                "num_socios": 2,
                "pro_labore_mensal_por_socio_brl": "10000.00",
                "outras_rendas_pf_anuais_brl": "120000.00",
                "versao_normativa": "2026-12",
            },
        ),
        (
            "2027_lc224_acima_5m_redutor_60",
            {
                "receita_bruta_anual_brl": "7500000.00",
                "despesas_dedutiveis_anual_brl": "5000000.00",
                "folha_salarial_anual_brl": "400000.00",
                "insumos_creditaveis_anual_brl": "3000000.00",
                "num_socios": 3,
                "pro_labore_mensal_por_socio_brl": "8000.00",
                "regime_produto_reforma": "redutor_60",
                "aliquota_media_insumos_pct": "4.20",
                "versao_normativa": "2027-01",
            },
        ),
        (
            "2026_aliquota_zero_sem_distribuir",
            {
                "receita_bruta_anual_brl": "5200000.00",
                "despesas_dedutiveis_anual_brl": "4100000.00",
                "aliquota_zero_pis_cofins": True,
                "distribuir_lucros_mensalmente": False,
                "versao_normativa": "2026-12",
            },
        ),
        (
            "fronteira_dividendo_50000_00_isento",
            {
                "receita_bruta_anual_brl": "1000000.00",
                "despesas_dedutiveis_anual_brl": "374700.00",
                "aliquota_zero_pis_cofins": True,
                "num_socios": 1,
                "versao_normativa": "2026-12",
            },
        ),
        (
            "fronteira_dividendo_50000_01_sobre_total",
            {
                "receita_bruta_anual_brl": "1000000.00",
                "despesas_dedutiveis_anual_brl": "374699.88",
                "aliquota_zero_pis_cofins": True,
                "num_socios": 1,
                "versao_normativa": "2026-12",
            },
        ),
        (
            "precisao_5_casas_insumos_2027",
            {
                "receita_bruta_anual_brl": "5500000.00",
                "despesas_dedutiveis_anual_brl": "3500000.00",
                "insumos_creditaveis_anual_brl": "2500000.00",
                "aliquota_media_insumos_pct": "1.23456",
                "versao_normativa": "2027-01",
            },
        ),
        (
            "receita_zero",
            {
                "receita_bruta_anual_brl": "0.00",
                "despesas_dedutiveis_anual_brl": "0.00",
                "versao_normativa": "2027-01",
            },
        ),
        (
            "despesas_maiores_que_receita",
            {
                "receita_bruta_anual_brl": "1500000.00",
                "despesas_dedutiveis_anual_brl": "2100000.00",
                "folha_salarial_anual_brl": "100000.00",
                "versao_normativa": "2026-12",
            },
        ),
        (
            "num_socios_50_e_receita_alta",
            {
                "receita_bruta_anual_brl": "999999999.99",
                "despesas_dedutiveis_anual_brl": "700000000.00",
                "folha_salarial_anual_brl": "10000000.00",
                "insumos_creditaveis_anual_brl": "400000000.00",
                "num_socios": 50,
                "pro_labore_mensal_por_socio_brl": "9000.00",
                "versao_normativa": "2027-01",
            },
        ),
    ]

    js_code = """
    import fs from "node:fs";
    import { compararPfVsPjRural } from "./web/js/pf-vs-pj-rural.js";
    const { params, cases } = JSON.parse(fs.readFileSync(0, "utf8"));
    const results = cases.map(([name, input]) => [name, compararPfVsPjRural(input, params)]);
    console.log(JSON.stringify(results));
    """
    js_results = dict(_run_node(js_code, {"params": PARAMS_PAYLOAD, "cases": cases}))

    for name, raw in cases:
        py_res = comparar_pf_vs_pj_rural(PfVsPjRuralInput.model_validate(raw))
        js_res = js_results[name]

        assert js_res["versao_parametros"] == py_res.versao_parametros, name
        assert js_res["provisional"] == py_res.provisional, name
        assert js_res["em_reforma_tributaria"] == py_res.em_reforma_tributaria, name
        assert js_res["perda_isencao_pf_3_6m"] == py_res.perda_isencao_pf_3_6m, name
        assert js_res["regime_mais_economico"] == py_res.regime_mais_economico, name
        _assert_same_dec(
            py_res.economia_vs_segundo_brl, js_res["economia_vs_segundo_brl"], f"{name}.eco2"
        )
        _assert_same_dec(py_res.economia_vs_pf_brl, js_res["economia_vs_pf_brl"], f"{name}.ecopf")

        # PF
        _assert_same_dec(
            py_res.cenario_pf.irpf_rural_melhor_brl,
            js_res["cenario_pf"]["irpf_rural_melhor_brl"],
            f"{name}.pf.irpf",
        )
        _assert_same_dec(
            py_res.cenario_pf.funrural_melhor_brl,
            js_res["cenario_pf"]["funrural_melhor_brl"],
            f"{name}.pf.funrural",
        )
        _assert_same_dec(
            py_res.cenario_pf.ibs_cbs_pf_brl,
            js_res["cenario_pf"]["ibs_cbs_pf_brl"],
            f"{name}.pf.ibs",
        )
        _assert_same_dec(
            py_res.cenario_pf.carga_total_brl,
            js_res["cenario_pf"]["carga_total_brl"],
            f"{name}.pf.carga",
        )
        _assert_same_dec(
            py_res.cenario_pf.lucro_liquido_estimado_brl,
            js_res["cenario_pf"]["lucro_liquido_estimado_brl"],
            f"{name}.pf.lucro_liq",
        )

        # LP & LR
        for key, py_pj in (
            ("cenario_pj_lucro_presumido", py_res.cenario_pj_lucro_presumido),
            ("cenario_pj_lucro_real", py_res.cenario_pj_lucro_real),
        ):
            js_pj = js_res[key]
            _assert_same_dec(py_pj.base_irpj_brl, js_pj["base_irpj_brl"], f"{name}.{key}.base_irpj")
            _assert_same_dec(py_pj.base_csll_brl, js_pj["base_csll_brl"], f"{name}.{key}.base_csll")
            _assert_same_dec(py_pj.irpj_total_brl, js_pj["irpj_total_brl"], f"{name}.{key}.irpj")
            _assert_same_dec(
                py_pj.irpj_adicional_brl, js_pj["irpj_adicional_brl"], f"{name}.{key}.adic"
            )
            _assert_same_dec(py_pj.csll_brl, js_pj["csll_brl"], f"{name}.{key}.csll")
            _assert_same_dec(py_pj.consumo_brl, js_pj["consumo_brl"], f"{name}.{key}.consumo")
            _assert_same_dec(
                py_pj.inss_patronal_pro_labore_brl,
                js_pj["inss_patronal_pro_labore_brl"],
                f"{name}.{key}.inss_patr",
            )
            _assert_same_dec(
                py_pj.inss_socios_individual_brl,
                js_pj["inss_socios_individual_brl"],
                f"{name}.{key}.inss_ind",
            )
            assert js_pj["dividendos"]["irrf_incide"] == py_pj.dividendos.irrf_incide, name
            _assert_same_dec(
                py_pj.dividendos.dividendo_mensal_por_socio_brl,
                js_pj["dividendos"]["dividendo_mensal_por_socio_brl"],
                f"{name}.{key}.div_mensal",
            )
            _assert_same_dec(
                py_pj.dividendos.irrf_anual_total_brl,
                js_pj["dividendos"]["irrf_anual_total_brl"],
                f"{name}.{key}.irrf_div",
            )
            _assert_same_dec(py_pj.carga_total_brl, js_pj["carga_total_brl"], f"{name}.{key}.carga")
            _assert_same_dec(
                py_pj.lucro_liquido_estimado_brl,
                js_pj["lucro_liquido_estimado_brl"],
                f"{name}.{key}.lucro_liq",
            )

        # Ponto de equilíbrio
        _assert_same_dec(
            py_res.ponto_equilibrio_lp_lr.margem_equilibrio_aproximada_pct,
            js_res["ponto_equilibrio_lp_lr"]["margem_equilibrio_aproximada_pct"],
            f"{name}.pe.margem",
        )
        _assert_same_dec(
            py_res.ponto_equilibrio_lp_lr.lucro_tributavel_equilibrio_brl,
            js_res["ponto_equilibrio_lp_lr"]["lucro_tributavel_equilibrio_brl"],
            f"{name}.pe.lucro",
        )
        assert js_res["custos_omitidos"] == py_res.custos_omitidos, name
        assert js_res["alertas"] == py_res.alertas, name


# ---------------------------------------------------------------------------
# renegociacao-credito (WBS 9.3 — MCR 2-6-4 / Súmula 298 STJ)
# ---------------------------------------------------------------------------
def test_parity_renegociacao_credito() -> None:
    cases: list[tuple[str, dict[str, Any], str]] = [
        (
            "quixada_elegivel_sac_proagro",
            {
                "code_muni": 2311306,
                "saldo_devedor_brl": "200000.00",
                "valor_parcela_vencendo_brl": "50000.00",
                "taxa_contratual_anual_pct": "8.00",
                "prazo_anos": 5,
                "carencia_anos": 1,
                "sistema_amortizacao": "sac",
                "juros_na_carencia": "pagar",
                "frustracao_safra": True,
                "capacidade_pagamento_futura": True,
                "data_vencimento_parcela": "2027-03-15",
                "data_protocolo_previsto": "2027-03-01",
                "vinculado_zarc_proagro": True,
            },
            "2027-01",
        ),
        (
            "sorriso_ressalvas_mesmo_dia_inconsistente",
            {
                "code_muni": 5107925,
                "saldo_devedor_brl": "100000.00",
                "taxa_contratual_anual_pct": "9.00",
                "prazo_anos": 3,
                "carencia_anos": 0,
                "sistema_amortizacao": "sac",
                "juros_na_carencia": "pagar",
                "dificuldade_comercializacao": True,
                "capacidade_pagamento_futura": True,
                "data_vencimento_parcela": "2027-03-10",
                "data_protocolo_previsto": "2027-03-10",
                "protocolo_antes_vencimento": True,
            },
            "2026-12",
        ),
        (
            "sorriso_nao_enquadrado_price_capitalizar",
            {
                "code_muni": 5107925,
                "saldo_devedor_brl": "150000.00",
                "taxa_contratual_anual_pct": "10.50",
                "prazo_anos": 4,
                "carencia_anos": 1,
                "sistema_amortizacao": "price",
                "juros_na_carencia": "capitalizar",
                "taxa_inadimplencia_anual_pct": "18.00",
                "multa_atraso_pct": "2.50",
                "protocolo_antes_vencimento": False,
            },
            "2027-01",
        ),
    ]

    for name, raw, version in cases:
        py_in = RenegociacaoCreditoInput.model_validate(raw)
        py_r = avaliar_renegociacao_credito(py_in, version_or_date=version)
        muni = get_municipio(py_in.code_muni)
        js_r = _run_node(
            """
            import fs from "node:fs";
            import { avaliarRenegociacaoCredito } from "./web/js/renegociacao-credito.js";
            const payload = JSON.parse(fs.readFileSync(0, "utf8"));
            const params = JSON.parse(fs.readFileSync("./web/data/params.json", "utf8"));
            const out = avaliarRenegociacaoCredito(
              payload.input,
              payload.muni,
              params,
              payload.version,
            );
            console.log(JSON.stringify(out));
            """,
            {"input": raw, "muni": _muni_to_js(muni), "version": version},
        )
        assert js_r["status_enquadramento"] == py_r.status_enquadramento, name
        assert js_r["enquadrado_mcr_2_6_4"] == py_r.enquadrado_mcr_2_6_4, name
        assert js_r["hipoteses_atendidas"] == py_r.hipoteses_atendidas, name
        assert js_r["protocolo_antes_vencimento"] == py_r.protocolo_antes_vencimento, name
        assert js_r["dias_ate_vencimento"] == py_r.dias_ate_vencimento, name
        assert js_r["direito_subjetivo_sumula_298"] == py_r.direito_subjetivo_sumula_298, name
        assert js_r["contexto_climatico"]["resumo_contexto"] == (
            py_r.contexto_climatico.resumo_contexto
        ), name
        _assert_same_dec(
            py_r.simulacao_alongada.total_juros_brl,
            js_r["simulacao_alongada"]["total_juros_brl"],
            f"{name}.total_juros",
        )
        _assert_same_dec(
            py_r.simulacao_alongada.total_pago_brl,
            js_r["simulacao_alongada"]["total_pago_brl"],
            f"{name}.total_pago",
        )
        _assert_same_dec(
            py_r.simulacao_alongada.primeira_prestacao_amortizacao_brl,
            js_r["simulacao_alongada"]["primeira_prestacao_amortizacao_brl"],
            f"{name}.primeira_prest",
        )
        _assert_same_dec(
            py_r.comparativo_inadimplencia.juros_contratuais_12m_brl,
            js_r["comparativo_inadimplencia"]["juros_contratuais_12m_brl"],
            f"{name}.juros_contr",
        )
        _assert_same_dec(
            py_r.comparativo_inadimplencia.juros_mora_inadimplencia_12m_brl,
            js_r["comparativo_inadimplencia"]["juros_mora_inadimplencia_12m_brl"],
            f"{name}.juros_mora",
        )
        _assert_same_dec(
            py_r.comparativo_inadimplencia.multa_atraso_brl,
            js_r["comparativo_inadimplencia"]["multa_atraso_brl"],
            f"{name}.multa",
        )
        _assert_same_dec(
            py_r.comparativo_inadimplencia.encargos_inadimplencia_12m_total_brl,
            js_r["comparativo_inadimplencia"]["encargos_inadimplencia_12m_total_brl"],
            f"{name}.encargos_total",
        )
        _assert_same_dec(
            py_r.comparativo_inadimplencia.economia_estimada_12m_brl,
            js_r["comparativo_inadimplencia"]["economia_estimada_12m_brl"],
            f"{name}.economia_12m",
        )
        assert py_r.checklist_documental == js_r["checklist_documental"], (
            f"{name}.checklist_documental"
        )
        assert js_r["alertas"] == py_r.alertas, f"{name}.alertas"
        assert js_r["nota_extraordinaria_2026"]["resumo"] == (
            py_r.nota_extraordinaria_2026.resumo
        ), f"{name}.nota_extraordinaria"
        assert js_r["comparativo_inadimplencia"]["nota_cenario_ilustrativo"] == (
            py_r.comparativo_inadimplencia.nota_cenario_ilustrativo
        ), f"{name}.nota_cenario"


def test_parity_renegociacao_credito_partial_custom_notes() -> None:
    muni = get_municipio(5107925)
    for name, override in (
        ("mora_only", {"taxa_inadimplencia_anual_pct": "15.00"}),
        ("multa_only", {"multa_atraso_pct": "3.00"}),
    ):
        raw: dict[str, Any] = {
            "code_muni": 5107925,
            "saldo_devedor_brl": "100000.00",
            "taxa_contratual_anual_pct": "8.00",
            "frustracao_safra": True,
            **override,
        }
        py_r = avaliar_renegociacao_credito(
            RenegociacaoCreditoInput.model_validate(raw),
            version_or_date="2027-01",
        )
        js_r = _run_node(
            """
            import fs from "node:fs";
            import { avaliarRenegociacaoCredito } from "./web/js/renegociacao-credito.js";
            const payload = JSON.parse(fs.readFileSync(0, "utf8"));
            const params = JSON.parse(fs.readFileSync("./web/data/params.json", "utf8"));
            console.log(JSON.stringify(
              avaliarRenegociacaoCredito(payload.input, payload.muni, params, "2027-01"),
            ));
            """,
            {"input": raw, "muni": _muni_to_js(muni)},
        )
        assert js_r["comparativo_inadimplencia"]["nota_cenario_ilustrativo"] == (
            py_r.comparativo_inadimplencia.nota_cenario_ilustrativo
        ), name


def test_renegociacao_credito_js_strict_validation() -> None:
    muni = _muni_to_js(get_municipio(5107925))
    base: dict[str, Any] = {
        "code_muni": 5107925,
        "saldo_devedor_brl": "100000.00",
        "taxa_contratual_anual_pct": "8.00",
    }
    invalid_cases: list[tuple[str, dict[str, Any]]] = [
        ("venc_feb_30", {**base, "data_vencimento_parcela": "2027-02-30"}),
        ("venc_feb_31", {**base, "data_vencimento_parcela": "2027-02-31"}),
        ("prot_feb_30", {**base, "data_protocolo_previsto": "2027-02-30"}),
        ("prot_apr_31", {**base, "data_protocolo_previsto": "2027-04-31"}),
        ("taxa_contratual_neg", {**base, "taxa_contratual_anual_pct": "-5.00"}),
        ("taxa_contratual_gt100", {**base, "taxa_contratual_anual_pct": "150.00"}),
        ("parcela_neg", {**base, "valor_parcela_vencendo_brl": "-100.00"}),
        ("inad_neg", {**base, "taxa_inadimplencia_anual_pct": "-10.00"}),
        ("inad_gt200", {**base, "taxa_inadimplencia_anual_pct": "201.00"}),
        ("multa_neg", {**base, "multa_atraso_pct": "-2.00"}),
        ("multa_gt50", {**base, "multa_atraso_pct": "51.00"}),
        ("prazo_float", {**base, "prazo_anos": 2.9}),
        ("carencia_bool", {**base, "carencia_anos": True}),
        ("saldo_gt_max", {**base, "saldo_devedor_brl": "1000000000000.01"}),
        ("bool_string", {**base, "frustracao_safra": "true"}),
        ("protocolo_flag_str", {**base, "protocolo_antes_vencimento": "sim"}),
    ]
    results = _run_node(
        """
        import fs from "node:fs";
        import { avaliarRenegociacaoCredito } from "./web/js/renegociacao-credito.js";
        const payload = JSON.parse(fs.readFileSync(0, "utf8"));
        const params = JSON.parse(fs.readFileSync("./web/data/params.json", "utf8"));
        const out = {};
        for (const [name, inp] of payload.cases) {
          try {
            avaliarRenegociacaoCredito(inp, payload.muni, params, "2027-01");
            out[name] = { rejected: false };
          } catch (err) {
            out[name] = { rejected: true, msg: String(err?.message ?? err) };
          }
        }
        console.log(JSON.stringify(out));
        """,
        {"muni": muni, "cases": invalid_cases},
    )
    for name, _ in invalid_cases:
        assert results[name]["rejected"] is True, f"JS deveria ter rejeitado '{name}'"


# romaneio-graos (WBS 10.1 — Lei nº 9.972/2000 & INs MAPA)
def test_parity_romaneio_graos() -> None:
    cases: list[dict[str, Any]] = [
        {
            "cultura": "soja",
            "peso_bruto_kg": "42000.00",
            "tara_kg": "12000.00",
            "umidade_pct": "18.50",
            "impureza_pct": "2.20",
            "avariados_pct": "9.00",
            "ardidos_pct": "5.00",
            "esverdeados_pct": "9.00",
            "quebrados_pct": "31.00",
            "preco_saca_brl": "130.00",
            "peso_liquido_romaneio_kg": "27650.00",
            "competencia": "2026-12",
        },
        {
            "cultura": "milho",
            "peso_bruto_kg": "35000.00",
            "tara_kg": "10000.00",
            "umidade_pct": "17.00",
            "impureza_pct": "2.50",
            "avariados_pct": "7.00",
            "ordem_aplicacao": "impureza_umidade_avariados",
            "modo_desconto": "linear",
            "meses_armazenagem": 3,
            "preco_saca_brl": "65.50",
            "peso_liquido_romaneio_kg": "23000.00",
            "competencia": "2027-01",
        },
        {
            "cultura": "arroz",
            "peso_bruto_kg": "18500.50",
            "tara_kg": "4500.50",
            "umidade_pct": "20.00",
            "impureza_pct": "1.80",
            "avariados_pct": "2.50",
            "meses_armazenagem": 6,
            "quebra_tecnica_mensal_pct": "0.25",
            "preco_saca_brl": "110.00",
            "competencia": "2026-12",
        },
        {
            "cultura": "feijao",
            "peso_bruto_kg": "10000.00",
            "tara_kg": "0.00",
            "umidade_pct": "14.00",
            "impureza_pct": "0.50",
            "avariados_pct": "2.00",
            "ardidos_pct": "0.80",
            "competencia": "2026-12",
        },
        {
            "cultura": "trigo",
            "peso_bruto_kg": "25000.00",
            "tara_kg": "5000.00",
            "umidade_pct": "15.20",
            "impureza_pct": "1.40",
            "avariados_pct": "2.10",
            "umidade_base_pct": "13.50",
            "impureza_base_pct": "1.00",
            "avariados_base_pct": "1.50",
            "peso_liquido_romaneio_kg": "19450.00",
            "competencia": "2027-01",
        },
        {
            "cultura": "soja",
            "peso_bruto_kg": "30000.00",
            "tara_kg": "0.00",
            "umidade_pct": "16.25",
            "impureza_pct": "3.555",
            "avariados_pct": "9.125",
            "competencia": "2026-12",
        },
        {
            "cultura": "milho",
            "peso_bruto_kg": "50000.00",
            "tara_kg": "10000.00",
            "umidade_pct": "14.00",
            "impureza_pct": "1.00",
            "avariados_pct": "6.00",
            "meses_armazenagem": 60,
            "preco_saca_brl": "72.35",
            "competencia": "2026-12",
        },
        {
            "cultura": "soja",
            "peso_bruto_kg": "10000.00",
            "tara_kg": "0.00",
            "umidade_pct": "80.00",
            "umidade_base_pct": "14.00",
            "impureza_pct": "30.00",
            "avariados_pct": "20.00",
            "modo_desconto": "linear",
            "preco_saca_brl": "120.00",
            "competencia": "2026-12",
        },
    ]
    js_outputs = _run_node(
        """
        import fs from "node:fs";
        import { conferirRomaneioGraos } from "./web/js/romaneio-graos.js";
        const payload = JSON.parse(fs.readFileSync(0, "utf8"));
        const params = JSON.parse(fs.readFileSync("./web/data/params.json", "utf8"));
        console.log(JSON.stringify(payload.cases.map((c) => conferirRomaneioGraos(c, params))));
        """,
        {"cases": cases},
    )
    for case, js_out in zip(cases, js_outputs, strict=True):
        py_out = conferir_romaneio_graos(RomaneioGraosInput.model_validate(case)).model_dump(
            mode="json"
        )
        assert js_out == py_out


def test_romaneio_graos_js_strict_validation() -> None:
    base: dict[str, Any] = {
        "cultura": "soja",
        "peso_bruto_kg": "30000.00",
        "umidade_pct": "16.00",
    }
    invalid_cases: list[tuple[str, dict[str, Any]]] = [
        ("bad_cultura", {**base, "cultura": "cafe"}),
        ("float_peso", {**base, "peso_bruto_kg": 30000.5}),
        ("tara_ge_bruto", {**base, "tara_kg": "30000.00"}),
        ("peso_empty", {**base, "peso_bruto_kg": ""}),
        ("peso_nan", {**base, "peso_bruto_kg": "NaN"}),
        ("peso_inf", {**base, "peso_bruto_kg": "Infinity"}),
        ("peso_sci", {**base, "peso_bruto_kg": "1e4"}),
        ("peso_multi_comma", {**base, "peso_bruto_kg": "1,2,3"}),
        ("peso_multi_dot", {**base, "peso_bruto_kg": "1.2.3"}),
        ("peso_underscore", {**base, "peso_bruto_kg": "30_000"}),
        ("peso_neg", {**base, "peso_bruto_kg": "-1"}),
        ("peso_gt_max", {**base, "peso_bruto_kg": "1000000.01"}),
        ("umidade_pct_sign", {**base, "umidade_pct": "16%"}),
        ("umidade_100", {**base, "umidade_pct": "100.00"}),
        ("umidade_base_100", {**base, "umidade_base_pct": "100.00"}),
        ("romaneio_zero", {**base, "peso_liquido_romaneio_kg": "0"}),
        ("meses_neg", {**base, "meses_armazenagem": -1}),
        ("meses_bool", {**base, "meses_armazenagem": True}),
        ("meses_float", {**base, "meses_armazenagem": 1.5}),
        ("meses_str", {**base, "meses_armazenagem": "3"}),
        ("meses_61", {**base, "meses_armazenagem": 61}),
        ("extra_field", {**base, "campo_extra": "x"}),
        ("pii_placa", {**base, "placa": "ABC1D23"}),
        ("pii_motorista", {**base, "motorista": "Joao"}),
        ("pii_fazenda", {**base, "fazenda": "Boa Vista"}),
    ]
    results = _run_node(
        """
        import fs from "node:fs";
        import { conferirRomaneioGraos } from "./web/js/romaneio-graos.js";
        const payload = JSON.parse(fs.readFileSync(0, "utf8"));
        const params = JSON.parse(fs.readFileSync("./web/data/params.json", "utf8"));
        const out = {};
        for (const [name, inp] of payload.cases) {
          try {
            conferirRomaneioGraos(inp, params);
            out[name] = { rejected: false };
          } catch (err) {
            out[name] = { rejected: true, msg: String(err?.message ?? err) };
          }
        }
        console.log(JSON.stringify(out));
        """,
        {"cases": invalid_cases},
    )
    for name, _ in invalid_cases:
        assert results[name]["rejected"] is True, f"JS deveria ter rejeitado '{name}'"


def test_pecuaria_js_python_full_parity() -> None:
    cases: list[dict[str, Any]] = [
        {
            "code_muni": 5107925,  # Sorriso/MT (Amazônia Oriental, 500 ha)
            "area_total_imovel_ha": "600.00",
            "area_pastagem_ha": "400.00",
            "area_outras_utilizadas_ha": "50.00",
            "area_aproveitavel_total_ha": "500.00",
            "vtn_total_brl": "3000000.00",
            "zona_pecuaria": "zp3",
            "touros": 2,
            "vacas": 60,
            "bois_terminacao": 20,
            "novilhos_recria": 10,
            "bezerros": 15,
            "equinos": 3,
            "bubalinos": 2,
            "ovinos_caprinos": 20,
            "boi_gordo": {
                "quantidade_cabecas_venda": 20,
                "peso_vivo_medio_kg": "540.00",
                "quebra_transporte_pct": "3.00",
                "rendimento_carcaca_pct": "52.00",
                "preco_arroba_brl": "320.00",
                "custo_total_lote_brl": "90000.00",
            },
            "leite": {
                "producao_diaria_litros": "500.00",
                "custo_por_litro_brl": "1.80",
                "preco_recebido_litro_brl": "2.50",
                "custo_fixo_mensal_brl": "4200.00",
            },
            "competencia": "2026-12",
        },
        {
            "code_muni": 1302603,  # Manaus/AM (Amazônia Ocidental, 1.000 ha)
            "area_total_imovel_ha": "999.99",
            "area_pastagem_ha": "400.00",
            "vacas": 10,
            "zona_pecuaria": "zp1",
            "competencia": "2027-01",
        },
        {
            "regiao_itr": "demais",
            "area_total_imovel_ha": "300.00",
            "area_pastagem_ha": "200.00",
            "area_aproveitavel_total_ha": "250.00",
            "area_tributavel_ha": "280.00",
            "vtn_total_brl": "1500000.00",
            "indice_lotacao_override_cab_ha": "0.40",
            "vacas": 50,
            "leite": {
                "producao_diaria_litros": "200.00",
                "custo_por_litro_brl": "2.50",
                "preco_recebido_litro_brl": "2.20",
                "custo_fixo_mensal_brl": "3000.00",
            },
            "competencia": "2026-12",
        },
        {
            "area_pastagem_ha": "120.50",
            "ovinos_caprinos": 40,
            "competencia": "2026-12",
        },
        # Sub-centavo (quantização _q2 gera 0.00 sem ValidationError em Python nem divergência JS)
        {
            "regiao_itr": "demais",
            "area_total_imovel_ha": "200.00",
            "area_pastagem_ha": "0.004",
            "area_aproveitavel_total_ha": "0.004",
            "indice_lotacao_override_cab_ha": "0.004",
            "vacas": 1,
            "boi_gordo": {
                "quantidade_cabecas_venda": 1,
                "peso_vivo_medio_kg": "0.004",
                "quebra_transporte_pct": "0.00",
                "rendimento_carcaca_pct": "0.01",
                "preco_arroba_brl": "320.00",
            },
            "competencia": "2026-12",
        },
        # Sub-centavo peso carcaça = 1.00 * 0.01% = 0.0001 -> 0.00
        {
            "regiao_itr": "demais",
            "area_pastagem_ha": "10.00",
            "boi_gordo": {
                "quantidade_cabecas_venda": 2,
                "peso_vivo_medio_kg": "1.00",
                "quebra_transporte_pct": "0.00",
                "rendimento_carcaca_pct": "0.01",
                "preco_arroba_brl": "300.00",
            },
            "competencia": "2026-12",
        },
        # 3+ casas decimais + vtn_total_brl sem area_tributavel_ha
        {
            "code_muni": 5107925,  # Sorriso/MT (fronteira exata 500.00 ha -> sujeito ao índice)
            "area_total_imovel_ha": "500.00",
            "area_pastagem_ha": "333.335",
            "area_outras_utilizadas_ha": "12.125",
            "area_aproveitavel_total_ha": "400.125",
            "vtn_total_brl": "2500000.125",
            "indice_lotacao_override_cab_ha": "0.125",
            "vacas": 25,
            "ovinos_caprinos": 7,
            "boi_gordo": {
                "quantidade_cabecas_venda": 15,
                "peso_vivo_medio_kg": "512.345",
                "quebra_transporte_pct": "2.345",
                "rendimento_carcaca_pct": "51.755",
                "preco_arroba_brl": "315.125",
                "custo_total_lote_brl": "75000.555",
            },
            "leite": {
                "producao_diaria_litros": "333.333",
                "custo_por_litro_brl": "1.755",
                "preco_recebido_litro_brl": "2.485",
                "custo_fixo_mensal_brl": "3125.125",
            },
            "competencia": "2026-12",
        },
        # Fronteira exata 1000.00 ha (Amazônia Ocidental -> sujeito ao índice)
        {
            "code_muni": 1302603,
            "area_total_imovel_ha": "1000.00",
            "area_pastagem_ha": "800.00",
            "area_aproveitavel_total_ha": "900.00",
            "vtn_total_brl": "4000000.00",
            "vacas": 50,
            "zona_pecuaria": "zp5",
            "competencia": "2027-01",
        },
        # Notação decimal muito pequena (sem 1E-7)
        {
            "regiao_itr": "demais",
            "area_pastagem_ha": "10.00",
            "indice_lotacao_override_cab_ha": "0.0000001",
            "vacas": 1,
            "competencia": "2026-12",
        },
    ]
    munis_by_code = {
        str(c["code_muni"]): _muni_to_js(get_municipio(c["code_muni"]))
        for c in cases
        if "code_muni" in c
    }
    js_outputs = _run_node(
        """
        import fs from "node:fs";
        import { calcularPecuaria } from "./web/js/pecuaria.js";
        const payload = JSON.parse(fs.readFileSync(0, "utf8"));
        const params = JSON.parse(fs.readFileSync("./web/data/params.json", "utf8"));
        const out = payload.cases.map((c) => {
          const muni = c.code_muni != null ? payload.munis[String(c.code_muni)] : null;
          return calcularPecuaria(c, params, muni);
        });
        console.log(JSON.stringify(out));
        """,
        {"cases": cases, "munis": munis_by_code},
    )
    for case, js_out in zip(cases, js_outputs, strict=True):
        py_out = calcular_pecuaria(PecuariaInput.model_validate(case)).model_dump(mode="json")
        assert js_out == py_out


def test_pecuaria_js_strict_validation() -> None:
    base: dict[str, Any] = {"area_pastagem_ha": "100.00", "vacas": 10}
    invalid_cases: list[tuple[str, dict[str, Any]]] = [
        ("float_area", {"area_pastagem_ha": 100.5}),
        ("bool_vacas", {**base, "vacas": True}),
        ("neg_vacas", {**base, "vacas": -1}),
        ("str_vacas", {**base, "vacas": "10"}),
        ("bad_zona", {**base, "zona_pecuaria": "zp9"}),
        ("bad_regiao", {**base, "regiao_itr": "sul"}),
        ("override_gt_20", {**base, "indice_lotacao_override_cab_ha": "20.01"}),
        ("area_gt_aprov", {**base, "area_aproveitavel_total_ha": "50.00"}),
        ("extra_field", {**base, "extra": "x"}),
        ("pii_sisbov", {**base, "sisbov": "1234567890"}),
        ("pii_brinco", {**base, "brinco": "B-001"}),
        ("pii_numero_brinco", {**base, "numero_brinco": "9988"}),
        ("pii_gta", {**base, "gta": "GTA-123"}),
        ("pii_numero_gta", {**base, "numero_gta": "12345"}),
        ("pii_ie", {**base, "inscricao_estadual": "123456"}),
        ("pii_ie_produtor", {**base, "ie_produtor": "987654"}),
    ]
    results = _run_node(
        """
        import fs from "node:fs";
        import { calcularPecuaria } from "./web/js/pecuaria.js";
        const payload = JSON.parse(fs.readFileSync(0, "utf8"));
        const params = JSON.parse(fs.readFileSync("./web/data/params.json", "utf8"));
        const out = {};
        for (const [name, inp] of payload.cases) {
          try {
            calcularPecuaria(inp, params, null);
            out[name] = { rejected: false };
          } catch (err) {
            out[name] = { rejected: true, msg: String(err?.message ?? err) };
          }
        }
        console.log(JSON.stringify(out));
        """,
        {"cases": invalid_cases},
    )
    for name, _ in invalid_cases:
        assert results[name]["rejected"] is True, f"JS deveria ter rejeitado '{name}'"


def test_campo_util_js_parity_exact() -> None:
    cases: list[dict[str, Any]] = [
        # Todos os 4 blocos juntos (saturação por bases + população/ha + calibração + área)
        {
            "calagem": {
                "metodo": "saturacao_bases",
                "v1_pct": "35.00",
                "v2_pct": "60.00",
                "ctc_cmolc_dm3": "8.00",
                "prnt_pct": "80.00",
                "area_ha": "50.00",
            },
            "semeadura": {
                "populacao_desejada_plantas_ha": "280000",
                "espacamento_linhas_m": "0.45",
                "germinacao_pct": "90.00",
                "pureza_pct": "98.00",
                "pms_gramas": "150.00",
                "area_ha": "50.00",
            },
            "calibracao": {
                "vazao_bico_l_min": "0.80",
                "velocidade_km_h": "6.00",
                "espacamento_bicos_m": "0.50",
                "volume_tanque_l": "2000.00",
                "area_ha": "50.01",
            },
            "conversao": {
                "categoria": "area",
                "valor": "10.125",
                "unidade_origem": "alqueire_paulista",
            },
            "competencia": "2027-01",
        },
        # V2 <= V1 (zero calagem) + sementes por metro linear + massa
        {
            "calagem": {
                "metodo": "saturacao_bases",
                "v1_pct": "65.00",
                "v2_pct": "60.00",
                "ctc_cmolc_dm3": "10.00",
                "prnt_pct": "85.00",
                "area_ha": "12.345",
            },
            "semeadura": {
                "sementes_por_metro_linear": "14.5",
                "espacamento_linhas_m": "0.50",
                "germinacao_pct": "88.5",
                "pureza_pct": "97.25",
                "pms_gramas": "165.125",
                "area_ha": "3.125",
            },
            "conversao": {
                "categoria": "massa",
                "valor": "125.75",
                "unidade_origem": "saca_60kg",
            },
            "competencia": "2026-12",
        },
        # Al3+ / Ca+Mg com defaults TOML
        {
            "calagem": {
                "metodo": "aluminio_ca_mg",
                "al_cmolc_dm3": "1.20",
                "ca_mg_cmolc_dm3": "1.00",
                "prnt_pct": "80.00",
                "area_ha": "10.00",
            },
            "competencia": "2026-12",
        },
        # Al3+ / Ca+Mg custom + zero + sub-centavo
        {
            "calagem": {
                "metodo": "aluminio_ca_mg",
                "al_cmolc_dm3": "0.00",
                "ca_mg_cmolc_dm3": "3.50",
                "y_fator": "2.5",
                "x_meta_ca_mg": "2",
                "prnt_pct": "100.00",
            },
            "calibracao": {
                "vazao_bico_l_min": "0.001",
                "velocidade_km_h": "30.00",
                "espacamento_bicos_m": "2.00",
                "volume_tanque_l": "500.00",
                "area_ha": "0.10",
            },
            "conversao": {
                "categoria": "area",
                "valor": "1",
                "unidade_origem": "metro_quadrado",
            },
            "competencia": "2027-01",
        },
        # Sub-centavo (0.001 / 0.00001) em todos os campos de saída quantizados
        {
            "calagem": {
                "metodo": "aluminio_ca_mg",
                "al_cmolc_dm3": "1.00",
                "ca_mg_cmolc_dm3": "1.00",
                "y_fator": "0.001",
                "x_meta_ca_mg": "0.001",
                "prnt_pct": "0.001",
                "area_ha": "0.00001",
            },
            "semeadura": {
                "populacao_desejada_plantas_ha": "1000",
                "espacamento_linhas_m": "1.00",
                "germinacao_pct": "100",
                "pureza_pct": "100",
                "pms_gramas": "100",
                "area_ha": "0.00001",
            },
            "calibracao": {
                "vazao_bico_l_min": "0.80",
                "velocidade_km_h": "6.00",
                "espacamento_bicos_m": "0.50",
                "volume_tanque_l": "0.001",
                "area_ha": "0.00001",
            },
            "competencia": "2027-01",
        },
    ]
    js_outputs = _run_node(
        """
        import fs from "node:fs";
        import { calcularCampoUtil } from "./web/js/campo-util.js";
        const payload = JSON.parse(fs.readFileSync(0, "utf8"));
        const params = JSON.parse(fs.readFileSync("./web/data/params.json", "utf8"));
        const out = payload.cases.map((c) => calcularCampoUtil(c, params));
        console.log(JSON.stringify(out));
        """,
        {"cases": cases},
    )
    for case, js_out in zip(cases, js_outputs, strict=True):
        py_out = calcular_campo_util(CampoUtilInput.model_validate(case)).model_dump(mode="json")
        assert js_out == py_out


def test_campo_util_js_strict_validation_and_anti_receituario() -> None:
    base_cal: dict[str, Any] = {
        "calibracao": {
            "vazao_bico_l_min": "0.80",
            "velocidade_km_h": "6.00",
            "espacamento_bicos_m": "0.50",
        }
    }
    invalid_cases: list[tuple[str, dict[str, Any]]] = [
        ("empty", {}),
        (
            "float_val",
            {"conversao": {"categoria": "massa", "valor": 1.5, "unidade_origem": "arroba"}},
        ),
        (
            "cross_area_massa",
            {"conversao": {"categoria": "area", "valor": "1", "unidade_origem": "arroba"}},
        ),
        (
            "cross_massa_area",
            {"conversao": {"categoria": "massa", "valor": "1", "unidade_origem": "hectare"}},
        ),
        (
            "both_semeadura",
            {
                "semeadura": {
                    "populacao_desejada_plantas_ha": "280000",
                    "sementes_por_metro_linear": "14",
                    "espacamento_linhas_m": "0.50",
                    "germinacao_pct": "90",
                    "pureza_pct": "98",
                    "pms_gramas": "150",
                }
            },
        ),
        ("extra", {**base_cal, "extra": "x"}),
        ("defensivo", {**base_cal, "defensivo": "x"}),
        ("agrotoxico", {**base_cal, "agrotoxico": "x"}),
        ("agrotóxico", {**base_cal, "agrotóxico": "x"}),
        ("principio_ativo", {**base_cal, "principio_ativo": "x"}),
        ("ingrediente_ativo", {**base_cal, "ingrediente_ativo": "x"}),
        ("receita_agronomica", {**base_cal, "receita_agronomica": "x"}),
        ("receituario", {**base_cal, "receituario": "x"}),
        ("produto_comercial", {**base_cal, "produto_comercial": "x"}),
        ("marca_comercial", {**base_cal, "marca_comercial": "x"}),
        ("dose_produto", {**base_cal, "dose_produto": "x"}),
        ("dose_ia", {**base_cal, "dose_ia": "x"}),
        ("laudo_pdf", {**base_cal, "laudo_pdf": "x"}),
        ("nome_comercial", {**base_cal, "nome_comercial": "x"}),
        ("calda_receita", {**base_cal, "calda_receita": "x"}),
        ("herbicida", {**base_cal, "herbicida": "x"}),
        ("inseticida", {**base_cal, "inseticida": "x"}),
        ("fungicida", {**base_cal, "fungicida": "x"}),
        ("cpf", {**base_cal, "cpf": "123.456.789-01"}),
        (
            "tanques_overflow_safe_int",
            {
                "calibracao": {
                    "vazao_bico_l_min": "200",
                    "velocidade_km_h": "0.000001",
                    "espacamento_bicos_m": "0.000001",
                    "volume_tanque_l": "0.01",
                    "area_ha": "10000000",
                }
            },
        ),
    ]
    results = _run_node(
        """
        import fs from "node:fs";
        import { calcularCampoUtil } from "./web/js/campo-util.js";
        const payload = JSON.parse(fs.readFileSync(0, "utf8"));
        const params = JSON.parse(fs.readFileSync("./web/data/params.json", "utf8"));
        const out = {};
        for (const [name, inp] of payload.cases) {
          try {
            calcularCampoUtil(inp, params);
            out[name] = { rejected: false };
          } catch (err) {
            out[name] = { rejected: true, msg: String(err?.message ?? err) };
          }
        }
        console.log(JSON.stringify(out));
        """,
        {"cases": invalid_cases},
    )
    for name, _ in invalid_cases:
        assert results[name]["rejected"] is True, f"JS deveria ter rejeitado '{name}'"


# ---------------------------------------------------------------------------
# 19. energia-irrigacao
# ---------------------------------------------------------------------------
def test_parity_energia_irrigacao_full_output() -> None:
    cases: list[dict[str, Any]] = [
        {
            "potencia_valor": "10",
            "unidade_potencia": "cv",
            "rendimento_motor_pct": "85.00",
            "horas_diarias_totais": "8.50",
            "regiao_tarifaria": "nordeste_mg_poligono",
            "grupo_tarifario": "grupo_b",
            "investimento_automacao_brl": "2577.20",
            "competencia": "2026-12",
        },
        {
            "potencia_valor": "25.5",
            "unidade_potencia": "kw",
            "rendimento_motor_pct": "92.50",
            "horas_diarias_totais": "12",
            "horas_diarias_beneficio": "10.5",
            "dias_mes": 31,
            "tarifa_brl_kwh": "0.7845",
            "atividade": "aquicultura",
            "regiao_tarifaria": "norte_centro_oeste_mg_demais",
            "grupo_tarifario": "grupo_a",
            "investimento_automacao_brl": "15000.00",
            "classe_rural_ativa": True,
            "possui_licenca_ambiental": True,
            "possui_outorga_agua": True,
            "medicao_separada_ou_programada": True,
            "inclui_carregamento_bateria_bess": True,
            "competencia": "2027-01",
        },
        {
            "potencia_valor": "15",
            "unidade_potencia": "cv",
            "horas_diarias_totais": "6",
            "horas_diarias_beneficio": "8",
            "tarifa_brl_kwh": "0.65",
            "regiao_tarifaria": "demais_regioes",
            "grupo_tarifario": "grupo_a",
            "dispensa_licenca_ou_outorga": True,
            "competencia": "2027-01",
        },
        {
            "potencia_valor": "5",
            "unidade_potencia": "kw",
            "horas_diarias_totais": "4",
            "tarifa_brl_kwh": "0",
            "investimento_automacao_brl": "500.00",
            "competencia": "2026-12",
        },
        {
            "potencia_valor": "10",
            "unidade_potencia": "kw",
            "horas_diarias_totais": "10",
            "horas_diarias_beneficio": "8.5001",
            "tarifa_brl_kwh": "1.00",
            "investimento_automacao_brl": "0",
            "competencia": "2027-01",
        },
        {
            "potencia_valor": "100000",
            "unidade_potencia": "cv",
            "rendimento_motor_pct": "1",
            "horas_diarias_totais": "24",
            "horas_diarias_beneficio": "8.50",
            "dias_mes": 31,
            "tarifa_brl_kwh": "20",
            "regiao_tarifaria": "nordeste_mg_poligono",
            "grupo_tarifario": "grupo_a",
            "investimento_automacao_brl": "0.004",
            "competencia": "2027-01",
        },
        {
            "potencia_valor": "10",
            "unidade_potencia": "kw",
            "horas_diarias_totais": "8.50",
            "tarifa_brl_kwh": "1.00",
            "investimento_automacao_brl": "0.005",
            "competencia": "2027-01",
        },
    ]
    js_outputs = _run_node(
        """
        import fs from "node:fs";
        import { calcularEnergiaIrrigacao } from "./web/js/energia-irrigacao.js";
        const payload = JSON.parse(fs.readFileSync(0, "utf8"));
        const params = JSON.parse(fs.readFileSync("./web/data/params.json", "utf8"));
        console.log(JSON.stringify(payload.cases.map((c) => calcularEnergiaIrrigacao(c, params))));
        """,
        {"cases": cases},
    )
    for case, js_out in zip(cases, js_outputs, strict=True):
        py_out = calcular_energia_irrigacao(EnergiaIrrigacaoInput.model_validate(case)).model_dump(
            mode="json"
        )
        assert js_out == py_out


def test_energia_irrigacao_js_strict_validation() -> None:
    base: dict[str, Any] = {"potencia_valor": "10", "horas_diarias_totais": "8"}
    invalid_cases: list[tuple[str, dict[str, Any]]] = [
        ("float_pot", {**base, "potencia_valor": 10.5}),
        ("bool_dias", {**base, "dias_mes": True}),
        ("str_dias", {**base, "dias_mes": "30"}),
        ("bool_flag", {**base, "classe_rural_ativa": "true"}),
        ("extra", {**base, "extra": "x"}),
        ("unidade_consumidora", {**base, "unidade_consumidora": "12345"}),
        ("numero_uc", {**base, "numero_uc": "12345"}),
        ("codigo_instalacao", {**base, "codigo_instalacao": "12345"}),
        ("numero_medidor", {**base, "numero_medidor": "12345"}),
        ("fatura_pdf", {**base, "fatura_pdf": "x.pdf"}),
    ]
    results = _run_node(
        """
        import fs from "node:fs";
        import { calcularEnergiaIrrigacao } from "./web/js/energia-irrigacao.js";
        const payload = JSON.parse(fs.readFileSync(0, "utf8"));
        const params = JSON.parse(fs.readFileSync("./web/data/params.json", "utf8"));
        const out = {};
        for (const [name, inp] of payload.cases) {
          try {
            calcularEnergiaIrrigacao(inp, params);
            out[name] = { rejected: false };
          } catch {
            out[name] = { rejected: true };
          }
        }
        console.log(JSON.stringify(out));
        """,
        {"cases": invalid_cases},
    )
    for name, _ in invalid_cases:
        assert results[name]["rejected"] is True, f"JS deveria ter rejeitado '{name}'"


# ---------------------------------------------------------------------------
# 20. delta-t-clima
# ---------------------------------------------------------------------------
def test_parity_delta_t_clima_full_output() -> None:
    cases: list[dict[str, Any]] = [
        {
            "temperatura_c": "25",
            "umidade_relativa_pct": "60",
            "vento_kmh": "6",
            "competencia": "2026-12",
        },
        {
            "temperatura_c": "15",
            "umidade_relativa_pct": "82.49",
            "vento_kmh": "6",
            "competencia": "2026-12",
        },
        {
            "temperatura_c": "15",
            "umidade_relativa_pct": "82.40",
            "vento_kmh": "6",
            "competencia": "2026-12",
        },
        {
            "temperatura_c": "15",
            "umidade_relativa_pct": "29.65",
            "vento_kmh": "6",
            "competencia": "2026-12",
        },
        {
            "temperatura_c": "15",
            "umidade_relativa_pct": "29.57",
            "vento_kmh": "6",
            "competencia": "2026-12",
        },
        {
            "temperatura_c": "15",
            "umidade_relativa_pct": "15.43",
            "vento_kmh": "6",
            "competencia": "2026-12",
        },
        {
            "temperatura_c": "15",
            "umidade_relativa_pct": "15.36",
            "vento_kmh": "6",
            "competencia": "2026-12",
        },
        {
            "temperatura_c": "25",
            "umidade_relativa_pct": "60",
            "vento_kmh": "2.99",
            "competencia": "2026-12",
        },
        {
            "temperatura_c": "25",
            "umidade_relativa_pct": "60",
            "vento_kmh": "3.00",
            "competencia": "2026-12",
        },
        {
            "temperatura_c": "25",
            "umidade_relativa_pct": "60",
            "vento_kmh": "10.00",
            "competencia": "2026-12",
        },
        {
            "temperatura_c": "25",
            "umidade_relativa_pct": "60",
            "vento_kmh": "10.01",
            "competencia": "2026-12",
        },
        {
            "temperatura_c": "25",
            "umidade_relativa_pct": "60",
            "vento_kmh": "15.00",
            "competencia": "2026-12",
        },
        {
            "temperatura_c": "25",
            "umidade_relativa_pct": "60",
            "vento_kmh": "15.01",
            "competencia": "2026-12",
        },
        {
            "temperatura_c": "25",
            "umidade_relativa_pct": "60",
            "vento_kmh": "6",
            "precipitacao_mm_h": "0.09",
            "competencia": "2026-12",
        },
        {
            "temperatura_c": "25",
            "umidade_relativa_pct": "60",
            "vento_kmh": "6",
            "precipitacao_mm_h": "0.10",
            "competencia": "2026-12",
        },
        {
            "temperatura_c": "-20",
            "umidade_relativa_pct": "99",
            "vento_kmh": "6",
            "competencia": "2027-01",
        },
        {
            "temperatura_c": "25",
            "umidade_relativa_pct": "100",
            "vento_kmh": "6",
            "competencia": "2027-01",
        },
        {
            "temperatura_c": "55",
            "umidade_relativa_pct": "30",
            "vento_kmh": "6",
            "competencia": "2027-01",
        },
        {
            "temperatura_c": "20",
            "umidade_relativa_pct": "2",
            "vento_kmh": "20",
            "competencia": "2027-01",
        },
        {
            "temperatura_c": "24,50",
            "umidade_relativa_pct": "55,00",
            "vento_kmh": "7,50",
            "precipitacao_mm_h": "0,00",
            "competencia": "2026-12",
        },
    ]
    js_outputs = _run_node(
        """
        import fs from "node:fs";
        import { calcularDeltaTClima } from "./web/js/delta-t-clima.js";
        const payload = JSON.parse(fs.readFileSync(0, "utf8"));
        const params = JSON.parse(fs.readFileSync("./web/data/params.json", "utf8"));
        console.log(JSON.stringify(payload.cases.map((c) => calcularDeltaTClima(c, params))));
        """,
        {"cases": cases},
    )
    for case, js_out in zip(cases, js_outputs, strict=True):
        py_out = calcular_delta_t_clima(DeltaTClimaInput.model_validate(case)).model_dump(
            mode="json"
        )
        assert js_out == py_out


def test_parity_delta_t_clima_serie() -> None:
    pontos = [
        {
            "time": "2026-12-26T05:00",
            "temperature_2m": "22",
            "relative_humidity_2m": "65",
            "wind_speed_10m": "5",
            "precipitation": "0",
        },
        {
            "time": "2026-12-26T06:00",
            "temperature_2m": "24",
            "relative_humidity_2m": "58",
            "wind_speed_10m": "6",
            "precipitation": "0",
        },
        {
            "time": "2026-12-26T07:00",
            "temperature_2m": "30",
            "relative_humidity_2m": "35",
            "wind_speed_10m": "12",
            "precipitation": "0",
        },
        {
            "time": "2026-12-26T08:00",
            "temperature_2m": "25",
            "relative_humidity_2m": "60",
            "wind_speed_10m": "6",
            "precipitation": "0.10",
        },
    ]
    js_out = _run_node(
        """
        import fs from "node:fs";
        import { classificarSerieDeltaT } from "./web/js/delta-t-clima.js";
        const payload = JSON.parse(fs.readFileSync(0, "utf8"));
        const params = JSON.parse(fs.readFileSync("./web/data/params.json", "utf8"));
        console.log(JSON.stringify(classificarSerieDeltaT(payload.pontos, params, "2026-12")));
        """,
        {"pontos": pontos},
    )
    py_out = classificar_serie_delta_t(
        [DeltaTHoraInput.model_validate(pt) for pt in pontos],
        params_version="2026-12",
    ).model_dump(mode="json")
    assert js_out == py_out


def test_delta_t_clima_js_strict_validation() -> None:
    base: dict[str, Any] = {"temperatura_c": "25", "umidade_relativa_pct": "60", "vento_kmh": "6"}
    invalid_cases: list[tuple[str, dict[str, Any]]] = [
        ("float_temp", {**base, "temperatura_c": 25.5}),
        ("bool_rh", {**base, "umidade_relativa_pct": True}),
        ("extra", {**base, "extra": "x"}),
        ("lat", {**base, "lat": "-12.54"}),
        ("lon", {**base, "lon": "-55.72"}),
        ("latitude", {**base, "latitude": "-12.54"}),
        ("longitude", {**base, "longitude": "-55.72"}),
        ("defensivo", {**base, "defensivo": "herbicida"}),
        ("receituario_agronomico", {**base, "receituario_agronomico": "123"}),
    ]
    results = _run_node(
        """
        import fs from "node:fs";
        import { calcularDeltaTClima } from "./web/js/delta-t-clima.js";
        const payload = JSON.parse(fs.readFileSync(0, "utf8"));
        const params = JSON.parse(fs.readFileSync("./web/data/params.json", "utf8"));
        const out = {};
        for (const [name, inp] of payload.cases) {
          try {
            calcularDeltaTClima(inp, params);
            out[name] = { rejected: false };
          } catch {
            out[name] = { rejected: true };
          }
        }
        console.log(JSON.stringify(out));
        """,
        {"cases": invalid_cases},
    )
    for name, _ in invalid_cases:
        assert results[name]["rejected"] is True, f"JS deveria ter rejeitado '{name}'"
