"""Modelos Pydantic v2 estritos (Zero-PII) para Terra, ITR, MF e Código Florestal."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BeforeValidator, Field, model_validator

from campo_br.catalog.vtn import ReferenciaVtnRfb
from campo_br.core.citations import LegalCitation
from campo_br.core.money import ZERO, parse_decimal
from campo_br.models._base import StrictInputModel, StrictOutputModel
from campo_br.models.municipio import MunicipioAgro

PorteFundiario = Literal["minifundio", "pequena", "media", "grande"]
RegiaoPequenaGleba = Literal[
    "amazonia_ocidental_pantanal",
    "amazonia_oriental_poligono_secas",
    "demais_regioes",
]


def _validate_strict_decimal_input(value: object) -> Decimal:
    """Converte ``Decimal``, ``int`` ou ``str`` em ``Decimal`` finito (sem ``float``/``bool``)."""
    try:
        return parse_decimal(value, field_name="valor_decimal")  # type: ignore[arg-type]
    except TypeError as exc:
        raise ValueError(str(exc)) from exc


def _validate_code_muni(value: object) -> int:
    """Valida código IBGE de 7 dígitos rejeitando ``bool`` e ``float``."""
    if isinstance(value, bool):
        raise ValueError("Código IBGE inválido: booleano não permitido.")
    if isinstance(value, float):
        raise ValueError("Código IBGE inválido: float não permitido.")
    if isinstance(value, str):
        stripped = value.strip()
        if not (stripped.isascii() and stripped.isdigit() and len(stripped) == 7):
            raise ValueError(
                f"Código IBGE inválido: {value!r}. Informe exatamente 7 dígitos numéricos ASCII."
            )
        return int(stripped)
    if isinstance(value, int):
        if not (1000000 <= value <= 9999999):
            raise ValueError(f"Código IBGE inválido: {value!r}. Informe exatamente 7 dígitos.")
        return value
    raise ValueError(f"Tipo inválido para código IBGE: {type(value).__name__}.")


StrictDecimalInput = Annotated[Decimal, BeforeValidator(_validate_strict_decimal_input)]
CodeMuniInput = Annotated[int, BeforeValidator(_validate_code_muni)]


class TerraItrInput(StrictInputModel):
    """Entrada anônima (Zero-PII) para análise fundiária, ITR e Reserva Legal."""

    code_muni: CodeMuniInput = Field(description="Código IBGE municipal de 7 dígitos.")
    area_total_ha: StrictDecimalInput = Field(
        gt=0,
        description="Área total do imóvel rural em hectares (> 0).",
    )
    vtn_total_brl: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        description=(
            "Valor da Terra Nua (VTN) total do imóvel em R$ (opcional; "
            "quando omitido, calcula MF, porte, pequena gleba, RL, GU e alíquota sem apurar ITR)."
        ),
    )
    area_app_rl_protegida_ha: StrictDecimalInput = Field(
        default=ZERO,
        ge=0,
        description=(
            "Área de Preservação Permanente (APP), Reserva Legal (RL) e demais áreas ambientais "
            "excluídas da área tributável (art. 10, § 1º, II, Lei nº 9.393/1996), em hectares."
        ),
    )
    area_outras_nao_tributaveis_ha: StrictDecimalInput = Field(
        default=ZERO,
        ge=0,
        description=(
            "Outras áreas não aproveitáveis/benfeitorias úteis e necessárias (ou RPPN, interesse "
            "ecológico e áreas imprestáveis), em hectares."
        ),
    )
    area_utilizada_ha: StrictDecimalInput = Field(
        default=ZERO,
        ge=0,
        description="Área efetivamente utilizada pela atividade rural, em hectares.",
    )
    possui_outro_imovel: bool = Field(
        default=False,
        description=(
            "Indica se o proprietário possui outro imóvel rural "
            "(afasta imunidade da pequena gleba)."
        ),
    )
    exploracao_proprietario_ou_familia: bool = Field(
        default=True,
        description=(
            "Indica exploração exclusiva pelo proprietário ou sua família "
            "(requisito do art. 153, § 4º, II, CF e art. 2º, Lei nº 9.393/1996)."
        ),
    )
    imovel_em_poligono_secas: bool | None = Field(
        default=None,
        description=(
            "Override opcional para inclusão no Polígono das Secas (50 ha). "
            "Quando None, usa muni.semiarido como proxy conservadora."
        ),
    )
    imovel_no_pantanal: bool | None = Field(
        default=None,
        description=(
            "Override opcional para imóveis no Pantanal Mato-Grossense e Sul-Mato-Grossense "
            "(100 ha em MT/MS). Quando None, usa bioma municipal 'Pantanal'."
        ),
    )
    vegetacao_floresta_amazonia: bool | None = Field(
        default=None,
        description=(
            "Na Amazônia Legal, distingue fitofisionomia de floresta (True: 80%) vs. cerrado "
            "(False: 35%). Quando None, usa fallback pelo bioma municipal."
        ),
    )
    area_rl_existente_ha: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        description=(
            "Área de Reserva Legal existente em hectares (opcional; "
            "permite apurar déficit/excedente e nota do art. 67 do Código Florestal)."
        ),
    )

    @model_validator(mode="after")
    def _validate_physical_consistency(self) -> TerraItrInput:
        nao_aproveitavel = self.area_app_rl_protegida_ha + self.area_outras_nao_tributaveis_ha
        if nao_aproveitavel > self.area_total_ha:
            raise ValueError(
                f"Soma das áreas protegidas/outras não aproveitáveis ({nao_aproveitavel} ha) "
                f"excede a área total do imóvel ({self.area_total_ha} ha)."
            )

        area_aproveitavel = self.area_total_ha - nao_aproveitavel
        if self.area_utilizada_ha > area_aproveitavel:
            raise ValueError(
                f"Área utilizada ({self.area_utilizada_ha} ha) excede a área aproveitável "
                f"disponível ({area_aproveitavel} ha)."
            )

        if self.area_rl_existente_ha is not None and self.area_rl_existente_ha > self.area_total_ha:
            raise ValueError(
                f"Área de Reserva Legal existente ({self.area_rl_existente_ha} ha) "
                f"não pode exceder a área total do imóvel ({self.area_total_ha} ha)."
            )

        return self


class TerraItrResult(StrictOutputModel):
    """Saída determinística e imutável do motor Terra, ITR, MF & Código Florestal."""

    versao_parametros: str = Field(min_length=1)
    provisional: bool
    municipio: MunicipioAgro
    mf_ha: Decimal = Field(gt=0)
    mf_source: str = Field(min_length=1)
    modulos_fiscais: Decimal = Field(
        ge=0,
        description=(
            "Quantidade de módulos fiscais arredondada em 4 casas decimais "
            "(pode resultar em 0.0000 para áreas muito pequenas, embora area_total_ha > 0)."
        ),
    )
    porte_fundiario: PorteFundiario
    rl_percentual_obrigatorio: Decimal = Field(ge=0, le=100)
    rl_area_obrigatoria_ha: Decimal = Field(ge=0)
    rl_art67_elegivel: bool
    rl_marco_temporal_consolidacao: date
    rl_deficit_ha: Decimal | None = Field(default=None, ge=0)
    rl_excedente_ha: Decimal | None = Field(default=None, ge=0)
    pequena_gleba_regiao: RegiaoPequenaGleba
    pequena_gleba_limite_ha: Decimal = Field(gt=0)
    pequena_gleba_imune: bool
    area_tributavel_ha: Decimal = Field(ge=0)
    area_aproveitavel_ha: Decimal = Field(ge=0)
    vtnt_brl: Decimal | None = Field(default=None, ge=0)
    grau_utilizacao_pct: Decimal = Field(ge=0, le=100)
    aliquota_itr_pct: Decimal = Field(ge=0, le=100)
    itr_bruto_brl: Decimal | None = Field(default=None, ge=0)
    itr_devido_brl: Decimal | None = Field(default=None, ge=0)
    itr_minimo_aplicado: bool
    referencia_vtn_rfb: ReferenciaVtnRfb | None = None
    alertas: list[str]
    citacoes: list[LegalCitation]
    aviso_legal: str = Field(min_length=1)


__all__ = [
    "CodeMuniInput",
    "PorteFundiario",
    "RegiaoPequenaGleba",
    "StrictDecimalInput",
    "TerraItrInput",
    "TerraItrResult",
]
