"""Loader offline seguro (O_NOFOLLOW + SHA-256) do resumo agregado SISSER/PSR (MAPA).

Dados estritamente agregados por ``codigo_ibge x cultura`` (Zero-PII). Valida ausência
de symlink (``O_NOFOLLOW``), tamanho máximo e SHA-256 **antes** de descompactar.
"""

from __future__ import annotations

import gzip
import hashlib
import hmac
import io
import json
import os
import re
import unicodedata
from decimal import Decimal
from importlib.resources import files
from pathlib import Path
from typing import Any

from pydantic import Field, field_validator

from campo_br.catalog._fs import read_regular_file_nofollow as _read_regular_file_nofollow
from campo_br.catalog.municipios import get_municipio
from campo_br.models._base import StrictOutputModel, UfBrasil

SISSER_MANIFEST_FILENAME = "sisser-manifest.json"
SISSER_DATA_FILENAME = "sisser-resumo.json.gz"
MAX_SISSER_GZ_BYTES = 10 * 1024 * 1024
MAX_SISSER_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
_SHA256_HEX_RE = re.compile(r"[0-9a-fA-F]{64}")


class SisserManifest(StrictOutputModel):
    """Manifesto de integridade do resumo agregado SISSER/PSR (CC-BY)."""

    schema_version: str = Field(min_length=1)
    status: str = Field(min_length=1)
    gerado_em: str = Field(min_length=1)
    fonte: str = Field(min_length=1)
    license: str = Field(min_length=1)
    ckan_url: str = Field(min_length=1)
    filename: str = Field(min_length=1)
    sha256: str = Field(min_length=64, max_length=64)
    size_bytes: int = Field(gt=0, le=MAX_SISSER_GZ_BYTES)
    uncompressed_size_bytes: int = Field(gt=0, le=MAX_SISSER_UNCOMPRESSED_BYTES)
    municipios_count: int = Field(ge=0)
    series_count: int = Field(ge=0)
    embedded_in_wheel: bool = False
    notas: tuple[str, ...] = ()

    @field_validator("filename")
    @classmethod
    def _check_filename(cls, value: str) -> str:
        if Path(value).name != value or value != SISSER_DATA_FILENAME:
            raise ValueError(f"Nome de arquivo SISSER inválido: {value!r}.")
        return value

    @field_validator("sha256")
    @classmethod
    def _check_sha256(cls, value: str) -> str:
        if _SHA256_HEX_RE.fullmatch(value) is None:
            raise ValueError(f"SHA-256 inválido em SisserManifest: {value!r}.")
        return value.lower()


class SisserResumoCultura(StrictOutputModel):
    """Estatística agregada anônima do PSR/SISSER por município x cultura."""

    codigo_ibge: str = Field(min_length=7, max_length=7)
    uf: UfBrasil
    municipio: str = Field(min_length=1)
    cultura: str = Field(min_length=1)
    apolices_count: int = Field(ge=0)
    area_total_ha: Decimal = Field(ge=0)
    premio_total_brl: Decimal = Field(ge=0)
    premio_medio_ha_brl: Decimal | None = None
    subvencao_total_brl: Decimal = Field(ge=0)
    subvencao_media_pct: Decimal | None = None
    indenizacao_total_brl: Decimal = Field(ge=0)
    sinistralidade_pct: Decimal | None = None
    anos_referencia: tuple[int, ...] = ()
    fonte: str = Field(min_length=1)


def _normalize_text(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(ascii_only.lower().split())


def _resolve_local_dir(local_dir: Path | None) -> Path | None:
    if local_dir is not None:
        return local_dir
    env_dir = os.environ.get("CAMPO_BR_SISSER_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    return None


def get_sisser_manifest(*, local_dir: Path | None = None) -> SisserManifest:
    """Carrega o manifesto SISSER (local ou embutido no pacote)."""
    resolved = _resolve_local_dir(local_dir)
    if resolved is not None:
        man_path = resolved / SISSER_MANIFEST_FILENAME
        if man_path.exists() or man_path.is_symlink():
            raw = _read_regular_file_nofollow(man_path, 1024 * 1024).decode("utf-8")
            return SisserManifest.model_validate_json(raw)
    raw = files("campo_br.data").joinpath(SISSER_MANIFEST_FILENAME).read_text(encoding="utf-8")
    return SisserManifest.model_validate_json(raw)


def _load_sisser_map(*, local_dir: Path | None = None) -> tuple[SisserManifest, dict[str, Any]]:
    manifest = get_sisser_manifest(local_dir=local_dir)
    resolved = _resolve_local_dir(local_dir)
    gz_bytes: bytes | None = None

    if resolved is not None:
        data_path = resolved / manifest.filename
        if data_path.exists() or data_path.is_symlink():
            gz_bytes = _read_regular_file_nofollow(data_path, MAX_SISSER_GZ_BYTES)

    if gz_bytes is None:
        pkg_resource = files("campo_br.data").joinpath(manifest.filename)
        if pkg_resource.is_file():
            gz_bytes = pkg_resource.read_bytes()
        else:
            repo_web = Path(__file__).resolve().parents[3] / "web" / "data" / "sisser"
            fallback = repo_web / manifest.filename
            if fallback.exists() or fallback.is_symlink():
                gz_bytes = _read_regular_file_nofollow(fallback, MAX_SISSER_GZ_BYTES)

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
        decompressed = gz_fh.read(MAX_SISSER_UNCOMPRESSED_BYTES + 1)
    if len(decompressed) > MAX_SISSER_UNCOMPRESSED_BYTES:
        raise ValueError("Conteúdo descompactado de SISSER excedeu limite seguro.")
    if len(decompressed) != manifest.uncompressed_size_bytes:
        raise ValueError(
            f"Tamanho descompactado inválido para {manifest.filename}: "
            f"esperado {manifest.uncompressed_size_bytes} bytes, obtido {len(decompressed)} bytes."
        )
    payload = json.loads(decompressed.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Formato inválido na base SISSER.")
    return manifest, payload


def _normalize_ibge(codigo_ibge: int | str) -> str:
    if isinstance(codigo_ibge, bool):
        raise ValueError("Código IBGE inválido: booleano não permitido.")
    cleaned = str(codigo_ibge).strip()
    if not (cleaned.isascii() and cleaned.isdigit() and len(cleaned) == 7):
        raise ValueError(f"Código IBGE inválido: {codigo_ibge!r}. Informe 7 dígitos.")
    return cleaned


def get_sisser_municipio(
    codigo_ibge: int | str,
    cultura: str | None = None,
    *,
    local_dir: Path | None = None,
) -> tuple[SisserManifest, list[SisserResumoCultura]]:
    """Retorna manifesto e séries agregadas SISSER/PSR para município IBGE e cultura opcional."""
    ibge = _normalize_ibge(codigo_ibge)
    manifest, payload = _load_sisser_map(local_dir=local_dir)
    if manifest.status != "ok":
        return manifest, []
    rows_raw = payload.get(ibge)
    if not isinstance(rows_raw, list):
        return manifest, []
    cult_filter = _normalize_text(cultura) if cultura else None
    results: list[SisserResumoCultura] = []
    muni_meta: tuple[str, str] | None = None
    for row in rows_raw:
        if not isinstance(row, dict):
            continue
        hydrated = dict(row)
        hydrated.setdefault("codigo_ibge", ibge)
        hydrated.setdefault("fonte", manifest.fonte)
        hydrated.setdefault("indenizacao_total_brl", "0.00")
        if "uf" not in hydrated or "municipio" not in hydrated:
            if muni_meta is None:
                muni = get_municipio(ibge)
                muni_meta = (muni.uf, muni.name)
            hydrated.setdefault("uf", muni_meta[0])
            hydrated.setdefault("municipio", muni_meta[1])
        item = SisserResumoCultura.model_validate(hydrated)
        if cult_filter is not None and cult_filter not in _normalize_text(item.cultura):
            continue
        results.append(item)
    return manifest, results


__all__ = [
    "SISSER_DATA_FILENAME",
    "SISSER_MANIFEST_FILENAME",
    "SisserManifest",
    "SisserResumoCultura",
    "get_sisser_manifest",
    "get_sisser_municipio",
]
