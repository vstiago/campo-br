"""Testes determinísticos do módulo Terra, ITR, Módulos Fiscais e Código Florestal."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from campo_br.core.citations import AVISO_LEGAL_CAMPO
from campo_br.models import TerraItrInput, TerraItrResult
from campo_br.params import load_params
from campo_br.rules import calcular_terra_itr

# Códigos IBGE reais verificados no catálogo municipios-agro.json.gz
IBGE_RIO_BRANCO_AC = 1200401  # MF=70, Amazônia, AMZ Legal=True, AMZ Ocidental (100 ha)
IBGE_BELEM_PA = 1501402  # MF=5, Amazônia, AMZ Legal=True, AMZ Oriental (50 ha)
IBGE_AFONSO_CUNHA_MA = 2100105  # MF=70, Cerrado, AMZ Legal=False, Semiárido=False (30 ha)
IBGE_IMPERATRIZ_MA = 2105302  # MF=75, Cerrado, AMZ Legal=True, AMZ Oriental (50 ha)
IBGE_FERNANDO_NORONHA_PE = 2605459  # MF=5, distrito_estadual_ref_fallback
IBGE_PETROLINA_PE = 2611101  # MF=55, Caatinga, Semiárido=True (50 ha proxy)
IBGE_AGUAS_STA_BARBARA_SP = 3500550  # MF=30, Cerrado, Demais regiões (30 ha)
IBGE_LAGOA_MIRIM_RS = 4300001  # MF=25, area_operacional_ibge_fallback
IBGE_LAGOA_PATOS_RS = 4300002  # MF=25, area_operacional_ibge_fallback
IBGE_CORUMBA_MS = 5003207  # MF=110, Pantanal, AMZ Legal=False (100 ha proxy)
IBGE_DOURADOS_MS = 5003702  # MF=30, Cerrado, AMZ Legal=False (30 ha)
IBGE_ALTA_FLORESTA_MT = 5100250  # MF=100, Amazônia, AMZ Legal=True (50 ha)
IBGE_BOA_ESPERANCA_MT = 5101837  # MF=90, incra_parent_municipality_fallback
IBGE_POCONE_MT = 5106505  # MF=80, Pantanal, AMZ Legal=True (100 ha proxy)
IBGE_SORRISO_MT = 5107925  # MF=90, Cerrado, AMZ Legal=True (50 ha)


@pytest.mark.parametrize(
    ("area_ha", "expected_porte", "expected_art67"),
    [
        ("29.99", "minifundio", True),
        ("30.00", "pequena", True),
        ("30.01", "pequena", True),
        ("120.00", "pequena", True),
        ("120.01", "media", False),
        ("120.30", "media", False),
        ("450.00", "media", False),
        ("450.01", "grande", False),
    ],
)
def test_modulos_fiscais_porte_and_art67_boundaries(
    area_ha: str,
    expected_porte: str,
    expected_art67: bool,
) -> None:
    # Águas de Santa Bárbara/SP: MF = 30 ha
    res = calcular_terra_itr(
        TerraItrInput(code_muni=IBGE_AGUAS_STA_BARBARA_SP, area_total_ha=Decimal(area_ha))
    )
    assert isinstance(res, TerraItrResult)
    assert res.mf_ha == Decimal("30")
    assert res.porte_fundiario == expected_porte
    assert res.rl_art67_elegivel is expected_art67
    assert res.rl_marco_temporal_consolidacao == date(2008, 7, 22)
    assert res.versao_parametros == load_params().meta.version
    assert res.provisional is False
    assert res.aviso_legal == AVISO_LEGAL_CAMPO


def test_mf_exact_division_display_does_not_mask_boundary() -> None:
    # 30.01 / 30 = 1.000333... -> 1.0003 MF (e não 1.00)
    res = calcular_terra_itr(
        TerraItrInput(code_muni=IBGE_AGUAS_STA_BARBARA_SP, area_total_ha=Decimal("30.01"))
    )
    assert res.modulos_fiscais == Decimal("1.0003")
    assert res.porte_fundiario == "pequena"

    # 120.01 / 30 = 4.000333... -> media e fora do art. 67
    res4 = calcular_terra_itr(
        TerraItrInput(code_muni=IBGE_AGUAS_STA_BARBARA_SP, area_total_ha=Decimal("120.01"))
    )
    assert res4.modulos_fiscais == Decimal("4.0003")
    assert res4.porte_fundiario == "media"
    assert res4.rl_art67_elegivel is False

    # Regressão: área muito pequena em município de MF alto (0.005 / 110 -> 0.0000 MF)
    res_tiny = calcular_terra_itr(
        TerraItrInput(code_muni=IBGE_CORUMBA_MS, area_total_ha=Decimal("0.005"))
    )
    assert res_tiny.modulos_fiscais == Decimal("0.0000")
    assert res_tiny.porte_fundiario == "minifundio"
    assert any("Lei nº 4.504/1964" in c.norma for c in res_tiny.citacoes)
    assert any(
        "Lei nº 9.393/1996" in c.norma and "7º" not in c.dispositivo for c in res_tiny.citacoes
    )


@pytest.mark.parametrize(
    ("code_muni", "area_ha", "expected_regiao", "expected_limite", "expected_imune"),
    [
        # Demais regiões: 30 ha
        (IBGE_AGUAS_STA_BARBARA_SP, "30.00", "demais_regioes", "30.00", True),
        (IBGE_AGUAS_STA_BARBARA_SP, "30.01", "demais_regioes", "30.00", False),
        # MA fora da Amazônia Legal e fora do Semiárido: 30 ha
        (IBGE_AFONSO_CUNHA_MA, "30.00", "demais_regioes", "30.00", True),
        (IBGE_AFONSO_CUNHA_MA, "30.01", "demais_regioes", "30.00", False),
        # Amazônia Oriental (PA e MA na Amazônia Legal): 50 ha
        (IBGE_BELEM_PA, "50.00", "amazonia_oriental_poligono_secas", "50.00", True),
        (IBGE_BELEM_PA, "50.01", "amazonia_oriental_poligono_secas", "50.00", False),
        (IBGE_IMPERATRIZ_MA, "50.00", "amazonia_oriental_poligono_secas", "50.00", True),
        (IBGE_IMPERATRIZ_MA, "50.01", "amazonia_oriental_poligono_secas", "50.00", False),
        # Polígono das Secas (proxy Semiárido em Petrolina/PE): 50 ha
        (IBGE_PETROLINA_PE, "50.00", "amazonia_oriental_poligono_secas", "50.00", True),
        (IBGE_PETROLINA_PE, "50.01", "amazonia_oriental_poligono_secas", "50.00", False),
        # Amazônia Ocidental (AC): 100 ha
        (IBGE_RIO_BRANCO_AC, "100.00", "amazonia_ocidental_pantanal", "100.00", True),
        (IBGE_RIO_BRANCO_AC, "100.01", "amazonia_ocidental_pantanal", "100.00", False),
        # Pantanal MS e MT: 100 ha
        (IBGE_CORUMBA_MS, "100.00", "amazonia_ocidental_pantanal", "100.00", True),
        (IBGE_CORUMBA_MS, "100.01", "amazonia_ocidental_pantanal", "100.00", False),
        (IBGE_POCONE_MT, "100.00", "amazonia_ocidental_pantanal", "100.00", True),
        (IBGE_POCONE_MT, "100.01", "amazonia_ocidental_pantanal", "100.00", False),
    ],
)
def test_pequena_gleba_regional_boundaries(
    code_muni: int,
    area_ha: str,
    expected_regiao: str,
    expected_limite: str,
    expected_imune: bool,
) -> None:
    res = calcular_terra_itr(TerraItrInput(code_muni=code_muni, area_total_ha=Decimal(area_ha)))
    assert res.pequena_gleba_regiao == expected_regiao
    assert res.pequena_gleba_limite_ha == Decimal(expected_limite)
    assert res.pequena_gleba_imune is expected_imune


def test_pequena_gleba_overrides_and_immunity_disqualifiers() -> None:
    # Override Pantanal False em MS (Corumbá) cai para Demais Regiões (30 ha)
    res_corumba_fora = calcular_terra_itr(
        TerraItrInput(
            code_muni=IBGE_CORUMBA_MS,
            area_total_ha=Decimal("50.00"),
            imovel_no_pantanal=False,
        )
    )
    assert res_corumba_fora.pequena_gleba_limite_ha == Decimal("30.00")
    assert res_corumba_fora.pequena_gleba_imune is False

    # Override Pantanal False em MT (Poconé) cai para Amazônia Oriental (50 ha)
    res_pocone_fora = calcular_terra_itr(
        TerraItrInput(
            code_muni=IBGE_POCONE_MT,
            area_total_ha=Decimal("50.00"),
            imovel_no_pantanal=False,
        )
    )
    assert res_pocone_fora.pequena_gleba_limite_ha == Decimal("50.00")
    assert res_pocone_fora.pequena_gleba_imune is True

    # Override Pantanal True em Dourados/MS eleva para 100 ha
    res_dourados_pantanal = calcular_terra_itr(
        TerraItrInput(
            code_muni=IBGE_DOURADOS_MS,
            area_total_ha=Decimal("80.00"),
            imovel_no_pantanal=True,
        )
    )
    assert res_dourados_pantanal.pequena_gleba_limite_ha == Decimal("100.00")
    assert res_dourados_pantanal.pequena_gleba_imune is True

    # Override Pantanal True fora de MT/MS gera alerta e é ignorado
    res_sp_pantanal = calcular_terra_itr(
        TerraItrInput(
            code_muni=IBGE_AGUAS_STA_BARBARA_SP,
            area_total_ha=Decimal("50.00"),
            imovel_no_pantanal=True,
        )
    )
    assert res_sp_pantanal.pequena_gleba_limite_ha == Decimal("30.00")
    assert any("apenas a MT e MS" in a for a in res_sp_pantanal.alertas)

    # Override Polígono das Secas explícito
    res_secas_true = calcular_terra_itr(
        TerraItrInput(
            code_muni=IBGE_AGUAS_STA_BARBARA_SP,
            area_total_ha=Decimal("45.00"),
            imovel_em_poligono_secas=True,
        )
    )
    assert res_secas_true.pequena_gleba_limite_ha == Decimal("50.00")
    assert res_secas_true.pequena_gleba_imune is True

    res_secas_false = calcular_terra_itr(
        TerraItrInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("45.00"),
            imovel_em_poligono_secas=False,
        )
    )
    assert res_secas_false.pequena_gleba_limite_ha == Decimal("30.00")
    assert res_secas_false.pequena_gleba_imune is False

    # Perda de imunidade por possuir outro imóvel rural
    res_outro = calcular_terra_itr(
        TerraItrInput(
            code_muni=IBGE_AGUAS_STA_BARBARA_SP,
            area_total_ha=Decimal("20.00"),
            vtn_total_brl=Decimal("200000.00"),
            area_utilizada_ha=Decimal("15.00"),
            possui_outro_imovel=True,
        )
    )
    assert res_outro.pequena_gleba_imune is False
    assert res_outro.itr_devido_brl is not None and res_outro.itr_devido_brl > Decimal("0.00")
    assert any("outro imóvel rural" in a for a in res_outro.alertas)

    # Perda de imunidade por não ser explorado pelo proprietário/família
    res_arrendado = calcular_terra_itr(
        TerraItrInput(
            code_muni=IBGE_AGUAS_STA_BARBARA_SP,
            area_total_ha=Decimal("20.00"),
            vtn_total_brl=Decimal("200000.00"),
            area_utilizada_ha=Decimal("15.00"),
            exploracao_proprietario_ou_familia=False,
        )
    )
    assert res_arrendado.pequena_gleba_imune is False
    assert any("proprietário ou família" in a for a in res_arrendado.alertas)


def test_reserva_legal_amazonia_floresta_cerrado_fora_and_deficit() -> None:
    # Alta Floresta/MT (bioma Amazônia na Amazônia Legal) -> 80%
    res_floresta = calcular_terra_itr(
        TerraItrInput(code_muni=IBGE_ALTA_FLORESTA_MT, area_total_ha=Decimal("100.00"))
    )
    assert res_floresta.rl_percentual_obrigatorio == Decimal("80.00")
    assert res_floresta.rl_area_obrigatoria_ha == Decimal("80.00")
    assert res_floresta.rl_art67_elegivel is True
    assert any(c.dispositivo == "Art. 67" for c in res_floresta.citacoes)

    # Sorriso/MT (bioma Cerrado na Amazônia Legal) -> 35% com fallback, override para 80%
    res_cerrado = calcular_terra_itr(
        TerraItrInput(
            code_muni=IBGE_SORRISO_MT,
            area_total_ha=Decimal("200.00"),
            area_rl_existente_ha=Decimal("50.00"),
        )
    )
    assert res_cerrado.rl_percentual_obrigatorio == Decimal("35.00")
    assert res_cerrado.rl_area_obrigatoria_ha == Decimal("70.00")
    assert res_cerrado.rl_deficit_ha == Decimal("20.00")
    assert res_cerrado.rl_excedente_ha == Decimal("0.00")
    assert res_cerrado.rl_art67_elegivel is True  # 200 <= 4 * 90 = 360
    assert any("art. 67" in a.lower() for a in res_cerrado.alertas)

    res_override_floresta = calcular_terra_itr(
        TerraItrInput(
            code_muni=IBGE_SORRISO_MT,
            area_total_ha=Decimal("500.00"),
            vegetacao_floresta_amazonia=True,
            area_rl_existente_ha=Decimal("420.00"),
        )
    )
    assert res_override_floresta.rl_percentual_obrigatorio == Decimal("80.00")
    assert res_override_floresta.rl_area_obrigatoria_ha == Decimal("400.00")
    assert res_override_floresta.rl_deficit_ha == Decimal("0.00")
    assert res_override_floresta.rl_excedente_ha == Decimal("20.00")
    assert res_override_floresta.rl_art67_elegivel is False  # 500 > 360

    # Poconé/MT (bioma Pantanal na Amazônia Legal) -> fallback conservador 35% + alerta
    res_pocone = calcular_terra_itr(
        TerraItrInput(code_muni=IBGE_POCONE_MT, area_total_ha=Decimal("100.00"))
    )
    assert res_pocone.rl_percentual_obrigatorio == Decimal("35.00")
    assert any("Pantanal" in a and "art. 12" in a for a in res_pocone.alertas)

    # Fora da Amazônia Legal -> 20% mesmo se passar vegetacao_floresta_amazonia
    res_fora = calcular_terra_itr(
        TerraItrInput(
            code_muni=IBGE_DOURADOS_MS,
            area_total_ha=Decimal("100.00"),
            vegetacao_floresta_amazonia=True,
        )
    )
    assert res_fora.rl_percentual_obrigatorio == Decimal("20.00")
    assert res_fora.rl_area_obrigatoria_ha == Decimal("20.00")
    assert any("fora da Amazônia Legal" in a for a in res_fora.alertas)


def test_classic_itr_example_exact_decimal() -> None:
    # 400 ha, VTN R$ 4M, 80 ha APP/RL, 240 ha utilizados
    # -> AT 320 ha, VTNt R$ 3,2M, GU 75%, alíquota 0,60%, ITR R$ 19.200,00
    payload = TerraItrInput.model_validate(
        {
            "code_muni": IBGE_AGUAS_STA_BARBARA_SP,
            "area_total_ha": "400",
            "vtn_total_brl": "R$ 4.000.000,00",
            "area_app_rl_protegida_ha": "80",
            "area_utilizada_ha": "240",
        }
    )
    res = calcular_terra_itr(payload)
    assert res.area_tributavel_ha == Decimal("320")
    assert res.area_aproveitavel_ha == Decimal("320")
    assert res.vtnt_brl == Decimal("3200000.00")
    assert res.grau_utilizacao_pct == Decimal("75.00")
    assert res.aliquota_itr_pct == Decimal("0.60")
    assert res.itr_bruto_brl == Decimal("19200.00")
    assert res.itr_devido_brl == Decimal("19200.00")
    assert res.itr_minimo_aplicado is False


def test_itr_optional_vtn_and_minimum_tax_and_zero_cases() -> None:
    # Consulta sem VTN mantém cálculo de GU e alíquota, mas valores monetários ficam None
    res_no_vtn = calcular_terra_itr(
        TerraItrInput(
            code_muni=IBGE_AGUAS_STA_BARBARA_SP,
            area_total_ha=Decimal("400"),
            area_app_rl_protegida_ha=Decimal("80"),
            area_utilizada_ha=Decimal("240"),
        )
    )
    assert res_no_vtn.vtnt_brl is None
    assert res_no_vtn.itr_bruto_brl is None
    assert res_no_vtn.itr_devido_brl is None
    assert res_no_vtn.grau_utilizacao_pct == Decimal("75.00")
    assert res_no_vtn.aliquota_itr_pct == Decimal("0.60")

    # Imposto mínimo de R$ 10,00 quando não imune e itr_bruto entre R$ 0,01 e R$ 9,99
    # 100 ha, VTN R$ 10.000, GU = 100% -> alíquota 0,07% -> ITR bruto R$ 7,00 -> devido R$ 10,00
    res_min = calcular_terra_itr(
        TerraItrInput(
            code_muni=IBGE_AGUAS_STA_BARBARA_SP,
            area_total_ha=Decimal("100"),
            vtn_total_brl=Decimal("10000.00"),
            area_utilizada_ha=Decimal("100"),
        )
    )
    assert res_min.itr_bruto_brl == Decimal("7.00")
    assert res_min.itr_devido_brl == Decimal("10.00")
    assert res_min.itr_minimo_aplicado is True
    assert any("R$ 10,00" in a and "art. 11, § 2º" in a for a in res_min.alertas)
    assert not any("art. 7º" in a for a in res_min.alertas)

    # Pequena gleba imune com VTN alto resulta em ITR devido R$ 0,00 (mesmo com bruto > 0)
    res_imune = calcular_terra_itr(
        TerraItrInput(
            code_muni=IBGE_AGUAS_STA_BARBARA_SP,
            area_total_ha=Decimal("30"),
            vtn_total_brl=Decimal("1000000.00"),
            area_utilizada_ha=Decimal("30"),
        )
    )
    assert res_imune.pequena_gleba_imune is True
    assert res_imune.itr_bruto_brl == Decimal("300.00")
    assert res_imune.itr_devido_brl == Decimal("0.00")
    assert res_imune.itr_minimo_aplicado is False

    # VTN = 0 -> ITR = 0,00 (não aplica mínimo)
    res_vtn_zero = calcular_terra_itr(
        TerraItrInput(
            code_muni=IBGE_AGUAS_STA_BARBARA_SP,
            area_total_ha=Decimal("100"),
            vtn_total_brl=Decimal("0.00"),
            area_utilizada_ha=Decimal("50"),
        )
    )
    assert res_vtn_zero.vtnt_brl == Decimal("0.00")
    assert res_vtn_zero.itr_bruto_brl == Decimal("0.00")
    assert res_vtn_zero.itr_devido_brl == Decimal("0.00")
    assert res_vtn_zero.itr_minimo_aplicado is False

    # 100% APP/RL -> area_tributavel = 0, area_aproveitavel = 0, GU = 100%, VTNt = 0, ITR = 0
    res_all_app = calcular_terra_itr(
        TerraItrInput(
            code_muni=IBGE_AGUAS_STA_BARBARA_SP,
            area_total_ha=Decimal("200"),
            vtn_total_brl=Decimal("2000000.00"),
            area_app_rl_protegida_ha=Decimal("200"),
        )
    )
    assert res_all_app.area_tributavel_ha == Decimal("0")
    assert res_all_app.area_aproveitavel_ha == Decimal("0")
    assert res_all_app.grau_utilizacao_pct == Decimal("100.00")
    assert res_all_app.aliquota_itr_pct == Decimal("0.07")
    assert res_all_app.vtnt_brl == Decimal("0.00")
    assert res_all_app.itr_bruto_brl == Decimal("0.00")
    assert res_all_app.itr_devido_brl == Decimal("0.00")
    assert any("100% da área total" in a and "art. 11, § 1º" in a for a in res_all_app.alertas)

    # area_tributavel > 0, mas area_aproveitavel == 0 (tudo em benfeitorias/outras)
    res_all_outras = calcular_terra_itr(
        TerraItrInput(
            code_muni=IBGE_AGUAS_STA_BARBARA_SP,
            area_total_ha=Decimal("100"),
            vtn_total_brl=Decimal("1000000.00"),
            area_app_rl_protegida_ha=Decimal("20"),
            area_outras_nao_tributaveis_ha=Decimal("80"),
        )
    )
    assert res_all_outras.area_tributavel_ha == Decimal("80")
    assert res_all_outras.area_aproveitavel_ha == Decimal("0")
    assert res_all_outras.grau_utilizacao_pct == Decimal("100.00")
    assert res_all_outras.aliquota_itr_pct == Decimal("0.07")
    assert res_all_outras.vtnt_brl == Decimal("800000.00")
    assert res_all_outras.itr_bruto_brl == Decimal("560.00")
    assert res_all_outras.itr_devido_brl == Decimal("560.00")
    assert any(
        "Área aproveitável igual a 0 ha" in a and "art. 11, § 1º" in a
        for a in res_all_outras.alertas
    )
    assert any("benfeitorias" in a for a in res_all_outras.alertas)


@pytest.mark.parametrize(
    ("area_utilizada", "expected_gu", "expected_aliquota"),
    [
        ("80.01", "80.01", "0.07"),
        ("80.00", "80.00", "0.40"),
        ("65.01", "65.01", "0.40"),
        ("65.00", "65.00", "0.80"),
        ("50.01", "50.01", "0.80"),
        ("50.00", "50.00", "1.40"),
        ("30.01", "30.01", "1.40"),
        ("30.00", "30.00", "2.00"),
        ("0.00", "0.00", "2.00"),
    ],
)
def test_itr_gu_column_boundaries(
    area_utilizada: str,
    expected_gu: str,
    expected_aliquota: str,
) -> None:
    # Faixa 50 < area <= 200 ha (100 ha)
    res = calcular_terra_itr(
        TerraItrInput(
            code_muni=IBGE_AGUAS_STA_BARBARA_SP,
            area_total_ha=Decimal("100"),
            area_utilizada_ha=Decimal(area_utilizada),
        )
    )
    assert res.grau_utilizacao_pct == Decimal(expected_gu)
    assert res.aliquota_itr_pct == Decimal(expected_aliquota)


@pytest.mark.parametrize(
    ("area_total", "expected_aliquota_gu_0"),
    [
        ("50.00", "1.00"),
        ("50.01", "2.00"),
        ("200.00", "2.00"),
        ("200.01", "3.30"),
        ("500.00", "3.30"),
        ("500.01", "4.70"),
        ("1000.00", "4.70"),
        ("1000.01", "8.60"),
        ("5000.00", "8.60"),
        ("5000.01", "20.00"),
    ],
)
def test_itr_area_row_boundaries(area_total: str, expected_aliquota_gu_0: str) -> None:
    res = calcular_terra_itr(
        TerraItrInput(
            code_muni=IBGE_AGUAS_STA_BARBARA_SP,
            area_total_ha=Decimal(area_total),
            area_utilizada_ha=Decimal("0"),
        )
    )
    assert res.aliquota_itr_pct == Decimal(expected_aliquota_gu_0)


def test_mf_source_fallbacks_emit_explicit_alerts() -> None:
    # 4300001 Lagoa Mirim e 4300002 Lagoa dos Patos
    for code in (IBGE_LAGOA_MIRIM_RS, IBGE_LAGOA_PATOS_RS):
        res = calcular_terra_itr(TerraItrInput(code_muni=code, area_total_ha=Decimal("50")))
        assert res.mf_source == "area_operacional_ibge_fallback"
        assert any(
            "corpo hídrico operacional do IBGE" in a and "sem imóveis rurais" in a
            for a in res.alertas
        )

    # 2605459 Fernando de Noronha
    res_fn = calcular_terra_itr(
        TerraItrInput(code_muni=IBGE_FERNANDO_NORONHA_PE, area_total_ha=Decimal("10"))
    )
    assert res_fn.mf_source == "distrito_estadual_ref_fallback"
    assert any("Distrito Estadual" in a and "ADCT" in a for a in res_fn.alertas)
    assert any("ADCT" in c.norma and c.dispositivo == "Art. 15" for c in res_fn.citacoes)

    # 5101837 Boa Esperança do Norte/MT
    res_ben = calcular_terra_itr(
        TerraItrInput(code_muni=IBGE_BOA_ESPERANCA_MT, area_total_ha=Decimal("180"))
    )
    assert res_ben.mf_source == "incra_parent_municipality_fallback"
    assert any("municípios de origem" in a and "Sorriso" in a for a in res_ben.alertas)
    assert any("transição Cerrado/Amazônia" in a for a in res_ben.alertas)


def test_uses_injected_toml_params_without_hardcode() -> None:
    base = load_params("2026-12")
    custom_itr = base.itr.model_copy(
        update={
            "pequena_gleba_demais_regioes_ha": Decimal("20.00"),
            "imposto_minimo": Decimal("50.00"),
        }
    )
    custom_cf = base.codigo_florestal.model_copy(
        update={
            "rl_demais_regioes_pct": Decimal("25.00"),
            "art67_max_modulos_fiscais": Decimal("2.0"),
        }
    )
    custom_params = base.model_copy(update={"itr": custom_itr, "codigo_florestal": custom_cf})

    res = calcular_terra_itr(
        TerraItrInput(
            code_muni=IBGE_AGUAS_STA_BARBARA_SP,  # MF = 30
            area_total_ha=Decimal("25.00"),  # > 20 custom gleba, <= 60 custom art67
            vtn_total_brl=Decimal("100000.00"),
            area_utilizada_ha=Decimal("25.00"),  # GU 100%, alíq 0,03%, bruto R$ 30 -> min R$ 50
        ),
        params=custom_params,
    )
    assert res.pequena_gleba_limite_ha == Decimal("20.00")
    assert res.pequena_gleba_imune is False
    assert res.rl_percentual_obrigatorio == Decimal("25.00")
    assert res.rl_area_obrigatoria_ha == Decimal("6.25")
    assert res.itr_bruto_brl == Decimal("30.00")
    assert res.itr_devido_brl == Decimal("50.00")
    assert res.itr_minimo_aplicado is True

    # > 2 MF (61 > 60) com art67 customizado em 2 MF
    res_art67 = calcular_terra_itr(
        TerraItrInput(code_muni=IBGE_AGUAS_STA_BARBARA_SP, area_total_ha=Decimal("61.00")),
        params=custom_params,
    )
    assert res_art67.rl_art67_elegivel is False

    # Não permite passar params e version_or_date simultaneamente
    with pytest.raises(ValueError, match="não ambos"):
        calcular_terra_itr(
            TerraItrInput(code_muni=IBGE_AGUAS_STA_BARBARA_SP, area_total_ha=Decimal("50")),
            params=custom_params,
            version_or_date="2027-01",
        )


def test_physical_consistency_validations() -> None:
    with pytest.raises(ValidationError):
        TerraItrInput(code_muni=IBGE_AGUAS_STA_BARBARA_SP, area_total_ha=Decimal("0"))

    with pytest.raises(ValidationError):
        TerraItrInput(code_muni=IBGE_AGUAS_STA_BARBARA_SP, area_total_ha=Decimal("-10"))

    with pytest.raises(ValidationError, match="excede a área total"):
        TerraItrInput(
            code_muni=IBGE_AGUAS_STA_BARBARA_SP,
            area_total_ha=Decimal("100"),
            area_app_rl_protegida_ha=Decimal("70"),
            area_outras_nao_tributaveis_ha=Decimal("31"),
        )

    with pytest.raises(ValidationError, match="excede a área aproveitável"):
        TerraItrInput(
            code_muni=IBGE_AGUAS_STA_BARBARA_SP,
            area_total_ha=Decimal("100"),
            area_app_rl_protegida_ha=Decimal("30"),
            area_outras_nao_tributaveis_ha=Decimal("10"),
            area_utilizada_ha=Decimal("61"),
        )

    with pytest.raises(ValidationError, match="Reserva Legal existente"):
        TerraItrInput(
            code_muni=IBGE_AGUAS_STA_BARBARA_SP,
            area_total_ha=Decimal("100"),
            area_rl_existente_ha=Decimal("101"),
        )


@pytest.mark.parametrize(
    "pii_payload",
    [
        {"cpf": "123.456.789-01"},
        {"cnpj": "12.345.678/0001-95"},
        {"codigo_car": "MT-5107925-1A2B3C4D5E6F78901234567890ABCDEF"},
        {"ccir": "123.456.789.012-3"},
        {"nirf": "1.234.567-8"},
        {"cib": "1234567-8"},
        {"matricula": "45.678"},
        {"latitude": "-12.54321"},
        {"poligono": "POLYGON((-55.72 -12.54, -55.71 -12.54))"},
        {"poligono_imovel": "area_privada"},
        {"proprietario": "Produtor Exemplo"},
        {"nome_proprietario": "Produtor Exemplo"},
        {"extra_desconhecido": "valor"},
    ],
)
def test_zero_pii_and_extra_forbid_rejection(pii_payload: dict[str, Any]) -> None:
    payload: dict[str, Any] = {
        "code_muni": IBGE_AGUAS_STA_BARBARA_SP,
        "area_total_ha": "100",
        **pii_payload,
    }
    with pytest.raises(ValidationError):
        TerraItrInput.model_validate(payload)


def test_rejects_float_and_bool_in_numeric_fields() -> None:
    with pytest.raises(ValidationError, match="float"):
        TerraItrInput.model_validate(
            {"code_muni": IBGE_AGUAS_STA_BARBARA_SP, "area_total_ha": 100.5}
        )
    with pytest.raises(ValidationError, match="booleano"):
        TerraItrInput.model_validate(
            {"code_muni": IBGE_AGUAS_STA_BARBARA_SP, "area_total_ha": True}
        )
    with pytest.raises(ValidationError, match="float"):
        TerraItrInput.model_validate(
            {
                "code_muni": IBGE_AGUAS_STA_BARBARA_SP,
                "area_total_ha": "100",
                "vtn_total_brl": 500000.0,
            }
        )
    with pytest.raises(ValidationError, match="float"):
        TerraItrInput.model_validate({"code_muni": 3500550.0, "area_total_ha": "100"})
    with pytest.raises(ValidationError, match="booleano"):
        TerraItrInput.model_validate({"code_muni": True, "area_total_ha": "100"})
    # Rejeita dígitos Unicode não-ASCII no código IBGE
    with pytest.raises(ValidationError, match="ASCII"):
        TerraItrInput.model_validate({"code_muni": "٣٥٠٠٥٥٠", "area_total_ha": "100"})
    with pytest.raises(ValidationError, match="ASCII"):
        TerraItrInput.model_validate(
            {"code_muni": "\uff13\uff15\uff10\uff10\uff15\uff15\uff10", "area_total_ha": "100"}
        )
    # Aceita string IBGE de 7 dígitos ASCII
    parsed = TerraItrInput.model_validate({"code_muni": "3500550", "area_total_ha": "100"})
    assert parsed.code_muni == IBGE_AGUAS_STA_BARBARA_SP


def test_result_is_immutable_and_accepts_version_2027_01() -> None:
    res = calcular_terra_itr(
        TerraItrInput(code_muni=IBGE_AGUAS_STA_BARBARA_SP, area_total_ha=Decimal("100")),
        version_or_date="2027-01",
    )
    assert res.versao_parametros == "2027-01"
    assert res.provisional is False  # ITR e Código Florestal não são provisórios em 2027-01
    with pytest.raises(ValidationError):
        res.aliquota_itr_pct = Decimal("99.99")


def test_rl_subcent_deficit_does_not_emit_zero_deficit_alert() -> None:
    # 10 ha SP (RL 20% = 2.00 ha); existente 1.999 ha -> diff 0.001 ha -> 0.00 ha
    res = calcular_terra_itr(
        TerraItrInput(
            code_muni=IBGE_AGUAS_STA_BARBARA_SP,
            area_total_ha=Decimal("10.00"),
            area_rl_existente_ha=Decimal("1.999"),
        )
    )
    assert res.rl_area_obrigatoria_ha == Decimal("2.00")
    assert res.rl_deficit_ha == Decimal("0.00")
    assert not any("Déficit nominal" in a for a in res.alertas)
