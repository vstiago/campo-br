"""Modelos Pydantic v2 estritos (Zero-PII) para Renegociação de Crédito Rural (WBS 9.3)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import Field, StrictBool, StrictInt, model_validator

from campo_br.core.citations import LegalCitation
from campo_br.models._base import StrictInputModel, StrictOutputModel, UfBrasil
from campo_br.models.credito_safra import JurosCarencia, SimulacaoFinanciamento, SistemaAmortizacao
from campo_br.models.terra_itr import CodeMuniInput, StrictDecimalInput

_MAX_VALOR_BRL = Decimal("1000000000000.00")  # R$ 1 trilhão

AVISO_LEGAL_RENEGOCIACAO_CREDITO = (
    "Resultado informativo e educacional com base no MCR 2-6-4 (Lei nº 4.829/1965), "
    "Súmula 298 do STJ, Resolução CMN nº 5.315/2026, Lei nº 15.577/2026 e Resolução CMN "
    "nº 5.360/2026. Esta simulação NÃO constitui parecer jurídico, NÃO garante deferimento "
    "automático pelo banco ou cooperativa e não substitui engenheiro agrônomo, contador rural, "
    "advogado especializado, EMATER/ATER ou análise técnica da instituição financeira."
)

StatusEnquadramentoMcr = Literal[
    "elegivel_com_requisitos",
    "elegivel_com_ressalvas",
    "nao_enquadrado",
]


class RenegociacaoCreditoInput(StrictInputModel):
    """Entrada anônima (Zero-PII) para avaliação de alongamento MCR 2-6-4 / Súmula 298 STJ.

    Nunca aceita CPF, CNPJ, nome, agência, conta bancária, número de cédula rural (CCR/CPR),
    código CAR, CCIR, NIRF/CIB, CAF/DAP, matrícula ou coordenadas exatas privadas.
    """

    code_muni: CodeMuniInput = Field(description="Código IBGE municipal de 7 dígitos.")
    saldo_devedor_brl: StrictDecimalInput = Field(
        gt=0,
        le=_MAX_VALOR_BRL,
        description="Saldo devedor total estimado da operação em R$ (> 0).",
    )
    valor_parcela_vencendo_brl: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        le=_MAX_VALOR_BRL,
        description=(
            "Valor opcional da parcela próxima do vencimento em R$ para base da multa de atraso. "
            "Quando omitido, adota o próprio saldo devedor como referência ilustrativa."
        ),
    )
    taxa_contratual_anual_pct: StrictDecimalInput = Field(
        ge=0,
        le=100,
        description="Taxa efetiva anual contratada na operação rural (% a.a., 0 a 100).",
    )
    prazo_anos: StrictInt = Field(
        default=5,
        ge=1,
        le=30,
        description="Novo prazo total alongado em anos, incluindo carência (1 a 30).",
    )
    carencia_anos: StrictInt = Field(
        default=1,
        ge=0,
        le=10,
        description="Período de carência em anos antes da primeira amortização (0 a 10).",
    )
    sistema_amortizacao: SistemaAmortizacao = Field(
        default="sac",
        description="Sistema de amortização do novo cronograma: 'sac' ou 'price'.",
    )
    juros_na_carencia: JurosCarencia = Field(
        default="pagar",
        description=(
            "Tratamento dos juros na carência: 'pagar' (mensalmente) ou 'capitalizar' "
            "(incorporados ao saldo devedor)."
        ),
    )

    # 3 hipóteses legais do MCR 2-6-4 (basta pelo menos 1 verdadeira)
    dificuldade_comercializacao: StrictBool = Field(
        default=False,
        description="Hipótese legal: dificuldade temporária de comercialização dos produtos.",
    )
    frustracao_safra: StrictBool = Field(
        default=False,
        description="Hipótese legal: frustração de safra por fatores adversos.",
    )
    ocorrencia_prejudicial: StrictBool = Field(
        default=False,
        description="Hipótese legal: ocorrência prejudicial ao desenvolvimento da exploração.",
    )

    # Requisitos complementares
    capacidade_pagamento_futura: StrictBool = Field(
        default=False,
        description=(
            "Indica se há comprovação técnica de capacidade de pagamento futura mediante "
            "fluxo de caixa projetado."
        ),
    )
    data_vencimento_parcela: date | None = Field(
        default=None,
        description="Data de vencimento da parcela (ISO YYYY-MM-DD, opcional).",
    )
    data_protocolo_previsto: date | None = Field(
        default=None,
        description="Data prevista do protocolo administrativo formal (ISO YYYY-MM-DD, opcional).",
    )
    protocolo_antes_vencimento: StrictBool | None = Field(
        default=None,
        description=(
            "Indica se o pedido formal com protocolo será apresentado antes do vencimento. "
            "Quando ambas as datas são informadas, o sistema deriva este status automaticamente."
        ),
    )

    # Parâmetros ilustrativos de inadimplência (opcionais; fallback no TOML)
    taxa_inadimplencia_anual_pct: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        le=200,
        description=(
            "Taxa anual ilustrativa de juros de inadimplência/mora (% a.a.). "
            "Quando omitida, usa o parâmetro informativo padrão do TOML."
        ),
    )
    multa_atraso_pct: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        le=50,
        description=(
            "Percentual ilustrativo de multa de atraso sobre a parcela vencida (%). "
            "Quando omitido, usa o parâmetro informativo padrão do TOML."
        ),
    )

    # Vínculo ZARC/PROAGRO (Res. CMN 5.315/2026)
    vinculado_zarc_proagro: StrictBool = Field(
        default=False,
        description=(
            "Indica se a operação de custeio está vinculada a enquadramento ZARC ou PROAGRO "
            "(Res. CMN nº 5.315/2026)."
        ),
    )

    @model_validator(mode="after")
    def _validate_consistency(self) -> RenegociacaoCreditoInput:
        if self.carencia_anos >= self.prazo_anos:
            raise ValueError(
                f"carencia_anos ({self.carencia_anos}) deve ser estritamente menor que "
                f"prazo_anos ({self.prazo_anos})."
            )
        if (
            self.valor_parcela_vencendo_brl is not None
            and self.valor_parcela_vencendo_brl > self.saldo_devedor_brl
        ):
            raise ValueError(
                f"valor_parcela_vencendo_brl ({self.valor_parcela_vencendo_brl}) não pode "
                f"exceder saldo_devedor_brl ({self.saldo_devedor_brl})."
            )
        return self


class ContextoClimaticoS2id(StrictOutputModel):
    """Contexto histórico municipal S2iD/DOU e AdaptaBrasil extraído offline."""

    s2id_seca_count: int = Field(ge=0)
    s2id_excesso_hidrico_count: int = Field(ge=0)
    s2id_seca_ultimo_ano: int | None = None
    adapta_drought_present: Decimal | None = Field(default=None, ge=0, le=1)
    adapta_drought_class: str | None = None
    possui_historico_adverso: bool
    resumo_contexto: str = Field(min_length=1)


class ComparativoInadimplencia(StrictOutputModel):
    """Comparativo educativo entre juros contratuais no alongamento e inadimplência."""

    taxa_contratual_anual_pct: Decimal = Field(ge=0)
    taxa_inadimplencia_anual_pct: Decimal = Field(ge=0)
    multa_atraso_pct: Decimal = Field(ge=0)
    taxa_inadimplencia_customizada: bool
    multa_atraso_customizada: bool
    base_calculo_multa_brl: Decimal = Field(ge=0)
    juros_contratuais_12m_brl: Decimal = Field(ge=0)
    juros_mora_inadimplencia_12m_brl: Decimal = Field(ge=0)
    multa_atraso_brl: Decimal = Field(ge=0)
    encargos_inadimplencia_12m_total_brl: Decimal = Field(ge=0)
    economia_estimada_12m_brl: Decimal
    juros_totais_alongamento_brl: Decimal = Field(ge=0)
    nota_cenario_ilustrativo: str = Field(min_length=1)


class NotaLinhaExtraordinaria2026(StrictOutputModel):
    """Nota contextual separada sobre a linha extraordinária de composição de dívidas 2026/2027."""

    lei: str = Field(min_length=1)
    resolucao: str = Field(min_length=1)
    prazo_contratacao: date
    distinta_mcr_2_6_4: bool = True
    resumo: str = Field(min_length=1)


class RenegociacaoCreditoResult(StrictOutputModel):
    """Saída determinística, imutável e 100% livre de float de renegociacao-credito."""

    versao_parametros: str = Field(min_length=1)
    provisional: bool
    code_muni: int = Field(ge=1000000, le=9999999)
    municipio_nome: str = Field(min_length=1)
    municipio_uf: UfBrasil
    status_enquadramento: StatusEnquadramentoMcr
    enquadrado_mcr_2_6_4: bool
    hipoteses_atendidas: list[str]
    hipoteses_atendidas_count: int = Field(ge=0, le=3)
    capacidade_pagamento_futura: bool
    protocolo_antes_vencimento: bool | None = None
    protocolo_derivado_de_datas: bool
    dias_ate_vencimento: int | None = None
    direito_subjetivo_sumula_298: bool
    resumo_sumula_298: str = Field(min_length=1)
    contexto_climatico: ContextoClimaticoS2id
    simulacao_alongada: SimulacaoFinanciamento
    comparativo_inadimplencia: ComparativoInadimplencia
    nota_extraordinaria_2026: NotaLinhaExtraordinaria2026
    checklist_documental: list[str]
    alertas: list[str]
    citacoes: list[LegalCitation]
    aviso_legal: str = Field(min_length=1)


__all__ = [
    "AVISO_LEGAL_RENEGOCIACAO_CREDITO",
    "ComparativoInadimplencia",
    "ContextoClimaticoS2id",
    "NotaLinhaExtraordinaria2026",
    "RenegociacaoCreditoInput",
    "RenegociacaoCreditoResult",
    "StatusEnquadramentoMcr",
]
