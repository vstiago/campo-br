"""Testes unitários do motor de Energia Elétrica Rural & Irrigação (WBS 11.1)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from campo_br.models.energia_irrigacao import (
    EnergiaIrrigacaoInput,
    GrupoTarifarioEnergia,
    RegiaoTarifariaEnergia,
)
from campo_br.rules.energia_irrigacao import calcular_energia_irrigacao


@pytest.mark.parametrize(
    ("regiao", "grupo", "desconto_esperado"),
    [
        ("nordeste_mg_poligono", "grupo_a", Decimal("90.00")),
        ("nordeste_mg_poligono", "grupo_b", Decimal("73.00")),
        ("norte_centro_oeste_mg_demais", "grupo_a", Decimal("80.00")),
        ("norte_centro_oeste_mg_demais", "grupo_b", Decimal("67.00")),
        ("demais_regioes", "grupo_a", Decimal("70.00")),
        ("demais_regioes", "grupo_b", Decimal("60.00")),
    ],
)
def test_matriz_descontos_ren_1000_art_186(
    regiao: RegiaoTarifariaEnergia,
    grupo: GrupoTarifarioEnergia,
    desconto_esperado: Decimal,
) -> None:
    inp = EnergiaIrrigacaoInput.model_validate(
        {
            "potencia_valor": "10",
            "unidade_potencia": "kw",
            "horas_diarias_totais": "8.50",
            "dias_mes": 30,
            "tarifa_brl_kwh": "1.00",
            "regiao_tarifaria": regiao,
            "grupo_tarifario": grupo,
            "competencia": "2026-12",
        }
    )
    res = calcular_energia_irrigacao(inp)
    assert res.desconto_pct == desconto_esperado
    assert res.consumo_mensal_total_kwh == Decimal("2550.00")
    assert res.consumo_mensal_beneficio_kwh == Decimal("2550.00")
    assert res.consumo_mensal_fora_kwh == Decimal("0.00")
    assert res.custo_sem_beneficio_mensal_brl == Decimal("2550.00")
    econ = (Decimal("2550.00") * desconto_esperado / Decimal("100")).quantize(Decimal("0.01"))
    assert res.economia_mensal_brl == econ
    assert res.custo_com_beneficio_mensal_brl == Decimal("2550.00") - econ
    assert res.economia_anual_brl == econ * Decimal("12")


def test_conversao_cv_com_rendimento_e_tarifa_default() -> None:
    # 10 cv * 0.7355 = 7.3550 kW mecânica; / 0.85 = 8.652941... -> 8.6529 kW elétrica
    # 8.5 h * 30 dias * (7.355 / 0.85) = 2206.50 kWh exatos!
    inp = EnergiaIrrigacaoInput.model_validate(
        {
            "potencia_valor": "10",
            "unidade_potencia": "cv",
            "rendimento_motor_pct": "85.00",
            "horas_diarias_totais": "8.50",
            "regiao_tarifaria": "nordeste_mg_poligono",
            "grupo_tarifario": "grupo_b",
            "investimento_automacao_brl": "2577.20",
        }
    )
    res = calcular_energia_irrigacao(inp)
    assert res.potencia_mecanica_kw == Decimal("7.3550")
    assert res.potencia_eletrica_kw == Decimal("8.6529")
    assert res.usou_tarifa_referencia is True
    assert res.tarifa_brl_kwh == Decimal("0.8000")
    assert res.consumo_mensal_total_kwh == Decimal("2206.50")
    assert res.custo_sem_beneficio_mensal_brl == Decimal("1765.20")
    # 1765.20 * 0.73 = 1288.596 -> ROUND_HALF_UP = 1288.60
    assert res.economia_mensal_brl == Decimal("1288.60")
    assert res.custo_com_beneficio_mensal_brl == Decimal("476.60")
    assert res.economia_anual_brl == Decimal("15463.20")
    assert res.payback_simples_meses == Decimal("2.00")
    assert any("mediana ilustrativa" in a for a in res.alertas)


def test_teto_legal_8h30_e_alerta_horas_superiores() -> None:
    inp = EnergiaIrrigacaoInput.model_validate(
        {
            "potencia_valor": "10",
            "unidade_potencia": "kw",
            "horas_diarias_totais": "10",
            "horas_diarias_beneficio": "12",
            "dias_mes": 30,
            "tarifa_brl_kwh": "1.00",
            "regiao_tarifaria": "demais_regioes",
            "grupo_tarifario": "grupo_b",
        }
    )
    res = calcular_energia_irrigacao(inp)
    assert res.teto_horas_excedido is True
    assert res.horas_diarias_beneficio_solicitadas == Decimal("12.00")
    assert res.horas_beneficio_aplicadas == Decimal("8.50")
    assert res.horas_fora_beneficio == Decimal("1.50")
    assert res.consumo_mensal_beneficio_kwh == Decimal("2550.00")
    assert res.consumo_mensal_fora_kwh == Decimal("450.00")
    assert any("8h30/dia" in a for a in res.alertas)
    assert any("superam o total de horas diárias" in a for a in res.alertas)


def test_tarifa_zero_e_payback_nao_aplicavel() -> None:
    inp = EnergiaIrrigacaoInput.model_validate(
        {
            "potencia_valor": "5",
            "unidade_potencia": "kw",
            "horas_diarias_totais": "4",
            "tarifa_brl_kwh": "0",
            "investimento_automacao_brl": "1000.00",
        }
    )
    res = calcular_energia_irrigacao(inp)
    assert res.custo_sem_beneficio_mensal_brl == Decimal("0.00")
    assert res.economia_mensal_brl == Decimal("0.00")
    assert res.custo_com_beneficio_mensal_brl == Decimal("0.00")
    assert res.payback_simples_meses is None
    assert any("payback simples" in a for a in res.alertas)


def test_investimento_zero_e_horas_exatas_no_alerta() -> None:
    inp_zero = EnergiaIrrigacaoInput.model_validate(
        {
            "potencia_valor": "10",
            "unidade_potencia": "kw",
            "horas_diarias_totais": "10",
            "horas_diarias_beneficio": "8.5001",
            "tarifa_brl_kwh": "1.00",
            "investimento_automacao_brl": "0",
        }
    )
    res_zero = calcular_energia_irrigacao(inp_zero)
    assert res_zero.investimento_automacao_brl == Decimal("0.00")
    assert res_zero.payback_simples_meses is None
    assert any("informado é zero (R$ 0,00)" in a for a in res_zero.alertas)
    assert any("8,5001 h/dia" in a and "8,50 h/dia" in a for a in res_zero.alertas)

    inp_sub = EnergiaIrrigacaoInput.model_validate(
        {
            "potencia_valor": "10",
            "unidade_potencia": "kw",
            "horas_diarias_totais": "8",
            "tarifa_brl_kwh": "1.00",
            "investimento_automacao_brl": "0.004",
        }
    )
    res_sub = calcular_energia_irrigacao(inp_sub)
    assert res_sub.investimento_automacao_brl == Decimal("0.00")
    assert res_sub.payback_simples_meses is None
    assert any("informado é zero (R$ 0,00)" in a for a in res_sub.alertas)


def test_checklist_bess_dispensa_e_citacoes_2026() -> None:
    inp = EnergiaIrrigacaoInput.model_validate(
        {
            "potencia_valor": "20",
            "unidade_potencia": "kw",
            "horas_diarias_totais": "8",
            "tarifa_brl_kwh": "0.75",
            "atividade": "aquicultura",
            "regiao_tarifaria": "norte_centro_oeste_mg_demais",
            "grupo_tarifario": "grupo_a",
            "classe_rural_ativa": True,
            "dispensa_licenca_ou_outorga": True,
            "medicao_separada_ou_programada": True,
            "inclui_carregamento_bateria_bess": True,
        }
    )
    res = calcular_energia_irrigacao(inp)
    by_code = {item.codigo: item for item in res.checklist_enquadramento}
    assert by_code["classe_rural"].status == "ok"
    assert by_code["licenciamento_agua"].status == "ok"
    assert "Dispensa legal" in by_code["licenciamento_agua"].detalhe
    assert by_code["medicao_horarios"].status == "ok"
    assert by_code["revisao_trienal"].status == "atencao"
    assert "visita técnica presencial" in by_code["revisao_trienal"].detalhe
    assert by_code["elegibilidade_carga_bess"].status == "bloqueante"
    assert any("1.162/2026" in a for a in res.alertas)

    normas = " ".join(c.norma for c in res.citacoes)
    for termo in (
        "1.000/2021",
        "15.235/2025",
        "1.147/2025",
        "137/2026",
        "10.438/2002",
        "7.891/2013",
    ):
        assert termo in normas
    assert "1.162/2026" in normas
    assert "B2 rural" in res.nota_extincao_b2_rural


def test_validacoes_estritas_e_sem_float() -> None:
    base: dict[str, Any] = {"potencia_valor": "10", "horas_diarias_totais": "8"}
    for bad in (
        {**base, "potencia_valor": 10.5},
        {**base, "potencia_valor": "0"},
        {**base, "rendimento_motor_pct": "0"},
        {**base, "horas_diarias_totais": "24.01"},
        {**base, "dias_mes": True},
        {**base, "dias_mes": 32},
        {**base, "classe_rural_ativa": "true"},
        {**base, "extra_field": "x"},
        {**base, "unidade_consumidora": "12345"},
        {**base, "numero_uc": "12345"},
        {**base, "codigo_instalacao": "99999"},
        {**base, "numero_medidor": "AB123"},
        {**base, "fatura_pdf": "conta.pdf"},
    ):
        with pytest.raises(ValidationError):
            EnergiaIrrigacaoInput.model_validate(bad)
