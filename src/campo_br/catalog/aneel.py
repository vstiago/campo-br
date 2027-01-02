"""Loader offline seguro (O_NOFOLLOW + SHA-256) das tarifas homologadas ANEEL (B2/A4).

Lê ``aneel-manifest.json`` e ``aneel-tarifas-rurais.json.gz`` de ``local_dir`` (ou
``CAMPO_BR_ANEEL_DIR`` / pacote ``campo_br.data`` / ``web/data/aneel``), validando
ausência de symlink (``O_NOFOLLOW``), limite de tamanho e hash SHA-256
(``hmac.compare_digest``) **antes** de descompactar, além do tamanho descompactado
e ausência estrita de ``float`` / ``NaN`` / ``Infinity`` no JSON.

Suporta mapeamento municipal ``1:N`` (concessionária principal + permissionárias
alternativas ordenadas pelo ETL por UCs rurais/totais decrescente).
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
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from importlib.resources import files
from pathlib import Path
from typing import Any

from pydantic import Field, field_validator

from campo_br.catalog._fs import read_regular_file_nofollow as _read_regular_file_nofollow
from campo_br.models._base import StrictOutputModel, UfBrasil

ANEEL_MANIFEST_FILENAME = "aneel-manifest.json"
ANEEL_DATA_FILENAME = "aneel-tarifas-rurais.json.gz"
MAX_ANEEL_GZ_BYTES = 5 * 1024 * 1024
MAX_ANEEL_UNCOMPRESSED_BYTES = 20 * 1024 * 1024
_SHA256_HEX_RE = re.compile(r"[0-9a-fA-F]{64}")

ANEEL_AVISO_PADRAO = (
    "Tarifas homologadas de aplicação da ANEEL (sem ICMS, PIS/COFINS nem bandeiras "
    "tarifárias) — referência informativa que não substitui a fatura nem contrato "
    "junto à distribuidora."
)


class AneelManifest(StrictOutputModel):
    """Manifesto de integridade das tarifas rurais homologadas ANEEL."""

    schema_version: str = Field(min_length=1)
    status: str = Field(min_length=1)
    gerado_em: str = Field(min_length=1)
    data_referencia: str = Field(min_length=1)
    fonte: str = Field(min_length=1)
    license: str = Field(min_length=1)
    source_url: str = Field(min_length=1)
    filename: str = Field(min_length=1)
    sha256: str = Field(min_length=64, max_length=64)
    size_bytes: int = Field(gt=0, le=MAX_ANEEL_GZ_BYTES)
    uncompressed_size_bytes: int = Field(gt=0, le=MAX_ANEEL_UNCOMPRESSED_BYTES)
    distribuidoras_count: int = Field(ge=0)
    municipios_count: int = Field(ge=0)
    embedded_in_wheel: bool = False
    notas: tuple[str, ...] = ()

    @field_validator("filename")
    @classmethod
    def _check_filename(cls, value: str) -> str:
        if Path(value).name != value or value != ANEEL_DATA_FILENAME:
            raise ValueError("Nome de arquivo ANEEL inválido.")
        return value

    @field_validator("sha256")
    @classmethod
    def _check_sha256(cls, value: str) -> str:
        if _SHA256_HEX_RE.fullmatch(value) is None:
            raise ValueError("SHA-256 inválido em AneelManifest.")
        return value.lower()


class AneelTarifaDistribuidora(StrictOutputModel):
    """Tarifa rural homologada de aplicação de uma distribuidora (R$/kWh, sem tributos)."""

    dist_id: int = Field(ge=1)
    sigla: str = Field(min_length=1)
    nome: str = Field(min_length=1)
    tipo: str = Field(min_length=1)
    reh: str | None = None
    vigencia_inicio: str = Field(min_length=1)
    vigencia_fim: str | None = None
    b2_tusd_brl_kwh: Decimal = Field(ge=0)
    b2_te_brl_kwh: Decimal = Field(ge=0)
    b2_brl_kwh: Decimal = Field(ge=0)
    a4_verde_fp_brl_kwh: Decimal | None = Field(default=None, ge=0)


class AneelContextoMunicipio(StrictOutputModel):
    """Distribuidora principal e alternativas atendendo um município IBGE (1:N)."""

    codigo_ibge: str = Field(min_length=7, max_length=7)
    uf: UfBrasil
    municipio: str = Field(min_length=1)
    data_referencia: str = Field(min_length=1)
    distribuidora_principal: AneelTarifaDistribuidora
    alternativas: tuple[AneelTarifaDistribuidora, ...] = ()
    fonte: str = Field(min_length=1)
    aviso_legal: str = Field(default=ANEEL_AVISO_PADRAO, min_length=1)


def _normalize_text(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = ascii_only.replace("_", " ").replace("-", " ")
    return " ".join(cleaned.lower().split())


def _normalize_ibge(codigo_ibge: int | str) -> str:
    if isinstance(codigo_ibge, bool):
        raise ValueError("Código IBGE inválido: booleano não permitido.")
    cleaned = str(codigo_ibge).strip()
    if not (cleaned.isascii() and cleaned.isdigit() and len(cleaned) == 7):
        raise ValueError("Código IBGE inválido. Informe 7 dígitos.")
    return cleaned


def _reject_float(raw: str) -> Any:
    del raw
    raise ValueError("Valor float não permitido na base ANEEL.")


def _to_int(raw: Any, *, field_name: str) -> int:
    if isinstance(raw, (bool, float)) or not isinstance(raw, int):
        raise ValueError(f"Valor inteiro inválido para campo ANEEL '{field_name}'.")
    return raw


def _to_decimal(raw: Any, *, field_name: str) -> Decimal:
    if isinstance(raw, (bool, float)) or raw is None:
        raise ValueError(f"Valor inválido para campo Decimal ANEEL '{field_name}'.")
    try:
        dec = Decimal(str(raw))
    except InvalidOperation as exc:
        raise ValueError(f"Valor Decimal inválido para campo ANEEL '{field_name}'.") from exc
    if not dec.is_finite():
        raise ValueError(f"Valor Decimal não finito para campo ANEEL '{field_name}'.")
    return dec


def _to_decimal_opt(raw: Any, *, field_name: str) -> Decimal | None:
    if raw is None:
        return None
    return _to_decimal(raw, field_name=field_name)


def _resolve_local_dir(local_dir: Path | None) -> Path | None:
    if local_dir is not None:
        return local_dir
    env_dir = os.environ.get("CAMPO_BR_ANEEL_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    return None


def get_aneel_manifest(*, local_dir: Path | None = None) -> AneelManifest:
    """Carrega o manifesto ANEEL (local ou embutido no pacote)."""
    resolved = _resolve_local_dir(local_dir)
    if resolved is not None:
        man_path = resolved / ANEEL_MANIFEST_FILENAME
        if man_path.exists() or man_path.is_symlink():
            raw = _read_regular_file_nofollow(man_path, 1024 * 1024).decode("utf-8")
            return AneelManifest.model_validate_json(raw)
    raw = files("campo_br.data").joinpath(ANEEL_MANIFEST_FILENAME).read_text(encoding="utf-8")
    return AneelManifest.model_validate_json(raw)


def _verify_and_parse_aneel(manifest: AneelManifest, gz_bytes: bytes) -> dict[str, Any]:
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
        decompressed = gz_fh.read(MAX_ANEEL_UNCOMPRESSED_BYTES + 1)
    if len(decompressed) > MAX_ANEEL_UNCOMPRESSED_BYTES:
        raise ValueError("Conteúdo descompactado de ANEEL excedeu limite seguro.")
    if len(decompressed) != manifest.uncompressed_size_bytes:
        raise ValueError(
            f"Tamanho descompactado inválido para {manifest.filename}: "
            f"esperado {manifest.uncompressed_size_bytes} bytes, obtido {len(decompressed)} bytes."
        )
    payload = json.loads(
        decompressed.decode("utf-8"),
        parse_float=_reject_float,
        parse_constant=_reject_float,
    )
    if not isinstance(payload, dict):
        raise ValueError("Formato inválido na base ANEEL.")
    return payload


def _read_embedded_aneel_bytes(filename: str) -> bytes | None:
    pkg_resource = files("campo_br.data").joinpath(filename)
    if pkg_resource.is_file():
        return pkg_resource.read_bytes()
    repo_web = Path(__file__).resolve().parents[3] / "web" / "data" / "aneel"
    fallback = repo_web / filename
    if fallback.exists() or fallback.is_symlink():
        return _read_regular_file_nofollow(fallback, MAX_ANEEL_GZ_BYTES)
    return None


@lru_cache(maxsize=1)
def _load_aneel_map_embedded() -> tuple[AneelManifest, dict[str, Any]]:
    manifest = get_aneel_manifest(local_dir=None)
    gz_bytes = _read_embedded_aneel_bytes(manifest.filename)
    if gz_bytes is None:
        return manifest, {}
    return manifest, _verify_and_parse_aneel(manifest, gz_bytes)


def clear_aneel_cache() -> None:
    """Limpa o cache em memória do snapshot embutido ANEEL."""
    _load_aneel_map_embedded.cache_clear()


def _load_aneel_map(*, local_dir: Path | None = None) -> tuple[AneelManifest, dict[str, Any]]:
    resolved = _resolve_local_dir(local_dir)
    if resolved is None:
        return _load_aneel_map_embedded()

    manifest = get_aneel_manifest(local_dir=resolved)
    gz_bytes: bytes | None = None

    data_path = resolved / manifest.filename
    if data_path.exists() or data_path.is_symlink():
        gz_bytes = _read_regular_file_nofollow(data_path, MAX_ANEEL_GZ_BYTES)

    if gz_bytes is None:
        gz_bytes = _read_embedded_aneel_bytes(manifest.filename)

    if gz_bytes is None:
        return manifest, {}

    return manifest, _verify_and_parse_aneel(manifest, gz_bytes)


def _hydrate_dist(dist_id: int, raw: Any) -> AneelTarifaDistribuidora | None:
    if not isinstance(raw, dict):
        return None
    return AneelTarifaDistribuidora(
        dist_id=dist_id,
        sigla=str(raw["s"]),
        nome=str(raw["n"]),
        tipo=str(raw.get("t", "concessionaria")),
        reh=str(raw["reh"]) if raw.get("reh") else None,
        vigencia_inicio=str(raw["vi"]),
        vigencia_fim=str(raw["vf"]) if raw.get("vf") else None,
        b2_tusd_brl_kwh=_to_decimal(raw["b2_tusd"], field_name="b2_tusd"),
        b2_te_brl_kwh=_to_decimal(raw["b2_te"], field_name="b2_te"),
        b2_brl_kwh=_to_decimal(raw["b2"], field_name="b2"),
        a4_verde_fp_brl_kwh=_to_decimal_opt(raw.get("a4_fp"), field_name="a4_fp"),
    )


def get_aneel_municipio(
    codigo_ibge: int | str,
    *,
    distribuidora: str | None = None,
    local_dir: Path | None = None,
) -> tuple[AneelManifest, AneelContextoMunicipio | None]:
    """Consulta tarifas rurais homologadas ANEEL para município IBGE com suporte 1:N."""
    ibge = _normalize_ibge(codigo_ibge)
    if distribuidora is not None and (
        len(distribuidora) > 60 or any(ord(ch) < 32 or ord(ch) == 127 for ch in distribuidora)
    ):
        raise ValueError("Identificador de distribuidora inválido.")

    manifest, payload = _load_aneel_map(local_dir=local_dir)
    if manifest.status != "ok" or not payload:
        return manifest, None

    dists_map = payload.get("dists", {})
    muni_map = payload.get("muni", {})
    if not isinstance(dists_map, dict) or not isinstance(muni_map, dict):
        return manifest, None

    raw_ids = muni_map.get(ibge)
    if not isinstance(raw_ids, list) or not raw_ids:
        return manifest, None

    hydrated: list[AneelTarifaDistribuidora] = []
    for raw_id in raw_ids:
        dist_id = _to_int(raw_id, field_name="dist_id")
        item = _hydrate_dist(dist_id, dists_map.get(str(dist_id)))
        if item is not None:
            hydrated.append(item)

    if not hydrated:
        return manifest, None

    principal_idx = 0
    if distribuidora is not None and distribuidora.strip():
        target = _normalize_text(distribuidora)
        for idx, item in enumerate(hydrated):
            if target in {
                str(item.dist_id),
                _normalize_text(item.sigla),
                _normalize_text(item.nome),
            }:
                principal_idx = idx
                break

    from campo_br.catalog.municipios import get_municipio

    principal = hydrated[principal_idx]
    alternativas = tuple(item for idx, item in enumerate(hydrated) if idx != principal_idx)
    muni = get_municipio(ibge)
    return manifest, AneelContextoMunicipio(
        codigo_ibge=ibge,
        uf=muni.uf,
        municipio=muni.name,
        data_referencia=manifest.data_referencia,
        distribuidora_principal=principal,
        alternativas=alternativas,
        fonte=manifest.fonte,
        aviso_legal=ANEEL_AVISO_PADRAO,
    )


__all__ = [
    "ANEEL_AVISO_PADRAO",
    "ANEEL_DATA_FILENAME",
    "ANEEL_MANIFEST_FILENAME",
    "MAX_ANEEL_GZ_BYTES",
    "MAX_ANEEL_UNCOMPRESSED_BYTES",
    "AneelContextoMunicipio",
    "AneelManifest",
    "AneelTarifaDistribuidora",
    "clear_aneel_cache",
    "get_aneel_manifest",
    "get_aneel_municipio",
]
