"""Testes unitários e de borda do motor Trabalho Rural (Lei nº 5.889/1973 e FGTS)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from campo_br.models.trabalho_rural import TrabalhoRuralInput
from campo_br.rules.trabalho_rural import calcular_trabalho_rural


def _base_payload(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "tipo_atividade": "lavoura",
        "salario_base_mensal": "2200.00",
        "horas_noturnas_mes": "40",
        "divisor_horas_mes": 220,
        "contrato_safra": False,
        "meses_safra": 0,
        "desconto_moradia_pct": "20.00",
        "desconto_alimentacao_pct": "25.00",
        "versao_normativa": "2026-12",
    }
    data.update(overrides)
    return data


def test_lavoura_vs_pecuaria_windows_and_night_shift() -> None:
    res_lav = calcular_trabalho_rural(
        TrabalhoRuralInput.model_validate(_base_payload(tipo_atividade="lavoura"))
    )
    assert res_lav.janela_noturna_label == "21h00 às 05h00"
    assert res_lav.hora_noturna_minutos == 60
    assert res_lav.adicional_noturno_pct == Decimal("25.00")
    assert res_lav.valor_hora_normal == Decimal("10.00")
    assert res_lav.valor_adicional_por_hora == Decimal("2.50")
    assert res_lav.valor_hora_noturna_total == Decimal("12.50")
    assert res_lav.total_adicional_noturno_mes == Decimal("100.00")
    assert res_lav.remuneracao_mensal_estimada == Decimal("2300.00")
    assert "52min30s" in res_lav.comparativo_urbano_nota

    res_pec = calcular_trabalho_rural(
        TrabalhoRuralInput.model_validate(_base_payload(tipo_atividade="pecuaria"))
    )
    assert res_pec.janela_noturna_label == "20h00 às 04h00"
    assert res_pec.hora_noturna_minutos == 60
    assert res_pec.total_adicional_noturno_mes == Decimal("100.00")


def test_no_intermediate_rounding_on_night_shift() -> None:
    # 1000 / 220 = 4.545454... -> com arredondamento intermediario daria 4.55 * 0.25 = 1.14 * 10 = 11.40
    # Exato: 1000 * 10 * 25 / (220 * 100) = 250000 / 22000 = 11.3636... -> 11.36
    res = calcular_trabalho_rural(
        TrabalhoRuralInput.model_validate(
            _base_payload(
                salario_base_mensal="1000.00",
                horas_noturnas_mes="10",
                divisor_horas_mes=220,
            )
        )
    )
    assert res.valor_hora_normal == Decimal("4.55")
    assert res.total_adicional_noturno_mes == Decimal("11.36")


def test_descontos_in_natura_sobre_salario_minimo() -> None:
    # 2026-12: SM = 1621.00 -> 20% = 324.20; 25% = 405.25 (NAO sobre salario_base 5000.00!)
    res_ok = calcular_trabalho_rural(
        TrabalhoRuralInput.model_validate(
            _base_payload(
                salario_base_mensal="5000.00",
                desconto_moradia_pct="20.00",
                desconto_alimentacao_pct="25.00",
                versao_normativa="2026-12",
            )
        )
    )
    assert res_ok.salario_minimo_referencia_brl == Decimal("1621.00")
    assert res_ok.salario_minimo_provisional is False
    assert res_ok.provisional is False
    assert res_ok.teto_moradia_valor == Decimal("324.20")
    assert res_ok.desconto_moradia_valor == Decimal("324.20")
    assert res_ok.desconto_moradia_excede_limite is False
    assert res_ok.teto_alimentacao_valor == Decimal("405.25")
    assert res_ok.desconto_alimentacao_valor == Decimal("405.25")
    assert res_ok.desconto_alimentacao_excede_limite is False

    # 2027-01: SM = 1743.00 (provisorio) -> 20% = 348.60; 25% = 435.75
    res_over = calcular_trabalho_rural(
        TrabalhoRuralInput.model_validate(
            _base_payload(
                salario_base_mensal="5000.00",
                desconto_moradia_pct="20.01",
                desconto_alimentacao_pct="25.01",
                versao_normativa="2027-01",
            )
        )
    )
    assert res_over.salario_minimo_referencia_brl == Decimal("1743.00")
    assert res_over.salario_minimo_provisional is True
    assert res_over.provisional is True
    assert res_over.teto_moradia_valor == Decimal("348.60")
    assert res_over.desconto_moradia_excede_limite is True
    assert res_over.teto_alimentacao_valor == Decimal("435.75")
    assert res_over.desconto_alimentacao_excede_limite is True
    assert any("moradia" in a and "excede" in a for a in res_over.alertas)
    assert any("alimentação" in a and "excede" in a for a in res_over.alertas)


def test_contrato_safra_exact_without_intermediate_rounding() -> None:
    res = calcular_trabalho_rural(
        TrabalhoRuralInput.model_validate(
            _base_payload(
                salario_base_mensal="2200.00",
                horas_noturnas_mes="40",  # +100.00 -> remun = 2300.00
                contrato_safra=True,
                meses_safra=5,
                versao_normativa="2027-01",
            )
        )
    )
    assert res.estimativa_safra is not None
    safra = res.estimativa_safra
    assert safra.meses_safra == 5
    assert safra.remuneracao_base_mensal_brl == Decimal("2300.00")
    assert safra.fgts_pct == Decimal("8.00")
    assert safra.fgts_mensal_brl == Decimal("184.00")
    assert safra.fgts_total_safra_brl == Decimal("920.00")
    # 2300 * 5 / 12 = 958.3333... -> 958.33
    assert safra.decimo_terceiro_prop_brl == Decimal("958.33")
    # 2300 * 5 * 4 / 36 = 1277.7777... -> 1277.78 (sem arredondar 958.33 * 4/3!)
    assert safra.ferias_mais_terco_prop_brl == Decimal("1277.78")
    assert safra.total_estimado_rescisao_normal_brl == Decimal("3156.11")
    assert "40%" in safra.nota_multa_fgts
    assert "479" in safra.nota_multa_fgts
    assert "15 dias" in safra.nota_avos

    # Contrato safra com 0 meses gera alerta e estimativa None
    res_zero = calcular_trabalho_rural(
        TrabalhoRuralInput.model_validate(_base_payload(contrato_safra=True, meses_safra=0))
    )
    assert res_zero.estimativa_safra is None
    assert any("0 mês" in a for a in res_zero.alertas)


def test_zero_pii_and_strict_types() -> None:
    with pytest.raises(ValidationError):
        TrabalhoRuralInput.model_validate(_base_payload(nome_trabalhador="Maria"))

    with pytest.raises(ValidationError):
        TrabalhoRuralInput.model_validate(_base_payload(ctps="1234567"))

    with pytest.raises(ValidationError):
        TrabalhoRuralInput.model_validate(_base_payload(cpf="123.456.789-00"))

    with pytest.raises(ValidationError):
        TrabalhoRuralInput.model_validate(_base_payload(salario_base_mensal=2200.0))

    with pytest.raises(ValidationError):
        TrabalhoRuralInput.model_validate(_base_payload(divisor_horas_mes=True))

    with pytest.raises(ValidationError):
        TrabalhoRuralInput.model_validate(_base_payload(meses_safra="5"))

    with pytest.raises(ValidationError):
        TrabalhoRuralInput.model_validate(_base_payload(meses_safra=25))

    with pytest.raises(ValidationError):
        TrabalhoRuralInput.model_validate(_base_payload(campo_extra="nope"))
