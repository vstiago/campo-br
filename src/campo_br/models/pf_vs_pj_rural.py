"""Modelos Pydantic v2 estritos (Zero-PII) para o comparador PF vs. PJ Rural 2027."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import Field, StrictBool, StrictInt

from campo_br.core.citations import LegalCitation
from campo_br.core.money import ZERO
from campo_br.models._base import StrictInputModel, StrictOutputModel
from campo_br.models.funrural import OpcaoFunrural
from campo_br.models.irpf_lcdpr import OpcaoIrpfRural, VersaoNormativaIrpf
from campo_br.models.reforma_rural import RegimeTributarioProduto
from campo_br.models.terra_itr import StrictDecimalInput

RegimeComparadoRural = Literal["pf", "pj_lucro_presumido", "pj_lucro_real"]

AVISO_LEGAL_PF_VS_PJ_RURAL = (
    "Resultado informativo e educacional baseado exclusivamente na legislação federal vigente, "
    "nos parâmetros normativos anônimos e em estimativas simplificadas (custos não tributários "
    "como honorários contábeis, escrituração digital ECD/ECF/SPED, abertura/alteração societária, "
    "holding e planejamento sucessório ficam fora da comparação). "
    "Não substitui orientação de contador rural, advogado tributarista, engenheiro agrônomo, "
    "EMATER/ATER ou instituição financeira."
)


class PfVsPjRuralInput(StrictInputModel):
    """Entrada anônima (Zero-PII) para comparação integrada PF vs. PJ Rural (2026/2027)."""

    receita_bruta_anual_brl: StrictDecimalInput = Field(
        ge=0,
        description="Receita bruta anual da atividade rural em R$ (>= 0).",
    )
    despesas_dedutiveis_anual_brl: StrictDecimalInput = Field(
        default=ZERO,
        ge=0,
        description=(
            "Despesas anuais de custeio, investimentos e custos operacionais dedutíveis em R$ "
            "(exclua folha de empregados, pró-labore, FUNRURAL/SENAR, INSS patronal e tributos "
            "sobre consumo apurados automaticamente pelo motor, evitando dupla dedução)."
        ),
    )
    folha_salarial_anual_brl: StrictDecimalInput = Field(
        default=ZERO,
        ge=0,
        description=(
            "Folha salarial anual de empregados rurais em R$ (excluindo pró-labore dos sócios, "
            "que é informado separadamente e não é contado em dobro)."
        ),
    )
    insumos_creditaveis_anual_brl: StrictDecimalInput = Field(
        default=ZERO,
        ge=0,
        description=(
            "Aquisições anuais de insumos tributados elegíveis a crédito em R$ "
            "(CBS/IBS em 2027 e PIS/COFINS não cumulativo simplificado no Lucro Real em 2026)."
        ),
    )
    num_socios: StrictInt = Field(
        default=1,
        ge=1,
        le=50,
        description="Quantidade de sócios pessoas físicas com participação igualitária (1 a 50).",
    )
    pro_labore_mensal_por_socio_brl: StrictDecimalInput = Field(
        default=ZERO,
        ge=0,
        description="Pró-labore mensal bruto por sócio em R$ (>= 0).",
    )
    outras_rendas_pf_anuais_brl: StrictDecimalInput = Field(
        default=ZERO,
        ge=0,
        description=(
            "Outras rendas tributáveis anuais líquidas de deduções em R$ "
            "(utilizadas para faixa marginal do IRPF PF e alerta de IRPFM na PJ)."
        ),
    )
    prejuizo_acumulado_anterior_brl: StrictDecimalInput = Field(
        default=ZERO,
        ge=0,
        description=(
            "Prejuízo fiscal rural acumulado de anos anteriores em R$ "
            "(compensável integralmente apenas no Resultado Real PF)."
        ),
    )
    regime_produto_reforma: RegimeTributarioProduto = Field(
        default="redutor_60",
        description=(
            "Tratamento predominante da produção na Reforma Tributária (2027): "
            "'redutor_60', 'cesta_basica_zero' ou 'aliquota_padrao'."
        ),
    )
    aliquota_media_insumos_pct: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        le=100,
        description=(
            "Alíquota média efetiva de IBS/CBS sobre insumos creditáveis (0 a 100%). "
            "Quando None, repassa None ao motor da Reforma Rural (padrão TOML)."
        ),
    )
    aliquota_zero_pis_cofins: StrictBool = Field(
        default=False,
        description=(
            "Em 2026-12, indica receita sujeita a alíquota zero de PIS/COFINS "
            "(exportação, cesta básica ou benefícios legais específicos)."
        ),
    )
    distribuir_lucros_mensalmente: StrictBool = Field(
        default=True,
        description=(
            "Quando True, distribui o lucro líquido após tributos da PJ igualmente entre "
            "os sócios ao longo de 12 meses para avaliar IRRF de 10% (Lei nº 15.270/2025)."
        ),
    )
    rat_folha_pct: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        le=3,
        description="Alíquota RAT/GILRAT sobre folha de empregados (0 a 3%; None = padrão TOML).",
    )
    fap: StrictDecimalInput | None = Field(
        default=None,
        ge=Decimal("0.5"),
        le=Decimal("2.0"),
        description="Fator Acidentário de Prevenção FAP (0,5 a 2,0; None = padrão TOML).",
    )
    percentual_receita_jan_fev_pct: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        le=100,
        description="Percentual opcional da receita realizado em jan-fev (None = 2/12 linear).",
    )
    versao_normativa: VersaoNormativaIrpf = Field(
        default="2027-01",
        description="Versão normativa TOML ('2026-12' ou '2027-01').",
    )


class DividendosResumo(StrictOutputModel):
    """Retenção de IRRF sobre dividendos mensais e alerta de IRPFM (Lei nº 15.270/2025)."""

    distribuicao_mensal_ativa: bool
    lucro_distribuivel_anual_brl: Decimal = Field(ge=0)
    dividendo_anual_por_socio_brl: Decimal = Field(ge=0)
    dividendo_mensal_por_socio_brl: Decimal = Field(ge=0)
    limite_isencao_mensal_brl: Decimal = Field(gt=0)
    irrf_incide: bool
    irrf_mensal_por_socio_brl: Decimal = Field(ge=0)
    irrf_anual_total_brl: Decimal = Field(ge=0)
    renda_anual_estimada_por_socio_brl: Decimal = Field(ge=0)
    alerta_irpfm_anual: bool


class ProLaboreInssResumo(StrictOutputModel):
    """Resumo de pró-labore e INSS sem dupla contagem com a folha de empregados."""

    num_socios: int = Field(ge=1)
    pro_labore_mensal_por_socio_brl: Decimal = Field(ge=0)
    pro_labore_anual_total_brl: Decimal = Field(ge=0)
    teto_rgps_mensal_brl: Decimal = Field(gt=0)
    base_inss_mensal_por_socio_brl: Decimal = Field(ge=0)
    inss_individual_mensal_por_socio_brl: Decimal = Field(ge=0)
    inss_individual_anual_total_brl: Decimal = Field(ge=0)
    inss_patronal_aplicavel: bool
    inss_patronal_pro_labore_anual_brl: Decimal = Field(ge=0)
    regra_sem_dupla_contagem: str = Field(min_length=1)


class CenarioPfResumo(StrictOutputModel):
    """Resultado consolidado do cenário Produtor Rural Pessoa Física (melhor regime)."""

    regime: Literal["pf"] = "pf"
    nome: str = "PF Rural (melhor regime)"
    opcao_irpf: OpcaoIrpfRural
    irpf_real_marginal_brl: Decimal = Field(ge=0)
    irpf_arbitrado_marginal_brl: Decimal = Field(ge=0)
    irpf_rural_melhor_brl: Decimal = Field(ge=0)
    lcdpr_obrigatorio: bool
    opcao_funrural: OpcaoFunrural
    funrural_comercializacao_brl: Decimal = Field(ge=0)
    funrural_folha_brl: Decimal = Field(ge=0)
    funrural_melhor_brl: Decimal = Field(ge=0)
    ibs_cbs_pf_brl: Decimal = Field(ge=0)
    ibs_cbs_credito_acumulado_brl: Decimal = Field(ge=0)
    enquadramento_reforma_pf: str = Field(min_length=1)
    carga_total_brl: Decimal = Field(ge=0)
    aliquota_efetiva_pct: Decimal = Field(ge=0)
    lucro_liquido_estimado_brl: Decimal


class CenarioPjResumo(StrictOutputModel):
    """Resultado consolidado de um regime PJ Rural (Lucro Presumido ou Lucro Real)."""

    regime: Literal["pj_lucro_presumido", "pj_lucro_real"]
    nome: str = Field(min_length=1)
    receita_faixa_base_lc224_brl: Decimal = Field(ge=0)
    receita_excedente_lc224_brl: Decimal = Field(ge=0)
    base_irpj_brl: Decimal = Field(ge=0)
    base_csll_brl: Decimal = Field(ge=0)
    irpj_basico_brl: Decimal = Field(ge=0)
    irpj_adicional_brl: Decimal = Field(ge=0)
    irpj_total_brl: Decimal = Field(ge=0)
    csll_brl: Decimal = Field(ge=0)
    opcao_funrural: OpcaoFunrural
    funrural_comercializacao_brl: Decimal = Field(ge=0)
    funrural_folha_brl: Decimal = Field(ge=0)
    funrural_melhor_brl: Decimal = Field(ge=0)
    inss_patronal_pro_labore_brl: Decimal = Field(ge=0)
    consumo_brl: Decimal = Field(ge=0)
    consumo_credito_acumulado_brl: Decimal = Field(ge=0)
    consumo_descricao: str = Field(min_length=1)
    tributos_pj_brl: Decimal = Field(ge=0)
    inss_socios_individual_brl: Decimal = Field(ge=0)
    dividendos: DividendosResumo
    carga_total_brl: Decimal = Field(ge=0)
    aliquota_efetiva_pct: Decimal = Field(ge=0)
    lucro_liquido_estimado_brl: Decimal


class ComparativoRankingItem(StrictOutputModel):
    """Linha do ranking lado a lado entre PF, PJ Lucro Presumido e PJ Lucro Real."""

    posicao: int = Field(ge=1, le=3)
    regime: RegimeComparadoRural
    nome: str = Field(min_length=1)
    carga_total_brl: Decimal = Field(ge=0)
    aliquota_efetiva_pct: Decimal = Field(ge=0)
    lucro_liquido_estimado_brl: Decimal
    diferenca_vs_vencedor_brl: Decimal = Field(ge=0)


class PontoEquilibrioLpLr(StrictOutputModel):
    """Ponto de equilíbrio operacional aproximado entre Lucro Presumido e Lucro Real."""

    margem_operacional_atual_pct: Decimal
    presuncao_irpj_ponderada_pct: Decimal = Field(ge=0, le=100)
    presuncao_csll_ponderada_pct: Decimal = Field(ge=0, le=100)
    margem_equilibrio_aproximada_pct: Decimal | None = None
    lucro_tributavel_equilibrio_brl: Decimal | None = Field(default=None, ge=0)
    nota: str = Field(min_length=1)


class PfVsPjRuralResult(StrictOutputModel):
    """Saída determinística e imutável do comparador PF vs. PJ Rural (2026/2027)."""

    versao_parametros: str = Field(min_length=1)
    provisional: bool
    em_reforma_tributaria: bool
    perda_isencao_pf_3_6m: bool
    limite_nao_contribuinte_pf_brl: Decimal = Field(gt=0)
    limite_lc224_brl: Decimal = Field(gt=0)
    receita_bruta_anual_brl: Decimal = Field(ge=0)
    despesas_dedutiveis_anual_brl: Decimal = Field(ge=0)
    folha_salarial_anual_brl: Decimal = Field(ge=0)
    insumos_creditaveis_anual_brl: Decimal = Field(ge=0)
    pro_labore_inss: ProLaboreInssResumo
    cenario_pf: CenarioPfResumo
    cenario_pj_lucro_presumido: CenarioPjResumo
    cenario_pj_lucro_real: CenarioPjResumo
    ranking: list[ComparativoRankingItem] = Field(min_length=3, max_length=3)
    regime_mais_economico: RegimeComparadoRural
    economia_vs_segundo_brl: Decimal = Field(ge=0)
    economia_vs_pf_brl: Decimal = Field(ge=0)
    ponto_equilibrio_lp_lr: PontoEquilibrioLpLr
    custos_omitidos: list[str]
    nota_normativa: str = Field(min_length=1)
    alertas: list[str]
    citacoes: list[LegalCitation]
    aviso_legal: str = Field(min_length=1)


__all__ = [
    "AVISO_LEGAL_PF_VS_PJ_RURAL",
    "CenarioPfResumo",
    "CenarioPjResumo",
    "ComparativoRankingItem",
    "DividendosResumo",
    "PfVsPjRuralInput",
    "PfVsPjRuralResult",
    "PontoEquilibrioLpLr",
    "ProLaboreInssResumo",
    "RegimeComparadoRural",
]
