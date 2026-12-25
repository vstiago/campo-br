"""Modelos Pydantic v2 estritos (Zero-PII) para Segurado Especial (Lei nº 8.213/1991)."""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BeforeValidator, Field, StrictBool, StrictInt

from campo_br.core.citations import LegalCitation
from campo_br.models._base import StrictInputModel, StrictOutputModel, UfBrasil
from campo_br.models.terra_itr import StrictDecimalInput, _validate_code_muni

VersaoNormativaSeguradoEspecial = Literal["2026-12", "2027-01"]
SexoPrevidenciario = Literal["M", "F"]
StatusSeguradoEspecial = Literal["enquadrado", "desenquadrado"]

CROSS_LINK_DIREITOS_BR_INSS = "https://vstiago.github.io/direitos-br/inss/"


def _validate_codigo_ibge_str(value: object) -> str:
    """Valida código IBGE de 7 dígitos (rejeita bool/float) e retorna string ASCII de 7 dígitos."""
    return str(_validate_code_muni(value))


CodigoIbgeStr = Annotated[str, BeforeValidator(_validate_codigo_ibge_str)]


class SeguradoEspecialInput(StrictInputModel):
    """Entrada anônima (Zero-PII) para avaliação de enquadramento como Segurado Especial."""

    codigo_ibge: CodigoIbgeStr = Field(
        description="Código IBGE municipal de 7 dígitos (ex.: '2311306').",
    )
    area_total_ha: StrictDecimalInput = Field(
        gt=0,
        description="Área total explorada em hectares (> 0).",
    )
    pessoas_dia_eventual_ano: StrictInt = Field(
        ge=0,
        le=3650,
        description=(
            "Total anual de pessoas-dia de auxílio eventual de terceiros remunerado "
            "(limite legal: até 120 pessoas-dia por ano civil)."
        ),
    )
    possui_empregado_permanente: StrictBool = Field(
        default=False,
        description="Indica se há contratação de empregado permanente.",
    )
    dias_atividade_urbana_ano: StrictInt = Field(
        ge=0,
        le=365,
        description=(
            "Dias exercendo atividade remunerada urbana/fora do regime familiar no ano "
            "(limite legal: até 120 dias por ano civil)."
        ),
    )
    possui_cnpj_ou_empresa: StrictBool = Field(
        default=False,
        description=(
            "Flag booleana indicando se o produtor possui CNPJ ou participação societária "
            "(nunca informe o número do CNPJ)."
        ),
    )
    outra_fonte_renda_descaracterizante: StrictBool = Field(
        default=False,
        description=(
            "Indica outra fonte de renda que afasta o regime de economia familiar "
            "(exceto hipóteses preservadas pelo § 10º do art. 11 da Lei nº 8.213/1991)."
        ),
    )
    sexo: SexoPrevidenciario = Field(
        description="Sexo para regra etária de aposentadoria rural ('M' = 60 anos, 'F' = 55 anos).",
    )
    idade_anos: StrictInt = Field(
        ge=16,
        le=120,
        description="Idade atual em anos completos (16 a 120).",
    )
    anos_atividade_rural: StrictInt = Field(
        ge=0,
        le=100,
        description="Anos estimados de efetivo exercício em atividade rural (0 a 100).",
    )
    possui_caf_ativa: StrictBool = Field(
        default=False,
        description=(
            "Flag booleana indicando se possui CAF ativa (nunca informe o número da CAF/DAP)."
        ),
    )
    versao_normativa: VersaoNormativaSeguradoEspecial = Field(
        default="2027-01",
        description="Versão normativa TOML utilizada ('2026-12' ou '2027-01').",
    )


class SeguradoEspecialResult(StrictOutputModel):
    """Saída determinística e imutável da avaliação de Segurado Especial."""

    versao_parametros: str = Field(min_length=1)
    provisional: bool
    codigo_ibge: str = Field(min_length=7, max_length=7)
    municipio_nome: str = Field(min_length=1)
    uf: UfBrasil
    modulo_fiscal_ha: Decimal = Field(gt=0)
    limite_4_mf_ha: Decimal = Field(gt=0)
    modulos_fiscais_exibicao: Decimal = Field(
        ge=0,
        description="Quantidade de módulos fiscais em 4 casas decimais apenas para exibição.",
    )
    dentro_limite_4_mf: bool = Field(
        description=(
            "Comparação exata sem arredondamento: area_total_ha <= 4 * modulo_fiscal_ha."
        ),
    )
    enquadrado: bool
    status_enquadramento: StatusSeguradoEspecial
    riscos_descaracterizacao: list[str]
    elegivel_aposentadoria_rural: bool
    idade_minima_aposentadoria: int = Field(gt=0)
    meses_carencia_exigidos: int = Field(gt=0)
    meses_carencia_estimados: int = Field(ge=0)
    anos_faltantes_idade: int = Field(ge=0)
    anos_faltantes_tempo: int = Field(ge=0)
    compatibilidade_politicas: list[str]
    checklist_provas: list[str]
    alertas: list[str]
    cross_link_direitos_br: str = Field(default=CROSS_LINK_DIREITOS_BR_INSS, min_length=1)
    citacoes: list[LegalCitation]
    aviso_legal: str = Field(min_length=1)


__all__ = [
    "CROSS_LINK_DIREITOS_BR_INSS",
    "CodigoIbgeStr",
    "SeguradoEspecialInput",
    "SeguradoEspecialResult",
    "SexoPrevidenciario",
    "StatusSeguradoEspecial",
    "VersaoNormativaSeguradoEspecial",
]
