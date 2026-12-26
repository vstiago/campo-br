"""Loader offline e sob demanda dos 27 shards estaduais do ZARC 2026/2027.

Implementação 100% stdlib + Pydantic v2 (zero dependências pesadas em runtime).
O pacote Python embute apenas ``zarc-manifest.json`` (em ``campo_br.data``); os
shards ``zarc-<UF>.json.gz`` são lidos de diretório local, cache XDG ou baixados
sob demanda da GitHub Release ``data-zarc-*`` com verificação estrita de tamanho
e SHA-256 **antes** de descompactar.

Variáveis de ambiente suportadas:
- ``CAMPO_BR_OFFLINE=1``: proíbe qualquer acesso de rede; falha com
  ``FileNotFoundError`` quando o shard não estiver disponível localmente/cache.
- ``CAMPO_BR_ZARC_DIR``: diretório contendo ``zarc-<UF>.json.gz`` (e opcionalmente
  ``zarc-manifest.json``).

Nota: a fiação deste módulo no comando CLI ``campo-br dados baixar`` ocorrerá na
Issue #11 (WBS 4.1), onde ``src/campo_br/cli.py`` é criado.
"""

from __future__ import annotations

import gzip
import hashlib
import hmac
import json
import os
import re
import tempfile
import unicodedata
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from importlib.resources import files
from pathlib import Path
from typing import Any, cast

from pydantic import Field, field_validator, model_validator

from campo_br.catalog._fs import read_regular_file_nofollow
from campo_br.models._base import StrictOutputModel, UfBrasil

DEFAULT_GITHUB_REPO = "vstiago/campo-br"
ZARC_MANIFEST_FILENAME = "zarc-manifest.json"
_MAX_ZARC_MANIFEST_BYTES = 1024 * 1024
_MAX_ZARC_SHARD_BYTES = 20 * 1024 * 1024
_SHARD_FILENAME_RE = re.compile(r"zarc-[A-Z]{2}\.json\.gz")
_RELEASE_TAG_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_SHA256_HEX_RE = re.compile(r"[0-9a-fA-F]{64}")
_DEC_DIGIT_MAP: dict[str, int] = {"0": 0, "2": 20, "3": 30, "4": 40}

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


class ZarcSoloInfo(StrictOutputModel):
    """Metadados canônicos de classe de solo ZARC (legado 1/2/3 ou AD1-AD6 11..16)."""

    code: str = Field(min_length=1)
    label: str = Field(min_length=1)
    system: str = Field(min_length=1)


class ZarcCodeLabel(StrictOutputModel):
    """Par código/rótulo canônico dos dicionários de manejo ou clima."""

    code: str = Field(min_length=1)
    label: str = Field(min_length=1)


class ZarcSourceInfo(StrictOutputModel):
    """Proveniência auditável de cada recurso CKAN do MAPA ingerido."""

    role: str = Field(min_length=1)
    name: str = Field(min_length=1)
    url: str = Field(min_length=1)
    last_modified: str | None = None
    size_bytes: int = Field(ge=0)
    sha256: str = Field(min_length=64, max_length=64)
    raw_rows: int = Field(ge=0)
    ingested_rows: int = Field(ge=0)
    skipped_all_zero_rows: int = Field(ge=0)
    skipped_shadowed_rows: int = Field(ge=0)
    skipped_uf_mismatch_rows: int = Field(default=0, ge=0)
    empty_dec_cells: int = Field(ge=0)

    @field_validator("sha256")
    @classmethod
    def _check_sha256(cls, value: str) -> str:
        if _SHA256_HEX_RE.fullmatch(value) is None:
            raise ValueError(f"SHA-256 hexadecimal inválido em ZarcSourceInfo: {value!r}.")
        return value.lower()


class ZarcUfEntry(StrictOutputModel):
    """Metadados e integridade SHA-256 de um shard estadual ZARC."""

    uf: UfBrasil
    filename: str = Field(min_length=1)
    size_bytes: int = Field(gt=0)
    uncompressed_size_bytes: int = Field(gt=0)
    sha256: str = Field(min_length=64, max_length=64)
    row_count: int = Field(ge=0)
    municipios_count: int = Field(ge=0)
    culturas_count: int = Field(ge=0)
    janelas_count: int = Field(ge=0)
    safra_counts: dict[str, int]

    @field_validator("filename")
    @classmethod
    def _check_filename(cls, value: str) -> str:
        if Path(value).name != value or _SHARD_FILENAME_RE.fullmatch(value) is None:
            raise ValueError(f"Nome de shard ZARC inválido: {value!r}.")
        return value

    @field_validator("sha256")
    @classmethod
    def _check_sha256(cls, value: str) -> str:
        if _SHA256_HEX_RE.fullmatch(value) is None:
            raise ValueError(f"SHA-256 hexadecimal inválido em ZarcUfEntry: {value!r}.")
        return value.lower()


class ZarcManifest(StrictOutputModel):
    """Índice nacional dos 27 shards estaduais do ZARC."""

    schema_version: str = Field(min_length=1)
    encoding: str = Field(min_length=1)
    generated_at: str = Field(min_length=1)
    release_tag: str = Field(min_length=1)
    source_package_id: str = Field(min_length=1)
    ckan_api_url: str = Field(min_length=1)
    license: str = Field(min_length=1)
    sources: tuple[ZarcSourceInfo, ...]
    total_ufs: int = Field(ge=1, le=27)
    total_rows: int = Field(ge=0)
    total_size_bytes: int = Field(gt=0)
    total_uncompressed_size_bytes: int = Field(gt=0)
    safra_counts: dict[str, int]
    ufs: dict[str, ZarcUfEntry]
    notes: tuple[str, ...] = ()

    @field_validator("release_tag")
    @classmethod
    def _check_release_tag(cls, value: str) -> str:
        if ".." in value or _RELEASE_TAG_RE.fullmatch(value) is None:
            raise ValueError(f"release_tag ZARC inválida: {value!r}.")
        return value

    @model_validator(mode="after")
    def _check_ufs_keys_match_entries(self) -> ZarcManifest:
        for key, entry in self.ufs.items():
            if key != entry.uf:
                raise ValueError(
                    "Chave UF inconsistente no manifesto ZARC: "
                    f"chave={key!r}, entry.uf={entry.uf!r}."
                )
        return self


class ZarcRow(StrictOutputModel):
    """Linha decodificada da Tábua de Risco ZARC para um município."""

    code_muni: int = Field(ge=1000000, le=9999999)
    uf: UfBrasil
    cultura: str = Field(min_length=1)
    safra: str = Field(min_length=1)
    portaria: str = Field(min_length=1)
    manejo_code: str = Field(min_length=1)
    manejo_label: str = Field(min_length=1)
    clima_code: str = Field(min_length=1)
    clima_label: str = Field(min_length=1)
    ciclo: str = Field(min_length=1)
    solo_code: str = Field(min_length=1)
    solo_label: str = Field(min_length=1)
    solo_system: str = Field(min_length=1)
    nivel_manejo: str | None = None
    produtividade: str | None = None
    decendios_raw: str = Field(min_length=36, max_length=36)
    decendios: tuple[int, ...] = Field(min_length=36, max_length=36)


def _normalize_text(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(ascii_only.lower().split())


def _normalize_uf(uf: str) -> UfBrasil:
    cleaned = uf.strip().upper()
    if cleaned not in _VALID_UFS:
        raise ValueError(f"UF inválida: {uf!r}.")
    return cast(UfBrasil, cleaned)


def _normalize_code_muni(code_muni: int | str) -> int:
    if isinstance(code_muni, bool):
        raise ValueError("Código IBGE inválido: booleano não permitido.")
    if isinstance(code_muni, str):
        stripped = code_muni.strip()
        if not stripped.isdigit() or len(stripped) != 7:
            raise ValueError(f"Código IBGE inválido: {code_muni!r}. Informe exatamente 7 dígitos.")
        return int(stripped)
    if isinstance(code_muni, int):
        if not (1000000 <= code_muni <= 9999999):
            raise ValueError(f"Código IBGE inválido: {code_muni!r}. Informe exatamente 7 dígitos.")
        return code_muni
    raise ValueError(f"Tipo inválido para código IBGE: {type(code_muni).__name__}.")


def _is_offline(explicit_offline: bool) -> bool:
    if explicit_offline:
        return True
    env_val = os.environ.get("CAMPO_BR_OFFLINE", "").strip().lower()
    return env_val in {"1", "true", "yes"}


def _default_cache_dir() -> Path:
    xdg = os.environ.get("XDG_CACHE_HOME")
    base = Path(xdg) if xdg else Path.home() / ".cache"
    return base / "campo-br" / "zarc"


def _resolve_local_dir(local_dir: Path | None) -> Path | None:
    if local_dir is not None:
        return local_dir
    env_dir = os.environ.get("CAMPO_BR_ZARC_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    return None


def _atomic_write_bytes(target: Path, payload: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as tmp_fh:
            tmp_path = Path(tmp_fh.name)
            tmp_fh.write(payload)
        tmp_path.replace(target)
        tmp_path = None
    finally:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def _verify_shard_bytes(gz_bytes: bytes, entry: ZarcUfEntry, origin: str) -> None:
    if len(gz_bytes) != entry.size_bytes:
        raise ValueError(
            f"Tamanho inválido para shard ZARC {entry.uf} ({origin}): "
            f"esperado {entry.size_bytes} bytes, obtido {len(gz_bytes)} bytes."
        )
    actual_sha = hashlib.sha256(gz_bytes).hexdigest().lower()
    expected_sha = entry.sha256.lower()
    if not hmac.compare_digest(actual_sha, expected_sha):
        raise ValueError(
            f"SHA-256 inválido para shard ZARC {entry.uf} ({origin}): "
            f"esperado {expected_sha}, obtido {actual_sha}."
        )


def _default_fetcher(url: str) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "campo-br-zarc-loader/0.1 (+https://github.com/vstiago/campo-br)",
            "Accept": "application/octet-stream, */*",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data: bytes = resp.read()
            return data
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Falha ao baixar shard ZARC de {url}: {exc}") from exc


def _build_shard_url(manifest: ZarcManifest, entry: ZarcUfEntry) -> str:
    return (
        f"https://github.com/{DEFAULT_GITHUB_REPO}/releases/download/"
        f"{manifest.release_tag}/{entry.filename}"
    )


def decode_decendios(encoded: str) -> tuple[int, ...]:
    """Decodifica string fixa de 36 dígitos (``0/2/3/4``) em percentuais ``0/20/30/40``."""
    if len(encoded) != 36:
        raise ValueError(
            f"String de decêndios deve ter exatamente 36 dígitos; recebido {len(encoded)}."
        )
    values: list[int] = []
    for idx, ch in enumerate(encoded, start=1):
        pct = _DEC_DIGIT_MAP.get(ch)
        if pct is None:
            raise ValueError(f"Dígito de decêndio inválido na posição {idx}: {ch!r}.")
        values.append(pct)
    return tuple(values)


def _expand_delta_rle_munis(expr: str) -> list[int]:
    if not expr:
        return []
    out: list[int] = []
    prev = 0
    for token in expr.split(","):
        if "." in token:
            gap_s, len_s = token.split(".", 1)
            start = prev + int(gap_s)
            run_len = int(len_s)
        else:
            start = prev + int(token)
            run_len = 1
        end = start + run_len - 1
        out.extend(range(start, end + 1))
        prev = end
    return out


def get_zarc_manifest(
    *,
    cache_dir: Path | None = None,
    local_dir: Path | None = None,
) -> ZarcManifest:
    """Carrega o manifesto nacional ZARC (diretório local, cache ou embutido no wheel)."""
    resolved_local = _resolve_local_dir(local_dir)
    if resolved_local is not None:
        local_manifest = resolved_local / ZARC_MANIFEST_FILENAME
        if local_manifest.exists() or local_manifest.is_symlink():
            raw_local = read_regular_file_nofollow(local_manifest, _MAX_ZARC_MANIFEST_BYTES).decode(
                "utf-8"
            )
            return ZarcManifest.model_validate_json(raw_local)

    resolved_cache = cache_dir if cache_dir is not None else _default_cache_dir()
    cached_manifest = resolved_cache / ZARC_MANIFEST_FILENAME
    if cached_manifest.exists() or cached_manifest.is_symlink():
        raw_cache = read_regular_file_nofollow(cached_manifest, _MAX_ZARC_MANIFEST_BYTES).decode(
            "utf-8"
        )
        return ZarcManifest.model_validate_json(raw_cache)

    raw = files("campo_br.data").joinpath(ZARC_MANIFEST_FILENAME).read_text(encoding="utf-8")
    return ZarcManifest.model_validate_json(raw)


def _locate_or_fetch_shard_bytes(
    uf_code: UfBrasil,
    *,
    manifest: ZarcManifest,
    cache_dir: Path | None = None,
    local_dir: Path | None = None,
    offline: bool = False,
    fetcher: Callable[[str], bytes] | None = None,
) -> tuple[bytes, ZarcUfEntry, str, Path | None]:
    entry = manifest.ufs.get(uf_code)
    if entry is None:
        raise KeyError(f"UF {uf_code!r} não encontrada no manifesto ZARC.")

    resolved_local = _resolve_local_dir(local_dir)
    if resolved_local is not None:
        local_path = resolved_local / entry.filename
        if local_path.exists() or local_path.is_symlink():
            raw_bytes = read_regular_file_nofollow(local_path, _MAX_ZARC_SHARD_BYTES)
            _verify_shard_bytes(raw_bytes, entry, f"local:{local_path}")
            return raw_bytes, entry, f"local:{local_path}", local_path

    resolved_cache = cache_dir if cache_dir is not None else _default_cache_dir()
    cache_path = resolved_cache / entry.filename
    if cache_path.exists() or cache_path.is_symlink():
        raw_bytes = read_regular_file_nofollow(cache_path, _MAX_ZARC_SHARD_BYTES)
        _verify_shard_bytes(raw_bytes, entry, f"cache:{cache_path}")
        return raw_bytes, entry, f"cache:{cache_path}", cache_path

    if _is_offline(offline):
        raise FileNotFoundError(
            f"Shard ZARC da UF {uf_code} ({entry.filename}) não encontrado localmente "
            f"ou em cache ({cache_path}) e o modo offline está ativo. "
            "Use `campo-br dados baixar` (Issue #11) ou informe `local_dir`."
        )

    url = _build_shard_url(manifest, entry)
    fetch_fn = fetcher if fetcher is not None else _default_fetcher
    downloaded = fetch_fn(url)
    _verify_shard_bytes(downloaded, entry, f"download:{url}")
    _atomic_write_bytes(cache_path, downloaded)
    return downloaded, entry, f"download:{url}", cache_path


def load_zarc_uf(
    uf: str,
    *,
    cache_dir: Path | None = None,
    local_dir: Path | None = None,
    offline: bool = False,
    fetcher: Callable[[str], bytes] | None = None,
) -> dict[str, Any]:
    """Carrega o shard ZARC estadual com verificação estrita de tamanho e SHA-256."""
    uf_code = _normalize_uf(uf)
    manifest = get_zarc_manifest(cache_dir=cache_dir, local_dir=local_dir)
    gz_bytes, entry, _, _ = _locate_or_fetch_shard_bytes(
        uf_code,
        manifest=manifest,
        cache_dir=cache_dir,
        local_dir=local_dir,
        offline=offline,
        fetcher=fetcher,
    )
    payload: dict[str, Any] = json.loads(gzip.decompress(gz_bytes).decode("utf-8"))
    if payload.get("uf") != uf_code:
        raise ValueError(
            f"Shard ZARC inconsistente: esperado UF={uf_code}, obtido {payload.get('uf')!r}."
        )
    if int(payload.get("row_count", -1)) != entry.row_count:
        raise ValueError(
            f"Contagem divergente no shard ZARC {uf_code}: "
            f"manifesto={entry.row_count}, shard={payload.get('row_count')}."
        )
    return payload


def download_zarc_ufs(
    ufs: Sequence[str],
    *,
    cache_dir: Path | None = None,
    local_dir: Path | None = None,
    offline: bool = False,
    fetcher: Callable[[str], bytes] | None = None,
) -> dict[str, Path]:
    """Garante presença local (validada por SHA-256) dos shards das UFs informadas."""
    manifest = get_zarc_manifest(cache_dir=cache_dir, local_dir=local_dir)
    results: dict[str, Path] = {}
    for raw_uf in ufs:
        uf_code = _normalize_uf(raw_uf)
        _, _, _, saved_path = _locate_or_fetch_shard_bytes(
            uf_code,
            manifest=manifest,
            cache_dir=cache_dir,
            local_dir=local_dir,
            offline=offline,
            fetcher=fetcher,
        )
        assert saved_path is not None
        results[uf_code] = saved_path
    return results


def _uf_from_code_muni(code_muni: int) -> UfBrasil:
    # Tabela oficial IBGE de prefixos de 2 dígitos por UF.
    prefix_map: dict[int, UfBrasil] = {
        11: "RO",
        12: "AC",
        13: "AM",
        14: "RR",
        15: "PA",
        16: "AP",
        17: "TO",
        21: "MA",
        22: "PI",
        23: "CE",
        24: "RN",
        25: "PB",
        26: "PE",
        27: "AL",
        28: "SE",
        29: "BA",
        31: "MG",
        32: "ES",
        33: "RJ",
        35: "SP",
        41: "PR",
        42: "SC",
        43: "RS",
        50: "MS",
        51: "MT",
        52: "GO",
        53: "DF",
    }
    prefix = code_muni // 100000
    uf = prefix_map.get(prefix)
    if uf is None:
        raise ValueError(f"Prefixo IBGE inválido no código municipal: {code_muni}.")
    return uf


def query_zarc(
    code_muni: int | str,
    cultura: str | None = None,
    *,
    solo: str | None = None,
    manejo: str | None = None,
    safra: str | None = None,
    ciclo: str | None = None,
    nivel_manejo: str | None = None,
    cache_dir: Path | None = None,
    local_dir: Path | None = None,
    offline: bool = False,
    fetcher: Callable[[str], bytes] | None = None,
) -> list[ZarcRow]:
    """Consulta linhas ZARC decodificadas para um município IBGE e filtros opcionais."""
    muni_code = _normalize_code_muni(code_muni)
    uf_code = _uf_from_code_muni(muni_code)
    shard = load_zarc_uf(
        uf_code,
        cache_dir=cache_dir,
        local_dir=local_dir,
        offline=offline,
        fetcher=fetcher,
    )

    geos: list[int] = shard["g"]
    try:
        target_gi = geos.index(muni_code)
    except ValueError:
        return []

    culturas: list[str] = shard["culturas"]
    safras: list[str] = shard["safras"]
    portarias: list[str] = shard["portarias"]
    manejos: list[dict[str, str]] = shard["manejos"]
    climas: list[dict[str, str]] = shard["climas"]
    ciclos: list[str] = shard["ciclos"]
    solos: list[dict[str, str]] = shard["solos"]
    niveis_manejo: list[str] = shard["niveis_manejo"]
    produtividades: list[str] = shard["produtividades"]
    janelas: list[str] = shard["j"]

    cult_norm = _normalize_text(cultura) if cultura is not None else None
    solo_norm = solo.strip().upper() if solo is not None else None
    manejo_norm = _normalize_text(manejo) if manejo is not None else None
    safra_norm = _normalize_text(safra) if safra is not None else None
    ciclo_norm = ciclo.strip() if ciclo is not None else None
    nm_norm = nivel_manejo.strip().upper().removeprefix("NM") if nivel_manejo is not None else None

    rows: list[ZarcRow] = []
    for group in shard["d"]:
        c_idx, sa_idx, p_idx, m_idx, cl_idx, ci_idx, entries = group
        cult_val = culturas[c_idx]
        if cult_norm is not None and cult_norm not in _normalize_text(cult_val):
            continue
        safra_val = safras[sa_idx]
        if safra_norm is not None and _normalize_text(safra_val) != safra_norm:
            continue
        ciclo_val = ciclos[ci_idx]
        if ciclo_norm is not None and ciclo_val != ciclo_norm:
            continue
        manejo_item = manejos[m_idx]
        if manejo_norm is not None and (
            manejo_item["code"].lower() != manejo_norm
            and manejo_norm not in _normalize_text(manejo_item["label"])
        ):
            continue
        clima_item = climas[cl_idx]
        port_val = portarias[p_idx]

        for solo_idx, nm_idx, prod_idx, encoded_map in entries:
            solo_item = solos[solo_idx]
            if solo_norm is not None:
                solo_code_u = solo_item["code"].upper()
                solo_label_u = solo_item["label"].upper()
                if solo_norm != solo_code_u and not solo_label_u.startswith(solo_norm):
                    continue
            nm_raw = niveis_manejo[nm_idx]
            if nm_norm is not None and nm_raw != nm_norm:
                continue
            prod_raw = produtividades[prod_idx]

            j_idx = 0
            for part in encoded_map.split("|"):
                j_delta_s, munis_expr = part.split(":", 1)
                j_idx += int(j_delta_s)
                if target_gi not in _expand_delta_rle_munis(munis_expr):
                    continue
                dec_raw = janelas[j_idx]
                rows.append(
                    ZarcRow(
                        code_muni=muni_code,
                        uf=uf_code,
                        cultura=cult_val,
                        safra=safra_val,
                        portaria=port_val,
                        manejo_code=manejo_item["code"],
                        manejo_label=manejo_item["label"],
                        clima_code=clima_item["code"],
                        clima_label=clima_item["label"],
                        ciclo=ciclo_val,
                        solo_code=solo_item["code"],
                        solo_label=solo_item["label"],
                        solo_system=solo_item["system"],
                        nivel_manejo=(nm_raw or None),
                        produtividade=(prod_raw or None),
                        decendios_raw=dec_raw,
                        decendios=decode_decendios(dec_raw),
                    )
                )
    return rows


__all__ = [
    "ZARC_MANIFEST_FILENAME",
    "ZarcCodeLabel",
    "ZarcManifest",
    "ZarcRow",
    "ZarcSoloInfo",
    "ZarcSourceInfo",
    "ZarcUfEntry",
    "decode_decendios",
    "download_zarc_ufs",
    "get_zarc_manifest",
    "load_zarc_uf",
    "query_zarc",
]
