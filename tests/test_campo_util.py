"""Testes unitários do Canivete Agronômico Offline (WBS 10.3)."""

from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import ValidationError

from campo_br.models.campo_util import (
    AVISO_LEGAL_CAMPO_UTIL,
    UNIDADES_AREA,
    UNIDADES_MASSA,
    CampoUtilInput,
)
from campo_br.rules.campo_util import calcular_campo_util


def test_calagem_saturacao_bases_iac_exato() -> None:
    # V1=35%, V2=60%, CTC=8 cmolc/dm³, PRNT=80% -> ((60-35)*8)/80 = 2.5000 t/ha
    inp = CampoUtilInput.model_validate(
        {
            "calagem": {
                "metodo": "saturacao_bases",
                "v1_pct": "35.00",
                "v2_pct": "60.00",
                "ctc_cmolc_dm3": "8.00",
                "prnt_pct": "80.00",
                "area_ha": "50.00",
            }
        }
    )
    res = calcular_campo_util(inp, data_referencia="2027-01")
    assert res.calagem is not None
    assert res.calagem.necessidade_t_ha == Decimal("2.5000")
    assert res.calagem.necessidade_total_t == Decimal("125.0000")
    assert res.calagem.nota_educativa is None
    assert res.aviso_legal == AVISO_LEGAL_CAMPO_UTIL
    assert res.provisional is True


def test_calagem_v2_menor_ou_igual_v1_retorna_zero() -> None:
    inp = CampoUtilInput.model_validate(
        {
            "calagem": {
                "metodo": "saturacao_bases",
                "v1_pct": "65.00",
                "v2_pct": "60.00",
                "ctc_cmolc_dm3": "10.00",
                "prnt_pct": "80.00",
                "area_ha": "20.00",
            }
        }
    )
    res = calcular_campo_util(inp)
    assert res.calagem is not None
    assert res.calagem.necessidade_t_ha == Decimal("0.0000")
    assert res.calagem.necessidade_total_t == Decimal("0.0000")
    assert res.calagem.nota_educativa is not None


def test_calagem_aluminio_ca_mg_default_e_custom() -> None:
    inp_def = CampoUtilInput.model_validate(
        {
            "calagem": {
                "metodo": "aluminio_ca_mg",
                "al_cmolc_dm3": "1.20",
                "ca_mg_cmolc_dm3": "1.00",
                "prnt_pct": "80.00",
                "area_ha": "10.00",
            }
        }
    )
    res_def = calcular_campo_util(inp_def)
    assert res_def.calagem is not None
    # (2 * 1.2 + max(0, 2 - 1.0)) * (100 / 80) = 3.4 * 1.25 = 4.2500 t/ha
    assert res_def.calagem.necessidade_t_ha == Decimal("4.2500")
    assert res_def.calagem.necessidade_total_t == Decimal("42.5000")
    assert res_def.calagem.y_fator_utilizado == Decimal("2.00")
    assert res_def.calagem.x_meta_ca_mg_utilizado == Decimal("2.00")
    assert res_def.calagem.fator_default_provisional is True

    inp_custom = CampoUtilInput.model_validate(
        {
            "calagem": {
                "metodo": "aluminio_ca_mg",
                "al_cmolc_dm3": "0.00",
                "ca_mg_cmolc_dm3": "3.50",
                "y_fator": "2.50",
                "x_meta_ca_mg": "2.00",
                "prnt_pct": "100.00",
            }
        }
    )
    res_custom = calcular_campo_util(inp_custom)
    assert res_custom.calagem is not None
    assert res_custom.calagem.necessidade_t_ha == Decimal("0.0000")
    assert res_custom.calagem.fator_default_provisional is False
    assert res_custom.calagem.nota_educativa is not None


def test_semeadura_modos_populacao_e_sementes_metro() -> None:
    # 300.000 sem/ha com VC=100% e PMS=150g => 45.0000 kg/ha
    inp_exato = CampoUtilInput.model_validate(
        {
            "semeadura": {
                "populacao_desejada_plantas_ha": "300000",
                "espacamento_linhas_m": "0.50",
                "germinacao_pct": "100",
                "pureza_pct": "100",
                "pms_gramas": "150",
                "area_ha": "10",
            }
        }
    )
    res = calcular_campo_util(inp_exato)
    assert res.semeadura is not None
    assert res.semeadura.modo == "populacao_ha"
    assert res.semeadura.valor_cultural_pct == Decimal("100.00")
    assert res.semeadura.metros_lineares_por_ha == Decimal("20000.00")
    assert res.semeadura.sementes_viaveis_m == Decimal("15.0000")
    assert res.semeadura.sementes_brutas_m == Decimal("15.0000")
    assert res.semeadura.sementes_brutas_ha == Decimal("300000.00")
    assert res.semeadura.kg_por_ha == Decimal("45.0000")
    assert res.semeadura.kg_total == Decimal("450.0000")

    # Modo sementes por metro linear com VC=88.20% (90 * 98 / 100)
    inp_m = CampoUtilInput.model_validate(
        {
            "semeadura": {
                "sementes_por_metro_linear": "15",
                "espacamento_linhas_m": "0.50",
                "germinacao_pct": "90",
                "pureza_pct": "98",
                "pms_gramas": "150",
            }
        }
    )
    res_m = calcular_campo_util(inp_m)
    assert res_m.semeadura is not None
    assert res_m.semeadura.modo == "sementes_metro"
    assert res_m.semeadura.valor_cultural_pct == Decimal("88.20")
    assert res_m.semeadura.sementes_brutas_ha == Decimal("300000.00")
    assert res_m.semeadura.plantas_esperadas_ha == Decimal("264600.00")
    assert res_m.semeadura.kg_por_ha == Decimal("45.0000")


def test_calibracao_hidraulica_e_teto_exato_tanques() -> None:
    # V = (0.80 * 600) / (6.00 * 0.50) = 480 / 3 = 160.0000 L/ha
    inp = CampoUtilInput.model_validate(
        {
            "calibracao": {
                "vazao_bico_l_min": "0.80",
                "velocidade_km_h": "6.00",
                "espacamento_bicos_m": "0.50",
                "volume_tanque_l": "2000.00",
                "area_ha": "50.00",
            }
        }
    )
    res = calcular_campo_util(inp)
    assert res.calibracao is not None
    assert res.calibracao.volume_calda_l_ha == Decimal("160.0000")
    assert res.calibracao.autonomia_ha_tanque == Decimal("12.5000")
    assert res.calibracao.volume_total_l == Decimal("8000.00")
    assert res.calibracao.tanques_necessarios == Decimal("4.0000")
    assert res.calibracao.tanques_viagens_inteiras == 4
    assert "14.785/2023" in res.calibracao.nota_lei_14785

    # Caso não inteiro -> teto exato
    inp_ceil = CampoUtilInput.model_validate(
        {
            "calibracao": {
                "vazao_bico_l_min": "0.80",
                "velocidade_km_h": "6.00",
                "espacamento_bicos_m": "0.50",
                "volume_tanque_l": "2000.00",
                "area_ha": "50.01",
            }
        }
    )
    res_ceil = calcular_campo_util(inp_ceil)
    assert res_ceil.calibracao is not None
    assert res_ceil.calibracao.tanques_viagens_inteiras == 5


def test_conversao_area_e_massa_exatas() -> None:
    inp_area = CampoUtilInput.model_validate(
        {"conversao": {"categoria": "area", "valor": "1", "unidade_origem": "alqueire_baiano"}}
    )
    res_area = calcular_campo_util(inp_area)
    assert res_area.conversao is not None
    assert set(res_area.conversao.conversoes.keys()) == set(UNIDADES_AREA)
    assert res_area.conversao.valor_base == Decimal("9.680000")
    assert res_area.conversao.conversoes["alqueire_paulista"] == Decimal("4.000000")
    assert res_area.conversao.conversoes["alqueire_mineiro_goiano"] == Decimal("2.000000")

    inp_massa = CampoUtilInput.model_validate(
        {"conversao": {"categoria": "massa", "valor": "1", "unidade_origem": "tonelada"}}
    )
    res_massa = calcular_campo_util(inp_massa)
    assert res_massa.conversao is not None
    assert set(res_massa.conversao.conversoes.keys()) == set(UNIDADES_MASSA)
    assert res_massa.conversao.valor_base == Decimal("1000.000000")
    assert res_massa.conversao.conversoes["arroba"] == Decimal("66.666667")
    assert res_massa.conversao.conversoes["saca_60kg"] == Decimal("16.666667")


def test_validacoes_estritas_e_anti_receituario() -> None:
    # Nenhum sub-bloco
    with pytest.raises(ValidationError):
        CampoUtilInput.model_validate({})

    # Conversão cruzada área <-> massa
    with pytest.raises(ValidationError):
        CampoUtilInput.model_validate(
            {"conversao": {"categoria": "area", "valor": "10", "unidade_origem": "arroba"}}
        )
    with pytest.raises(ValidationError):
        CampoUtilInput.model_validate(
            {"conversao": {"categoria": "massa", "valor": "10", "unidade_origem": "hectare"}}
        )

    # Semeadura: ambos ou nenhum
    with pytest.raises(ValidationError):
        CampoUtilInput.model_validate(
            {
                "semeadura": {
                    "populacao_desejada_plantas_ha": "280000",
                    "sementes_por_metro_linear": "14",
                    "espacamento_linhas_m": "0.50",
                    "germinacao_pct": "90",
                    "pureza_pct": "98",
                    "pms_gramas": "150",
                }
            }
        )

    # Float proibido
    with pytest.raises(ValidationError):
        CampoUtilInput.model_validate(
            {"conversao": {"categoria": "massa", "valor": 10.5, "unidade_origem": "arroba"}}
        )

    # Anti-receituário
    for bad_key in (
        "defensivo",
        "agrotoxico",
        "principio_ativo",
        "ingrediente_ativo",
        "receita_agronomica",
        "receituario",
        "produto_comercial",
        "marca_comercial",
        "dose_produto",
        "dose_ia",
        "laudo_pdf",
        "nome_comercial",
        "calda_receita",
        "herbicida",
        "inseticida",
        "fungicida",
    ):
        with pytest.raises(ValidationError):
            CampoUtilInput.model_validate(
                {
                    "calibracao": {
                        "vazao_bico_l_min": "0.80",
                        "velocidade_km_h": "6.00",
                        "espacamento_bicos_m": "0.50",
                        bad_key: "valor",
                    }
                }
            )


def test_subcentavo_outputs_and_large_precision_and_safe_int_guard() -> None:
    from fractions import Fraction

    from campo_br.rules.campo_util import _round_half_up_frac

    # Todos os 7 campos de saída quantizados devem aceitar arredondamento para 0.00 / 0.0000
    inp_sub = CampoUtilInput.model_validate(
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
        }
    )
    res_sub = calcular_campo_util(inp_sub, data_referencia="2027-01")
    assert res_sub.calagem is not None
    assert res_sub.calagem.prnt_pct == Decimal("0.00")
    assert res_sub.calagem.area_ha == Decimal("0.0000")
    assert res_sub.calagem.y_fator_utilizado == Decimal("0.00")
    assert res_sub.calagem.x_meta_ca_mg_utilizado == Decimal("0.00")
    assert res_sub.semeadura is not None
    assert res_sub.semeadura.area_ha == Decimal("0.0000")
    assert res_sub.calibracao is not None
    assert res_sub.calibracao.volume_tanque_l == Decimal("0.00")
    assert res_sub.calibracao.area_ha == Decimal("0.0000")

    # _round_half_up_frac não trunca dígitos além de 28 dígitos do contexto padrão
    big_val = _round_half_up_frac(Fraction(10**32 + 123456, 100), 4)
    assert big_val == Decimal("1" + "0" * 26 + "1234.5600")

    # Extremo de calibração que excede Number.MAX_SAFE_INTEGER dispara ValueError claro
    inp_overflow = CampoUtilInput.model_validate(
        {
            "calibracao": {
                "vazao_bico_l_min": "200",
                "velocidade_km_h": "0.000001",
                "espacamento_bicos_m": "0.000001",
                "volume_tanque_l": "0.01",
                "area_ha": "10000000",
            }
        }
    )
    with pytest.raises(ValueError, match="limite inteiro seguro"):
        calcular_campo_util(inp_overflow, data_referencia="2027-01")
