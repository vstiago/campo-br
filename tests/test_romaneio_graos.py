"""Testes unitários e de validação para romaneio_graos (WBS 10.1)."""

from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import ValidationError

from campo_br.models.romaneio_graos import RomaneioGraosInput
from campo_br.rules.romaneio_graos import conferir_romaneio_graos


def _assert_no_floats(node: object) -> None:
    assert not isinstance(node, float), f"Saída não deve conter float: {node!r}"
    if isinstance(node, dict):
        for v in node.values():
            _assert_no_floats(v)
    elif isinstance(node, list):
        for item in node:
            _assert_no_floats(item)


def test_formula_fisica_umidade_soja_cascata() -> None:
    # 30.000 kg líquidos de carga (42.000 - 12.000), umidade 18,50% (base 14,00%),
    # impureza 2,20% (base 1,00% -> 1,20%), avariados 9,00% (base 8,00% -> 1,00%)
    inp = RomaneioGraosInput.model_validate(
        {
            "cultura": "soja",
            "peso_bruto_kg": "42000.00",
            "tara_kg": "12000.00",
            "umidade_pct": "18.50",
            "impureza_pct": "2.20",
            "avariados_pct": "9.00",
            "preco_saca_brl": "130.00",
            "competencia": "2026-12",
        }
    )
    res = conferir_romaneio_graos(inp)
    assert res.versao_parametros == "2026-12"
    assert res.peso_carga_kg == Decimal("30000.00")
    assert res.quebra_umidade_pct_precisa == Decimal("5.2326")
    assert res.excesso_impureza_pct == Decimal("1.20")
    assert res.excesso_avariados_pct == Decimal("1.00")

    # Cálculo exato: 30000 * (1 - 4.5/86) * 0.988 * 0.99 = 27808.17906976... -> 27808.18
    assert res.peso_liquido_kg == Decimal("27808.18")
    assert res.peso_carga_kg - res.desconto_total_kg == res.peso_liquido_kg
    assert res.comparativo_cascata_linear.peso_liquido_cascata_kg == Decimal("27808.18")
    assert res.comparativo_cascata_linear.diferenca_cascata_vs_linear_kg > Decimal("0")
    assert res.valor_liquido_brl is not None
    assert res.valor_bruto_carga_brl == Decimal("65000.00")
    assert res.enquadramento_mapa.dentro_padrao_base is False
    _assert_no_floats(res.model_dump(mode="json"))


def test_ordem_aplicacao_mesmo_peso_final_etapas_diferentes() -> None:
    base = {
        "cultura": "milho",
        "peso_bruto_kg": "35000.00",
        "tara_kg": "10000.00",
        "umidade_pct": "17.00",
        "impureza_pct": "2.50",
        "avariados_pct": "7.00",
    }
    r1 = conferir_romaneio_graos(
        RomaneioGraosInput.model_validate({**base, "ordem_aplicacao": "umidade_impureza_avariados"})
    )
    r2 = conferir_romaneio_graos(
        RomaneioGraosInput.model_validate({**base, "ordem_aplicacao": "impureza_umidade_avariados"})
    )
    assert r1.peso_liquido_kg == r2.peso_liquido_kg
    assert r1.etapas[0].etapa == "umidade"
    assert r2.etapas[0].etapa == "impureza"
    assert r1.etapas[0].desconto_kg != r2.etapas[0].desconto_kg


def test_quebra_tecnica_composta_e_conferencia_romaneio() -> None:
    inp = RomaneioGraosInput.model_validate(
        {
            "cultura": "soja",
            "peso_bruto_kg": "10000.00",
            "tara_kg": "0.00",
            "umidade_pct": "14.00",
            "impureza_pct": "1.00",
            "avariados_pct": "8.00",
            "meses_armazenagem": 3,
            "preco_saca_brl": "120.00",
            "peso_liquido_romaneio_kg": "9850.00",
        }
    )
    res = conferir_romaneio_graos(inp)
    # 10000 * (0.997)^3 = 9910.26973 -> 9910.27
    assert res.peso_liquido_kg == Decimal("9910.27")
    assert res.conferencia.status_conferencia == "desconto_maior_no_romaneio"
    assert res.conferencia.divergencia_kg == Decimal("-60.27")
    assert res.conferencia.divergencia_brl is not None
    assert res.conferencia.divergencia_brl < Decimal("0")
    assert any("descontou" in a for a in res.alertas)


def test_conferencia_compativel_e_desconto_menor_e_inconsistencia() -> None:
    base = {
        "cultura": "milho",
        "peso_bruto_kg": "20000.00",
        "tara_kg": "0.00",
        "umidade_pct": "14.00",
        "impureza_pct": "1.00",
        "avariados_pct": "6.00",
    }
    ok = conferir_romaneio_graos(
        RomaneioGraosInput.model_validate({**base, "peso_liquido_romaneio_kg": "19999.20"})
    )
    assert ok.conferencia.status_conferencia == "compativel"

    maior = conferir_romaneio_graos(
        RomaneioGraosInput.model_validate({**base, "peso_liquido_romaneio_kg": "20050.00"})
    )
    assert maior.conferencia.status_conferencia == "desconto_menor_no_romaneio"
    assert any("Inconsistência de pesagem" in a for a in maior.alertas)


def test_sem_dupla_contagem_ardidos_esverdeados_quebrados() -> None:
    inp1 = RomaneioGraosInput.model_validate(
        {
            "cultura": "soja",
            "peso_bruto_kg": "20000.00",
            "umidade_pct": "14.00",
            "impureza_pct": "1.00",
            "avariados_pct": "8.00",
        }
    )
    inp2 = RomaneioGraosInput.model_validate(
        {
            "cultura": "soja",
            "peso_bruto_kg": "20000.00",
            "umidade_pct": "14.00",
            "impureza_pct": "1.00",
            "avariados_pct": "8.00",
            "ardidos_pct": "6.00",
            "esverdeados_pct": "10.00",
            "quebrados_pct": "35.00",
        }
    )
    r1 = conferir_romaneio_graos(inp1)
    r2 = conferir_romaneio_graos(inp2)
    assert r1.peso_liquido_kg == r2.peso_liquido_kg == Decimal("20000.00")
    assert r2.enquadramento_mapa.dentro_padrao_base is False
    assert len(r2.enquadramento_mapa.itens_acima_limite) == 3
    assert any("sem dupla contagem" in a for a in r2.alertas)


@pytest.mark.parametrize("cultura", ["soja", "milho", "arroz", "feijao", "trigo"])
def test_todas_cinco_culturas_suportadas(cultura: str) -> None:
    res = conferir_romaneio_graos(
        RomaneioGraosInput.model_validate(
            {
                "cultura": cultura,
                "peso_bruto_kg": "15000.00",
                "tara_kg": "5000.00",
                "umidade_pct": "16.00",
            }
        )
    )
    assert res.cultura == cultura
    assert res.peso_liquido_kg < res.peso_carga_kg
    if cultura in {"arroz", "feijao", "trigo"}:
        assert res.enquadramento_mapa.provisional is True
        assert any("provisórios" in a for a in res.alertas)


def test_validacao_estrita_rejeita_invalidos() -> None:
    with pytest.raises(ValidationError):
        RomaneioGraosInput.model_validate(
            {"cultura": "soja", "peso_bruto_kg": 10000.5, "umidade_pct": "14"}
        )
    with pytest.raises(ValidationError):
        RomaneioGraosInput.model_validate(
            {"cultura": "soja", "peso_bruto_kg": "10000", "tara_kg": "10000", "umidade_pct": "14"}
        )
    with pytest.raises(ValidationError):
        RomaneioGraosInput.model_validate(
            {"cultura": "soja", "peso_bruto_kg": "10000", "umidade_pct": "100"}
        )
    with pytest.raises(ValidationError):
        RomaneioGraosInput.model_validate(
            {
                "cultura": "soja",
                "peso_bruto_kg": "10000",
                "umidade_pct": "14",
                "meses_armazenagem": True,
            }
        )
    with pytest.raises(ValidationError):
        RomaneioGraosInput.model_validate(
            {"cultura": "soja", "peso_bruto_kg": "10000", "umidade_pct": "14", "extra_x": 1}
        )
