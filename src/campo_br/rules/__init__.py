"""Motores determinísticos de regras do campo-br."""

from __future__ import annotations

from campo_br.rules.funrural import calcular_funrural
from campo_br.rules.terra_itr import calcular_terra_itr

__all__ = [
    "calcular_funrural",
    "calcular_terra_itr",
]
