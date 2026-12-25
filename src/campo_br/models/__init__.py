"""Modelos Pydantic v2 estritos (Zero-PII) do campo-br."""

from __future__ import annotations

from campo_br.models._base import StrictInputModel, StrictOutputModel, UfBrasil

__all__ = [
    "StrictInputModel",
    "StrictOutputModel",
    "UfBrasil",
]
