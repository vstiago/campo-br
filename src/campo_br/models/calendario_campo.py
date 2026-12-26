"""Modelos Pydantic v2 estritos (Zero-PII) para o calendario rural offline (.ics RFC 5545)."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import Field, StrictBool, StrictInt, field_validator

from campo_br.core.citations import LegalCitation, _validate_https_url
from campo_br.core.money import ZERO
from campo_br.models._base import StrictInputModel, StrictOutputModel, UfBrasil
from campo_br.models.irpf_lcdpr import VersaoNormativaIrpf
from campo_br.models.terra_itr import StrictDecimalInput

PerfilProdutorCalendario = Literal["segurado_especial", "pf_contribuinte", "pj_rural"]
CategoriaEventoRural = Literal[
    "funrural",
    "reforma_tributaria",
    "irpf_lcdpr",
    "plano_safra",
    "ditr",
    "ccir",
    "garantia_safra",
    "folha_esocial",
    "contrato_agrario",
]
CriticidadeEventoRural = Literal["critica", "alta", "media", "info"]


class CalendarioCampoInput(StrictInputModel):
    """Entrada anonima (Zero-PII) para geracao do calendario rural e arquivo .ics."""

    ano_calendario: StrictInt = Field(
        default=2027,
        ge=2026,
        le=2027,
        description="Ano-calendario de referencia (2026 ou 2027).",
    )
    perfil_produtor: PerfilProdutorCalendario = Field(
        default="pf_contribuinte",
        description="Perfil do produtor: 'segurado_especial', 'pf_contribuinte' ou 'pj_rural'.",
    )
    receita_bruta_anual: StrictDecimalInput = Field(
        default=ZERO,
        ge=0,
        description="Receita bruta anual estimada em R$ (usada nos limites de CBS e LCDPR/DAA).",
    )
    possui_empregados: StrictBool = Field(
        default=False,
        description="Inclui os 12 vencimentos mensais de folha/eSocial rural (dia 20 util).",
    )
    participa_garantia_safra: StrictBool = Field(
        default=False,
        description="Inclui lembrete do Garantia-Safra quando a UF estiver habilitada.",
    )
    uf: UfBrasil = Field(
        default="MG",
        description="Sigla da UF brasileira (para elegibilidade ao Garantia-Safra).",
    )
    dias_antecedencia: StrictInt = Field(
        default=7,
        ge=0,
        le=60,
        description="Dias de antecedencia do alarme VALARM (0 desativa o alarme principal).",
    )
    incluir_vespera: StrictBool = Field(
        default=True,
        description="Inclui alarme adicional na vespera (-P1D) no arquivo .ics.",
    )
    versao_normativa: VersaoNormativaIrpf = Field(
        default="2027-01",
        description="Versao normativa TOML utilizada ('2026-12' ou '2027-01').",
    )


class EventoCalendarioRural(StrictOutputModel):
    """Evento deterministico do calendario rural exportavel para .ics RFC 5545."""

    codigo: str = Field(min_length=1)
    data_limite: date
    competencia: str = Field(min_length=1)
    titulo: str = Field(min_length=1)
    categoria: CategoriaEventoRural
    criticidade: CriticidadeEventoRural
    descricao: str = Field(min_length=1)
    base_legal: str = Field(min_length=1)
    url_oficial: str = Field(min_length=1)
    provisional: bool = False

    @field_validator("url_oficial")
    @classmethod
    def _check_url_oficial(cls, value: str) -> str:
        validated = _validate_https_url(value)
        if validated is None:
            raise ValueError("url_oficial e obrigatoria.")
        return validated


class CalendarioCampoResult(StrictOutputModel):
    """Saida deterministica e imutavel do calendario rural com conteudo .ics RFC 5545."""

    versao_parametros: str = Field(min_length=1)
    provisional: bool
    ano_calendario: int
    perfil_produtor: PerfilProdutorCalendario
    uf: UfBrasil
    total_eventos: int = Field(ge=0)
    eventos_criticos: int = Field(ge=0)
    ics_filename: str = Field(min_length=1)
    ics_content: str = Field(min_length=1)
    eventos: list[EventoCalendarioRural]
    alertas: list[str]
    citacoes: list[LegalCitation]
    aviso_legal: str = Field(min_length=1)


__all__ = [
    "CalendarioCampoInput",
    "CalendarioCampoResult",
    "CategoriaEventoRural",
    "CriticidadeEventoRural",
    "EventoCalendarioRural",
    "PerfilProdutorCalendario",
]
