"""Modelos Pydantic v2 estritos (Zero-PII) para Contratos Agrários (Estatuto da Terra)."""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import Field, StrictBool, field_validator, model_validator

from campo_br.core.citations import LegalCitation
from campo_br.core.money import ZERO
from campo_br.models._base import StrictInputModel, StrictOutputModel
from campo_br.models.irpf_lcdpr import EstimativaIrpfAnual, IrpfLcdprResult, VersaoNormativaIrpf
from campo_br.models.terra_itr import StrictDecimalInput

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

TipoContratoAgrario = Literal["arrendamento", "parceria"]
ModalidadeParceria = Literal[
    "terra_nua",
    "terra_preparada",
    "terra_preparada_moradia",
    "conjunto_benfeitorias",
    "maquinas_insumos_cria",
    "pecuaria_ultra_extensiva",
]
AtividadeContratoAgrario = Literal[
    "lavoura_temporaria",
    "pecuaria_pequeno_medio_porte",
    "parceria",
    "lavoura_permanente",
    "pecuaria_grande_porte",
    "exploracao_florestal",
]
NivelRiscoFalsaParceria = Literal["baixo", "medio", "alto"]
RegimeMaisEconomicoContrato = Literal["parceria_legitima", "arrendamento", "empate"]

AVISO_LEGAL_CONTRATOS_AGRARIOS = (
    "Resultado informativo e educacional baseado exclusivamente na legislação federal vigente "
    "(Estatuto da Terra — Lei nº 4.504/1964, Decreto nº 59.566/1966, Lei nº 8.023/1990, "
    "IN SRF nº 83/2001 e Lei nº 5.889/1973) e nos parâmetros anônimos informados. "
    "Não substitui orientação de advogado agrarista, contador rural, engenheiro agrônomo "
    "ou assistência técnica e extensão rural (EMATER/ATER). Nunca informe nomes das partes, "
    "CPF, CNPJ, matrícula, número de CAR/CCIR ou minutas contratuais."
)


def _parse_strict_iso_date(value: object) -> date:
    if isinstance(value, datetime):
        raise ValueError("Informe apenas data no formato YYYY-MM-DD (sem horário).")
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        cleaned = value.strip()
        if not _ISO_DATE_RE.fullmatch(cleaned):
            raise ValueError("Data inválida; use o formato YYYY-MM-DD.")
        try:
            return date.fromisoformat(cleaned)
        except ValueError as exc:
            raise ValueError("Data calendárica inexistente.") from exc
    raise ValueError("Data inválida; use o formato YYYY-MM-DD.")


class ContratoAgrarioInput(StrictInputModel):
    """Entrada anônima (Zero-PII) para análise de arrendamento vs. parceria rural.

    É proibido informar nomes das partes, CPF, CNPJ, matrícula do imóvel, código CAR,
    número de CCIR/NIRF/CIB/CAF ou fazer upload de minuta contratual.
    """

    tipo_contrato: TipoContratoAgrario = Field(
        default="parceria",
        description="Modalidade principal avaliada: 'arrendamento' ou 'parceria'.",
    )
    modalidade_parceria: ModalidadeParceria = Field(
        default="terra_nua",
        description=(
            "Enquadramento do art. 96, VI do Estatuto da Terra para teto de cota-parte do "
            "proprietário na parceria rural."
        ),
    )
    cota_parte_proprietario_pct: StrictDecimalInput = Field(
        default=Decimal("20.00"),
        gt=0,
        le=100,
        description=(
            "Percentual de cota-parte pactuado para o proprietário na parceria (> 0 e <= 100)."
        ),
    )
    atividade_contrato: AtividadeContratoAgrario = Field(
        default="lavoura_temporaria",
        description=(
            "Atividade rural para apuração do prazo mínimo legal (3, 5 ou 7 anos): "
            "'lavoura_temporaria', 'pecuaria_pequeno_medio_porte', 'parceria', "
            "'lavoura_permanente', 'pecuaria_grande_porte' ou 'exploracao_florestal'."
        ),
    )
    data_inicio: date = Field(
        description="Data de início de vigência do contrato (YYYY-MM-DD).",
    )
    data_fim_prevista: date | None = Field(
        default=None,
        description=(
            "Data prevista de término do contrato (YYYY-MM-DD). Quando omitida, usa a "
            "data mínima legal de término como referência."
        ),
    )
    valor_imovel_cadastral_brl: StrictDecimalInput | None = Field(
        default=None,
        gt=0,
        description=(
            "Valor cadastral estimado do imóvel rural em R$ (opcional, para validar o teto "
            "de 15% ou 30% do preço anual do arrendamento)."
        ),
    )
    arrendamento_parcial_intensivo: StrictBool = Field(
        default=False,
        description=(
            "Quando True, aplica teto de 30% sobre o valor cadastral para arrendamento parcial "
            "de exploração intensiva/alta rentabilidade (art. 95, XII e Dec. 59.566/1966, art. 17)."
        ),
    )
    valor_arrendamento_anual_brl: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        description=(
            "Valor anual do arrendamento em R$ (opcional). Se omitido, utiliza "
            "receita_anual_proprietario_brl para comparação lado a lado."
        ),
    )
    receita_anual_proprietario_brl: StrictDecimalInput = Field(
        default=ZERO,
        ge=0,
        description="Receita bruta anual estimada cabível ao proprietário em R$.",
    )
    despesas_proprietario_brl: StrictDecimalInput = Field(
        default=ZERO,
        ge=0,
        description=(
            "Despesas anuais de custeio/investimento proporcionais cabíveis ao proprietário "
            "em R$ (dedutíveis apenas em parceria legítima)."
        ),
    )
    prejuizo_acumulado_anterior_brl: StrictDecimalInput = Field(
        default=ZERO,
        ge=0,
        description=(
            "Prejuízo fiscal acumulado da atividade rural de anos anteriores em R$ "
            "(compensável apenas no Resultado Real de parceria legítima)."
        ),
    )
    outras_rendas_tributaveis_anuais_brl: StrictDecimalInput = Field(
        default=ZERO,
        ge=0,
        description=(
            "Outras rendas tributáveis anuais já líquidas de deduções legais em R$, "
            "para estimar a faixa marginal real do IRPF."
        ),
    )
    pagamento_fixo_sem_risco: StrictBool = Field(
        default=False,
        description=(
            "Sinaliza estipulação de pagamento fixo (dinheiro ou quantidade fixa de sacas/arrobas) "
            "independente do resultado da produção."
        ),
    )
    partilha_prejuizo_caso_fortuito: StrictBool = Field(
        default=True,
        description=(
            "Indica se o proprietário efetivamente compartilha perdas e prejuízos por seca, "
            "geada, praga ou força maior."
        ),
    )
    subordinacao_trabalhista: StrictBool = Field(
        default=False,
        description=(
            "Sinaliza ordens diretas, controle de horário e pessoalidade (risco de vínculo "
            "empregatício rural — Lei nº 5.889/1973)."
        ),
    )
    incluir_ics: StrictBool = Field(
        default=True,
        description=(
            "Gera conteúdo iCalendar (.ics RFC 5545) da notificação de retomada/preferência."
        ),
    )
    versao_normativa: VersaoNormativaIrpf = Field(
        default="2027-01",
        description="Versão normativa TOML utilizada ('2026-12' ou '2027-01').",
    )

    @field_validator("data_inicio", mode="before")
    @classmethod
    def _check_data_inicio(cls, value: object) -> date:
        return _parse_strict_iso_date(value)

    @field_validator("data_fim_prevista", mode="before")
    @classmethod
    def _check_data_fim_prevista(cls, value: object) -> date | None:
        if value is None or value == "":
            return None
        return _parse_strict_iso_date(value)

    @model_validator(mode="after")
    def _check_dates_order(self) -> ContratoAgrarioInput:
        if self.data_fim_prevista is not None and self.data_fim_prevista <= self.data_inicio:
            raise ValueError("data_fim_prevista deve ser posterior a data_inicio.")
        return self


class TetoParceriaAvaliacao(StrictOutputModel):
    """Resultado da validação do teto legal da cota-parte do proprietário na parceria."""

    modalidade: ModalidadeParceria
    alinea_legal: str = Field(min_length=1)
    descricao_modalidade: str = Field(min_length=1)
    teto_legal_pct: Decimal = Field(gt=0, le=100)
    cota_informada_pct: Decimal = Field(gt=0, le=100)
    excede_teto: bool
    excesso_pp: Decimal = Field(ge=0)
    base_legal: str = Field(min_length=1)


class TetoArrendamentoAvaliacao(StrictOutputModel):
    """Resultado da validação opcional do teto legal anual do preço do arrendamento."""

    valor_imovel_cadastral_brl: Decimal | None = Field(default=None, gt=0)
    arrendamento_parcial_intensivo: bool
    percentual_teto_pct: Decimal = Field(gt=0, le=100)
    teto_anual_brl: Decimal | None = Field(default=None, ge=0)
    valor_arrendamento_anual_brl: Decimal = Field(ge=0)
    excede_teto: bool | None = None
    excesso_brl: Decimal | None = Field(default=None, ge=0)
    nota_pagamento_em_dinheiro: str = Field(min_length=1)
    base_legal: str = Field(min_length=1)


class PrazoContratoAvaliacao(StrictOutputModel):
    """Validação do prazo mínimo legal e janela de notificação de 6 meses."""

    atividade_contrato: AtividadeContratoAgrario
    prazo_minimo_anos: int = Field(gt=0)
    data_inicio: date
    data_fim_minima_legal: date
    data_fim_prevista: date | None = None
    data_fim_referencia: date
    cumpre_prazo_minimo: bool | None = None
    antecedencia_notificacao_meses: int = Field(gt=0)
    lembrete_antecipado_dias: int = Field(gt=0)
    data_limite_notificacao: date
    data_lembrete_antecipado: date
    base_legal: str = Field(min_length=1)


class RiscoFalsaParceriaAvaliacao(StrictOutputModel):
    """Diagnóstico de risco de descaracterização da parceria rural."""

    nivel_risco: NivelRiscoFalsaParceria
    pontuacao_fatores: int = Field(ge=0)
    motivos: list[str]
    alerta_rfb_trabalhista: str = Field(min_length=1)


class ComparativoIrpfContrato(StrictOutputModel):
    """Comparativo lado a lado do IRPF anual do proprietário (Arrendamento vs. Parceria)."""

    valor_arrendamento_anual_brl: Decimal = Field(ge=0)
    arrendamento_irpf_combinado: EstimativaIrpfAnual
    arrendamento_irpf_isolado_brl: Decimal = Field(ge=0)
    arrendamento_aliquota_efetiva_isolada_pct: Decimal = Field(ge=0, le=100)
    parceria_legitima: IrpfLcdprResult
    parceria_melhor_imposto_combinado_brl: Decimal = Field(ge=0)
    parceria_melhor_imposto_isolado_brl: Decimal = Field(ge=0)
    parceria_aliquota_efetiva_isolada_pct: Decimal = Field(ge=0, le=100)
    economia_parceria_legitima_brl: Decimal
    regime_mais_economico: RegimeMaisEconomicoContrato
    aviso_condicional_parceria: str = Field(min_length=1)


class ContratoAgrarioResult(StrictOutputModel):
    """Saída determinística e imutável da análise de contratos agrários."""

    versao_parametros: str = Field(min_length=1)
    provisional: bool
    tipo_contrato: TipoContratoAgrario
    teto_parceria: TetoParceriaAvaliacao
    teto_arrendamento: TetoArrendamentoAvaliacao
    prazo: PrazoContratoAvaliacao
    risco_falsa_parceria: RiscoFalsaParceriaAvaliacao
    comparativo_irpf: ComparativoIrpfContrato
    ics_filename: str | None = None
    ics_content: str | None = None
    alertas: list[str]
    citacoes: list[LegalCitation]
    aviso_legal: str = Field(min_length=1)


__all__ = [
    "AVISO_LEGAL_CONTRATOS_AGRARIOS",
    "AtividadeContratoAgrario",
    "ComparativoIrpfContrato",
    "ContratoAgrarioInput",
    "ContratoAgrarioResult",
    "ModalidadeParceria",
    "NivelRiscoFalsaParceria",
    "PrazoContratoAvaliacao",
    "RegimeMaisEconomicoContrato",
    "RiscoFalsaParceriaAvaliacao",
    "TetoArrendamentoAvaliacao",
    "TetoParceriaAvaliacao",
    "TipoContratoAgrario",
]
