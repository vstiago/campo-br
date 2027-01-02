#!/usr/bin/env python3
"""ETL offline/anual Zero-PII de Tarifas Homologadas ANEEL (B2 Rural e A4 Verde Fora Ponta).

Processa os conjuntos públicos de Dados Abertos da ANEEL 100% em ``stdlib``
(``csv``, ``gzip``, ``zipfile``, ``Decimal`` com ``ROUND_HALF_UP``, zero ``float``)
e gera artefatos compactos e verificáveis por SHA-256:

- ``src/campo_br/data/aneel-tarifas-rurais.json.gz`` (gzip determinístico, ``<= 500 KB``)
- ``src/campo_br/data/aneel-manifest.json`` (``schema_version = "campo-br-aneel-v1"``)

Segurança e Zero-PII:
- ``NumCNPJDistribuidora`` / ``NumCNPJ`` são usados exclusivamente como chave efêmera
  de join em memória e descartados imediatamente em ``finally:``; nenhum CNPJ de
  14 dígitos é persistido nos artefatos ou logs.
- Leitura de CSV/GZ/ZIP protegida por ``O_NOFOLLOW``, verificação de tipo regular e
  teto rígido contra zip-bomb / gzip-bomb.
- Falha fechada (``return 1``, sem sobrescrever artefatos existentes) quando arquivos
  locais explícitos (``--tarifas-csv`` / ``--indger-csv``) forem inválidos.
- Degradação graciosa para ``status = "aguardando_coleta"`` apenas em ``--no-network``
  ou indisponibilidade de rede no probe CKAN.
"""

from __future__ import annotations

import argparse
import codecs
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
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any, BinaryIO

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from campo_br.catalog._fs import (  # noqa: E402
    assert_safe_https_gov_url,
    http_get_bytes_with_backoff,
    write_bytes_nofollow,
)
from campo_br.catalog.municipios import list_all_municipios  # noqa: E402

BRT_TZ = timezone(timedelta(hours=-3))
ANEEL_SCHEMA_VERSION = "campo-br-aneel-v1"
ANEEL_FILENAME = "aneel-tarifas-rurais.json.gz"
ANEEL_MANIFEST_FILENAME = "aneel-manifest.json"
ANEEL_FONTE = "ANEEL — Tarifas Homologadas e INDGER (Dados Abertos)"
ANEEL_LICENSE = "Dados Abertos ANEEL (Lei 12.527/2011)"
ANEEL_SOURCE_URL = (
    "https://dadosabertos.aneel.gov.br/dataset/tarifas-distribuidoras-energia-eletrica"
)
ANEEL_TARIFAS_RESOURCE_URL = (
    "https://dadosabertos.aneel.gov.br/dataset/tarifas-distribuidoras-energia-eletrica/"
    "resource/fcf2906c-7c32-4b9b-a637-054e7a5234f4/download/"
    "tarifas-homologadas-distribuidoras-energia-eletrica.csv"
)
ANEEL_INDGER_PACKAGE_URL = (
    "https://dadosabertos.aneel.gov.br/api/3/action/package_show?"
    "id=indger-indicadores-gerenciais-da-distribuicao"
)

MAX_DOWNLOAD_BYTES = 300 * 1024 * 1024
MAX_UNCOMPRESSED_CSV_BYTES = 512 * 1024 * 1024
MAX_WHEEL_DATA_BYTES = 500 * 1024
_GZIP_MAGIC = b"\x1f\x8b"
_ZIP_MAGIC = b"PK\x03\x04"

_MIL = Decimal("1000")
_Q4 = Decimal("0.0001")
_ZERO = Decimal("0")

_CNPJ_FMT_RE = re.compile(r"\b\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\b")
_CPF_FMT_RE = re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")
_DIGITS_11_14_RE = re.compile(r"(?<!\d)\d{11,14}(?!\d)")
_ISO_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[T ].*)?$")
_BR_DATE_RE = re.compile(r"^(\d{2})/(\d{2})/(\d{4})(?:\s.*)?$")
_COMPACT_DATE_RE = re.compile(r"^(\d{4})(\d{2})(\d{2})$")

_TARIFA_ALIASES: dict[str, str] = {
    "sigagente": "sigla",
    "sig_agente": "sigla",
    "numcnpjdistribuidora": "cnpj",
    "num_cnpj_distribuidora": "cnpj",
    "cnpjdistribuidora": "cnpj",
    "cnpj": "cnpj",
    "dscreh": "reh",
    "dsc_reh": "reh",
    "reh": "reh",
    "datiniciovigencia": "vi",
    "dat_inicio_vigencia": "vi",
    "datfimvigencia": "vf",
    "dat_fim_vigencia": "vf",
    "dscbasetarifaria": "base",
    "dsc_base_tarifaria": "base",
    "dscsubgrupo": "subgrupo",
    "dsc_subgrupo": "subgrupo",
    "dscmodalidadetarifaria": "modalidade",
    "dsc_modalidade_tarifaria": "modalidade",
    "dscclasse": "classe",
    "dsc_classe": "classe",
    "dscsubclasse": "subclasse",
    "dsc_subclasse": "subclasse",
    "dscdetalhe": "detalhe",
    "dsc_detalhe": "detalhe",
    "nompostotarifario": "posto",
    "nom_posto_tarifario": "posto",
    "dscunidadeterciaria": "unidade",
    "dsc_unidade_terciaria": "unidade",
    "sigagenteacessante": "acessante",
    "sig_agente_acessante": "acessante",
    "vlrtusd": "tusd",
    "vlr_tusd": "tusd",
    "vlrte": "te",
    "vlr_te": "te",
}

_INDGER_ALIASES: dict[str, str] = {
    "numcnpj": "cnpj",
    "num_cnpj": "cnpj",
    "numcnpjdistribuidora": "cnpj",
    "cnpj": "cnpj",
    "sigagente": "sigla",
    "sig_agente": "sigla",
    "nomagente": "nome",
    "nom_agente": "nome",
    "nomtipooutorga": "tipo_outorga",
    "nom_tipo_outorga": "tipo_outorga",
    "codmunicipio": "codigo_ibge",
    "cod_municipio": "codigo_ibge",
    "codmunicipioibge": "codigo_ibge",
    "cod_municipio_ibge": "codigo_ibge",
    "codibge": "codigo_ibge",
    "qtducativo": "uc_total",
    "qtd_uc_ativo": "uc_total",
    "qtducativorural": "uc_rural",
    "qtd_uc_ativo_rural": "uc_rural",
}


@dataclass(frozen=True)
class _TarifaRow:
    cnpj: str
    sigla: str
    reh: str
    vi: date
    vf: date | None
    tusd: Decimal
    te: Decimal
    class_rank: int = 0


@dataclass
class _DistAccum:
    cnpj: str
    sigla: str = ""
    nome: str = ""
    tipo: str = "concessionaria"
    b2_rows: list[_TarifaRow] = field(default_factory=list)
    a4_fp_rows: list[_TarifaRow] = field(default_factory=list)


def _normalize_text(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = ascii_only.replace("_", " ").replace("-", " ")
    return " ".join(cleaned.lower().split())


def _normalize_header(raw: str) -> str:
    norm = raw.lstrip("\ufeff").strip().lower()
    decomposed = unicodedata.normalize("NFKD", norm)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9_]", "", ascii_only)


def _normalize_cnpj_key(raw: str | None) -> str:
    if not raw:
        return ""
    digits = re.sub(r"\D", "", raw)
    if len(digits) in {11, 14}:
        return digits
    if 8 <= len(digits) < 14:
        return digits.zfill(14)
    return ""


def _sanitize_label(raw: str) -> str:
    cleaned = _CNPJ_FMT_RE.sub("", raw)
    cleaned = _CPF_FMT_RE.sub("", cleaned)
    cleaned = _DIGITS_11_14_RE.sub("", cleaned)
    cleaned = re.sub(r"\s*[-\u2013—|/]+\s*$", "", cleaned)
    cleaned = re.sub(r"^\s*[-\u2013—|/]+\s*", "", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _classify_tipo_outorga(raw: str) -> str:
    norm = _normalize_text(raw)
    if "permiss" in norm or "coop" in norm:
        return "permissionaria"
    if "concess" in norm:
        return "concessionaria"
    return "concessionaria"


def _parse_date(raw: str | None) -> date | None:
    if not raw:
        return None
    text = raw.strip()
    if not text:
        return None
    m_iso = _ISO_DATE_RE.match(text)
    if m_iso:
        try:
            return date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
        except ValueError:
            return None
    m_br = _BR_DATE_RE.match(text)
    if m_br:
        try:
            return date(int(m_br.group(3)), int(m_br.group(2)), int(m_br.group(1)))
        except ValueError:
            return None
    m_cmp = _COMPACT_DATE_RE.match(text)
    if m_cmp:
        try:
            return date(int(m_cmp.group(1)), int(m_cmp.group(2)), int(m_cmp.group(3)))
        except ValueError:
            return None
    return None


def _parse_decimal(raw: str | None) -> Decimal | None:
    if not raw:
        return None
    text = raw.strip().replace(" ", "")
    if not text or text in {"-", "N/A", "n/a"}:
        return None
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        text = text.replace(",", ".")
    try:
        dec = Decimal(text)
    except InvalidOperation:
        return None
    return dec if dec.is_finite() else None


def _parse_uc_count(raw: str | None) -> int:
    dec = _parse_decimal(raw)
    if dec is None or dec <= _ZERO:
        return 0
    return int(dec.to_integral_value(rounding=ROUND_HALF_UP))


def _q4_str(value: Decimal) -> str:
    return format(value.quantize(_Q4, rounding=ROUND_HALF_UP), "f")


def _mwh_to_kwh_str(value_mwh: Decimal) -> str:
    return _q4_str(value_mwh / _MIL)


class _BoundedPrefixBinaryReader(io.RawIOBase):
    """Stream binário com prefixo em memória e teto rígido contra zip/gzip-bomb."""

    def __init__(
        self,
        stream: BinaryIO,
        prefix: bytes,
        *,
        max_bytes: int,
        close_callback: Any,
    ) -> None:
        self._stream = stream
        self._prefix = prefix
        self._prefix_pos = 0
        self._max_bytes = max_bytes
        self._read_total = len(prefix)
        self._close_callback = close_callback
        if self._read_total > self._max_bytes:
            raise ValueError("Conteúdo excede limite seguro de descompressão.")

    def readable(self) -> bool:
        return True

    def read(self, size: int = -1) -> bytes:
        chunks: list[bytes] = []
        remaining = size
        if self._prefix_pos < len(self._prefix):
            if remaining is None or remaining < 0:
                chunk = self._prefix[self._prefix_pos :]
                self._prefix_pos = len(self._prefix)
                chunks.append(chunk)
            else:
                end = min(self._prefix_pos + remaining, len(self._prefix))
                chunk = self._prefix[self._prefix_pos : end]
                self._prefix_pos = end
                chunks.append(chunk)
                remaining -= len(chunk)
                if remaining == 0:
                    return b"".join(chunks)

        left = max(self._max_bytes - self._read_total, 0) + 1
        raw = (
            self._stream.read(left)
            if remaining is None or remaining < 0
            else self._stream.read(min(remaining, left))
        )
        if raw:
            self._read_total += len(raw)
            if self._read_total > self._max_bytes:
                raise ValueError("Fluxo descompactado excede limite seguro.")
            chunks.append(raw)
        return b"".join(chunks)

    def readinto(self, b: Any) -> int:
        data = self.read(len(b))
        n = len(data)
        b[:n] = data
        return n

    def close(self) -> None:
        if not self.closed:
            try:
                self._close_callback()
            finally:
                super().close()


def _detect_delimiter(probe: bytes, encoding: str) -> str:
    sample = probe[:8192].decode(encoding, errors="replace")
    return ";" if sample.count(";") >= sample.count(",") else ","


@contextmanager
def _open_csv_or_zip_reader_nofollow(
    path: Path,
    *,
    allow_zip: bool = False,
) -> Iterator[csv.DictReader[str]]:
    """Abre ``.csv``, ``.gz`` ou ``.zip`` (com CSV) via ``O_NOFOLLOW`` e teto de bytes."""
    if path.is_symlink():
        raise ValueError("Symlink recusado por segurança.")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(path), flags)
    except OSError as exc:
        raise ValueError("Falha ao abrir arquivo com O_NOFOLLOW.") from exc

    fd_owned = False
    raw_fh: BinaryIO | None = None
    gz_fh: gzip.GzipFile | None = None
    zf: zipfile.ZipFile | None = None
    member_fh: BinaryIO | None = None
    wrapper: io.TextIOWrapper | None = None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise ValueError("Destino não é arquivo regular.")
        if st.st_size > MAX_DOWNLOAD_BYTES:
            raise ValueError("Arquivo excede limite seguro de leitura.")
        raw_fh = os.fdopen(fd, "rb")
        fd_owned = True
        magic = raw_fh.read(4)
        raw_fh.seek(0)

        active_stream: BinaryIO
        if allow_zip and (magic == _ZIP_MAGIC or path.suffix.lower() == ".zip"):
            zf = zipfile.ZipFile(raw_fh, mode="r")
            csv_members = [
                info
                for info in zf.infolist()
                if not info.is_dir() and info.filename.lower().endswith(".csv")
            ]
            if not csv_members:
                raise ValueError("Arquivo ZIP não contém CSV válido.")
            target = max(csv_members, key=lambda info: info.file_size)
            if target.file_size > MAX_UNCOMPRESSED_CSV_BYTES:
                raise ValueError("Membro CSV do ZIP excede limite seguro.")
            member_fh = zf.open(target, "r")  # type: ignore[assignment]
            active_stream = member_fh  # type: ignore[assignment]
        elif magic[:2] == _GZIP_MAGIC or path.suffix.lower() == ".gz":
            gz_fh = gzip.GzipFile(fileobj=raw_fh, mode="rb")
            active_stream = gz_fh  # type: ignore[assignment]
        else:
            active_stream = raw_fh

        probe = active_stream.read(256 * 1024)
        try:
            codecs.getincrementaldecoder("utf-8-sig")().decode(probe, final=False)
            encoding = "utf-8-sig"
        except UnicodeDecodeError:
            encoding = "latin-1"
        delimiter = _detect_delimiter(probe, encoding)

        def _close_all() -> None:
            try:
                if member_fh is not None:
                    member_fh.close()
            finally:
                try:
                    if zf is not None:
                        zf.close()
                finally:
                    try:
                        if gz_fh is not None:
                            gz_fh.close()
                    finally:
                        if raw_fh is not None:
                            raw_fh.close()

        bounded = _BoundedPrefixBinaryReader(
            active_stream,
            probe,
            max_bytes=MAX_UNCOMPRESSED_CSV_BYTES,
            close_callback=_close_all,
        )
        buffered = io.BufferedReader(bounded)
        wrapper = io.TextIOWrapper(buffered, encoding=encoding, newline="", errors="replace")
    except Exception:
        try:
            if member_fh is not None:
                member_fh.close()
        finally:
            try:
                if zf is not None:
                    zf.close()
            finally:
                try:
                    if gz_fh is not None:
                        gz_fh.close()
                finally:
                    if raw_fh is not None:
                        raw_fh.close()
                    elif not fd_owned:
                        os.close(fd)
        raise

    with wrapper:
        yield csv.DictReader(wrapper, delimiter=delimiter)


def _map_headers(
    fieldnames: list[str] | tuple[str, ...] | Any,
    aliases: dict[str, str],
) -> dict[str, str]:
    header_map: dict[str, str] = {}
    if not fieldnames:
        return header_map
    used_canon: set[str] = set()
    for raw_col in fieldnames:
        norm = _normalize_header(str(raw_col))
        canon = aliases.get(norm)
        if canon is not None and canon not in used_canon:
            header_map[str(raw_col)] = canon
            used_canon.add(canon)
    return header_map


def _a4_class_rank(classe: str, subclasse: str) -> int | None:
    """Retorna prioridade determinística para A4 Verde Fora Ponta (ou ``None`` se excluída)."""
    if classe == "rural":
        if subclasse == "rural":
            return 0
        if subclasse in {"", "nao se aplica"}:
            return 1
        return None
    if classe in {"", "nao se aplica"} and subclasse in {"", "nao se aplica"}:
        return 2
    return None


def _select_active_row(rows: list[_TarifaRow], data_ref: date | None) -> _TarifaRow | None:
    if not rows:
        return None
    if data_ref is not None:
        active = [r for r in rows if r.vi <= data_ref and (r.vf is None or data_ref <= r.vf)]
        if active:
            return max(active, key=lambda r: (r.vi, r.vf or date.max, -r.class_rank, r.reh))
    return max(rows, key=lambda r: (r.vi, r.vf or date.max, -r.class_rank, r.reh))


def _is_tarifa_base_valida(clean: dict[str, str]) -> bool:
    base = _normalize_text(clean.get("base", ""))
    if base != "tarifa de aplicacao":
        return False
    detalhe = _normalize_text(clean.get("detalhe", ""))
    if detalhe and detalhe != "nao se aplica":
        return False
    acessante = _normalize_text(clean.get("acessante", ""))
    if acessante and acessante != "nao se aplica":
        return False
    unidade = _normalize_text(clean.get("unidade", ""))
    return unidade == "mwh"


def _load_tarifas(
    path: Path,
    dists_by_cnpj: dict[str, _DistAccum],
) -> int:
    matched_rows = 0
    with _open_csv_or_zip_reader_nofollow(path, allow_zip=False) as reader:
        header_map = _map_headers(reader.fieldnames, _TARIFA_ALIASES)
        if not header_map:
            raise ValueError("Cabeçalho inválido no CSV de tarifas ANEEL.")
        for row in reader:
            clean = {canon: (row.get(orig) or "").strip() for orig, canon in header_map.items()}
            if not _is_tarifa_base_valida(clean):
                continue
            cnpj = _normalize_cnpj_key(clean.get("cnpj"))
            if not cnpj:
                continue
            vi = _parse_date(clean.get("vi"))
            if vi is None:
                continue
            vf = _parse_date(clean.get("vf"))
            tusd = _parse_decimal(clean.get("tusd"))
            te = _parse_decimal(clean.get("te"))
            if tusd is None or te is None or tusd < _ZERO or te < _ZERO:
                continue

            subgrupo = _normalize_text(clean.get("subgrupo", ""))
            modalidade = _normalize_text(clean.get("modalidade", ""))
            classe = _normalize_text(clean.get("classe", ""))
            subclasse = _normalize_text(clean.get("subclasse", ""))
            posto = _normalize_text(clean.get("posto", ""))

            is_b2_rural = (
                subgrupo == "b2"
                and modalidade == "convencional"
                and classe == "rural"
                and subclasse == "rural"
            )
            a4_rank = (
                _a4_class_rank(classe, subclasse)
                if subgrupo == "a4" and modalidade == "verde" and "fora ponta" in posto
                else None
            )
            is_a4_fp = a4_rank is not None
            if not is_b2_rural and not is_a4_fp:
                continue

            sigla = _sanitize_label(clean.get("sigla", ""))
            reh = _sanitize_label(clean.get("reh", ""))
            t_row = _TarifaRow(
                cnpj=cnpj,
                sigla=sigla,
                reh=reh,
                vi=vi,
                vf=vf,
                tusd=tusd,
                te=te,
                class_rank=0 if is_b2_rural else (a4_rank if a4_rank is not None else 2),
            )
            acc = dists_by_cnpj.get(cnpj)
            if acc is None:
                acc = _DistAccum(cnpj=cnpj, sigla=sigla)
                dists_by_cnpj[cnpj] = acc
            elif not acc.sigla and sigla:
                acc.sigla = sigla

            if is_b2_rural:
                acc.b2_rows.append(t_row)
            elif is_a4_fp:
                acc.a4_fp_rows.append(t_row)
            matched_rows += 1
    return matched_rows


def _load_indger(
    path: Path,
    *,
    dists_by_cnpj: dict[str, _DistAccum],
    valid_ibge: set[str],
    muni_uc_by_cnpj: dict[tuple[str, str], tuple[int, int]],
) -> int:
    matched = 0
    with _open_csv_or_zip_reader_nofollow(path, allow_zip=True) as reader:
        header_map = _map_headers(reader.fieldnames, _INDGER_ALIASES)
        if not header_map:
            raise ValueError("Cabeçalho inválido no arquivo INDGER Dados Comerciais.")
        for row in reader:
            clean = {canon: (row.get(orig) or "").strip() for orig, canon in header_map.items()}
            cnpj = _normalize_cnpj_key(clean.get("cnpj"))
            if not cnpj:
                continue
            acc = dists_by_cnpj.get(cnpj)
            if acc is None:
                continue
            ibge = re.sub(r"\D", "", clean.get("codigo_ibge", ""))
            if len(ibge) != 7 or ibge not in valid_ibge:
                continue
            uc_rural = _parse_uc_count(clean.get("uc_rural"))
            uc_total = _parse_uc_count(clean.get("uc_total"))

            sigla = _sanitize_label(clean.get("sigla", ""))
            nome = _sanitize_label(clean.get("nome", ""))
            tipo = _classify_tipo_outorga(clean.get("tipo_outorga", ""))

            if not acc.sigla and sigla:
                acc.sigla = sigla
            if not acc.nome and nome:
                acc.nome = nome
            if clean.get("tipo_outorga"):
                acc.tipo = tipo

            key = (ibge, cnpj)
            prev_rural, prev_total = muni_uc_by_cnpj.get(key, (0, 0))
            muni_uc_by_cnpj[key] = (prev_rural + uc_rural, prev_total + uc_total)
            matched += 1
    return matched


def _gzip_deterministic(payload_bytes: bytes) -> bytes:
    return gzip.compress(payload_bytes, compresslevel=9, mtime=0)


def _serialize_json_compact(payload: dict[str, Any]) -> bytes:
    return json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def aggregate_aneel_files(
    *,
    tarifas_csv: Path,
    indger_csv: Path | None = None,
    data_referencia: date | None = None,
) -> tuple[dict[str, Any], bytes, bytes, dict[str, Any]]:
    """Executa ETL ANEEL em streaming com descarte imediato de CNPJs em ``finally:``."""
    valid_ibge = {str(m.code_muni) for m in list_all_municipios()}
    dists_by_cnpj: dict[str, _DistAccum] = {}
    muni_uc_by_cnpj: dict[tuple[str, str], tuple[int, int]] = {}
    cnpj_to_id: dict[str, int] = {}

    try:
        tarifas_rows = _load_tarifas(tarifas_csv, dists_by_cnpj)
        indger_rows = (
            _load_indger(
                indger_csv,
                dists_by_cnpj=dists_by_cnpj,
                valid_ibge=valid_ibge,
                muni_uc_by_cnpj=muni_uc_by_cnpj,
            )
            if indger_csv is not None
            else 0
        )

        # Seleciona apenas distribuidoras com tarifa B2 Rural válida.
        selected: list[tuple[str, _DistAccum, _TarifaRow, _TarifaRow | None]] = []
        for cnpj, acc in dists_by_cnpj.items():
            b2 = _select_active_row(acc.b2_rows, data_referencia)
            if b2 is None:
                continue
            same_vig_a4 = [r for r in acc.a4_fp_rows if r.vi == b2.vi]
            a4_fp = _select_active_row(same_vig_a4 or acc.a4_fp_rows, data_referencia)
            selected.append((cnpj, acc, b2, a4_fp))

        selected.sort(key=lambda item: (item[1].sigla or item[1].nome, item[0]))

        dists_out: dict[str, dict[str, str]] = {}
        for idx, (cnpj, acc, b2, a4_fp) in enumerate(selected, start=1):
            cnpj_to_id[cnpj] = idx
            sigla = acc.sigla or b2.sigla or f"DIST-{idx}"
            nome = acc.nome or sigla
            entry: dict[str, str] = {
                "s": sigla,
                "n": nome,
                "t": acc.tipo,
                "vi": b2.vi.isoformat(),
                "b2_tusd": _mwh_to_kwh_str(b2.tusd),
                "b2_te": _mwh_to_kwh_str(b2.te),
                "b2": _mwh_to_kwh_str(b2.tusd + b2.te),
            }
            if b2.vf is not None:
                entry["vf"] = b2.vf.isoformat()
            if b2.reh:
                entry["reh"] = b2.reh
            if a4_fp is not None:
                entry["a4_fp"] = _mwh_to_kwh_str(a4_fp.tusd + a4_fp.te)
            dists_out[str(idx)] = entry

        # Ordena distribuidoras por município (1:N): (-uc_rural, -uc_total, dist_id).
        muni_grouped: dict[str, list[tuple[int, int, int]]] = {}
        for (ibge, cnpj), (uc_rural, uc_total) in muni_uc_by_cnpj.items():
            dist_id = cnpj_to_id.get(cnpj)
            if dist_id is None:
                continue
            muni_grouped.setdefault(ibge, []).append((uc_rural, uc_total, dist_id))

        muni_out: dict[str, list[int]] = {}
        for ibge in sorted(muni_grouped):
            ordered = sorted(
                muni_grouped[ibge],
                key=lambda triple: (-triple[0], -triple[1], triple[2]),
            )
            muni_out[ibge] = [dist_id for _r, _t, dist_id in ordered]
    finally:
        # Limpeza imediata das estruturas efêmeras que continham CNPJ de 14 dígitos.
        dists_by_cnpj.clear()
        muni_uc_by_cnpj.clear()
        cnpj_to_id.clear()

    payload: dict[str, Any] = {"dists": dists_out, "muni": muni_out} if dists_out else {}
    uncompressed = _serialize_json_compact(payload)
    compressed = _gzip_deterministic(uncompressed)
    if len(compressed) > MAX_WHEEL_DATA_BYTES:
        raise ValueError(
            f"Artefato ANEEL excedeu o teto de wheel ({len(compressed)} > {MAX_WHEEL_DATA_BYTES})."
        )
    stats: dict[str, Any] = {
        "tarifas_rows": tarifas_rows,
        "indger_rows": indger_rows,
        "distribuidoras_count": len(dists_out),
        "municipios_count": len(muni_out),
    }
    return payload, uncompressed, compressed, stats


def probe_aneel_ckan(*, timeout: float = 15.0) -> bytes:
    """Valida acesso HTTPS ``.gov.br`` ao CKAN da ANEEL sem redirects."""
    safe_url = assert_safe_https_gov_url(ANEEL_INDGER_PACKAGE_URL)
    status, data = http_get_bytes_with_backoff(safe_url, timeout=timeout, max_bytes=2 * 1024 * 1024)
    if status != 200:
        raise RuntimeError(f"Portal ANEEL CKAN retornou HTTP {status}.")
    return data


def write_aneel_artifacts(
    payload: dict[str, Any],
    *,
    uncompressed: bytes | None = None,
    compressed: bytes | None = None,
    pkg_data_dir: Path,
    web_out_dir: Path | None = None,
    gerado_em: str,
    status: str,
    data_referencia: str,
    extra_notas: list[str] | None = None,
) -> dict[str, Any]:
    """Grava ``aneel-tarifas-rurais.json.gz`` e ``aneel-manifest.json`` com SHA-256."""
    uncomp = uncompressed if uncompressed is not None else _serialize_json_compact(payload)
    comp = compressed if compressed is not None else _gzip_deterministic(uncomp)
    sha = hashlib.sha256(comp).hexdigest().lower()

    dists = payload.get("dists", {})
    muni = payload.get("muni", {})
    notas = [
        "Tarifas homologadas de aplicação sem tributos (ICMS/PIS/COFINS) nem bandeiras tarifárias.",
        "Zero-PII: CNPJs das distribuidoras são usados apenas em join efêmero em memória e "
        "nunca persistidos; saída indexada por IDs inteiros determinísticos.",
    ]
    if extra_notas:
        notas.extend(extra_notas)

    manifest: dict[str, Any] = {
        "schema_version": ANEEL_SCHEMA_VERSION,
        "status": status,
        "gerado_em": gerado_em,
        "data_referencia": data_referencia,
        "fonte": ANEEL_FONTE,
        "license": ANEEL_LICENSE,
        "source_url": ANEEL_SOURCE_URL,
        "filename": ANEEL_FILENAME,
        "sha256": sha,
        "size_bytes": len(comp),
        "uncompressed_size_bytes": len(uncomp),
        "distribuidoras_count": len(dists) if isinstance(dists, dict) else 0,
        "municipios_count": len(muni) if isinstance(muni, dict) else 0,
        "embedded_in_wheel": True,
        "notas": notas,
    }
    manifest_bytes = (
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")

    targets = [pkg_data_dir]
    if web_out_dir is not None:
        targets.append(web_out_dir)
    for out_dir in targets:
        out_dir.mkdir(parents=True, exist_ok=True)
        write_bytes_nofollow(out_dir / ANEEL_FILENAME, comp)
        write_bytes_nofollow(out_dir / ANEEL_MANIFEST_FILENAME, manifest_bytes)
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ETL Zero-PII de Tarifas Homologadas ANEEL.")
    parser.add_argument("--tarifas-csv", type=Path, default=None)
    parser.add_argument("--indger-csv", type=Path, default=None)
    parser.add_argument("--data-ref", type=str, default=None, help="Data de vigência (YYYY-MM-DD).")
    parser.add_argument(
        "--pkg-data-dir",
        type=Path,
        default=ROOT / "src" / "campo_br" / "data",
    )
    parser.add_argument("--web-out-dir", type=Path, default=None)
    parser.add_argument("--timeout", type=float, default=15.0)
    parser.add_argument("--no-network", action="store_true")
    args = parser.parse_args(argv)

    data_ref: date | None = None
    if args.data_ref:
        data_ref = _parse_date(args.data_ref)
        if data_ref is None:
            print("[aneel] Data de referência inválida (esperado YYYY-MM-DD).", file=sys.stderr)
            return 1
    gerado_em = datetime.now(UTC).astimezone(BRT_TZ).isoformat(timespec="seconds")
    data_ref_str = (
        data_ref.isoformat() if data_ref is not None else datetime.now(UTC).date().isoformat()
    )

    payload: dict[str, Any] = {}
    uncompressed = b"{}"
    compressed = _gzip_deterministic(uncompressed)
    extra_notas: list[str] = []
    status = "aguardando_coleta"

    if args.tarifas_csv is not None:
        try:
            payload, uncompressed, compressed, stats = aggregate_aneel_files(
                tarifas_csv=args.tarifas_csv,
                indger_csv=args.indger_csv,
                data_referencia=data_ref,
            )
        except Exception as exc:
            print(
                f"[aneel] Erro ao processar arquivos locais ({type(exc).__name__}); "
                "artefatos existentes não foram sobrescritos.",
                file=sys.stderr,
            )
            return 1
        extra_notas.append(
            f"Linhas processadas: tarifas={stats['tarifas_rows']}, "
            f"indger={stats['indger_rows']}, "
            f"distribuidoras={stats['distribuidoras_count']}, "
            f"municipios={stats['municipios_count']}."
        )
        status = "ok" if payload else "aguardando_coleta"
    elif not args.no_network:
        try:
            probe_aneel_ckan(timeout=args.timeout)
            extra_notas.append(
                "API CKAN ANEEL acessível; forneça os dados via --tarifas-csv e --indger-csv "
                "(workflow etl-aneel.yml)."
            )
        except Exception as exc:
            print(
                f"[aneel] Coleta indisponível ({type(exc).__name__}); "
                "gerando manifesto aguardando_coleta.",
                file=sys.stderr,
            )
            extra_notas.append("Coleta indisponível neste ambiente: aguardando execução.")
            status = "aguardando_coleta"
    else:
        extra_notas.append("Coleta inicial offline (--no-network): aguardando dados ANEEL.")

    manifest = write_aneel_artifacts(
        payload,
        uncompressed=uncompressed,
        compressed=compressed,
        pkg_data_dir=args.pkg_data_dir,
        web_out_dir=args.web_out_dir,
        gerado_em=gerado_em,
        status=status,
        data_referencia=data_ref_str,
        extra_notas=extra_notas,
    )
    print(
        f"OK [aneel]: status={manifest['status']} "
        f"distribuidoras={manifest['distribuidoras_count']} "
        f"municipios={manifest['municipios_count']} size_bytes={manifest['size_bytes']} "
        f"sha256={manifest['sha256'][:12]}…"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
