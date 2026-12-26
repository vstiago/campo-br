"""Loader offline seguro (O_NOFOLLOW + SHA-256) dos editais rurais PNCP (PNAE/PAA).

Lê o manifesto embutido ``campo_br/data/pncp-manifest.json`` (ou diretório local
configurado por ``CAMPO_BR_PNCP_DIR`` / ``local_dir``) e carrega shards
``pncp-<UF>.json.gz`` verificando ausência de symlink (``O_NOFOLLOW``), limite de
tamanho e SHA-256 **antes** de descompactar.
"""

from __future__ import annotations

import gzip
import hashlib
import hmac
import json
import os
import re
import stat
from importlib.resources import files
from pathlib import Path
from typing import Any, cast

from pydantic import Field, field_validator, model_validator

from campo_br.models._base import StrictOutputModel, UfBrasil

PNCP_MANIFEST_FILENAME = "pncp-manifest.json"
MAX_PNCP_SHARD_BYTES = 5 * 1024 * 1024
MAX_PNCP_UNCOMPRESSED_BYTES = 20 * 1024 * 1024
_SHARD_FILENAME_RE = re.compile(r"pncp-[A-Z]{2}\.json\.gz")
_SHA256_HEX_RE = re.compile(r"[0-9a-fA-F]{64}")

_VALID_UFS: frozenset[str] = frozenset(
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


class PncpShardEntry(StrictOutputModel):
    """Metadados e integridade SHA-256 de um shard estadual PNCP."""

    uf: UfBrasil
    filename: str = Field(min_length=1)
    sha256: str = Field(min_length=64, max_length=64)
    size_bytes: int = Field(gt=0, le=MAX_PNCP_SHARD_BYTES)
    uncompressed_size_bytes: int = Field(gt=0, le=MAX_PNCP_UNCOMPRESSED_BYTES)
    count: int = Field(ge=0)

    @field_validator("filename")
    @classmethod
    def _check_filename(cls, value: str) -> str:
        if Path(value).name != value or _SHARD_FILENAME_RE.fullmatch(value) is None:
            raise ValueError(f"Nome de shard PNCP inválido: {value!r}.")
        return value

    @field_validator("sha256")
    @classmethod
    def _check_sha256(cls, value: str) -> str:
        if _SHA256_HEX_RE.fullmatch(value) is None:
            raise ValueError(f"SHA-256 inválido em PncpShardEntry: {value!r}.")
        return value.lower()


class PncpManifest(StrictOutputModel):
    """Manifesto do snapshot rural do PNCP (PNAE/PAA)."""

    schema_version: str = Field(min_length=1)
    status: str = Field(min_length=1)
    gerado_em: str = Field(min_length=1)
    fonte: str = Field(min_length=1)
    license: str = Field(min_length=1)
    total_editais: int = Field(ge=0)
    ufs_count: int = Field(ge=0, le=27)
    shards: dict[str, PncpShardEntry] = Field(default_factory=dict)
    notas: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _validate_shard_entries(self) -> PncpManifest:
        for key, entry in self.shards.items():
            if key != entry.uf:
                raise ValueError(
                    f"Chave UF divergente no manifesto PNCP: chave={key!r}, entry.uf={entry.uf!r}."
                )
            expected_name = f"pncp-{key}.json.gz"
            if entry.filename != expected_name:
                raise ValueError(
                    f"Nome de arquivo divergente no manifesto PNCP para {key}: "
                    f"esperado {expected_name!r}, obtido {entry.filename!r}."
                )
        return self


class PncpNotice(StrictOutputModel):
    """Edital público institucional anonimizado para compras rurais (PNAE/PAA)."""

    id: str = Field(min_length=1)
    uf: UfBrasil
    codigo_ibge: str | None = None
    mun: str = ""
    org: str = Field(min_length=1)
    mod: str = Field(min_length=1)
    mod_label: str = Field(min_length=1)
    obj: str = Field(min_length=1)
    val: str | None = None
    fim: str = Field(min_length=1)
    pub: str = ""
    url: str = Field(min_length=1)
    tags: tuple[str, ...] = ()


def _read_regular_file_nofollow(path: Path, max_bytes: int) -> bytes:
    """Lê arquivo regular sem seguir symlinks (``O_NOFOLLOW``) com limite de tamanho."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(path), flags)
    except OSError as exc:
        raise ValueError(f"Acesso seguro recusado para '{path}': {exc}") from exc
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise ValueError(f"Arquivo '{path}' não é um arquivo regular.")
        if st.st_size > max_bytes:
            raise ValueError(
                f"Arquivo '{path}' excede o limite seguro ({st.st_size} > {max_bytes} bytes)."
            )
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise ValueError(f"Leitura de '{path}' excedeu limite de {max_bytes} bytes.")
            chunks.append(chunk)
        return b"".join(chunks)
    finally:
        os.close(fd)


def _normalize_uf(uf: str) -> UfBrasil:
    cleaned = uf.strip().upper()
    if cleaned not in _VALID_UFS:
        raise ValueError(f"UF inválida: {uf!r}.")
    return cast(UfBrasil, cleaned)


def _resolve_local_dir(local_dir: Path | None) -> Path | None:
    if local_dir is not None:
        return local_dir
    env_dir = os.environ.get("CAMPO_BR_PNCP_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    # Fallback automático para web/data/pncp quando executado em checkout do repositório
    repo_web_dir = Path(__file__).resolve().parents[3] / "web" / "data" / "pncp"
    if repo_web_dir.is_dir():
        return repo_web_dir
    return None


def get_pncp_manifest(*, local_dir: Path | None = None) -> PncpManifest:
    """Carrega o manifesto PNCP (local ou embutido no wheel)."""
    resolved = _resolve_local_dir(local_dir)
    if resolved is not None:
        manifest_path = resolved / PNCP_MANIFEST_FILENAME
        if manifest_path.exists() or manifest_path.is_symlink():
            raw = _read_regular_file_nofollow(manifest_path, 1024 * 1024).decode("utf-8")
            return PncpManifest.model_validate_json(raw)
    raw = files("campo_br.data").joinpath(PNCP_MANIFEST_FILENAME).read_text(encoding="utf-8")
    return PncpManifest.model_validate_json(raw)


def _verify_and_gunzip(
    gz_bytes: bytes,
    *,
    expected_size: int,
    expected_sha256: str,
    label: str,
) -> dict[str, Any]:
    if len(gz_bytes) != expected_size:
        raise ValueError(
            f"Tamanho inválido para {label}: esperado {expected_size} bytes, "
            f"obtido {len(gz_bytes)} bytes."
        )
    actual_sha = hashlib.sha256(gz_bytes).hexdigest().lower()
    if not hmac.compare_digest(actual_sha, expected_sha256.lower()):
        raise ValueError(
            f"SHA-256 inválido para {label}: esperado {expected_sha256}, obtido {actual_sha}."
        )
    decompressed = gzip.decompress(gz_bytes)
    if len(decompressed) > MAX_PNCP_UNCOMPRESSED_BYTES:
        raise ValueError(f"Conteúdo descompactado de {label} excedeu limite seguro.")
    payload = json.loads(decompressed.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"Formato inesperado em {label}.")
    return payload


def query_pncp_rural(
    uf: str,
    *,
    codigo_ibge: str | int | None = None,
    local_dir: Path | None = None,
) -> tuple[PncpManifest, list[PncpNotice]]:
    """Retorna manifesto e editais rurais offline para a UF (e opcional município IBGE)."""
    uf_code = _normalize_uf(uf)
    manifest = get_pncp_manifest(local_dir=local_dir)
    if manifest.status != "ok":
        return manifest, []
    entry = manifest.shards.get(uf_code)
    if entry is None:
        return manifest, []

    resolved = _resolve_local_dir(local_dir)
    if resolved is None:
        return manifest, []
    shard_path = resolved / entry.filename
    if not shard_path.exists() and not shard_path.is_symlink():
        return manifest, []

    gz_bytes = _read_regular_file_nofollow(shard_path, MAX_PNCP_SHARD_BYTES)
    payload = _verify_and_gunzip(
        gz_bytes,
        expected_size=entry.size_bytes,
        expected_sha256=entry.sha256,
        label=entry.filename,
    )
    items_raw = payload.get("items", [])
    if not isinstance(items_raw, list):
        raise ValueError(f"Lista 'items' inválida no shard PNCP {uf_code}.")
    notices: list[PncpNotice] = []
    ibge_filter: str | None = None
    if codigo_ibge is not None:
        if isinstance(codigo_ibge, bool):
            raise ValueError("Código IBGE inválido: booleano não permitido.")
        cleaned_ibge = str(codigo_ibge).strip()
        if not (cleaned_ibge.isascii() and cleaned_ibge.isdigit() and len(cleaned_ibge) == 7):
            raise ValueError(f"Código IBGE inválido: {codigo_ibge!r}. Informe 7 dígitos ASCII.")
        ibge_filter = cleaned_ibge
    for row in items_raw:
        notice = PncpNotice.model_validate(row)
        if ibge_filter is not None and notice.codigo_ibge != ibge_filter:
            continue
        notices.append(notice)
    return manifest, notices


__all__ = [
    "PNCP_MANIFEST_FILENAME",
    "PncpManifest",
    "PncpNotice",
    "PncpShardEntry",
    "get_pncp_manifest",
    "query_pncp_rural",
]
