"""ETL do ZARC (Tábua de Risco 2026/2027 + fallback 2025/2026 + Perenes/Olerícolas/Sem Safra).

Fonte oficial (CC-BY):
- MAPA Dados Abertos — API CKAN ``package_show`` do conjunto
  ``tabua-de-risco-zoneamento-agricola-de-risco-climatico`` (URLs resolvidas dinamicamente
  pelo nome do recurso; nenhum UUID hardcoded).

Regras de consolidação:
1. ``Tábua de risco - Safra 2026/2027`` (prioridade máxima).
2. ``Tábua de risco - Safra 2025/2026`` apenas para pares ``(geocodigo, Nome_cultura)`` ainda sem
   portaria publicada em ``2026/2027``, preservando ``safra="2025/2026"``.
3. ``Tábua de risco - Perene, Olerícola e Sem Safra``, preservando a safra real normalizada
   (``"PERENE"``, ``"OLERICOLA"``, ``"SEM_SAFRA"``).
4. Não ingere o CSV cartesiano de cultivares (SISZARC, ~1,42 GB).

Codificação compacta (``morton-delta-json-gzip``):
- 36 decêndios em string fixa de 36 dígitos (``"0"``=não indicado, ``"2"``=20%, ``"3"``=30%,
  ``"4"``=40%), deduplicados em tabela ``j`` ordenada lexicograficamente.
- Municípios ``g`` ordenados pela curva Z de Morton dos centróides IBGE (de
  ``municipios-agro.json.gz``), maximizando localidade espacial e compressão gzip.
- ``d`` agrupado por ``(cultura, safra, portaria, manejo, clima, ciclo)`` e subgrupos
  ``(solo, nivel_manejo, produtividade)`` com deltas/RLE compactos.
- Compressão determinística ``gzip.compress(..., compresslevel=9, mtime=0)``.

Requer apenas dependências do extra ``[etl]`` (``httpx`` + stdlib).
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import shutil
import sys
import tempfile
import time
import unicodedata
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

ROOT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_PKG_DATA_DIR = ROOT_DIR / "src" / "campo_br" / "data"
DEFAULT_WEB_ZARC_DIR = ROOT_DIR / "web" / "data" / "zarc"
DEFAULT_MUNICIPIOS_GZ = DEFAULT_PKG_DATA_DIR / "municipios-agro.json.gz"

SCHEMA_VERSION = "1.0.0"
ENCODING_NAME = "morton-delta-json-gzip"
PACKAGE_ID = "tabua-de-risco-zoneamento-agricola-de-risco-climatico"
CKAN_API_URL = f"https://dados.agricultura.gov.br/api/3/action/package_show?id={PACKAGE_ID}"
LICENSE_LABEL = "CC-BY (MAPA — Dados Abertos)"

BROWSER_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

RESOURCE_SAFRA_ATUAL = "Tábua de risco - Safra 2026/2027"
RESOURCE_SAFRA_FALLBACK = "Tábua de risco - Safra 2025/2026"
RESOURCE_PERENE = "Tábua de risco - Perene, Olerícola e Sem Safra"

VALID_UFS: frozenset[str] = frozenset(
    {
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
)

IBGE_PREFIX_TO_UF: dict[int, str] = {
    11: "RO",
    12: "AC",
    13: "AM",
    14: "RR",
    15: "PA",
    16: "AP",
    17: "TO",
    21: "MA",
    22: "PI",
    23: "CE",
    24: "RN",
    25: "PB",
    26: "PE",
    27: "AL",
    28: "SE",
    29: "BA",
    31: "MG",
    32: "ES",
    33: "RJ",
    35: "SP",
    41: "PR",
    42: "SC",
    43: "RS",
    50: "MS",
    51: "MT",
    52: "GO",
    53: "DF",
}

DEC_VALUE_MAP: dict[str, str] = {
    "0": "0",
    "20": "2",
    "30": "3",
    "40": "4",
}

SOLO_META: dict[str, tuple[str, str]] = {
    "1": ("Tipo 1 (Arenoso — legado)", "legado"),
    "2": ("Tipo 2 (Médio — legado)", "legado"),
    "3": ("Tipo 3 (Argiloso — legado)", "legado"),
    "11": ("AD1 (IN SPA/MAPA nº 1/2022)", "ad"),
    "12": ("AD2 (IN SPA/MAPA nº 1/2022)", "ad"),
    "13": ("AD3 (IN SPA/MAPA nº 1/2022)", "ad"),
    "14": ("AD4 (IN SPA/MAPA nº 1/2022)", "ad"),
    "15": ("AD5 (IN SPA/MAPA nº 1/2022)", "ad"),
    "16": ("AD6 (IN SPA/MAPA nº 1/2022)", "ad"),
}

ALL_ZERO_DECENDIOS = "0" * 36
DEFAULT_MAX_UF_BYTES = 500 * 1024
DEFAULT_MAX_TOTAL_BYTES = 8 * 1024 * 1024

REQUIRED_COLUMNS = (
    "Nome_cultura",
    "SafraIni",
    "SafraFin",
    "Cod_Ciclo",
    "Cod_Solo",
    "geocodigo",
    "UF",
    "Cod_Clima",
    "Nome_Clima",
    "Cod_Outros_Manejos",
    "Nome_Outros_Manejos",
    "Produtividade",
    "Cod_NM",
    "Portaria",
    *(f"dec{i}" for i in range(1, 37)),
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalize_spaces(value: str) -> str:
    return " ".join(value.replace("\xa0", " ").split())


def normalize_safra_label(safra_ini: str, safra_fin: str) -> str:
    ini = normalize_spaces(safra_ini)
    fin = normalize_spaces(safra_fin)
    if ini.isdigit() and fin.isdigit():
        return f"{ini}/{fin}"
    upper = fin.upper()
    decomposed = unicodedata.normalize("NFKD", upper)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return ascii_only.replace(" ", "_")


def solo_descriptor(code: str) -> dict[str, str]:
    label, system = SOLO_META.get(code, (f"Solo código {code}", "outro"))
    return {"code": code, "label": label, "system": system}


def morton_key(lat: float, lon: float, bits: int = 10) -> int:
    x = max(0, min((1 << bits) - 1, int((lon + 75.0) * 10)))
    y = max(0, min((1 << bits) - 1, int((lat + 35.0) * 10)))
    z = 0
    for i in range(bits):
        z |= (((x >> i) & 1) << (2 * i)) | (((y >> i) & 1) << (2 * i + 1))
    return z


def load_muni_centroids(municipios_gz_path: Path) -> dict[int, tuple[float, float]]:
    if not municipios_gz_path.is_file():
        return {}
    payload: dict[str, Any] = json.loads(
        gzip.decompress(municipios_gz_path.read_bytes()).decode("utf-8")
    )
    cols: list[str] = payload["columns"]
    data: list[list[Any]] = payload["data"]
    scale = float(payload["units"]["lat_lon_scale"])
    i_code = cols.index("code_muni")
    i_lat = cols.index("lat")
    i_lon = cols.index("lon")
    return {
        int(code): (int(lat) / scale, int(lon) / scale)
        for code, lat, lon in zip(data[i_code], data[i_lat], data[i_lon], strict=True)
    }


def encode_delta_rle_str(sorted_indices: list[int]) -> str:
    """Codifica índices ordenados únicos como deltas com RLE opcional (``gap`` ou ``gap.len``)."""
    parts: list[str] = []
    i = 0
    n = len(sorted_indices)
    prev = 0
    while i < n:
        start = sorted_indices[i]
        j = i + 1
        while j < n and sorted_indices[j] == sorted_indices[j - 1] + 1:
            j += 1
        run_len = j - i
        gap = start - prev
        parts.append(f"{gap}" if run_len == 1 else f"{gap}.{run_len}")
        prev = sorted_indices[j - 1]
        i = j
    return ",".join(parts)


def resolve_ckan_resources(client: httpx.Client) -> dict[str, dict[str, Any]]:
    """Resolve dinamicamente metadados/URLs dos 3 recursos necessários via CKAN API."""
    resp = client.get(CKAN_API_URL)
    resp.raise_for_status()
    body: dict[str, Any] = resp.json()
    if not body.get("success"):
        raise RuntimeError(f"CKAN API retornou success=False para {PACKAGE_ID}.")
    resources: list[dict[str, Any]] = body["result"]["resources"]
    wanted = {RESOURCE_SAFRA_ATUAL, RESOURCE_SAFRA_FALLBACK, RESOURCE_PERENE}
    found: dict[str, dict[str, Any]] = {}
    for res in resources:
        name = normalize_spaces(str(res.get("name") or ""))
        if name in wanted:
            url = str(res.get("url") or "").strip()
            if not url.startswith("https://"):
                raise ValueError(f"URL inválida retornada pela CKAN API para {name!r}: {url!r}")
            found[name] = {
                "name": name,
                "url": url,
                "last_modified": res.get("last_modified"),
                "format": str(res.get("format") or "").upper(),
            }
    missing = wanted - set(found)
    if missing:
        available = sorted(str(r.get("name") or "") for r in resources)
        raise RuntimeError(
            f"Recursos obrigatórios ausentes na CKAN API: {sorted(missing)}. "
            f"Disponíveis: {available}."
        )
    return found


def download_csv(
    client: httpx.Client,
    url: str,
    dest_path: Path,
    *,
    attempts: int = 3,
) -> tuple[int, str]:
    """Baixa CSV em streaming para ``dest_path`` e retorna ``(size_bytes, sha256)``."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    last_err: Exception | None = None
    for attempt in range(1, attempts + 1):
        tmp_path = dest_path.with_suffix(dest_path.suffix + ".part")
        try:
            digest = hashlib.sha256()
            size = 0
            with client.stream("GET", url) as resp:
                resp.raise_for_status()
                with tmp_path.open("wb") as out:
                    for chunk in resp.iter_bytes(chunk_size=256 * 1024):
                        out.write(chunk)
                        digest.update(chunk)
                        size += len(chunk)
            if size < 1024:
                raise RuntimeError(f"Arquivo baixado suspeitamente pequeno ({size} bytes): {url}")
            tmp_path.replace(dest_path)
            return size, digest.hexdigest()
        except Exception as exc:
            last_err = exc
            if tmp_path.exists():
                tmp_path.unlink()
            if attempt < attempts:
                time.sleep(2.0 * attempt)
    raise RuntimeError(f"Falha ao baixar {url} após {attempts} tentativa(s): {last_err}")


def _encode_decendios(raw_values: list[str]) -> tuple[str, int]:
    """Converte 36 valores CSV (``0/20/30/40`` ou vazio) em string de 36 dígitos."""
    digits: list[str] = []
    empty_count = 0
    for val in raw_values:
        cleaned = val.strip()
        if not cleaned:
            digits.append("0")
            empty_count += 1
        elif cleaned in DEC_VALUE_MAP:
            digits.append(DEC_VALUE_MAP[cleaned])
        else:
            raise ValueError(f"Valor de decêndio inesperado no CSV ZARC: {val!r}.")
    return "".join(digits), empty_count


def _build_col_index(header: list[str], csv_path: Path) -> dict[str, int]:
    cleaned = [normalize_spaces(col.lstrip("\ufeff")) for col in header]
    idx = {name: i for i, name in enumerate(cleaned)}
    missing = [col for col in REQUIRED_COLUMNS if col not in idx]
    if missing:
        raise ValueError(f"Colunas obrigatórias ausentes em {csv_path}: {missing}.")
    return idx


def ingest_csv(
    csv_path: Path,
    *,
    role: str,
    uf_buckets: dict[str, list[tuple[int, str, str, str, str, str, str, str, str, str, str]]],
    uf_manejo_labels: dict[str, dict[str, str]],
    uf_clima_labels: dict[str, dict[str, str]],
    seen_2026_pairs: set[tuple[int, str]],
    skip_pairs: set[tuple[int, str]] | None = None,
    record_pairs: bool = False,
    forced_safra: str | None = None,
) -> dict[str, int]:
    """Lê um CSV do ZARC via ``csv.reader`` e popula os buckets estaduais."""
    raw_rows = 0
    ingested_rows = 0
    skipped_all_zero = 0
    skipped_shadowed = 0
    skipped_uf_mismatch = 0
    empty_dec_cells = 0

    with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.reader(fh, delimiter=";")
        try:
            header = next(reader)
        except StopIteration as exc:
            raise ValueError(f"CSV vazio: {csv_path}") from exc

        col = _build_col_index(header, csv_path)
        i_cult = col["Nome_cultura"]
        i_sini = col["SafraIni"]
        i_sfin = col["SafraFin"]
        i_ciclo = col["Cod_Ciclo"]
        i_solo = col["Cod_Solo"]
        i_geo = col["geocodigo"]
        i_uf = col["UF"]
        i_clima = col["Cod_Clima"]
        i_clima_nome = col["Nome_Clima"]
        i_manejo = col["Cod_Outros_Manejos"]
        i_manejo_nome = col["Nome_Outros_Manejos"]
        i_prod = col["Produtividade"]
        i_nm = col["Cod_NM"]
        i_port = col["Portaria"]
        dec_indices = [col[f"dec{i}"] for i in range(1, 37)]
        min_len = max(col.values()) + 1

        for row in reader:
            if not row:
                continue
            raw_rows += 1
            if len(row) < min_len:
                raise ValueError(
                    f"Linha {raw_rows + 1} truncada em {csv_path}: "
                    f"{len(row)} colunas (esperado >= {min_len})."
                )
            geo_raw = row[i_geo].strip()
            if not (len(geo_raw) == 7 and geo_raw.isdigit()):
                raise ValueError(
                    f"geocodigo inválido em {csv_path} linha {raw_rows + 1}: {geo_raw!r}"
                )
            geo = int(geo_raw)
            uf = row[i_uf].strip().upper()
            if uf not in VALID_UFS:
                raise ValueError(f"UF inválida em {csv_path} linha {raw_rows + 1}: {uf!r}")
            expected_uf = IBGE_PREFIX_TO_UF.get(geo // 100000)
            if expected_uf != uf:
                skipped_uf_mismatch += 1
                continue

            cult = normalize_spaces(row[i_cult])
            if not cult:
                raise ValueError(f"Nome_cultura vazio em {csv_path} linha {raw_rows + 1}")

            if record_pairs:
                seen_2026_pairs.add((geo, cult))
            if skip_pairs is not None and (geo, cult) in skip_pairs:
                skipped_shadowed += 1
                continue

            decs, empty_cells = _encode_decendios([row[k] for k in dec_indices])
            empty_dec_cells += empty_cells
            if decs == ALL_ZERO_DECENDIOS:
                skipped_all_zero += 1
                continue

            safra = forced_safra or normalize_safra_label(row[i_sini], row[i_sfin])
            ciclo = normalize_spaces(row[i_ciclo])
            solo = normalize_spaces(row[i_solo])
            manejo = normalize_spaces(row[i_manejo])
            manejo_nome = normalize_spaces(row[i_manejo_nome]) or f"Manejo {manejo}"
            clima = normalize_spaces(row[i_clima])
            clima_nome = normalize_spaces(row[i_clima_nome]) or f"Clima {clima}"
            port = normalize_spaces(row[i_port])

            nm_raw = normalize_spaces(row[i_nm])
            nm = "" if nm_raw in ("", "0") else nm_raw
            prod_raw = normalize_spaces(row[i_prod])
            prod = "" if prod_raw in ("", "0") else prod_raw

            uf_manejo_labels[uf].setdefault(manejo, manejo_nome)
            uf_clima_labels[uf].setdefault(clima, clima_nome)
            uf_buckets[uf].append(
                (geo, cult, safra, port, manejo, clima, ciclo, solo, nm, prod, decs)
            )
            ingested_rows += 1

    print(
        f"[{role}] raw={raw_rows:,} ingested={ingested_rows:,} "
        f"all_zero={skipped_all_zero:,} shadowed={skipped_shadowed:,} "
        f"uf_mismatch={skipped_uf_mismatch:,} empty_dec_cells={empty_dec_cells:,}",
        flush=True,
    )
    return {
        "raw_rows": raw_rows,
        "ingested_rows": ingested_rows,
        "skipped_all_zero_rows": skipped_all_zero,
        "skipped_shadowed_rows": skipped_shadowed,
        "skipped_uf_mismatch_rows": skipped_uf_mismatch,
        "empty_dec_cells": empty_dec_cells,
    }


def build_uf_shard(
    uf: str,
    rows: list[tuple[int, str, str, str, str, str, str, str, str, str, str]],
    *,
    manejo_labels: dict[str, str],
    clima_labels: dict[str, str],
    centroids: dict[int, tuple[float, float]],
) -> tuple[bytes, int, dict[str, Any]]:
    """Serializa e compacta deterministicamente o shard estadual em ``morton-delta-json-gzip``."""
    geos_ibge = sorted({r[0] for r in rows})
    geos = sorted(
        geos_ibge,
        key=lambda g: (morton_key(*centroids.get(g, (0.0, 0.0))), g),
    )
    culturas = sorted({r[1] for r in rows})
    safras = sorted({r[2] for r in rows})
    portarias = sorted({r[3] for r in rows})
    manejos = sorted({r[4] for r in rows})
    climas = sorted({r[5] for r in rows})
    ciclos = sorted({r[6] for r in rows})
    solos = sorted({r[7] for r in rows}, key=lambda s: (int(s) if s.isdigit() else 999, s))
    nms = sorted({r[8] for r in rows})
    prods = sorted({r[9] for r in rows})
    janelas = sorted({r[10] for r in rows})

    d_g = {v: i for i, v in enumerate(geos)}
    d_c = {v: i for i, v in enumerate(culturas)}
    d_sa = {v: i for i, v in enumerate(safras)}
    d_p = {v: i for i, v in enumerate(portarias)}
    d_m = {v: i for i, v in enumerate(manejos)}
    d_cl = {v: i for i, v in enumerate(climas)}
    d_ci = {v: i for i, v in enumerate(ciclos)}
    d_s = {v: i for i, v in enumerate(solos)}
    d_nm = {v: i for i, v in enumerate(nms)}
    d_pr = {v: i for i, v in enumerate(prods)}
    d_j = {v: i for i, v in enumerate(janelas)}

    # Deduplica linhas exatamente idênticas mantendo conflitos legítimos de janelas.
    inv: dict[
        tuple[int, int, int, int, int, int, int, int, int],
        dict[int, set[int]],
    ] = defaultdict(lambda: defaultdict(set))
    safra_counts: Counter[str] = Counter()

    for geo, cult, safra, port, manejo, clima, ciclo, solo, nm, prod, decs in rows:
        hk = (
            d_c[cult],
            d_sa[safra],
            d_p[port],
            d_m[manejo],
            d_cl[clima],
            d_ci[ciclo],
            d_s[solo],
            d_nm[nm],
            d_pr[prod],
        )
        g_idx = d_g[geo]
        j_idx = d_j[decs]
        if g_idx not in inv[hk][j_idx]:
            inv[hk][j_idx].add(g_idx)
            safra_counts[safra] += 1

    nested: dict[tuple[int, int, int, int, int, int], list[list[Any]]] = defaultdict(list)
    effective_rows = 0
    for hk in sorted(inv):
        jmap = inv[hk]
        prev_j = 0
        parts: list[str] = []
        for j_idx in sorted(jmap):
            sorted_geos = sorted(jmap[j_idx])
            effective_rows += len(sorted_geos)
            parts.append(f"{j_idx - prev_j}:{encode_delta_rle_str(sorted_geos)}")
            prev_j = j_idx
        nested[hk[:6]].append([hk[6], hk[7], hk[8], "|".join(parts)])

    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "encoding": ENCODING_NAME,
        "uf": uf,
        "row_count": effective_rows,
        "decendios_legend": {
            "0": "nao_indicado",
            "2": "20%",
            "3": "30%",
            "4": "40%",
        },
        "g": geos,
        "culturas": culturas,
        "safras": safras,
        "portarias": portarias,
        "manejos": [{"code": m, "label": manejo_labels.get(m, f"Manejo {m}")} for m in manejos],
        "climas": [{"code": cl, "label": clima_labels.get(cl, f"Clima {cl}")} for cl in climas],
        "ciclos": ciclos,
        "solos": [solo_descriptor(s) for s in solos],
        "niveis_manejo": nms,
        "produtividades": prods,
        "j": janelas,
        "d": [[*group_key, entries] for group_key, entries in sorted(nested.items())],
    }

    raw_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    gz_bytes = gzip.compress(raw_json, compresslevel=9, mtime=0)
    filename = f"zarc-{uf}.json.gz"
    meta: dict[str, Any] = {
        "uf": uf,
        "filename": filename,
        "size_bytes": len(gz_bytes),
        "uncompressed_size_bytes": len(raw_json),
        "sha256": sha256_bytes(gz_bytes),
        "row_count": effective_rows,
        "municipios_count": len(geos),
        "culturas_count": len(culturas),
        "janelas_count": len(janelas),
        "safra_counts": dict(sorted(safra_counts.items())),
    }
    return gz_bytes, len(raw_json), meta


def _resolve_local_source_csv(
    cache_dir: Path | None,
    filename: str,
    client: httpx.Client,
    url: str,
    tmp_dir: Path,
) -> tuple[Path, int, str]:
    if cache_dir is not None:
        candidate = cache_dir / filename
        if candidate.is_file() and candidate.stat().st_size > 1024:
            print(f"Reutilizando cache local {candidate}...", flush=True)
            return candidate, candidate.stat().st_size, sha256_file(candidate)
        print(f"Baixando {url} -> {candidate}...", flush=True)
        size, digest = download_csv(client, url, candidate)
        return candidate, size, digest
    dest = tmp_dir / filename
    print(f"Baixando {url}...", flush=True)
    size, digest = download_csv(client, url, dest)
    return dest, size, digest


def run_etl(
    *,
    cache_dir: Path | None,
    web_zarc_dir: Path,
    pkg_data_dir: Path,
    municipios_gz: Path,
    release_tag: str,
    generated_at: str | None,
    max_uf_bytes: int,
    max_total_bytes: int,
    write_outputs: bool = True,
) -> dict[str, Any]:
    centroids = load_muni_centroids(municipios_gz)
    if len(centroids) < 5500:
        raise RuntimeError(
            f"Base de centróides municipais insuficiente ({len(centroids)} registros): "
            f"{municipios_gz}"
        )

    source_specs = (
        ("safra_atual", RESOURCE_SAFRA_ATUAL, "2026_2027.csv", "2026/2027"),
        ("safra_fallback", RESOURCE_SAFRA_FALLBACK, "2025_2026.csv", "2025/2026"),
        ("perene_olericola_sem_safra", RESOURCE_PERENE, "perene.csv", None),
    )

    with tempfile.TemporaryDirectory(prefix="campo_br_zarc_") as tmp:
        tmp_dir = Path(tmp)
        with httpx.Client(
            headers={"User-Agent": BROWSER_USER_AGENT},
            follow_redirects=True,
            timeout=180.0,
        ) as client:
            print(f"Consultando CKAN API: {CKAN_API_URL}", flush=True)
            ckan_resources = resolve_ckan_resources(client)
            resolved_sources: list[dict[str, Any]] = []
            local_paths: dict[str, Path] = {}
            for role, name, cache_name, forced_safra in source_specs:
                res_meta = ckan_resources[name]
                csv_path, size_bytes, digest = _resolve_local_source_csv(
                    cache_dir, cache_name, client, res_meta["url"], tmp_dir
                )
                local_paths[role] = csv_path
                resolved_sources.append(
                    {
                        "role": role,
                        "name": name,
                        "url": res_meta["url"],
                        "last_modified": res_meta.get("last_modified"),
                        "size_bytes": size_bytes,
                        "sha256": digest,
                        "forced_safra": forced_safra,
                    }
                )

        uf_buckets: dict[
            str, list[tuple[int, str, str, str, str, str, str, str, str, str, str]]
        ] = defaultdict(list)
        uf_manejo_labels: dict[str, dict[str, str]] = defaultdict(dict)
        uf_clima_labels: dict[str, dict[str, str]] = defaultdict(dict)
        seen_2026_pairs: set[tuple[int, str]] = set()

        for src in resolved_sources:
            role = src["role"]
            stats = ingest_csv(
                local_paths[role],
                role=role,
                uf_buckets=uf_buckets,
                uf_manejo_labels=uf_manejo_labels,
                uf_clima_labels=uf_clima_labels,
                seen_2026_pairs=seen_2026_pairs,
                skip_pairs=seen_2026_pairs if role == "safra_fallback" else None,
                record_pairs=(role == "safra_atual"),
                forced_safra=src.pop("forced_safra"),
            )
            src.update(stats)

    if set(uf_buckets) != VALID_UFS:
        missing_ufs = sorted(VALID_UFS - set(uf_buckets))
        raise RuntimeError(f"UFs ausentes nos dados ZARC: {missing_ufs}")

    print("Construindo e comprimindo 27 shards estaduais (morton-delta-json-gzip)...", flush=True)
    shards: dict[str, bytes] = {}
    ufs_meta: dict[str, dict[str, Any]] = {}
    total_rows = 0
    total_size = 0
    total_uncompressed = 0
    total_safra_counts: Counter[str] = Counter()
    oversized_ufs: list[str] = []

    for uf in sorted(VALID_UFS):
        gz_bytes, raw_len, meta = build_uf_shard(
            uf,
            uf_buckets[uf],
            manejo_labels=uf_manejo_labels[uf],
            clima_labels=uf_clima_labels[uf],
            centroids=centroids,
        )
        shards[uf] = gz_bytes
        ufs_meta[uf] = meta
        total_rows += meta["row_count"]
        total_size += meta["size_bytes"]
        total_uncompressed += raw_len
        total_safra_counts.update(meta["safra_counts"])
        if meta["size_bytes"] > max_uf_bytes:
            oversized_ufs.append(f"{uf}={meta['size_bytes'] / 1024:.1f}KB")
        print(
            f"  {uf}: {meta['row_count']:7,} linhas | "
            f"{meta['size_bytes'] / 1024:6.1f} KB gz ({raw_len / 1024:7.1f} KB raw) | "
            f"{meta['janelas_count']:5,} janelas",
            flush=True,
        )

    print(
        f"TOTAL: {total_rows:,} linhas | {total_size / (1024 * 1024):.3f} MB gz "
        f"({total_uncompressed / (1024 * 1024):.2f} MB raw)",
        flush=True,
    )

    if oversized_ufs or total_size > max_total_bytes:
        total_mb = total_size / (1024 * 1024)
        limit_mb = max_total_bytes / (1024 * 1024)
        raise RuntimeError(
            "Orçamento de tamanho ZARC excedido: "
            f"total={total_mb:.3f}MB (limite={limit_mb:.1f}MB), "
            f"UFs > {max_uf_bytes / 1024:.0f}KB: {oversized_ufs}."
        )

    ts = generated_at or datetime.now(UTC).isoformat().replace("+00:00", "Z")
    manifest: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "encoding": ENCODING_NAME,
        "generated_at": ts,
        "release_tag": release_tag,
        "source_package_id": PACKAGE_ID,
        "ckan_api_url": CKAN_API_URL,
        "license": LICENSE_LABEL,
        "sources": resolved_sources,
        "total_ufs": len(ufs_meta),
        "total_rows": total_rows,
        "total_size_bytes": total_size,
        "total_uncompressed_size_bytes": total_uncompressed,
        "safra_counts": dict(sorted(total_safra_counts.items())),
        "ufs": ufs_meta,
        "notes": [
            (
                "36 decêndios codificados em string fixa de 36 dígitos "
                "('0'=não indicado, '2'=20%, '3'=30%, '4'=40%)."
            ),
            (
                "Linhas 100% zero ('0'*36) são omitidas e contabilizadas em "
                "sources[].skipped_all_zero_rows."
            ),
            (
                "Safra 2025/2026 usada exclusivamente como fallback para pares "
                "(geocodigo, Nome_cultura) ainda sem portaria 2026/2027, "
                "preservando safra='2025/2026'."
            ),
            "Cod_Solo suporta classes legadas (1/2/3) e AD1..AD6 (11..16, IN SPA/MAPA nº 1/2022).",
            "Cod_NM (1..4) e Produtividade são preservados quando informados pelo MAPA.",
            (
                "Linhas com divergência entre a coluna UF e o prefixo IBGE de 2 dígitos de "
                "geocodigo são descartadas e contabilizadas em sources[].skipped_uf_mismatch_rows."
            ),
            (
                "Linhas exatamente duplicadas (mesmo município, cultura, safra, portaria, manejo, "
                "clima, ciclo, solo, NM, produtividade e 36 decêndios) em "
                "perene_olericola_sem_safra são deduplicadas preservando conflitos legítimos "
                "de janela."
            ),
            "CSV cartesiano de cultivares SISZARC (1,42 GB) é intencionalmente excluído na v0.1.",
        ],
    }

    if write_outputs:
        web_zarc_dir.mkdir(parents=True, exist_ok=True)
        pkg_data_dir.mkdir(parents=True, exist_ok=True)
        for uf, gz_bytes in shards.items():
            (web_zarc_dir / f"zarc-{uf}.json.gz").write_bytes(gz_bytes)
        manifest_text = json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        web_manifest = web_zarc_dir / "zarc-manifest.json"
        web_manifest.write_text(manifest_text, encoding="utf-8")
        shutil.copy2(web_manifest, pkg_data_dir / "zarc-manifest.json")
        print(
            f"Artefatos escritos em {web_zarc_dir} e {pkg_data_dir / 'zarc-manifest.json'}.",
            flush=True,
        )

    return manifest


def _default_release_tag() -> str:
    now = datetime.now(UTC)
    return f"data-zarc-{now.year}.{now.month:02d}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ETL ZARC 2026/2027 em 27 shards .json.gz")
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=None,
        help="Diretório opcional para cache local dos CSVs brutos do MAPA.",
    )
    parser.add_argument(
        "--web-zarc-dir",
        type=Path,
        default=DEFAULT_WEB_ZARC_DIR,
        help="Diretório de saída dos 27 shards e manifesto web.",
    )
    parser.add_argument(
        "--pkg-data-dir",
        type=Path,
        default=DEFAULT_PKG_DATA_DIR,
        help="Diretório de saída do zarc-manifest.json do pacote Python.",
    )
    parser.add_argument(
        "--municipios-gz",
        type=Path,
        default=DEFAULT_MUNICIPIOS_GZ,
        help="Caminho para municipios-agro.json.gz (usado na ordenação Morton).",
    )
    parser.add_argument(
        "--release-tag",
        type=str,
        default=_default_release_tag(),
        help="Tag GitHub Release registrada em zarc-manifest.json.",
    )
    parser.add_argument(
        "--generated-at",
        type=str,
        default=None,
        help="Timestamp ISO-8601 UTC opcional para builds determinísticos.",
    )
    parser.add_argument(
        "--max-uf-bytes",
        type=int,
        default=DEFAULT_MAX_UF_BYTES,
        help="Limite máximo em bytes por shard estadual.",
    )
    parser.add_argument(
        "--max-total-bytes",
        type=int,
        default=DEFAULT_MAX_TOTAL_BYTES,
        help="Limite máximo em bytes para a soma dos 27 shards.",
    )
    args = parser.parse_args(argv)
    run_etl(
        cache_dir=args.cache_dir,
        web_zarc_dir=args.web_zarc_dir,
        pkg_data_dir=args.pkg_data_dir,
        municipios_gz=args.municipios_gz,
        release_tag=args.release_tag,
        generated_at=args.generated_at,
        max_uf_bytes=args.max_uf_bytes,
        max_total_bytes=args.max_total_bytes,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
