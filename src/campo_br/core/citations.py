"""Modelos estruturados de citações legais, prazos estatutários, etapas e aviso legal."""

from __future__ import annotations

from datetime import date
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

AVISO_LEGAL_CAMPO = (
    "Resultado informativo e educacional baseado exclusivamente na legislação federal vigente, "
    "nos dados públicos oficiais compilados e nos parâmetros anônimos informados. "
    "Não substitui orientação de engenheiro agrônomo (nem Receita Agronômica ou laudo PROAGRO), "
    "contador rural, assistência técnica e extensão rural (EMATER/ATER) ou análise de instituição "
    "financeira. Em emergências climáticas ou desastres, acione a Defesa Civil (199), "
    "Bombeiros (193) ou SAMU (192)."
)


def _validate_https_url(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("url_oficial não pode ser vazia; omita ou informe None.")
    parsed = urlsplit(cleaned)
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        raise ValueError("url_oficial deve usar exclusivamente o esquema https://.")
    return cleaned


class LegalCitation(BaseModel):
    """Citação normativa estruturada a fonte oficial primária."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    norma: str = Field(min_length=1, description="Identificação oficial da norma ou lei.")
    dispositivo: str = Field(
        min_length=1,
        description="Artigo, parágrafo, inciso, resolução ou anexo específico.",
    )
    url_oficial: str | None = Field(
        default=None,
        description="URL oficial (Planalto, BCB, MAPA, RFB, INCRA, MDA ou DOU).",
    )
    resumo: str | None = Field(
        default=None,
        description="Síntese objetiva do comando normativo aplicável.",
    )
    provisional: bool = Field(
        default=False,
        description="Indica se a norma ou parâmetro ainda aguarda ato regulamentar definitivo.",
    )

    @field_validator("url_oficial")
    @classmethod
    def _check_url_oficial(cls, value: str | None) -> str | None:
        return _validate_https_url(value)


class StatutoryDeadline(BaseModel):
    """Prazo legal ou regulatório determinístico."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    descricao: str = Field(min_length=1, description="Descrição do prazo aplicável.")
    prazo_quantidade: int = Field(ge=0, description="Quantidade numérica na unidade legal.")
    unidade: Literal["dias_corridos", "dias_uteis", "meses", "anos"]
    data_limite: date | None = Field(
        default=None,
        description="Data-limite calculada quando aplicável.",
    )
    base_legal: str = Field(min_length=1, description="Base legal ou regulatória do prazo.")
    provisional: bool = Field(
        default=False,
        description="Indica se o prazo depende de confirmação normativa complementar.",
    )


class ActionStep(BaseModel):
    """Passo prático e acionável em canal oficial."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ordem: int = Field(ge=1, description="Ordem sequencial recomendada da etapa.")
    canal: str = Field(min_length=1, description="Canal oficial recomendado.")
    acao: str = Field(min_length=1, description="Ação objetiva a realizar nessa etapa.")
    documentos_sugeridos: list[str] = Field(
        default_factory=list,
        description="Documentos ou comprovantes habitualmente solicitados.",
    )
    url_oficial: str | None = Field(
        default=None,
        description="Link oficial do canal de atendimento.",
    )

    @field_validator("url_oficial")
    @classmethod
    def _check_url_oficial(cls, value: str | None) -> str | None:
        return _validate_https_url(value)


__all__ = [
    "AVISO_LEGAL_CAMPO",
    "ActionStep",
    "LegalCitation",
    "StatutoryDeadline",
]
