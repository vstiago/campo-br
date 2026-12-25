"""Testes determinísticos do módulo FUNRURAL 2026/2027 (comercialização vs. folha)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from campo_br.core.citations import AVISO_LEGAL_CAMPO
from campo_br.models import FunruralInput, FunruralResult, PerfilFunrural
from campo_br.params import load_params
from campo_br.rules import calcular_funrural


def _assert_no_float_recursive(value: Any, path: str = "root") -> None:
    assert not isinstance(value, float), f"float encontrado em {path}: {value!r}"
    if isinstance(value, dict):
        for k, v in value.items():
            _assert_no_float_recursive(v, f"{path}.{k}")
    elif isinstance(value, list | tuple):
        for idx, item in enumerate(value):
            _assert_no_float_recursive(item, f"{path}[{idx}]")


def _assert_invariants(res: FunruralResult, expected_receita: Decimal) -> None:
    assert res.receita_jan_fev_brl + res.receita_mar_dez_brl == expected_receita
    assert (
        res.comercializacao_prev_rat_brl + res.comercializacao_senar_brl
        == res.comercializacao_total_brl
    )
    assert res.folha_prev_rat_brl + res.folha_senar_sobre_comercializacao_brl == res.folha_total_brl
    assert res.aviso_legal == AVISO_LEGAL_CAMPO
    _assert_no_float_recursive(res.model_dump())


def test_pf_2026_12_consolidated_flat_rate() -> None:
    res = calcular_funrural(
        FunruralInput(
            perfil="pf_contribuinte_individual",
            receita_bruta_anual_brl=Decimal("1000000.00"),
            folha_salarial_anual_brl=Decimal("50000.00"),
        ),
        version_or_date="2026-12",
    )
    _assert_invariants(res, Decimal("1000000.00"))
    assert res.versao_parametros == "2026-12"
    assert res.ano_referencia == 2026
    assert res.provisional is False
    assert res.aliquota_mar_dez_provisoria is False
    assert res.aliquota_jan_fev_pct == Decimal("1.63")
    assert res.aliquota_mar_dez_pct == Decimal("1.63")
    assert res.aliquota_efetiva_comercializacao_pct == Decimal("1.6300")
    assert res.comercializacao_prev_rat_brl == Decimal("14300.00")
    assert res.comercializacao_senar_brl == Decimal("2000.00")
    assert res.comercializacao_total_brl == Decimal("16300.00")
    assert res.folha_elegivel_opcao is True
    assert res.folha_aliquota_patronal_rat_fap_pct == Decimal("22.0000")
    assert res.folha_prev_rat_brl == Decimal("11000.00")
    # PF mantém SENAR 0,20% sobre comercialização mesmo na opção pela folha
    assert res.folha_senar_sobre_comercializacao_brl == Decimal("2000.00")
    assert res.folha_total_brl == Decimal("13000.00")
    assert res.opcao_mais_economica == "folha"
    assert res.economia_anual_brl == Decimal("3300.00")
    # Ponto de equilíbrio PF compara apenas prev + RAT: 14300 / 0.22 = 65000.00
    assert res.ponto_equilibrio_folha_brl == Decimal("65000.00")
    assert res.ponto_equilibrio_folha_pct_receita == Decimal("6.5000")
    assert res.prazo_opcao is None
    assert not any("239/2026" in c.norma for c in res.citacoes)
    assert any("9.528/1997" in c.norma and "6º" in c.dispositivo for c in res.citacoes)
    assert any("8.212/1991" in c.norma and "25, § 13" in c.dispositivo for c in res.citacoes)
    assert any("10.256/2001" in c.norma and c.dispositivo == "Art. 1º" for c in res.citacoes)
    assert any("13.606/2018" in c.norma for c in res.citacoes)
    assert any("0,20%" in a for a in res.alertas)
    assert any("FGTS" in a for a in res.alertas)


def test_pj_2026_12_retains_senar_on_payroll_option() -> None:
    # Receita R$ 1.000.000, folha R$ 95.000 (acima do PE R$ 90.000 -> comercialização vence)
    res_comerc = calcular_funrural(
        FunruralInput(
            perfil="pj_rural",
            receita_bruta_anual_brl=Decimal("1000000.00"),
            folha_salarial_anual_brl=Decimal("95000.00"),
        ),
        version_or_date="2026-12",
    )
    _assert_invariants(res_comerc, Decimal("1000000.00"))
    assert res_comerc.versao_parametros == "2026-12"
    assert res_comerc.ano_referencia == 2026
    assert res_comerc.provisional is False
    assert res_comerc.aliquota_mar_dez_provisoria is False
    assert res_comerc.aliquota_jan_fev_pct == Decimal("2.23")
    assert res_comerc.aliquota_mar_dez_pct == Decimal("2.23")
    assert res_comerc.comercializacao_prev_rat_brl == Decimal("19800.00")
    assert res_comerc.comercializacao_senar_brl == Decimal("2500.00")
    assert res_comerc.comercializacao_total_brl == Decimal("22300.00")
    assert res_comerc.folha_prev_rat_brl == Decimal("20900.00")
    # PJ mantém SENAR 0,25% sobre comercialização (Lei 8.870/1994, art. 25, § 7º)
    assert res_comerc.folha_senar_sobre_comercializacao_brl == Decimal("2500.00")
    assert res_comerc.folha_total_brl == Decimal("23400.00")
    assert res_comerc.opcao_mais_economica == "comercializacao"
    assert res_comerc.economia_anual_brl == Decimal("1100.00")
    # PE PJ compara apenas prev + RAT: 19800 / 0.22 = 90000.00
    assert res_comerc.ponto_equilibrio_folha_brl == Decimal("90000.00")
    assert res_comerc.ponto_equilibrio_folha_pct_receita == Decimal("9.0000")
    assert any("8.870/1994" in c.norma for c in res_comerc.citacoes)
    assert any("10.256/2001" in c.norma and c.dispositivo == "Art. 2º" for c in res_comerc.citacoes)
    assert any("13.606/2018" in c.norma for c in res_comerc.citacoes)
    assert any("2.110/2022" in c.norma for c in res_comerc.citacoes)
    assert any("0,25%" in a and "art. 22-A" in a for a in res_comerc.alertas)
    assert any("FGTS" in a for a in res_comerc.alertas)

    # Folha R$ 80.000 (abaixo do PE R$ 90.000 -> folha vence mesmo mantendo SENAR 0,25%)
    res_folha = calcular_funrural(
        FunruralInput(
            perfil="pj_rural",
            receita_bruta_anual_brl=Decimal("1000000.00"),
            folha_salarial_anual_brl=Decimal("80000.00"),
        ),
        version_or_date="2026-12",
    )
    _assert_invariants(res_folha, Decimal("1000000.00"))
    assert res_folha.folha_prev_rat_brl == Decimal("17600.00")
    assert res_folha.folha_senar_sobre_comercializacao_brl == Decimal("2500.00")
    assert res_folha.folha_total_brl == Decimal("20100.00")
    assert res_folha.opcao_mais_economica == "folha"
    assert res_folha.economia_anual_brl == Decimal("2200.00")


def test_pf_2027_hybrid_year_default_linear_split_and_deadline() -> None:
    res = calcular_funrural(
        FunruralInput(
            perfil="pf_contribuinte_individual",
            receita_bruta_anual_brl=Decimal("1000000.00"),
            folha_salarial_anual_brl=Decimal("69924.23"),
        ),
        version_or_date="2027-01",
    )
    _assert_invariants(res, Decimal("1000000.00"))
    assert res.versao_parametros == "2027-01"
    assert res.ano_referencia == 2027
    assert res.provisional is True
    assert res.aliquota_mar_dez_provisoria is True
    assert res.receita_jan_fev_brl == Decimal("166666.67")
    assert res.receita_mar_dez_brl == Decimal("833333.33")
    assert res.aliquota_jan_fev_pct == Decimal("1.63")
    assert res.aliquota_mar_dez_pct == Decimal("1.76")
    # prev+rat jan-fev = 166666.67 * 1.43% = 2383.33; mar-dez = 833333.33 * 1.56% = 13000.00
    assert res.comercializacao_prev_rat_brl == Decimal("15383.33")
    # senar = 333.33 + 1666.67 = 2000.00
    assert res.comercializacao_senar_brl == Decimal("2000.00")
    assert res.comercializacao_total_brl == Decimal("17383.33")
    assert res.aliquota_efetiva_comercializacao_pct == Decimal("1.7383")
    # Ponto de equilíbrio: 15383.33 / 0.22 = 69924.2272... -> 69924.23
    assert res.ponto_equilibrio_folha_brl == Decimal("69924.23")
    assert res.ponto_equilibrio_folha_pct_receita == Decimal("6.9924")
    # Exatamente no ponto de equilíbrio -> empate
    assert res.folha_prev_rat_brl == Decimal("15383.33")
    assert res.folha_senar_sobre_comercializacao_brl == Decimal("2000.00")
    assert res.folha_total_brl == Decimal("17383.33")
    assert res.opcao_mais_economica == "empate"
    assert res.economia_anual_brl == Decimal("0.00")

    # Prazo irretratável da opção de janeiro/2027 (regra do art. 30, I, "b")
    assert res.prazo_opcao is not None
    assert res.prazo_opcao.data_limite == date(2027, 2, 19)
    assert res.prazo_opcao.provisional is False
    assert "art. 25, § 13" in res.prazo_opcao.base_legal
    assert 'art. 30, I, "b"' in res.prazo_opcao.base_legal
    assert "8.870/1994" not in res.prazo_opcao.base_legal
    assert any("19/02/2027" in a and "irretratável" in a for a in res.alertas)
    assert any("PROVISÓRIA" in a and "1,76%" in a for a in res.alertas)
    assert any("percentual_receita_jan_fev_pct" in a for a in res.alertas)

    # Citações: LC 224/2025 consolidada (provisional=False), LC 239/2026 provisória
    lc224 = [c for c in res.citacoes if "224/2025" in c.norma]
    lc239 = [c for c in res.citacoes if "239/2026" in c.norma]
    assert len(lc224) == 1 and lc224[0].provisional is False
    assert len(lc239) == 1 and lc239[0].provisional is True


def test_pj_2027_hybrid_year_rates_and_breakeven() -> None:
    res = calcular_funrural(
        FunruralInput(
            perfil="pj_rural",
            receita_bruta_anual_brl=Decimal("1000000.00"),
            percentual_receita_jan_fev_pct=Decimal("50"),
            folha_salarial_anual_brl=Decimal("94090.91"),
        ),
        version_or_date="2027-01-15",
    )
    _assert_invariants(res, Decimal("1000000.00"))
    assert res.versao_parametros == "2027-01"
    assert res.ano_referencia == 2027
    assert res.provisional is True
    assert res.aliquota_mar_dez_provisoria is True
    assert res.aliquota_jan_fev_pct == Decimal("2.23")
    assert res.aliquota_mar_dez_pct == Decimal("2.41")
    # 500k * (1.98% + 2.16%) = 20700 prev+rat; SENAR = 2500; total = 23200
    assert res.comercializacao_prev_rat_brl == Decimal("20700.00")
    assert res.comercializacao_senar_brl == Decimal("2500.00")
    assert res.comercializacao_total_brl == Decimal("23200.00")
    assert res.aliquota_efetiva_comercializacao_pct == Decimal("2.3200")
    # Ponto de equilíbrio PJ: 20700 / 0.22 = 94090.9090... -> 94090.91
    assert res.ponto_equilibrio_folha_brl == Decimal("94090.91")
    assert res.ponto_equilibrio_folha_pct_receita == Decimal("9.4091")
    assert res.folha_prev_rat_brl == Decimal("20700.00")
    assert res.folha_senar_sobre_comercializacao_brl == Decimal("2500.00")
    assert res.folha_total_brl == Decimal("23200.00")
    assert res.opcao_mais_economica == "empate"
    assert res.economia_anual_brl == Decimal("0.00")
    assert res.prazo_opcao is not None
    assert res.prazo_opcao.data_limite == date(2027, 2, 19)
    assert "8.870/1994, art. 25, § 7º" in res.prazo_opcao.base_legal
    assert 'art. 30, I, "b"' in res.prazo_opcao.base_legal
    assert "art. 25, § 13" not in res.prazo_opcao.base_legal
    assert any("2,41%" in a for a in res.alertas)


@pytest.mark.parametrize(
    ("perfil", "pct_jan_fev", "expected_eff", "expected_prev_rat", "expected_senar"),
    [
        # Safra de soja 100% em jan-fev/2027
        ("pf_contribuinte_individual", "100", "1.6300", "14300.00", "2000.00"),
        ("pj_rural", "100", "2.2300", "19800.00", "2500.00"),
        # Gado vendido 100% no 2º semestre (mar-dez/2027)
        ("pf_contribuinte_individual", "0", "1.7600", "15600.00", "2000.00"),
        ("pj_rural", "0", "2.4100", "21600.00", "2500.00"),
        # Divisão meio a meio 50/50
        ("pf_contribuinte_individual", "50", "1.6950", "14950.00", "2000.00"),
        ("pj_rural", "50", "2.3200", "20700.00", "2500.00"),
        # Safra concentrada 70/30
        ("pf_contribuinte_individual", "70", "1.6690", "14690.00", "2000.00"),
    ],
)
def test_seasonal_split_2027_hybrid_year(
    perfil: PerfilFunrural,
    pct_jan_fev: str,
    expected_eff: str,
    expected_prev_rat: str,
    expected_senar: str,
) -> None:
    res = calcular_funrural(
        FunruralInput(
            perfil=perfil,
            receita_bruta_anual_brl=Decimal("1000000.00"),
            percentual_receita_jan_fev_pct=Decimal(pct_jan_fev),
        ),
        version_or_date="2027-01",
    )
    _assert_invariants(res, Decimal("1000000.00"))
    assert res.aliquota_efetiva_comercializacao_pct == Decimal(expected_eff)
    assert res.comercializacao_prev_rat_brl == Decimal(expected_prev_rat)
    assert res.comercializacao_senar_brl == Decimal(expected_senar)
    assert res.aliquota_mar_dez_provisoria is True
    assert res.provisional is True


@pytest.mark.parametrize("version", ["2026-12", "2027-01"])
def test_segurado_especial_unchanged_and_no_payroll_option(version: str) -> None:
    res = calcular_funrural(
        FunruralInput(
            perfil="segurado_especial",
            receita_bruta_anual_brl=Decimal("200000.00"),
            percentual_receita_jan_fev_pct=Decimal("40"),
        ),
        version_or_date=version,
    )
    _assert_invariants(res, Decimal("200000.00"))
    assert res.provisional is False
    assert res.aliquota_mar_dez_provisoria is False
    assert res.aliquota_jan_fev_pct == Decimal("1.50")
    assert res.aliquota_mar_dez_pct == Decimal("1.50")
    assert res.aliquota_efetiva_comercializacao_pct == Decimal("1.5000")
    assert res.comercializacao_prev_rat_brl == Decimal("2600.00")
    assert res.comercializacao_senar_brl == Decimal("400.00")
    assert res.comercializacao_total_brl == Decimal("3000.00")
    assert res.folha_elegivel_opcao is False
    assert res.folha_total_brl == Decimal("0.00")
    assert res.ponto_equilibrio_folha_brl is None
    assert res.ponto_equilibrio_folha_pct_receita is None
    assert res.opcao_mais_economica == "nao_aplicavel"
    assert res.economia_anual_brl == Decimal("0.00")
    assert res.prazo_opcao is None
    assert not any("239/2026" in c.norma for c in res.citacoes)
    assert any("12, VII" in c.dispositivo for c in res.citacoes)
    assert any("10.256/2001" in c.norma and c.dispositivo == "Art. 1º" for c in res.citacoes)
    assert any("1,50%" in a for a in res.alertas)


def test_segurado_especial_with_payroll_distinguishes_permanent_vs_temporary() -> None:
    res = calcular_funrural(
        FunruralInput(
            perfil="segurado_especial",
            receita_bruta_anual_brl=Decimal("100000.00"),
            folha_salarial_anual_brl=Decimal("15000.00"),
        ),
        version_or_date="2027-01",
    )
    _assert_invariants(res, Decimal("100000.00"))
    assert res.folha_elegivel_opcao is False
    assert any(
        "empregados permanentes descaracteriza imediatamente" in a
        and "temporária ou eventual" in a
        and "120 pessoas-dia" in a
        and "art. 12, § 8º, III" in a
        for a in res.alertas
    )


def test_custom_rat_and_fap_affect_payroll_and_breakeven() -> None:
    # 20% + 3% * 2.0 = 26%
    res_high = calcular_funrural(
        FunruralInput(
            perfil="pf_contribuinte_individual",
            receita_bruta_anual_brl=Decimal("1000000.00"),
            percentual_receita_jan_fev_pct=Decimal("0"),
            folha_salarial_anual_brl=Decimal("50000.00"),
            rat_folha_pct=Decimal("3"),
            fap=Decimal("2.0"),
        ),
        version_or_date="2027-01",
    )
    _assert_invariants(res_high, Decimal("1000000.00"))
    assert res_high.folha_aliquota_patronal_rat_fap_pct == Decimal("26.0000")
    assert res_high.folha_prev_rat_brl == Decimal("13000.00")
    assert res_high.folha_total_brl == Decimal("15000.00")
    # 15600 / 0.26 = 60000.00
    assert res_high.ponto_equilibrio_folha_brl == Decimal("60000.00")
    assert res_high.opcao_mais_economica == "folha"
    assert res_high.economia_anual_brl == Decimal("2600.00")

    # 20% + 1% * 0.5 = 20.5%
    res_low = calcular_funrural(
        FunruralInput(
            perfil="pf_contribuinte_individual",
            receita_bruta_anual_brl=Decimal("1000000.00"),
            percentual_receita_jan_fev_pct=Decimal("0"),
            folha_salarial_anual_brl=Decimal("80000.00"),
            rat_folha_pct=Decimal("1.0"),
            fap=Decimal("0.5"),
        ),
        version_or_date="2027-01",
    )
    assert res_low.folha_aliquota_patronal_rat_fap_pct == Decimal("20.5000")
    assert res_low.folha_prev_rat_brl == Decimal("16400.00")
    assert res_low.opcao_mais_economica == "comercializacao"
    assert res_low.economia_anual_brl == Decimal("800.00")

    # RAT = 0% -> apenas cota patronal de 20%
    res_zero_rat = calcular_funrural(
        FunruralInput(
            perfil="pj_rural",
            receita_bruta_anual_brl=Decimal("1000000.00"),
            percentual_receita_jan_fev_pct=Decimal("100"),
            folha_salarial_anual_brl=Decimal("99000.00"),
            rat_folha_pct=Decimal("0"),
            fap=Decimal("2.0"),
        ),
        version_or_date="2027-01",
    )
    _assert_invariants(res_zero_rat, Decimal("1000000.00"))
    assert res_zero_rat.folha_aliquota_patronal_rat_fap_pct == Decimal("20.0000")
    assert res_zero_rat.folha_prev_rat_brl == Decimal("19800.00")
    assert res_zero_rat.ponto_equilibrio_folha_brl == Decimal("99000.00")
    assert res_zero_rat.opcao_mais_economica == "empate"


def test_cross_version_ano_referencia_and_error_guards() -> None:
    # ano_referencia=2027 com params 2026-12: alerta claro, sem hardcode das alíquotas de 2027
    res_2026_for_2027 = calcular_funrural(
        FunruralInput(
            perfil="pf_contribuinte_individual",
            receita_bruta_anual_brl=Decimal("100000.00"),
            ano_referencia=2027,
        ),
        version_or_date="2026-12",
    )
    assert res_2026_for_2027.versao_parametros == "2026-12"
    assert res_2026_for_2027.ano_referencia == 2027
    assert res_2026_for_2027.aliquota_mar_dez_pct == Decimal("1.63")
    assert res_2026_for_2027.provisional is False
    assert any("pré-2027" in a and "2027-01" in a for a in res_2026_for_2027.alertas)
    assert not any("239/2026" in c.norma for c in res_2026_for_2027.citacoes)

    # ano_referencia=2026 com params 2027-01: usa apenas jan-fev (consolidado, não provisório)
    res_2027_for_2026 = calcular_funrural(
        FunruralInput(
            perfil="pj_rural",
            receita_bruta_anual_brl=Decimal("100000.00"),
            ano_referencia=2026,
        ),
        version_or_date="2027-01",
    )
    assert res_2027_for_2026.versao_parametros == "2027-01"
    assert res_2027_for_2026.ano_referencia == 2026
    assert res_2027_for_2026.aliquota_jan_fev_pct == Decimal("2.23")
    assert res_2027_for_2026.aliquota_mar_dez_pct == Decimal("2.23")
    assert res_2027_for_2026.provisional is False
    assert res_2027_for_2026.aliquota_mar_dez_provisoria is False
    assert res_2027_for_2026.prazo_opcao is None

    # Informar params e version_or_date juntos é proibido
    with pytest.raises(ValueError, match="não ambos"):
        calcular_funrural(
            FunruralInput(
                perfil="pf_contribuinte_individual",
                receita_bruta_anual_brl=Decimal("100000.00"),
            ),
            params=load_params("2027-01"),
            version_or_date="2027-01",
        )

    # Params de ano não suportado (2028) sem ano_referencia explícito
    base = load_params("2027-01")
    params_2028 = base.model_copy(
        update={"meta": base.meta.model_copy(update={"effective_from": date(2028, 1, 1)})}
    )
    with pytest.raises(ValueError, match="2028"):
        calcular_funrural(
            FunruralInput(
                perfil="pf_contribuinte_individual",
                receita_bruta_anual_brl=Decimal("100000.00"),
            ),
            params=params_2028,
        )


def test_tiny_and_zero_revenue_and_zero_payroll_rate_edge_cases() -> None:
    res_zero_rev = calcular_funrural(
        FunruralInput(
            perfil="pf_contribuinte_individual",
            receita_bruta_anual_brl=Decimal("0"),
            folha_salarial_anual_brl=Decimal("0"),
        ),
        version_or_date="2027-01",
    )
    _assert_invariants(res_zero_rev, Decimal("0.00"))
    assert res_zero_rev.aliquota_efetiva_comercializacao_pct == Decimal("0.0000")
    assert res_zero_rev.ponto_equilibrio_folha_brl == Decimal("0.00")
    assert res_zero_rev.ponto_equilibrio_folha_pct_receita is None
    assert res_zero_rev.opcao_mais_economica == "empate"

    # Receita mínima de 1 centavo
    res_cent = calcular_funrural(
        FunruralInput(
            perfil="pf_contribuinte_individual",
            receita_bruta_anual_brl=Decimal("0.01"),
        ),
        version_or_date="2027-01",
    )
    _assert_invariants(res_cent, Decimal("0.01"))
    assert res_cent.aliquota_efetiva_comercializacao_pct == Decimal("0.0000")

    # Receita sub-centavo que arredonda para R$ 0,00
    res_subcent = calcular_funrural(
        FunruralInput(
            perfil="pf_contribuinte_individual",
            receita_bruta_anual_brl=Decimal("0.004"),
        ),
        version_or_date="2027-01",
    )
    _assert_invariants(res_subcent, Decimal("0.00"))
    assert res_subcent.aliquota_efetiva_comercializacao_pct == Decimal("0.0000")

    # Alíquota de folha zerada via params customizados (sem divisão por zero)
    base = load_params("2027-01")
    fp_zero = base.funrural.model_copy(
        update={
            "folha_patronal_pct": Decimal("0"),
            "rat_padrao_pct": Decimal("0"),
        }
    )
    params_zero_folha = base.model_copy(update={"funrural": fp_zero})
    res_zero_rate = calcular_funrural(
        FunruralInput(
            perfil="pf_contribuinte_individual",
            receita_bruta_anual_brl=Decimal("100000.00"),
            folha_salarial_anual_brl=Decimal("50000.00"),
        ),
        params=params_zero_folha,
    )
    assert res_zero_rate.ponto_equilibrio_folha_brl is None
    assert res_zero_rate.ponto_equilibrio_folha_pct_receita is None
    assert any("0,00%" in a for a in res_zero_rate.alertas)


def test_custom_params_differing_senar_rates_in_alert() -> None:
    base = load_params("2027-01")
    pf_mar_dez_custom = base.funrural.pf_mar_dez.model_copy(
        update={"senar": Decimal("0.30"), "total": Decimal("1.86")}
    )
    params_custom = base.model_copy(
        update={"funrural": base.funrural.model_copy(update={"pf_mar_dez": pf_mar_dez_custom})}
    )
    res = calcular_funrural(
        FunruralInput(
            perfil="pf_contribuinte_individual",
            receita_bruta_anual_brl=Decimal("100000.00"),
            percentual_receita_jan_fev_pct=Decimal("50"),
        ),
        params=params_custom,
    )
    assert any("0,20% em jan-fev e 0,30% em mar-dez" in a for a in res.alertas)


def test_brazilian_decimal_strings_and_result_immutability() -> None:
    payload = FunruralInput.model_validate(
        {
            "perfil": "pf_contribuinte_individual",
            "receita_bruta_anual_brl": "R$ 1.000.000,00",
            "percentual_receita_jan_fev_pct": "25,5",
            "folha_salarial_anual_brl": "40.000,00",
        }
    )
    res = calcular_funrural(payload, version_or_date=date(2027, 1, 10))
    _assert_invariants(res, Decimal("1000000.00"))
    assert res.receita_jan_fev_brl == Decimal("255000.00")
    assert res.receita_mar_dez_brl == Decimal("745000.00")
    with pytest.raises(ValidationError):
        res.economia_anual_brl = Decimal("999.00")


@pytest.mark.parametrize(
    ("extra_key", "extra_val"),
    [
        ("cpf", "123.456.789-00"),
        ("cnpj", "12.345.678/0001-95"),
        ("car", "MT-5107925-0123456789ABCDEF0123456789ABCDEF"),
        ("ccir", "123.456.789.012-3"),
        ("nirf", "1.234.567-8"),
        ("cib", "1.234.567-8"),
        ("caf", "CAF123456"),
        ("dap", "SDW0123456789"),
        ("matricula", "12345"),
        ("nome_empregado", "Fulano"),
        ("cpf_produtor", "12345678900"),
        ("cnpj_comprador", "12345678000195"),
        ("latitude", "-12.5489"),
        ("coordenadas_imovel", "-12.5489, -55.7211"),
        ("email", "a@b.com"),
        ("campo_desconhecido", "qualquer"),
    ],
)
def test_zero_pii_rejects_prohibited_and_extra_fields(extra_key: str, extra_val: str) -> None:
    payload: dict[str, Any] = {
        "perfil": "pf_contribuinte_individual",
        "receita_bruta_anual_brl": "100000.00",
        extra_key: extra_val,
    }
    with pytest.raises(ValidationError):
        FunruralInput.model_validate(payload)


def test_zero_pii_rejects_embedded_pii_string_in_known_field() -> None:
    payload: dict[str, Any] = {
        "perfil": "pf_contribuinte_individual",
        "receita_bruta_anual_brl": "123.456.789-00",
    }
    with pytest.raises(ValidationError, match="Zero-PII"):
        FunruralInput.model_validate(payload)


@pytest.mark.parametrize(
    "field_name",
    [
        "receita_bruta_anual_brl",
        "percentual_receita_jan_fev_pct",
        "folha_salarial_anual_brl",
        "rat_folha_pct",
        "fap",
    ],
)
def test_rejects_float_and_bool_inputs(field_name: str) -> None:
    for bad_value in (1.5, True):
        payload: dict[str, Any] = {
            "perfil": "pf_contribuinte_individual",
            "receita_bruta_anual_brl": "100000.00",
            field_name: bad_value,
        }
        with pytest.raises(ValidationError):
            FunruralInput.model_validate(payload)


@pytest.mark.parametrize(
    "overrides",
    [
        {"receita_bruta_anual_brl": "-1.00"},
        {"folha_salarial_anual_brl": "-10.00"},
        {"percentual_receita_jan_fev_pct": "-0.01"},
        {"percentual_receita_jan_fev_pct": "100.01"},
        {"rat_folha_pct": "-0.1"},
        {"rat_folha_pct": "3.01"},
        {"fap": "0.49"},
        {"fap": "2.01"},
        {"perfil": "empresa_invalida"},
        {"ano_referencia": 2025},
    ],
)
def test_rejects_out_of_range_and_invalid_literals(overrides: dict[str, Any]) -> None:
    payload: dict[str, Any] = {
        "perfil": "pf_contribuinte_individual",
        "receita_bruta_anual_brl": "100000.00",
        **overrides,
    }
    with pytest.raises(ValidationError):
        FunruralInput.model_validate(payload)
