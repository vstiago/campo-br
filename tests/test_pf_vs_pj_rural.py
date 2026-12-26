"""Testes unitários e de fronteira legal do comparador PF vs. PJ Rural (WBS 9.2)."""

from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import ValidationError

from campo_br.core.zero_pii import assert_no_pii_in_mapping
from campo_br.models.funrural import FunruralInput
from campo_br.models.irpf_lcdpr import IrpfLcdprInput
from campo_br.models.pf_vs_pj_rural import PfVsPjRuralInput
from campo_br.models.reforma_rural import ReformaRuralInput
from campo_br.params import load_params
from campo_br.rules.funrural import calcular_funrural
from campo_br.rules.irpf_lcdpr import calcular_irpf_lcdpr
from campo_br.rules.pf_vs_pj_rural import _calcular_dividendos, comparar_pf_vs_pj_rural
from campo_br.rules.reforma_rural import calcular_reforma_rural


def test_pf_vs_pj_2026_vs_2027_provisional_and_reforma() -> None:
    base = {
        "receita_bruta_anual_brl": "3000000.00",
        "despesas_dedutiveis_anual_brl": "2100000.00",
        "folha_salarial_anual_brl": "200000.00",
        "insumos_creditaveis_anual_brl": "1000000.00",
        "num_socios": 1,
        "pro_labore_mensal_por_socio_brl": "0.00",
    }
    r26 = comparar_pf_vs_pj_rural(
        PfVsPjRuralInput.model_validate({**base, "versao_normativa": "2026-12"})
    )
    r27 = comparar_pf_vs_pj_rural(
        PfVsPjRuralInput.model_validate({**base, "versao_normativa": "2027-01"})
    )

    assert r26.versao_parametros == "2026-12"
    assert r26.provisional is False
    assert r26.em_reforma_tributaria is False
    assert r26.perda_isencao_pf_3_6m is False
    assert r26.cenario_pf.ibs_cbs_pf_brl == Decimal("0.00")
    assert r26.cenario_pj_lucro_presumido.consumo_brl == Decimal("109500.00")  # 3,65% de 3M

    assert r27.versao_parametros == "2027-01"
    assert r27.provisional is True
    assert r27.em_reforma_tributaria is True
    assert r27.perda_isencao_pf_3_6m is True
    assert r27.cenario_pf.ibs_cbs_pf_brl == Decimal("0.00")
    assert r27.cenario_pf.enquadramento_reforma_pf == "nao_contribuinte"
    # Na PJ em 2027, entra no regime regular mesmo < R$ 3,6M
    reforma_pj = calcular_reforma_rural(
        ReformaRuralInput(
            tipo_pessoa="pj",
            receita_bruta_anual_brl=Decimal("3000000.00"),
            optar_regime_regular=True,
            regime_produto="redutor_60",
            insumos_tributados_anual_brl=Decimal("1000000.00"),
        ),
        params=load_params("2027-01"),
    )
    assert (
        r27.cenario_pj_lucro_presumido.consumo_brl
        == reforma_pj.imposto_liquido_a_recolher_regular_brl
    )
    assert (
        r27.cenario_pj_lucro_real.consumo_brl == reforma_pj.imposto_liquido_a_recolher_regular_brl
    )
    assert any("PERDA DA FAIXA NÃO CONTRIBUINTE PF" in a for a in r27.alertas)


def test_receita_acima_3_6m_pf_tambem_contribuinte() -> None:
    res = comparar_pf_vs_pj_rural(
        PfVsPjRuralInput.model_validate(
            {
                "receita_bruta_anual_brl": "3600000.00",
                "despesas_dedutiveis_anual_brl": "2500000.00",
                "insumos_creditaveis_anual_brl": "1000000.00",
                "versao_normativa": "2027-01",
            }
        )
    )
    assert res.perda_isencao_pf_3_6m is False
    assert res.cenario_pf.enquadramento_reforma_pf == "contribuinte_obrigatorio"
    assert res.cenario_pf.ibs_cbs_pf_brl == res.cenario_pj_lucro_presumido.consumo_brl
    assert res.cenario_pf.ibs_cbs_pf_brl > Decimal("0.00")


def test_lc224_apenas_sobre_excedente_de_5m_e_alerta_judicializacao() -> None:
    r5m = comparar_pf_vs_pj_rural(
        PfVsPjRuralInput.model_validate(
            {
                "receita_bruta_anual_brl": "5000000.00",
                "despesas_dedutiveis_anual_brl": "3000000.00",
                "versao_normativa": "2026-12",
            }
        )
    )
    assert r5m.cenario_pj_lucro_presumido.receita_faixa_base_lc224_brl == Decimal("5000000.00")
    assert r5m.cenario_pj_lucro_presumido.receita_excedente_lc224_brl == Decimal("0.00")
    assert r5m.cenario_pj_lucro_presumido.base_irpj_brl == Decimal("400000.00")  # 8% de 5M
    assert r5m.cenario_pj_lucro_presumido.base_csll_brl == Decimal("600000.00")  # 12% de 5M
    # Adicional IRPJ: 10% sobre (400k - 240k) = 16k
    assert r5m.cenario_pj_lucro_presumido.irpj_basico_brl == Decimal("60000.00")
    assert r5m.cenario_pj_lucro_presumido.irpj_adicional_brl == Decimal("16000.00")
    assert r5m.cenario_pj_lucro_presumido.irpj_total_brl == Decimal("76000.00")
    assert r5m.cenario_pj_lucro_presumido.csll_brl == Decimal("54000.00")
    assert not any("judicialização" in a.lower() for a in r5m.alertas)

    r6m = comparar_pf_vs_pj_rural(
        PfVsPjRuralInput.model_validate(
            {
                "receita_bruta_anual_brl": "6000000.00",
                "despesas_dedutiveis_anual_brl": "3000000.00",
                "versao_normativa": "2026-12",
            }
        )
    )
    lp = r6m.cenario_pj_lucro_presumido
    assert lp.receita_faixa_base_lc224_brl == Decimal("5000000.00")
    assert lp.receita_excedente_lc224_brl == Decimal("1000000.00")
    # 5M * 8% = 400k + 1M * 8.8% = 88k => 488k (NÃO 6M * 8.8% = 528k!)
    assert lp.base_irpj_brl == Decimal("488000.00")
    # 5M * 12% = 600k + 1M * 13.2% = 132k => 732k (NÃO 6M * 13.2% = 792k!)
    assert lp.base_csll_brl == Decimal("732000.00")
    assert lp.irpj_basico_brl == Decimal("73200.00")
    assert lp.irpj_adicional_brl == Decimal("24800.00")  # (488k - 240k) * 10%
    assert lp.irpj_total_brl == Decimal("98000.00")
    assert lp.csll_brl == Decimal("65880.00")
    assert any("judicialização" in a.lower() and "TRF3/STF" in a for a in r6m.alertas)


def test_dividendos_lei_15270_50000_isento_vs_50000_01_sobre_total() -> None:
    pjp = load_params("2026-12").pj_rural

    # Exatamente R$ 50.000,00/mês por sócio (R$ 600.000,00/ano) -> ISENTO e sem alerta IRPFM
    isento = _calcular_dividendos(
        Decimal("600000.00"), 1, Decimal("0.00"), Decimal("0.00"), True, pjp
    )
    assert isento.dividendo_mensal_por_socio_brl == Decimal("50000.00")
    assert isento.irrf_incide is False
    assert isento.irrf_mensal_por_socio_brl == Decimal("0.00")
    assert isento.irrf_anual_total_brl == Decimal("0.00")
    assert isento.alerta_irpfm_anual is False

    # R$ 50.000,01/mês por sócio (R$ 600.000,12/ano) -> 10% sobre o TOTAL distribuído!
    tributado = _calcular_dividendos(
        Decimal("600000.12"), 1, Decimal("0.00"), Decimal("0.00"), True, pjp
    )
    assert tributado.dividendo_mensal_por_socio_brl == Decimal("50000.01")
    assert tributado.irrf_incide is True
    assert tributado.irrf_mensal_por_socio_brl == Decimal("5000.00")  # 10% de 50.000,01
    assert tributado.irrf_anual_total_brl == Decimal("60000.00")
    assert tributado.alerta_irpfm_anual is True

    # 2 sócios recebendo R$ 1.200.000,00/ano (R$ 50.000,00/mês cada) -> ISENTO!
    dois_socios = _calcular_dividendos(
        Decimal("1200000.00"), 2, Decimal("0.00"), Decimal("0.00"), True, pjp
    )
    assert dois_socios.dividendo_mensal_por_socio_brl == Decimal("50000.00")
    assert dois_socios.irrf_incide is False
    assert dois_socios.alerta_irpfm_anual is False


def test_aliquota_zero_pis_cofins_2026() -> None:
    res = comparar_pf_vs_pj_rural(
        PfVsPjRuralInput.model_validate(
            {
                "receita_bruta_anual_brl": "4000000.00",
                "despesas_dedutiveis_anual_brl": "3600000.00",
                "aliquota_zero_pis_cofins": True,
                "versao_normativa": "2026-12",
            }
        )
    )
    assert res.cenario_pj_lucro_presumido.consumo_brl == Decimal("0.00")
    assert res.cenario_pj_lucro_real.consumo_brl == Decimal("0.00")
    assert "alíquota zero" in res.cenario_pj_lucro_presumido.consumo_descricao.lower()


def test_margem_alta_lp_vence_lr_e_margem_baixa_lr_vence_lp() -> None:
    # Margem alta (50%) em 2027-01: Lucro Presumido deve vencer Lucro Real
    alta = comparar_pf_vs_pj_rural(
        PfVsPjRuralInput.model_validate(
            {
                "receita_bruta_anual_brl": "4000000.00",
                "despesas_dedutiveis_anual_brl": "2000000.00",
                "insumos_creditaveis_anual_brl": "1500000.00",
                "num_socios": 2,
                "versao_normativa": "2027-01",
            }
        )
    )
    assert (
        alta.cenario_pj_lucro_presumido.carga_total_brl < alta.cenario_pj_lucro_real.carga_total_brl
    )

    # Margem baixa (5%) em 2027-01: Lucro Real deve vencer Lucro Presumido
    baixa = comparar_pf_vs_pj_rural(
        PfVsPjRuralInput.model_validate(
            {
                "receita_bruta_anual_brl": "4000000.00",
                "despesas_dedutiveis_anual_brl": "3800000.00",
                "insumos_creditaveis_anual_brl": "2000000.00",
                "num_socios": 2,
                "versao_normativa": "2027-01",
            }
        )
    )
    assert (
        baixa.cenario_pj_lucro_real.carga_total_brl
        < baixa.cenario_pj_lucro_presumido.carga_total_brl
    )
    assert baixa.ponto_equilibrio_lp_lr.margem_equilibrio_aproximada_pct is not None


def test_zero_dupla_contagem_inss_pro_labore_folha_vs_comercializacao() -> None:
    # Folha alta (500k) -> comercialização vence -> sem INSS patronal extra sobre pró-labore
    comerc = comparar_pf_vs_pj_rural(
        PfVsPjRuralInput.model_validate(
            {
                "receita_bruta_anual_brl": "4000000.00",
                "despesas_dedutiveis_anual_brl": "2500000.00",
                "folha_salarial_anual_brl": "500000.00",
                "num_socios": 2,
                "pro_labore_mensal_por_socio_brl": "10000.00",  # acima do teto RGPS 8.475,55
                "versao_normativa": "2026-12",
            }
        )
    )
    assert comerc.cenario_pj_lucro_presumido.opcao_funrural == "comercializacao"
    assert comerc.pro_labore_inss.inss_patronal_aplicavel is False
    assert comerc.pro_labore_inss.inss_patronal_pro_labore_anual_brl == Decimal("0.00")
    assert comerc.pro_labore_inss.base_inss_mensal_por_socio_brl == Decimal("8475.55")
    assert comerc.pro_labore_inss.inss_individual_mensal_por_socio_brl == Decimal("932.31")
    assert comerc.pro_labore_inss.inss_individual_anual_total_brl == Decimal("22375.44")

    # Folha muito baixa (0) -> opção folha vence -> INSS patronal 20% SOMENTE sobre pró-labore!
    folha_opt = comparar_pf_vs_pj_rural(
        PfVsPjRuralInput.model_validate(
            {
                "receita_bruta_anual_brl": "4000000.00",
                "despesas_dedutiveis_anual_brl": "2500000.00",
                "folha_salarial_anual_brl": "50000.00",
                "num_socios": 2,
                "pro_labore_mensal_por_socio_brl": "5000.00",  # total anual = 120.000,00
                "versao_normativa": "2026-12",
            }
        )
    )
    assert folha_opt.cenario_pj_lucro_presumido.opcao_funrural == "folha"
    assert folha_opt.pro_labore_inss.inss_patronal_aplicavel is True
    assert folha_opt.pro_labore_inss.inss_patronal_pro_labore_anual_brl == Decimal("24000.00")
    fun_direto = calcular_funrural(
        FunruralInput(
            perfil="pj_rural",
            receita_bruta_anual_brl=Decimal("4000000.00"),
            folha_salarial_anual_brl=Decimal("50000.00"),
            ano_referencia=2026,
        ),
        params=load_params("2026-12"),
    )
    assert folha_opt.cenario_pj_lucro_presumido.funrural_melhor_brl == fun_direto.folha_total_brl
    # Verifica que carga_total soma cada rubrica exatamente uma vez
    lp = folha_opt.cenario_pj_lucro_presumido
    assert lp.tributos_pj_brl == (
        lp.irpj_total_brl
        + lp.csll_brl
        + lp.funrural_melhor_brl
        + lp.inss_patronal_pro_labore_brl
        + lp.consumo_brl
    )
    assert lp.carga_total_brl == (
        lp.tributos_pj_brl + lp.inss_socios_individual_brl + lp.dividendos.irrf_anual_total_brl
    )


def test_orchestrates_existing_irpf_engine_without_duplication() -> None:
    params = load_params("2026-12")
    res = comparar_pf_vs_pj_rural(
        PfVsPjRuralInput.model_validate(
            {
                "receita_bruta_anual_brl": "2000000.00",
                "despesas_dedutiveis_anual_brl": "1600000.00",
                "folha_salarial_anual_brl": "100000.00",
                "prejuizo_acumulado_anterior_brl": "50000.00",
                "versao_normativa": "2026-12",
            }
        ),
        params=params,
    )
    fun_pf = calcular_funrural(
        FunruralInput(
            perfil="pf_contribuinte_individual",
            receita_bruta_anual_brl=Decimal("2000000.00"),
            folha_salarial_anual_brl=Decimal("100000.00"),
            ano_referencia=2026,
        ),
        params=params,
    )
    fun_pf_melhor = min(fun_pf.comercializacao_total_brl, fun_pf.folha_total_brl)
    irpf_direto = calcular_irpf_lcdpr(
        IrpfLcdprInput(
            receita_bruta_anual=Decimal("2000000.00"),
            despesas_custeio_investimento=Decimal("1700000.00") + fun_pf_melhor,
            prejuizo_acumulado_anterior=Decimal("50000.00"),
            versao_normativa="2026-12",
        ),
        params=params,
    )
    assert res.cenario_pf.opcao_irpf == irpf_direto.opcao_mais_vantajosa
    assert res.cenario_pf.irpf_real_marginal_brl == irpf_direto.irpf_real.imposto_devido_brl
    assert (
        res.cenario_pf.irpf_arbitrado_marginal_brl == irpf_direto.irpf_arbitrado.imposto_devido_brl
    )
    assert any("Simetria de dedução" in a for a in res.alertas)
    assert any("IRRF/IRPF progressivo pessoal sobre o pró-labore" in c for c in res.custos_omitidos)
    assert not any("IRRF/IRPF SOBRE PRÓ-LABORE" in a for a in res.alertas)

    com_pl = comparar_pf_vs_pj_rural(
        PfVsPjRuralInput.model_validate(
            {
                "receita_bruta_anual_brl": "2000000.00",
                "despesas_dedutiveis_anual_brl": "1600000.00",
                "pro_labore_mensal_por_socio_brl": "5000.00",
                "versao_normativa": "2026-12",
            }
        ),
        params=params,
    )
    assert any("IRRF/IRPF SOBRE PRÓ-LABORE" in a for a in com_pl.alertas)
    normas = [c.norma for c in com_pl.citacoes]
    assert "Lei nº 9.249/1995" in normas
    assert "Lei nº 9.430/1996" in normas


def test_zero_pii_and_strict_validation() -> None:
    with pytest.raises(ValidationError):
        PfVsPjRuralInput.model_validate({"receita_bruta_anual_brl": 1000.5})  # float proibido
    with pytest.raises(ValidationError):
        PfVsPjRuralInput.model_validate(
            {"receita_bruta_anual_brl": "1000.00", "cpf": "12345678901"}
        )
    with pytest.raises(ValidationError):
        PfVsPjRuralInput.model_validate(
            {"receita_bruta_anual_brl": "1000.00", "aliquota_zero_pis_cofins": "12345678901"}
        )
    # Boolean estrito passa na validação Zero-PII
    assert_no_pii_in_mapping(
        {
            "receita_bruta_anual_brl": "1000000.00",
            "aliquota_zero_pis_cofins": True,
        }
    )
    with pytest.raises(ValueError, match="Zero-PII"):
        assert_no_pii_in_mapping({"aliquota_zero_pis_cofins": "12345678901"})
