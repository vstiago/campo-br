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
import os
import re
import stat
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from campo_br.catalog.municipios import list_all_municipios

ROOT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_PKG_DATA_DIR = ROOT_DIR / "src" / "campo_br" / "data"
DEFAULT_WEB_OUT_DIR = ROOT_DIR / "web" / "data" / "sisser"

SISSER_SCHEMA_VERSION = "campo-br-sisser-v1"
SISSER_FILENAME = "sisser-resumo.json.gz"
SISSER_MANIFEST_FILENAME = "sisser-manifest.json"
SISSER_CKAN_URL = "https://dados.agricultura.gov.br/api/3/action/package_show?id=sisser3"
SISSER_FONTE = "MAPA SISSER/PSR (CC-BY)"
BRT_TZ = ZoneInfo("America/Sao_Paulo")
USER_AGENT = "campo-br-sisser-etl/0.1 (+https://github.com/vstiago/campo-br)"
MAX_DOWNLOAD_BYTES = 50 * 1024 * 1024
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

_YEAR_RE = re.compile(r"\b(20\d{2})\b")


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Bloqueia redirecionamentos HTTP por segurança."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> urllib.request.Request | None:
        raise urllib.error.HTTPError(
            req.full_url,
            code,
            f"Redirect bloqueado por segurança para {newurl}",
            headers,
            fp,
        )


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
    if path.is_symlink():
        raise ValueError(f"Symlink recusado por segurança: '{path}'.")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(path), flags)
    except OSError as exc:
        raise ValueError(f"Falha ao abrir arquivo com O_NOFOLLOW '{path}': {exc}") from exc
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise ValueError(f"Destino não é arquivo regular: '{path}'.")
        if st.st_size > max_bytes:
            raise ValueError(f"Arquivo excede limite seguro ({max_bytes} bytes): '{path}'.")
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise ValueError(f"Leitura excedeu limite seguro ({max_bytes} bytes): '{path}'.")
            chunks.append(chunk)
        return b"".join(chunks)
    finally:
        os.close(fd)


def _write_bytes_nofollow(path: Path, data: bytes) -> None:
    if path.is_symlink():
        raise ValueError(f"Symlink recusado para escrita por segurança: '{path}'.")
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(path), flags, 0o644)
    except OSError as exc:
        raise ValueError(f"Falha ao gravar arquivo com O_NOFOLLOW '{path}': {exc}") from exc
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise ValueError(f"Destino de escrita não é arquivo regular: '{path}'.")
        view = memoryview(data)
        written = 0
        while written < len(view):
            written += os.write(fd, view[written:])
    finally:
        os.close(fd)


def _build_muni_lookups() -> tuple[dict[str, tuple[str, str]], dict[tuple[str, str], str]]:
    by_code: dict[str, tuple[str, str]] = {}
    by_name: dict[tuple[str, str], str] = {}
    for muni in list_all_municipios():
        code_str = str(muni.code_muni)
        by_code[code_str] = (muni.uf, muni.name)
        by_name[(muni.uf, _normalize_text(muni.name))] = code_str
    return by_code, by_name


def aggregate_sisser_csv(text: str) -> tuple[dict[str, list[dict[str, Any]]], int, int]:
    """Lê CSV do SISSER descartando PII na leitura e agrega por ``codigo_ibge x cultura``.

    Retorna ``(resumo_por_ibge, linhas_agregadas, linhas_descartadas)``.
    """
    sample = text[:4096]
    delimiter = ";" if sample.count(";") >= sample.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    if not reader.fieldnames:
        return {}, 0, 0

    # Mapeamento estrito apenas das colunas permitidas; qualquer coluna pessoal é ignorada.
    header_map: dict[str, str] = {}
    for raw_col in reader.fieldnames:
        norm_col = raw_col.strip().lstrip("\ufeff").lower()
        canonical = _ALLOWED_COLUMN_ALIASES.get(norm_col)
        if canonical is not None and canonical not in header_map.values():
            header_map[raw_col] = canonical

    by_code, by_name = _build_muni_lookups()
    buckets: dict[tuple[str, str], _Bucket] = {}
    used_rows = 0
    skipped_rows = 0

    for row in reader:
        # Extrai exclusivamente chaves da whitelist; nenhuma coluna identificadora é copiada.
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
        bucket.indenizacao_total += _parse_decimal_br_or_en(clean.get("indenizacao_brl"))
        bucket.area_total += _parse_decimal_br_or_en(clean.get("area_ha"))

        year_raw = clean.get("ano") or clean.get("data_ref") or ""
        ym = _YEAR_RE.search(year_raw)
        if ym:
            bucket.anos.add(int(ym.group(1)))

        used_rows += 1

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

    return resumo, used_rows, skipped_rows


def _fetch_bytes_safe(url: str, *, timeout: float = 15.0) -> bytes:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme.lower() != "https" or not parsed.netloc:
        raise ValueError(f"URL SISSER deve usar https://: {url!r}")
    req = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json, text/csv, */*"},
        method="GET",
    )
    opener = urllib.request.build_opener(_NoRedirectHandler())
    with opener.open(req, timeout=timeout) as resp:
        data = resp.read(MAX_DOWNLOAD_BYTES + 1)
        if len(data) > MAX_DOWNLOAD_BYTES:
            raise RuntimeError("Recurso SISSER excedeu limite de tamanho seguro.")
        return bytes(data)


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
    uncompressed = json.dumps(
        sorted_resumo,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    compressed = _gzip_deterministic(uncompressed)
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
        "notas": [
            "Agregação estrita por codigo_ibge x cultura; colunas pessoais e identificadores "
            "de apólice são descartados imediatamente na leitura do CSV."
        ],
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
    parser.add_argument("--csv", type=Path, default=None, help="Arquivo CSV local do SISSER.")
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
        if args.csv is not None:
            raw_bytes = _read_bytes_nofollow(args.csv)
            try:
                text = raw_bytes.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = raw_bytes.decode("latin-1")
            resumo, _, _ = aggregate_sisser_csv(text)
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
