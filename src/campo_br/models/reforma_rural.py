"""Modelos Pydantic v2 estritos (Zero-PII) para a Reforma Tributária no Campo (LC 214/2025)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import Field

from campo_br.core.citations import ActionStep, LegalCitation, StatutoryDeadline
from campo_br.core.money import CEM, ZERO
from campo_br.models._base import StrictInputModel, StrictOutputModel
from campo_br.models.terra_itr import StrictDecimalInput

TipoPessoaRural = Literal["pf", "pj"]
EnquadramentoReforma = Literal[
    "nao_contribuinte",
    "contribuinte_obrigatorio",
    "contribuinte_optante_voluntario",
]
RegimeTributarioProduto = Literal[
    "redutor_60",
    "cesta_basica_zero",
    "aliquota_padrao",
]
RecomendacaoRegime = Literal[
    "manter_nao_contribuinte",
    "avaliar_opcao_voluntaria",
    "neutro",
    "obrigatorio_regime_regular",
]


class ReformaRuralInput(StrictInputModel):
    """Entrada anônima (Zero-PII) para enquadramento e simulação IBS/CBS no campo."""

    tipo_pessoa: TipoPessoaRural = Field(
        default="pf",
        description="Natureza jurídica do produtor rural: 'pf' (pessoa física) ou 'pj'.",
    )
    receita_bruta_anual_brl: StrictDecimalInput = Field(
        ge=0,
        description=(
            "Receita bruta anual estimada ou realizada em R$ (>= 0) para verificação "
            "do corte de não contribuinte (LC nº 214/2025, art. 164)."
        ),
    )
    produtor_integrado: bool = Field(
        default=False,
        description=(
            "Indica se as operações ocorrem em regime de integração vertical "
            "(Lei nº 13.288/2016; LC nº 214/2025, art. 164, II)."
        ),
    )
    optar_regime_regular: bool = Field(
        default=False,
        description=(
            "Indica opção voluntária pelo regime regular do IBS/CBS mesmo quando "
            "elegível à condição de não contribuinte."
        ),
    )
    regime_produto: RegimeTributarioProduto = Field(
        default="redutor_60",
        description=(
            "Tratamento tributário predominante da produção no regime regular: "
            "'redutor_60' (agro/alimentos), 'cesta_basica_zero' (alíquota zero) "
            "ou 'aliquota_padrao'."
        ),
    )
    percentual_vendas_b2b_coop_pct: StrictDecimalInput = Field(
        default=CEM,
        ge=0,
        le=100,
        description=(
            "Percentual das vendas destinado a pessoas jurídicas/cooperativas "
            "contribuintes que aproveitam crédito de IBS/CBS (0 a 100%). "
            "O restante é considerado venda a consumidor final."
        ),
    )
    insumos_tributados_anual_brl: StrictDecimalInput = Field(
        default=ZERO,
        ge=0,
        description=(
            "Valor anual estimado de aquisições de insumos tributados elegíveis "
            "a crédito no regime regular, em R$ (>= 0)."
        ),
    )
    aliquota_media_insumos_pct: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        le=100,
        description=(
            "Alíquota média efetiva de IBS/CBS incidente sobre os insumos tributados "
            "(0 a 100%). Quando None, adota a alíquota combinada padrão vigente no TOML "
            "(CBS efetiva + IBS teste)."
        ),
    )
    custo_conformidade_anual_brl: StrictDecimalInput = Field(
        default=ZERO,
        ge=0,
        description=(
            "Custo anual adicional estimado de contabilidade, ERP e emissão fiscal "
            "ao ingressar no regime regular, em R$ (>= 0)."
        ),
    )
    credito_presumido_c_pct: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        le=100,
        description=(
            "Percentual C (%) do crédito presumido do comprador PJ (LC nº 214/2025, "
            "art. 168: CP = VO x C / (1 + C)). Quando None, usa o padrão configurado "
            "no TOML até ato conjunto MF/CGIBS."
        ),
    )
    valor_operacao_credito_presumido_brl: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        description=(
            "Valor opcional de uma operação individual (VO) em R$ para demonstrar "
            "o cálculo exato do crédito presumido do comprador PJ (art. 168)."
        ),
    )


class ReformaRuralResult(StrictOutputModel):
    """Saída determinística e imutável do módulo Reforma Tributária no Campo."""

    versao_parametros: str = Field(min_length=1)
    provisional: bool
    tipo_pessoa: TipoPessoaRural
    enquadramento: EnquadramentoReforma
    elegivel_nao_contribuinte: bool
    limite_nao_contribuinte_brl: Decimal = Field(gt=0)
    receita_bruta_anual_brl: Decimal = Field(ge=0)
    margem_ate_limite_brl: Decimal = Field(ge=0)
    excedente_limite_brl: Decimal = Field(ge=0)
    percentual_limite_utilizado_pct: Decimal = Field(ge=0)
    dispensa_cnpj_aplicavel: bool
    dispensa_cnpj_ate: date | None = None
    exige_cnpj_tecnico: bool
    inicio_cobranca_efetiva: date
    cbs_referencia_pct: Decimal = Field(ge=0)
    cbs_efetiva_pct: Decimal = Field(ge=0)
    ibs_teste_pct: Decimal = Field(ge=0)
    aliquota_combinada_padrao_pct: Decimal = Field(ge=0)
    regime_produto: RegimeTributarioProduto
    redutor_aplicado_pct: Decimal = Field(ge=0, le=100)
    aliquota_efetiva_saida_pct: Decimal = Field(ge=0, le=100)
    aliquota_media_insumos_pct: Decimal = Field(ge=0, le=100)
    receita_b2b_coop_brl: Decimal = Field(ge=0)
    receita_consumidor_final_brl: Decimal = Field(ge=0)
    credito_presumido_c_pct: Decimal = Field(ge=0, le=100)
    credito_presumido_c_provisorio: bool
    fator_credito_presumido_efetivo_pct: Decimal = Field(ge=0, le=100)
    valor_operacao_credito_presumido_brl: Decimal | None = Field(default=None, ge=0)
    credito_presumido_operacao_brl: Decimal | None = Field(default=None, ge=0)
    credito_presumido_b2b_anual_brl: Decimal = Field(ge=0)
    debito_saida_b2b_brl: Decimal = Field(ge=0)
    debito_saida_consumidor_final_brl: Decimal = Field(ge=0)
    debito_saida_total_brl: Decimal = Field(ge=0)
    credito_insumos_estimado_brl: Decimal = Field(ge=0)
    custo_conformidade_anual_brl: Decimal = Field(ge=0)
    saldo_ibs_cbs_regular_brl: Decimal
    imposto_liquido_a_recolher_regular_brl: Decimal = Field(ge=0)
    credito_acumulado_regular_brl: Decimal = Field(ge=0)
    impacto_liquido_opcao_brl: Decimal = Field(
        description=(
            "Variação líquida estimada de competitividade/cunha tributária na cadeia "
            "(regime regular vs. não contribuinte). Assume repasse integral por fora do "
            "IBS/CBS ao comprador B2B (que aproveita crédito cheio) e "
            "receita_bruta_anual_brl líquida de IBS/CBS; com preço bruto travado em "
            "contrato, o fluxo de caixa direto do produtor pode ser negativo."
        ),
    )
    recomendacao_regime: RecomendacaoRegime
    nota_transicao: str = Field(min_length=1)
    prazos: list[StatutoryDeadline]
    checklist_mensal: list[ActionStep]
    alertas: list[str]
    citacoes: list[LegalCitation]
    aviso_legal: str = Field(min_length=1)


__all__ = [
    "EnquadramentoReforma",
    "RecomendacaoRegime",
    "ReformaRuralInput",
    "ReformaRuralResult",
    "RegimeTributarioProduto",
    "TipoPessoaRural",
]
