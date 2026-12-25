"""Modelos Pydantic v2 estritos (Zero-PII) do campo-br."""

from __future__ import annotations

from campo_br.models._base import StrictInputModel, StrictOutputModel, UfBrasil
from campo_br.models.municipio import MunicipioAgro
from campo_br.models.terra_itr import (
    CodeMuniInput,
    PorteFundiario,
    RegiaoPequenaGleba,
    StrictDecimalInput,
    TerraItrInput,
    TerraItrResult,
)

__all__ = [
    "CodeMuniInput",
    "MunicipioAgro",
    "PorteFundiario",
    "RegiaoPequenaGleba",
    "StrictDecimalInput",
    "StrictInputModel",
    "StrictOutputModel",
    "TerraItrInput",
    "TerraItrResult",
    "UfBrasil",
]
