"""Modelos Pydantic v2 estritos (Zero-PII e anti-receituário) para o Canivete Agronômico Offline."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import Field, StrictInt, model_validator

from campo_br.core.citations import LegalCitation
from campo_br.models._base import StrictInputModel, StrictOutputModel
from campo_br.models.terra_itr import StrictDecimalInput

AVISO_LEGAL_CAMPO_UTIL = (
    "Resultado informativo e educacional com base em fórmulas técnicas clássicas da Embrapa, "
    "do Boletim Técnico 100 do IAC, da 5ª Aproximação (CFSEMG) e na Lei nº 14.785/2023. "
    "Cálculos de calagem e semeadura exigem análise laboratorial de solo e acompanhamento de "
    "engenheiro agrônomo. A calibração de pulverizador é exclusivamente física/hidráulica "
    "(volume de calda em L/ha e autonomia de tanque) e NÃO recomenda nem prescreve defensivos, "
    "princípios ativos ou doses comerciais: a aplicação de defensivos exige Receita Agronômica "
    "emitida por profissional habilitado (Lei nº 14.785/2023). Este cálculo NÃO substitui "
    "engenheiro agrônomo, contador rural, EMATER/ATER ou instituição financeira."
)

CompetenciaCampoUtil = Literal["2026-12", "2027-01"]
MetodoCalagem = Literal["saturacao_bases", "aluminio_ca_mg"]
CategoriaConversao = Literal["area", "massa"]
UnidadeArea = Literal[
    "hectare",
    "metro_quadrado",
    "alqueire_paulista",
    "alqueire_mineiro_goiano",
    "alqueire_baiano",
    "alqueire_norte",
    "tarefa_baiana",
    "tarefa_sergipana",
    "tarefa_cearense",
    "quadra_sesmaria_rs",
]
UnidadeMassa = Literal["quilograma", "arroba", "saca_60kg", "tonelada"]
UnidadeConversao = UnidadeArea | UnidadeMassa

UNIDADES_AREA: tuple[UnidadeArea, ...] = (
    "hectare",
    "metro_quadrado",
    "alqueire_paulista",
    "alqueire_mineiro_goiano",
    "alqueire_baiano",
    "alqueire_norte",
    "tarefa_baiana",
    "tarefa_sergipana",
    "tarefa_cearense",
    "quadra_sesmaria_rs",
)
UNIDADES_MASSA: tuple[UnidadeMassa, ...] = (
    "quilograma",
    "arroba",
    "saca_60kg",
    "tonelada",
)

_MAX_AREA_HA = Decimal("10000000.00")
_MAX_VALOR_CONV = Decimal("1000000000.00")
_MAX_CTC = Decimal("200.00")
_MAX_AL_CAMG = Decimal("100.00")
_MAX_FATOR_AL_CAMG = Decimal("20.00")
_MAX_POPULACAO_HA = Decimal("50000000.00")
_MAX_SEM_METRO = Decimal("10000.00")
_MAX_ESPACAMENTO_M = Decimal("50.00")
_MAX_PMS_G = Decimal("5000.00")
_MAX_VAZAO_L_MIN = Decimal("200.00")
_MAX_VELOCIDADE_KM_H = Decimal("100.00")
_MAX_TANQUE_L = Decimal("100000.00")


class CalagemInput(StrictInputModel):
    """Entrada anônima para necessidade de calagem (t/ha e total em t)."""

    metodo: MetodoCalagem = Field(
        default="saturacao_bases",
        description="Método de cálculo: 'saturacao_bases' (IAC) ou 'aluminio_ca_mg' (5ª Aprox.).",
    )
    v1_pct: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        le=100,
        description="Saturação por bases atual da análise de solo (V1, 0 a 100%).",
    )
    v2_pct: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        le=100,
        description="Saturação por bases desejada para a cultura (V2, 0 a 100%).",
    )
    ctc_cmolc_dm3: StrictDecimalInput | None = Field(
        default=None,
        gt=0,
        le=_MAX_CTC,
        description="Capacidade de troca catiônica a pH 7,0 (T/CTC, em cmolc/dm³).",
    )
    al_cmolc_dm3: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        le=_MAX_AL_CAMG,
        description="Alumínio trocável (Al³⁺, em cmolc/dm³) para o método Al³⁺ / Ca+Mg.",
    )
    ca_mg_cmolc_dm3: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        le=_MAX_AL_CAMG,
        description="Soma cálcio + magnésio (Ca²⁺ + Mg²⁺, em cmolc/dm³).",
    )
    y_fator: StrictDecimalInput | None = Field(
        default=None,
        gt=0,
        le=_MAX_FATOR_AL_CAMG,
        description="Fator tampão Y (opcional; default referencial do TOML = 2,00).",
    )
    x_meta_ca_mg: StrictDecimalInput | None = Field(
        default=None,
        gt=0,
        le=_MAX_FATOR_AL_CAMG,
        description="Exigência mínima X de Ca+Mg (opcional; default referencial do TOML = 2,00).",
    )
    prnt_pct: StrictDecimalInput = Field(
        gt=0,
        le=100,
        description="Poder Relativo de Neutralização Total do calcário (PRNT, > 0 a 100%).",
    )
    area_ha: StrictDecimalInput | None = Field(
        default=None,
        gt=0,
        le=_MAX_AREA_HA,
        description="Área de aplicação em hectares (opcional, para total em toneladas).",
    )

    @model_validator(mode="after")
    def _validate_metodo_fields(self) -> CalagemInput:
        if self.metodo == "saturacao_bases":
            missing = [
                name
                for name, val in (
                    ("v1_pct", self.v1_pct),
                    ("v2_pct", self.v2_pct),
                    ("ctc_cmolc_dm3", self.ctc_cmolc_dm3),
                )
                if val is None
            ]
            if missing:
                raise ValueError(
                    "Método 'saturacao_bases' exige os campos: " + ", ".join(missing) + "."
                )
        else:
            missing = [
                name
                for name, val in (
                    ("al_cmolc_dm3", self.al_cmolc_dm3),
                    ("ca_mg_cmolc_dm3", self.ca_mg_cmolc_dm3),
                )
                if val is None
            ]
            if missing:
                raise ValueError(
                    "Método 'aluminio_ca_mg' exige os campos: " + ", ".join(missing) + "."
                )
        return self


class SemeaduraInput(StrictInputModel):
    """Entrada anônima para cálculo de densidade e gasto de sementes (kg/ha e kg total)."""

    populacao_desejada_plantas_ha: StrictDecimalInput | None = Field(
        default=None,
        gt=0,
        le=_MAX_POPULACAO_HA,
        description=(
            "População final desejada de plantas por hectare (informe OU este OU sementes/m)."
        ),
    )
    sementes_por_metro_linear: StrictDecimalInput | None = Field(
        default=None,
        gt=0,
        le=_MAX_SEM_METRO,
        description=(
            "Sementes brutas distribuídas por metro linear (informe OU este OU população/ha)."
        ),
    )
    espacamento_linhas_m: StrictDecimalInput = Field(
        gt=0,
        le=_MAX_ESPACAMENTO_M,
        description="Espaçamento entre linhas de plantio em metros (ex.: 0.45 ou 0.50).",
    )
    germinacao_pct: StrictDecimalInput = Field(
        gt=0,
        le=100,
        description="Taxa de germinação do lote de sementes (%, > 0 a 100).",
    )
    pureza_pct: StrictDecimalInput = Field(
        gt=0,
        le=100,
        description="Taxa de pureza física do lote de sementes (%, > 0 a 100).",
    )
    pms_gramas: StrictDecimalInput = Field(
        gt=0,
        le=_MAX_PMS_G,
        description="Peso de Mil Sementes (PMS) em gramas (ex.: 150.00).",
    )
    area_ha: StrictDecimalInput | None = Field(
        default=None,
        gt=0,
        le=_MAX_AREA_HA,
        description="Área de plantio em hectares (opcional, para total em kg).",
    )

    @model_validator(mode="after")
    def _validate_modo_semeadura(self) -> SemeaduraInput:
        has_pop = self.populacao_desejada_plantas_ha is not None
        has_metro = self.sementes_por_metro_linear is not None
        if has_pop == has_metro:
            raise ValueError(
                "Informe exatamente um entre 'populacao_desejada_plantas_ha' e "
                "'sementes_por_metro_linear'."
            )
        return self


class CalibracaoCaldaInput(StrictInputModel):
    """Entrada estritamente física/hidráulica para volume de calda (L/ha) e autonomia.

    Não aceita nomes de defensivos, princípios ativos, marcas ou doses comerciais
    (Lei nº 14.785/2023).
    """

    vazao_bico_l_min: StrictDecimalInput = Field(
        gt=0,
        le=_MAX_VAZAO_L_MIN,
        description="Vazão medida por bico/ponta em litros por minuto (L/min).",
    )
    velocidade_km_h: StrictDecimalInput = Field(
        gt=0,
        le=_MAX_VELOCIDADE_KM_H,
        description="Velocidade média de deslocamento do pulverizador (km/h).",
    )
    espacamento_bicos_m: StrictDecimalInput = Field(
        gt=0,
        le=_MAX_ESPACAMENTO_M,
        description="Espaçamento entre bicos ou largura efetiva da faixa em metros (m).",
    )
    volume_tanque_l: StrictDecimalInput | None = Field(
        default=None,
        gt=0,
        le=_MAX_TANQUE_L,
        description="Capacidade útil do tanque em litros (opcional, para autonomia em ha/tanque).",
    )
    area_ha: StrictDecimalInput | None = Field(
        default=None,
        gt=0,
        le=_MAX_AREA_HA,
        description="Área a pulverizar em hectares (opcional, para volume total em L e tanques).",
    )


class ConversaoAgrariaInput(StrictInputModel):
    """Entrada para conversão exata de medidas agrárias regionais (área ou massa)."""

    categoria: CategoriaConversao = Field(
        description="Categoria da conversão: 'area' (base ha) ou 'massa' (base kg)."
    )
    valor: StrictDecimalInput = Field(
        ge=0,
        le=_MAX_VALOR_CONV,
        description="Valor numérico não negativo na unidade de origem.",
    )
    unidade_origem: UnidadeConversao = Field(
        description="Unidade de origem pertencente exatamente à categoria selecionada."
    )

    @model_validator(mode="after")
    def _validate_unidade_categoria(self) -> ConversaoAgrariaInput:
        if self.categoria == "area" and self.unidade_origem not in UNIDADES_AREA:
            raise ValueError(
                f"Unidade '{self.unidade_origem}' não pertence à categoria 'area' "
                "(conversão cruzada área <-> massa proibida)."
            )
        if self.categoria == "massa" and self.unidade_origem not in UNIDADES_MASSA:
            raise ValueError(
                f"Unidade '{self.unidade_origem}' não pertence à categoria 'massa' "
                "(conversão cruzada massa <-> área proibida)."
            )
        return self


class CampoUtilInput(StrictInputModel):
    """Entrada composta (Zero-PII e anti-receituário) do Canivete Agronômico Offline."""

    calagem: CalagemInput | None = None
    semeadura: SemeaduraInput | None = None
    calibracao: CalibracaoCaldaInput | None = None
    conversao: ConversaoAgrariaInput | None = None
    competencia: CompetenciaCampoUtil | None = Field(
        default=None,
        description="Versão normativa opcional ('2026-12' ou '2027-01').",
    )

    @model_validator(mode="after")
    def _require_at_least_one_block(self) -> CampoUtilInput:
        if (
            self.calagem is None
            and self.semeadura is None
            and self.calibracao is None
            and self.conversao is None
        ):
            raise ValueError(
                "Informe pelo menos um sub-bloco de cálculo: 'calagem', 'semeadura', "
                "'calibracao' ou 'conversao'."
            )
        return self


class CalagemResult(StrictOutputModel):
    """Resultado exato do cálculo de necessidade de calagem."""

    metodo: MetodoCalagem
    necessidade_t_ha: Decimal = Field(ge=0)
    prnt_pct: Decimal = Field(gt=0, le=100)
    area_ha: Decimal | None = Field(default=None, gt=0)
    necessidade_total_t: Decimal | None = Field(default=None, ge=0)
    y_fator_utilizado: Decimal | None = Field(default=None, gt=0)
    x_meta_ca_mg_utilizado: Decimal | None = Field(default=None, gt=0)
    fator_default_provisional: bool = False
    nota_formula: str = Field(min_length=1)
    nota_educativa: str | None = None


class SemeaduraResult(StrictOutputModel):
    """Resultado exato de densidade e gasto de sementes."""

    modo: Literal["populacao_ha", "sementes_metro"]
    valor_cultural_pct: Decimal = Field(ge=0, le=100)
    metros_lineares_por_ha: Decimal = Field(ge=0)
    sementes_viaveis_m: Decimal = Field(ge=0)
    sementes_brutas_m: Decimal = Field(ge=0)
    sementes_brutas_ha: Decimal = Field(ge=0)
    plantas_esperadas_ha: Decimal = Field(ge=0)
    kg_por_ha: Decimal = Field(ge=0)
    area_ha: Decimal | None = Field(default=None, gt=0)
    kg_total: Decimal | None = Field(default=None, ge=0)
    nota_formula: str = Field(min_length=1)


class CalibracaoCaldaResult(StrictOutputModel):
    """Resultado estritamente físico/hidráulico da calibração de pulverizador."""

    volume_calda_l_ha: Decimal = Field(ge=0)
    volume_tanque_l: Decimal | None = Field(default=None, gt=0)
    autonomia_ha_tanque: Decimal | None = Field(default=None, ge=0)
    area_ha: Decimal | None = Field(default=None, gt=0)
    volume_total_l: Decimal | None = Field(default=None, ge=0)
    tanques_necessarios: Decimal | None = Field(default=None, ge=0)
    tanques_viagens_inteiras: StrictInt | None = Field(default=None, ge=0)
    nota_formula: str = Field(min_length=1)
    nota_lei_14785: str = Field(min_length=1)


class ConversaoAgrariaResult(StrictOutputModel):
    """Resultado exato da conversão de medidas agrárias regionais (área ou massa)."""

    categoria: CategoriaConversao
    unidade_origem: UnidadeConversao
    valor_origem: Decimal = Field(ge=0)
    unidade_base: Literal["hectare", "quilograma"]
    valor_base: Decimal = Field(ge=0)
    conversoes: dict[str, Decimal]
    nota_conversao: str = Field(min_length=1)


class CampoUtilResult(StrictOutputModel):
    """Saída determinística e imutável do Canivete Agronômico Offline."""

    versao_parametros: str = Field(min_length=1)
    provisional: bool
    calagem: CalagemResult | None = None
    semeadura: SemeaduraResult | None = None
    calibracao: CalibracaoCaldaResult | None = None
    conversao: ConversaoAgrariaResult | None = None
    alertas: list[str]
    citacoes: list[LegalCitation]
    aviso_legal: str = Field(min_length=1)


__all__ = [
    "AVISO_LEGAL_CAMPO_UTIL",
    "UNIDADES_AREA",
    "UNIDADES_MASSA",
    "CalagemInput",
    "CalagemResult",
    "CalibracaoCaldaInput",
    "CalibracaoCaldaResult",
    "CampoUtilInput",
    "CampoUtilResult",
    "CategoriaConversao",
    "CompetenciaCampoUtil",
    "ConversaoAgrariaInput",
    "ConversaoAgrariaResult",
    "MetodoCalagem",
    "SemeaduraInput",
    "SemeaduraResult",
    "UnidadeArea",
    "UnidadeConversao",
    "UnidadeMassa",
]
