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
from campo_br.catalog.zarc import (
    ZARC_MANIFEST_FILENAME,
    ZarcCodeLabel,
    ZarcManifest,
    ZarcRow,
    ZarcSoloInfo,
    ZarcSourceInfo,
    ZarcUfEntry,
    decode_decendios,
    download_zarc_ufs,
    get_zarc_manifest,
    load_zarc_uf,
    query_zarc,
)

__all__ = [
    "ZARC_MANIFEST_FILENAME",
    "MunicipioAgro",
    "ZarcCodeLabel",
    "ZarcManifest",
    "ZarcRow",
    "ZarcSoloInfo",
    "ZarcSourceInfo",
    "ZarcUfEntry",
    "decode_decendios",
    "download_zarc_ufs",
    "get_municipio",
    "get_municipios_manifest",
    "get_zarc_manifest",
    "list_all_municipios",
    "list_municipios_by_uf",
    "load_zarc_uf",
    "query_zarc",
    "search_municipios",
]
