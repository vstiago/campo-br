"""Motores determinísticos de regras do campo-br."""

from __future__ import annotations

from campo_br.rules.credito_safra import calcular_credito_safra
from campo_br.rules.funrural import calcular_funrural
from campo_br.rules.reforma_rural import calcular_reforma_rural
from campo_br.rules.terra_itr import calcular_terra_itr

__all__ = [
    "calcular_credito_safra",
    "calcular_funrural",
    "calcular_reforma_rural",
    "calcular_terra_itr",
]
