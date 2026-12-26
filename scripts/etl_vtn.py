"""ETL de referência fiscal de Valor da Terra Nua (VTN) da Receita Federal.

Extrai tabela textual de VTN por hectare nas 6 aptidões agrícolas oficiais:
- ``lavoura_aptidao_boa``
- ``lavoura_aptidao_regular``
- ``lavoura_aptidao_restrita``
- ``pastagem_plantada``
- ``silvicultura_pastagem_natural``
- ``preservacao_fauna_flora``

Normaliza município + UF para código IBGE de 7 dígitos via ``municipios-agro.json.gz``,
usando aritmética exata ``Decimal`` (zero ``float``).

Se nenhum PDF/texto oficial for fornecido ou baixável, gera manifesto honesto com
``status = "aguardando_coleta"`` e ``vtn-referencia.json.gz`` vazio (``{}``) com SHA-256
real do arquivo compactado.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
import sys
import unicodedata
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
DEFAULT_WEB_OUT_DIR = ROOT_DIR / "web" / "data" / "vtn"

VTN_SCHEMA_VERSION = "campo-br-vtn-v1"
VTN_FILENAME = "vtn-referencia.json.gz"
VTN_MANIFEST_FILENAME = "vtn-manifest.json"
VTN_FONTE = "Receita Federal do Brasil (RFB) — Tabela de VTN 2026 para fins de ITR"
VTN_2026_PDF_URL = (
    "https://www.gov.br/receitafederal/pt-br/centrais-de-conteudo/publicacoes/"
    "documentos-tecnicos/vtn/tabela-vtn-2026-para-publicacao-6.pdf"
)
VTN_AVISO_LEGAL = (
    "Referência fiscal de VTN informada à Receita Federal para o ITR — "
    "não representa avaliação de mercado ou laudo agronômico."
)
BRT_TZ = ZoneInfo("America/Sao_Paulo")
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
MAX_PDF_BYTES = 20 * 1024 * 1024
MAX_WHEEL_DATA_BYTES = 500 * 1024

APTIDOES_KEYS: tuple[str, ...] = (
    "lavoura_aptidao_boa",
    "lavoura_aptidao_regular",
    "lavoura_aptidao_restrita",
    "pastagem_plantada",
    "silvicultura_pastagem_natural",
    "preservacao_fauna_flora",
)

# Grafias históricas usadas pela RFB em 2026 para municípios IBGE já existentes.
_RFB_TO_IBGE_ALIASES: dict[tuple[str, str], str] = {
    ("MG", "amparo da serra"): "amparo do serra",
    ("MG", "brasopolis"): "brazopolis",
    ("MT", "santo antonio do leverger"): "santo antonio de leverger",
    ("PA", "eldorado dos carajas"): "eldorado do carajas",
    ("PA", "santa isabel do para"): "santa izabel do para",
    ("RJ", "parati"): "paraty",
    ("RS", "santana do livramento"): "sant'ana do livramento",
    ("SC", "balneario de picarras"): "balneario picarras",
    ("TO", "fortaleza do tabocao"): "tabocao",
}

# Token de valor RFB: número BR com 2 casas decimais, "s/informação" ou "-".
_VAL_TOKEN_PAT = r"(?:\d{1,3}(?:\.\d{3})*,\d{2}|\d+,\d{2}|s/informa[cç][aã]o|-)"
_MONEY_TOKEN_RE = re.compile(_VAL_TOKEN_PAT, re.IGNORECASE)
# Layout oficial RFB 2026: "UF MUNICIPIO v1 v2 v3 v4 v5 v6 [1|2]"
_RFB_UF_FIRST_ROW_RE = re.compile(
    rf"^(?P<uf>[A-Z]{{2}})\s+(?P<muni>.+?)\s+"
    rf"(?P<vals>(?:{_VAL_TOKEN_PAT}\s+){{5}}{_VAL_TOKEN_PAT})\s+(?P<fonte>[12])$",
    re.IGNORECASE,
)
# Layout legado suportado por fixtures/testes: "Nome do Município / UF  12.345,67 ..."
_ROW_LINE_RE = re.compile(
    r"^(?P<muni>[A-Za-zÀ-ÖØ-öø-ÿ0-9'\u2019.\-\s]+?)\s*(?:[/-]\s*|\s+)(?P<uf>[A-Z]{2})\s+(?P<vals>.+)$"
)
_YEAR_RE = re.compile(
    r"(?:vtn|exerc[ií]cio|ano(?:\s+base|\s+de\s+refer[eê]ncia)?)\D{0,20}\b(20\d{2})\b",
    re.IGNORECASE,
)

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


def _normalize_text(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", ascii_only).strip().lower()


def _normalize_text_loose(value: str) -> str:
    base = _normalize_text(value)
    base = base.replace("'", " ").replace("\u2019", " ").replace("-", " ").replace(".", " ")
    return re.sub(r"\s+", " ", base).strip()


def _parse_br_money(token: str) -> str | None:
    cleaned = token.strip()
    if not cleaned or cleaned == "-" or _normalize_text(cleaned).startswith("s/informa"):
        return None
    normalized = cleaned.replace(".", "").replace(",", ".")
    try:
        dec = Decimal(normalized)
        if not dec.is_finite() or dec <= Decimal("0"):
            return None
        return format(dec.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), "f")
    except InvalidOperation:
        return None


def _read_bytes_nofollow(path: Path, max_bytes: int = MAX_PDF_BYTES) -> bytes:
    return _fs_read_bytes_nofollow(path, max_bytes)


def _build_muni_lookups() -> tuple[dict[tuple[str, str], str], dict[tuple[str, str], str]]:
    exact: dict[tuple[str, str], str] = {}
    loose: dict[tuple[str, str], str] = {}
    for muni in list_all_municipios():
        code = str(muni.code_muni)
        exact[(muni.uf, _normalize_text(muni.name))] = code
        loose[(muni.uf, _normalize_text_loose(muni.name))] = code
    return exact, loose


def _resolve_ibge(
    uf_raw: str,
    muni_raw: str,
    exact_lookup: dict[tuple[str, str], str],
    loose_lookup: dict[tuple[str, str], str],
) -> str | None:
    norm_muni = _normalize_text(muni_raw)
    hit = exact_lookup.get((uf_raw, norm_muni))
    if hit is not None:
        return hit
    alias = _RFB_TO_IBGE_ALIASES.get((uf_raw, norm_muni))
    if alias is not None:
        hit = exact_lookup.get((uf_raw, _normalize_text(alias)))
        if hit is not None:
            return hit
    return loose_lookup.get((uf_raw, _normalize_text_loose(muni_raw)))


def parse_vtn_text(
    text: str,
    *,
    ano_referencia: int | None = None,
    default_uf: str | None = None,
) -> tuple[dict[str, dict[str, Any]], int | None, int]:
    """Extrai registros de VTN por código IBGE a partir de texto tabular da RFB.

    Suporta o layout oficial RFB 2026 (``UF MUNICIPIO v1..v6 fonte``) e o layout
    legado (``MUNICIPIO / UF v1..v6``). Retorna ``(registros_por_ibge, ano_detectado,
    linhas_ignoradas)``.
    """
    exact_lookup, loose_lookup = _build_muni_lookups()
    uf_fallback = default_uf.strip().upper() if default_uf else None
    detected_year = ano_referencia
    if detected_year is None:
        year_match = _YEAR_RE.search(text)
        if year_match:
            detected_year = int(year_match.group(1))

    records: dict[str, dict[str, Any]] = {}
    skipped = 0

    for raw_line in text.splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip()
        if not line or line.startswith("UF ") or line == "UF":
            continue

        rfb_match = _RFB_UF_FIRST_ROW_RE.match(line)
        if rfb_match is not None and rfb_match.group("uf").upper() in VALID_UFS:
            uf_raw = rfb_match.group("uf").upper()
            muni_raw = rfb_match.group("muni").strip(" -/")
            vals_raw = _MONEY_TOKEN_RE.findall(rfb_match.group("vals"))
            if len(vals_raw) != 6:
                skipped += 1
                continue
        else:
            match = _ROW_LINE_RE.match(line)
            if match is None:
                if uf_fallback not in VALID_UFS:
                    continue
                tokens = _MONEY_TOKEN_RE.findall(line)
                if len(tokens) < 6:
                    continue
                first_val_idx = line.find(tokens[0])
                if first_val_idx <= 0:
                    continue
                muni_raw = line[:first_val_idx].strip(" -/")
                uf_raw = str(uf_fallback)
                vals_raw = tokens[-6:]
            else:
                muni_raw = match.group("muni").strip(" -/")
                uf_raw = match.group("uf").strip().upper()
                if uf_raw not in VALID_UFS:
                    continue
                vals_raw = _MONEY_TOKEN_RE.findall(match.group("vals"))
                if len(vals_raw) < 6:
                    skipped += 1
                    continue
                vals_raw = vals_raw[:6]

        ibge = _resolve_ibge(uf_raw, muni_raw, exact_lookup, loose_lookup)
        if ibge is None:
            skipped += 1
            continue

        if ibge in records:
            skipped += 1
            continue

        aptidoes: dict[str, str | None] = {
            key: _parse_br_money(token) for key, token in zip(APTIDOES_KEYS, vals_raw, strict=True)
        }
        if all(v is None for v in aptidoes.values()):
            skipped += 1
            continue

        records[ibge] = {
            "codigo_ibge": ibge,
            "uf": uf_raw,
            "municipio": muni_raw,
            "ano_referencia": detected_year,
            "aptidoes_brl_ha": aptidoes,
        }

    return records, detected_year, skipped


def extract_text_from_pdf(pdf_bytes_or_path: bytes | Path) -> str:
    """Extrai texto de PDF usando ``pypdf`` (extra opcional ``[etl]``)."""
    import io

    try:
        from pypdf import PdfReader  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "Dependência opcional 'pypdf' ausente. Instale com: uv sync --extra etl"
        ) from exc

    pdf_bytes = (
        pdf_bytes_or_path
        if isinstance(pdf_bytes_or_path, bytes)
        else _read_bytes_nofollow(pdf_bytes_or_path)
    )
    reader = PdfReader(io.BytesIO(pdf_bytes))
    pages_text: list[str] = []
    for page in reader.pages:
        pages_text.append(page.extract_text() or "")
    return "\n".join(pages_text)


def download_pdf_safe(url: str, *, timeout: float = 15.0) -> bytes:
    """Baixa PDF oficial via HTTPS ``.gov.br`` sem seguir redirecionamentos."""
    safe_url = assert_safe_https_gov_url(url)
    _, data = http_get_bytes_with_backoff(
        safe_url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/pdf"},
        timeout=timeout,
        max_bytes=MAX_PDF_BYTES,
    )
    return data


def _gzip_deterministic(payload_bytes: bytes) -> bytes:
    return gzip.compress(payload_bytes, compresslevel=9, mtime=0)


def write_vtn_artifacts(
    records: dict[str, dict[str, Any]],
    *,
    pkg_data_dir: Path | None,
    web_out_dir: Path,
    gerado_em: str,
    status: str,
    ano_referencia: int | None = None,
    fonte: str = VTN_FONTE,
) -> dict[str, Any]:
    """Grava ``vtn-referencia.json.gz`` e ``vtn-manifest.json`` com SHA-256."""
    sorted_records = {k: records[k] for k in sorted(records)}
    uncompressed = json.dumps(
        sorted_records,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    compressed = _gzip_deterministic(uncompressed)
    sha256 = hashlib.sha256(compressed).hexdigest().lower()

    web_out_dir.mkdir(parents=True, exist_ok=True)
    web_root = web_out_dir.resolve()
    web_data_path = web_out_dir / VTN_FILENAME
    if not web_data_path.resolve().is_relative_to(web_root):
        raise ValueError(f"Caminho VTN inválido: '{web_data_path}'.")
    _write_bytes_nofollow(web_data_path, compressed)

    embedded_in_wheel = False
    if pkg_data_dir is not None:
        pkg_data_dir.mkdir(parents=True, exist_ok=True)
        pkg_root = pkg_data_dir.resolve()
        pkg_data_path = pkg_data_dir / VTN_FILENAME
        if not pkg_data_path.resolve().is_relative_to(pkg_root):
            raise ValueError(f"Caminho VTN de pacote inválido: '{pkg_data_path}'.")
        if len(compressed) <= MAX_WHEEL_DATA_BYTES:
            _write_bytes_nofollow(pkg_data_path, compressed)
            embedded_in_wheel = True
        elif pkg_data_path.exists() and not pkg_data_path.is_symlink():
            pkg_data_path.unlink()

    manifest: dict[str, Any] = {
        "schema_version": VTN_SCHEMA_VERSION,
        "status": status,
        "gerado_em": gerado_em,
        "ano_referencia": ano_referencia,
        "fonte": fonte,
        "aviso_legal": VTN_AVISO_LEGAL,
        "filename": VTN_FILENAME,
        "sha256": sha256,
        "size_bytes": len(compressed),
        "uncompressed_size_bytes": len(uncompressed),
        "municipios_count": len(sorted_records),
        "embedded_in_wheel": embedded_in_wheel,
        "aptidoes": list(APTIDOES_KEYS),
    }
    manifest_bytes = (
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    _write_bytes_nofollow(web_out_dir / VTN_MANIFEST_FILENAME, manifest_bytes)
    if pkg_data_dir is not None:
        _write_bytes_nofollow(pkg_data_dir / VTN_MANIFEST_FILENAME, manifest_bytes)
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="ETL de referência fiscal VTN/ITR (Receita Federal) para JSON.gz com SHA-256."
    )
    parser.add_argument("--pdf", type=Path, default=None, help="Caminho para PDF oficial da RFB.")
    parser.add_argument(
        "--text-file",
        type=Path,
        default=None,
        help="Arquivo textual pré-extraído de tabela VTN (útil para validação/testes).",
    )
    parser.add_argument("--url", type=str, default=None, help="URL HTTPS opcional de PDF oficial.")
    parser.add_argument("--ano", type=int, default=None, help="Ano de referência (ex.: 2026).")
    parser.add_argument(
        "--default-uf",
        type=str,
        default=None,
        help="UF padrão se omitida nas linhas.",
    )
    parser.add_argument("--pkg-data-dir", type=Path, default=DEFAULT_PKG_DATA_DIR)
    parser.add_argument("--web-out-dir", type=Path, default=DEFAULT_WEB_OUT_DIR)
    parser.add_argument("--timeout", type=float, default=15.0)
    args = parser.parse_args(argv)

    gerado_em = datetime.now(UTC).astimezone(BRT_TZ).isoformat(timespec="seconds")
    records: dict[str, dict[str, Any]] = {}
    detected_year = args.ano
    status = "aguardando_coleta"

    try:
        if args.text_file is not None:
            raw_text = _read_bytes_nofollow(args.text_file).decode("utf-8")
            records, detected_year, _ = parse_vtn_text(
                raw_text, ano_referencia=args.ano, default_uf=args.default_uf
            )
            status = "ok" if records else "aguardando_coleta"
        elif args.pdf is not None:
            raw_text = extract_text_from_pdf(args.pdf)
            records, detected_year, _ = parse_vtn_text(
                raw_text, ano_referencia=args.ano, default_uf=args.default_uf
            )
            status = "ok" if records else "aguardando_coleta"
        elif args.url:
            pdf_bytes = download_pdf_safe(args.url, timeout=args.timeout)
            raw_text = extract_text_from_pdf(pdf_bytes)
            records, detected_year, _ = parse_vtn_text(
                raw_text, ano_referencia=args.ano, default_uf=args.default_uf
            )
            status = "ok" if records else "aguardando_coleta"
    except Exception as exc:
        print(
            f"[vtn] Coleta indisponível ({exc}); gerando manifesto aguardando_coleta.",
            file=sys.stderr,
        )
        records = {}
        status = "aguardando_coleta"

    manifest = write_vtn_artifacts(
        records,
        pkg_data_dir=args.pkg_data_dir,
        web_out_dir=args.web_out_dir,
        gerado_em=gerado_em,
        status=status,
        ano_referencia=detected_year,
    )
    print(
        f"OK [vtn]: status={manifest['status']} municipios={manifest['municipios_count']} "
        f"size_bytes={manifest['size_bytes']} sha256={manifest['sha256'][:12]}…"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
