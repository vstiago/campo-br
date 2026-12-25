"""Modelos Pydantic v2 estritos (Zero-PII) do campo-br."""

from __future__ import annotations

from campo_br.models._base import StrictInputModel, StrictOutputModel, UfBrasil
from campo_br.models.funrural import (
    AnoReferenciaFunrural,
    FunruralInput,
    FunruralResult,
    OpcaoFunrural,
    PerfilFunrural,
)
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
    "AnoReferenciaFunrural",
    "CodeMuniInput",
    "FunruralInput",
    "FunruralResult",
    "MunicipioAgro",
    "OpcaoFunrural",
    "PerfilFunrural",
    "PorteFundiario",
    "RegiaoPequenaGleba",
    "StrictDecimalInput",
    "StrictInputModel",
    "StrictOutputModel",
    "TerraItrInput",
    "TerraItrResult",
    "UfBrasil",
]
