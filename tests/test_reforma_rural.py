"""Testes determinísticos do módulo Reforma Tributária no Campo (LC nº 214/2025)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from campo_br.core.citations import AVISO_LEGAL_CAMPO
from campo_br.models import ReformaRuralInput, ReformaRuralResult
from campo_br.params import load_params
from campo_br.rules import calcular_reforma_rural


def _assert_no_float_recursive(value: Any, path: str = "root") -> None:
    assert not isinstance(value, float), f"float encontrado em {path}: {value!r}"
    if isinstance(value, dict):
        for k, v in value.items():
            _assert_no_float_recursive(v, f"{path}.{k}")
    elif isinstance(value, list | tuple):
        for idx, item in enumerate(value):
            _assert_no_float_recursive(item, f"{path}[{idx}]")


def _assert_invariants(res: ReformaRuralResult, expected_receita: Decimal) -> None:
    assert res.receita_bruta_anual_brl == expected_receita
    assert res.receita_b2b_coop_brl + res.receita_consumidor_final_brl == expected_receita
    assert (
        res.debito_saida_b2b_brl + res.debito_saida_consumidor_final_brl
        == res.debito_saida_total_brl
    )
    assert (
        res.debito_saida_total_brl - res.credito_insumos_estimado_brl
        == res.saldo_ibs_cbs_regular_brl
    )
    assert (
        res.imposto_liquido_a_recolher_regular_brl - res.credito_acumulado_regular_brl
        == res.saldo_ibs_cbs_regular_brl
    )
    assert res.margem_ate_limite_brl + res.receita_bruta_anual_brl - res.excedente_limite_brl == (
        res.limite_nao_contribuinte_brl
    )
    assert res.aviso_legal == AVISO_LEGAL_CAMPO
    assert all(c.url_oficial is None or c.url_oficial.startswith("https://") for c in res.citacoes)
    assert all(
        step.url_oficial is None or step.url_oficial.startswith("https://")
        for step in res.checklist_mensal
    )
    _assert_no_float_recursive(res.model_dump())


def test_pf_below_threshold_non_contributor_and_cnpj_waiver_2027_01() -> None:
    res = calcular_reforma_rural(
        ReformaRuralInput(
            tipo_pessoa="pf",
            receita_bruta_anual_brl=Decimal("2000000.00"),
        ),
        version_or_date="2027-01",
    )
    _assert_invariants(res, Decimal("2000000.00"))
    assert res.versao_parametros == "2027-01"
    assert res.provisional is True
    assert res.inicio_cobranca_efetiva == date(2027, 3, 1)
    assert res.enquadramento == "nao_contribuinte"
    assert res.elegivel_nao_contribuinte is True
    assert res.limite_nao_contribuinte_brl == Decimal("3600000.00")
    assert res.margem_ate_limite_brl == Decimal("1600000.00")
    assert res.excedente_limite_brl == Decimal("0.00")
    assert res.percentual_limite_utilizado_pct == Decimal("55.5556")
    assert res.dispensa_cnpj_aplicavel is True
    assert res.dispensa_cnpj_ate == date(2028, 12, 31)
    assert res.exige_cnpj_tecnico is False
    assert res.cbs_referencia_pct == Decimal("10.50")
    assert res.cbs_efetiva_pct == Decimal("10.40")
    assert res.ibs_teste_pct == Decimal("0.10")
    assert res.aliquota_combinada_padrao_pct == Decimal("10.5000")
    assert res.redutor_aplicado_pct == Decimal("60.00")
    assert res.aliquota_efetiva_saida_pct == Decimal("4.2000")
    assert res.credito_presumido_c_pct == Decimal("0.00")
    assert res.credito_presumido_c_provisorio is True
    assert res.credito_presumido_b2b_anual_brl == Decimal("0.00")
    assert res.recomendacao_regime == "neutro"

    assert len(res.prazos) == 2
    assert res.prazos[0].data_limite == date(2027, 3, 1)
    assert res.prazos[0].provisional is True
    assert res.prazos[1].data_limite == date(2028, 12, 31)
    assert res.prazos[1].provisional is False

    assert any("STF" in a and "01/03/2027" in a and "referendo" in a for a in res.alertas)
    assert any("10,40%" in a and "0,10%" in a for a in res.alertas)
    assert any("31/12/2028" in a for a in res.alertas)
    assert any("0,00%" in a and "Portaria Conjunta MF/CGIBS nº 17/2026" in a for a in res.alertas)

    stf_citations = [c for c in res.citacoes if "STF" in c.norma]
    assert len(stf_citations) == 1
    assert stf_citations[0].provisional is True
    portaria_citations = [c for c in res.citacoes if "17/2026" in c.norma]
    assert len(portaria_citations) == 1
    assert portaria_citations[0].provisional is False
    assert any("132/2023" in c.norma for c in res.citacoes)
    assert any("214/2025" in c.norma and "164 a 168" in c.dispositivo for c in res.citacoes)
    assert any("61/2026" in c.norma for c in res.citacoes)
    assert any("31/12/2028" in s.acao for s in res.checklist_mensal)


def test_version_2026_12_vs_2027_01_dates_and_provisional() -> None:
    res_2026 = calcular_reforma_rural(
        ReformaRuralInput(receita_bruta_anual_brl=Decimal("1000000.00")),
        version_or_date="2026-12",
    )
    _assert_invariants(res_2026, Decimal("1000000.00"))
    assert res_2026.versao_parametros == "2026-12"
    assert res_2026.provisional is False
    assert res_2026.inicio_cobranca_efetiva == date(2027, 1, 1)
    assert res_2026.prazos[0].data_limite == date(2027, 1, 1)
    assert res_2026.prazos[0].provisional is False
    assert not any("STF" in c.norma for c in res_2026.citacoes)
    assert not any("17/2026" in c.norma for c in res_2026.citacoes)
    assert any("2027-01" in a and "01/03/2027" in a for a in res_2026.alertas)


def test_threshold_boundary_below_at_above_and_proximity() -> None:
    res_below = calcular_reforma_rural(
        ReformaRuralInput(receita_bruta_anual_brl=Decimal("3599999.99")),
        version_or_date="2027-01",
    )
    _assert_invariants(res_below, Decimal("3599999.99"))
    assert res_below.enquadramento == "nao_contribuinte"
    assert res_below.elegivel_nao_contribuinte is True
    assert res_below.margem_ate_limite_brl == Decimal("0.01")
    assert res_below.excedente_limite_brl == Decimal("0.00")
    assert res_below.dispensa_cnpj_aplicavel is True
    assert res_below.exige_cnpj_tecnico is False
    assert any("limite anual" in a and "R$ 0,01" in a for a in res_below.alertas)

    # Exatamente R$ 3.600.000,00 NAO e inferior ao limite (art. 164 -> obrigatorio)
    res_at = calcular_reforma_rural(
        ReformaRuralInput(receita_bruta_anual_brl=Decimal("3600000.00")),
        version_or_date="2027-01",
    )
    _assert_invariants(res_at, Decimal("3600000.00"))
    assert res_at.enquadramento == "contribuinte_obrigatorio"
    assert res_at.elegivel_nao_contribuinte is False
    assert res_at.margem_ate_limite_brl == Decimal("0.00")
    assert res_at.excedente_limite_brl == Decimal("0.00")
    assert res_at.percentual_limite_utilizado_pct == Decimal("100.0000")
    assert res_at.dispensa_cnpj_aplicavel is False
    assert res_at.dispensa_cnpj_ate is None
    assert res_at.exige_cnpj_tecnico is True
    assert res_at.recomendacao_regime == "obrigatorio_regime_regular"
    assert any("exatamente igual" in a and "estritamente inferior" in a for a in res_at.alertas)
    assert any("CNPJ técnico" in s.acao for s in res_at.checklist_mensal)

    res_above = calcular_reforma_rural(
        ReformaRuralInput(receita_bruta_anual_brl=Decimal("3600000.01")),
        version_or_date="2027-01",
    )
    _assert_invariants(res_above, Decimal("3600000.01"))
    assert res_above.enquadramento == "contribuinte_obrigatorio"
    assert res_above.elegivel_nao_contribuinte is False
    assert res_above.excedente_limite_brl == Decimal("0.01")
    assert res_above.exige_cnpj_tecnico is True
    assert res_above.recomendacao_regime == "obrigatorio_regime_regular"


def test_pj_rural_below_and_above_threshold() -> None:
    res_pj_below = calcular_reforma_rural(
        ReformaRuralInput(
            tipo_pessoa="pj",
            receita_bruta_anual_brl=Decimal("1500000.00"),
        ),
        version_or_date="2027-01",
    )
    _assert_invariants(res_pj_below, Decimal("1500000.00"))
    assert res_pj_below.enquadramento == "nao_contribuinte"
    assert res_pj_below.elegivel_nao_contribuinte is True
    assert res_pj_below.dispensa_cnpj_aplicavel is False
    assert res_pj_below.dispensa_cnpj_ate is None
    assert res_pj_below.exige_cnpj_tecnico is False
    assert len(res_pj_below.prazos) == 1
    assert any("PJ já possui CNPJ" in a for a in res_pj_below.alertas)

    res_pj_above = calcular_reforma_rural(
        ReformaRuralInput(
            tipo_pessoa="pj",
            receita_bruta_anual_brl=Decimal("5000000.00"),
        ),
        version_or_date="2027-01",
    )
    _assert_invariants(res_pj_above, Decimal("5000000.00"))
    assert res_pj_above.enquadramento == "contribuinte_obrigatorio"
    assert res_pj_above.exige_cnpj_tecnico is False
    assert not any("CNPJ técnico" in s.acao for s in res_pj_above.checklist_mensal)


def test_produtor_integrado_exception_and_voluntary_opt_in() -> None:
    res_int = calcular_reforma_rural(
        ReformaRuralInput(
            tipo_pessoa="pf",
            receita_bruta_anual_brl=Decimal("4500000.00"),
            produtor_integrado=True,
        ),
        version_or_date="2027-01",
    )
    _assert_invariants(res_int, Decimal("4500000.00"))
    assert res_int.elegivel_nao_contribuinte is True
    assert res_int.enquadramento == "nao_contribuinte"
    assert res_int.dispensa_cnpj_aplicavel is True
    assert res_int.dispensa_cnpj_ate == date(2028, 12, 31)
    assert any("13.288/2016" in c.norma for c in res_int.citacoes)
    assert any("integração" in a for a in res_int.alertas)

    res_opt = calcular_reforma_rural(
        ReformaRuralInput(
            tipo_pessoa="pf",
            receita_bruta_anual_brl=Decimal("4500000.00"),
            produtor_integrado=True,
            optar_regime_regular=True,
        ),
        version_or_date="2027-01",
    )
    _assert_invariants(res_opt, Decimal("4500000.00"))
    assert res_opt.enquadramento == "contribuinte_optante_voluntario"
    assert res_opt.dispensa_cnpj_aplicavel is False
    assert res_opt.dispensa_cnpj_ate is None
    assert res_opt.exige_cnpj_tecnico is True
    assert any("apuração mensal" in a and "CNPJ técnico" in a for a in res_opt.alertas)
    assert any("CNPJ técnico" in s.acao for s in res_opt.checklist_mensal)


@pytest.mark.parametrize(
    ("vo", "c_pct", "expected_cp", "expected_fator"),
    [
        ("0.00", "10.00", "0.00", "9.0909"),
        ("0.01", "10.00", "0.00", "9.0909"),
        ("100000.00", "0.00", "0.00", "0.0000"),
        # 100000 * 0.10 / 1.10 = 9090.90909... -> 9090.91
        ("100000.00", "10.00", "9090.91", "9.0909"),
        # 1000000 * 0.025 / 1.025 = 24390.24390... -> 24390.24
        ("1000000.00", "2.50", "24390.24", "2.4390"),
        # Exact half-way cases proving ROUND_HALF_UP (vs ROUND_HALF_EVEN):
        # 0.01 * 1.00 / 2.00 = 0.005 -> 0.01 (HALF_EVEN would give 0.00)
        ("0.01", "100.00", "0.01", "50.0000"),
        # 0.05 * 1.00 / 2.00 = 0.025 -> 0.03 (HALF_EVEN would give 0.02)
        ("0.05", "100.00", "0.03", "50.0000"),
    ],
)
def test_presumed_credit_formula_exact_round_half_up(
    vo: str,
    c_pct: str,
    expected_cp: str,
    expected_fator: str,
) -> None:
    res = calcular_reforma_rural(
        ReformaRuralInput(
            receita_bruta_anual_brl=Decimal("1000000.00"),
            credito_presumido_c_pct=Decimal(c_pct),
            valor_operacao_credito_presumido_brl=Decimal(vo),
        ),
        version_or_date="2027-01",
    )
    _assert_invariants(res, Decimal("1000000.00"))
    assert res.credito_presumido_c_provisorio is False
    assert res.valor_operacao_credito_presumido_brl == Decimal(vo)
    assert res.credito_presumido_operacao_brl == Decimal(expected_cp)
    assert res.fator_credito_presumido_efetivo_pct == Decimal(expected_fator)


def test_voluntary_opt_in_simulator_scenarios() -> None:
    # 1) 100% B2B/coop, redutor 60%, insumos tributados, C=0% -> avaliar opcao voluntaria
    res_b2b_inputs = calcular_reforma_rural(
        ReformaRuralInput(
            receita_bruta_anual_brl=Decimal("1000000.00"),
            percentual_vendas_b2b_coop_pct=Decimal("100"),
            regime_produto="redutor_60",
            insumos_tributados_anual_brl=Decimal("300000.00"),
            custo_conformidade_anual_brl=Decimal("6000.00"),
        ),
        version_or_date="2027-01",
    )
    _assert_invariants(res_b2b_inputs, Decimal("1000000.00"))
    # Saida 4.20% * 1M = 42000; insumos 10.50% * 300k = 31500; saldo = 10500
    assert res_b2b_inputs.debito_saida_total_brl == Decimal("42000.00")
    assert res_b2b_inputs.credito_insumos_estimado_brl == Decimal("31500.00")
    assert res_b2b_inputs.saldo_ibs_cbs_regular_brl == Decimal("10500.00")
    assert res_b2b_inputs.imposto_liquido_a_recolher_regular_brl == Decimal("10500.00")
    assert res_b2b_inputs.credito_acumulado_regular_brl == Decimal("0.00")
    # Impacto: +31500 - 0 - 0 - 6000 = +25500
    assert res_b2b_inputs.impacto_liquido_opcao_brl == Decimal("25500.00")
    assert res_b2b_inputs.recomendacao_regime == "avaliar_opcao_voluntaria"

    # 2) 100% B2B/coop, sem insumos, C=10% -> manter nao contribuinte
    res_b2b_no_inputs = calcular_reforma_rural(
        ReformaRuralInput(
            receita_bruta_anual_brl=Decimal("1000000.00"),
            percentual_vendas_b2b_coop_pct=Decimal("100"),
            credito_presumido_c_pct=Decimal("10.00"),
        ),
        version_or_date="2027-01",
    )
    _assert_invariants(res_b2b_no_inputs, Decimal("1000000.00"))
    assert res_b2b_no_inputs.credito_presumido_b2b_anual_brl == Decimal("90909.09")
    assert res_b2b_no_inputs.impacto_liquido_opcao_brl == Decimal("-90909.09")
    assert res_b2b_no_inputs.recomendacao_regime == "manter_nao_contribuinte"

    # 3) 100% consumidor final, redutor 60%, sem insumos -> manter nao contribuinte
    res_cf_redutor = calcular_reforma_rural(
        ReformaRuralInput(
            receita_bruta_anual_brl=Decimal("500000.00"),
            percentual_vendas_b2b_coop_pct=Decimal("0"),
            regime_produto="redutor_60",
        ),
        version_or_date="2027-01",
    )
    _assert_invariants(res_cf_redutor, Decimal("500000.00"))
    assert res_cf_redutor.debito_saida_consumidor_final_brl == Decimal("21000.00")
    assert res_cf_redutor.impacto_liquido_opcao_brl == Decimal("-21000.00")
    assert res_cf_redutor.recomendacao_regime == "manter_nao_contribuinte"

    # 4) 100% consumidor final, cesta basica 0%, com insumos -> saldo credor + avaliar opcao
    res_cesta = calcular_reforma_rural(
        ReformaRuralInput(
            receita_bruta_anual_brl=Decimal("500000.00"),
            percentual_vendas_b2b_coop_pct=Decimal("0"),
            regime_produto="cesta_basica_zero",
            insumos_tributados_anual_brl=Decimal("100000.00"),
            aliquota_media_insumos_pct=Decimal("4.20"),
        ),
        version_or_date="2027-01",
    )
    _assert_invariants(res_cesta, Decimal("500000.00"))
    assert res_cesta.redutor_aplicado_pct == Decimal("100.00")
    assert res_cesta.aliquota_efetiva_saida_pct == Decimal("0.0000")
    assert res_cesta.debito_saida_total_brl == Decimal("0.00")
    assert res_cesta.credito_insumos_estimado_brl == Decimal("4200.00")
    assert res_cesta.saldo_ibs_cbs_regular_brl == Decimal("-4200.00")
    assert res_cesta.imposto_liquido_a_recolher_regular_brl == Decimal("0.00")
    assert res_cesta.credito_acumulado_regular_brl == Decimal("4200.00")
    assert res_cesta.impacto_liquido_opcao_brl == Decimal("4200.00")
    assert res_cesta.recomendacao_regime == "avaliar_opcao_voluntaria"
    assert any("saldo credor" in a for a in res_cesta.alertas)

    # 5) Mix 60% B2B / 40% consumidor final + aliquota padrao (10,50%)
    res_mixed = calcular_reforma_rural(
        ReformaRuralInput(
            receita_bruta_anual_brl=Decimal("1000000.00"),
            percentual_vendas_b2b_coop_pct=Decimal("60"),
            regime_produto="aliquota_padrao",
            insumos_tributados_anual_brl=Decimal("500000.00"),
            custo_conformidade_anual_brl=Decimal("10000.00"),
            credito_presumido_c_pct=Decimal("5.00"),
        ),
        version_or_date="2027-01",
    )
    _assert_invariants(res_mixed, Decimal("1000000.00"))
    assert res_mixed.redutor_aplicado_pct == Decimal("0.00")
    assert res_mixed.aliquota_efetiva_saida_pct == Decimal("10.5000")
    assert res_mixed.receita_b2b_coop_brl == Decimal("600000.00")
    assert res_mixed.receita_consumidor_final_brl == Decimal("400000.00")
    assert res_mixed.debito_saida_b2b_brl == Decimal("63000.00")
    assert res_mixed.debito_saida_consumidor_final_brl == Decimal("42000.00")
    assert res_mixed.credito_insumos_estimado_brl == Decimal("52500.00")
    # CP B2B = 600000 * 5 / 105 = 28571.4285... -> 28571.43
    assert res_mixed.credito_presumido_b2b_anual_brl == Decimal("28571.43")
    # Impacto: 52500 - 28571.43 - 42000 - 10000 = -28071.43
    assert res_mixed.impacto_liquido_opcao_brl == Decimal("-28071.43")
    assert res_mixed.recomendacao_regime == "manter_nao_contribuinte"


def test_zero_revenue_and_params_mutual_exclusion() -> None:
    res = calcular_reforma_rural(
        ReformaRuralInput(receita_bruta_anual_brl=Decimal("0.00")),
        params=load_params("2027-01"),
    )
    _assert_invariants(res, Decimal("0.00"))
    assert res.enquadramento == "nao_contribuinte"
    assert res.percentual_limite_utilizado_pct == Decimal("0.0000")
    assert res.credito_presumido_b2b_anual_brl == Decimal("0.00")
    assert res.recomendacao_regime == "neutro"

    with pytest.raises(ValueError, match="não ambos"):
        calcular_reforma_rural(
            ReformaRuralInput(receita_bruta_anual_brl=Decimal("1000.00")),
            params=load_params("2027-01"),
            version_or_date="2026-12",
        )


@pytest.mark.parametrize(
    "bad_kwargs",
    [
        {"cpf": "123.456.789-00"},
        {"cnpj": "12.345.678/0001-95"},
        {"car": "MT-5107909-1234567890ABCDEF1234567890ABCDEF"},
        {"ccir": "123.456.789.012-3"},
        {"nirf": "1.234.567-8"},
        {"cib": "1.234.567-8"},
        {"caf": "CAF-123456"},
        {"dap": "SDW1234567890"},
        {"matricula": "12345"},
        {"coordenadas": "-15.12345, -55.12345"},
        {"cpf_produtor": "00000000000"},
        {"codigo_car": "MT-5107909-1234567890ABCDEF1234567890ABCDEF"},
        {"numero_matricula": "12345"},
        {"lat_imovel": "-15.12345"},
        {"campo_extra_desconhecido": "valor"},
    ],
)
def test_zero_pii_and_extra_forbid_rejections(bad_kwargs: dict[str, Any]) -> None:
    payload: dict[str, Any] = {"receita_bruta_anual_brl": "1000000.00"}
    payload.update(bad_kwargs)
    with pytest.raises(ValidationError):
        ReformaRuralInput.model_validate(payload)


def test_rejects_float_bool_and_out_of_bounds_inputs() -> None:
    with pytest.raises(ValidationError):
        ReformaRuralInput.model_validate({"receita_bruta_anual_brl": 1000000.0})
    with pytest.raises(ValidationError):
        ReformaRuralInput.model_validate({"receita_bruta_anual_brl": True})
    with pytest.raises(ValidationError):
        ReformaRuralInput.model_validate({"receita_bruta_anual_brl": "-0.01"})
    with pytest.raises(ValidationError):
        ReformaRuralInput.model_validate(
            {
                "receita_bruta_anual_brl": "1000.00",
                "percentual_vendas_b2b_coop_pct": "101",
            }
        )
    with pytest.raises(ValidationError):
        ReformaRuralInput.model_validate(
            {
                "receita_bruta_anual_brl": "1000.00",
                "credito_presumido_c_pct": "100.01",
            }
        )
    with pytest.raises(ValidationError):
        ReformaRuralInput.model_validate(
            {
                "receita_bruta_anual_brl": "1000.00",
                "aliquota_media_insumos_pct": "-1",
            }
        )


def test_no_intermediate_rounding_on_c_pct_and_insumos_rate() -> None:
    # 1000000 * 2.455 / 102.455 = 23961.739299... -> 23961.74 (NOT 24009.37 from rounding C to 2.46)
    # 1000000 * 4.12345 / 100 = 41234.50 (NOT 41235.00 from rounding rate)
    res = calcular_reforma_rural(
        ReformaRuralInput(
            receita_bruta_anual_brl=Decimal("1000000.00"),
            credito_presumido_c_pct=Decimal("2.455"),
            valor_operacao_credito_presumido_brl=Decimal("1000000.00"),
            insumos_tributados_anual_brl=Decimal("1000000.00"),
            aliquota_media_insumos_pct=Decimal("4.12345"),
        ),
        version_or_date="2027-01",
    )
    _assert_invariants(res, Decimal("1000000.00"))
    assert res.credito_presumido_c_pct == Decimal("2.455")
    assert res.credito_presumido_operacao_brl == Decimal("23961.74")
    assert res.credito_presumido_b2b_anual_brl == Decimal("23961.74")
    assert res.aliquota_media_insumos_pct == Decimal("4.12345")
    assert res.credito_insumos_estimado_brl == Decimal("41234.50")


def test_opt_in_ignored_when_mandatory_and_pj_integrado_above_threshold() -> None:
    res_mandatory = calcular_reforma_rural(
        ReformaRuralInput(
            tipo_pessoa="pf",
            receita_bruta_anual_brl=Decimal("3600000.00"),
            optar_regime_regular=True,
        ),
        version_or_date="2027-01",
    )
    _assert_invariants(res_mandatory, Decimal("3600000.00"))
    assert res_mandatory.enquadramento == "contribuinte_obrigatorio"
    assert res_mandatory.exige_cnpj_tecnico is True
    assert res_mandatory.dispensa_cnpj_aplicavel is False

    res_pj_int = calcular_reforma_rural(
        ReformaRuralInput(
            tipo_pessoa="pj",
            receita_bruta_anual_brl=Decimal("5000000.00"),
            produtor_integrado=True,
        ),
        version_or_date="2027-01",
    )
    _assert_invariants(res_pj_int, Decimal("5000000.00"))
    assert res_pj_int.elegivel_nao_contribuinte is True
    assert res_pj_int.enquadramento == "nao_contribuinte"
    assert res_pj_int.dispensa_cnpj_aplicavel is False
    assert res_pj_int.dispensa_cnpj_ate is None
    assert res_pj_int.exige_cnpj_tecnico is False
    assert any("13.288/2016" in c.norma for c in res_pj_int.citacoes)
    assert any("PJ já possui CNPJ" in a for a in res_pj_int.alertas)


def test_insumos_rate_explicit_zero_vs_none_alert_and_zero_revenue() -> None:
    res_none = calcular_reforma_rural(
        ReformaRuralInput(
            receita_bruta_anual_brl=Decimal("0.00"),
            insumos_tributados_anual_brl=Decimal("100000.00"),
        ),
        version_or_date="2027-01",
    )
    _assert_invariants(res_none, Decimal("0.00"))
    assert res_none.credito_insumos_estimado_brl == Decimal("10500.00")
    assert res_none.credito_acumulado_regular_brl == Decimal("10500.00")
    assert res_none.saldo_ibs_cbs_regular_brl == Decimal("-10500.00")
    assert any("Anexo IX" in a and "4,20%" in a and "2,5x" in a for a in res_none.alertas)

    res_explicit_zero = calcular_reforma_rural(
        ReformaRuralInput(
            receita_bruta_anual_brl=Decimal("0.00"),
            insumos_tributados_anual_brl=Decimal("100000.00"),
            aliquota_media_insumos_pct=Decimal("0.00"),
        ),
        version_or_date="2027-01",
    )
    _assert_invariants(res_explicit_zero, Decimal("0.00"))
    assert res_explicit_zero.aliquota_media_insumos_pct == Decimal("0.00")
    assert res_explicit_zero.credito_insumos_estimado_brl == Decimal("0.00")
    assert not any(
        "aliquota_media_insumos_pct não foi informada" in a for a in res_explicit_zero.alertas
    )


def test_exact_80pct_proximity_boundary() -> None:
    # 80% de 3.600.000,00 = 2.880.000,00
    res_below_80 = calcular_reforma_rural(
        ReformaRuralInput(receita_bruta_anual_brl=Decimal("2879999.99")),
        version_or_date="2027-01",
    )
    _assert_invariants(res_below_80, Decimal("2879999.99"))
    assert not any("já atingiu" in a for a in res_below_80.alertas)

    res_at_80 = calcular_reforma_rural(
        ReformaRuralInput(receita_bruta_anual_brl=Decimal("2880000.00")),
        version_or_date="2027-01",
    )
    _assert_invariants(res_at_80, Decimal("2880000.00"))
    assert res_at_80.percentual_limite_utilizado_pct == Decimal("80.0000")
    assert any("já atingiu 80,0000%" in a for a in res_at_80.alertas)


def test_confirmed_future_2027_params_and_premise_and_citations() -> None:
    base = load_params("2027-01")
    confirmed_meta = base.meta.model_copy(
        update={
            "version": "2027-03",
            "effective_from": date(2027, 3, 1),
            "provisional": False,
        }
    )
    confirmed_rr = base.reforma_rural.model_copy(update={"provisional": False})
    confirmed_params = base.model_copy(
        update={"meta": confirmed_meta, "reforma_rural": confirmed_rr}
    )

    res = calcular_reforma_rural(
        ReformaRuralInput(receita_bruta_anual_brl=Decimal("1000000.00")),
        params=confirmed_params,
    )
    _assert_invariants(res, Decimal("1000000.00"))
    assert res.provisional is False
    assert any("Regime confirmado" in a and "2027-03" in a for a in res.alertas)
    assert not any("pré-acordo STF" in a for a in res.alertas)
    assert any(
        "por fora" in a and "competitividade" in a and "travado em contrato" in a
        for a in res.alertas
    )
    assert any(
        "Anexo I" in (c.resumo or "")
        and "Anexo IX" in (c.resumo or "")
        and "ato cooperativo" in (c.resumo or "")
        and "integração" in (c.resumo or "")
        for c in res.citacoes
    )


def test_reforma_preset_select_uses_select_params_version() -> None:
    import json
    import shutil
    import subprocess
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    app_js = (root / "web" / "js" / "app.js").read_text(encoding="utf-8")
    assert "selectParamsVersion(appState.params, appState.version)" in app_js
    assert 'id: "ref-c-preset"' in app_js
    assert 'name: "credito_presumido_preset"' not in app_js

    node = shutil.which("node")
    assert node is not None
    params_text = (root / "web" / "data" / "params.json").read_text(encoding="utf-8")
    payload = json.loads(params_text)
    proc = subprocess.run(
        [
            node,
            "--input-type=module",
            "-e",
            (
                'import assert from "node:assert/strict";'
                'import fs from "node:fs";'
                'import { selectParamsVersion } from "./web/js/money.js";'
                'const p = JSON.parse(fs.readFileSync(0, "utf8"));'
                'const g27 = selectParamsVersion(p, "2027-01")'
                ".reforma_rural.credito_presumido_grupos;"
                'const g26 = selectParamsVersion(p, "2026-12")'
                ".reforma_rural.credito_presumido_grupos;"
                "assert.equal(g27.length, 6);"
                "assert.equal(g26.length, 0);"
                'console.log("OK_PRESETS");'
            ),
        ],
        input=json.dumps(payload),
        cwd=root,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, f"{proc.stdout}\n{proc.stderr}"
    assert "OK_PRESETS" in proc.stdout
