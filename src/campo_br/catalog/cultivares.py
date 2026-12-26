"""Loader offline seguro (O_NOFOLLOW + SHA-256) do índice de cultivares ZARC (SISZARC).

Valida ausência de symlink (``O_NOFOLLOW``), tamanho máximo e SHA-256 **antes**
de descompactar o shard ``cultivares-resumo.json.gz``.
"""

from __future__ import annotations

import gzip
import hashlib
import hmac
import io
import json
import os
import re
import stat
import unicodedata
from importlib.resources import files
from pathlib import Path
from typing import Any

from pydantic import Field, field_validator

from campo_br.catalog.zarc import _VALID_UFS
from campo_br.models._base import StrictOutputModel, UfBrasil

CULTIVARES_MANIFEST_FILENAME = "cultivares-manifest.json"
CULTIVARES_DATA_FILENAME = "cultivares-resumo.json.gz"
MAX_CULTIVARES_GZ_BYTES = 10 * 1024 * 1024
MAX_CULTIVARES_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
_SHA256_HEX_RE = re.compile(r"[0-9a-fA-F]{64}")


class CultivaresManifest(StrictOutputModel):
    """Manifesto de integridade do índice limpo de cultivares ZARC/SISZARC (CC-BY)."""

    schema_version: str = Field(min_length=1)
    status: str = Field(min_length=1)
    gerado_em: str = Field(min_length=1)
    fonte: str = Field(min_length=1)
    license: str = Field(min_length=1)
    portal_url: str = Field(min_length=1)
    filename: str = Field(min_length=1)
    sha256: str = Field(min_length=64, max_length=64)
    size_bytes: int = Field(gt=0, le=MAX_CULTIVARES_GZ_BYTES)
    uncompressed_size_bytes: int = Field(gt=0, le=MAX_CULTIVARES_UNCOMPRESSED_BYTES)
    ufs_count: int = Field(ge=0)
    culturas_count: int = Field(ge=0)
    cultivares_count: int = Field(ge=0)
    embedded_in_wheel: bool = False
    notas: tuple[str, ...] = ()

    @field_validator("filename")
    @classmethod
    def _check_filename(cls, value: str) -> str:
        if Path(value).name != value or value != CULTIVARES_DATA_FILENAME:
            raise ValueError(f"Nome de arquivo de cultivares inválido: {value!r}.")
        return value

    @field_validator("sha256")
    @classmethod
    def _check_sha256(cls, value: str) -> str:
        if _SHA256_HEX_RE.fullmatch(value) is None:
            raise ValueError(f"SHA-256 inválido em CultivaresManifest: {value!r}.")
        return value.lower()


class CultivarZarcItem(StrictOutputModel):
    """Registro limpo de cultivar indicada no SISZARC (MAPA, CC-BY)."""

    cultura: str = Field(min_length=1)
    uf: UfBrasil
    grupo_ciclo: str = ""
    cultivar: str = Field(min_length=1)
    obtentor_mantenedor: str = ""
    portaria: str = ""
    safra: str = ""
    fonte: str = Field(min_length=1)


def _normalize_text(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(ascii_only.lower().split())


def _normalize_uf(uf: str) -> str:
    cleaned = uf.strip().upper()
    if cleaned not in _VALID_UFS:
        raise ValueError(f"UF inválida: {uf!r}. Use sigla de UF brasileira (ex.: MT, PR, RS).")
    return cleaned


def _read_regular_file_nofollow(path: Path, max_bytes: int) -> bytes:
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
            raise ValueError(f"Arquivo '{path}' excede o limite seguro de {max_bytes} bytes.")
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


def _resolve_local_dir(local_dir: Path | None) -> Path | None:
    if local_dir is not None:
        return local_dir
    env_dir = os.environ.get("CAMPO_BR_CULTIVARES_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    return None


def get_cultivares_manifest(*, local_dir: Path | None = None) -> CultivaresManifest:
    """Carrega o manifesto de cultivares SISZARC (local ou embutido no pacote)."""
    resolved = _resolve_local_dir(local_dir)
    if resolved is not None:
        man_path = resolved / CULTIVARES_MANIFEST_FILENAME
        if man_path.exists() or man_path.is_symlink():
            raw = _read_regular_file_nofollow(man_path, 1024 * 1024).decode("utf-8")
            return CultivaresManifest.model_validate_json(raw)
    raw = files("campo_br.data").joinpath(CULTIVARES_MANIFEST_FILENAME).read_text(encoding="utf-8")
    return CultivaresManifest.model_validate_json(raw)


def _load_cultivares_map(
    *, local_dir: Path | None = None
) -> tuple[CultivaresManifest, dict[str, Any]]:
    manifest = get_cultivares_manifest(local_dir=local_dir)
    resolved = _resolve_local_dir(local_dir)
    gz_bytes: bytes | None = None

    if resolved is not None:
        data_path = resolved / manifest.filename
        if data_path.exists() or data_path.is_symlink():
            gz_bytes = _read_regular_file_nofollow(data_path, MAX_CULTIVARES_GZ_BYTES)

    if gz_bytes is None:
        pkg_resource = files("campo_br.data").joinpath(manifest.filename)
        if pkg_resource.is_file():
            gz_bytes = pkg_resource.read_bytes()
        else:
            repo_web = Path(__file__).resolve().parents[3] / "web" / "data" / "cultivares"
            fallback = repo_web / manifest.filename
            if fallback.exists() or fallback.is_symlink():
                gz_bytes = _read_regular_file_nofollow(fallback, MAX_CULTIVARES_GZ_BYTES)

    if gz_bytes is None:
        return manifest, {}

    if len(gz_bytes) != manifest.size_bytes:
        raise ValueError(
            f"Tamanho inválido para {manifest.filename}: esperado {manifest.size_bytes} bytes, "
            f"obtido {len(gz_bytes)} bytes."
        )
    actual_sha = hashlib.sha256(gz_bytes).hexdigest().lower()
    if not hmac.compare_digest(actual_sha, manifest.sha256.lower()):
        raise ValueError(
            f"SHA-256 inválido para {manifest.filename}: esperado {manifest.sha256}, "
            f"obtido {actual_sha}."
        )
    with gzip.GzipFile(fileobj=io.BytesIO(gz_bytes), mode="rb") as gz_fh:
        decompressed = gz_fh.read(MAX_CULTIVARES_UNCOMPRESSED_BYTES + 1)
    if len(decompressed) > MAX_CULTIVARES_UNCOMPRESSED_BYTES:
        raise ValueError("Conteúdo descompactado de cultivares excedeu limite seguro.")
    if len(decompressed) != manifest.uncompressed_size_bytes:
        raise ValueError(
            f"Tamanho descompactado inválido para {manifest.filename}: "
            f"esperado {manifest.uncompressed_size_bytes} bytes, obtido {len(decompressed)} bytes."
        )
    payload = json.loads(decompressed.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Formato inválido na base de cultivares SISZARC.")
    return manifest, payload


def consultar_cultivares(
    cultura: str,
    uf: str,
    grupo: str | None = None,
    *,
    local_dir: Path | None = None,
) -> tuple[CultivaresManifest, list[CultivarZarcItem]]:
    """Consulta offline cultivares indicadas no SISZARC por cultura, UF e grupo/ciclo opcional."""
    uf_norm = _normalize_uf(uf)
    cult_norm = _normalize_text(cultura)
    if not cult_norm:
        raise ValueError("Informe o nome da cultura para consultar cultivares.")
    grupo_norm = _normalize_text(grupo) if grupo is not None and grupo.strip() else None

    manifest, payload = _load_cultivares_map(local_dir=local_dir)
    if manifest.status != "ok":
        return manifest, []

    uf_map = payload.get(uf_norm)
    if not isinstance(uf_map, dict):
        return manifest, []

    results: list[CultivarZarcItem] = []
    for cult_key, rows_raw in uf_map.items():
        if cult_norm not in _normalize_text(str(cult_key)):
            continue
        if not isinstance(rows_raw, list):
            continue
        for row in rows_raw:
            item = CultivarZarcItem.model_validate(row)
            if grupo_norm is not None and grupo_norm not in _normalize_text(item.grupo_ciclo):
                continue
            results.append(item)
    return manifest, results


__all__ = [
    "CULTIVARES_DATA_FILENAME",
    "CULTIVARES_MANIFEST_FILENAME",
    "CultivarZarcItem",
    "CultivaresManifest",
    "consultar_cultivares",
    "get_cultivares_manifest",
]
