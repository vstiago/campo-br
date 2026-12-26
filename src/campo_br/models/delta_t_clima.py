"""Modelos Pydantic v2 estritos (Zero-PII) para Janela Meteorológica Delta-T 72h."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import Field, StrictInt

from campo_br.core.citations import LegalCitation
from campo_br.models._base import StrictInputModel, StrictOutputModel
from campo_br.models.terra_itr import CodeMuniInput, StrictDecimalInput

AVISO_LEGAL_DELTA_T_CLIMA = (
    "Cálculo informativo e educacional da diferença psicrométrica Delta-T pela aproximação de "
    "Stull (2011) com limiares operacionais de referência (Embrapa / FAO). "
    "Quando consultada a previsão 72h online (Open-Meteo), os dados referem-se ao centróide "
    "municipal público do IBGE e NÃO substituem estação meteorológica, termo-higrômetro ou "
    "anemômetro local na lavoura. Este módulo NÃO recomenda defensivo agrícola, bico específico, "
    "pressão ou dose — nos termos da Lei nº 14.785/2023, toda aplicação exige Receita Agronômica "
    "emitida por engenheiro agrônomo habilitado. Não substitui agrônomo, EMATER/ATER, contador "
    "rural ou instituição financeira."
)

CompetenciaDeltaT = Literal["2026-12", "2027-01"]
ClassificacaoPulverizacao = Literal["ideal", "atencao", "evitar"]
StatusPrevisaoOnline = Literal["ok", "desabilitado", "indisponivel_offline", "erro"]


class DeltaTClimaInput(StrictInputModel):
    """Entrada anônima (manual/offline) para classificação de condição de pulverização."""

    temperatura_c: StrictDecimalInput = Field(
        ge=-20,
        le=60,
        description="Temperatura do ar em °C (-20 a 60).",
    )
    umidade_relativa_pct: StrictDecimalInput = Field(
        ge=1,
        le=100,
        description="Umidade relativa do ar em % (1 a 100).",
    )
    vento_kmh: StrictDecimalInput = Field(
        ge=0,
        le=150,
        description="Velocidade do vento em km/h (0 a 150).",
    )
    precipitacao_mm_h: StrictDecimalInput = Field(
        default=Decimal("0"),
        ge=0,
        le=500,
        description="Precipitação prevista ou observada em mm/h (0 a 500; padrão 0).",
    )
    code_muni: CodeMuniInput | None = Field(
        default=None,
        description=(
            "Código IBGE municipal de 7 dígitos (opcional, apenas para contexto municipal; "
            "nunca envie coordenadas privadas da propriedade)."
        ),
    )
    competencia: CompetenciaDeltaT | None = Field(
        default=None,
        description="Versão normativa opcional ('2026-12' ou '2027-01').",
    )


class DeltaTHoraInput(StrictInputModel):
    """Ponto horário de série meteorológica no centróide municipal IBGE."""

    time: str = Field(
        min_length=1,
        max_length=40,
        description="Timestamp ISO local da previsão horária (ex.: '2026-12-26T14:00').",
    )
    temperature_2m: StrictDecimalInput = Field(
        ge=-20,
        le=60,
        description="Temperatura do ar a 2 m em °C (-20 a 60).",
    )
    relative_humidity_2m: StrictDecimalInput = Field(
        ge=1,
        le=100,
        description="Umidade relativa a 2 m em % (1 a 100).",
    )
    wind_speed_10m: StrictDecimalInput = Field(
        ge=0,
        le=150,
        description="Velocidade do vento a 10 m em km/h (0 a 150).",
    )
    precipitation: StrictDecimalInput = Field(
        default=Decimal("0"),
        ge=0,
        le=500,
        description="Precipitação horária em mm/h (0 a 500; padrão 0).",
    )


class DeltaTSerieInput(StrictInputModel):
    """Série horária (ex.: 72h) para classificação em lote e melhor janela consecutiva."""

    pontos: list[DeltaTHoraInput] = Field(
        min_length=1,
        max_length=168,
        description="Lista ordenada de pontos horários (1 a 168 horas).",
    )
    code_muni: CodeMuniInput | None = Field(
        default=None,
        description="Código IBGE municipal de 7 dígitos (opcional).",
    )
    fonte: str = Field(
        default="Entrada manual/offline",
        min_length=1,
        max_length=120,
        description="Identificação textual da origem da série meteorológica.",
    )
    competencia: CompetenciaDeltaT | None = Field(
        default=None,
        description="Versão normativa opcional ('2026-12' ou '2027-01').",
    )


class DeltaTClimaResult(StrictOutputModel):
    """Saída determinística da classificação pontual Delta-T (manual/offline)."""

    versao_parametros: str = Field(min_length=1)
    provisional: bool
    temperatura_c: Decimal
    umidade_relativa_pct: Decimal = Field(ge=0, le=100)
    vento_kmh: Decimal = Field(ge=0)
    precipitacao_mm_h: Decimal = Field(ge=0)
    temperatura_bulbo_umido_c: Decimal
    delta_t_c: Decimal = Field(ge=0)
    classificacao: ClassificacaoPulverizacao
    rotulo_classificacao: str = Field(min_length=1)
    fora_faixa_stull: bool
    motivos: list[str]
    alertas: list[str]
    code_muni: int | None = None
    municipio_nome: str | None = None
    municipio_uf: str | None = None
    referencia_stull: str = Field(min_length=1)
    nota_limiares: str = Field(min_length=1)
    citacoes: list[LegalCitation]
    aviso_legal: str = Field(min_length=1)


class DeltaTHoraResult(StrictOutputModel):
    """Classificação determinística de uma hora dentro da série 72h."""

    time: str = Field(min_length=1)
    temperatura_c: Decimal
    umidade_relativa_pct: Decimal = Field(ge=0, le=100)
    vento_kmh: Decimal = Field(ge=0)
    precipitacao_mm_h: Decimal = Field(ge=0)
    temperatura_bulbo_umido_c: Decimal
    delta_t_c: Decimal = Field(ge=0)
    classificacao: ClassificacaoPulverizacao
    rotulo_classificacao: str = Field(min_length=1)
    fora_faixa_stull: bool
    motivos: list[str]


class JanelaIdealResumo(StrictOutputModel):
    """Intervalo consecutivo mais longo classificado como 'ideal' na série."""

    inicio_time: str = Field(min_length=1)
    fim_time: str = Field(min_length=1)
    duracao_horas: StrictInt = Field(ge=1)


class DeltaTSerieResult(StrictOutputModel):
    """Resumo e série horária classificada para horizonte de até 72h (ou até 168h)."""

    versao_parametros: str = Field(min_length=1)
    provisional: bool
    total_horas: StrictInt = Field(ge=1)
    horas_ideais: StrictInt = Field(ge=0)
    horas_atencao: StrictInt = Field(ge=0)
    horas_evitar: StrictInt = Field(ge=0)
    melhor_janela: JanelaIdealResumo | None = None
    melhor_janela_resumo: str = Field(min_length=1)
    horas: list[DeltaTHoraResult]
    code_muni: int | None = None
    municipio_nome: str | None = None
    municipio_uf: str | None = None
    fonte: str = Field(min_length=1)
    referencia_stull: str = Field(min_length=1)
    nota_limiares: str = Field(min_length=1)
    alertas: list[str]
    citacoes: list[LegalCitation]
    aviso_legal: str = Field(min_length=1)


class DeltaTOnlineResponse(StrictOutputModel):
    """Resposta da consulta opcional online (Open-Meteo no centróide IBGE)."""

    status: StatusPrevisaoOnline
    fonte: str = Field(min_length=1)
    code_muni: int = Field(ge=1000000, le=9999999)
    municipio_nome: str = Field(min_length=1)
    municipio_uf: str = Field(min_length=2, max_length=2)
    mensagem: str = Field(min_length=1)
    serie: DeltaTSerieResult | None = None
    aviso_legal: str = Field(min_length=1)


__all__ = [
    "AVISO_LEGAL_DELTA_T_CLIMA",
    "ClassificacaoPulverizacao",
    "CompetenciaDeltaT",
    "DeltaTClimaInput",
    "DeltaTClimaResult",
    "DeltaTHoraInput",
    "DeltaTHoraResult",
    "DeltaTOnlineResponse",
    "DeltaTSerieInput",
    "DeltaTSerieResult",
    "JanelaIdealResumo",
    "StatusPrevisaoOnline",
]
