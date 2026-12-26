"""Testes unitários e de validação para pecuaria (WBS 10.2)."""

from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import ValidationError

from campo_br.models.pecuaria import PecuariaInput
from campo_br.rules.pecuaria import calcular_pecuaria

IBGE_SORRISO_MT = 5107925  # Amazônia Oriental (limiar 500 ha)
IBGE_MANAUS_AM = 1302603  # Amazônia Ocidental (limiar 1.000 ha)
IBGE_CORUMBA_MS = 5003207  # Pantanal (limiar 1.000 ha)
IBGE_CAMPINAS_SP = 3509502  # Demais municípios (limiar 200 ha)


def test_ua_vs_cabecas_ajustadas_e_queda_faixa_gu_itr() -> None:
    inp = PecuariaInput.model_validate(
        {
            "code_muni": IBGE_SORRISO_MT,
            "area_total_imovel_ha": "600.00",
            "area_pastagem_ha": "400.00",
            "area_outras_utilizadas_ha": "50.00",
            "area_aproveitavel_total_ha": "500.00",
            "vtn_total_brl": "3000000.00",
            "zona_pecuaria": "zp3",  # 0.25 cab/ha
            "vacas": 60,
            "bois_terminacao": 20,
            "ovinos_caprinos": 20,  # 2.00 UA vs 5.00 cab ajust. ITR (4:1)
        }
    )
    res = calcular_pecuaria(inp)
    assert res.cabecas_totais == 100
    assert res.cabecas_grande_porte == 80
    assert res.cabecas_medio_porte == 20
    assert res.ua_total == Decimal("82.00")
    assert res.ua_por_ha == Decimal("0.2050")
    assert res.cabecas_ajustadas_itr == Decimal("85.00")
    assert res.lotacao_itr_cab_ha == Decimal("0.2125")
    assert res.lotacao_itr.dispensado_indice_lotacao is False
    assert res.lotacao_itr.area_pastagem_calculada_ha == Decimal("340.00")
    assert res.lotacao_itr.area_pastagem_aceita_itr_ha == Decimal("340.00")
    assert res.lotacao_itr.excedente_pastagem_nao_aceita_ha == Decimal("60.00")
    assert res.lotacao_itr.atende_lotacao_minima is False

    assert res.impacto_gu_itr is not None
    assert res.impacto_gu_itr.gu_declarado_pct == Decimal("90.00")
    assert res.impacto_gu_itr.faixa_gu_declarada == ">80"
    assert res.impacto_gu_itr.gu_aceito_itr_pct == Decimal("78.00")
    assert res.impacto_gu_itr.faixa_gu_aceita_itr == "65-80"
    assert res.impacto_gu_itr.queda_faixa_gu is True
    assert res.impacto_gu_itr.houve_aumento_aliquota_itr is True
    # Faixa > 500 a 1.000 ha (Anexo Lei nº 9.393/1996): GU > 80% = 0,15%; GU 65-80% = 0,85%
    assert res.impacto_gu_itr.aliquota_itr_declarada_pct == Decimal("0.15")
    assert res.impacto_gu_itr.aliquota_itr_aceita_itr_pct == Decimal("0.85")
    assert res.impacto_gu_itr.vtnt_estimado_brl == Decimal("2500000.00")
    assert res.impacto_gu_itr.itr_declarado_estimado_brl == Decimal("3750.00")
    assert res.impacto_gu_itr.itr_aceito_estimado_brl == Decimal("21250.00")
    assert res.impacto_gu_itr.impacto_itr_brl == Decimal("17500.00")


@pytest.mark.parametrize(
    ("code_muni", "area_total", "esperado_dispensado", "limiar"),
    [
        (IBGE_MANAUS_AM, "999.99", True, Decimal("1000.00")),
        (IBGE_MANAUS_AM, "1000.00", False, Decimal("1000.00")),
        (IBGE_CORUMBA_MS, "999.00", True, Decimal("1000.00")),
        (IBGE_SORRISO_MT, "499.99", True, Decimal("500.00")),
        (IBGE_SORRISO_MT, "500.00", False, Decimal("500.00")),
        (IBGE_CAMPINAS_SP, "199.99", True, Decimal("200.00")),
        (IBGE_CAMPINAS_SP, "200.00", False, Decimal("200.00")),
    ],
)
def test_dispensa_indice_lotacao_por_regiao_e_fronteira_exata(
    code_muni: int,
    area_total: str,
    esperado_dispensado: bool,
    limiar: Decimal,
) -> None:
    inp = PecuariaInput.model_validate(
        {
            "code_muni": code_muni,
            "area_total_imovel_ha": area_total,
            "area_pastagem_ha": "150.00",
            "vacas": 1,  # muito abaixo de qualquer índice mínimo
            "zona_pecuaria": "zp1",
        }
    )
    res = calcular_pecuaria(inp)
    assert res.lotacao_itr.limiar_dispensa_ha == limiar
    assert res.lotacao_itr.dispensado_indice_lotacao is esperado_dispensado
    if esperado_dispensado:
        assert res.lotacao_itr.area_pastagem_aceita_itr_ha == Decimal("150.00")
        assert res.lotacao_itr.excedente_pastagem_nao_aceita_ha == Decimal("0.00")
        assert res.lotacao_itr.atende_lotacao_minima is True
    else:
        assert res.lotacao_itr.area_pastagem_aceita_itr_ha == Decimal("2.00")
        assert res.lotacao_itr.atende_lotacao_minima is False


def test_override_indice_oficial_remove_status_provisorio_do_indice() -> None:
    inp = PecuariaInput.model_validate(
        {
            "regiao_itr": "demais",
            "area_total_imovel_ha": "300.00",
            "area_pastagem_ha": "200.00",
            "indice_lotacao_override_cab_ha": "0.40",
            "vacas": 80,
        }
    )
    res = calcular_pecuaria(inp)
    assert res.lotacao_itr.indice_origem == "override_usuario"
    assert res.lotacao_itr.indice_provisional is False
    assert res.lotacao_itr.indice_lotacao_minimo_cab_ha == Decimal("0.40")
    assert res.lotacao_itr.atende_lotacao_minima is True
    assert res.lotacao_itr.area_pastagem_aceita_itr_ha == Decimal("200.00")


def test_boi_gordo_calculo_exato_com_quebra_e_rendimento() -> None:
    inp = PecuariaInput.model_validate(
        {
            "area_pastagem_ha": "100.00",
            "boi_gordo": {
                "quantidade_cabecas_venda": 20,
                "peso_vivo_medio_kg": "540.00",
                "quebra_transporte_pct": "3.00",
                "rendimento_carcaca_pct": "52.00",
                "preco_arroba_brl": "320.00",
                "custo_total_lote_brl": "90000.00",
            },
        }
    )
    res = calcular_pecuaria(inp)
    bg = res.boi_gordo
    assert bg is not None
    # 540 * 0.97 = 523.80; * 0.52 = 272.376; / 15 = 18.1584 @/cab
    assert bg.peso_vivo_pos_quebra_kg == Decimal("523.80")
    assert bg.peso_carcaca_kg == Decimal("272.38")
    assert bg.arrobas_liquidas_cab == Decimal("18.1584")
    assert bg.arrobas_liquidas_lote == Decimal("363.17")
    # 363.168 * 320 = 116213.76
    assert bg.receita_bruta_lote_brl == Decimal("116213.76")
    assert bg.margem_lote_brl == Decimal("26213.76")
    assert bg.arrobas_por_ha == Decimal("3.63")
    assert bg.receita_por_ha_brl == Decimal("1162.14")


def test_pecuaria_leiteira_margem_e_ponto_equilibrio() -> None:
    inp = PecuariaInput.model_validate(
        {
            "area_pastagem_ha": "50.00",
            "leite": {
                "producao_diaria_litros": "500.00",
                "custo_por_litro_brl": "1.80",
                "preco_recebido_litro_brl": "2.50",
                "custo_fixo_mensal_brl": "4200.00",
            },
        }
    )
    res = calcular_pecuaria(inp)
    lt = res.leite
    assert lt is not None
    assert lt.dias_mes_base == 30
    assert lt.producao_mensal_litros == Decimal("15000.00")
    assert lt.margem_unitaria_litro_brl == Decimal("0.70")
    assert lt.receita_mensal_brl == Decimal("37500.00")
    assert lt.custo_variavel_mensal_brl == Decimal("27000.00")
    assert lt.margem_mensal_brl == Decimal("6300.00")
    assert lt.ponto_equilibrio_litros_dia == Decimal("200.00")

    # Margem unitária zero/negativa -> ponto de equilíbrio None com alerta claro
    inp_neg = PecuariaInput.model_validate(
        {
            "area_pastagem_ha": "50.00",
            "leite": {
                "producao_diaria_litros": "200.00",
                "custo_por_litro_brl": "2.50",
                "preco_recebido_litro_brl": "2.20",
                "custo_fixo_mensal_brl": "3000.00",
            },
        }
    )
    res_neg = calcular_pecuaria(inp_neg)
    assert res_neg.leite is not None
    assert res_neg.leite.ponto_equilibrio_litros_dia is None
    assert any("Ponto de equilíbrio" in a for a in res_neg.alertas)


def test_validacao_estrita_pecuaria() -> None:
    # Float proibido
    with pytest.raises(ValidationError):
        PecuariaInput.model_validate({"area_pastagem_ha": 100.5})
    # Contagem booleana proibida
    with pytest.raises(ValidationError):
        PecuariaInput.model_validate({"area_pastagem_ha": "100.00", "vacas": True})
    # Pastagem + outras > aproveitável
    with pytest.raises(ValidationError):
        PecuariaInput.model_validate(
            {
                "area_pastagem_ha": "300.00",
                "area_outras_utilizadas_ha": "100.00",
                "area_aproveitavel_total_ha": "350.00",
            }
        )
    # Aproveitável > tributável
    with pytest.raises(ValidationError):
        PecuariaInput.model_validate(
            {
                "area_pastagem_ha": "100.00",
                "area_aproveitavel_total_ha": "300.00",
                "area_tributavel_ha": "250.00",
            }
        )
    # Override > 20
    with pytest.raises(ValidationError):
        PecuariaInput.model_validate(
            {
                "area_pastagem_ha": "100.00",
                "indice_lotacao_override_cab_ha": "20.01",
            }
        )
    # Campo extra proibido
    with pytest.raises(ValidationError):
        PecuariaInput.model_validate({"area_pastagem_ha": "100.00", "campo_extra": "x"})
