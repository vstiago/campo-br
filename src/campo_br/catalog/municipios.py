"""Loader offline 100% stdlib da Base Municipal Agro (5.573 municípios IBGE).

Lê ``municipios-agro.json.gz`` e ``municipios-manifest.json`` diretamente de
``campo_br.data`` via ``importlib.resources``, validando o hash SHA-256 do
artefato antes de descompactar. Zero dependências pesadas em runtime.
"""

from __future__ import annotations

import copy
import gzip
import hashlib
import json
import unicodedata
from decimal import Decimal
from functools import lru_cache
from importlib.resources import files
from typing import Any, cast

from pydantic import Field

from campo_br.models._base import StrictOutputModel, UfBrasil

_MANIFEST_FILENAME = "municipios-manifest.json"
_DATASET_FILENAME = "municipios-agro.json.gz"

_EXPECTED_COLUMNS = (
    "code_muni",
    "name",
    "uf",
    "lat",
    "lon",
    "mf_ha",
    "fmp_ha",
    "mf_source",
    "bioma",
    "flags",
    "s2id_seca_count",
    "s2id_excesso_hidrico_count",
    "s2id_seca_ultimo_ano",
    "adapta_drought_present",
    "adapta_drought_2030_pess",
    "adapta_drought_2050_pess",
    "adapta_drought_class",
)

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


class MunicipioAgro(StrictOutputModel):
    """Registro municipal consolidado para os motores rurais do campo-br."""

    code_muni: int = Field(ge=1000000, le=9999999)
    name: str = Field(min_length=1)
    uf: UfBrasil
    centroid_lat: float = Field(ge=-90.0, le=90.0)
    centroid_lon: float = Field(ge=-180.0, le=180.0)
    mf_ha: Decimal = Field(gt=0)
    fmp_ha: Decimal = Field(gt=0)
    mf_source: str = Field(min_length=1)
    bioma: str = Field(min_length=1)
    amazonia_legal: bool
    sudene: bool
    semiarido: bool
    s2id_seca_count: int = Field(ge=0)
    s2id_excesso_hidrico_count: int = Field(ge=0)
    s2id_seca_ultimo_ano: int | None = None
    adapta_drought_present: Decimal | None = Field(default=None, ge=0, le=1)
    adapta_drought_2030_pess: Decimal | None = Field(default=None, ge=0, le=1)
    adapta_drought_2050_pess: Decimal | None = Field(default=None, ge=0, le=1)
    adapta_drought_class: str | None = None


def _normalize_text(value: str) -> str:
    """Remove acentos, converte para minúsculas e colapsa espaços."""
    decomposed = unicodedata.normalize("NFKD", value)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(ascii_only.lower().split())


def _normalize_uf(uf: str) -> UfBrasil:
    cleaned = uf.strip().upper()
    if cleaned not in _VALID_UFS:
        raise ValueError(f"UF inválida: {uf!r}.")
    return cast(UfBrasil, cleaned)


def _scaled_int_to_decimal(raw: int | None, scale: int) -> Decimal | None:
    if raw is None:
        return None
    return Decimal(raw) / Decimal(scale)


@lru_cache(maxsize=1)
def _load_catalog_state() -> tuple[
    dict[str, Any],
    tuple[MunicipioAgro, ...],
    dict[int, MunicipioAgro],
    dict[str, tuple[MunicipioAgro, ...]],
    tuple[tuple[str, MunicipioAgro], ...],
]:
    data_pkg = files("campo_br.data")
    manifest_raw = data_pkg.joinpath(_MANIFEST_FILENAME).read_text(encoding="utf-8")
    manifest: dict[str, Any] = json.loads(manifest_raw)

    artifact = manifest.get("artifact")
    if not isinstance(artifact, dict) or "sha256" not in artifact:
        raise ValueError("Manifesto municipal inválido: campo 'artifact.sha256' ausente.")

    expected_sha = str(artifact["sha256"])
    expected_size = artifact.get("size_bytes")
    gz_bytes = data_pkg.joinpath(_DATASET_FILENAME).read_bytes()

    if expected_size is not None and len(gz_bytes) != int(expected_size):
        raise ValueError(
            f"Tamanho divergente para {_DATASET_FILENAME}: "
            f"esperado {expected_size} bytes, obtido {len(gz_bytes)} bytes."
        )

    actual_sha = hashlib.sha256(gz_bytes).hexdigest()
    if actual_sha != expected_sha:
        raise ValueError(
            f"SHA-256 inválido para {_DATASET_FILENAME}: "
            f"esperado {expected_sha}, obtido {actual_sha}."
        )

    payload: dict[str, Any] = json.loads(gzip.decompress(gz_bytes).decode("utf-8"))
    columns = tuple(payload["columns"])
    if columns != _EXPECTED_COLUMNS:
        raise ValueError(f"Schema colunar inesperado em {_DATASET_FILENAME}: {columns!r}.")

    units = payload["units"]
    lat_lon_scale = float(units["lat_lon_scale"])
    mf_scale = int(units["mf_scale"])
    fmp_scale = int(units["fmp_scale"])
    adapta_scale = int(units["adapta_scale"])
    bits = units["flags_bits"]
    bit_amz = int(bits["amazonia_legal"])
    bit_sud = int(bits["sudene"])
    bit_semi = int(bits["semiarido"])

    dicts = payload["dicts"]
    ufs: list[str] = dicts["ufs"]
    mf_sources: list[str] = dicts["mf_sources"]
    biomas: list[str] = dicts["biomas"]
    adapta_classes: list[str] = dicts["adapta_classes"]

    cols: list[list[Any]] = payload["data"]
    n_rows = len(cols[0])
    if any(len(col) != n_rows for col in cols):
        raise ValueError(f"Colunas com comprimentos divergentes em {_DATASET_FILENAME}.")

    expected_rows = manifest.get("row_count")
    if expected_rows is not None and n_rows != int(expected_rows):
        raise ValueError(
            f"Contagem divergente em {_DATASET_FILENAME}: "
            f"manifesto={expected_rows}, arquivo={n_rows}."
        )

    (
        c_code,
        c_name,
        c_uf,
        c_lat,
        c_lon,
        c_mf,
        c_fmp,
        c_mf_src,
        c_bioma,
        c_flags,
        c_seca_cnt,
        c_exc_cnt,
        c_seca_last,
        c_ad_pres,
        c_ad_2030,
        c_ad_2050,
        c_ad_cls,
    ) = cols

    all_items: list[MunicipioAgro] = []
    by_code: dict[int, MunicipioAgro] = {}
    by_uf_mut: dict[str, list[MunicipioAgro]] = {}
    search_index: list[tuple[str, MunicipioAgro]] = []

    for i in range(n_rows):
        flags = int(c_flags[i])
        mf_dec = Decimal(int(c_mf[i])) / Decimal(mf_scale)
        fmp_dec = Decimal(int(c_fmp[i])) / Decimal(fmp_scale)
        ad_cls_idx = c_ad_cls[i]
        item = MunicipioAgro(
            code_muni=int(c_code[i]),
            name=str(c_name[i]),
            uf=cast(UfBrasil, ufs[int(c_uf[i])]),
            centroid_lat=int(c_lat[i]) / lat_lon_scale,
            centroid_lon=int(c_lon[i]) / lat_lon_scale,
            mf_ha=mf_dec,
            fmp_ha=fmp_dec,
            mf_source=mf_sources[int(c_mf_src[i])],
            bioma=biomas[int(c_bioma[i])],
            amazonia_legal=bool(flags & bit_amz),
            sudene=bool(flags & bit_sud),
            semiarido=bool(flags & bit_semi),
            s2id_seca_count=int(c_seca_cnt[i]),
            s2id_excesso_hidrico_count=int(c_exc_cnt[i]),
            s2id_seca_ultimo_ano=(None if c_seca_last[i] is None else int(c_seca_last[i])),
            adapta_drought_present=_scaled_int_to_decimal(c_ad_pres[i], adapta_scale),
            adapta_drought_2030_pess=_scaled_int_to_decimal(c_ad_2030[i], adapta_scale),
            adapta_drought_2050_pess=_scaled_int_to_decimal(c_ad_2050[i], adapta_scale),
            adapta_drought_class=(None if ad_cls_idx is None else adapta_classes[int(ad_cls_idx)]),
        )
        all_items.append(item)
        by_code[item.code_muni] = item
        by_uf_mut.setdefault(item.uf, []).append(item)
        search_index.append((_normalize_text(item.name), item))

    by_uf: dict[str, tuple[MunicipioAgro, ...]] = {
        uf_key: tuple(sorted(items, key=lambda m: (_normalize_text(m.name), m.code_muni)))
        for uf_key, items in by_uf_mut.items()
    }
    return manifest, tuple(all_items), by_code, by_uf, tuple(search_index)


def get_municipios_manifest() -> dict[str, Any]:
    """Retorna cópia do manifesto validado da base municipal."""
    manifest, *_ = _load_catalog_state()
    return copy.deepcopy(manifest)


def list_all_municipios() -> tuple[MunicipioAgro, ...]:
    """Retorna todos os municípios carregados da base compacta."""
    _, all_items, *_ = _load_catalog_state()
    return all_items


def get_municipio(code_muni: int | str) -> MunicipioAgro:
    """Consulta um município pelo código IBGE de 7 dígitos."""
    if isinstance(code_muni, bool):
        raise ValueError("Código IBGE inválido: booleano não permitido.")
    if isinstance(code_muni, str):
        stripped = code_muni.strip()
        if not stripped.isdigit() or len(stripped) != 7:
            raise ValueError(f"Código IBGE inválido: {code_muni!r}. Informe exatamente 7 dígitos.")
        code = int(stripped)
    elif isinstance(code_muni, int):
        code = code_muni
        if not (1000000 <= code <= 9999999):
            raise ValueError(f"Código IBGE inválido: {code_muni!r}. Informe exatamente 7 dígitos.")
    else:
        raise ValueError(f"Tipo inválido para código IBGE: {type(code_muni).__name__}.")

    _, _, by_code, *_ = _load_catalog_state()
    if code not in by_code:
        raise KeyError(f"Município IBGE não encontrado: {code}.")
    return by_code[code]


def list_municipios_by_uf(uf: str) -> list[MunicipioAgro]:
    """Lista os municípios de uma UF em ordem alfabética (sem acentos)."""
    normalized_uf = _normalize_uf(uf)
    _, _, _, by_uf, _ = _load_catalog_state()
    return list(by_uf.get(normalized_uf, ()))


def search_municipios(
    query: str,
    uf: str | None = None,
    limit: int = 20,
) -> list[MunicipioAgro]:
    """Busca municípios por nome (normalizado sem acentos) ou código IBGE de 7 dígitos."""
    if limit <= 0:
        return []

    uf_filter = _normalize_uf(uf) if uf is not None else None
    cleaned_raw = query.strip()
    if not cleaned_raw:
        if uf_filter is None:
            return []
        return list_municipios_by_uf(uf_filter)[:limit]

    _, _, by_code, _, search_index = _load_catalog_state()
    if cleaned_raw.isdigit() and len(cleaned_raw) == 7:
        item = by_code.get(int(cleaned_raw))
        if item is not None and (uf_filter is None or item.uf == uf_filter):
            return [item]
        return []

    norm_query = _normalize_text(cleaned_raw)
    if not norm_query:
        return []

    exact: list[tuple[str, MunicipioAgro]] = []
    prefix: list[tuple[str, MunicipioAgro]] = []
    contains: list[tuple[str, MunicipioAgro]] = []

    for norm_name, item in search_index:
        if uf_filter is not None and item.uf != uf_filter:
            continue
        if norm_name == norm_query:
            exact.append((norm_name, item))
        elif norm_name.startswith(norm_query):
            prefix.append((norm_name, item))
        elif norm_query in norm_name:
            contains.append((norm_name, item))

    def _sort_key(pair: tuple[str, MunicipioAgro]) -> tuple[str, str, int]:
        return (pair[0], pair[1].uf, pair[1].code_muni)

    exact.sort(key=_sort_key)
    prefix.sort(key=_sort_key)
    contains.sort(key=_sort_key)

    ordered = [item for _, item in (*exact, *prefix, *contains)]
    return ordered[:limit]


__all__ = [
    "MunicipioAgro",
    "get_municipio",
    "get_municipios_manifest",
    "list_all_municipios",
    "list_municipios_by_uf",
    "search_municipios",
]
