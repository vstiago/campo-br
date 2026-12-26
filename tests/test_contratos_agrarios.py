"""Testes unitários e normativos do motor de Contratos Agrários (Estatuto da Terra)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from campo_br.models.contratos_agrarios import (
    AtividadeContratoAgrario,
    ContratoAgrarioInput,
    ModalidadeParceria,
)
from campo_br.rules.contratos_agrarios import analisar_contrato_agrario


@pytest.mark.parametrize(
    ("modalidade", "teto_esperado", "alinea_esperada"),
    [
        ("terra_nua", Decimal("20.00"), 'alínea "a"'),
        ("terra_preparada", Decimal("25.00"), 'alínea "b"'),
        ("terra_preparada_moradia", Decimal("30.00"), 'alínea "c"'),
        ("conjunto_benfeitorias", Decimal("40.00"), 'alínea "d"'),
        ("maquinas_insumos_cria", Decimal("50.00"), 'alínea "e"'),
        ("pecuaria_ultra_extensiva", Decimal("75.00"), 'alínea "f"'),
    ],
)
def test_todos_os_seis_tetos_legais_parceria(
    modalidade: ModalidadeParceria,
    teto_esperado: Decimal,
    alinea_esperada: str,
) -> None:
    inp = ContratoAgrarioInput(
        tipo_contrato="parceria",
        modalidade_parceria=modalidade,
        cota_parte_pct=teto_esperado,
        data_inicio=date(2027, 1, 1),
    )
    res = analisar_contrato_agrario(inp)
    assert res.teto_parceria.teto_legal_pct == teto_esperado
    assert res.teto_parceria.alinea_legal == alinea_esperada
    assert res.teto_parceria.excede_teto is False
    assert res.teto_parceria.excesso_pp == Decimal("0.00")
    assert res.risco_falsa_parceria.nivel_risco == "baixo"


def test_excesso_teto_parceria_sinaliza_risco_medio() -> None:
    inp = ContratoAgrarioInput(
        tipo_contrato="parceria",
        modalidade_parceria="terra_nua",
        cota_parte_pct=Decimal("25.50"),
        data_inicio=date(2027, 1, 1),
        partilha_prejuizo_caso_fortuito=True,
        pagamento_fixo_sem_risco=False,
        subordinacao_trabalhista=False,
    )
    res = analisar_contrato_agrario(inp)
    assert res.teto_parceria.excede_teto is True
    assert res.teto_parceria.excesso_pp == Decimal("5.50")
    assert res.risco_falsa_parceria.nivel_risco == "medio"
    assert res.risco_falsa_parceria.pontuacao_fatores == 1
    assert any("NULIDADE PARCIAL" in a for a in res.alertas)


def test_teto_arrendamento_15_e_30_pct() -> None:
    base_kwargs = {
        "tipo_contrato": "arrendamento",
        "data_inicio": date(2027, 1, 1),
        "valor_imovel_cadastral_brl": Decimal("1000000.00"),
        "valor_arrendamento_anual_brl": Decimal("180000.00"),
    }
    res_geral = analisar_contrato_agrario(
        ContratoAgrarioInput.model_validate(
            {**base_kwargs, "arrendamento_parcial_intensivo": False}
        )
    )
    assert res_geral.teto_arrendamento.percentual_teto_pct == Decimal("15.00")
    assert res_geral.teto_arrendamento.teto_anual_brl == Decimal("150000.00")
    assert res_geral.teto_arrendamento.excede_teto is True
    assert res_geral.teto_arrendamento.excesso_brl == Decimal("30000.00")
    assert "DINHEIRO" in res_geral.teto_arrendamento.nota_pagamento_em_dinheiro

    res_intensivo = analisar_contrato_agrario(
        ContratoAgrarioInput.model_validate({**base_kwargs, "arrendamento_parcial_intensivo": True})
    )
    assert res_intensivo.teto_arrendamento.percentual_teto_pct == Decimal("30.00")
    assert res_intensivo.teto_arrendamento.teto_anual_brl == Decimal("300000.00")
    assert res_intensivo.teto_arrendamento.excede_teto is False
    assert res_intensivo.teto_arrendamento.excesso_brl == Decimal("0.00")


@pytest.mark.parametrize(
    ("atividade", "prazo_anos"),
    [
        ("lavoura_temporaria", 3),
        ("pecuaria_pequeno_medio_porte", 3),
        ("parceria", 3),
        ("lavoura_permanente", 5),
        ("pecuaria_grande_porte", 5),
        ("exploracao_florestal", 7),
    ],
)
def test_prazos_minimos_legais(atividade: AtividadeContratoAgrario, prazo_anos: int) -> None:
    res = analisar_contrato_agrario(
        ContratoAgrarioInput(
            atividade_contrato=atividade,
            data_inicio=date(2027, 3, 15),
        )
    )
    assert res.prazo.prazo_minimo_anos == prazo_anos
    assert res.prazo.data_fim_minima_legal == date(2027 + prazo_anos, 3, 15)
    assert res.prazo.data_fim_referencia == res.prazo.data_fim_minima_legal
    assert res.prazo.cumpre_prazo_minimo is None


def test_prazo_previsto_abaixo_minimo_legal() -> None:
    res = analisar_contrato_agrario(
        ContratoAgrarioInput(
            tipo_contrato="arrendamento",
            atividade_contrato="exploracao_florestal",
            data_inicio=date(2027, 1, 1),
            data_fim_prevista=date(2030, 1, 1),
        )
    )
    assert res.prazo.prazo_minimo_anos == 7
    assert res.prazo.cumpre_prazo_minimo is False
    assert any("irrenunciável" in a for a in res.alertas)


@pytest.mark.parametrize(
    ("data_inicio", "data_fim", "limite_esperado", "lembrete_esperado"),
    [
        # 31/08/2030 - 6 meses -> 28/02/2030 (ano não bissexto)
        (date(2027, 8, 31), date(2030, 8, 31), date(2030, 2, 28), date(2030, 1, 29)),
        # 30/08/2030 - 6 meses -> 28/02/2030 (ano não bissexto)
        (date(2027, 8, 30), date(2030, 8, 30), date(2030, 2, 28), date(2030, 1, 29)),
        # 31/08/2028 - 6 meses -> 29/02/2028 (ano bissexto)
        (date(2025, 8, 31), date(2028, 8, 31), date(2028, 2, 29), date(2028, 1, 30)),
        # 30/08/2028 - 6 meses -> 29/02/2028 (ano bissexto)
        (date(2025, 8, 30), date(2028, 8, 30), date(2028, 2, 29), date(2028, 1, 30)),
        # 29/02/2028 + 3 anos -> 28/02/2031; - 6 meses -> 28/08/2030
        (date(2028, 2, 29), None, date(2030, 8, 28), date(2030, 7, 29)),
        # 15/05/2030 - 6 meses -> 15/11/2029
        (date(2027, 5, 15), date(2030, 5, 15), date(2029, 11, 15), date(2029, 10, 16)),
    ],
)
def test_janela_notificacao_seis_meses_e_bissexto_ics(
    data_inicio: date,
    data_fim: date | None,
    limite_esperado: date,
    lembrete_esperado: date,
) -> None:
    res = analisar_contrato_agrario(
        ContratoAgrarioInput(
            tipo_contrato="parceria",
            data_inicio=data_inicio,
            data_fim_prevista=data_fim,
            incluir_ics=True,
        )
    )
    assert res.prazo.data_limite_notificacao == limite_esperado
    assert res.prazo.data_lembrete_antecipado == lembrete_esperado
    assert res.ics_filename is not None and res.ics_filename.endswith(".ics")
    assert res.ics_content is not None
    assert "BEGIN:VCALENDAR\r\n" in res.ics_content
    assert res.ics_content.count("BEGIN:VEVENT\r\n") == 2
    assert f"DTSTART;VALUE=DATE:{limite_esperado.strftime('%Y%m%d')}\r\n" in res.ics_content
    assert f"DTSTART;VALUE=DATE:{lembrete_esperado.strftime('%Y%m%d')}\r\n" in res.ics_content
    assert "TRIGGER:-P1D\r\n" in res.ics_content


def test_detector_falsa_parceria_niveis() -> None:
    baixo = analisar_contrato_agrario(
        ContratoAgrarioInput(
            data_inicio=date(2027, 1, 1),
            modalidade_parceria="terra_nua",
            cota_parte_pct=Decimal("20.00"),
            pagamento_fixo_sem_risco=False,
            partilha_prejuizo_caso_fortuito=True,
            subordinacao_trabalhista=False,
        )
    )
    assert baixo.risco_falsa_parceria.nivel_risco == "baixo"
    assert baixo.risco_falsa_parceria.pontuacao_fatores == 0

    medio = analisar_contrato_agrario(
        ContratoAgrarioInput(
            data_inicio=date(2027, 1, 1),
            modalidade_parceria="terra_nua",
            cota_parte_pct=Decimal("20.00"),
            pagamento_fixo_sem_risco=False,
            partilha_prejuizo_caso_fortuito=False,
            subordinacao_trabalhista=False,
        )
    )
    assert medio.risco_falsa_parceria.nivel_risco == "medio"
    assert medio.risco_falsa_parceria.pontuacao_fatores == 1

    alto_fixo = analisar_contrato_agrario(
        ContratoAgrarioInput(
            data_inicio=date(2027, 1, 1),
            pagamento_fixo_sem_risco=True,
        )
    )
    assert alto_fixo.risco_falsa_parceria.nivel_risco == "alto"

    alto_sub = analisar_contrato_agrario(
        ContratoAgrarioInput(
            data_inicio=date(2027, 1, 1),
            subordinacao_trabalhista=True,
        )
    )
    assert alto_sub.risco_falsa_parceria.nivel_risco == "alto"

    alto_combo = analisar_contrato_agrario(
        ContratoAgrarioInput(
            data_inicio=date(2027, 1, 1),
            modalidade_parceria="terra_nua",
            cota_parte_pct=Decimal("35.00"),
            partilha_prejuizo_caso_fortuito=False,
        )
    )
    assert alto_combo.risco_falsa_parceria.nivel_risco == "alto"
    assert alto_combo.risco_falsa_parceria.pontuacao_fatores == 2


def test_comparativo_irpf_arrendamento_vs_parceria_legitima() -> None:
    # Caso em que arbitramento de 20% vence na parceria legítima
    res_arb = analisar_contrato_agrario(
        ContratoAgrarioInput(
            data_inicio=date(2027, 1, 1),
            receita_anual_brl=Decimal("200000.00"),
            despesas_anuais_brl=Decimal("50000.00"),
            versao_normativa="2026-12",
        )
    )
    cp_arb = res_arb.comparativo_irpf
    assert cp_arb.parceria_legitima.opcao_mais_vantajosa == "arbitramento_20"
    assert cp_arb.arrendamento_irpf_combinado.imposto_devido_brl > Decimal("0.00")
    assert cp_arb.parceria_melhor_imposto_combinado_brl == Decimal("0.00")
    assert cp_arb.economia_parceria_legitima_brl == (
        cp_arb.arrendamento_irpf_combinado.imposto_devido_brl
    )
    assert cp_arb.regime_mais_economico == "parceria_legitima"
    assert "advogado agrarista" in res_arb.aviso_legal
    assert "contador rural" in res_arb.aviso_legal

    # Caso em que resultado real vence na parceria legítima (despesas altas > 80%)
    res_real = analisar_contrato_agrario(
        ContratoAgrarioInput(
            data_inicio=date(2027, 1, 1),
            receita_anual_brl=Decimal("300000.00"),
            despesas_anuais_brl=Decimal("270000.00"),
            versao_normativa="2027-01",
        )
    )
    assert res_real.provisional is True
    assert res_real.comparativo_irpf.parceria_legitima.opcao_mais_vantajosa == "resultado_real"
    assert res_real.comparativo_irpf.parceria_melhor_imposto_combinado_brl == Decimal("0.00")


def test_validacao_estrita_rejeita_float_e_datas_invalidas() -> None:
    with pytest.raises(ValidationError):
        ContratoAgrarioInput.model_validate({"data_inicio": "2027-01-01", "cota_parte_pct": 25.5})
    with pytest.raises(ValidationError):
        ContratoAgrarioInput.model_validate(
            {"data_inicio": "2027-06-01", "data_fim_prevista": "2027-05-01"}
        )
    with pytest.raises(ValidationError):
        ContratoAgrarioInput.model_validate(
            {"data_inicio": "2027-01-01", "nome_proprietario": "João da Silva"}
        )


def test_teto_arrendamento_subcentavo_nao_excede() -> None:
    # 15% de R$ 1.000,05 = R$ 150,0075 -> quantizado para R$ 150,01.
    res = analisar_contrato_agrario(
        ContratoAgrarioInput(
            tipo_contrato="arrendamento",
            data_inicio=date(2027, 1, 1),
            valor_imovel_cadastral_brl=Decimal("1000.05"),
            valor_arrendamento_anual_brl=Decimal("150.01"),
        )
    )
    assert res.teto_arrendamento.teto_anual_brl == Decimal("150.01")
    assert res.teto_arrendamento.excede_teto is False
    assert res.teto_arrendamento.excesso_brl == Decimal("0.00")
