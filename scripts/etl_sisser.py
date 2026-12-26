"""ETL Zero-PII do SISSER/PSR (Seguro Rural — MAPA Dados Abertos, CC-BY).

Invariante de privacidade:
O CSV bruto do SISSER contém colunas identificadoras (``NM_SEGURADO``,
``NR_DOCUMENTO_SEGURADO``, ``NR_APOLICE``, ``NR_PROPOSTA``, etc.). Este ETL aplica
uma whitelist estrita e descarta imediatamente qualquer coluna fora dela, agregando
estritamente por ``codigo_ibge x cultura`` com aritmética exata ``Decimal``
(``ROUND_HALF_UP``, zero ``float``).

Se a API CKAN do MAPA estiver indisponível ou bloqueada no ambiente, grava um
manifesto honesto com ``status = "aguardando_coleta"`` e ``sisser-resumo.json.gz``
vazio (``{}``) com SHA-256 real.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import json
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from campo_br.catalog._fs import (
    assert_safe_https_gov_url,
    http_get_bytes_with_backoff,
)
from campo_br.catalog._fs import (
    read_bytes_nofollow as _fs_read_bytes_nofollow,
)
from campo_br.catalog._fs import (
    write_bytes_nofollow as _write_bytes_nofollow,
)
from campo_br.catalog.municipios import list_all_municipios

ROOT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_PKG_DATA_DIR = ROOT_DIR / "src" / "campo_br" / "data"
DEFAULT_WEB_OUT_DIR = ROOT_DIR / "web" / "data" / "sisser"

SISSER_SCHEMA_VERSION = "campo-br-sisser-v1"
SISSER_FILENAME = "sisser-resumo.json.gz"
SISSER_MANIFEST_FILENAME = "sisser-manifest.json"
SISSER_CKAN_URL = "https://dados.agricultura.gov.br/api/3/action/package_show?id=sisser3"
SISSER_2026_2030_URL = (
    "https://dados.agricultura.gov.br/dataset/sisser3/resource/"
    "ff8e07b8-3e37-46c3-bab9-54687c993d03/download/sisser_apolices_2026_2030.csv"
)
SISSER_2021_2025_URL = (
    "https://dados.agricultura.gov.br/dataset/sisser3/resource/"
    "685be178-e946-4956-820e-27c10e40305d/download/sisser_apolices_2021_2025.csv"
)
SISSER_INDENIZADAS_2006_2025_URL = (
    "https://dados.agricultura.gov.br/dataset/sisser3/resource/"
    "23306c84-5f54-49b5-bd70-16ab261f2ba6/download/base_indenizadas_2006-2025.csv"
)
SISSER_FONTE = "MAPA SISSER/PSR (CC-BY)"
BRT_TZ = ZoneInfo("America/Sao_Paulo")
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
MAX_DOWNLOAD_BYTES = 300 * 1024 * 1024
MAX_WHEEL_DATA_BYTES = 500 * 1024

_CEM = Decimal("100")
_CENTAVOS = Decimal("0.01")
_ZERO = Decimal("0")

# Whitelist estrita de aliases de colunas permitidas (todas as demais são descartadas!)
_ALLOWED_COLUMN_ALIASES: dict[str, str] = {
    # código IBGE
    "cd_geocmu": "codigo_ibge",
    "cod_ibge": "codigo_ibge",
    "codigo_ibge": "codigo_ibge",
    "cd_ibge": "codigo_ibge",
    "nr_codigo_ibge": "codigo_ibge",
    # fallback município/UF
    "nm_municipio_propriedade": "municipio",
    "nm_municipio": "municipio",
    "municipio": "municipio",
    "sg_uf_propriedade": "uf",
    "sg_uf": "uf",
    "uf": "uf",
    # cultura
    "nm_cultura_global": "cultura",
    "nm_cultura": "cultura",
    "cultura": "cultura",
    # métricas agregáveis (anônimas)
    "vl_premio_liquido": "premio_brl",
    "vl_premio": "premio_brl",
    "vl_premio_total": "premio_brl",
    "vl_subvencao_federal": "subvencao_brl",
    "vl_subvencao": "subvencao_brl",
    "valor_indenizacao": "indenizacao_brl",
    "vl_indenizacao": "indenizacao_brl",
    "nr_area_total": "area_ha",
    "nr_area_segurada": "area_ha",
    "area_total": "area_ha",
    "ano_apolice": "ano",
    "ano_referencia": "ano",
    "nr_ano": "ano",
    "dt_proposta": "data_ref",
    "dt_inicio_vigencia": "data_ref",
}

# Documentação explícita de colunas pessoais/sensíveis descartadas na leitura.
_FORBIDDEN_PII_COLUMNS: frozenset[str] = frozenset(
    {
        "nm_razao_social",
        "nm_segurado",
        "nr_documento_segurado",
        "nr_proposta",
        "id_proposta",
        "nr_apolice",
        "cd_processo_susep",
        "latitude",
        "longitude",
        "nr_grau_lat",
        "nr_min_lat",
        "nr_seg_lat",
        "nr_grau_long",
        "nr_min_long",
        "nr_seg_long",
        "nr_decimal_latitude",
        "nr_decimal_longitude",
    }
)

_YEAR_RE = re.compile(r"\b(20\d{2})\b")


@dataclass
class _Bucket:
    uf: str
    municipio: str
    cultura: str
    apolices_count: int = 0
    premio_total: Decimal = _ZERO
    subvencao_total: Decimal = _ZERO
    indenizacao_total: Decimal = _ZERO
    area_total: Decimal = _ZERO
    anos: set[int] = field(default_factory=set)


def _normalize_text(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", ascii_only).strip().lower()


def _parse_decimal_br_or_en(raw: str | None) -> Decimal:
    if raw is None:
        return _ZERO
    cleaned = raw.replace("\u00a0", " ").strip()
    if not cleaned or cleaned in {"-", "N/A", "NULL", "null"}:
        return _ZERO
    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        cleaned = cleaned.replace(",", ".")
    try:
        dec = Decimal(cleaned)
    except InvalidOperation:
        return _ZERO
    if not dec.is_finite() or dec < _ZERO:
        return _ZERO
    return dec


def _q2(value: Decimal) -> Decimal:
    return value.quantize(_CENTAVOS, rounding=ROUND_HALF_UP)


def _read_bytes_nofollow(path: Path, max_bytes: int = MAX_DOWNLOAD_BYTES) -> bytes:
    return _fs_read_bytes_nofollow(path, max_bytes)


def _build_muni_lookups() -> tuple[dict[str, tuple[str, str]], dict[tuple[str, str], str]]:
    by_code: dict[str, tuple[str, str]] = {}
    by_name: dict[tuple[str, str], str] = {}
    for muni in list_all_municipios():
        code_str = str(muni.code_muni)
        by_code[code_str] = (muni.uf, muni.name)
        by_name[(muni.uf, _normalize_text(muni.name))] = code_str
    return by_code, by_name


def _open_csv_nofollow(path: Path) -> io.TextIOWrapper:
    import codecs
    import os
    import stat

    if path.is_symlink():
        raise ValueError(f"Symlink recusado por segurança: '{path}'.")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(path), flags)
    except OSError as exc:
        raise ValueError(f"Falha ao abrir arquivo com O_NOFOLLOW '{path}': {exc}") from exc
    fd_owned = False
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise ValueError(f"Destino não é arquivo regular: '{path}'.")
        if st.st_size > MAX_DOWNLOAD_BYTES:
            raise ValueError(
                f"Arquivo excede limite seguro ({MAX_DOWNLOAD_BYTES} bytes): '{path}'."
            )
        # Detecta UTF-8 vs Latin-1 sem quebrar caractere multibyte na fronteira de 65536 bytes.
        probe = os.read(fd, 65536)
        os.lseek(fd, 0, os.SEEK_SET)
        try:
            codecs.getincrementaldecoder("utf-8-sig")().decode(probe, final=False)
            encoding = "utf-8-sig"
        except UnicodeDecodeError:
            encoding = "latin-1"
        raw_fh = os.fdopen(fd, "rb")
        fd_owned = True
        return io.TextIOWrapper(raw_fh, encoding=encoding, newline="", errors="replace")
    finally:
        if not fd_owned:
            os.close(fd)


def _load_indenizacoes_join_map(path: Path) -> dict[str, Decimal]:
    """Carrega mapa efêmero em memória ``id_proposta -> soma(indenizacao)``.

    Nunca persiste nem loga ``id_proposta`` ou ``nr_apolice`` — descartado imediatamente
    após o fim da agregação por ``codigo_ibge x cultura``.
    """
    totals: dict[str, Decimal] = {}
    with _open_csv_nofollow(path) as fh:
        sample = fh.read(4096)
        fh.seek(0)
        delimiter = ";" if sample.count(";") >= sample.count(",") else ","
        reader = csv.DictReader(fh, delimiter=delimiter)
        if not reader.fieldnames:
            return totals
        id_col: str | None = None
        val_col: str | None = None
        for raw_col in reader.fieldnames:
            norm = _normalize_text(raw_col.lstrip("\ufeff"))
            if norm == "id_proposta":
                id_col = raw_col
            elif norm in {"valor_indenizacao", "vl_indenizacao"}:
                val_col = raw_col
        if id_col is None or val_col is None:
            return totals
        for row in reader:
            prop_id = (row.get(id_col) or "").strip()
            if not prop_id:
                continue
            val = _parse_decimal_br_or_en(row.get(val_col))
            if val > _ZERO:
                totals[prop_id] = totals.get(prop_id, _ZERO) + val
    return totals


def _finalize_buckets(
    buckets: dict[tuple[str, str], _Bucket],
) -> dict[str, list[dict[str, Any]]]:
    resumo: dict[str, list[dict[str, Any]]] = {}
    for (ibge, _), bucket in sorted(buckets.items()):
        premio_total = _q2(bucket.premio_total)
        subvencao_total = _q2(bucket.subvencao_total)
        indenizacao_total = _q2(bucket.indenizacao_total)
        area_total = _q2(bucket.area_total)

        premio_medio_ha = (
            format(_q2(premio_total / area_total), "f") if area_total > _ZERO else None
        )
        subvencao_media_pct = (
            format(_q2((subvencao_total * _CEM) / premio_total), "f")
            if premio_total > _ZERO
            else None
        )
        sinistralidade_pct = (
            format(_q2((indenizacao_total * _CEM) / premio_total), "f")
            if premio_total > _ZERO and indenizacao_total > _ZERO
            else None
        )

        resumo.setdefault(ibge, []).append(
            {
                "codigo_ibge": ibge,
                "uf": bucket.uf,
                "municipio": bucket.municipio,
                "cultura": bucket.cultura,
                "apolices_count": bucket.apolices_count,
                "area_total_ha": format(area_total, "f"),
                "premio_total_brl": format(premio_total, "f"),
                "premio_medio_ha_brl": premio_medio_ha,
                "subvencao_total_brl": format(subvencao_total, "f"),
                "subvencao_media_pct": subvencao_media_pct,
                "indenizacao_total_brl": format(indenizacao_total, "f"),
                "sinistralidade_pct": sinistralidade_pct,
                "anos_referencia": sorted(bucket.anos),
                "fonte": SISSER_FONTE,
            }
        )
    return resumo


def _accumulate_reader(
    reader: csv.DictReader[str],
    *,
    buckets: dict[tuple[str, str], _Bucket],
    by_code: dict[str, tuple[str, str]],
    by_name: dict[tuple[str, str], str],
    indenizacoes_by_prop: dict[str, Decimal] | None = None,
) -> tuple[int, int]:
    if not reader.fieldnames:
        return 0, 0

    header_map: dict[str, str] = {}
    prop_col: str | None = None
    for raw_col in reader.fieldnames:
        norm_col = raw_col.strip().lstrip("\ufeff").lower()
        if indenizacoes_by_prop is not None and norm_col == "id_proposta":
            prop_col = raw_col
            continue
        if norm_col in _FORBIDDEN_PII_COLUMNS:
            continue
        canonical = _ALLOWED_COLUMN_ALIASES.get(norm_col)
        if canonical is not None and canonical not in header_map.values():
            header_map[raw_col] = canonical

    used_rows = 0
    skipped_rows = 0

    for row in reader:
        clean: dict[str, str] = {}
        for orig_col, canon_key in header_map.items():
            val = row.get(orig_col)
            clean[canon_key] = val.strip() if isinstance(val, str) else ""

        cultura_raw = clean.get("cultura", "")
        cultura = re.sub(r"\s+", " ", cultura_raw).strip()
        if not cultura:
            skipped_rows += 1
            continue

        ibge = ""
        raw_ibge = re.sub(r"\D", "", clean.get("codigo_ibge", ""))
        if len(raw_ibge) == 7 and raw_ibge in by_code:
            ibge = raw_ibge
        else:
            uf_raw = clean.get("uf", "").upper()
            mun_raw = clean.get("municipio", "")
            if uf_raw and mun_raw:
                ibge = by_name.get((uf_raw, _normalize_text(mun_raw)), "")

        if not ibge:
            skipped_rows += 1
            continue

        uf_canon, mun_canon = by_code[ibge]
        cultura_key = _normalize_text(cultura)
        bucket_key = (ibge, cultura_key)
        bucket = buckets.get(bucket_key)
        if bucket is None:
            bucket = _Bucket(uf=uf_canon, municipio=mun_canon, cultura=cultura.title())
            buckets[bucket_key] = bucket

        bucket.apolices_count += 1
        bucket.premio_total += _parse_decimal_br_or_en(clean.get("premio_brl"))
        bucket.subvencao_total += _parse_decimal_br_or_en(clean.get("subvencao_brl"))
        inden_val = _parse_decimal_br_or_en(clean.get("indenizacao_brl"))
        if indenizacoes_by_prop is not None and prop_col is not None:
            prop_key = (row.get(prop_col) or "").strip()
            if prop_key:
                inden_val += indenizacoes_by_prop.pop(prop_key, _ZERO)
        bucket.indenizacao_total += inden_val
        bucket.area_total += _parse_decimal_br_or_en(clean.get("area_ha"))

        year_raw = clean.get("ano") or clean.get("data_ref") or ""
        ym = _YEAR_RE.search(year_raw)
        if ym:
            bucket.anos.add(int(ym.group(1)))

        used_rows += 1

    return used_rows, skipped_rows


def aggregate_sisser_csv(text: str) -> tuple[dict[str, list[dict[str, Any]]], int, int]:
    """Lê CSV do SISSER descartando PII na leitura e agrega por ``codigo_ibge x cultura``.

    Retorna ``(resumo_por_ibge, linhas_agregadas, linhas_descartadas)``.
    """
    sample = text[:4096]
    delimiter = ";" if sample.count(";") >= sample.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    by_code, by_name = _build_muni_lookups()
    buckets: dict[tuple[str, str], _Bucket] = {}
    used_rows, skipped_rows = _accumulate_reader(
        reader,
        buckets=buckets,
        by_code=by_code,
        by_name=by_name,
    )
    return _finalize_buckets(buckets), used_rows, skipped_rows


def aggregate_sisser_csv_files(
    csv_paths: list[Path],
    *,
    indenizadas_csv: Path | None = None,
) -> tuple[dict[str, list[dict[str, Any]]], int, int]:
    """Agrega múltiplos CSVs SISSER em streaming com ``O_NOFOLLOW`` e descarte imediato de PII."""
    by_code, by_name = _build_muni_lookups()
    buckets: dict[tuple[str, str], _Bucket] = {}
    indenizacoes_map = _load_indenizacoes_join_map(indenizadas_csv) if indenizadas_csv else None
    total_used = 0
    total_skipped = 0

    for path in csv_paths:
        with _open_csv_nofollow(path) as fh:
            sample = fh.read(4096)
            fh.seek(0)
            delimiter = ";" if sample.count(";") >= sample.count(",") else ","
            reader = csv.DictReader(fh, delimiter=delimiter)
            used, skipped = _accumulate_reader(
                reader,
                buckets=buckets,
                by_code=by_code,
                by_name=by_name,
                indenizacoes_by_prop=indenizacoes_map,
            )
            total_used += used
            total_skipped += skipped

    if indenizacoes_map is not None:
        indenizacoes_map.clear()
    return _finalize_buckets(buckets), total_used, total_skipped


def _fetch_bytes_safe(url: str, *, timeout: float = 15.0) -> bytes:
    safe_url = assert_safe_https_gov_url(url)
    _, data = http_get_bytes_with_backoff(
        safe_url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json, text/csv, */*"},
        timeout=timeout,
        max_bytes=MAX_DOWNLOAD_BYTES,
    )
    return data


def fetch_latest_sisser_csv(*, timeout: float = 15.0) -> str:
    """Consulta CKAN do MAPA e baixa o CSV mais recente do SISSER sem seguir redirects."""
    meta_bytes = _fetch_bytes_safe(SISSER_CKAN_URL, timeout=timeout)
    meta = json.loads(meta_bytes.decode("utf-8"))
    resources = meta.get("result", {}).get("resources", [])
    csv_urls = [
        str(r.get("url"))
        for r in resources
        if isinstance(r, dict)
        and str(r.get("format", "")).upper() == "CSV"
        and str(r.get("url", "")).startswith("https://")
    ]
    if not csv_urls:
        raise RuntimeError("Nenhum recurso CSV encontrado no pacote CKAN sisser3.")
    csv_bytes = _fetch_bytes_safe(csv_urls[-1], timeout=timeout)
    try:
        return csv_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        return csv_bytes.decode("latin-1")


def _gzip_deterministic(payload_bytes: bytes) -> bytes:
    return gzip.compress(payload_bytes, compresslevel=9, mtime=0)


def _slim_resumo(resumo: dict[str, list[dict[str, Any]]]) -> dict[str, list[dict[str, Any]]]:
    """Remove campos redundantes ou default para manter o artefato embutido < 500 KB."""
    slim: dict[str, list[dict[str, Any]]] = {}
    for ibge, rows in sorted(resumo.items()):
        out_rows: list[dict[str, Any]] = []
        for row in rows:
            item = {
                k: v
                for k, v in row.items()
                if k not in {"fonte", "codigo_ibge", "uf", "municipio", "anos_referencia"}
            }
            if item.get("indenizacao_total_brl") == "0.00":
                item.pop("indenizacao_total_brl", None)
            for opt_key in ("sinistralidade_pct", "premio_medio_ha_brl", "subvencao_media_pct"):
                if item.get(opt_key) is None:
                    item.pop(opt_key, None)
            out_rows.append(item)
        slim[ibge] = out_rows
    return slim


def write_sisser_artifacts(
    resumo: dict[str, list[dict[str, Any]]],
    *,
    pkg_data_dir: Path | None,
    web_out_dir: Path,
    gerado_em: str,
    status: str,
) -> dict[str, Any]:
    """Grava ``sisser-resumo.json.gz`` e ``sisser-manifest.json`` com SHA-256."""
    sorted_resumo = {k: resumo[k] for k in sorted(resumo)}
    years = sorted(
        {
            int(y)
            for rows in sorted_resumo.values()
            for row in rows
            for y in row.get("anos_referencia", ())
        }
    )
    uncompressed = json.dumps(
        sorted_resumo,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    compressed = _gzip_deterministic(uncompressed)
    compacted = False
    if len(compressed) > MAX_WHEEL_DATA_BYTES:
        slim_resumo = _slim_resumo(sorted_resumo)
        uncompressed = json.dumps(
            slim_resumo,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        compressed = _gzip_deterministic(uncompressed)
        compacted = True
    sha256 = hashlib.sha256(compressed).hexdigest().lower()

    web_out_dir.mkdir(parents=True, exist_ok=True)
    web_root = web_out_dir.resolve()
    web_data_path = web_out_dir / SISSER_FILENAME
    if not web_data_path.resolve().is_relative_to(web_root):
        raise ValueError(f"Caminho SISSER inválido: '{web_data_path}'.")
    _write_bytes_nofollow(web_data_path, compressed)

    embedded_in_wheel = False
    if pkg_data_dir is not None:
        pkg_data_dir.mkdir(parents=True, exist_ok=True)
        pkg_root = pkg_data_dir.resolve()
        pkg_data_path = pkg_data_dir / SISSER_FILENAME
        if not pkg_data_path.resolve().is_relative_to(pkg_root):
            raise ValueError(f"Caminho SISSER de pacote inválido: '{pkg_data_path}'.")
        if len(compressed) <= MAX_WHEEL_DATA_BYTES:
            _write_bytes_nofollow(pkg_data_path, compressed)
            embedded_in_wheel = True
        elif pkg_data_path.exists() and not pkg_data_path.is_symlink():
            pkg_data_path.unlink()

    series_count = sum(len(rows) for rows in sorted_resumo.values())
    notas = [
        "Agregação estrita por codigo_ibge x cultura; colunas pessoais e identificadores "
        "de apólice são descartados imediatamente na leitura do CSV."
    ]
    if years:
        notas.append(f"Período coberto pelas apólices agregadas: {years[0]}-{years[-1]}.")
    if compacted:
        notas.append(
            "Formato compacto em disco: campos repetitivos (codigo_ibge, uf, municipio, fonte, "
            "anos_referencia) e defaults 0.00/null foram omitidos para manter o arquivo < 500 KB."
        )
    manifest: dict[str, Any] = {
        "schema_version": SISSER_SCHEMA_VERSION,
        "status": status,
        "gerado_em": gerado_em,
        "fonte": SISSER_FONTE,
        "license": "CC-BY (MAPA Dados Abertos)",
        "ckan_url": SISSER_CKAN_URL,
        "filename": SISSER_FILENAME,
        "sha256": sha256,
        "size_bytes": len(compressed),
        "uncompressed_size_bytes": len(uncompressed),
        "municipios_count": len(sorted_resumo),
        "series_count": series_count,
        "embedded_in_wheel": embedded_in_wheel,
        "notas": notas,
    }
    manifest_bytes = (
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    _write_bytes_nofollow(web_out_dir / SISSER_MANIFEST_FILENAME, manifest_bytes)
    if pkg_data_dir is not None:
        _write_bytes_nofollow(pkg_data_dir / SISSER_MANIFEST_FILENAME, manifest_bytes)
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="ETL Zero-PII do SISSER/PSR (agregação estrita por município x cultura)."
    )
    parser.add_argument(
        "--csv",
        type=Path,
        action="append",
        default=None,
        help="Arquivo CSV local do SISSER (pode ser repetido para múltiplos períodos).",
    )
    parser.add_argument(
        "--indenizadas-csv",
        type=Path,
        default=None,
        help="CSV opcional de indenizações (join efêmero em memória por ID_PROPOSTA).",
    )
    parser.add_argument("--pkg-data-dir", type=Path, default=DEFAULT_PKG_DATA_DIR)
    parser.add_argument("--web-out-dir", type=Path, default=DEFAULT_WEB_OUT_DIR)
    parser.add_argument("--timeout", type=float, default=15.0)
    parser.add_argument(
        "--no-network",
        action="store_true",
        help="Não consulta a rede; gera manifesto honesto aguardando_coleta.",
    )
    args = parser.parse_args(argv)

    gerado_em = datetime.now(UTC).astimezone(BRT_TZ).isoformat(timespec="seconds")
    resumo: dict[str, list[dict[str, Any]]] = {}
    status = "aguardando_coleta"

    try:
        if args.csv:
            resumo, used, skipped = aggregate_sisser_csv_files(
                args.csv, indenizadas_csv=args.indenizadas_csv
            )
            print(f"[sisser] Agregação concluída: used={used} skipped={skipped}", file=sys.stderr)
            status = "ok" if resumo else "aguardando_coleta"
        elif not args.no_network:
            text = fetch_latest_sisser_csv(timeout=args.timeout)
            resumo, _, _ = aggregate_sisser_csv(text)
            status = "ok" if resumo else "aguardando_coleta"
    except Exception as exc:
        print(
            f"[sisser] Coleta indisponível ({exc}); gerando manifesto aguardando_coleta.",
            file=sys.stderr,
        )
        resumo = {}
        status = "aguardando_coleta"

    manifest = write_sisser_artifacts(
        resumo,
        pkg_data_dir=args.pkg_data_dir,
        web_out_dir=args.web_out_dir,
        gerado_em=gerado_em,
        status=status,
    )
    print(
        f"OK [sisser]: status={manifest['status']} municipios={manifest['municipios_count']} "
        f"series={manifest['series_count']} size_bytes={manifest['size_bytes']} "
        f"sha256={manifest['sha256'][:12]}…"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
