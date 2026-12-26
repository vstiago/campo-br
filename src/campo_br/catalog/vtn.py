"""Loader offline seguro (O_NOFOLLOW + SHA-256) da referência fiscal VTN/ITR (RFB).

Lê ``vtn-manifest.json`` e ``vtn-referencia.json.gz`` de ``local_dir`` (ou
``CAMPO_BR_VTN_DIR`` / pacote ``campo_br.data``), validando ausência de symlink
(``O_NOFOLLOW``), limite de tamanho e hash SHA-256 **antes** de descompactar.
"""

from __future__ import annotations

import gzip
import hashlib
import hmac
import io
import json
import os
import re
from decimal import Decimal
from functools import lru_cache
from importlib.resources import files
from pathlib import Path
from typing import Any

from pydantic import Field, field_validator

from campo_br.catalog._fs import read_regular_file_nofollow as _read_regular_file_nofollow
from campo_br.models._base import StrictOutputModel, UfBrasil

VTN_MANIFEST_FILENAME = "vtn-manifest.json"
VTN_DATA_FILENAME = "vtn-referencia.json.gz"
MAX_VTN_GZ_BYTES = 10 * 1024 * 1024
MAX_VTN_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
_SHA256_HEX_RE = re.compile(r"[0-9a-fA-F]{64}")

VTN_AVISO_PADRAO = (
    "Referência fiscal de VTN informada à Receita Federal para o ITR — "
    "não representa avaliação de mercado ou laudo agronômico."
)


class VtnManifest(StrictOutputModel):
    """Manifesto de integridade da tabela de referência VTN/ITR da RFB."""

    schema_version: str = Field(min_length=1)
    status: str = Field(min_length=1)
    gerado_em: str = Field(min_length=1)
    ano_referencia: int | None = None
    fonte: str = Field(min_length=1)
    aviso_legal: str = Field(default=VTN_AVISO_PADRAO, min_length=1)
    filename: str = Field(min_length=1)
    sha256: str = Field(min_length=64, max_length=64)
    size_bytes: int = Field(gt=0, le=MAX_VTN_GZ_BYTES)
    uncompressed_size_bytes: int = Field(gt=0, le=MAX_VTN_UNCOMPRESSED_BYTES)
    municipios_count: int = Field(ge=0)
    embedded_in_wheel: bool = False
    aptidoes: tuple[str, ...] = ()

    @field_validator("filename")
    @classmethod
    def _check_filename(cls, value: str) -> str:
        if Path(value).name != value or value != VTN_DATA_FILENAME:
            raise ValueError(f"Nome de arquivo VTN inválido: {value!r}.")
        return value

    @field_validator("sha256")
    @classmethod
    def _check_sha256(cls, value: str) -> str:
        if _SHA256_HEX_RE.fullmatch(value) is None:
            raise ValueError(f"SHA-256 inválido em VtnManifest: {value!r}.")
        return value.lower()


class VtnAptidoesBrlHa(StrictOutputModel):
    """Valores de referência fiscal de VTN (R$/ha) nas 6 aptidões oficiais da RFB."""

    lavoura_aptidao_boa: Decimal | None = None
    lavoura_aptidao_regular: Decimal | None = None
    lavoura_aptidao_restrita: Decimal | None = None
    pastagem_plantada: Decimal | None = None
    silvicultura_pastagem_natural: Decimal | None = None
    preservacao_fauna_flora: Decimal | None = None


class ReferenciaVtnRfb(StrictOutputModel):
    """Referência fiscal municipal de VTN/ITR (RFB), sem valor de laudo de mercado."""

    codigo_ibge: str = Field(min_length=7, max_length=7)
    uf: UfBrasil
    municipio: str = Field(min_length=1)
    ano_referencia: int | None = None
    aptidoes_brl_ha: VtnAptidoesBrlHa
    fonte: str = Field(min_length=1)
    aviso_legal: str = Field(default=VTN_AVISO_PADRAO, min_length=1)


def _resolve_local_dir(local_dir: Path | None) -> Path | None:
    if local_dir is not None:
        return local_dir
    env_dir = os.environ.get("CAMPO_BR_VTN_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    return None


def get_vtn_manifest(*, local_dir: Path | None = None) -> VtnManifest:
    """Carrega o manifesto VTN (local ou embutido no pacote)."""
    resolved = _resolve_local_dir(local_dir)
    if resolved is not None:
        man_path = resolved / VTN_MANIFEST_FILENAME
        if man_path.exists() or man_path.is_symlink():
            raw = _read_regular_file_nofollow(man_path, 1024 * 1024).decode("utf-8")
            return VtnManifest.model_validate_json(raw)
    raw = files("campo_br.data").joinpath(VTN_MANIFEST_FILENAME).read_text(encoding="utf-8")
    return VtnManifest.model_validate_json(raw)


def _verify_and_parse_vtn(manifest: VtnManifest, gz_bytes: bytes) -> dict[str, Any]:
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
        decompressed = gz_fh.read(MAX_VTN_UNCOMPRESSED_BYTES + 1)
    if len(decompressed) > MAX_VTN_UNCOMPRESSED_BYTES:
        raise ValueError("Conteúdo descompactado de VTN excedeu limite seguro.")
    if len(decompressed) != manifest.uncompressed_size_bytes:
        raise ValueError(
            f"Tamanho descompactado inválido para {manifest.filename}: "
            f"esperado {manifest.uncompressed_size_bytes} bytes, obtido {len(decompressed)} bytes."
        )
    payload = json.loads(decompressed.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Formato inválido na base VTN.")
    return payload


def _read_embedded_vtn_bytes(filename: str) -> bytes | None:
    pkg_resource = files("campo_br.data").joinpath(filename)
    if pkg_resource.is_file():
        return pkg_resource.read_bytes()
    repo_web = Path(__file__).resolve().parents[3] / "web" / "data" / "vtn"
    fallback = repo_web / filename
    if fallback.exists() or fallback.is_symlink():
        return _read_regular_file_nofollow(fallback, MAX_VTN_GZ_BYTES)
    return None


@lru_cache(maxsize=1)
def _load_vtn_map_embedded() -> tuple[VtnManifest, dict[str, Any]]:
    manifest = get_vtn_manifest(local_dir=None)
    gz_bytes = _read_embedded_vtn_bytes(manifest.filename)
    if gz_bytes is None:
        return manifest, {}
    return manifest, _verify_and_parse_vtn(manifest, gz_bytes)


def clear_vtn_cache() -> None:
    """Limpa o cache em memória do snapshot embutido de VTN."""
    _load_vtn_map_embedded.cache_clear()


def _load_vtn_map(*, local_dir: Path | None = None) -> tuple[VtnManifest, dict[str, Any]]:
    resolved = _resolve_local_dir(local_dir)
    if resolved is None:
        return _load_vtn_map_embedded()

    manifest = get_vtn_manifest(local_dir=resolved)
    gz_bytes: bytes | None = None

    data_path = resolved / manifest.filename
    if data_path.exists() or data_path.is_symlink():
        gz_bytes = _read_regular_file_nofollow(data_path, MAX_VTN_GZ_BYTES)

    if gz_bytes is None:
        gz_bytes = _read_embedded_vtn_bytes(manifest.filename)

    if gz_bytes is None:
        return manifest, {}

    return manifest, _verify_and_parse_vtn(manifest, gz_bytes)


def _normalize_ibge(codigo_ibge: int | str) -> str:
    if isinstance(codigo_ibge, bool):
        raise ValueError("Código IBGE inválido: booleano não permitido.")
    cleaned = str(codigo_ibge).strip()
    if not (cleaned.isascii() and cleaned.isdigit() and len(cleaned) == 7):
        raise ValueError(f"Código IBGE inválido: {codigo_ibge!r}. Informe 7 dígitos.")
    return cleaned


def get_vtn_municipio(
    codigo_ibge: int | str,
    *,
    local_dir: Path | None = None,
) -> ReferenciaVtnRfb | None:
    """Consulta referência fiscal VTN/ITR para o código IBGE informado (ou ``None``)."""
    ibge = _normalize_ibge(codigo_ibge)
    manifest, payload = _load_vtn_map(local_dir=local_dir)
    if manifest.status != "ok":
        return None
    raw = payload.get(ibge)
    if not isinstance(raw, dict):
        return None
    return ReferenciaVtnRfb(
        codigo_ibge=ibge,
        uf=raw["uf"],
        municipio=str(raw["municipio"]),
        ano_referencia=raw.get("ano_referencia", manifest.ano_referencia),
        aptidoes_brl_ha=VtnAptidoesBrlHa.model_validate(raw.get("aptidoes_brl_ha", {})),
        fonte=manifest.fonte,
        aviso_legal=manifest.aviso_legal,
    )


__all__ = [
    "VTN_AVISO_PADRAO",
    "VTN_DATA_FILENAME",
    "VTN_MANIFEST_FILENAME",
    "ReferenciaVtnRfb",
    "VtnAptidoesBrlHa",
    "VtnManifest",
    "clear_vtn_cache",
    "get_vtn_manifest",
    "get_vtn_municipio",
]
