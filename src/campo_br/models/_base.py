"""Modelos base Pydantic v2 delegando ``StrictOutputModel`` e ``UfBrasil`` a ``ecobr_core``."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ecobr_core.zero_pii import StrictOutputModel, UfBrasil
from pydantic import BaseModel, ConfigDict, model_validator

from campo_br.core.zero_pii import assert_no_pii_in_mapping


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


__all__ = [
    "StrictInputModel",
    "StrictOutputModel",
    "UfBrasil",
]
