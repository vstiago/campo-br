"""Helper reutilizável e 100% offline para inspecionar status e SHA-256 dos dados locais."""

from __future__ import annotations

import hashlib
import hmac
from importlib.resources import files
from pathlib import Path
from typing import Any

from campo_br.catalog.cultivares import get_cultivares_manifest
from campo_br.catalog.municipios import get_municipios_manifest
from campo_br.catalog.pncp import get_pncp_manifest
from campo_br.catalog.sicor import get_sicor_manifest
from campo_br.catalog.sisser import get_sisser_manifest
from campo_br.catalog.vtn import get_vtn_manifest
from campo_br.catalog.zarc import (
    _default_cache_dir,
    _resolve_local_dir,
    get_zarc_manifest,
)
from campo_br.core.citations import AVISO_LEGAL_CAMPO
from campo_br.params import load_all_parameter_versions


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest().lower()


def collect_dados_status(
    *,
    cache_dir: Path | None = None,
    local_dir: Path | None = None,
    include_paths: bool = False,
) -> dict[str, Any]:
    """Coleta status offline da base municipal, TOMLs normativos e shards ZARC.

    Quando ``include_paths=False`` (padrão seguro para MCP), omite caminhos absolutos
    do sistema de arquivos do host, retornando apenas metadados, contagens e status SHA-256.
    """
    muni_manifest = get_municipios_manifest()
    muni_artifact = muni_manifest.get("artifact", {})
    muni_bytes = files("campo_br.data").joinpath("municipios-agro.json.gz").read_bytes()
    muni_sha = hashlib.sha256(muni_bytes).hexdigest().lower()
    muni_expected_sha = str(muni_artifact.get("sha256", "")).lower()

    param_versions = [
        {
            "version": item.meta.version,
            "effective_from": item.meta.effective_from.isoformat(),
            "provisional": item.meta.provisional,
            "description": item.meta.description,
        }
        for item in load_all_parameter_versions()
    ]

    zarc_manifest = get_zarc_manifest(cache_dir=cache_dir, local_dir=local_dir)
    resolved_local = _resolve_local_dir(local_dir)
    resolved_cache = cache_dir if cache_dir is not None else _default_cache_dir()

    uf_statuses: list[dict[str, Any]] = []
    cached_count = 0
    valid_count = 0
    for uf_code in sorted(zarc_manifest.ufs):
        entry = zarc_manifest.ufs[uf_code]
        found_path: Path | None = None
        origin: str | None = None
        if resolved_local is not None:
            candidate = resolved_local / entry.filename
            if candidate.is_file():
                found_path = candidate
                origin = "local"
        if found_path is None:
            candidate = resolved_cache / entry.filename
            if candidate.is_file():
                found_path = candidate
                origin = "cache"

        if found_path is None:
            uf_statuses.append(
                {
                    "uf": uf_code,
                    "filename": entry.filename,
                    "cached": False,
                    "origin": None,
                    "expected_size_bytes": entry.size_bytes,
                    "actual_size_bytes": None,
                    "sha256_ok": None,
                }
            )
        else:
            cached_count += 1
            actual_size = found_path.stat().st_size
            actual_sha = _sha256_file(found_path)
            sha_ok = actual_size == entry.size_bytes and hmac.compare_digest(
                actual_sha, entry.sha256.lower()
            )
            if sha_ok:
                valid_count += 1
            uf_statuses.append(
                {
                    "uf": uf_code,
                    "filename": entry.filename,
                    "cached": True,
                    "origin": origin,
                    "expected_size_bytes": entry.size_bytes,
                    "actual_size_bytes": actual_size,
                    "sha256_ok": sha_ok,
                }
            )

    zarc_info: dict[str, Any] = {
        "release_tag": zarc_manifest.release_tag,
        "license": zarc_manifest.license,
        "total_ufs": zarc_manifest.total_ufs,
        "total_rows": zarc_manifest.total_rows,
        "cached_ufs": cached_count,
        "valid_ufs": valid_count,
        "ufs": uf_statuses,
    }
    if include_paths:
        zarc_info["cache_dir"] = str(resolved_cache)
        zarc_info["local_dir"] = str(resolved_local) if resolved_local is not None else None

    pncp_manifest = get_pncp_manifest()
    vtn_manifest = get_vtn_manifest()
    sisser_manifest = get_sisser_manifest()
    sicor_manifest = get_sicor_manifest()
    cultivares_manifest = get_cultivares_manifest()

    return {
        "municipios_agro": {
            "filename": "municipios-agro.json.gz",
            "row_count": muni_manifest.get("row_count"),
            "size_bytes": len(muni_bytes),
            "sha256_ok": hmac.compare_digest(muni_sha, muni_expected_sha),
        },
        "parametros_toml": param_versions,
        "zarc": zarc_info,
        "pncp": {
            "status": pncp_manifest.status,
            "gerado_em": pncp_manifest.gerado_em,
            "fonte": pncp_manifest.fonte,
            "total_editais": pncp_manifest.total_editais,
            "ufs_count": pncp_manifest.ufs_count,
        },
        "vtn": {
            "status": vtn_manifest.status,
            "gerado_em": vtn_manifest.gerado_em,
            "fonte": vtn_manifest.fonte,
            "ano_referencia": vtn_manifest.ano_referencia,
            "municipios_count": vtn_manifest.municipios_count,
            "size_bytes": vtn_manifest.size_bytes,
            "sha256": vtn_manifest.sha256,
        },
        "sisser": {
            "status": sisser_manifest.status,
            "gerado_em": sisser_manifest.gerado_em,
            "fonte": sisser_manifest.fonte,
            "municipios_count": sisser_manifest.municipios_count,
            "series_count": sisser_manifest.series_count,
            "size_bytes": sisser_manifest.size_bytes,
            "sha256": sisser_manifest.sha256,
        },
        "sicor": {
            "status": sicor_manifest.status,
            "gerado_em": sicor_manifest.gerado_em,
            "fonte": sicor_manifest.fonte,
            "safra_credito": sicor_manifest.safra_credito,
            "ufs_count": sicor_manifest.ufs_count,
            "municipios_count": sicor_manifest.municipios_count,
            "proagro_series_count": sicor_manifest.proagro_series_count,
            "size_bytes": sicor_manifest.size_bytes,
            "sha256": sicor_manifest.sha256,
        },
        "cultivares": {
            "status": cultivares_manifest.status,
            "gerado_em": cultivares_manifest.gerado_em,
            "fonte": cultivares_manifest.fonte,
            "ufs_count": cultivares_manifest.ufs_count,
            "culturas_count": cultivares_manifest.culturas_count,
            "cultivares_count": cultivares_manifest.cultivares_count,
            "size_bytes": cultivares_manifest.size_bytes,
            "sha256": cultivares_manifest.sha256,
        },
        "aviso_legal": AVISO_LEGAL_CAMPO,
    }


__all__ = ["collect_dados_status"]
