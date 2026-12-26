"""Motor determinístico integrado PF vs. PJ Rural 2026/2027 (WBS 9.2).

Orquestra diretamente os três motores oficiais já existentes (zero duplicação de fórmulas):
- ``calcular_irpf_lcdpr`` / ``calcular_irpf_anual`` (IRPF Atividade Rural PF)
- ``calcular_funrural`` (FUNRURAL PF e PJ: comercialização vs. folha)
- ``calcular_reforma_rural`` (IBS/CBS LC nº 214/2025: corte R$ 3,6M PF e regime regular PJ)

Todos os parâmetros normativos vêm exclusivamente dos arquivos TOML via ``load_params``
com aritmética exata ``Decimal`` (``ROUND_HALF_UP``).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from campo_br.core.citations import LegalCitation
from campo_br.core.money import CEM, ZERO, format_brl, quantize_brl, quantize_pct
from campo_br.models.funrural import AnoReferenciaFunrural, FunruralInput
from campo_br.models.irpf_lcdpr import IrpfLcdprInput
from campo_br.models.pf_vs_pj_rural import (
    AVISO_LEGAL_PF_VS_PJ_RURAL,
    CenarioPfResumo,
    CenarioPjResumo,
    ComparativoRankingItem,
    DividendosResumo,
    PfVsPjRuralInput,
    PfVsPjRuralResult,
    PontoEquilibrioLpLr,
    ProLaboreInssResumo,
    RegimeComparadoRural,
)
from campo_br.models.reforma_rural import ReformaRuralInput
from campo_br.params import PjRuralParams, StatutoryParams, load_params
from campo_br.rules.funrural import calcular_funrural
from campo_br.rules.irpf_lcdpr import calcular_irpf_anual, calcular_irpf_lcdpr
from campo_br.rules.reforma_rural import calcular_reforma_rural

_DOZE = Decimal("12")
_PCT_ZERO = Decimal("0.00")

_URL_LEI_9249 = "https://www.planalto.gov.br/ccivil_03/leis/l9249.htm"
_URL_LEI_9430 = "https://www.planalto.gov.br/ccivil_03/leis/l9430.htm"
_URL_LEI_9250 = "https://www.planalto.gov.br/ccivil_03/leis/l9250.htm"
_URL_LC_214 = "https://www.planalto.gov.br/ccivil_03/leis/lcp/lcp214.htm"
_URL_LEI_8870 = "https://www.planalto.gov.br/ccivil_03/leis/l8870.htm"

_CUSTOS_OMITIDOS: tuple[str, ...] = (
    "IRRF/IRPF progressivo pessoal sobre o pró-labore dos sócios (a simulação contabiliza "
    "apenas INSS individual 11%, INSS patronal 20% na folha e IRRF 10% sobre dividendos).",
    "Honorários contábeis mensais e anuais (escrituração PJ costuma ser maior que PF).",
    "Obrigações acessórias digitais (ECD, ECF, EFD-Contribuições/SPED, DCTFWeb e eSocial).",
    "Abertura, alteração contratual, certificado e-CNPJ e taxas de Junta Comercial.",
    "Planejamento sucessório, ITCMD, holding patrimonial e governança familiar.",
    "Custo de capital e eventuais restrições de acesso a linhas PRONAF/PRONAMP na PJ.",
)


def _fmt_pct_br(value: Decimal) -> str:
    return f"{value}".replace(".", ",")


def _safe_pct(parte: Decimal, todo: Decimal) -> Decimal:
    if todo <= ZERO:
        return _PCT_ZERO
    return quantize_pct((parte * CEM) / todo, places=2)


def _calcular_irpj_csll(
    base_irpj: Decimal,
    base_csll: Decimal,
    pjp: PjRuralParams,
) -> tuple[Decimal, Decimal, Decimal, Decimal]:
    """Calcula ``(irpj_basico, irpj_adicional, irpj_total, csll)`` em BRL exato."""
    b_irpj = max(ZERO, quantize_brl(base_irpj))
    b_csll = max(ZERO, quantize_brl(base_csll))
    irpj_basico = quantize_brl((b_irpj * pjp.irpj_aliquota_pct) / CEM)
    excedente_adic = max(ZERO, b_irpj - quantize_brl(pjp.irpj_adicional_limite_anual))
    irpj_adicional = quantize_brl((excedente_adic * pjp.irpj_adicional_pct) / CEM)
    irpj_total = irpj_basico + irpj_adicional
    csll = quantize_brl((b_csll * pjp.csll_aliquota_pct) / CEM)
    return irpj_basico, irpj_adicional, irpj_total, csll


def _calcular_dividendos(
    lucro_distribuivel_anual: Decimal,
    num_socios: int,
    pro_labore_anual_por_socio: Decimal,
    outras_rendas_pf_anuais: Decimal,
    distribuir_mensalmente: bool,
    pjp: PjRuralParams,
) -> DividendosResumo:
    """Aplica a regra exata de retenção da Lei nº 15.270/2025 (art. 6º-A, Lei nº 9.250/1995).

    Se o dividendo mensal por sócio for estritamente superior ao limite de isenção
    (R$ 50.000,00/mês), o IRRF de 10% incide sobre o TOTAL distribuído no mês por sócio,
    e não apenas sobre o excedente.
    """
    lucro = max(ZERO, quantize_brl(lucro_distribuivel_anual))
    limite_mensal = quantize_brl(pjp.dividendo_isencao_mensal_brl)
    limite_irpfm = quantize_brl(pjp.irpfm_limite_anual_brl)
    socios_dec = Decimal(num_socios)

    if not distribuir_mensalmente or lucro <= ZERO:
        renda_socio = quantize_brl(pro_labore_anual_por_socio + outras_rendas_pf_anuais)
        return DividendosResumo(
            distribuicao_mensal_ativa=distribuir_mensalmente,
            lucro_distribuivel_anual_brl=lucro,
            dividendo_anual_por_socio_brl=ZERO,
            dividendo_mensal_por_socio_brl=ZERO,
            limite_isencao_mensal_brl=limite_mensal,
            irrf_incide=False,
            irrf_mensal_por_socio_brl=ZERO,
            irrf_anual_total_brl=ZERO,
            renda_anual_estimada_por_socio_brl=renda_socio,
            alerta_irpfm_anual=renda_socio > limite_irpfm,
        )

    dividendo_anual_socio = quantize_brl(lucro / socios_dec)
    dividendo_mensal_socio = quantize_brl(lucro / (socios_dec * _DOZE))
    irrf_incide = dividendo_mensal_socio > limite_mensal
    if irrf_incide:
        irrf_mensal_socio = quantize_brl(
            (dividendo_mensal_socio * pjp.dividendo_irrf_aliquota_pct) / CEM
        )
        irrf_anual_total = quantize_brl(irrf_mensal_socio * socios_dec * _DOZE)
    else:
        irrf_mensal_socio = ZERO
        irrf_anual_total = ZERO

    renda_socio = quantize_brl(
        dividendo_anual_socio + pro_labore_anual_por_socio + outras_rendas_pf_anuais
    )
    alerta_irpfm = dividendo_anual_socio > limite_irpfm or renda_socio > limite_irpfm

    return DividendosResumo(
        distribuicao_mensal_ativa=True,
        lucro_distribuivel_anual_brl=lucro,
        dividendo_anual_por_socio_brl=dividendo_anual_socio,
        dividendo_mensal_por_socio_brl=dividendo_mensal_socio,
        limite_isencao_mensal_brl=limite_mensal,
        irrf_incide=irrf_incide,
        irrf_mensal_por_socio_brl=irrf_mensal_socio,
        irrf_anual_total_brl=irrf_anual_total,
        renda_anual_estimada_por_socio_brl=renda_socio,
        alerta_irpfm_anual=alerta_irpfm,
    )


def _calcular_ponto_equilibrio_lp_lr(
    receita: Decimal,
    custos_operacionais_totais: Decimal,
    base_presumida_irpj: Decimal,
    base_presumida_csll: Decimal,
    irpj_total_lp: Decimal,
    csll_lp: Decimal,
    consumo_lp_brl: Decimal,
    consumo_lr_brl: Decimal,
    consumo_lr_dedutivel_base: Decimal,
    funrural_pj_melhor_brl: Decimal,
    inss_patronal_pro_labore_brl: Decimal,
    pjp: PjRuralParams,
) -> PontoEquilibrioLpLr:
    """Calcula ponto de equilíbrio fechado (Decimal exato, sem float) entre LP e LR."""
    lucro_operacional = receita - custos_operacionais_totais
    margem_atual = _safe_pct(lucro_operacional, receita)
    presuncao_irpj_pond = _safe_pct(base_presumida_irpj, receita)
    presuncao_csll_pond = _safe_pct(base_presumida_csll, receita)

    if receita <= ZERO:
        return PontoEquilibrioLpLr(
            margem_operacional_atual_pct=_PCT_ZERO,
            presuncao_irpj_ponderada_pct=_PCT_ZERO,
            presuncao_csll_ponderada_pct=_PCT_ZERO,
            margem_equilibrio_aproximada_pct=None,
            lucro_tributavel_equilibrio_brl=None,
            nota="Informe receita bruta anual maior que zero para estimar o ponto de equilíbrio.",
        )

    t_alvo = irpj_total_lp + csll_lp + consumo_lp_brl - consumo_lr_brl
    if t_alvo <= ZERO:
        return PontoEquilibrioLpLr(
            margem_operacional_atual_pct=margem_atual,
            presuncao_irpj_ponderada_pct=presuncao_irpj_pond,
            presuncao_csll_ponderada_pct=presuncao_csll_pond,
            margem_equilibrio_aproximada_pct=None,
            lucro_tributavel_equilibrio_brl=None,
            nota=(
                "Na estrutura de tributos sobre consumo atual, o diferencial de PIS/COFINS "
                "supera o IRPJ+CSLL do Lucro Presumido; o Lucro Real exige mais créditos sobre "
                "insumos ou enquadramento em alíquota zero/reforma para empatar."
            ),
        )

    limite_adic = quantize_brl(pjp.irpj_adicional_limite_anual)
    r1 = (pjp.irpj_aliquota_pct + pjp.csll_aliquota_pct) / CEM
    r2 = (pjp.irpj_aliquota_pct + pjp.irpj_adicional_pct + pjp.csll_aliquota_pct) / CEM
    t_240 = limite_adic * r1

    l_eq_exact = t_alvo / r1 if t_alvo <= t_240 else limite_adic + (t_alvo - t_240) / r2

    l_eq_brl = quantize_brl(l_eq_exact)
    deducoes_extras = (
        funrural_pj_melhor_brl + inss_patronal_pro_labore_brl + consumo_lr_dedutivel_base
    )
    margem_eq_pct = quantize_pct(((l_eq_exact + deducoes_extras) * CEM) / receita, places=2)

    return PontoEquilibrioLpLr(
        margem_operacional_atual_pct=margem_atual,
        presuncao_irpj_ponderada_pct=presuncao_irpj_pond,
        presuncao_csll_ponderada_pct=presuncao_csll_pond,
        margem_equilibrio_aproximada_pct=margem_eq_pct,
        lucro_tributavel_equilibrio_brl=l_eq_brl,
        nota=(
            "Margem operacional aproximada (receita - despesas - folha - pró-labore) / receita "
            "em que a carga PJ (IRPJ + CSLL + consumo) do Lucro Real iguala a do Lucro "
            f"Presumido: {_fmt_pct_br(margem_eq_pct)}% (antes do efeito pessoal de IRRF sobre "
            "dividendos). Abaixo dessa margem o Lucro Real tende a pagar menos; acima, o Lucro "
            "Presumido tende a ser mais econômico."
        ),
    )


def _resolve_ano_funrural(params: StatutoryParams) -> AnoReferenciaFunrural:
    year = params.meta.effective_from.year
    return 2027 if year >= 2027 else 2026


def _build_citations(
    params: StatutoryParams,
    em_reforma: bool,
) -> list[LegalCitation]:
    pjp = params.pj_rural
    rp = params.reforma_rural
    citacoes: list[LegalCitation] = [
        LegalCitation(
            norma="Lei nº 9.249/1995",
            dispositivo="Arts. 15 e 20 (bases de presunção rural e adicional IRPJ)",
            url_oficial=_URL_LEI_9249,
            resumo=(
                "Base de presunção padrão da atividade rural "
                f"({_fmt_pct_br(pjp.presuncao_irpj_base_pct)}% "
                f"IRPJ e {_fmt_pct_br(pjp.presuncao_csll_base_pct)}% CSLL), IRPJ de "
                f"{_fmt_pct_br(pjp.irpj_aliquota_pct)}% + adicional de "
                f"{_fmt_pct_br(pjp.irpj_adicional_pct)}% acima de "
                f"{format_brl(pjp.irpj_adicional_limite_anual)}/ano e CSLL de "
                f"{_fmt_pct_br(pjp.csll_aliquota_pct)}%."
            ),
        ),
        LegalCitation(
            norma="Lei nº 9.430/1996",
            dispositivo="Regimes Lucro Presumido e Lucro Real",
            url_oficial=_URL_LEI_9430,
            resumo="Disciplina apuração trimestral/anual de IRPJ e CSLL para pessoas jurídicas.",
        ),
        LegalCitation(
            norma="LC nº 224/2025",
            dispositivo="Majoração +10% sobre presunção excedente a R$ 5.000.000,00/ano",
            resumo=pjp.nota_lc224_judicializacao,
            provisional=False,
        ),
        LegalCitation(
            norma="Lei nº 15.270/2025",
            dispositivo="Art. 6º-A da Lei nº 9.250/1995 (dividendos e IRPFM)",
            url_oficial=_URL_LEI_9250,
            resumo=(
                f"Retenção na fonte de {_fmt_pct_br(pjp.dividendo_irrf_aliquota_pct)}% sobre o "
                f"TOTAL de dividendos mensais pagos por sócio quando superiores a "
                f"{format_brl(pjp.dividendo_isencao_mensal_brl)}/mês, e alerta de IRPFM acima de "
                f"{format_brl(pjp.irpfm_limite_anual_brl)}/ano."
            ),
        ),
        LegalCitation(
            norma="Lei nº 8.212/1991 e Lei nº 8.870/1994",
            dispositivo="FUNRURAL PF/PJ e contribuição previdenciária sobre pró-labore",
            url_oficial=_URL_LEI_8870,
            resumo=(
                f"INSS individual do sócio ({_fmt_pct_br(pjp.inss_pro_labore_individual_pct)}% até "
                f"o teto RGPS {format_brl(pjp.inss_teto_brl)}) e patronal "
                f"({_fmt_pct_br(pjp.inss_patronal_pro_labore_pct)}%) quando a PJ opta pela folha."
            ),
            provisional=pjp.provisional,
        ),
    ]
    if em_reforma:
        citacoes.append(
            LegalCitation(
                norma="LC nº 214/2025",
                dispositivo="Arts. 164 a 168 (IBS/CBS no campo)",
                url_oficial=_URL_LC_214,
                resumo=(
                    f"Faixa de não contribuinte PF abaixo de "
                    f"{format_brl(rp.limite_nao_contribuinte_anual)}/ano e regime regular de "
                    "CBS/IBS para contribuintes PJ a partir da transição 2027."
                ),
                provisional=rp.provisional,
            )
        )
    return citacoes


def comparar_pf_vs_pj_rural(
    payload: PfVsPjRuralInput,
    *,
    params: StatutoryParams | None = None,
    version_or_date: str | date | None = None,
) -> PfVsPjRuralResult:
    """Compara carga tributária total anual entre PF Rural, PJ Lucro Presumido e PJ Lucro Real."""
    if params is not None and version_or_date is not None:
        raise ValueError("Informe apenas 'params' ou 'version_or_date', não ambos.")

    target_version = version_or_date if version_or_date is not None else payload.versao_normativa
    resolved_params = params if params is not None else load_params(target_version)
    pjp = resolved_params.pj_rural
    rp = resolved_params.reforma_rural
    ano_funrural = _resolve_ano_funrural(resolved_params)
    em_reforma = pjp.substitui_pis_cofins_por_cbs_ibs

    receita = quantize_brl(payload.receita_bruta_anual_brl)
    despesas_operacionais = quantize_brl(payload.despesas_dedutiveis_anual_brl)
    folha_empregados = quantize_brl(payload.folha_salarial_anual_brl)
    insumos = quantize_brl(payload.insumos_creditaveis_anual_brl)
    outras_rendas_pf = quantize_brl(payload.outras_rendas_pf_anuais_brl)
    prejuizo_anterior = quantize_brl(payload.prejuizo_acumulado_anterior_brl)

    num_socios = payload.num_socios
    socios_dec = Decimal(num_socios)
    pro_labore_mensal_socio = quantize_brl(payload.pro_labore_mensal_por_socio_brl)
    pro_labore_anual_socio = quantize_brl(pro_labore_mensal_socio * _DOZE)
    pro_labore_anual_total = quantize_brl(pro_labore_anual_socio * socios_dec)

    alertas: list[str] = []

    # ------------------------------------------------------------------
    # 1. Orquestração: CENÁRIO PF RURAL (melhor regime)
    # ------------------------------------------------------------------
    funrural_pf = calcular_funrural(
        FunruralInput(
            perfil="pf_contribuinte_individual",
            receita_bruta_anual_brl=receita,
            percentual_receita_jan_fev_pct=payload.percentual_receita_jan_fev_pct,
            folha_salarial_anual_brl=folha_empregados,
            rat_folha_pct=payload.rat_folha_pct,
            fap=payload.fap,
            ano_referencia=ano_funrural,
        ),
        params=resolved_params,
    )
    funrural_pf_melhor = min(funrural_pf.comercializacao_total_brl, funrural_pf.folha_total_brl)

    # IN SRF nº 83/2001: FUNRURAL/SENAR pago é dedutível no Resultado Real PF,
    # garantindo simetria com a dedução de FUNRURAL PJ no Lucro Real.
    despesas_totais_pf = despesas_operacionais + folha_empregados + funrural_pf_melhor
    irpf_res = calcular_irpf_lcdpr(
        IrpfLcdprInput(
            receita_bruta_anual=receita,
            despesas_custeio_investimento=despesas_totais_pf,
            prejuizo_acumulado_anterior=prejuizo_anterior,
            outras_rendas_tributaveis_anuais=outras_rendas_pf,
            exploracao_em_parceria_ou_condominio=False,
            percentual_participacao_pct=Decimal("100.00"),
            versao_normativa=payload.versao_normativa,
        ),
        params=resolved_params,
    )

    if outras_rendas_pf > ZERO:
        irpf_base_outras = calcular_irpf_anual(
            outras_rendas_pf, resolved_params.irpf_rural
        ).imposto_devido_brl
        irpf_real_marginal = max(ZERO, irpf_res.irpf_real.imposto_devido_brl - irpf_base_outras)
        irpf_arb_marginal = max(ZERO, irpf_res.irpf_arbitrado.imposto_devido_brl - irpf_base_outras)
    else:
        irpf_real_marginal = irpf_res.irpf_real.imposto_devido_brl
        irpf_arb_marginal = irpf_res.irpf_arbitrado.imposto_devido_brl

    irpf_pf_melhor = min(irpf_real_marginal, irpf_arb_marginal)

    limite_nao_contrib_pf = quantize_brl(rp.limite_nao_contribuinte_anual)
    enquadramento_reforma_pf: str
    if em_reforma:
        reforma_pf = calcular_reforma_rural(
            ReformaRuralInput(
                tipo_pessoa="pf",
                receita_bruta_anual_brl=receita,
                produtor_integrado=False,
                optar_regime_regular=False,
                regime_produto=payload.regime_produto_reforma,
                insumos_tributados_anual_brl=insumos,
                aliquota_media_insumos_pct=payload.aliquota_media_insumos_pct,
            ),
            params=resolved_params,
        )
        enquadramento_reforma_pf = reforma_pf.enquadramento
        if reforma_pf.enquadramento == "nao_contribuinte":
            ibs_cbs_pf_brl = ZERO
            ibs_cbs_pf_credito_brl = ZERO
            alertas.append(
                f"PF Rural em {resolved_params.meta.version}: receita abaixo de "
                f"{format_brl(limite_nao_contrib_pf)}/ano mantém condição de não contribuinte "
                "IBS/CBS (R$ 0,00 direto; LC nº 214/2025, art. 164). Avalie eventual opção "
                "voluntária caso possua alto volume de créditos sobre insumos."
            )
        else:
            ibs_cbs_pf_brl = reforma_pf.imposto_liquido_a_recolher_regular_brl
            ibs_cbs_pf_credito_brl = reforma_pf.credito_acumulado_regular_brl
    else:
        ibs_cbs_pf_brl = ZERO
        ibs_cbs_pf_credito_brl = ZERO
        enquadramento_reforma_pf = "nao_vigente_2026"

    carga_pf = irpf_pf_melhor + funrural_pf_melhor + ibs_cbs_pf_brl
    lucro_liq_pf = receita - despesas_operacionais - folha_empregados - carga_pf

    cenario_pf = CenarioPfResumo(
        opcao_irpf=irpf_res.opcao_mais_vantajosa,
        irpf_real_marginal_brl=irpf_real_marginal,
        irpf_arbitrado_marginal_brl=irpf_arb_marginal,
        irpf_rural_melhor_brl=irpf_pf_melhor,
        lcdpr_obrigatorio=irpf_res.lcdpr_obrigatorio,
        opcao_funrural=funrural_pf.opcao_mais_economica,
        funrural_comercializacao_brl=funrural_pf.comercializacao_total_brl,
        funrural_folha_brl=funrural_pf.folha_total_brl,
        funrural_melhor_brl=funrural_pf_melhor,
        ibs_cbs_pf_brl=ibs_cbs_pf_brl,
        ibs_cbs_credito_acumulado_brl=ibs_cbs_pf_credito_brl,
        enquadramento_reforma_pf=enquadramento_reforma_pf,
        carga_total_brl=carga_pf,
        aliquota_efetiva_pct=_safe_pct(carga_pf, receita),
        lucro_liquido_estimado_brl=lucro_liq_pf,
    )

    # ------------------------------------------------------------------
    # 2. Orquestração: FUNRURAL PJ + Pró-labore / INSS (zero dupla contagem)
    # ------------------------------------------------------------------
    funrural_pj = calcular_funrural(
        FunruralInput(
            perfil="pj_rural",
            receita_bruta_anual_brl=receita,
            percentual_receita_jan_fev_pct=payload.percentual_receita_jan_fev_pct,
            folha_salarial_anual_brl=folha_empregados,
            rat_folha_pct=payload.rat_folha_pct,
            fap=payload.fap,
            ano_referencia=ano_funrural,
        ),
        params=resolved_params,
    )
    funrural_pj_melhor = min(funrural_pj.comercializacao_total_brl, funrural_pj.folha_total_brl)

    teto_rgps = quantize_brl(pjp.inss_teto_brl)
    base_inss_mensal_socio = min(pro_labore_mensal_socio, teto_rgps)
    inss_indiv_mensal_socio = quantize_brl(
        (base_inss_mensal_socio * pjp.inss_pro_labore_individual_pct) / CEM
    )
    inss_indiv_anual_total = quantize_brl(inss_indiv_mensal_socio * socios_dec * _DOZE)

    inss_patronal_aplicavel = funrural_pj.opcao_mais_economica == "folha"
    if inss_patronal_aplicavel and pro_labore_anual_total > ZERO:
        inss_patronal_pro_labore = quantize_brl(
            (pro_labore_anual_total * pjp.inss_patronal_pro_labore_pct) / CEM
        )
    else:
        inss_patronal_pro_labore = ZERO

    regra_sem_dupla = (
        "folha_salarial_anual_brl informa apenas empregados (enviada ao motor calcular_funrural). "
        "O INSS patronal de 20% sobre pró-labore (sem RAT/FAP) é apurado separadamente e uma "
        "única vez somente quando a PJ opta pela folha; na opção comercialização, a substituição "
        "rural cobre a cota patronal. O INSS individual de 11% (limitado ao teto RGPS) é retido "
        "do pró-labore do sócio e não é somado duas vezes como despesa operacional."
    )
    pro_labore_inss = ProLaboreInssResumo(
        num_socios=num_socios,
        pro_labore_mensal_por_socio_brl=pro_labore_mensal_socio,
        pro_labore_anual_total_brl=pro_labore_anual_total,
        teto_rgps_mensal_brl=teto_rgps,
        base_inss_mensal_por_socio_brl=base_inss_mensal_socio,
        inss_individual_mensal_por_socio_brl=inss_indiv_mensal_socio,
        inss_individual_anual_total_brl=inss_indiv_anual_total,
        inss_patronal_aplicavel=inss_patronal_aplicavel,
        inss_patronal_pro_labore_anual_brl=inss_patronal_pro_labore,
        regra_sem_dupla_contagem=regra_sem_dupla,
    )

    # ------------------------------------------------------------------
    # 3. Orquestração: Consumo PJ (CBS/IBS em 2027 ou PIS/COFINS em 2026)
    # ------------------------------------------------------------------
    perda_isencao_pf_3_6m = em_reforma and receita < limite_nao_contrib_pf
    if em_reforma:
        reforma_pj = calcular_reforma_rural(
            ReformaRuralInput(
                tipo_pessoa="pj",
                receita_bruta_anual_brl=receita,
                produtor_integrado=False,
                optar_regime_regular=True,
                regime_produto=payload.regime_produto_reforma,
                insumos_tributados_anual_brl=insumos,
                aliquota_media_insumos_pct=payload.aliquota_media_insumos_pct,
            ),
            params=resolved_params,
        )
        consumo_lp_brl = reforma_pj.imposto_liquido_a_recolher_regular_brl
        consumo_lp_cred_brl = reforma_pj.credito_acumulado_regular_brl
        consumo_lp_desc = "CBS/IBS líquido (regime regular PJ contribuinte — 2027)"

        consumo_lr_brl = reforma_pj.imposto_liquido_a_recolher_regular_brl
        consumo_lr_cred_brl = reforma_pj.credito_acumulado_regular_brl
        consumo_lr_dedutivel_base = ZERO
        consumo_lr_desc = "CBS/IBS líquido (não cumulativo, fora da base do Lucro Real — 2027)"

        if perda_isencao_pf_3_6m:
            alertas.append(
                f"PERDA DA FAIXA NÃO CONTRIBUINTE PF (LC nº 214/2025, art. 164): com receita "
                f"abaixo de {format_brl(limite_nao_contrib_pf)}/ano, a PF permanece fora da "
                "cobrança direta de CBS/IBS, enquanto este comparativo projeta a PJ no regime "
                "regular contribuinte."
            )
    else:
        if payload.aliquota_zero_pis_cofins:
            consumo_lp_brl = ZERO
            consumo_lp_cred_brl = ZERO
            consumo_lp_desc = "PIS/COFINS cumulativo (alíquota zero/exportação/cesta básica)"
            consumo_lr_brl = ZERO
            consumo_lr_cred_brl = ZERO
            consumo_lr_dedutivel_base = ZERO
            consumo_lr_desc = "PIS/COFINS não cumulativo (alíquota zero/exportação/cesta básica)"
        else:
            aliq_cumul = pjp.pis_cumulativo_pct + pjp.cofins_cumulativo_pct
            consumo_lp_brl = quantize_brl((receita * aliq_cumul) / CEM)
            consumo_lp_cred_brl = ZERO
            consumo_lp_desc = (
                f"PIS/COFINS cumulativo ({_fmt_pct_br(pjp.pis_cumulativo_pct)}% + "
                f"{_fmt_pct_br(pjp.cofins_cumulativo_pct)}% = {_fmt_pct_br(aliq_cumul)}%)"
            )
            aliq_nc = pjp.pis_nao_cumulativo_pct + pjp.cofins_nao_cumulativo_pct
            debito_nc = quantize_brl((receita * aliq_nc) / CEM)
            credito_nc = quantize_brl((insumos * aliq_nc) / CEM)
            saldo_nc = debito_nc - credito_nc
            consumo_lr_brl = max(ZERO, saldo_nc)
            consumo_lr_cred_brl = max(ZERO, -saldo_nc)
            consumo_lr_dedutivel_base = consumo_lr_brl
            consumo_lr_desc = (
                f"PIS/COFINS não cumulativo líquido simplificado ({_fmt_pct_br(aliq_nc)}% sobre "
                "receita - créditos sobre insumos creditáveis)"
            )

    # ------------------------------------------------------------------
    # 4. PJ Rural — LUCRO PRESUMIDO (LC nº 224/2025 somente no excedente)
    # ------------------------------------------------------------------
    limite_lc224 = quantize_brl(pjp.lc224_limite_receita_anual)
    receita_base_lc224 = min(receita, limite_lc224)
    receita_exc_lc224 = max(ZERO, receita - limite_lc224)

    pct_irpj_exc = pjp.presuncao_irpj_base_pct * pjp.lc224_fator_majoracao_excedente
    pct_csll_exc = pjp.presuncao_csll_base_pct * pjp.lc224_fator_majoracao_excedente

    base_pres_irpj = quantize_brl(
        (receita_base_lc224 * pjp.presuncao_irpj_base_pct + receita_exc_lc224 * pct_irpj_exc) / CEM
    )
    base_pres_csll = quantize_brl(
        (receita_base_lc224 * pjp.presuncao_csll_base_pct + receita_exc_lc224 * pct_csll_exc) / CEM
    )

    irpj_bas_lp, irpj_adic_lp, irpj_tot_lp, csll_lp = _calcular_irpj_csll(
        base_pres_irpj, base_pres_csll, pjp
    )
    tributos_pj_lp = (
        irpj_tot_lp + csll_lp + funrural_pj_melhor + inss_patronal_pro_labore + consumo_lp_brl
    )
    custos_operacionais_totais = despesas_operacionais + folha_empregados + pro_labore_anual_total
    lucro_distribuivel_lp = max(ZERO, receita - custos_operacionais_totais - tributos_pj_lp)
    div_lp = _calcular_dividendos(
        lucro_distribuivel_lp,
        num_socios,
        pro_labore_anual_socio,
        outras_rendas_pf,
        payload.distribuir_lucros_mensalmente,
        pjp,
    )
    carga_lp = tributos_pj_lp + inss_indiv_anual_total + div_lp.irrf_anual_total_brl
    lucro_liq_lp = receita - despesas_operacionais - folha_empregados - carga_lp

    cenario_lp = CenarioPjResumo(
        regime="pj_lucro_presumido",
        nome="PJ Rural — Lucro Presumido",
        receita_faixa_base_lc224_brl=receita_base_lc224,
        receita_excedente_lc224_brl=receita_exc_lc224,
        base_irpj_brl=base_pres_irpj,
        base_csll_brl=base_pres_csll,
        irpj_basico_brl=irpj_bas_lp,
        irpj_adicional_brl=irpj_adic_lp,
        irpj_total_brl=irpj_tot_lp,
        csll_brl=csll_lp,
        opcao_funrural=funrural_pj.opcao_mais_economica,
        funrural_comercializacao_brl=funrural_pj.comercializacao_total_brl,
        funrural_folha_brl=funrural_pj.folha_total_brl,
        funrural_melhor_brl=funrural_pj_melhor,
        inss_patronal_pro_labore_brl=inss_patronal_pro_labore,
        consumo_brl=consumo_lp_brl,
        consumo_credito_acumulado_brl=consumo_lp_cred_brl,
        consumo_descricao=consumo_lp_desc,
        tributos_pj_brl=tributos_pj_lp,
        inss_socios_individual_brl=inss_indiv_anual_total,
        dividendos=div_lp,
        carga_total_brl=carga_lp,
        aliquota_efetiva_pct=_safe_pct(carga_lp, receita),
        lucro_liquido_estimado_brl=lucro_liq_lp,
    )

    # ------------------------------------------------------------------
    # 5. PJ Rural — LUCRO REAL SIMPLIFICADO
    # ------------------------------------------------------------------
    lucro_trib_lr = max(
        ZERO,
        receita
        - custos_operacionais_totais
        - funrural_pj_melhor
        - inss_patronal_pro_labore
        - consumo_lr_dedutivel_base,
    )
    irpj_bas_lr, irpj_adic_lr, irpj_tot_lr, csll_lr = _calcular_irpj_csll(
        lucro_trib_lr, lucro_trib_lr, pjp
    )
    tributos_pj_lr = (
        irpj_tot_lr + csll_lr + funrural_pj_melhor + inss_patronal_pro_labore + consumo_lr_brl
    )
    lucro_distribuivel_lr = max(ZERO, receita - custos_operacionais_totais - tributos_pj_lr)
    div_lr = _calcular_dividendos(
        lucro_distribuivel_lr,
        num_socios,
        pro_labore_anual_socio,
        outras_rendas_pf,
        payload.distribuir_lucros_mensalmente,
        pjp,
    )
    carga_lr = tributos_pj_lr + inss_indiv_anual_total + div_lr.irrf_anual_total_brl
    lucro_liq_lr = receita - despesas_operacionais - folha_empregados - carga_lr

    cenario_lr = CenarioPjResumo(
        regime="pj_lucro_real",
        nome="PJ Rural — Lucro Real Simplificado",
        receita_faixa_base_lc224_brl=receita_base_lc224,
        receita_excedente_lc224_brl=receita_exc_lc224,
        base_irpj_brl=lucro_trib_lr,
        base_csll_brl=lucro_trib_lr,
        irpj_basico_brl=irpj_bas_lr,
        irpj_adicional_brl=irpj_adic_lr,
        irpj_total_brl=irpj_tot_lr,
        csll_brl=csll_lr,
        opcao_funrural=funrural_pj.opcao_mais_economica,
        funrural_comercializacao_brl=funrural_pj.comercializacao_total_brl,
        funrural_folha_brl=funrural_pj.folha_total_brl,
        funrural_melhor_brl=funrural_pj_melhor,
        inss_patronal_pro_labore_brl=inss_patronal_pro_labore,
        consumo_brl=consumo_lr_brl,
        consumo_credito_acumulado_brl=consumo_lr_cred_brl,
        consumo_descricao=consumo_lr_desc,
        tributos_pj_brl=tributos_pj_lr,
        inss_socios_individual_brl=inss_indiv_anual_total,
        dividendos=div_lr,
        carga_total_brl=carga_lr,
        aliquota_efetiva_pct=_safe_pct(carga_lr, receita),
        lucro_liquido_estimado_brl=lucro_liq_lr,
    )

    # ------------------------------------------------------------------
    # 6. Ranking Lado a Lado & Ponto de Equilíbrio LP vs. LR
    # ------------------------------------------------------------------
    candidatos: list[tuple[int, RegimeComparadoRural, str, Decimal, Decimal, Decimal]] = [
        (0, "pf", cenario_pf.nome, carga_pf, cenario_pf.aliquota_efetiva_pct, lucro_liq_pf),
        (
            1,
            "pj_lucro_presumido",
            cenario_lp.nome,
            carga_lp,
            cenario_lp.aliquota_efetiva_pct,
            lucro_liq_lp,
        ),
        (
            2,
            "pj_lucro_real",
            cenario_lr.nome,
            carga_lr,
            cenario_lr.aliquota_efetiva_pct,
            lucro_liq_lr,
        ),
    ]
    candidatos.sort(key=lambda item: (item[3], item[0]))
    vencedor_carga = candidatos[0][3]
    ranking = [
        ComparativoRankingItem(
            posicao=idx + 1,
            regime=item[1],
            nome=item[2],
            carga_total_brl=item[3],
            aliquota_efetiva_pct=item[4],
            lucro_liquido_estimado_brl=item[5],
            diferenca_vs_vencedor_brl=item[3] - vencedor_carga,
        )
        for idx, item in enumerate(candidatos)
    ]
    regime_vencedor = ranking[0].regime
    economia_vs_segundo = ranking[1].carga_total_brl - ranking[0].carga_total_brl
    economia_vs_pf = carga_pf - ranking[0].carga_total_brl

    ponto_eq = _calcular_ponto_equilibrio_lp_lr(
        receita=receita,
        custos_operacionais_totais=custos_operacionais_totais,
        base_presumida_irpj=base_pres_irpj,
        base_presumida_csll=base_pres_csll,
        irpj_total_lp=irpj_tot_lp,
        csll_lp=csll_lp,
        consumo_lp_brl=consumo_lp_brl,
        consumo_lr_brl=consumo_lr_brl,
        consumo_lr_dedutivel_base=consumo_lr_dedutivel_base,
        funrural_pj_melhor_brl=funrural_pj_melhor,
        inss_patronal_pro_labore_brl=inss_patronal_pro_labore,
        pjp=pjp,
    )

    # ------------------------------------------------------------------
    # 7. Alertas transparentes (provisórios, LC 224, Lei 15.270, custos)
    # ------------------------------------------------------------------
    provisional_geral = (
        pjp.provisional
        or resolved_params.irpf_rural.provisional
        or funrural_pf.provisional
        or funrural_pj.provisional
        or (em_reforma and rp.provisional)
    )

    if receita_exc_lc224 > ZERO:
        alertas.append(pjp.nota_lc224_judicializacao)

    if div_lp.irrf_incide or div_lr.irrf_incide:
        alertas.append(
            f"RETENÇÃO DE DIVIDENDOS (Lei nº 15.270/2025): quando o dividendo mensal por sócio "
            f"ultrapassa {format_brl(pjp.dividendo_isencao_mensal_brl)}, incide IRRF de "
            f"{_fmt_pct_br(pjp.dividendo_irrf_aliquota_pct)}% sobre o TOTAL distribuído naquele "
            "mês por sócio (e não apenas sobre o excedente)."
        )

    if div_lp.alerta_irpfm_anual or div_lr.alerta_irpfm_anual:
        alertas.append(
            f"ALERTA IRPFM (Lei nº 15.270/2025): a renda anual estimada por sócio supera "
            f"{format_brl(pjp.irpfm_limite_anual_brl)}/ano. Avalie com contador rural eventual "
            "apuração anual do Imposto de Renda Pessoa Física Mínimo (IRPFM)."
        )

    if provisional_geral:
        alertas.append(
            f"Parâmetros '{resolved_params.meta.version}' [PROVISÓRIO]: projeção inclui regras "
            "transitórias/provisórias de 2027 (IBS/CBS sujeito ao acordo STF de 21/12/2026, "
            "FUNRURAL mar-dez LC nº 239/2026 e teto RGPS 2027 pendente de portaria MPS/MF)."
        )

    if pro_labore_anual_total > ZERO:
        alertas.append(
            "IRRF/IRPF SOBRE PRÓ-LABORE NÃO INCLUÍDO: o pró-labore anual informado "
            f"({format_brl(pro_labore_anual_total)}) é deduzido da base do Lucro Real e dos "
            "dividendos distribuíveis, mas o IRRF/IRPF progressivo pessoal devido pelos sócios "
            "sobre esse pró-labore não compõe a carga consolidada desta simulação."
        )

    if inss_patronal_aplicavel and pro_labore_anual_total > ZERO:
        alertas.append(
            f"Na opção pela folha do FUNRURAL PJ, o INSS patronal de "
            f"{_fmt_pct_br(pjp.inss_patronal_pro_labore_pct)}% sobre pró-labore "
            f"({format_brl(inss_patronal_pro_labore)}/ano) foi acrescido uma única vez, sem "
            "dupla contagem com folha_salarial_anual_brl."
        )

    alertas.append(
        "Simetria de dedução: no Resultado Real PF, o FUNRURAL/SENAR apurado foi somado "
        "às despesas dedutíveis (IN SRF nº 83/2001), assim como no Lucro Real PJ. Não inclua "
        "folha, pró-labore, FUNRURAL/SENAR, INSS patronal ou tributos sobre consumo em "
        "despesas_dedutiveis_anual_brl."
    )
    alertas.append(
        "Estimativa simplificada: honorários contábeis, obrigações digitais (ECD/ECF/SPED), "
        "abertura/manutenção societária e custos sucessórios/holding não estão incluídos."
    )

    if payload.aliquota_media_insumos_pct is None and em_reforma and insumos > ZERO:
        fator_rem = (CEM - rp.redutor_agro_alimentos_pct) / CEM
        aliq_comb = rp.cbs_efetiva_pct + rp.ibs_teste_pct
        alertas.append(
            f"Insumos na Reforma 2027: aliquota_media_insumos_pct não informada; adotada alíquota "
            f"padrão cheia ({_fmt_pct_br(aliq_comb)}%). Para insumos com redutor agro de "
            f"{_fmt_pct_br(rp.redutor_agro_alimentos_pct)}% "
            f"({_fmt_pct_br(quantize_pct(aliq_comb * fator_rem, 2))}% efetivos), informe o "
            "percentual médio real."
        )

    if not em_reforma and not payload.aliquota_zero_pis_cofins and insumos == ZERO:
        alertas.append(
            "Em 2026-12 (Lucro Real), informe insumos_creditaveis_anual_brl para estimar créditos "
            "de PIS/COFINS não cumulativo (9,25%) ou ative aliquota_zero_pis_cofins se aplicável."
        )

    return PfVsPjRuralResult(
        versao_parametros=resolved_params.meta.version,
        provisional=provisional_geral,
        em_reforma_tributaria=em_reforma,
        perda_isencao_pf_3_6m=perda_isencao_pf_3_6m,
        limite_nao_contribuinte_pf_brl=limite_nao_contrib_pf,
        limite_lc224_brl=limite_lc224,
        receita_bruta_anual_brl=receita,
        despesas_dedutiveis_anual_brl=despesas_operacionais,
        folha_salarial_anual_brl=folha_empregados,
        insumos_creditaveis_anual_brl=insumos,
        pro_labore_inss=pro_labore_inss,
        cenario_pf=cenario_pf,
        cenario_pj_lucro_presumido=cenario_lp,
        cenario_pj_lucro_real=cenario_lr,
        ranking=ranking,
        regime_mais_economico=regime_vencedor,
        economia_vs_segundo_brl=economia_vs_segundo,
        economia_vs_pf_brl=economia_vs_pf,
        ponto_equilibrio_lp_lr=ponto_eq,
        custos_omitidos=list(_CUSTOS_OMITIDOS),
        nota_normativa=pjp.nota_normativa,
        alertas=alertas,
        citacoes=_build_citations(resolved_params, em_reforma),
        aviso_legal=AVISO_LEGAL_PF_VS_PJ_RURAL,
    )


__all__ = ["comparar_pf_vs_pj_rural"]
