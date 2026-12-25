"""Testes do catálogo e dos 27 shards estaduais reais do ZARC 2026/2027."""

from __future__ import annotations

import ast
import hashlib
import shutil
from pathlib import Path

import pytest
from pydantic import ValidationError

from campo_br.catalog import (
    ZARC_MANIFEST_FILENAME,
    ZarcManifest,
    ZarcRow,
    decode_decendios,
    download_zarc_ufs,
    get_zarc_manifest,
    load_zarc_uf,
    query_zarc,
)
from campo_br.catalog.zarc import _uf_from_code_muni

ROOT_DIR = Path(__file__).resolve().parents[1]
ZARC_MODULE_FILE = ROOT_DIR / "src" / "campo_br" / "catalog" / "zarc.py"
PKG_DATA_DIR = ROOT_DIR / "src" / "campo_br" / "data"
WEB_ZARC_DIR = ROOT_DIR / "web" / "data" / "zarc"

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

ALL_27_UFS = {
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
}


def test_zarc_module_has_no_heavy_imports() -> None:
    tree = ast.parse(ZARC_MODULE_FILE.read_text(encoding="utf-8"), filename=str(ZARC_MODULE_FILE))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert imported.isdisjoint(FORBIDDEN_HEAVY_IMPORTS), (
        f"Imports pesados proibidos em zarc.py: {sorted(imported & FORBIDDEN_HEAVY_IMPORTS)}"
    )


def test_decode_decendios_valid_and_invalid() -> None:
    encoded = "000000000022334400000000000000000000"
    decoded = decode_decendios(encoded)
    assert len(decoded) == 36
    assert decoded[:10] == (0,) * 10
    assert decoded[10:16] == (20, 20, 30, 30, 40, 40)
    assert decoded[16:] == (0,) * 20

    with pytest.raises(ValueError, match="36 dígitos"):
        decode_decendios("0234")
    with pytest.raises(ValueError, match="inválido"):
        decode_decendios("1" + "0" * 35)


def test_manifest_sync_27_ufs_sha256_and_size_budget() -> None:
    pkg_manifest_path = PKG_DATA_DIR / ZARC_MANIFEST_FILENAME
    web_manifest_path = WEB_ZARC_DIR / ZARC_MANIFEST_FILENAME
    assert pkg_manifest_path.is_file()
    assert web_manifest_path.is_file()
    assert pkg_manifest_path.read_bytes() == web_manifest_path.read_bytes()

    manifest = get_zarc_manifest()
    assert isinstance(manifest, ZarcManifest)
    assert manifest.total_ufs == 27
    assert set(manifest.ufs) == ALL_27_UFS
    assert manifest.release_tag.startswith("data-zarc-")
    assert manifest.encoding == "morton-delta-json-gzip"
    assert len(manifest.sources) == 3

    # Orçamento de tamanho: meta < 400 KB/UF (hard cap 500 KB) e <= 8 MB total.
    assert manifest.total_size_bytes <= 8 * 1024 * 1024
    computed_total_size = 0
    computed_total_rows = 0
    for uf, entry in manifest.ufs.items():
        shard_path = WEB_ZARC_DIR / entry.filename
        assert shard_path.is_file(), f"Shard ausente para {uf}: {shard_path}"
        gz_bytes = shard_path.read_bytes()
        assert len(gz_bytes) == entry.size_bytes
        assert len(gz_bytes) <= 500 * 1024, f"Shard {uf} excedeu 500 KB: {len(gz_bytes)}"
        assert hashlib.sha256(gz_bytes).hexdigest() == entry.sha256
        assert sum(entry.safra_counts.values()) == entry.row_count
        computed_total_size += len(gz_bytes)
        computed_total_rows += entry.row_count

    assert computed_total_size == manifest.total_size_bytes
    assert computed_total_rows == manifest.total_rows
    assert sum(manifest.safra_counts.values()) == manifest.total_rows
    assert "2026/2027" in manifest.safra_counts
    assert "2025/2026" in manifest.safra_counts
    assert "PERENE" in manifest.safra_counts
    assert "OLERICOLA" in manifest.safra_counts
    assert "SEM_SAFRA" in manifest.safra_counts

    # O wheel Python NÃO deve embarcar os 27 shards, apenas o manifesto.
    assert list(PKG_DATA_DIR.glob("zarc-*.json.gz")) == []


def test_solos_ad1_to_ad6_and_legacy_1_2_3_present() -> None:
    mt_shard = load_zarc_uf("MT", local_dir=WEB_ZARC_DIR, offline=True)
    solo_codes = {s["code"]: s for s in mt_shard["solos"]}
    assert {"1", "2", "3", "11", "12", "13", "14", "15", "16"}.issubset(solo_codes)
    for legacy in ("1", "2", "3"):
        assert solo_codes[legacy]["system"] == "legado"
        assert f"Tipo {legacy}" in solo_codes[legacy]["label"]
    for idx, ad_code in enumerate(("11", "12", "13", "14", "15", "16"), start=1):
        assert solo_codes[ad_code]["system"] == "ad"
        assert f"AD{idx}" in solo_codes[ad_code]["label"]
        assert "1/2022" in solo_codes[ad_code]["label"]


def test_all_27_ufs_geocodigo_prefix_matches_uf() -> None:
    manifest = get_zarc_manifest()
    assert manifest.ufs["RN"].municipios_count == 167
    for uf in sorted(ALL_27_UFS):
        shard = load_zarc_uf(uf, local_dir=WEB_ZARC_DIR, offline=True)
        geos: list[int] = shard["g"]
        assert len(geos) == manifest.ufs[uf].municipios_count
        for code in geos:
            assert _uf_from_code_muni(code) == uf, (
                f"Município {code} com prefixo IBGE incompatível com shard {uf}."
            )


def test_safra_2025_2026_fallback_preserved_without_duplicating_2026_2027() -> None:
    manifest = get_zarc_manifest()
    # Em MA, Girassol tem fallback em 2025/2026 (verificado nos dados oficiais do MAPA).
    assert manifest.ufs["MA"].safra_counts.get("2025/2026", 0) > 0

    # Nenhum par (code_muni, cultura) pode coexistir em 2025/2026 e 2026/2027 em nenhuma UF.
    total_fallback_pairs = 0
    for uf in sorted(ALL_27_UFS):
        shard = load_zarc_uf(uf, local_dir=WEB_ZARC_DIR, offline=True)
        safras: list[str] = shard["safras"]
        if "2025/2026" not in safras:
            continue
        assert "2026/2027" in safras
        geos: list[int] = shard["g"]
        culturas: list[str] = shard["culturas"]
        pairs_2026: set[tuple[int, str]] = set()
        pairs_2025: set[tuple[int, str]] = set()
        for group in shard["d"]:
            c_idx, sa_idx, _, _, _, _, entries = group
            safra_val = safras[sa_idx]
            if safra_val not in ("2026/2027", "2025/2026"):
                continue
            cult_val = culturas[c_idx]
            for _, _, _, encoded_map in entries:
                for part in encoded_map.split("|"):
                    _, munis_expr = part.split(":", 1)
                    prev = 0
                    for tok in munis_expr.split(","):
                        if "." in tok:
                            gap_s, len_s = tok.split(".", 1)
                            start = prev + int(gap_s)
                            rlen = int(len_s)
                        else:
                            start = prev + int(tok)
                            rlen = 1
                        end = start + rlen - 1
                        for gi in range(start, end + 1):
                            pair = (geos[gi], cult_val)
                            if safra_val == "2026/2027":
                                pairs_2026.add(pair)
                            else:
                                pairs_2025.add(pair)
                        prev = end

        total_fallback_pairs += len(pairs_2025)
        assert pairs_2026.isdisjoint(pairs_2025), (
            f"UF {uf} contém pares (code_muni, cultura) duplicados entre 2025/2026 e 2026/2027."
        )

    assert total_fallback_pairs > 0


def test_real_agricultural_municipalities_queries() -> None:
    # Sorriso/MT (5107925) — Soja 2026/2027 com AD1..AD6.
    sorriso_soja = query_zarc(
        5107925, "Soja", safra="2026/2027", local_dir=WEB_ZARC_DIR, offline=True
    )
    assert sorriso_soja
    assert all(
        isinstance(r, ZarcRow) and r.uf == "MT" and r.code_muni == 5107925 for r in sorriso_soja
    )
    assert all(len(r.decendios_raw) == 36 and len(r.decendios) == 36 for r in sorriso_soja)
    assert all(set(r.decendios).issubset({0, 20, 30, 40}) for r in sorriso_soja)
    assert all(any(v > 0 for v in r.decendios) for r in sorriso_soja)
    assert any(r.solo_system == "ad" for r in sorriso_soja)

    # Sanidade sazonal da soja em Sorriso/MT: janela ativa em set-dez (dec. 27..36)
    # e zero plantio indicado no período seco / vazio sanitário (dec. 10..24).
    for row in sorriso_soja:
        assert all(v == 0 for v in row.decendios[9:24])
        assert any(v > 0 for v in row.decendios[26:36])

    # Filtro por solo AD4 em Sorriso/MT.
    sorriso_ad4 = query_zarc(
        "5107925",
        "soja",
        solo="AD4",
        safra="2026/2027",
        local_dir=WEB_ZARC_DIR,
        offline=True,
    )
    assert sorriso_ad4
    assert all(r.solo_code == "14" for r in sorriso_ad4)

    # Porto Alegre/RS (4314902) — Soja 2026/2027 com ZARC-NM (NM1..NM4) e AD1..AD6.
    poa_soja_nm2 = query_zarc(
        4314902,
        "soja",
        solo="AD4",
        nivel_manejo="NM2",
        safra="2026/2027",
        local_dir=WEB_ZARC_DIR,
        offline=True,
    )
    assert poa_soja_nm2
    assert all(r.solo_code == "14" and r.nivel_manejo == "2" for r in poa_soja_nm2)

    # Petrolina/PE (2611101) — polo de fruticultura irrigada (Uva / Manga).
    petrolina = query_zarc(2611101, local_dir=WEB_ZARC_DIR, offline=True)
    assert petrolina
    petrolina_culturas = {r.cultura for r in petrolina}
    assert any("Uva" in c for c in petrolina_culturas)
    assert any("Manga" in c for c in petrolina_culturas)

    # Porto Alegre/RS (4314902) — Arroz / Feijão / Soja.
    poa = query_zarc(4314902, safra="2026/2027", local_dir=WEB_ZARC_DIR, offline=True)
    assert poa
    poa_culturas = {r.cultura for r in poa}
    assert "Arroz" in poa_culturas or "Soja" in poa_culturas

    # Ribeirão Preto/SP (3543402) — Cana / Soja / Milho.
    rib = query_zarc(3543402, local_dir=WEB_ZARC_DIR, offline=True)
    assert rib
    rib_culturas = {r.cultura for r in rib}
    assert any("Cana-de-Açúcar" in c for c in rib_culturas)
    assert "Soja" in rib_culturas

    # Imutabilidade Pydantic (StrictOutputModel frozen=True).
    with pytest.raises(ValidationError):
        sorriso_soja[0].ciclo = "99"


def test_rejects_corrupted_sha256_and_wrong_size_before_decompressing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest = get_zarc_manifest()
    df_entry = manifest.ufs["DF"]
    bad_dir = tmp_path / "bad_zarc"
    bad_dir.mkdir()

    # Mesmo tamanho em bytes, mas conteúdo inválido (NÃO é gzip) -> deve falhar por SHA-256!
    corrupted_same_size = b"X" * df_entry.size_bytes
    (bad_dir / df_entry.filename).write_bytes(corrupted_same_size)
    with pytest.raises(ValueError, match="SHA-256 inválido"):
        load_zarc_uf("DF", local_dir=bad_dir, cache_dir=tmp_path / "empty_cache", offline=True)

    # Tamanho divergente -> deve falhar por tamanho antes de descomprimir!
    (bad_dir / df_entry.filename).write_bytes(b"short")
    with pytest.raises(ValueError, match="Tamanho inválido"):
        load_zarc_uf("DF", local_dir=bad_dir, cache_dir=tmp_path / "empty_cache", offline=True)

    # Via env var CAMPO_BR_ZARC_DIR (sem passar local_dir) com cópia válida.
    good_dir = tmp_path / "good_zarc"
    good_dir.mkdir()
    shutil.copy2(WEB_ZARC_DIR / df_entry.filename, good_dir / df_entry.filename)
    monkeypatch.setenv("CAMPO_BR_ZARC_DIR", str(good_dir))
    df_payload = load_zarc_uf("DF", cache_dir=tmp_path / "empty_cache", offline=True)
    assert df_payload["uf"] == "DF"


def test_manifest_validators_reject_newline_traversal_and_mismatch() -> None:
    manifest = get_zarc_manifest()
    data = manifest.model_dump()
    assert any(s.skipped_uf_mismatch_rows == 3 for s in manifest.sources)

    for bad_tag in ("data-zarc-2026.12\n", "data-zarc-../evil", ".hidden", "-dash"):
        bad = dict(data, release_tag=bad_tag)
        with pytest.raises(ValidationError, match="release_tag"):
            ZarcManifest.model_validate(bad)

    bad_filename = dict(data)
    bad_ufs = dict(data["ufs"])
    bad_ufs["DF"] = dict(bad_ufs["DF"], filename="zarc-DF.json.gz\n")
    bad_filename["ufs"] = bad_ufs
    with pytest.raises(ValidationError, match="shard ZARC inválido"):
        ZarcManifest.model_validate(bad_filename)

    bad_sha = dict(data)
    bad_ufs_sha = dict(data["ufs"])
    bad_ufs_sha["DF"] = dict(bad_ufs_sha["DF"], sha256="z" * 64)
    bad_sha["ufs"] = bad_ufs_sha
    with pytest.raises(ValidationError, match="SHA-256 hexadecimal inválido"):
        ZarcManifest.model_validate(bad_sha)

    bad_key = dict(data)
    bad_ufs_key = dict(data["ufs"])
    bad_ufs_key["SP"] = dict(bad_ufs_key["DF"])
    bad_key["ufs"] = bad_ufs_key
    with pytest.raises(ValidationError, match="Chave UF inconsistente"):
        ZarcManifest.model_validate(bad_key)


def test_offline_mode_missing_cache_fails_cleanly_and_download_verifies_sha256(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    empty_cache = tmp_path / "cache"
    monkeypatch.delenv("CAMPO_BR_ZARC_DIR", raising=False)

    # Via argumento explícito offline=True.
    with pytest.raises(FileNotFoundError, match="modo offline"):
        load_zarc_uf("AC", cache_dir=empty_cache, offline=True)

    # Via variável de ambiente CAMPO_BR_OFFLINE=1.
    monkeypatch.setenv("CAMPO_BR_OFFLINE", "1")
    with pytest.raises(FileNotFoundError, match="modo offline"):
        load_zarc_uf("AC", cache_dir=empty_cache)
    monkeypatch.delenv("CAMPO_BR_OFFLINE", raising=False)

    # Download com SHA-256 inválido nunca deve persistir o arquivo em cache.
    def bad_fetcher(_url: str) -> bytes:
        return b"not-valid-shard"

    with pytest.raises(ValueError, match=r"Tamanho inválido|SHA-256 inválido"):
        download_zarc_ufs(["DF"], cache_dir=empty_cache, fetcher=bad_fetcher)
    assert not (empty_cache / "zarc-DF.json.gz").exists()

    # Download com bytes reais válidos grava em cache e permite leitura offline posterior.
    df_bytes = (WEB_ZARC_DIR / "zarc-DF.json.gz").read_bytes()
    seen_urls: list[str] = []

    def good_fetcher(url: str) -> bytes:
        seen_urls.append(url)
        return df_bytes

    saved = download_zarc_ufs(["df"], cache_dir=empty_cache, fetcher=good_fetcher)
    assert saved["DF"].is_file()
    assert seen_urls and seen_urls[0].endswith("/zarc-DF.json.gz")

    cached_rows = query_zarc(5300108, cache_dir=empty_cache, offline=True)
    assert cached_rows
    assert all(r.uf == "DF" and r.code_muni == 5300108 for r in cached_rows)
