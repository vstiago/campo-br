"""Testes unitários e de validação para renegociacao_credito (WBS 9.3)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from campo_br.models.renegociacao_credito import (
    RenegociacaoCreditoInput,
)
from campo_br.rules.credito_safra import simular_cronograma_amortizacao
from campo_br.rules.renegociacao_credito import avaliar_renegociacao_credito

IBGE_SORRISO_MT = 5107925
IBGE_QUIXADA_CE = 2311306  # histórico S2iD/DOU de estiagem/seca


def test_elegivel_com_requisitos_sumula_298_e_s2id() -> None:
    inp = RenegociacaoCreditoInput(
        code_muni=IBGE_QUIXADA_CE,
        saldo_devedor_brl=Decimal("200000.00"),
        valor_parcela_vencendo_brl=Decimal("50000.00"),
        taxa_contratual_anual_pct=Decimal("8.00"),
        prazo_anos=5,
        carencia_anos=1,
        sistema_amortizacao="sac",
        juros_na_carencia="pagar",
        frustracao_safra=True,
        capacidade_pagamento_futura=True,
        data_vencimento_parcela=date(2027, 3, 15),
        data_protocolo_previsto=date(2027, 3, 1),
        vinculado_zarc_proagro=True,
    )
    res = avaliar_renegociacao_credito(inp, version_or_date="2027-01")
    assert res.status_enquadramento == "elegivel_com_requisitos"
    assert res.enquadrado_mcr_2_6_4 is True
    assert res.direito_subjetivo_sumula_298 is True
    assert res.hipoteses_atendidas_count == 1
    assert res.protocolo_antes_vencimento is True
    assert res.protocolo_derivado_de_datas is True
    assert res.dias_ate_vencimento == 14
    assert res.contexto_climatico.possui_historico_adverso is True
    assert res.contexto_climatico.s2id_seca_count > 0
    assert "NÃO substitui o laudo agronômico" in res.contexto_climatico.resumo_contexto
    assert "DIREITO DO DEVEDOR" in res.resumo_sumula_298
    assert res.nota_extraordinaria_2026.distinta_mcr_2_6_4 is True
    assert res.nota_extraordinaria_2026.prazo_contratacao == date(2027, 4, 16)
    assert "15.577/2026" in res.nota_extraordinaria_2026.lei
    assert "5.360/2026" in res.nota_extraordinaria_2026.resolucao
    assert any("S2iD/DOU" in c for c in res.checklist_documental)
    assert any("ZARC/PROAGRO" in c for c in res.checklist_documental)
    assert "NÃO constitui parecer jurídico" in res.aviso_legal
    assert "NÃO garante deferimento" in res.aviso_legal

    # Exact Decimal invariants on elongated schedule
    sim = res.simulacao_alongada
    assert sim.prazo_total_meses == 60
    assert sim.carencia_meses == 12
    assert sim.total_amortizado_brl == Decimal("200000.00")
    assert sim.total_pago_brl == sim.valor_financiado_brl + sim.total_juros_brl
    assert sim.parcelas[-1].saldo_devedor_final_brl == Decimal("0.00")

    # Comparativo default TOML (12% a.a. mora + 2% multa sobre parcela)
    comp = res.comparativo_inadimplencia
    assert comp.taxa_inadimplencia_customizada is False
    assert comp.multa_atraso_customizada is False
    assert comp.juros_contratuais_12m_brl == Decimal("16000.00")
    assert comp.juros_mora_inadimplencia_12m_brl == Decimal("24000.00")
    assert comp.multa_atraso_brl == Decimal("1000.00")
    assert comp.encargos_inadimplencia_12m_total_brl == Decimal("25000.00")
    assert comp.economia_estimada_12m_brl == Decimal("9000.00")


def test_elegivel_com_ressalvas_protocolo_tardio_e_mesmo_dia() -> None:
    # Datas prevalecem sobre flag booleana inconsistente
    inp = RenegociacaoCreditoInput(
        code_muni=IBGE_SORRISO_MT,
        saldo_devedor_brl=Decimal("100000.00"),
        taxa_contratual_anual_pct=Decimal("9.00"),
        dificuldade_comercializacao=True,
        capacidade_pagamento_futura=True,
        data_vencimento_parcela=date(2027, 3, 10),
        data_protocolo_previsto=date(2027, 3, 10),
        protocolo_antes_vencimento=True,  # inconsistente com datas (0 dias)
    )
    res = avaliar_renegociacao_credito(inp, version_or_date="2026-12")
    assert res.protocolo_derivado_de_datas is True
    assert res.dias_ate_vencimento == 0
    assert res.protocolo_antes_vencimento is False
    assert res.status_enquadramento == "elegivel_com_ressalvas"
    assert res.direito_subjetivo_sumula_298 is False
    assert any("Inconsistência corrigida" in a for a in res.alertas)
    assert any("próprio dia do vencimento" in a for a in res.alertas)

    # Sem parcela informada, multa usa saldo devedor como referência
    assert res.comparativo_inadimplencia.base_calculo_multa_brl == Decimal("100000.00")
    assert res.comparativo_inadimplencia.multa_atraso_brl == Decimal("2000.00")


def test_nao_enquadrado_sem_hipotese_e_price_capitalizar() -> None:
    inp = RenegociacaoCreditoInput(
        code_muni=IBGE_SORRISO_MT,
        saldo_devedor_brl=Decimal("150000.00"),
        taxa_contratual_anual_pct=Decimal("10.50"),
        prazo_anos=4,
        carencia_anos=1,
        sistema_amortizacao="price",
        juros_na_carencia="capitalizar",
        taxa_inadimplencia_anual_pct=Decimal("18.00"),
        multa_atraso_pct=Decimal("2.50"),
        protocolo_antes_vencimento=False,
    )
    res = avaliar_renegociacao_credito(inp, version_or_date="2027-01")
    assert res.status_enquadramento == "nao_enquadrado"
    assert res.enquadrado_mcr_2_6_4 is False
    assert res.hipoteses_atendidas_count == 0
    assert res.direito_subjetivo_sumula_298 is False
    assert res.comparativo_inadimplencia.taxa_inadimplencia_customizada is True
    assert res.comparativo_inadimplencia.multa_atraso_customizada is True
    sim = res.simulacao_alongada
    assert sim.sistema_amortizacao == "price"
    assert sim.juros_na_carencia == "capitalizar"
    assert sim.principal_apos_carencia_brl > sim.valor_financiado_brl
    assert sim.total_pago_brl == sim.valor_financiado_brl + sim.total_juros_brl
    assert sim.parcelas[-1].saldo_devedor_final_brl == Decimal("0.00")


def test_todas_tres_hipoteses_e_sem_capacidade_futura() -> None:
    inp = RenegociacaoCreditoInput(
        code_muni=IBGE_SORRISO_MT,
        saldo_devedor_brl=Decimal("80000.00"),
        taxa_contratual_anual_pct=Decimal("6.00"),
        dificuldade_comercializacao=True,
        frustracao_safra=True,
        ocorrencia_prejudicial=True,
        capacidade_pagamento_futura=False,
        protocolo_antes_vencimento=None,
    )
    res = avaliar_renegociacao_credito(inp, version_or_date="2027-01")
    assert res.hipoteses_atendidas_count == 3
    assert res.status_enquadramento == "elegivel_com_ressalvas"
    assert res.direito_subjetivo_sumula_298 is False
    assert any("comprovação de capacidade de pagamento futura" in a for a in res.alertas)
    assert any("protocolo administrativo formal antes do vencimento" in a for a in res.alertas)


def test_validacao_entrada_e_zero_pii() -> None:
    base: dict[str, Any] = {
        "code_muni": IBGE_SORRISO_MT,
        "saldo_devedor_brl": "100000.00",
        "taxa_contratual_anual_pct": "8.00",
    }
    # carencia >= prazo
    with pytest.raises(ValidationError, match="carencia_anos"):
        RenegociacaoCreditoInput.model_validate({**base, "prazo_anos": 2, "carencia_anos": 2})

    # parcela > saldo
    with pytest.raises(ValidationError, match="valor_parcela_vencendo_brl"):
        RenegociacaoCreditoInput.model_validate({**base, "valor_parcela_vencendo_brl": "120000.00"})

    # float rejeitado
    with pytest.raises(ValidationError):
        RenegociacaoCreditoInput.model_validate({**base, "saldo_devedor_brl": 100000.0})

    # campo extra proibido
    with pytest.raises(ValidationError):
        RenegociacaoCreditoInput.model_validate({**base, "numero_cedula": "CCR-123"})

    # PII explícita bloqueada
    with pytest.raises(ValidationError):
        RenegociacaoCreditoInput.model_validate({**base, "cpf": "123.456.789-01"})

    # bool em campo int rejeitado (StrictInt)
    with pytest.raises(ValidationError):
        RenegociacaoCreditoInput.model_validate({**base, "prazo_anos": True})

    # str em campo bool rejeitado (StrictBool)
    with pytest.raises(ValidationError):
        RenegociacaoCreditoInput.model_validate({**base, "frustracao_safra": "true"})


def test_helper_amortizacao_invariantes() -> None:
    sim = simular_cronograma_amortizacao(
        principal_brl=Decimal("50000.00"),
        taxa_efetiva_anual_pct=Decimal("0.00"),
        prazo_total_meses=10,
        carencia_meses=2,
        sistema_amortizacao="sac",
        juros_na_carencia="pagar",
        linha_codigo="teste",
        linha_nome="Teste Taxa Zero",
        linha_enquadramento="empresarial",
        linha_elegivel=True,
    )
    assert sim.total_juros_brl == Decimal("0.00")
    assert sim.total_amortizado_brl == Decimal("50000.00")
    assert sim.total_pago_brl == Decimal("50000.00")

    with pytest.raises(ValueError, match="carencia_meses"):
        simular_cronograma_amortizacao(
            principal_brl=Decimal("50000.00"),
            taxa_efetiva_anual_pct=Decimal("8.00"),
            prazo_total_meses=12,
            carencia_meses=12,
            sistema_amortizacao="sac",
            juros_na_carencia="pagar",
            linha_codigo="teste",
            linha_nome="Teste",
            linha_enquadramento="empresarial",
            linha_elegivel=True,
        )
