"""Testes determinísticos do módulo credito-safra (WBS 3.4 / Issue #8)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from campo_br.core.citations import AVISO_LEGAL_CAMPO
from campo_br.models import CreditoSafraInput, CreditoSafraResult
from campo_br.params import load_params
from campo_br.rules import calcular_credito_safra

IBGE_PETROLINA_PE = 2611101  # MF=55, SUDENE=True, Semiarido=True
IBGE_MONTES_CLAROS_MG = 3143302  # MF=40, SUDENE=True, Semiarido=True
IBGE_BELO_HORIZONTE_MG = 3106200  # MF=5, SUDENE=False
IBGE_MANAUS_AM = 1302603  # MF=10, SUDENE=False, AM habilitado
IBGE_ES_SUDENE = 3200169  # Agua Doce do Norte/ES: SUDENE=True, fora de estados_habilitados
IBGE_RIBEIRAO_PRETO_SP = 3543402  # MF=10, nao habilitado
IBGE_PORTO_ALEGRE_RS = 4314902  # MF=5, nao habilitado
IBGE_LAGOA_MIRIM_RS = 4300001  # fallback area_operacional_ibge_fallback
IBGE_LAGOA_PATOS_RS = 4300002  # fallback area_operacional_ibge_fallback
IBGE_FERNANDO_NORONHA_PE = 2605459  # fallback distrito_estadual_ref_fallback
IBGE_BOA_ESPERANCA_MT = 5101837  # fallback incra_parent_municipality_fallback


def _assert_no_float_recursive(value: Any, path: str = "root") -> None:
    assert not isinstance(value, float), f"float encontrado em {path}: {value!r}"
    if isinstance(value, dict):
        for key, item in value.items():
            _assert_no_float_recursive(item, f"{path}.{key}")
    elif isinstance(value, list | tuple):
        for idx, item in enumerate(value):
            _assert_no_float_recursive(item, f"{path}[{idx}]")


def _assert_common_invariants(res: CreditoSafraResult) -> None:
    sim = res.simulacao
    assert len(sim.parcelas) == sim.prazo_total_meses
    assert sim.meses_amortizacao == sim.prazo_total_meses - sim.carencia_meses
    assert [p.mes for p in sim.parcelas] == list(range(1, sim.prazo_total_meses + 1))

    sum_amort = sum((p.amortizacao_brl for p in sim.parcelas), Decimal("0.00"))
    sum_juros = sum((p.juros_mes_brl for p in sim.parcelas), Decimal("0.00"))
    sum_prest = sum((p.prestacao_brl for p in sim.parcelas), Decimal("0.00"))
    sum_juros_carencia = sum(
        (p.juros_mes_brl for p in sim.parcelas if p.em_carencia),
        Decimal("0.00"),
    )
    sum_juros_amort = sum(
        (p.juros_mes_brl for p in sim.parcelas if not p.em_carencia),
        Decimal("0.00"),
    )

    assert sum_amort == sim.principal_apos_carencia_brl
    assert sum_amort == sim.total_amortizado_brl
    assert sum_juros_carencia == sim.juros_carencia_brl
    assert sum_juros_amort == sim.juros_amortizacao_brl
    assert sum_juros == sim.total_juros_brl
    assert sum_prest == sim.total_pago_brl
    assert sim.total_pago_brl == sim.valor_financiado_brl + sim.total_juros_brl
    assert sim.parcelas[-1].saldo_devedor_final_brl == Decimal("0.00")

    for idx in range(len(sim.parcelas) - 1):
        assert (
            sim.parcelas[idx].saldo_devedor_final_brl
            == sim.parcelas[idx + 1].saldo_devedor_inicial_brl
        )

    assert res.aviso_legal == AVISO_LEGAL_CAMPO
    assert all(c.url_oficial is None or c.url_oficial.startswith("https://") for c in res.citacoes)
    assert all(
        s.url_oficial is None or s.url_oficial.startswith("https://") for s in res.proagro.checklist
    )
    assert any("orçamentária" in a and "instituição financeira" in a for a in res.alertas)
    _assert_no_float_recursive(res.model_dump())


# ---------------------------------------------------------------------------
# Enquadramento Plano Safra 2026/2027 (PRONAF / PRONAMP / Empresarial)
# ---------------------------------------------------------------------------


def test_pronaf_classification_and_exact_boundaries() -> None:
    # Exatamente 4,0 MF (4 * 10 ha = 40 ha em Ribeirao Preto/SP), 50% renda rural, R$ 500k RBA
    res = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_RIBEIRAO_PRETO_SP,
            area_total_ha=Decimal("40.00"),
            renda_bruta_anual_brl=Decimal("500000.00"),
            pct_renda_agropecuaria=Decimal("50.00"),
            possui_caf_ativo=True,
            valor_financiado_brl=Decimal("50000.00"),
        ),
        version_or_date="2026-12",
    )
    _assert_common_invariants(res)
    assert res.modulos_fiscais == Decimal("4.0000")
    assert res.enquadramento_plano_safra == "pronaf"
    assert res.atende_criterios_area_renda_pronaf is True
    assert res.elegivel_pronaf_grupo_b is False
    assert res.simulacao.linha_codigo == "pronaf_soja_corte_geral"
    assert res.simulacao.taxa_nominal_anual_pct == Decimal("7.50")

    # 4,0001 MF -> sai do PRONAF, cai em Empresarial (pois renda rural = 50% < 80%)
    res_over_mf = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_RIBEIRAO_PRETO_SP,
            area_total_ha=Decimal("40.001"),
            renda_bruta_anual_brl=Decimal("500000.00"),
            pct_renda_agropecuaria=Decimal("50.00"),
            possui_caf_ativo=True,
        ),
        version_or_date="2026-12",
    )
    assert res_over_mf.atende_criterios_area_renda_pronaf is False
    assert res_over_mf.enquadramento_plano_safra == "empresarial"

    # 49,99% renda rural -> sai do PRONAF
    res_low_pct = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_RIBEIRAO_PRETO_SP,
            area_total_ha=Decimal("40.00"),
            renda_bruta_anual_brl=Decimal("200000.00"),
            pct_renda_agropecuaria=Decimal("49.99"),
            possui_caf_ativo=True,
        ),
        version_or_date="2026-12",
    )
    assert res_low_pct.atende_criterios_area_renda_pronaf is False
    assert res_low_pct.enquadramento_plano_safra == "empresarial"

    # Sem CAF ativo -> alerta explicito e fallback para PRONAMP (>= 80% renda) ou Empresarial
    res_no_caf = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_RIBEIRAO_PRETO_SP,
            area_total_ha=Decimal("20.00"),
            renda_bruta_anual_brl=Decimal("100000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            possui_caf_ativo=False,
        ),
        version_or_date="2026-12",
    )
    assert res_no_caf.atende_criterios_area_renda_pronaf is True
    assert res_no_caf.enquadramento_plano_safra == "pronamp"
    assert any("CAF/DAP ativo" in a for a in res_no_caf.alertas)


def test_pronaf_grupo_b_and_pronamp_empresarial_boundaries() -> None:
    # Grupo B: RBA == R$ 60.000,00 -> elegivel (0,50%)
    res_b = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("10.00"),
            renda_bruta_anual_brl=Decimal("60000.00"),
            pct_renda_agropecuaria=Decimal("80.00"),
            possui_caf_ativo=True,
            valor_financiado_brl=Decimal("20000.00"),
            aplicar_descontos_sustentaveis=False,
        ),
        version_or_date="2026-12",
    )
    assert res_b.enquadramento_plano_safra == "pronaf"
    assert res_b.elegivel_pronaf_grupo_b is True
    assert res_b.simulacao.linha_codigo == "pronaf_grupo_b"
    assert res_b.simulacao.taxa_nominal_anual_pct == Decimal("0.50")

    # RBA == R$ 60.000,01 -> nao elegivel ao Grupo B
    res_not_b = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("10.00"),
            renda_bruta_anual_brl=Decimal("60000.01"),
            pct_renda_agropecuaria=Decimal("80.00"),
            possui_caf_ativo=True,
            linha_codigo="pronaf_grupo_b",
            valor_financiado_brl=Decimal("20000.00"),
        ),
        version_or_date="2026-12",
    )
    assert res_not_b.elegivel_pronaf_grupo_b is False
    assert res_not_b.simulacao.linha_elegivel is False
    assert any("60.000,00" in m for m in res_not_b.simulacao.motivos_inelegibilidade_linha)

    # PRONAMP exato: R$ 3.500.000,00 e 80% renda rural -> 9,00%
    res_pronamp = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_RIBEIRAO_PRETO_SP,
            area_total_ha=Decimal("100.00"),
            renda_bruta_anual_brl=Decimal("3500000.00"),
            pct_renda_agropecuaria=Decimal("80.00"),
            valor_financiado_brl=Decimal("300000.00"),
        ),
        version_or_date="2026-12",
    )
    assert res_pronamp.enquadramento_plano_safra == "pronamp"
    assert res_pronamp.simulacao.linha_codigo == "pronamp_geral"
    assert res_pronamp.simulacao.taxa_nominal_anual_pct == Decimal("9.00")

    # R$ 3.500.000,01 -> Empresarial (12,50%)
    res_emp = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_RIBEIRAO_PRETO_SP,
            area_total_ha=Decimal("100.00"),
            renda_bruta_anual_brl=Decimal("3500000.01"),
            pct_renda_agropecuaria=Decimal("95.00"),
        ),
        version_or_date="2026-12",
    )
    assert res_emp.enquadramento_plano_safra == "empresarial"
    assert res_emp.simulacao.linha_codigo == "emp_custeio_moderfrota"
    assert res_emp.simulacao.taxa_nominal_anual_pct == Decimal("12.50")

    # 79,99% renda rural com RBA > R$ 500k -> Empresarial
    res_emp_pct = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_RIBEIRAO_PRETO_SP,
            area_total_ha=Decimal("100.00"),
            renda_bruta_anual_brl=Decimal("1000000.00"),
            pct_renda_agropecuaria=Decimal("79.99"),
        ),
        version_or_date="2026-12",
    )
    assert res_emp_pct.enquadramento_plano_safra == "empresarial"


@pytest.mark.parametrize(
    ("linha_codigo", "expected_rate"),
    [
        ("pronaf_grupo_b", "0.50"),
        ("pronaf_agroecologia", "1.00"),
        ("pronaf_maquinas_pequenas", "1.50"),
        ("pronaf_alimentos_basicos", "2.00"),
        ("pronaf_jovem", "2.00"),
        ("pronaf_milho_cafe_frutas_leite", "5.50"),
        ("pronaf_soja_corte_geral", "7.50"),
        ("pronamp_geral", "9.00"),
        ("emp_pca_12k", "8.00"),
        ("emp_renovagro_ambiental", "8.50"),
        ("emp_renovagro_pca", "9.50"),
        ("emp_inovagro_proirriga_moderfrota_pronamp", "11.50"),
        ("emp_custeio_moderfrota", "12.50"),
    ],
)
def test_all_plano_safra_lines_match_toml_rates(linha_codigo: str, expected_rate: str) -> None:
    res = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("20.00"),
            renda_bruta_anual_brl=Decimal("40000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            possui_caf_ativo=True,
            linha_codigo=linha_codigo,
            valor_financiado_brl=Decimal("10000.00"),
        ),
        version_or_date="2026-12",
    )
    assert res.simulacao.linha_codigo == linha_codigo
    assert res.simulacao.taxa_nominal_anual_pct == Decimal(expected_rate)
    assert res.simulacao.linha_elegivel is True


def test_line_cap_and_invalid_line_code() -> None:
    # PRONAF Jovem teto R$ 50.000,00
    res = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("10.00"),
            renda_bruta_anual_brl=Decimal("100000.00"),
            pct_renda_agropecuaria=Decimal("80.00"),
            possui_caf_ativo=True,
            linha_codigo="pronaf_jovem",
            valor_financiado_brl=Decimal("50000.01"),
        ),
        version_or_date="2026-12",
    )
    assert res.simulacao.linha_elegivel is False
    assert any("50.000,00" in m for m in res.simulacao.motivos_inelegibilidade_linha)
    assert any("não é elegível" in a for a in res.alertas)

    with pytest.raises(ValueError, match="Linha do Plano Safra inválida"):
        calcular_credito_safra(
            CreditoSafraInput(
                code_muni=IBGE_PETROLINA_PE,
                area_total_ha=Decimal("10.00"),
                renda_bruta_anual_brl=Decimal("100000.00"),
                pct_renda_agropecuaria=Decimal("80.00"),
                linha_codigo="linha_inexistente",
            )
        )


# ---------------------------------------------------------------------------
# Descontos sustentaveis e piso zero
# ---------------------------------------------------------------------------


def test_sustainable_discounts_and_zero_floor() -> None:
    # PRONAMP 9,00% - 0,50 (CAR) - 0,50 (praticas) = 8,00%
    res_both = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_RIBEIRAO_PRETO_SP,
            area_total_ha=Decimal("100.00"),
            renda_bruta_anual_brl=Decimal("1000000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            possui_car_validado=True,
            adota_praticas_sustentaveis=True,
            valor_financiado_brl=Decimal("100000.00"),
        ),
        version_or_date="2026-12",
    )
    assert res_both.simulacao.desconto_car_pp == Decimal("0.50")
    assert res_both.simulacao.desconto_praticas_pp == Decimal("0.50")
    assert res_both.simulacao.desconto_total_aplicado_pp == Decimal("1.00")
    assert res_both.simulacao.taxa_efetiva_anual_pct == Decimal("8.00")
    assert res_both.simulacao.taxa_piso_zero_aplicado is False
    assert any("Descontos sustentáveis aplicados" in a for a in res_both.alertas)

    # Desabilitando descontos -> mantem 9,00%
    res_off = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_RIBEIRAO_PRETO_SP,
            area_total_ha=Decimal("100.00"),
            renda_bruta_anual_brl=Decimal("1000000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            possui_car_validado=True,
            adota_praticas_sustentaveis=True,
            aplicar_descontos_sustentaveis=False,
        ),
        version_or_date="2026-12",
    )
    assert res_off.simulacao.desconto_total_aplicado_pp == Decimal("0.00")
    assert res_off.simulacao.taxa_efetiva_anual_pct == Decimal("9.00")

    # PRONAF Grupo B 0,50% - 1,00 p.p. -> piso zero (0,00%) + alerta
    res_floor = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("5.00"),
            renda_bruta_anual_brl=Decimal("30000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            possui_caf_ativo=True,
            possui_car_validado=True,
            adota_praticas_sustentaveis=True,
            valor_financiado_brl=Decimal("10000.00"),
            prazo_total_meses=10,
        ),
        version_or_date="2026-12",
    )
    _assert_common_invariants(res_floor)
    assert res_floor.simulacao.taxa_nominal_anual_pct == Decimal("0.50")
    assert res_floor.simulacao.taxa_efetiva_anual_pct == Decimal("0.00")
    assert res_floor.simulacao.taxa_piso_zero_aplicado is True
    assert res_floor.simulacao.total_juros_brl == Decimal("0.00")
    assert any("Piso zero" in a for a in res_floor.alertas)


# ---------------------------------------------------------------------------
# Amortizacao SAC e Price com e sem carencia (Decimal exato, zero float)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("sistema", ["sac", "price"])
@pytest.mark.parametrize("carencia", [0, 3])
@pytest.mark.parametrize("juros_na_carencia", ["pagar", "capitalizar"])
def test_amortization_exact_invariants(
    sistema: str,
    carencia: int,
    juros_na_carencia: str,
) -> None:
    res = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_RIBEIRAO_PRETO_SP,
            area_total_ha=Decimal("100.00"),
            renda_bruta_anual_brl=Decimal("1000000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            valor_financiado_brl=Decimal("100000.00"),
            sistema_amortizacao=sistema,  # type: ignore[arg-type]
            prazo_total_meses=15,
            carencia_meses=carencia,
            juros_na_carencia=juros_na_carencia,  # type: ignore[arg-type]
        ),
        version_or_date="2026-12",
    )
    _assert_common_invariants(res)
    sim = res.simulacao
    if carencia == 0:
        assert sim.principal_apos_carencia_brl == Decimal("100000.00")
        assert sim.juros_carencia_brl == Decimal("0.00")
        assert sim.juros_capitalizados_carencia_brl == Decimal("0.00")
    elif juros_na_carencia == "pagar":
        assert sim.principal_apos_carencia_brl == Decimal("100000.00")
        assert sim.juros_carencia_brl > Decimal("0.00")
        assert sim.juros_capitalizados_carencia_brl == Decimal("0.00")
        assert all(p.prestacao_brl == p.juros_mes_brl for p in sim.parcelas[:carencia])
    else:
        assert sim.principal_apos_carencia_brl == Decimal("100000.00") + sim.juros_carencia_brl
        assert sim.juros_capitalizados_carencia_brl == sim.juros_carencia_brl
        assert all(p.prestacao_brl == Decimal("0.00") for p in sim.parcelas[:carencia])

    amort_rows = sim.parcelas[carencia:]
    if sistema == "sac":
        # Parcelas decrescentes no SAC (juros caem a cada mes)
        assert amort_rows[0].prestacao_brl > amort_rows[-1].prestacao_brl
        # Amortizacoes iguais exceto residuo na ultima parcela
        base = amort_rows[0].amortizacao_brl
        assert all(p.amortizacao_brl == base for p in amort_rows[:-1])
    else:
        # Prestacoes constantes na Price exceto residuo de centavos na ultima
        pmt = amort_rows[0].prestacao_brl
        assert all(p.prestacao_brl == pmt for p in amort_rows[:-1])
        assert abs(amort_rows[-1].prestacao_brl - pmt) <= Decimal("0.10")


def test_effective_monthly_rate_compounding_and_zero_edges() -> None:
    res = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_RIBEIRAO_PRETO_SP,
            area_total_ha=Decimal("100.00"),
            renda_bruta_anual_brl=Decimal("5000000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            valor_financiado_brl=Decimal("100000.00"),
            taxa_anual_override_pct=Decimal("12.00"),
            prazo_total_meses=12,
        ),
        version_or_date="2026-12",
    )
    # 12% a.a. composto => (1.12)^(1/12) - 1 = 0.00948879... => 0.948879% a.m.
    assert res.simulacao.taxa_efetiva_mensal_pct == Decimal("0.948879")
    i_m = res.simulacao.taxa_efetiva_mensal_pct / Decimal("100")
    annual_back = ((Decimal("1") + i_m) ** 12 - Decimal("1")) * Decimal("100")
    assert abs(annual_back - Decimal("12.00")) < Decimal("0.0001")

    # Taxa zero com Price
    res_zero_rate = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_RIBEIRAO_PRETO_SP,
            area_total_ha=Decimal("100.00"),
            renda_bruta_anual_brl=Decimal("1000000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            valor_financiado_brl=Decimal("1000.00"),
            sistema_amortizacao="price",
            taxa_anual_override_pct=Decimal("0"),
            prazo_total_meses=3,
        ),
        version_or_date="2026-12",
    )
    _assert_common_invariants(res_zero_rate)
    assert res_zero_rate.simulacao.total_juros_brl == Decimal("0.00")
    assert [p.amortizacao_brl for p in res_zero_rate.simulacao.parcelas] == [
        Decimal("333.33"),
        Decimal("333.33"),
        Decimal("333.34"),
    ]

    # Valor financiado zero
    res_zero_val = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_RIBEIRAO_PRETO_SP,
            area_total_ha=Decimal("50.00"),
            renda_bruta_anual_brl=Decimal("500000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            valor_financiado_brl=Decimal("0.00"),
            prazo_total_meses=6,
            carencia_meses=2,
        ),
        version_or_date="2026-12",
    )
    _assert_common_invariants(res_zero_val)
    assert res_zero_val.simulacao.total_pago_brl == Decimal("0.00")


# ---------------------------------------------------------------------------
# PROAGRO (Res. CMN 5.315/2026)
# ---------------------------------------------------------------------------


def test_proagro_rates_checklist_and_alerts() -> None:
    res = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("20.00"),
            renda_bruta_anual_brl=Decimal("150000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            possui_caf_ativo=True,
            valor_financiado_brl=Decimal("100000.00"),
            proagro_regime_hidrico="sequeiro",
            proagro_aliquota_pct=Decimal("4.00"),
            proagro_enquadrado_zarc=False,
            proagro_solicitacao_prorrogacao=True,
        ),
        version_or_date="2026-12",
    )
    pg = res.proagro
    assert pg.resolucao == "Resolução CMN nº 5.315/2026"
    assert pg.exige_zarc is True
    assert pg.permite_vistoria_unica is True
    assert pg.exige_foto_geoespacial is True
    assert pg.vincula_prorrogacao_custeio is True
    assert pg.aliquota_ref_min_pct == Decimal("2.50")
    assert pg.aliquota_ref_max_pct == Decimal("7.50")
    assert pg.adicional_estimado_min_brl == Decimal("2500.00")
    assert pg.adicional_estimado_max_brl == Decimal("7500.00")
    assert pg.adicional_estimado_brl == Decimal("4000.00")
    assert len(pg.checklist) == 4
    assert any("fora do ZARC" in a for a in res.alertas)
    assert any("prorrogação ou renegociação de custeio" in a for a in res.alertas)

    # Regime irrigado + valor custeio customizado
    res_irr = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("20.00"),
            renda_bruta_anual_brl=Decimal("150000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            proagro_regime_hidrico="irrigado",
            proagro_valor_custeio_brl=Decimal("80000.00"),
            proagro_enquadrado_zarc=True,
        ),
        version_or_date="2026-12",
    )
    assert res_irr.proagro.aliquota_ref_min_pct == Decimal("1.50")
    assert res_irr.proagro.aliquota_ref_max_pct == Decimal("4.50")
    assert res_irr.proagro.adicional_estimado_min_brl == Decimal("1200.00")
    assert res_irr.proagro.adicional_estimado_max_brl == Decimal("3600.00")
    assert res_irr.proagro.adicional_estimado_brl is None


# ---------------------------------------------------------------------------
# Garantia-Safra 2026/2027 (Lei 15.236/2025 + Dec. 12.889/2026 + Res. CG 2/2026)
# ---------------------------------------------------------------------------


def test_garantia_safra_excludes_rural_retirement_and_checks_trigger() -> None:
    # Renda bruta = R$ 3.000,00; aposentadoria rural = R$ 1.621,00 -> considerada = R$ 1.379,00
    # Teto 2026-12 = 1,5 * 1.621,00 = R$ 2.431,50 -> ELEGIVEL!
    res = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("20.00"),
            renda_bruta_anual_brl=Decimal("36000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            possui_caf_ativo=True,
            area_plantada_garantia_safra_ha=Decimal("2.00"),
            renda_familiar_mensal_brl=Decimal("3000.00"),
            aposentadoria_rural_mensal_brl=Decimal("1621.00"),
            cultura_garantia_safra="feijao",  # sem acento
            perda_municipal_estimada_pct=Decimal("40.00"),
        ),
        version_or_date="2026-12",
    )
    _assert_common_invariants(res)
    gs = res.garantia_safra
    assert res.provisional is False
    assert gs.provisional is False
    assert gs.elegivel is True
    assert gs.status_elegibilidade == "elegivel"
    assert gs.renda_max_mensal_brl == Decimal("2431.50")
    assert gs.aposentadoria_rural_excluida_brl == Decimal("1621.00")
    assert gs.renda_considerada_mensal_brl == Decimal("1379.00")
    assert gs.renda_elegivel is True
    assert gs.cultura_elegivel is True
    assert gs.gatilho_perda_pct == Decimal("40.00")
    assert gs.gatilho_acionado is True
    assert gs.contribuicao_agricultor_brl == Decimal("24.00")
    assert gs.beneficio_valor_brl == Decimal("1200.00")
    assert gs.retorno_sobre_cota_agricultor == Decimal("50.00")

    # Sem excluir aposentadoria rural (R$ 3.000,00 > R$ 2.431,50) -> INELEGIVEL
    res_fail = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("20.00"),
            renda_bruta_anual_brl=Decimal("36000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            area_plantada_garantia_safra_ha=Decimal("2.00"),
            renda_familiar_mensal_brl=Decimal("3000.00"),
            aposentadoria_rural_mensal_brl=Decimal("0.00"),
            perda_municipal_estimada_pct=Decimal("39.99"),
        ),
        version_or_date="2026-12",
    )
    assert res_fail.garantia_safra.elegivel is False
    assert res_fail.garantia_safra.renda_elegivel is False
    assert res_fail.garantia_safra.gatilho_acionado is False


@pytest.mark.parametrize(
    ("code_muni", "expected_uf_ok", "expected_muni_ok"),
    [
        (IBGE_MANAUS_AM, True, True),  # AM habilitado fora da SUDENE
        (IBGE_MONTES_CLAROS_MG, True, True),  # MG dentro da SUDENE
        (IBGE_BELO_HORIZONTE_MG, True, False),  # MG fora da SUDENE
        (IBGE_RIBEIRAO_PRETO_SP, False, False),
        (IBGE_PORTO_ALEGRE_RS, False, False),
    ],
)
def test_garantia_safra_geography_am_sudene_and_excluded_ufs(
    code_muni: int,
    expected_uf_ok: bool,
    expected_muni_ok: bool,
) -> None:
    res = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=code_muni,
            area_total_ha=Decimal("10.00"),
            renda_bruta_anual_brl=Decimal("20000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            possui_caf_ativo=True,
            area_plantada_garantia_safra_ha=Decimal("2.00"),
            renda_familiar_mensal_brl=Decimal("1000.00"),
        ),
        version_or_date="2026-12",
    )
    assert res.garantia_safra.uf_elegivel is expected_uf_ok
    assert res.garantia_safra.municipio_elegivel is expected_muni_ok
    assert res.garantia_safra.elegivel is expected_muni_ok


@pytest.mark.parametrize(
    ("area_plantada", "expected_ok"),
    [
        ("0.59", False),
        ("0.60", True),
        ("5.00", True),
        ("5.01", False),
    ],
)
def test_garantia_safra_planted_area_boundaries(area_plantada: str, expected_ok: bool) -> None:
    res = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("10.00"),
            renda_bruta_anual_brl=Decimal("20000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            possui_caf_ativo=True,
            area_plantada_garantia_safra_ha=Decimal(area_plantada),
            renda_familiar_mensal_brl=Decimal("1000.00"),
        ),
        version_or_date="2026-12",
    )
    assert res.garantia_safra.area_plantada_elegivel is expected_ok
    assert res.garantia_safra.elegivel is expected_ok


def test_garantia_safra_2027_provisional_sm_and_pending_status() -> None:
    res_27 = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("10.00"),
            renda_bruta_anual_brl=Decimal("25000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            possui_caf_ativo=True,
            area_plantada_garantia_safra_ha=Decimal("2.00"),
            renda_familiar_mensal_brl=Decimal("2550.00"),  # entre 2431,50 (2026) e 2614,50 (2027)
        ),
        version_or_date="2027-01",
    )
    assert res_27.provisional is False
    assert res_27.garantia_safra.provisional is False
    assert res_27.garantia_safra.salario_minimo_referencia_brl == Decimal("1743.00")
    assert res_27.garantia_safra.renda_max_mensal_brl == Decimal("2614.50")
    assert res_27.garantia_safra.elegivel is True
    assert not any("PROVISÓRIO" in a and "1.743,00" in a for a in res_27.alertas)

    # Pendente de confirmação quando area_plantada / renda não são informadas (com CAF ativo)
    res_pend = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("10.00"),
            renda_bruta_anual_brl=Decimal("25000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            possui_caf_ativo=True,
        ),
        version_or_date="2026-12",
    )
    assert res_pend.garantia_safra.status_elegibilidade == "pendente_confirmacao"
    assert res_pend.garantia_safra.elegivel is False
    assert len(res_pend.garantia_safra.criterios_pendentes) == 2

    # Cultura não coberta
    res_crop = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("10.00"),
            renda_bruta_anual_brl=Decimal("25000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            possui_caf_ativo=True,
            area_plantada_garantia_safra_ha=Decimal("2.00"),
            renda_familiar_mensal_brl=Decimal("1000.00"),
            cultura_garantia_safra="soja",
        ),
        version_or_date="2026-12",
    )
    assert res_crop.garantia_safra.cultura_elegivel is False
    assert res_crop.garantia_safra.elegivel is False


# ---------------------------------------------------------------------------
# Fallbacks mf_source, parametrizacao TOML, Zero-PII e validacoes
# ---------------------------------------------------------------------------


def test_mf_source_fallbacks_emit_explicit_alerts() -> None:
    for code in (IBGE_LAGOA_MIRIM_RS, IBGE_LAGOA_PATOS_RS):
        res = calcular_credito_safra(
            CreditoSafraInput(
                code_muni=code,
                area_total_ha=Decimal("50.00"),
                renda_bruta_anual_brl=Decimal("100000.00"),
                pct_renda_agropecuaria=Decimal("80.00"),
            )
        )
        assert res.mf_source == "area_operacional_ibge_fallback"
        assert any("corpo hídrico operacional do IBGE" in a for a in res.alertas)

    res_fn = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_FERNANDO_NORONHA_PE,
            area_total_ha=Decimal("5.00"),
            renda_bruta_anual_brl=Decimal("50000.00"),
            pct_renda_agropecuaria=Decimal("80.00"),
        )
    )
    assert res_fn.mf_source == "distrito_estadual_ref_fallback"
    assert any("Distrito Estadual" in a and "ADCT" in a for a in res_fn.alertas)
    assert any("ADCT" in c.norma and c.dispositivo == "Art. 15" for c in res_fn.citacoes)

    res_ben = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_BOA_ESPERANCA_MT,
            area_total_ha=Decimal("100.00"),
            renda_bruta_anual_brl=Decimal("500000.00"),
            pct_renda_agropecuaria=Decimal("80.00"),
        )
    )
    assert res_ben.mf_source == "incra_parent_municipality_fallback"
    assert any("municípios de origem" in a and "Sorriso" in a for a in res_ben.alertas)


def test_uses_injected_toml_params_without_hardcode() -> None:
    base = load_params("2026-12")
    custom = base.model_copy(
        update={
            "plano_safra": base.plano_safra.model_copy(
                update={"pronaf_b_limite_renda_bruta_anual": Decimal("40000.00")}
            ),
            "garantia_safra": base.garantia_safra.model_copy(
                update={"gatilho_perda_pct": Decimal("35.00")}
            ),
        }
    )
    res = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("10.00"),
            renda_bruta_anual_brl=Decimal("50000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            possui_caf_ativo=True,
            perda_municipal_estimada_pct=Decimal("36.00"),
        ),
        params=custom,
    )
    assert res.elegivel_pronaf_grupo_b is False
    assert res.garantia_safra.gatilho_perda_pct == Decimal("35.00")
    assert res.garantia_safra.gatilho_acionado is True

    with pytest.raises(ValueError, match="não ambos"):
        calcular_credito_safra(
            CreditoSafraInput(
                code_muni=IBGE_PETROLINA_PE,
                area_total_ha=Decimal("10.00"),
                renda_bruta_anual_brl=Decimal("50000.00"),
                pct_renda_agropecuaria=Decimal("90.00"),
            ),
            params=base,
            version_or_date="2026-12",
        )


def test_zero_pii_and_input_validation_rejections() -> None:
    base_kwargs: dict[str, Any] = {
        "code_muni": IBGE_PETROLINA_PE,
        "area_total_ha": Decimal("10.00"),
        "renda_bruta_anual_brl": Decimal("50000.00"),
        "pct_renda_agropecuaria": Decimal("90.00"),
    }

    pii_payloads = [
        {**base_kwargs, "cpf": "123.456.789-01"},
        {**base_kwargs, "cnpj": "12.345.678/0001-95"},
        {**base_kwargs, "codigo_car": "PE-2611101-AABBCCDD11223344556677889900EEFF"},
        {**base_kwargs, "ccir": "123.456.789.012-3"},
        {**base_kwargs, "nirf": "1.234.567-8"},
        {**base_kwargs, "caf": "SDW1234567890"},
        {**base_kwargs, "numero_dap": "123456"},
        {**base_kwargs, "matricula_imovel": "12345"},
        {**base_kwargs, "agencia": "1234"},
        {**base_kwargs, "conta_bancaria": "56789-0"},
        {**base_kwargs, "coordenadas": "-9.3891,-40.5030"},
        {**base_kwargs, "cultura_garantia_safra": "CAF 1234567890"},
        {**base_kwargs, "linha_codigo": "123.456.789-01"},
        {**base_kwargs, "possui_caf_ativo": "SDW1234567890"},
        {**base_kwargs, "possui_car_validado": "PE-2611101-AABBCCDD11223344556677889900EEFF"},
        {**base_kwargs, "campo_extra": "proibido"},
    ]
    for bad in pii_payloads:
        with pytest.raises(ValidationError):
            CreditoSafraInput.model_validate(bad)

    # float rejeitado
    with pytest.raises(ValidationError, match="float"):
        CreditoSafraInput.model_validate({**base_kwargs, "valor_financiado_brl": 1000.5})

    # Consistencia temporal / fisica
    with pytest.raises(ValidationError, match="carencia_meses"):
        CreditoSafraInput(**base_kwargs, prazo_total_meses=12, carencia_meses=12)

    with pytest.raises(ValidationError, match="area_plantada_garantia_safra_ha"):
        CreditoSafraInput(**base_kwargs, area_plantada_garantia_safra_ha=Decimal("10.01"))

    with pytest.raises(ValidationError, match="aposentadoria_rural_mensal_brl"):
        CreditoSafraInput(
            **base_kwargs,
            renda_familiar_mensal_brl=Decimal("1000.00"),
            aposentadoria_rural_mensal_brl=Decimal("1500.00"),
        )

    with pytest.raises(ValidationError, match="renda_familiar_mensal_brl"):
        CreditoSafraInput(**base_kwargs, aposentadoria_rural_mensal_brl=Decimal("1000.00"))


def test_citations_and_dates() -> None:
    res = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("10.00"),
            renda_bruta_anual_brl=Decimal("50000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            possui_caf_ativo=True,
        ),
        version_or_date="2026-12",
    )
    assert res.safra == "2026/2027"
    assert res.vigencia_inicio == date(2026, 7, 1)
    assert res.vigencia_fim == date(2027, 6, 30)
    normas = " | ".join(c.norma for c in res.citacoes)
    assert "Lei nº 11.326/2006" in normas
    assert "5.314/2026" in normas
    assert "5.315/2026" in normas
    assert "5.324/2026" in normas
    assert "15.236/2025" in normas
    assert "12.889/2026" in normas
    assert "CG/GS nº 2/2026" in normas


# ---------------------------------------------------------------------------
# Regressão de revisão: pt-BR, limites, estados_fora_sudene, CAF e bordas
# ---------------------------------------------------------------------------


def test_garantia_safra_requires_caf_and_formats_pt_br_commas() -> None:
    res = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("220.01"),
            renda_bruta_anual_brl=Decimal("20000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            possui_caf_ativo=False,
            area_plantada_garantia_safra_ha=Decimal("5.01"),
            renda_familiar_mensal_brl=Decimal("1000.00"),
        ),
        version_or_date="2026-12",
    )
    gs = res.garantia_safra
    assert gs.elegivel is False
    assert gs.status_elegibilidade == "inelegivel"
    assert gs.area_imovel_elegivel is False
    assert any("CAF/DAP ativo" in m for m in gs.motivos_inelegibilidade)
    assert any("220,01 ha" in m and "220,0 ha" in m for m in gs.motivos_inelegibilidade)
    assert any(
        "5,01 ha" in m and "0,6 ha" in m and "5,0 ha" in m for m in gs.motivos_inelegibilidade
    )
    assert all("220.01" not in m and "5.01" not in m for m in gs.motivos_inelegibilidade)


def test_garantia_safra_custom_estados_fora_sudene_and_edge_params() -> None:
    base = load_params("2026-12")

    # Remove AM de estados_fora_sudene -> Manaus deixa de ser elegível
    no_am = base.model_copy(
        update={
            "garantia_safra": base.garantia_safra.model_copy(update={"estados_fora_sudene": []})
        }
    )
    res_no_am = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_MANAUS_AM,
            area_total_ha=Decimal("10.00"),
            renda_bruta_anual_brl=Decimal("20000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            possui_caf_ativo=True,
            area_plantada_garantia_safra_ha=Decimal("2.00"),
            renda_familiar_mensal_brl=Decimal("1000.00"),
        ),
        params=no_am,
    )
    assert res_no_am.garantia_safra.uf_elegivel is True
    assert res_no_am.garantia_safra.municipio_elegivel is False
    assert res_no_am.garantia_safra.elegivel is False

    # exclui_aposentadoria_rural=False e contribuicao_agricultor=0
    custom = base.model_copy(
        update={
            "garantia_safra": base.garantia_safra.model_copy(
                update={
                    "exclui_aposentadoria_rural": False,
                    "contribuicao_agricultor": Decimal("0.00"),
                }
            )
        }
    )
    res_custom = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("10.00"),
            renda_bruta_anual_brl=Decimal("20000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            possui_caf_ativo=True,
            area_plantada_garantia_safra_ha=Decimal("2.00"),
            renda_familiar_mensal_brl=Decimal("3000.00"),
            aposentadoria_rural_mensal_brl=Decimal("1621.00"),
        ),
        params=custom,
    )
    assert res_custom.garantia_safra.aposentadoria_rural_excluida_brl == Decimal("0.00")
    assert res_custom.garantia_safra.renda_considerada_mensal_brl == Decimal("3000.00")
    assert res_custom.garantia_safra.renda_elegivel is False
    assert res_custom.garantia_safra.retorno_sobre_cota_agricultor is None

    # ES possui municípios em SUDENE, mas não integra estados_habilitados
    res_es = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_ES_SUDENE,
            area_total_ha=Decimal("10.00"),
            renda_bruta_anual_brl=Decimal("20000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            possui_caf_ativo=True,
            area_plantada_garantia_safra_ha=Decimal("2.00"),
            renda_familiar_mensal_brl=Decimal("1000.00"),
        ),
        version_or_date="2026-12",
    )
    assert res_es.sudene is True
    assert res_es.garantia_safra.uf_elegivel is False
    assert res_es.garantia_safra.municipio_elegivel is False
    assert res_es.garantia_safra.elegivel is False


def test_max_bounds_and_schedule_extreme_edges() -> None:
    max_brl = Decimal("1000000000000.00")
    res_max = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_RIBEIRAO_PRETO_SP,
            area_total_ha=Decimal("100.00"),
            renda_bruta_anual_brl=Decimal("5000000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            valor_financiado_brl=max_brl,
            sistema_amortizacao="price",
            prazo_total_meses=12,
            carencia_meses=3,
            juros_na_carencia="capitalizar",
        ),
        version_or_date="2026-12",
    )
    _assert_common_invariants(res_max)
    assert all("E" not in a and "e+" not in a for a in res_max.alertas)

    with pytest.raises(ValidationError):
        CreditoSafraInput(
            code_muni=IBGE_RIBEIRAO_PRETO_SP,
            area_total_ha=Decimal("100.00"),
            renda_bruta_anual_brl=Decimal("5000000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            valor_financiado_brl=Decimal("1000000000000.01"),
        )

    with pytest.raises(ValidationError):
        CreditoSafraInput(
            code_muni=IBGE_RIBEIRAO_PRETO_SP,
            area_total_ha=Decimal("100000000.01"),
            renda_bruta_anual_brl=Decimal("5000000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
        )

    # prazo=1, carencia=0
    res_1m = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_RIBEIRAO_PRETO_SP,
            area_total_ha=Decimal("10.00"),
            renda_bruta_anual_brl=Decimal("100000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            valor_financiado_brl=Decimal("1000.00"),
            prazo_total_meses=1,
            carencia_meses=0,
        ),
        version_or_date="2026-12",
    )
    _assert_common_invariants(res_1m)

    # carencia = prazo - 1
    res_last = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_RIBEIRAO_PRETO_SP,
            area_total_ha=Decimal("10.00"),
            renda_bruta_anual_brl=Decimal("100000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            valor_financiado_brl=Decimal("1000.00"),
            prazo_total_meses=6,
            carencia_meses=5,
            juros_na_carencia="capitalizar",
        ),
        version_or_date="2026-12",
    )
    _assert_common_invariants(res_last)

    # 0,50% - 0,50 p.p. == 0,00% exato (sem acionar piso zero)
    res_exact_zero = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("10.00"),
            renda_bruta_anual_brl=Decimal("30000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            possui_caf_ativo=True,
            possui_car_validado=True,
            adota_praticas_sustentaveis=False,
            valor_financiado_brl=Decimal("10000.00"),
        ),
        version_or_date="2026-12",
    )
    assert res_exact_zero.simulacao.taxa_efetiva_anual_pct == Decimal("0.00")
    assert res_exact_zero.simulacao.taxa_piso_zero_aplicado is False
    assert any("microcrédito e investimento" in a for a in res_exact_zero.alertas)


def test_exact_mf_rounding_boundary_grupo_b_cap_and_alerts() -> None:
    # 40,0004 ha em Ribeirão Preto/SP (MF=10 ha): arredonda para 4,0000 MF, mas excede 4,0 MF!
    res_unrounded = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_RIBEIRAO_PRETO_SP,
            area_total_ha=Decimal("40.0004"),
            renda_bruta_anual_brl=Decimal("200000.00"),
            pct_renda_agropecuaria=Decimal("60.00"),
            possui_caf_ativo=True,
        ),
        version_or_date="2026-12",
    )
    assert res_unrounded.modulos_fiscais == Decimal("4.0000")
    assert res_unrounded.atende_criterios_area_renda_pronaf is False
    assert res_unrounded.enquadramento_plano_safra == "empresarial"

    # PRONAF sem CAF com 50% <= pct_renda < 80% cai em empresarial com alerta CAF
    res_no_caf_emp = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_RIBEIRAO_PRETO_SP,
            area_total_ha=Decimal("20.00"),
            renda_bruta_anual_brl=Decimal("100000.00"),
            pct_renda_agropecuaria=Decimal("60.00"),
            possui_caf_ativo=False,
        ),
        version_or_date="2026-12",
    )
    assert res_no_caf_emp.atende_criterios_area_renda_pronaf is True
    assert res_no_caf_emp.enquadramento_plano_safra == "empresarial"
    assert any("CAF/DAP ativo" in a for a in res_no_caf_emp.alertas)

    # PRONAF Grupo B teto operacional R$ 74.000,00 vs R$ 74.000,01
    res_b_ok = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("10.00"),
            renda_bruta_anual_brl=Decimal("40000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            possui_caf_ativo=True,
            linha_codigo="pronaf_grupo_b",
            valor_financiado_brl=Decimal("74000.00"),
        ),
        version_or_date="2026-12",
    )
    assert res_b_ok.simulacao.linha_elegivel is True
    assert any("MCR 8-1" in a for a in res_b_ok.alertas)

    res_b_over = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("10.00"),
            renda_bruta_anual_brl=Decimal("40000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            possui_caf_ativo=True,
            linha_codigo="pronaf_grupo_b",
            valor_financiado_brl=Decimal("74000.01"),
        ),
        version_or_date="2026-12",
    )
    assert res_b_over.simulacao.linha_elegivel is False
    assert any("74.000,00" in m for m in res_b_over.simulacao.motivos_inelegibilidade_linha)

    # PRONAF Jovem alerta MCR 10-10
    res_jovem = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("10.00"),
            renda_bruta_anual_brl=Decimal("100000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            possui_caf_ativo=True,
            linha_codigo="pronaf_jovem",
            valor_financiado_brl=Decimal("50000.00"),
        ),
        version_or_date="2026-12",
    )
    assert any("PRONAF Jovem" in a and "MCR 10-10" in a for a in res_jovem.alertas)


def test_proagro_edges_unknown_ibge_and_strict_inputs() -> None:
    res_pg = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("10.00"),
            renda_bruta_anual_brl=Decimal("100000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            proagro_valor_custeio_brl=Decimal("0.00"),
            proagro_aliquota_pct=Decimal("0.00"),
            proagro_enquadrado_zarc=None,
        ),
        version_or_date="2026-12",
    )
    assert res_pg.proagro.adicional_estimado_min_brl == Decimal("0.00")
    assert res_pg.proagro.adicional_estimado_max_brl == Decimal("0.00")
    assert res_pg.proagro.adicional_estimado_brl == Decimal("0.00")
    assert any("confirme a conformidade integral com o ZARC" in a for a in res_pg.alertas)

    # IBGE desconhecido
    with pytest.raises(KeyError, match="9999999"):
        calcular_credito_safra(
            CreditoSafraInput(
                code_muni=9999999,
                area_total_ha=Decimal("10.00"),
                renda_bruta_anual_brl=Decimal("50000.00"),
                pct_renda_agropecuaria=Decimal("90.00"),
            )
        )

    # code_muni inválido (6 dígitos / bool / float)
    for bad_code in (123456, True, 2611101.0):
        with pytest.raises(ValidationError):
            CreditoSafraInput.model_validate(
                {
                    "code_muni": bad_code,
                    "area_total_ha": Decimal("10.00"),
                    "renda_bruta_anual_brl": Decimal("50000.00"),
                    "pct_renda_agropecuaria": Decimal("90.00"),
                }
            )

    # StrictBool rejeita 1 / 0 / "1" / "0"
    for bad_bool in (1, 0, "1", "0"):
        with pytest.raises(ValidationError):
            CreditoSafraInput.model_validate(
                {
                    "code_muni": IBGE_PETROLINA_PE,
                    "area_total_ha": Decimal("10.00"),
                    "renda_bruta_anual_brl": Decimal("50000.00"),
                    "pct_renda_agropecuaria": Decimal("90.00"),
                    "possui_caf_ativo": bad_bool,
                }
            )
        with pytest.raises(ValidationError):
            CreditoSafraInput.model_validate(
                {
                    "code_muni": IBGE_PETROLINA_PE,
                    "area_total_ha": Decimal("10.00"),
                    "renda_bruta_anual_brl": Decimal("50000.00"),
                    "pct_renda_agropecuaria": Decimal("90.00"),
                    "possui_car_validado": bad_bool,
                }
            )


def _write_sicor_fixture(out_dir: Path) -> Path:
    import gzip
    import hashlib
    import json

    out_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "ifs": {
            "1": ["Banco do Brasil S.A.", "banco_publico"],
            "2": ["Sicoob (Sistema Cooperativo)", "cooperativa"],
        },
        "juros_uf": {
            "PE": {
                "pronaf": {
                    "custeio": {
                        "n": 30,
                        "vol": "1800000.00",
                        "p25": "3.00",
                        "p50": "4.25",
                        "p75": "5.00",
                        "mp": "4.10",
                        "pos_pct": "10.00",
                        "z_pct": "0.00",
                        "vl_ha": "1800.00",
                    }
                },
                "demais": {
                    "custeio": {
                        "n": 25,
                        "vol": "25000000.00",
                        "p25": "10.50",
                        "p50": "12.00",
                        "p75": "13.50",
                        "mp": "11.90",
                        "pos_pct": "20.00",
                        "z_pct": "0.00",
                    }
                },
            }
        },
        "ifs_uf": {
            "PE": {
                "pronaf": [[1, 20, "66.67", "70.00", "4.25"], [2, 10, "33.33", "30.00", "4.50"]],
                "demais": [[1, 15, "60.00", "65.00", "12.00"], [2, 10, "40.00", "35.00", "12.50"]],
            }
        },
        "ifs_muni": {
            "2611101": {
                "pronaf": {"n": 30, "p50": "4.25", "ifs": [[2, 18, "60.00"], [1, 12, "40.00"]]},
                "demais": {"n": 10, "ifs": [[2, 10, "100.00"]]},
            }
        },
        "proagro_uf": {
            "PE": [
                {
                    "c": "feijao",
                    "m": "proagro_mais",
                    "n": 14,
                    "enq": "140000.00",
                    "adic": "7000.00",
                    "cop": 3,
                    "fcop": "21.43",
                    "cob": "8400.00",
                    "sin_adic": "120.00",
                    "sin_cust": "6.00",
                }
            ]
        },
    }
    uncomp = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode(
        "utf-8"
    )
    comp = gzip.compress(uncomp, compresslevel=9, mtime=0)
    manifest = {
        "schema_version": "campo-br-sicor-v1",
        "status": "ok",
        "gerado_em": "2027-01-02T04:00:00-03:00",
        "fonte": "Banco Central do Brasil — SICOR/PROAGRO (Dados Abertos)",
        "license": "Dados Abertos BCB (Lei 12.527/2011)",
        "source_url": (
            "https://www.bcb.gov.br/estabilidadefinanceira/creditorural?modalAberto=sobre_sicor"
        ),
        "safra_credito": "2025/2026",
        "safras_proagro": ["2022/2023", "2023/2024", "2024/2025"],
        "min_n_bucket": 10,
        "min_n_quartis": 20,
        "filename": "sicor-resumo.json.gz",
        "sha256": hashlib.sha256(comp).hexdigest().lower(),
        "size_bytes": len(comp),
        "uncompressed_size_bytes": len(uncomp),
        "ufs_count": 1,
        "municipios_count": 1,
        "ifs_count": 2,
        "proagro_series_count": 1,
        "embedded_in_wheel": True,
        "notas": [],
    }
    (out_dir / "sicor-resumo.json.gz").write_bytes(comp)
    (out_dir / "sicor-manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return out_dir


def test_credito_safra_integracao_sicor_e_retrocompatibilidade(tmp_path: Path) -> None:
    from campo_br.catalog.sicor import SICOR_AVISO_PADRAO

    # Sem sicor_local_dir (manifesto embutido aguardando_coleta): retrocompatível
    base_res = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("10.00"),
            renda_bruta_anual_brl=Decimal("100000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            possui_caf_ativo=True,
            valor_financiado_brl=Decimal("50000.00"),
        ),
        version_or_date="2026-12",
    )
    assert base_res.referencia_sicor is None
    assert base_res.diferenca_p50_vs_teto_pp is None

    # Com dados SICOR sintéticos: spread exato Decimal, top IFs, PROAGRO e aviso legal
    sicor_dir = _write_sicor_fixture(tmp_path / "sicor")
    res_sicor = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("10.00"),
            renda_bruta_anual_brl=Decimal("100000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            possui_caf_ativo=True,
            valor_financiado_brl=Decimal("50000.00"),
            cultura_garantia_safra="feijão",
        ),
        version_or_date="2026-12",
        sicor_local_dir=sicor_dir,
    )
    # Cálculos SAC/Price permanecem idênticos ao baseline
    assert res_sicor.simulacao == base_res.simulacao
    assert res_sicor.referencia_sicor is not None
    assert res_sicor.referencia_sicor.nivel_geografico_ifs == "municipio"
    assert res_sicor.referencia_sicor.escopo_ifs == "credito_publico_e_proagro"
    expected_diff = (Decimal("4.25") - res_sicor.simulacao.taxa_nominal_anual_pct).quantize(
        Decimal("0.01")
    )
    assert res_sicor.diferenca_p50_vs_teto_pp == expected_diff
    assert any("Sicoob (Sistema Cooperativo)" in a for a in res_sicor.alertas)
    assert any("PROAGRO empírico" in a and "feijao" in a for a in res_sicor.alertas)
    assert SICOR_AVISO_PADRAO in res_sicor.alertas

    # Perfil empresarial prioriza ifs_uf (universo completo) e suporta cultura_credito
    res_emp = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("100.00"),
            renda_bruta_anual_brl=Decimal("5000000.00"),
            pct_renda_agropecuaria=Decimal("95.00"),
            cultura_credito="Feijão",
        ),
        version_or_date="2026-12",
        sicor_local_dir=sicor_dir,
    )
    assert res_emp.enquadramento_plano_safra == "empresarial"
    assert res_emp.referencia_sicor is not None
    assert res_emp.referencia_sicor.nivel_geografico_ifs == "uf"
    assert res_emp.referencia_sicor.escopo_ifs == "universo_completo_uf"
    assert res_emp.referencia_sicor.instituicoes_ativas[0].nome == "Banco do Brasil S.A."
    assert any("UF PE (universo completo)" in a for a in res_emp.alertas)


def test_credito_safra_proagro_guard_and_modality_selection(tmp_path: Path) -> None:
    import gzip
    import hashlib
    import json

    out_dir = tmp_path / "sicor_mod"
    out_dir.mkdir()
    payload = {
        "ifs": {"1": ["Banco do Brasil S.A.", "banco_publico"]},
        "juros_uf": {},
        "ifs_uf": {
            "PE": {
                "pronaf": [[1, 15, "100.00", "100.00", "4.00"]],
                "pronamp": [[1, 15, "100.00", "100.00", "8.00"]],
                "demais": [[1, 15, "100.00", "100.00", "12.00"]],
            }
        },
        "ifs_muni": {},
        "proagro_uf": {
            "PE": [
                {
                    "c": "feijao",
                    "m": "proagro_mais",
                    "n": 25,
                    "enq": "250000.00",
                    "adic": "12500.00",
                    "cop": 5,
                    "fcop": "20.00",
                    "cob": "15000.00",
                    "sin_adic": "120.00",
                    "sin_cust": "6.00",
                },
                {
                    "c": "feijao",
                    "m": "proagro_tradicional",
                    "n": 12,
                    "enq": "240000.00",
                    "adic": "12000.00",
                    "cop": 1,
                    "fcop": "8.33",
                    "cob": "6000.00",
                    "sin_adic": "50.00",
                    "sin_cust": "2.50",
                },
            ]
        },
    }
    uncomp = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode(
        "utf-8"
    )
    comp = gzip.compress(uncomp, compresslevel=9, mtime=0)
    (out_dir / "sicor-resumo.json.gz").write_bytes(comp)
    (out_dir / "sicor-manifest.json").write_text(
        json.dumps(
            {
                "schema_version": "campo-br-sicor-v1",
                "status": "ok",
                "gerado_em": "2027-01-02T04:00:00-03:00",
                "fonte": "Banco Central do Brasil — SICOR/PROAGRO (Dados Abertos)",
                "license": "Dados Abertos BCB (Lei 12.527/2011)",
                "source_url": (
                    "https://www.bcb.gov.br/estabilidadefinanceira/"
                    "creditorural?modalAberto=sobre_sicor"
                ),
                "safra_credito": "2025/2026",
                "safras_proagro": ["2022/2023", "2023/2024", "2024/2025"],
                "min_n_bucket": 10,
                "min_n_quartis": 20,
                "filename": "sicor-resumo.json.gz",
                "sha256": hashlib.sha256(comp).hexdigest().lower(),
                "size_bytes": len(comp),
                "uncompressed_size_bytes": len(uncomp),
                "ufs_count": 1,
                "municipios_count": 0,
                "ifs_count": 1,
                "proagro_series_count": 2,
                "embedded_in_wheel": True,
                "notas": [],
            }
        ),
        encoding="utf-8",
    )

    # Sem cultura informada: NÃO deve emitir alerta PROAGRO empírico
    res_no_cult = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("10.00"),
            renda_bruta_anual_brl=Decimal("100000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            possui_caf_ativo=True,
        ),
        version_or_date="2026-12",
        sicor_local_dir=out_dir,
    )
    assert res_no_cult.referencia_sicor is not None
    assert len(res_no_cult.referencia_sicor.proagro_resumo) == 2
    assert not any("PROAGRO empírico" in a for a in res_no_cult.alertas)

    # PRONAF com cultura -> escolhe proagro_mais
    res_pronaf = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("10.00"),
            renda_bruta_anual_brl=Decimal("100000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            possui_caf_ativo=True,
            cultura_credito="feijao",
        ),
        version_or_date="2026-12",
        sicor_local_dir=out_dir,
    )
    assert any("PROAGRO empírico" in a and "proagro_mais" in a for a in res_pronaf.alertas)
    assert not any(
        "PROAGRO empírico" in a and "proagro_tradicional" in a for a in res_pronaf.alertas
    )

    # PRONAMP com cultura -> escolhe proagro_tradicional (mesmo com proagro_mais tendo mais ops)
    res_pronamp = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("50.00"),
            renda_bruta_anual_brl=Decimal("1000000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            possui_caf_ativo=False,
            cultura_credito="feijao",
        ),
        version_or_date="2026-12",
        sicor_local_dir=out_dir,
    )
    assert res_pronamp.enquadramento_plano_safra == "pronamp"
    assert any("PROAGRO empírico" in a and "proagro_tradicional" in a for a in res_pronamp.alertas)
    assert not any("PROAGRO empírico" in a and "proagro_mais" in a for a in res_pronamp.alertas)

    # Empresarial com cultura -> escolhe proagro_tradicional
    res_emp = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("100.00"),
            renda_bruta_anual_brl=Decimal("5000000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            cultura_credito="feijao",
        ),
        version_or_date="2026-12",
        sicor_local_dir=out_dir,
    )
    assert res_emp.enquadramento_plano_safra == "empresarial"
    assert any("PROAGRO empírico" in a and "proagro_tradicional" in a for a in res_emp.alertas)


def test_wbs_14_8_credito_safra_polish_and_edge_cases(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import gzip
    import hashlib
    import json

    # 1. Rejeição de caracteres de controle e max_length=80 nas culturas
    for field_name in ("cultura_credito", "cultura_garantia_safra"):
        for bad_val in ("soja\x00", "milho\n", "arroz\t", "trigo\r", "a" * 81):
            with pytest.raises(ValidationError):
                CreditoSafraInput.model_validate(
                    {
                        "code_muni": IBGE_PETROLINA_PE,
                        "area_total_ha": Decimal("10.00"),
                        "renda_bruta_anual_brl": Decimal("100000.00"),
                        "pct_renda_agropecuaria": Decimal("90.00"),
                        field_name: bad_val,
                    }
                )

    sicor_dir = _write_sicor_fixture(tmp_path / "sicor_p")

    # 2. Propagação fail-closed de ValueError (SHA-256 corrompido / symlink)
    bad_dir = tmp_path / "sicor_bad"
    bad_dir.mkdir()
    (bad_dir / "sicor-manifest.json").write_text(
        (sicor_dir / "sicor-manifest.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (bad_dir / "sicor-resumo.json.gz").symlink_to(sicor_dir / "sicor-resumo.json.gz")
    with pytest.raises(ValueError, match="Acesso seguro recusado"):
        calcular_credito_safra(
            CreditoSafraInput(
                code_muni=IBGE_PETROLINA_PE,
                area_total_ha=Decimal("10.00"),
                renda_bruta_anual_brl=Decimal("100000.00"),
                pct_renda_agropecuaria=Decimal("90.00"),
            ),
            version_or_date="2026-12",
            sicor_local_dir=bad_dir,
        )

    # 3. Fallback gracioso em FileNotFoundError
    def _raise_fnf(*_args: Any, **_kwargs: Any) -> Any:
        raise FileNotFoundError("ausente")

    monkeypatch.setattr("campo_br.rules.credito_safra.get_sicor_municipio", _raise_fnf)
    res_fnf = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("10.00"),
            renda_bruta_anual_brl=Decimal("100000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
        ),
        version_or_date="2026-12",
    )
    assert res_fnf.referencia_sicor is None
    assert res_fnf.diferenca_p50_vs_teto_pp is None
    monkeypatch.undo()

    # 4. Override: formatação '+' / '-' / '0' e wording "taxa simulada (override)"
    #    (no fixture PE pronaf custeio, P50 = 4.25%)
    for override_val, expected_token in (
        (Decimal("3.00"), "diferença +1,25 p.p."),
        (Decimal("5.00"), "diferença -0,75 p.p."),
        (Decimal("4.25"), "diferença 0,00 p.p."),
    ):
        res_ov = calcular_credito_safra(
            CreditoSafraInput(
                code_muni=IBGE_PETROLINA_PE,
                area_total_ha=Decimal("10.00"),
                renda_bruta_anual_brl=Decimal("100000.00"),
                pct_renda_agropecuaria=Decimal("90.00"),
                possui_caf_ativo=True,
                taxa_anual_override_pct=override_val,
                cultura_credito="feijao",
            ),
            version_or_date="2026-12",
            sicor_local_dir=sicor_dir,
        )
        assert any("taxa simulada (override)" in a and expected_token in a for a in res_ov.alertas)
        assert any("taxa de sinistro s/ custeio 6,00%" in a for a in res_ov.alertas)

    # 5. Linha inelegível / enquadramento cruzado omite diferenca_p50_vs_teto_pp
    res_cross = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("10.00"),
            renda_bruta_anual_brl=Decimal("100000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            possui_caf_ativo=True,
            linha_codigo="pronamp_geral",
        ),
        version_or_date="2026-12",
        sicor_local_dir=sicor_dir,
    )
    assert res_cross.simulacao.linha_enquadramento == "pronamp"
    assert res_cross.enquadramento_plano_safra == "pronaf"
    assert res_cross.diferenca_p50_vs_teto_pp is None
    assert not any("taxa P50 praticada" in a for a in res_cross.alertas)

    # 6. taxa_praticada sem p50_pct -> omite diferenca_p50_vs_teto_pp
    no_p50_dir = tmp_path / "sicor_nop50"
    no_p50_dir.mkdir()
    no_p50_payload = {
        "ifs": {"1": ["Banco do Brasil S.A.", "banco_publico"]},
        "juros_uf": {
            "PE": {
                "pronaf": {
                    "custeio": {
                        "n": 12,
                        "vol": "100000.00",
                        "pos_pct": "100.00",
                        "z_pct": "0.00",
                    }
                }
            }
        },
        "ifs_uf": {"PE": {"pronaf": [[1, 12, "100.00", "100.00", None]]}},
        "ifs_muni": {},
        "proagro_uf": {},
    }
    np_uncomp = json.dumps(
        no_p50_payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")
    np_comp = gzip.compress(np_uncomp, compresslevel=9, mtime=0)
    (no_p50_dir / "sicor-resumo.json.gz").write_bytes(np_comp)
    (no_p50_dir / "sicor-manifest.json").write_text(
        json.dumps(
            {
                "schema_version": "campo-br-sicor-v1",
                "status": "ok",
                "gerado_em": "2027-01-02T04:00:00-03:00",
                "fonte": "Banco Central do Brasil — SICOR/PROAGRO (Dados Abertos)",
                "license": "Dados Abertos BCB (Lei 12.527/2011)",
                "source_url": (
                    "https://www.bcb.gov.br/estabilidadefinanceira/"
                    "creditorural?modalAberto=sobre_sicor"
                ),
                "safra_credito": "2025/2026",
                "safras_proagro": ["2022/2023", "2023/2024", "2024/2025"],
                "min_n_bucket": 10,
                "min_n_quartis": 20,
                "filename": "sicor-resumo.json.gz",
                "sha256": hashlib.sha256(np_comp).hexdigest().lower(),
                "size_bytes": len(np_comp),
                "uncompressed_size_bytes": len(np_uncomp),
                "ufs_count": 1,
                "municipios_count": 0,
                "ifs_count": 1,
                "proagro_series_count": 0,
                "embedded_in_wheel": True,
                "notas": [],
            }
        ),
        encoding="utf-8",
    )
    res_np = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=IBGE_PETROLINA_PE,
            area_total_ha=Decimal("10.00"),
            renda_bruta_anual_brl=Decimal("100000.00"),
            pct_renda_agropecuaria=Decimal("90.00"),
            possui_caf_ativo=True,
        ),
        version_or_date="2026-12",
        sicor_local_dir=no_p50_dir,
    )
    assert res_np.referencia_sicor is not None
    assert res_np.referencia_sicor.taxa_praticada is not None
    assert res_np.referencia_sicor.taxa_praticada.p50_pct is None
    assert res_np.diferenca_p50_vs_teto_pp is None
