"""Testes unitários do motor IRPF Atividade Rural (Real vs. 20%) e LCDPR."""

from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import ValidationError

from campo_br.models.irpf_lcdpr import IrpfLcdprInput
from campo_br.rules.irpf_lcdpr import calcular_irpf_lcdpr


def test_real_mais_vantajoso_que_arbitrado() -> None:
    # Receita 500k, despesas 450k -> real = 50k, arbitrado = 100k
    inp = IrpfLcdprInput(
        receita_bruta_anual=Decimal("500000.00"),
        despesas_custeio_investimento=Decimal("450000.00"),
    )
    res = calcular_irpf_lcdpr(inp)
    assert res.resultado_bruto_real_brl == Decimal("50000.00")
    assert res.base_tributavel_real_brl == Decimal("50000.00")
    assert res.base_tributavel_arbitrada_brl == Decimal("100000.00")
    assert res.opcao_mais_vantajosa == "resultado_real"
    assert res.economia_estimada_irpf_brl > Decimal("0.00")
    assert res.diferenca_base_tributavel_brl == Decimal("50000.00")
    assert res.acima_referencia_daa_rural is True
    assert res.lcdpr_obrigatorio is False


def test_arbitrado_mais_vantajoso_que_real() -> None:
    # Receita 500k, despesas 100k -> real = 400k, arbitrado = 100k
    inp = IrpfLcdprInput(
        receita_bruta_anual=Decimal("500000.00"),
        despesas_custeio_investimento=Decimal("100000.00"),
    )
    res = calcular_irpf_lcdpr(inp)
    assert res.base_tributavel_real_brl == Decimal("400000.00")
    assert res.base_tributavel_arbitrada_brl == Decimal("100000.00")
    assert res.opcao_mais_vantajosa == "arbitramento_20"
    assert res.economia_estimada_irpf_brl > Decimal("0.00")


def test_prejuizo_acumulado_sem_trava_30_pct() -> None:
    # Resultado positivo de 200k com prejuizo acumulado anterior de 150k -> compensa 150k (75%!)
    inp = IrpfLcdprInput(
        receita_bruta_anual=Decimal("400000.00"),
        despesas_custeio_investimento=Decimal("200000.00"),
        prejuizo_acumulado_anterior=Decimal("150000.00"),
    )
    res = calcular_irpf_lcdpr(inp)
    assert res.resultado_bruto_real_brl == Decimal("200000.00")
    assert res.prejuizo_compensado_real_brl == Decimal("150000.00")
    assert res.base_tributavel_real_brl == Decimal("50000.00")
    assert res.novo_prejuizo_acumulado_real_brl == Decimal("0.00")
    assert res.prejuizo_compensado_arbitrado_brl == Decimal("0.00")
    assert res.base_tributavel_arbitrada_brl == Decimal("80000.00")
    assert res.opcao_mais_vantajosa == "resultado_real"


def test_prejuizo_do_exercicio_acumula_saldo() -> None:
    inp = IrpfLcdprInput(
        receita_bruta_anual=Decimal("200000.00"),
        despesas_custeio_investimento=Decimal("280000.00"),
        prejuizo_acumulado_anterior=Decimal("50000.00"),
    )
    res = calcular_irpf_lcdpr(inp)
    assert res.resultado_bruto_real_brl == Decimal("-80000.00")
    assert res.prejuizo_exercicio_real_brl == Decimal("80000.00")
    assert res.base_tributavel_real_brl == Decimal("0.00")
    assert res.novo_prejuizo_acumulado_real_brl == Decimal("130000.00")
    assert res.irpf_real.imposto_devido_brl == Decimal("0.00")


def test_arbitramento_bloqueia_prejuizo_e_emite_alerta() -> None:
    # Real = 400k - 100k - 50k prejuizo = 250k; Arbitrado = 80k (vence, mas alerta!)
    inp = IrpfLcdprInput(
        receita_bruta_anual=Decimal("400000.00"),
        despesas_custeio_investimento=Decimal("100000.00"),
        prejuizo_acumulado_anterior=Decimal("50000.00"),
    )
    res = calcular_irpf_lcdpr(inp)
    assert res.prejuizo_compensado_real_brl == Decimal("50000.00")
    assert res.prejuizo_compensado_arbitrado_brl == Decimal("0.00")
    assert res.opcao_mais_vantajosa == "arbitramento_20"
    assert any("arbitramento NÃO pode compensar prejuízos" in a for a in res.alertas)


def test_parceria_condominio_sem_arredondamento_intermediario() -> None:
    # Receita 10000000.00, 33.33% -> 3333000.00 (individual <= 4.8M, logo LCDPR = False)
    inp = IrpfLcdprInput(
        receita_bruta_anual=Decimal("10000000.00"),
        despesas_custeio_investimento=Decimal("6000000.00"),
        exploracao_em_parceria_ou_condominio=True,
        percentual_participacao_pct=Decimal("33.33"),
    )
    res = calcular_irpf_lcdpr(inp)
    assert res.receita_produtor_brl == Decimal("3333000.00")
    assert res.despesas_produtor_brl == Decimal("1999800.00")
    assert res.resultado_bruto_real_brl == Decimal("1333200.00")
    assert res.base_tributavel_arbitrada_brl == Decimal("666600.00")
    assert res.lcdpr_obrigatorio is False


def test_parceria_sem_arredondamento_intermediario_sub_centavo() -> None:
    # 10.00 * 0.3333 = 3.333; despesas = 5.00 * 0.3333 = 1.6665
    # Exato: 3.333 - 1.6665 = 1.6665 -> 1.67 (ROUND_HALF_UP)
    # Se arredondasse antes: 3.33 - 1.67 = 1.66 (ERRADO!)
    inp = IrpfLcdprInput(
        receita_bruta_anual=Decimal("10.00"),
        despesas_custeio_investimento=Decimal("5.00"),
        exploracao_em_parceria_ou_condominio=True,
        percentual_participacao_pct=Decimal("33.33"),
    )
    res = calcular_irpf_lcdpr(inp)
    assert res.receita_produtor_brl == Decimal("3.33")
    assert res.despesas_produtor_brl == Decimal("1.67")
    assert res.resultado_bruto_real_brl == Decimal("1.67")


def test_limite_lcdpr_exato() -> None:
    res_exato = calcular_irpf_lcdpr(
        IrpfLcdprInput(
            receita_bruta_anual=Decimal("4800000.00"),
            despesas_custeio_investimento=Decimal("1000000.00"),
        )
    )
    assert res_exato.lcdpr_obrigatorio is False

    res_acima = calcular_irpf_lcdpr(
        IrpfLcdprInput(
            receita_bruta_anual=Decimal("4800000.01"),
            despesas_custeio_investimento=Decimal("1000000.00"),
        )
    )
    assert res_acima.lcdpr_obrigatorio is True


@pytest.mark.parametrize(
    ("base_rural", "expected_tabela", "expected_reducao", "expected_devido"),
    [
        # 60000.00 -> 60000 * 0.275 - 10853.78 = 5646.22; reducao = 2694.15; devido = 2952.07
        ("60000.00", "5646.22", "2694.15", "2952.07"),
        # 70000.00 -> 70000 * 0.275 - 10853.78 = 8396.22; red = 8429.73 - 0.095575*70000 = 1739.48
        ("70000.00", "8396.22", "1739.48", "6656.74"),
        # 88200.00 -> 88200 * 0.275 - 10853.78 = 13401.22; red = 8429.73 - 0.095575*88200 = 0.02
        ("88200.00", "13401.22", "0.02", "13401.20"),
        # 88200.01 -> acima do limite superior, reducao = 0.00
        ("88200.01", "13401.22", "0.00", "13401.22"),
    ],
)
def test_tabela_progressiva_e_reducao_lei_15270(
    base_rural: str,
    expected_tabela: str,
    expected_reducao: str,
    expected_devido: str,
) -> None:
    inp = IrpfLcdprInput(
        receita_bruta_anual=Decimal(base_rural),
        despesas_custeio_investimento=Decimal("0.00"),
        versao_normativa="2026-12",
    )
    res = calcular_irpf_lcdpr(inp)
    assert res.provisional is False
    assert res.irpf_real.imposto_tabela_brl == Decimal(expected_tabela)
    assert res.irpf_real.reducao_lei_15270_brl == Decimal(expected_reducao)
    assert res.irpf_real.imposto_devido_brl == Decimal(expected_devido)


def test_outras_rendas_combinado_vs_isolado() -> None:
    inp = IrpfLcdprInput(
        receita_bruta_anual=Decimal("100000.00"),
        despesas_custeio_investimento=Decimal("80000.00"),
        outras_rendas_tributaveis_anuais=Decimal("80000.00"),
    )
    res = calcular_irpf_lcdpr(inp)
    assert res.base_tributavel_real_brl == Decimal("20000.00")
    assert res.irpf_rural_isolado_real_brl == Decimal("0.00")
    assert res.irpf_real.base_calculo_brl == Decimal("100000.00")
    assert res.irpf_real.imposto_devido_brl > Decimal("0.00")


def test_irpf_lcdpr_zeroed_inputs() -> None:
    res = calcular_irpf_lcdpr(
        IrpfLcdprInput(
            receita_bruta_anual=Decimal("0.00"),
            despesas_custeio_investimento=Decimal("0.00"),
        )
    )
    assert res.receita_produtor_brl == Decimal("0.00")
    assert res.despesas_produtor_brl == Decimal("0.00")
    assert res.resultado_bruto_real_brl == Decimal("0.00")
    assert res.base_tributavel_real_brl == Decimal("0.00")
    assert res.base_tributavel_arbitrada_brl == Decimal("0.00")
    assert res.irpf_real.imposto_devido_brl == Decimal("0.00")
    assert res.irpf_arbitrado.imposto_devido_brl == Decimal("0.00")
    assert res.opcao_mais_vantajosa == "empate"
    assert res.economia_estimada_irpf_brl == Decimal("0.00")
    assert res.lcdpr_obrigatorio is False
    assert res.acima_referencia_daa_rural is False


def test_zero_pii_and_strict_types() -> None:
    with pytest.raises(ValidationError):
        IrpfLcdprInput.model_validate(
            {
                "receita_bruta_anual": "100000.00",
                "despesas_custeio_investimento": "50000.00",
                "cpf": "123.456.789-01",
            }
        )
    with pytest.raises(ValidationError):
        IrpfLcdprInput.model_validate(
            {
                "receita_bruta_anual": "100000.00",
                "despesas_custeio_investimento": "50000.00",
                "extra_campo": "x",
            }
        )
    with pytest.raises(ValidationError):
        IrpfLcdprInput.model_validate(
            {
                "receita_bruta_anual": 100000.5,
                "despesas_custeio_investimento": "50000.00",
            }
        )
    with pytest.raises(ValidationError):
        IrpfLcdprInput.model_validate(
            {
                "receita_bruta_anual": "100000.00",
                "despesas_custeio_investimento": "50000.00",
                "exploracao_em_parceria_ou_condominio": "sim",
            }
        )
