"""ETL da Base Municipal Agro (5.573 municípios IBGE) do campo-br.

Fontes oficiais integradas:
- INCRA — Índices Básicos de 2013 por Município (PDF oficial): Módulo Fiscal (ha) e FMP (ha).
- IBGE — Bioma Predominante por Município (2024, CSV).
- IBGE — Municípios da Amazônia Legal (2024, ODS descoberto dinamicamente).
- IBGE — Área de Atuação da SUDENE (2021, ODS descoberto dinamicamente; LC 125/2007 + LC 185/2021).
- IBGE — Semiárido Brasileiro (Situação 2022, XLSX descoberto dinamicamente).
- atlas-risco-br — ``municipalities_br.parquet`` e ``s2id_history_br.parquet`` (SHA-256 verificado).

Requer apenas dependências do extra ``[etl]`` (``httpx``, ``pypdf``, ``openpyxl``, ``duckdb``).
Nenhum módulo em ``src/campo_br/`` importa essas bibliotecas pesadas em runtime.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
import httpx
import openpyxl
from pypdf import PdfReader

ROOT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_PKG_DATA_DIR = ROOT_DIR / "src" / "campo_br" / "data"
DEFAULT_WEB_DATA_DIR = ROOT_DIR / "web" / "data"

MAX_GZIP_BYTES = 250 * 1024
SCHEMA_VERSION = "1.0.0"
USER_AGENT = "campo-br-etl/0.1 (+https://github.com/vstiago/campo-br)"

INCRA_PDF_URL = (
    "https://www.gov.br/incra/pt-br/acesso-a-informacao/"
    "indices_basicos_2013_por_municipio.pdf/@@display-file/file"
)
IBGE_BIOMA_CSV_URL = (
    "https://geoftp.ibge.gov.br/informacoes_ambientais/estudos_ambientais/"
    "biomas/documentos/Bioma_Predominante_por_Municipio_2024.csv"
)
IBGE_AMAZONIA_BASE_URL = (
    "https://geoftp.ibge.gov.br/organizacao_do_territorio/estrutura_territorial/amazonia_legal/"
)
IBGE_SUDENE_BASE_URL = (
    "https://geoftp.ibge.gov.br/organizacao_do_territorio/"
    "estrutura_territorial/area_atuacao_SUDENE/"
)
IBGE_SEMIARIDO_BASE_URL = (
    "https://geoftp.ibge.gov.br/organizacao_do_territorio/"
    "estrutura_territorial/semiarido_brasileiro/"
)
ATLAS_RELEASES_API = "https://api.github.com/repos/vstiago/atlas-risco-br/releases"

COBRADE_SECA = ("14110", "14120")
COBRADE_EXCESSO_HIDRICO = ("12100", "12200", "12300")

MF_SOURCE_INCRA_2013 = "incra_indices_basicos_2013"
BIOMA_SOURCE_IBGE_2024 = "ibge_bioma_predominante_2024"

# Regex para linhas do PDF INCRA em modo layout
# (ex.: "1500107  ABAETETUBA  011  4  70  B2-5  3  75 ...")
_INCRA_LAYOUT_RE = re.compile(
    r"^\s*(\d{7})\s+(.+?)\s+(\d{3})\s+(\d+)\s+"
    r"(\d+(?:[.,]\d+)?)\s+(\S+)\s+(\d+(?:[.,]\d+)?)\s+"
)


@dataclass(frozen=True)
class MfFallbackRecord:
    """Registro explícito e auditável para unidades ausentes no PDF INCRA 2013."""

    mf_ha: Decimal
    fmp_ha: Decimal
    mf_source: str
    note: str


# Tabela explícita de fallback para os únicos 4 registros do atlas-risco-br ausentes no PDF INCRA
# 2013. Nenhum município pós-2013 presente no PDF (Mojuí dos Campos, Pinto Bandeira, Balneário
# Rincão, Pescaria Brava, Paraíso das Águas) precisa de fallback — todos vêm direto do INCRA 2013.
INCRA_MF_FALLBACKS: dict[int, MfFallbackRecord] = {
    5101837: MfFallbackRecord(
        mf_ha=Decimal("90"),
        fmp_ha=Decimal("4"),
        mf_source="incra_parent_municipality_fallback",
        note=(
            "Boa Esperança do Norte/MT: município instalado em 01/01/2025 por desmembramento de "
            "Sorriso (5107925, MF=90 ha, FMP=4 ha) e Nova Ubiratã (5106240, MF=90 ha, FMP=4 ha)."
        ),
    ),
    2605459: MfFallbackRecord(
        mf_ha=Decimal("5"),
        fmp_ha=Decimal("2"),
        mf_source="distrito_estadual_ref_fallback",
        note=(
            "Fernando de Noronha/PE: Distrito Estadual (art. 15 ADCT), ausente na tabela municipal "
            "rural INCRA 2013. Adotado valor referencial mínimo da capital Recife "
            "(2611606, MF=5 ha, FMP=2 ha)."
        ),
    ),
    4300001: MfFallbackRecord(
        mf_ha=Decimal("25"),
        fmp_ha=Decimal("2"),
        mf_source="area_operacional_ibge_fallback",
        note=(
            'Área Operacional "Lagoa Mirim"/RS: corpo hídrico operacional do IBGE sem imóveis '
            "rurais no INCRA. Adotado valor referencial lindeiro de Rio Grande "
            "(4315602, MF=25 ha, FMP=2 ha)."
        ),
    ),
    4300002: MfFallbackRecord(
        mf_ha=Decimal("25"),
        fmp_ha=Decimal("2"),
        mf_source="area_operacional_ibge_fallback",
        note=(
            'Área Operacional "Lagoa dos Patos"/RS: corpo hídrico operacional do IBGE sem imóveis '
            "rurais no INCRA. Adotado valor referencial lindeiro de Rio Grande/São José do Norte "
            "(4315602/4318507, MF=25 ha, FMP=2 ha)."
        ),
    ),
}

# Fallback explícito de bioma para municípios ausentes no CSV IBGE 2024.
BIOMA_FALLBACKS: dict[int, tuple[str, str]] = {
    5101837: (
        "Cerrado",
        "fallback_vizinhos_ibge_2024: transição Cerrado/Amazônia; vizinhos mais próximos "
        "Santa Rita do Trivelato (Cerrado), Paranatinga (Cerrado) e Sorriso (Cerrado); "
        "Nova Ubiratã é Amazônia.",
    ),
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _parse_br_decimal(raw: str) -> Decimal:
    cleaned = raw.strip().replace(".", "").replace(",", ".")
    return Decimal(cleaned)


def _fetch_bytes(
    client: httpx.Client,
    url: str,
    *,
    cache_path: Path | None = None,
    expected_prefix: bytes | None = None,
    attempts: int = 2,
) -> bytes:
    if cache_path is not None and cache_path.is_file():
        data = cache_path.read_bytes()
        if expected_prefix is None or data.startswith(expected_prefix):
            return data

    last_err: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            resp = client.get(url)
            resp.raise_for_status()
            data = resp.content
            if expected_prefix is not None and not data.startswith(expected_prefix):
                raise ValueError(
                    f"Conteúdo inesperado em {url}: esperado prefixo {expected_prefix!r}, "
                    f"recebido {data[:32]!r} (content-type={resp.headers.get('content-type')!r})."
                )
            if cache_path is not None:
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                cache_path.write_bytes(data)
            return data
        except Exception as exc:
            last_err = exc
            if attempt < attempts:
                time.sleep(2.0 * attempt)
    raise RuntimeError(f"Falha ao baixar {url} após {attempts} tentativa(s): {last_err}")


def _extract_links(html: str) -> list[str]:
    links: list[str] = []
    for href in re.findall(r'href="([^"]+)"', html):
        if href.startswith(("?", "/", "http://", "https://")):
            continue
        links.append(href)
    return links


def discover_year_dir_file(
    client: httpx.Client,
    base_url: str,
    preferred_exts: tuple[str, ...] = (".ods", ".xlsx", ".csv"),
) -> str:
    """Descobre dinamicamente o arquivo mais recente em uma árvore ``<base>/<AAAA>/`` do IBGE."""
    resp = client.get(base_url)
    resp.raise_for_status()
    year_dirs = sorted(
        (lk for lk in _extract_links(resp.text) if re.fullmatch(r"\d{4}/", lk)),
        reverse=True,
    )
    if not year_dirs:
        raise RuntimeError(f"Nenhuma pasta anual encontrada em {base_url}.")
    dir_url = base_url + year_dirs[0]
    dir_resp = client.get(dir_url)
    dir_resp.raise_for_status()
    files = _extract_links(dir_resp.text)
    for ext in preferred_exts:
        matches = sorted(f for f in files if f.lower().endswith(ext))
        if matches:
            return dir_url + matches[0]
    raise RuntimeError(f"Nenhum arquivo {preferred_exts} encontrado em {dir_url}: {files}")


def discover_semiarido_file(client: httpx.Client) -> str:
    """Descobre dinamicamente a delimitação mais recente em ``semiarido_brasileiro/`` do IBGE."""
    resp = client.get(IBGE_SEMIARIDO_BASE_URL)
    resp.raise_for_status()
    situacoes = [
        lk for lk in _extract_links(resp.text) if lk.startswith("Situacao_") and lk.endswith("/")
    ]
    if not situacoes:
        raise RuntimeError(f"Nenhuma pasta Situacao_* encontrada em {IBGE_SEMIARIDO_BASE_URL}.")

    def _sort_key(name: str) -> tuple[int, str]:
        years = re.findall(r"(\d{4})", name)
        return (int(years[-1]) if years else 0, name)

    latest = sorted(situacoes, key=_sort_key, reverse=True)[0]
    dir_url = IBGE_SEMIARIDO_BASE_URL + latest
    dir_resp = client.get(dir_url)
    dir_resp.raise_for_status()
    files = _extract_links(dir_resp.text)
    for ext in (".xlsx", ".ods", ".csv"):
        matches = sorted(f for f in files if f.lower().endswith(ext))
        if matches:
            return dir_url + matches[0]
    raise RuntimeError(f"Nenhum arquivo .xlsx/.ods/.csv encontrado em {dir_url}: {files}")


def download_atlas_core(client: httpx.Client, dest_dir: Path) -> tuple[Path, str]:
    """Baixa ``national-core.zip`` da release ``data-v*`` mais recente do ``atlas-risco-br``."""
    headers: dict[str, str] = {"Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    resp = client.get(ATLAS_RELEASES_API, headers=headers)
    resp.raise_for_status()
    releases: list[dict[str, Any]] = resp.json()
    target_tag: str | None = None
    asset_url: str | None = None
    for rel in releases:
        tag = str(rel.get("tag_name") or "")
        if rel.get("draft") or not tag.startswith("data-v"):
            continue
        for asset in rel.get("assets", []):
            if asset.get("name") == "national-core.zip":
                target_tag = tag
                asset_url = str(asset["browser_download_url"])
                break
        if asset_url:
            break
    if not asset_url or not target_tag:
        raise RuntimeError(
            "Nenhuma release data-v* com national-core.zip encontrada em atlas-risco-br."
        )

    zip_bytes = _fetch_bytes(client, asset_url, expected_prefix=b"PK")
    dest_dir.mkdir(parents=True, exist_ok=True)
    needed = {"manifest.json", "municipalities_br.parquet", "s2id_history_br.parquet"}
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        for member in zf.namelist():
            base = Path(member).name
            if base in needed:
                (dest_dir / base).write_bytes(zf.read(member))
    missing = needed - {p.name for p in dest_dir.iterdir()}
    if missing:
        raise RuntimeError(f"national-core.zip incompleto; faltando: {sorted(missing)}.")
    return dest_dir, target_tag


def verify_atlas_manifest(atlas_dir: Path) -> dict[str, Any]:
    """Valida SHA-256 dos parquets consumidos do ``atlas-risco-br`` usando ``manifest.json``."""
    manifest_path = atlas_dir / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Manifesto do atlas-risco-br não encontrado: {manifest_path}")
    manifest: dict[str, Any] = json.loads(manifest_path.read_text(encoding="utf-8"))
    files_meta = manifest.get("files", {})
    for fname in ("municipalities_br.parquet", "s2id_history_br.parquet"):
        fpath = atlas_dir / fname
        if not fpath.is_file():
            raise FileNotFoundError(f"Arquivo do atlas-risco-br não encontrado: {fpath}")
        expected_sha = str(files_meta[fname]["sha256"])
        actual_sha = sha256_file(fpath)
        if actual_sha != expected_sha:
            raise ValueError(
                f"SHA-256 divergente para {fname}: esperado {expected_sha}, obtido {actual_sha}."
            )
    return manifest


def parse_incra_pdf(pdf_bytes: bytes) -> dict[int, tuple[Decimal, Decimal]]:
    """Extrai ``code_muni -> (mf_ha, fmp_ha)`` do PDF oficial de Índices Básicos do INCRA."""
    reader = PdfReader(io.BytesIO(pdf_bytes))
    parsed: dict[int, tuple[Decimal, Decimal]] = {}
    for page in reader.pages:
        text = page.extract_text(extraction_mode="layout") or ""
        for line in text.splitlines():
            m = _INCRA_LAYOUT_RE.match(line)
            if not m:
                continue
            code = int(m.group(1))
            mf_ha = _parse_br_decimal(m.group(5))
            fmp_ha = _parse_br_decimal(m.group(7))
            if mf_ha <= 0 or fmp_ha <= 0:
                raise ValueError(
                    f"Valor não positivo no PDF INCRA para {code}: mf_ha={mf_ha}, fmp_ha={fmp_ha}."
                )
            parsed[code] = (mf_ha, fmp_ha)
    if len(parsed) < 5500:
        raise RuntimeError(
            f"Parsing do PDF INCRA retornou apenas {len(parsed)} municípios (esperado >= 5.500)."
        )
    return parsed


def parse_ibge_bioma_csv(csv_bytes: bytes) -> dict[int, str]:
    """Extrai ``code_muni -> bioma_predominante`` do CSV oficial do IBGE (2024)."""
    text = csv_bytes.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text), delimiter=";")
    result: dict[int, str] = {}
    for row in reader:
        raw_code = (row.get("Geocódigo") or "").strip()
        if raw_code.isdigit() and len(raw_code) == 7:
            bioma = (row.get("Bioma predominante") or "").strip()
            if bioma:
                result[int(raw_code)] = bioma
    if len(result) < 5500:
        raise RuntimeError(
            f"CSV de biomas IBGE retornou apenas {len(result)} municípios (esperado >= 5.500)."
        )
    return result


def parse_ods_ibge_codes(ods_bytes: bytes) -> set[int]:
    """Extrai códigos IBGE de 7 dígitos da primeira coluna de uma planilha ODS (100% stdlib)."""
    ns = {
        "table": "urn:oasis:names:tc:opendocument:xmlns:table:1.0",
        "text": "urn:oasis:names:tc:opendocument:xmlns:text:1.0",
    }
    with zipfile.ZipFile(io.BytesIO(ods_bytes)) as zf:
        root = ET.fromstring(zf.read("content.xml"))
    codes: set[int] = set()
    for tbl in root.findall(".//table:table", ns):
        for tr in tbl.findall("table:table-row", ns):
            tc = tr.find("table:table-cell", ns)
            if tc is None:
                continue
            val = "".join("".join(p.itertext()) for p in tc.findall("text:p", ns)).strip()
            if val.isdigit() and len(val) == 7:
                codes.add(int(val))
    return codes


def parse_xlsx_ibge_codes(xlsx_bytes: bytes) -> set[int]:
    """Extrai códigos IBGE de 7 dígitos da primeira coluna de uma planilha XLSX."""
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes), read_only=True, data_only=True)
    codes: set[int] = set()
    try:
        ws = wb.active
        if ws is None:
            raise RuntimeError("Planilha XLSX sem aba ativa.")
        for row in ws.iter_rows(values_only=True):
            if not row or row[0] is None:
                continue
            val = str(row[0]).strip()
            if val.isdigit() and len(val) == 7:
                codes.add(int(val))
    finally:
        wb.close()
    return codes


def parse_ibge_code_list(data: bytes, url: str) -> set[int]:
    lower = url.lower()
    if lower.endswith(".ods"):
        codes = parse_ods_ibge_codes(data)
    elif lower.endswith(".xlsx"):
        codes = parse_xlsx_ibge_codes(data)
    elif lower.endswith(".csv"):
        text = data.decode("utf-8-sig")
        codes = {int(m.group(1)) for m in re.finditer(r"(?m)^\s*\"?(\d{7})\"?\s*[;,]", text)}
    else:
        raise ValueError(f"Formato não suportado para lista de municípios IBGE: {url}")
    if not codes:
        raise RuntimeError(f"Nenhum código IBGE extraído de {url}.")
    return codes


def load_atlas_data(
    atlas_dir: Path,
) -> tuple[list[dict[str, Any]], dict[int, tuple[int, int, int | None]]]:
    """Consulta municípios e resumo S2iD do ``atlas-risco-br`` usando DuckDB."""
    muni_parquet = atlas_dir / "municipalities_br.parquet"
    s2id_parquet = atlas_dir / "s2id_history_br.parquet"
    con = duckdb.connect()
    try:
        muni_rows = con.execute(
            """
            SELECT
                code_muni,
                name_muni,
                uf,
                centroid_lat,
                centroid_lon,
                adapta_drought_present,
                adapta_drought_2030_pess,
                adapta_drought_2050_pess,
                adapta_drought_present_class
            FROM read_parquet(?)
            ORDER BY code_muni
            """,
            [str(muni_parquet)],
        ).fetchall()

        seca_in = ",".join(f"'{c}'" for c in COBRADE_SECA)
        excesso_in = ",".join(f"'{c}'" for c in COBRADE_EXCESSO_HIDRICO)
        s2id_rows = con.execute(
            f"""
            SELECT
                CAST(code_muni AS INTEGER) AS code_muni,
                CAST(COUNT(*) FILTER (WHERE cobrade_code IN ({seca_in})) AS INTEGER) AS seca_cnt,
                CAST(COUNT(*) FILTER (WHERE cobrade_code IN ({excesso_in})) AS INTEGER) AS exc_cnt,
                CAST(MAX(year) FILTER (WHERE cobrade_code IN ({seca_in})) AS INTEGER) AS seca_last
            FROM read_parquet(?)
            GROUP BY 1
            """,
            [str(s2id_parquet)],
        ).fetchall()
    finally:
        con.close()

    municipalities = [
        {
            "code_muni": int(r[0]),
            "name": str(r[1]).strip(),
            "uf": str(r[2]).strip(),
            "lat": float(r[3]),
            "lon": float(r[4]),
            "adapta_drought_present": r[5],
            "adapta_drought_2030_pess": r[6],
            "adapta_drought_2050_pess": r[7],
            "adapta_drought_class": r[8],
        }
        for r in muni_rows
    ]
    s2id_map = {
        int(r[0]): (int(r[1]), int(r[2]), int(r[3]) if r[3] is not None else None)
        for r in s2id_rows
    }
    return municipalities, s2id_map


def _scale_decimal_column(values: list[Decimal]) -> tuple[int, list[int]]:
    """Converte uma coluna ``Decimal`` para inteiros exatos usando potência de 10 mínima."""
    max_decimals = 0
    for val in values:
        exp = val.normalize().as_tuple().exponent
        if isinstance(exp, int) and exp < 0:
            max_decimals = max(max_decimals, -exp)
    scale = 10**max_decimals
    return scale, [int((val * scale).to_integral_exact()) for val in values]


def _scale_adapta(value: float | None) -> int | None:
    if value is None:
        return None
    scaled = round(value * 100)
    if abs(value * 100 - scaled) > 1e-6:
        raise ValueError(f"Score AdaptaBrasil com mais de 2 casas decimais: {value!r}")
    return int(scaled)


def build_compact_dataset(
    municipalities: list[dict[str, Any]],
    s2id_map: dict[int, tuple[int, int, int | None]],
    incra_map: dict[int, tuple[Decimal, Decimal]],
    bioma_map: dict[int, str],
    amazonia_codes: set[int],
    sudene_codes: set[int],
    semiarido_codes: set[int],
) -> tuple[dict[str, Any], Counter[str], list[dict[str, Any]], list[dict[str, Any]]]:
    """Constrói payload colunar compacto e determinístico com validações estritas."""
    mf_values: list[Decimal] = []
    fmp_values: list[Decimal] = []
    mf_source_counts: Counter[str] = Counter()
    mf_fallbacks_used: list[dict[str, Any]] = []
    bioma_fallbacks_used: list[dict[str, Any]] = []

    enriched: list[dict[str, Any]] = []
    for row in municipalities:
        code = row["code_muni"]
        if code in incra_map:
            mf_ha, fmp_ha = incra_map[code]
            mf_source = MF_SOURCE_INCRA_2013
        elif code in INCRA_MF_FALLBACKS:
            fb = INCRA_MF_FALLBACKS[code]
            mf_ha, fmp_ha = fb.mf_ha, fb.fmp_ha
            mf_source = fb.mf_source
            mf_fallbacks_used.append(
                {
                    "code_muni": code,
                    "name": row["name"],
                    "uf": row["uf"],
                    "mf_ha": str(mf_ha),
                    "fmp_ha": str(fmp_ha),
                    "mf_source": mf_source,
                    "note": fb.note,
                }
            )
        else:
            raise ValueError(
                f"Município {code} ({row['name']}/{row['uf']}) ausente no PDF INCRA 2013 "
                "e sem entrada em INCRA_MF_FALLBACKS."
            )

        if mf_ha <= 0 or fmp_ha <= 0:
            raise ValueError(f"Módulo Fiscal/FMP inválido para {code}: {mf_ha}/{fmp_ha}")

        if code in bioma_map:
            bioma = bioma_map[code]
        elif code in BIOMA_FALLBACKS:
            bioma, reason = BIOMA_FALLBACKS[code]
            bioma_fallbacks_used.append(
                {
                    "code_muni": code,
                    "name": row["name"],
                    "uf": row["uf"],
                    "bioma": bioma,
                    "reason": reason,
                }
            )
        else:
            raise ValueError(
                f"Município {code} ({row['name']}/{row['uf']}) ausente no CSV de biomas IBGE."
            )

        mf_source_counts[mf_source] += 1
        mf_values.append(mf_ha)
        fmp_values.append(fmp_ha)

        amz = code in amazonia_codes
        sud = code in sudene_codes
        semi = code in semiarido_codes
        flags = (1 if amz else 0) | (2 if sud else 0) | (4 if semi else 0)

        seca_cnt, exc_cnt, seca_last = s2id_map.get(code, (0, 0, None))
        enriched.append(
            {
                "code_muni": code,
                "name": row["name"],
                "uf": row["uf"],
                "lat_e4": round(row["lat"] * 10000),
                "lon_e4": round(row["lon"] * 10000),
                "mf_source": mf_source,
                "bioma": bioma,
                "flags": flags,
                "s2id_seca_count": seca_cnt,
                "s2id_excesso_hidrico_count": exc_cnt,
                "s2id_seca_ultimo_ano": seca_last,
                "adapta_drought_present": _scale_adapta(row["adapta_drought_present"]),
                "adapta_drought_2030_pess": _scale_adapta(row["adapta_drought_2030_pess"]),
                "adapta_drought_2050_pess": _scale_adapta(row["adapta_drought_2050_pess"]),
                "adapta_drought_class": row["adapta_drought_class"],
            }
        )

    mf_scale, mf_scaled = _scale_decimal_column(mf_values)
    fmp_scale, fmp_scaled = _scale_decimal_column(fmp_values)

    ufs = sorted({r["uf"] for r in enriched})
    mf_sources = sorted({r["mf_source"] for r in enriched})
    biomas = sorted({r["bioma"] for r in enriched})
    adapta_classes = sorted(
        {str(r["adapta_drought_class"]) for r in enriched if r["adapta_drought_class"] is not None}
    )

    uf_idx = {v: i for i, v in enumerate(ufs)}
    src_idx = {v: i for i, v in enumerate(mf_sources)}
    bioma_idx = {v: i for i, v in enumerate(biomas)}
    adapta_idx = {v: i for i, v in enumerate(adapta_classes)}

    columns = [
        "code_muni",
        "name",
        "uf",
        "lat",
        "lon",
        "mf_ha",
        "fmp_ha",
        "mf_source",
        "bioma",
        "flags",
        "s2id_seca_count",
        "s2id_excesso_hidrico_count",
        "s2id_seca_ultimo_ano",
        "adapta_drought_present",
        "adapta_drought_2030_pess",
        "adapta_drought_2050_pess",
        "adapta_drought_class",
    ]
    data_cols: list[list[Any]] = [
        [r["code_muni"] for r in enriched],
        [r["name"] for r in enriched],
        [uf_idx[r["uf"]] for r in enriched],
        [r["lat_e4"] for r in enriched],
        [r["lon_e4"] for r in enriched],
        mf_scaled,
        fmp_scaled,
        [src_idx[r["mf_source"]] for r in enriched],
        [bioma_idx[r["bioma"]] for r in enriched],
        [r["flags"] for r in enriched],
        [r["s2id_seca_count"] for r in enriched],
        [r["s2id_excesso_hidrico_count"] for r in enriched],
        [r["s2id_seca_ultimo_ano"] for r in enriched],
        [r["adapta_drought_present"] for r in enriched],
        [r["adapta_drought_2030_pess"] for r in enriched],
        [r["adapta_drought_2050_pess"] for r in enriched],
        [
            (
                None
                if r["adapta_drought_class"] is None
                else adapta_idx[str(r["adapta_drought_class"])]
            )
            for r in enriched
        ],
    ]

    payload = {
        "schema_version": SCHEMA_VERSION,
        "units": {
            "lat_lon_scale": 10000,
            "mf_scale": mf_scale,
            "fmp_scale": fmp_scale,
            "adapta_scale": 100,
            "flags_bits": {
                "amazonia_legal": 1,
                "sudene": 2,
                "semiarido": 4,
            },
        },
        "dicts": {
            "ufs": ufs,
            "mf_sources": mf_sources,
            "biomas": biomas,
            "adapta_classes": adapta_classes,
        },
        "columns": columns,
        "data": data_cols,
    }
    return payload, mf_source_counts, mf_fallbacks_used, bioma_fallbacks_used


def write_outputs(
    payload: dict[str, Any],
    manifest: dict[str, Any],
    pkg_data_dir: Path,
    web_data_dir: Path,
) -> tuple[Path, Path]:
    raw_json = json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    gz_bytes = gzip.compress(raw_json, compresslevel=9, mtime=0)
    if len(gz_bytes) > MAX_GZIP_BYTES:
        raise RuntimeError(
            f"municipios-agro.json.gz excedeu o orçamento de {MAX_GZIP_BYTES} bytes: "
            f"{len(gz_bytes)} bytes."
        )

    manifest["artifact"] = {
        "filename": "municipios-agro.json.gz",
        "size_bytes": len(gz_bytes),
        "uncompressed_size_bytes": len(raw_json),
        "sha256": sha256_bytes(gz_bytes),
        "schema_version": SCHEMA_VERSION,
        "encoding": "columnar-json-gzip",
        "units": payload["units"],
    }

    manifest_text = json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n"

    pkg_data_dir.mkdir(parents=True, exist_ok=True)
    web_data_dir.mkdir(parents=True, exist_ok=True)

    pkg_gz = pkg_data_dir / "municipios-agro.json.gz"
    pkg_manifest = pkg_data_dir / "municipios-manifest.json"
    pkg_gz.write_bytes(gz_bytes)
    pkg_manifest.write_text(manifest_text, encoding="utf-8")

    shutil.copy2(pkg_gz, web_data_dir / "municipios-agro.json.gz")
    shutil.copy2(pkg_manifest, web_data_dir / "municipios-manifest.json")
    return pkg_gz, pkg_manifest


def run_etl(
    *,
    atlas_dir: Path | None,
    download_atlas: bool,
    cache_dir: Path | None,
    pkg_data_dir: Path,
    web_data_dir: Path,
) -> dict[str, Any]:
    if not download_atlas and atlas_dir is None:
        raise ValueError("Informe --atlas-dir ou --download-atlas.")

    with tempfile.TemporaryDirectory(prefix="campo_br_etl_") as tmp:
        tmp_path = Path(tmp)
        with httpx.Client(
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
            timeout=60.0,
        ) as client:
            if download_atlas:
                resolved_atlas_dir, downloaded_tag = download_atlas_core(
                    client, (cache_dir / "atlas") if cache_dir else (tmp_path / "atlas")
                )
            else:
                assert atlas_dir is not None
                resolved_atlas_dir = atlas_dir
                downloaded_tag = None

            atlas_manifest = verify_atlas_manifest(resolved_atlas_dir)

            print("Baixando INCRA Índices Básicos 2013 (PDF)...")
            incra_pdf = _fetch_bytes(
                client,
                INCRA_PDF_URL,
                cache_path=(cache_dir / "incra_2013.pdf") if cache_dir else None,
                expected_prefix=b"%PDF-",
            )
            print("Baixando IBGE Bioma Predominante 2024 (CSV)...")
            bioma_csv = _fetch_bytes(
                client,
                IBGE_BIOMA_CSV_URL,
                cache_path=(cache_dir / "ibge_bioma_2024.csv") if cache_dir else None,
            )
            print("Descobrindo e baixando IBGE Amazônia Legal...")
            amazonia_url = discover_year_dir_file(client, IBGE_AMAZONIA_BASE_URL)
            amazonia_bytes = _fetch_bytes(
                client,
                amazonia_url,
                cache_path=(cache_dir / Path(amazonia_url).name) if cache_dir else None,
            )
            print("Descobrindo e baixando IBGE Área de Atuação SUDENE...")
            sudene_url = discover_year_dir_file(client, IBGE_SUDENE_BASE_URL)
            sudene_bytes = _fetch_bytes(
                client,
                sudene_url,
                cache_path=(cache_dir / Path(sudene_url).name) if cache_dir else None,
            )
            print("Descobrindo e baixando IBGE Semiárido Brasileiro...")
            semiarido_url = discover_semiarido_file(client)
            semiarido_bytes = _fetch_bytes(
                client,
                semiarido_url,
                cache_path=(cache_dir / Path(semiarido_url).name) if cache_dir else None,
            )

    print("Fazendo parsing dos arquivos oficiais...")
    incra_map = parse_incra_pdf(incra_pdf)
    bioma_map = parse_ibge_bioma_csv(bioma_csv)
    amazonia_codes = parse_ibge_code_list(amazonia_bytes, amazonia_url)
    sudene_codes = parse_ibge_code_list(sudene_bytes, sudene_url)
    semiarido_codes = parse_ibge_code_list(semiarido_bytes, semiarido_url)
    municipalities, s2id_map = load_atlas_data(resolved_atlas_dir)

    payload, mf_source_counts, mf_fallbacks_used, bioma_fallbacks_used = build_compact_dataset(
        municipalities=municipalities,
        s2id_map=s2id_map,
        incra_map=incra_map,
        bioma_map=bioma_map,
        amazonia_codes=amazonia_codes,
        sudene_codes=sudene_codes,
        semiarido_codes=semiarido_codes,
    )

    row_count = len(payload["data"][0])
    manifest: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "built_at_utc": datetime.now(UTC).isoformat(),
        "row_count": row_count,
        "mf_source_distribution": dict(sorted(mf_source_counts.items())),
        "mf_fallbacks": mf_fallbacks_used,
        "bioma_fallbacks": bioma_fallbacks_used,
        "coverage": {
            "incra_2013_parsed": len(incra_map),
            "ibge_bioma_2024_parsed": len(bioma_map),
            "amazonia_legal_count": sum(
                1 for r in municipalities if r["code_muni"] in amazonia_codes
            ),
            "sudene_count": sum(1 for r in municipalities if r["code_muni"] in sudene_codes),
            "semiarido_count": sum(1 for r in municipalities if r["code_muni"] in semiarido_codes),
            "s2id_municipalities_with_history": len(s2id_map),
            "adapta_drought_non_null": sum(
                1 for r in municipalities if r["adapta_drought_present"] is not None
            ),
        },
        "sources": {
            "incra_indices_basicos_2013": {
                "url": INCRA_PDF_URL,
                "sha256": sha256_bytes(incra_pdf),
                "size_bytes": len(incra_pdf),
            },
            "ibge_bioma_predominante_2024": {
                "url": IBGE_BIOMA_CSV_URL,
                "sha256": sha256_bytes(bioma_csv),
                "size_bytes": len(bioma_csv),
            },
            "ibge_amazonia_legal": {
                "url": amazonia_url,
                "sha256": sha256_bytes(amazonia_bytes),
                "size_bytes": len(amazonia_bytes),
            },
            "ibge_sudene": {
                "url": sudene_url,
                "sha256": sha256_bytes(sudene_bytes),
                "size_bytes": len(sudene_bytes),
                "legal_basis": "LC 125/2007 e LC 185/2021 (9 UFs do NE + municípios de MG e ES)",
            },
            "ibge_semiarido": {
                "url": semiarido_url,
                "sha256": sha256_bytes(semiarido_bytes),
                "size_bytes": len(semiarido_bytes),
                "legal_basis": "Delimitação do Semiárido Brasileiro (Resolução CONDEL/SUDENE)",
            },
            "atlas_risco_br": {
                "snapshot_tag": downloaded_tag or atlas_manifest.get("snapshot_tag"),
                "built_at_utc": atlas_manifest.get("built_at_utc"),
                "municipalities_br_sha256": atlas_manifest["files"]["municipalities_br.parquet"][
                    "sha256"
                ],
                "s2id_history_br_sha256": atlas_manifest["files"]["s2id_history_br.parquet"][
                    "sha256"
                ],
                "s2id_cobrade_seca": list(COBRADE_SECA),
                "s2id_cobrade_excesso_hidrico": list(COBRADE_EXCESSO_HIDRICO),
                "adapta_drought_class_field": "adapta_drought_present_class",
            },
        },
        "notes": [
            (
                "mf_ha e fmp_ha são armazenados em inteiros exatos com escala definida em "
                "units.mf_scale e units.fmp_scale."
            ),
            (
                "lat e lon correspondem ao centróide IBGE arredondado a 4 casas decimais "
                "(escala 10000); Zero-PII."
            ),
            (
                "adapta_drought_present, _2030_pess e _2050_pess são armazenados com escala "
                "inteira 100 (0..100)."
            ),
            (
                "Os 2 registros 4300001 e 4300002 são áreas operacionais aquáticas do IBGE "
                "presentes no atlas-risco-br."
            ),
            (
                "Garantia-Safra aplica-se na área de atuação da SUDENE (e AM nos termos da "
                "legislação vigente)."
            ),
        ],
    }

    pkg_gz, pkg_manifest = write_outputs(payload, manifest, pkg_data_dir, web_data_dir)
    print(
        f"Gerado: {pkg_gz} ({manifest['artifact']['size_bytes']} bytes gzip, "
        f"{manifest['artifact']['uncompressed_size_bytes']} bytes raw, "
        f"sha256={manifest['artifact']['sha256']})"
    )
    print(f"Manifesto: {pkg_manifest}")
    print(f"Copiado para: {web_data_dir}")
    print(f"Distribuição mf_source: {manifest['mf_source_distribution']}")
    print(f"Cobertura: {manifest['coverage']}")
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Gera municipios-agro.json.gz e municipios-manifest.json (5.573 municípios)."
    )
    source_group = parser.add_mutually_exclusive_group(required=True)
    source_group.add_argument(
        "--atlas-dir",
        type=Path,
        help=(
            "Diretório local contendo manifest.json, municipalities_br.parquet "
            "e s2id_history_br.parquet."
        ),
    )
    source_group.add_argument(
        "--download-atlas",
        action="store_true",
        help="Baixa national-core.zip da release data-v* mais recente de vstiago/atlas-risco-br.",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=None,
        help="Diretório opcional para cachear downloads oficiais entre execuções.",
    )
    parser.add_argument(
        "--pkg-data-dir",
        type=Path,
        default=DEFAULT_PKG_DATA_DIR,
        help="Diretório de saída no pacote Python (padrão: src/campo_br/data).",
    )
    parser.add_argument(
        "--web-data-dir",
        type=Path,
        default=DEFAULT_WEB_DATA_DIR,
        help="Diretório de saída para o PWA (padrão: web/data).",
    )
    args = parser.parse_args(argv)
    try:
        run_etl(
            atlas_dir=args.atlas_dir,
            download_atlas=args.download_atlas,
            cache_dir=args.cache_dir,
            pkg_data_dir=args.pkg_data_dir,
            web_data_dir=args.web_data_dir,
        )
    except Exception as exc:
        print(f"ERRO no ETL municipal: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
