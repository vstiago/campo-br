"""Catálogos offline embutidos no campo-br (carregamento 100% stdlib)."""

from __future__ import annotations

from campo_br.catalog.municipios import (
    MunicipioAgro,
    get_municipio,
    get_municipios_manifest,
    list_all_municipios,
    list_municipios_by_uf,
    search_municipios,
)

__all__ = [
    "MunicipioAgro",
    "get_municipio",
    "get_municipios_manifest",
    "list_all_municipios",
    "list_municipios_by_uf",
    "search_municipios",
]
