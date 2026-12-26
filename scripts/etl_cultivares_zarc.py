"""ETL limpo e Zero-PII do índice de cultivares ZARC (SISZARC — MAPA, CC-BY).

Decisão arquitetural:
Este script **evita expressamente** o CSV cartesiano de 1,42 GB do CKAN
(207,7 milhões de linhas com explosão município x decêndio x solo x cultivar).
Ele aceita apenas relatórios limpos por cultura/UF exportados do portal SISZARC
via ``--input-csv`` ou ``--input-json``, normaliza os campos permitidos,
deduplica e ordena deterministicamente.

Quando executado sem arquivo de entrada, grava um manifesto honesto com
``status = "aguardando_coleta"`` e ``cultivares-resumo.json.gz`` vazio (``{}``,
22 bytes) com SHA-256 real — nunca inventa cultivares.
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
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from campo_br.catalog.zarc import _VALID_UFS
from campo_br.core.zero_pii import detect_pii_in_string

ROOT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_PKG_DATA_DIR = ROOT_DIR / "src" / "campo_br" / "data"
DEFAULT_WEB_OUT_DIR = ROOT_DIR / "web" / "data" / "cultivares"

CULTIVARES_SCHEMA_VERSION = "campo-br-cultivares-v1"
CULTIVARES_FILENAME = "cultivares-resumo.json.gz"
CULTIVARES_MANIFEST_FILENAME = "cultivares-manifest.json"
CULTIVARES_FONTE = "MAPA SISZARC (CC-BY)"
SISZARC_PORTAL_URL = "https://indicadores.agricultura.gov.br/zarc/index.htm"
BRT_TZ = ZoneInfo("America/Sao_Paulo")
MAX_INPUT_BYTES = 50 * 1024 * 1024
MAX_WHEEL_DATA_BYTES = 500 * 1024

# Whitelist estrita de aliases de colunas permitidas (todas as demais são descartadas).
_ALLOWED_COLUMN_ALIASES: dict[str, str] = {
    "cultura": "cultura",
    "nm_cultura": "cultura",
    "nome_cultura": "cultura",
    "uf": "uf",
    "sg_uf": "uf",
    "estado": "uf",
    "grupo_ciclo": "grupo_ciclo",
    "grupo": "grupo_ciclo",
    "ciclo": "grupo_ciclo",
    "nm_grupo": "grupo_ciclo",
    "nm_ciclo": "grupo_ciclo",
    "grupo_maturacao": "grupo_ciclo",
    "cultivar": "cultivar",
    "nm_cultivar": "cultivar",
    "nome_cultivar": "cultivar",
    "obtentor_mantenedor": "obtentor_mantenedor",
    "obtentor": "obtentor_mantenedor",
    "mantenedor": "obtentor_mantenedor",
    "nm_obtentor": "obtentor_mantenedor",
    "nm_mantenedor": "obtentor_mantenedor",
    "portaria": "portaria",
    "nr_portaria": "portaria",
    "ato_portaria": "portaria",
    "safra": "safra",
    "nm_safra": "safra",
    "ano_safra": "safra",
}

_REQUIRED_FIELDS = ("cultura", "uf", "cultivar")
_WS_RE = re.compile(r"\s+")


def _clean_space(value: str) -> str:
    return _WS_RE.sub(" ", value).strip()


def _normalize_key(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return _clean_space(ascii_only).lower()


def _read_bytes_nofollow(path: Path, max_bytes: int = MAX_INPUT_BYTES) -> bytes:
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


def _safe_write_in_dir(base_dir: Path, filename: str, data: bytes) -> Path:
    base_dir.mkdir(parents=True, exist_ok=True)
    root = base_dir.resolve()
    target = base_dir / filename
    if not target.resolve().is_relative_to(root):
        raise ValueError(f"Caminho fora do diretório permitido: '{target}'.")
    _write_bytes_nofollow(target, data)
    return target


def _decode_text(raw: bytes) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def _normalize_record(raw_fields: Mapping[object, Any]) -> dict[str, str] | None:
    """Extrai exclusivamente campos da whitelist, valida UF e bloqueia PII."""
    clean: dict[str, str] = {}
    for raw_key, raw_val in raw_fields.items():
        if not isinstance(raw_key, str):
            continue
        norm_key = raw_key.strip().lstrip("\ufeff").lower()
        canonical = _ALLOWED_COLUMN_ALIASES.get(norm_key)
        if canonical is None or canonical in clean:
            continue
        if raw_val is None:
            text_val = ""
        elif isinstance(raw_val, bool):
            continue
        else:
            text_val = _clean_space(str(raw_val))
        if text_val and detect_pii_in_string(text_val) is not None:
            raise ValueError(f"Conteúdo rejeitado pela política Zero-PII no campo '{canonical}'.")
        clean[canonical] = text_val

    for req in _REQUIRED_FIELDS:
        if not clean.get(req):
            return None

    uf = clean["uf"].upper()
    if uf not in _VALID_UFS:
        return None

    return {
        "cultura": clean["cultura"],
        "uf": uf,
        "grupo_ciclo": clean.get("grupo_ciclo", ""),
        "cultivar": clean["cultivar"],
        "obtentor_mantenedor": clean.get("obtentor_mantenedor", ""),
        "portaria": clean.get("portaria", ""),
        "safra": clean.get("safra", ""),
        "fonte": CULTIVARES_FONTE,
    }


def _dedupe_and_index(
    records: list[dict[str, str]],
) -> tuple[dict[str, dict[str, list[dict[str, str]]]], int, int]:
    """Deduplica registros e indexa deterministicamente por ``UF -> cultura_key``."""
    seen: set[tuple[str, str, str, str, str, str, str]] = set()
    grouped: dict[str, dict[str, list[dict[str, str]]]] = {}
    unique_count = 0
    dup_count = 0

    for rec in records:
        dedupe_key = (
            rec["uf"],
            _normalize_key(rec["cultura"]),
            _normalize_key(rec["grupo_ciclo"]),
            _normalize_key(rec["cultivar"]),
            _normalize_key(rec["obtentor_mantenedor"]),
            _normalize_key(rec["portaria"]),
            _normalize_key(rec["safra"]),
        )
        if dedupe_key in seen:
            dup_count += 1
            continue
        seen.add(dedupe_key)
        unique_count += 1
        cult_key = dedupe_key[1]
        grouped.setdefault(rec["uf"], {}).setdefault(cult_key, []).append(rec)

    ordered: dict[str, dict[str, list[dict[str, str]]]] = {}
    for uf in sorted(grouped):
        ordered[uf] = {}
        for cult_key in sorted(grouped[uf]):
            rows = grouped[uf][cult_key]
            rows.sort(
                key=lambda r: (
                    _normalize_key(r["safra"]),
                    _normalize_key(r["grupo_ciclo"]),
                    _normalize_key(r["cultivar"]),
                    _normalize_key(r["obtentor_mantenedor"]),
                    _normalize_key(r["portaria"]),
                )
            )
            ordered[uf][cult_key] = rows

    return ordered, unique_count, dup_count


def normalize_cultivares_csv(
    text: str,
) -> tuple[dict[str, dict[str, list[dict[str, str]]]], int, int]:
    """Lê CSV limpo do SISZARC, normaliza, deduplica e retorna índice ``UF -> cultura``."""
    sample = text[:4096]
    delimiter = ";" if sample.count(";") >= sample.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    if not reader.fieldnames:
        return {}, 0, 0

    accepted: list[dict[str, str]] = []
    skipped = 0
    for row in reader:
        rec = _normalize_record(dict(row))
        if rec is None:
            skipped += 1
            continue
        accepted.append(rec)

    index, unique_count, dup_count = _dedupe_and_index(accepted)
    return index, unique_count, skipped + dup_count


def normalize_cultivares_json(
    text: str,
) -> tuple[dict[str, dict[str, list[dict[str, str]]]], int, int]:
    """Lê JSON limpo (lista de registros ou objeto com chave ``items``/``cultivares``)."""
    raw = json.loads(text)
    if isinstance(raw, list):
        rows_raw = raw
    elif isinstance(raw, dict):
        for candidate_key in ("cultivares", "items", "registros", "data"):
            if isinstance(raw.get(candidate_key), list):
                rows_raw = raw[candidate_key]
                break
        else:
            raise ValueError(
                "JSON SISZARC inválido: esperado lista ou objeto com chave 'cultivares'/'items'."
            )
    else:
        raise ValueError("JSON SISZARC inválido: esperado lista ou objeto.")

    accepted: list[dict[str, str]] = []
    skipped = 0
    for item in rows_raw:
        if not isinstance(item, dict):
            skipped += 1
            continue
        rec = _normalize_record(item)
        if rec is None:
            skipped += 1
            continue
        accepted.append(rec)

    index, unique_count, dup_count = _dedupe_and_index(accepted)
    return index, unique_count, skipped + dup_count


def _gzip_deterministic(payload_bytes: bytes) -> bytes:
    return gzip.compress(payload_bytes, compresslevel=9, mtime=0)


def write_cultivares_artifacts(
    index: dict[str, dict[str, list[dict[str, str]]]],
    *,
    pkg_data_dir: Path | None,
    web_out_dir: Path,
    gerado_em: str,
    status: str,
) -> dict[str, Any]:
    """Grava ``cultivares-resumo.json.gz`` e ``cultivares-manifest.json`` com SHA-256."""
    uncompressed = json.dumps(
        index,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    compressed = _gzip_deterministic(uncompressed)
    sha256 = hashlib.sha256(compressed).hexdigest().lower()

    _safe_write_in_dir(web_out_dir, CULTIVARES_FILENAME, compressed)

    embedded_in_wheel = False
    if pkg_data_dir is not None:
        if len(compressed) <= MAX_WHEEL_DATA_BYTES:
            _safe_write_in_dir(pkg_data_dir, CULTIVARES_FILENAME, compressed)
            embedded_in_wheel = True
        else:
            pkg_root = pkg_data_dir.resolve()
            pkg_data_path = pkg_data_dir / CULTIVARES_FILENAME
            if (
                pkg_data_path.resolve().is_relative_to(pkg_root)
                and pkg_data_path.exists()
                and not pkg_data_path.is_symlink()
            ):
                pkg_data_path.unlink()

    culturas_unicas: set[str] = set()
    cultivares_count = 0
    for uf_map in index.values():
        for cult_key, rows in uf_map.items():
            culturas_unicas.add(cult_key)
            cultivares_count += len(rows)

    manifest: dict[str, Any] = {
        "schema_version": CULTIVARES_SCHEMA_VERSION,
        "status": status,
        "gerado_em": gerado_em,
        "fonte": CULTIVARES_FONTE,
        "license": "CC-BY (MAPA Dados Abertos)",
        "portal_url": SISZARC_PORTAL_URL,
        "filename": CULTIVARES_FILENAME,
        "sha256": sha256,
        "size_bytes": len(compressed),
        "uncompressed_size_bytes": len(uncompressed),
        "ufs_count": len(index),
        "culturas_count": len(culturas_unicas),
        "cultivares_count": cultivares_count,
        "embedded_in_wheel": embedded_in_wheel,
        "notas": [
            "Evita expressamente o CSV cartesiano de 1,42 GB (207,7M linhas) do CKAN.",
            "Aceita apenas relatório limpo por cultura/UF exportado do SISZARC "
            "(--input-csv ou --input-json). Nunca inventa cultivares.",
        ],
    }
    manifest_bytes = (
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    _safe_write_in_dir(web_out_dir, CULTIVARES_MANIFEST_FILENAME, manifest_bytes)
    if pkg_data_dir is not None:
        _safe_write_in_dir(pkg_data_dir, CULTIVARES_MANIFEST_FILENAME, manifest_bytes)
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "ETL limpo do índice de cultivares ZARC/SISZARC "
            "(evita CSV cartesiano de 1,42 GB do CKAN)."
        )
    )
    input_group = parser.add_mutually_exclusive_group()
    input_group.add_argument(
        "--input-csv",
        type=Path,
        default=None,
        help="Relatório CSV limpo exportado do portal SISZARC.",
    )
    input_group.add_argument(
        "--input-json",
        type=Path,
        default=None,
        help="Relatório JSON limpo exportado do portal SISZARC.",
    )
    parser.add_argument("--pkg-data-dir", type=Path, default=DEFAULT_PKG_DATA_DIR)
    parser.add_argument("--web-out-dir", type=Path, default=DEFAULT_WEB_OUT_DIR)
    args = parser.parse_args(argv)

    gerado_em = datetime.now(UTC).astimezone(BRT_TZ).isoformat(timespec="seconds")
    index: dict[str, dict[str, list[dict[str, str]]]] = {}
    status = "aguardando_coleta"

    try:
        if args.input_csv is not None:
            raw_bytes = _read_bytes_nofollow(args.input_csv)
            index, unique_count, skipped = normalize_cultivares_csv(_decode_text(raw_bytes))
            status = "ok" if unique_count > 0 else "aguardando_coleta"
            print(
                f"[cultivares] CSV lido: {unique_count} registros únicos, "
                f"{skipped} ignorados/duplic.",
                file=sys.stderr,
            )
        elif args.input_json is not None:
            raw_bytes = _read_bytes_nofollow(args.input_json)
            index, unique_count, skipped = normalize_cultivares_json(_decode_text(raw_bytes))
            status = "ok" if unique_count > 0 else "aguardando_coleta"
            print(
                f"[cultivares] JSON lido: {unique_count} registros únicos, "
                f"{skipped} ignorados/duplic.",
                file=sys.stderr,
            )

        manifest = write_cultivares_artifacts(
            index,
            pkg_data_dir=args.pkg_data_dir,
            web_out_dir=args.web_out_dir,
            gerado_em=gerado_em,
            status=status,
        )
    except (ValueError, json.JSONDecodeError, csv.Error) as exc:
        print(f"ERRO [cultivares]: {exc}", file=sys.stderr)
        return 1

    print(
        f"OK [cultivares]: status={manifest['status']} ufs={manifest['ufs_count']} "
        f"culturas={manifest['culturas_count']} cultivares={manifest['cultivares_count']} "
        f"size_bytes={manifest['size_bytes']} sha256={manifest['sha256'][:12]}…"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
