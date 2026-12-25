"""Testes do catálogo offline de 5.573 municípios agro do campo-br."""

from __future__ import annotations

import ast
import hashlib
import json
from decimal import Decimal
from importlib.resources import files
from pathlib import Path

import pytest
from pydantic import ValidationError

from campo_br.catalog import (
    MunicipioAgro,
    get_municipio,
    get_municipios_manifest,
    list_all_municipios,
    list_municipios_by_uf,
    search_municipios,
)

ROOT_DIR = Path(__file__).resolve().parents[1]
CATALOG_FILE = ROOT_DIR / "src" / "campo_br" / "catalog" / "municipios.py"
PKG_DATA_DIR = ROOT_DIR / "src" / "campo_br" / "data"
WEB_DATA_DIR = ROOT_DIR / "web" / "data"

FORBIDDEN_HEAVY_IMPORTS = {
    "duckdb",
    "geopandas",
    "gdal",
    "osgeo",
    "pypdf",
    "openpyxl",
    "httpx",
    "pandas",
    "pyarrow",
}
VALID_BIOMAS = {"Amazônia", "Caatinga", "Cerrado", "Mata Atlântica", "Pampa", "Pantanal"}


def test_catalog_module_has_no_heavy_imports() -> None:
    tree = ast.parse(CATALOG_FILE.read_text(encoding="utf-8"), filename=str(CATALOG_FILE))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert imported.isdisjoint(FORBIDDEN_HEAVY_IMPORTS), (
        f"Imports pesados proibidos encontrados em municipios.py: "
        f"{sorted(imported & FORBIDDEN_HEAVY_IMPORTS)}"
    )


def test_manifest_sha256_size_budget_and_web_sync() -> None:
    manifest = get_municipios_manifest()
    assert manifest["row_count"] == 5573
    artifact = manifest["artifact"]
    assert artifact["size_bytes"] <= 250 * 1024

    pkg_gz = files("campo_br.data").joinpath("municipios-agro.json.gz").read_bytes()
    assert len(pkg_gz) == artifact["size_bytes"]
    assert hashlib.sha256(pkg_gz).hexdigest() == artifact["sha256"]

    # Cópias em web/data/ devem ser idênticas byte a byte às do pacote.
    assert (WEB_DATA_DIR / "municipios-agro.json.gz").read_bytes() == pkg_gz
    assert (WEB_DATA_DIR / "municipios-manifest.json").read_bytes() == (
        PKG_DATA_DIR / "municipios-manifest.json"
    ).read_bytes()

    # Distribuição de mf_source soma exatamente 5.573.
    dist = manifest["mf_source_distribution"]
    assert sum(dist.values()) == 5573
    assert dist["incra_indices_basicos_2013"] == 5569

    # Mutações na cópia retornada não podem afetar o cache interno.
    manifest["row_count"] = -1
    assert get_municipios_manifest()["row_count"] == 5573


def test_exact_5573_coverage_and_invariants() -> None:
    items = list_all_municipios()
    assert len(items) == 5573
    codes = {m.code_muni for m in items}
    assert len(codes) == 5573

    ufs = {m.uf for m in items}
    assert len(ufs) == 27

    for m in items:
        assert isinstance(m, MunicipioAgro)
        assert isinstance(m.mf_ha, Decimal) and m.mf_ha > 0
        assert isinstance(m.fmp_ha, Decimal) and m.fmp_ha > 0
        assert m.mf_source
        assert m.bioma in VALID_BIOMAS
        assert -34.0 <= m.centroid_lat <= 6.0
        assert -74.0 <= m.centroid_lon <= -28.0
        assert m.s2id_seca_count >= 0
        assert m.s2id_excesso_hidrico_count >= 0
        if m.semiarido:
            assert m.sudene, (
                f"Município do Semiárido fora da SUDENE: {m.code_muni} ({m.name}/{m.uf})"
            )
        if m.adapta_drought_present is not None:
            assert isinstance(m.adapta_drought_present, Decimal)
            assert Decimal("0") <= m.adapta_drought_present <= Decimal("1")
        if m.adapta_drought_2030_pess is not None:
            assert isinstance(m.adapta_drought_2030_pess, Decimal)
            assert Decimal("0") <= m.adapta_drought_2030_pess <= Decimal("1")
        if m.adapta_drought_2050_pess is not None:
            assert isinstance(m.adapta_drought_2050_pess, Decimal)
            assert Decimal("0") <= m.adapta_drought_2050_pess <= Decimal("1")

    # Cobertura agregada esperada.
    assert sum(1 for m in items if m.amazonia_legal) == 773
    assert sum(1 for m in items if m.sudene) == 2074
    assert sum(1 for m in items if m.semiarido) == 1477
    assert sum(1 for m in items if m.s2id_seca_count > 0 or m.s2id_excesso_hidrico_count > 0) > 4000
    assert sum(1 for m in items if m.adapta_drought_present is not None) == 5570


def test_known_municipalities_reference_values() -> None:
    poa = get_municipio(4314902)
    assert poa.name == "Porto Alegre"
    assert poa.uf == "RS"
    assert poa.mf_ha == Decimal("5")
    assert poa.fmp_ha == Decimal("2")
    assert poa.mf_source == "incra_indices_basicos_2013"
    assert poa.bioma == "Pampa"
    assert poa.amazonia_legal is False
    assert poa.sudene is False
    assert poa.semiarido is False
    assert poa.s2id_excesso_hidrico_count > 0

    rib = get_municipio("3543402")
    assert rib.name == "Ribeirão Preto"
    assert rib.uf == "SP"
    assert rib.mf_ha == Decimal("10")
    assert rib.fmp_ha == Decimal("2")
    assert rib.mf_source == "incra_indices_basicos_2013"
    assert rib.bioma == "Mata Atlântica"
    assert rib.amazonia_legal is False
    assert rib.sudene is False

    sorriso = get_municipio(5107925)
    assert sorriso.name == "Sorriso"
    assert sorriso.uf == "MT"
    assert sorriso.mf_ha == Decimal("90")
    assert sorriso.fmp_ha == Decimal("4")
    assert sorriso.mf_source == "incra_indices_basicos_2013"
    assert sorriso.bioma == "Cerrado"
    assert sorriso.amazonia_legal is True

    petrolina = get_municipio(2611101)
    assert petrolina.name == "Petrolina"
    assert petrolina.uf == "PE"
    assert petrolina.mf_ha == Decimal("55")
    assert petrolina.fmp_ha == Decimal("2")
    assert petrolina.mf_source == "incra_indices_basicos_2013"
    assert petrolina.bioma == "Caatinga"
    assert petrolina.sudene is True
    assert petrolina.semiarido is True
    assert petrolina.s2id_seca_count > 0
    assert petrolina.s2id_seca_ultimo_ano is not None

    boa_esperanca = get_municipio(5101837)
    assert boa_esperanca.name == "Boa Esperança do Norte"
    assert boa_esperanca.uf == "MT"
    assert boa_esperanca.mf_ha == Decimal("90")
    assert boa_esperanca.fmp_ha == Decimal("4")
    assert boa_esperanca.mf_source != "incra_indices_basicos_2013"
    assert boa_esperanca.amazonia_legal is True
    assert boa_esperanca.sudene is False
    assert boa_esperanca.bioma == "Cerrado"

    # Municípios pós-2013 que constam diretamente no PDF oficial do INCRA 2013.
    assert get_municipio(5006275).mf_ha == Decimal("40")  # Paraíso das Águas/MS
    assert get_municipio(4212650).mf_ha == Decimal("16")  # Pescaria Brava/SC
    assert get_municipio(4220000).mf_ha == Decimal("20")  # Balneário Rincão/SC
    assert get_municipio(1504752).mf_ha == Decimal("75")  # Mojuí dos Campos/PA
    assert get_municipio(4314548).mf_ha == Decimal("12")  # Pinto Bandeira/RS


def test_search_and_uf_listing_with_and_without_accents() -> None:
    sp_accent = search_municipios("São Paulo", uf="SP")
    sp_plain = search_municipios("sao paulo", uf="sp")
    assert sp_accent and sp_plain
    assert sp_accent[0].code_muni == 3550308
    assert sp_plain[0].code_muni == 3550308

    rib = search_municipios("ribeirao preto")
    assert rib[0].code_muni == 3543402

    by_code = search_municipios("2611101")
    assert len(by_code) == 1 and by_code[0].name == "Petrolina"

    assert search_municipios("", limit=10) == []
    assert search_municipios("porto alegre", limit=0) == []

    rs_list = list_municipios_by_uf("rs")
    assert len(rs_list) >= 497
    assert all(m.uf == "RS" for m in rs_list)

    with pytest.raises(ValueError, match="UF inválida"):
        list_municipios_by_uf("XX")


def test_get_municipio_invalid_inputs_and_immutability() -> None:
    with pytest.raises(ValueError):
        get_municipio(True)
    with pytest.raises(ValueError):
        get_municipio("123")
    with pytest.raises(ValueError):
        get_municipio(999)
    with pytest.raises(KeyError):
        get_municipio(9999999)

    poa = get_municipio(4314902)
    with pytest.raises(ValidationError):
        poa.mf_ha = Decimal("99")


def test_web_manifest_is_valid_json_without_floats_in_fallbacks() -> None:
    manifest = json.loads((WEB_DATA_DIR / "municipios-manifest.json").read_text(encoding="utf-8"))
    for fb in manifest["mf_fallbacks"]:
        assert isinstance(fb["mf_ha"], str)
        assert isinstance(fb["fmp_ha"], str)
        assert fb["mf_source"] != "incra_indices_basicos_2013"
    assert len(manifest["mf_fallbacks"]) == 4
