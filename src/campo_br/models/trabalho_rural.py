"""Modelos Pydantic v2 estritos (Zero-PII) para Trabalho Rural (Lei nº 5.889/1973)."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import Field, StrictBool, StrictInt

from campo_br.core.citations import LegalCitation
from campo_br.core.money import ZERO
from campo_br.models._base import StrictInputModel, StrictOutputModel
from campo_br.models.terra_itr import StrictDecimalInput

TipoAtividadeRural = Literal["lavoura", "pecuaria"]
VersaoNormativaTrabalhoRural = Literal["2026-12", "2027-01"]


class TrabalhoRuralInput(StrictInputModel):
    """Entrada anônima (Zero-PII) para adicional noturno rural, descontos e safra."""

    tipo_atividade: TipoAtividadeRural = Field(
        description=(
            "Ramo de atividade para definição da janela noturna: 'lavoura' (21h00 às 05h00) "
            "ou 'pecuaria' (20h00 às 04h00)."
        ),
    )
    salario_base_mensal: StrictDecimalInput = Field(
        gt=0,
        description="Salário-base mensal contratual em R$ (> 0).",
    )
    horas_noturnas_mes: StrictDecimalInput = Field(
        default=ZERO,
        ge=0,
        le=400,
        description="Quantidade de horas cheias (60 min) trabalhadas em período noturno no mês.",
    )
    divisor_horas_mes: StrictInt = Field(
        default=220,
        ge=100,
        le=300,
        description="Divisor mensal de horas da jornada (padrão legal 44h/sem = 220).",
    )
    contrato_safra: StrictBool = Field(
        default=False,
        description="Indica se deve estimar verbas de contrato por safra (Lei nº 5.889/1973).",
    )
    meses_safra: StrictInt = Field(
        default=0,
        ge=0,
        le=24,
        description="Duração estimada do contrato de safra em meses (0 a 24).",
    )
    desconto_moradia_pct: StrictDecimalInput = Field(
        default=ZERO,
        ge=0,
        le=100,
        description="Percentual de desconto de moradia informado sobre o salário mínimo (0 a 100).",
    )
    desconto_alimentacao_pct: StrictDecimalInput = Field(
        default=ZERO,
        ge=0,
        le=100,
        description=(
            "Percentual de desconto de alimentação informado sobre o salário mínimo (0 a 100)."
        ),
    )
    versao_normativa: VersaoNormativaTrabalhoRural = Field(
        default="2027-01",
        description="Versão normativa TOML utilizada ('2026-12' ou '2027-01').",
    )


class EstimativaSafraResult(StrictOutputModel):
    """Estimativa determinística de verbas proporcionais e FGTS no contrato de safra."""

    meses_safra: int = Field(gt=0, le=24)
    remuneracao_base_mensal_brl: Decimal = Field(gt=0)
    fgts_pct: Decimal = Field(ge=0, le=100)
    fgts_mensal_brl: Decimal = Field(ge=0)
    fgts_total_safra_brl: Decimal = Field(ge=0)
    decimo_terceiro_prop_brl: Decimal = Field(ge=0)
    ferias_mais_terco_prop_brl: Decimal = Field(ge=0)
    total_estimado_rescisao_normal_brl: Decimal = Field(ge=0)
    nota_multa_fgts: str = Field(min_length=1)
    nota_avos: str = Field(min_length=1)


class TrabalhoRuralResult(StrictOutputModel):
    """Saída determinística e imutável do motor Trabalho Rural (Lei nº 5.889/1973)."""

    versao_parametros: str = Field(min_length=1)
    provisional: bool
    salario_minimo_referencia_brl: Decimal = Field(gt=0)
    salario_minimo_provisional: bool
    tipo_atividade: TipoAtividadeRural
    janela_noturna_label: str = Field(min_length=1)
    hora_noturna_minutos: int = Field(gt=0, le=60)
    adicional_noturno_pct: Decimal = Field(ge=0, le=100)
    divisor_horas_mes: int = Field(ge=100, le=300)
    horas_noturnas_mes: Decimal = Field(ge=0)
    valor_hora_normal: Decimal = Field(ge=0)
    valor_adicional_por_hora: Decimal = Field(ge=0)
    total_adicional_noturno_mes: Decimal = Field(ge=0)
    valor_hora_noturna_total: Decimal = Field(ge=0)
    remuneracao_mensal_estimada: Decimal = Field(gt=0)
    desconto_moradia_pct: Decimal = Field(ge=0, le=100)
    desconto_moradia_valor: Decimal = Field(ge=0)
    desconto_moradia_limite_pct: Decimal = Field(ge=0, le=100)
    teto_moradia_valor: Decimal = Field(ge=0)
    desconto_moradia_excede_limite: bool
    desconto_alimentacao_pct: Decimal = Field(ge=0, le=100)
    desconto_alimentacao_valor: Decimal = Field(ge=0)
    desconto_alimentacao_limite_pct: Decimal = Field(ge=0, le=100)
    teto_alimentacao_valor: Decimal = Field(ge=0)
    desconto_alimentacao_excede_limite: bool
    comparativo_urbano_nota: str = Field(min_length=1)
    estimativa_safra: EstimativaSafraResult | None = None
    alertas: list[str]
    citacoes: list[LegalCitation]
    aviso_legal: str = Field(min_length=1)


__all__ = [
    "EstimativaSafraResult",
    "TipoAtividadeRural",
    "TrabalhoRuralInput",
    "TrabalhoRuralResult",
    "VersaoNormativaTrabalhoRural",
]
