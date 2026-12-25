"""Modelos base Pydantic v2 com proibição de campos extras e guarda Zero-PII."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, model_validator

from campo_br.core.zero_pii import assert_no_pii_in_mapping

UfBrasil = Literal[
    "AC",
    "AL",
    "AM",
    "AP",
    "BA",
    "CE",
    "DF",
    "ES",
    "GO",
    "MA",
    "MG",
    "MS",
    "MT",
    "PA",
    "PB",
    "PE",
    "PI",
    "PR",
    "RJ",
    "RN",
    "RO",
    "RR",
    "RS",
    "SC",
    "SE",
    "SP",
    "TO",
]


class StrictInputModel(BaseModel):
    """Base para entradas de usuário: proíbe campos extras e bloqueia PII pessoal/fundiária."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        validate_default=True,
    )

    @model_validator(mode="before")
    @classmethod
    def _reject_pii_payload(cls, data: Any) -> Any:
        if isinstance(data, Mapping):
            assert_no_pii_in_mapping(data)
        return data


class StrictOutputModel(BaseModel):
    """Base imutável e estrita para saídas determinísticas dos motores."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        validate_default=True,
    )


__all__ = [
    "StrictInputModel",
    "StrictOutputModel",
    "UfBrasil",
]
