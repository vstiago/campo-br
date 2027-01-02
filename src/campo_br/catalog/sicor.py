"""Loader offline seguro (O_NOFOLLOW + SHA-256) do resumo agregado SICOR/PROAGRO (BCB).

Lê ``sicor-manifest.json`` e ``sicor-resumo.json.gz`` de ``local_dir`` (ou
``CAMPO_BR_SICOR_DIR`` / pacote ``campo_br.data`` / ``web/data/sicor``), validando
ausência de symlink (``O_NOFOLLOW``), limite de tamanho e hash SHA-256
(``hmac.compare_digest``) **antes** de descompactar, além do tamanho descompactado
e ausência estrita de ``float`` no JSON.

Fallback geográfico automático para ``instituicoes_ativas``:
- Para ``empresarial`` (mapeado também para ``demais``), prioriza ``ifs_uf``
  (``nivel_geografico_ifs="uf"``, ``escopo_ifs="universo_completo_uf"``), evitando
  viés de seleção da Seção 3 do SICOR.
- Para ``pronaf`` / ``pronamp`` (ou demais linhas quando presentes em ``ifs_muni``),
  usa ``ifs_muni`` (``nivel_geografico_ifs="municipio"``,
  ``escopo_ifs="credito_publico_e_proagro"``) e cai para ``ifs_uf`` caso ausente.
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
from typing import Any, Literal

from pydantic import Field, field_validator

from campo_br.catalog._fs import read_regular_file_nofollow as _read_regular_file_nofollow
from campo_br.catalog.municipios import get_municipio
from campo_br.models._base import StrictOutputModel, UfBrasil

SICOR_MANIFEST_FILENAME = "sicor-manifest.json"
SICOR_DATA_FILENAME = "sicor-resumo.json.gz"
MAX_SICOR_GZ_BYTES = 10 * 1024 * 1024
MAX_SICOR_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
_SHA256_HEX_RE = re.compile(r"[0-9a-fA-F]{64}")

SICOR_AVISO_PADRAO = (
    "Estatísticas históricas agregadas do SICOR/PROAGRO (Banco Central do Brasil, "
    "Zero-PII e supressão k=10) — não constituem oferta de crédito, cotação nem "
    "garantia de taxa ou aprovação bancária."
)

NivelGeograficoIfs = Literal["municipio", "uf"]
EscopoIfs = Literal["credito_publico_e_proagro", "universo_completo_uf"]


class SicorManifest(StrictOutputModel):
    """Manifesto de integridade do resumo agregado SICOR/PROAGRO (BCB)."""

    schema_version: str = Field(min_length=1)
    status: str = Field(min_length=1)
    gerado_em: str = Field(min_length=1)
    fonte: str = Field(min_length=1)
    license: str = Field(min_length=1)
    source_url: str = Field(min_length=1)
    safra_credito: str = Field(min_length=1)
    safras_proagro: tuple[str, ...] = ()
    min_n_bucket: int = Field(ge=1)
    min_n_quartis: int = Field(ge=1)
    filename: str = Field(min_length=1)
    sha256: str = Field(min_length=64, max_length=64)
    size_bytes: int = Field(gt=0, le=MAX_SICOR_GZ_BYTES)
    uncompressed_size_bytes: int = Field(gt=0, le=MAX_SICOR_UNCOMPRESSED_BYTES)
    ufs_count: int = Field(ge=0)
    municipios_count: int = Field(ge=0)
    ifs_count: int = Field(ge=0)
    proagro_series_count: int = Field(ge=0)
    embedded_in_wheel: bool = False
    notas: tuple[str, ...] = ()

    @field_validator("filename")
    @classmethod
    def _check_filename(cls, value: str) -> str:
        if Path(value).name != value or value != SICOR_DATA_FILENAME:
            raise ValueError("Nome de arquivo SICOR inválido.")
        return value

    @field_validator("sha256")
    @classmethod
    def _check_sha256(cls, value: str) -> str:
        if _SHA256_HEX_RE.fullmatch(value) is None:
            raise ValueError("SHA-256 inválido em SicorManifest.")
        return value.lower()


class SicorInstituicaoAtiva(StrictOutputModel):
    """Instituição financeira ativa agregada (sem CNPJ nem agência)."""

    if_id: int = Field(ge=1)
    nome: str = Field(min_length=1)
    segmento: str = Field(min_length=1)
    operacoes_count: int = Field(ge=0)
    participacao_ops_pct: Decimal = Field(ge=0)
    participacao_vol_pct: Decimal | None = None
    taxa_p50_pct: Decimal | None = None


class SicorTaxaPraticada(StrictOutputModel):
    """Distribuição agregada de juros efetivamente contratados (UF x programa x finalidade)."""

    programa: str = Field(min_length=1)
    finalidade: str = Field(min_length=1)
    n_operacoes: int = Field(ge=0)
    volume_total_brl: Decimal = Field(ge=0)
    p25_pct: Decimal | None = None
    p50_pct: Decimal | None = None
    p75_pct: Decimal | None = None
    media_ponderada_pct: Decimal | None = None
    pct_pos_fixado: Decimal | None = None
    pct_taxa_zero: Decimal | None = None
    valor_medio_ha_brl: Decimal | None = None


class SicorProagroResumo(StrictOutputModel):
    """Resumo multi-safra fechado de sinistralidade PROAGRO por UF x cultura x modalidade."""

    uf: UfBrasil
    cultura: str = Field(min_length=1)
    modalidade: str = Field(min_length=1)
    n_operacoes: int = Field(ge=0)
    valor_enquadrado_brl: Decimal = Field(ge=0)
    adicional_total_brl: Decimal = Field(ge=0)
    cops_count: int = Field(ge=0)
    frequencia_cop_pct: Decimal | None = None
    cobertura_deferida_brl: Decimal | None = None
    sinistralidade_sobre_adicional_pct: Decimal | None = None
    taxa_sinistro_custeio_pct: Decimal | None = None


class SicorContextoCredito(StrictOutputModel):
    """Contexto empírico consolidado de crédito rural e PROAGRO para um município."""

    codigo_ibge: str = Field(min_length=7, max_length=7)
    uf: UfBrasil
    municipio: str = Field(min_length=1)
    safra_credito: str = Field(min_length=1)
    safras_proagro: tuple[str, ...] = ()
    programa: str = Field(min_length=1)
    finalidade: str = Field(min_length=1)
    nivel_geografico_ifs: NivelGeograficoIfs | None = None
    escopo_ifs: EscopoIfs | None = None
    instituicoes_ativas: tuple[SicorInstituicaoAtiva, ...] = ()
    taxa_p50_municipal_pct: Decimal | None = None
    taxa_praticada: SicorTaxaPraticada | None = None
    proagro_resumo: tuple[SicorProagroResumo, ...] = ()
    fonte: str = Field(min_length=1)
    aviso_legal: str = Field(default=SICOR_AVISO_PADRAO, min_length=1)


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
    raise ValueError("Valor float não permitido na base SICOR.")


def _to_int(raw: Any, *, field_name: str) -> int:
    if isinstance(raw, (bool, float)) or not isinstance(raw, int):
        raise ValueError(f"Valor inteiro inválido para campo SICOR '{field_name}'.")
    return raw


def _to_decimal(raw: Any, *, field_name: str) -> Decimal:
    if isinstance(raw, (bool, float)) or raw is None:
        raise ValueError(f"Valor inválido para campo Decimal SICOR '{field_name}'.")
    try:
        dec = Decimal(str(raw))
    except InvalidOperation as exc:
        raise ValueError(f"Valor Decimal inválido para campo SICOR '{field_name}'.") from exc
    if not dec.is_finite():
        raise ValueError(f"Valor Decimal não finito para campo SICOR '{field_name}'.")
    return dec


def _to_decimal_opt(raw: Any, *, field_name: str) -> Decimal | None:
    if raw is None:
        return None
    return _to_decimal(raw, field_name=field_name)


def _resolve_local_dir(local_dir: Path | None) -> Path | None:
    if local_dir is not None:
        return local_dir
    env_dir = os.environ.get("CAMPO_BR_SICOR_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    return None


def get_sicor_manifest(*, local_dir: Path | None = None) -> SicorManifest:
    """Carrega o manifesto SICOR (local ou embutido no pacote)."""
    resolved = _resolve_local_dir(local_dir)
    if resolved is not None:
        man_path = resolved / SICOR_MANIFEST_FILENAME
        if man_path.exists() or man_path.is_symlink():
            raw = _read_regular_file_nofollow(man_path, 1024 * 1024).decode("utf-8")
            return SicorManifest.model_validate_json(raw)
    raw = files("campo_br.data").joinpath(SICOR_MANIFEST_FILENAME).read_text(encoding="utf-8")
    return SicorManifest.model_validate_json(raw)


def _verify_and_parse_sicor(manifest: SicorManifest, gz_bytes: bytes) -> dict[str, Any]:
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
        decompressed = gz_fh.read(MAX_SICOR_UNCOMPRESSED_BYTES + 1)
    if len(decompressed) > MAX_SICOR_UNCOMPRESSED_BYTES:
        raise ValueError("Conteúdo descompactado de SICOR excedeu limite seguro.")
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
        raise ValueError("Formato inválido na base SICOR.")
    return payload


def _read_embedded_sicor_bytes(filename: str) -> bytes | None:
    pkg_resource = files("campo_br.data").joinpath(filename)
    if pkg_resource.is_file():
        return pkg_resource.read_bytes()
    repo_web = Path(__file__).resolve().parents[3] / "web" / "data" / "sicor"
    fallback = repo_web / filename
    if fallback.exists() or fallback.is_symlink():
        return _read_regular_file_nofollow(fallback, MAX_SICOR_GZ_BYTES)
    return None


@lru_cache(maxsize=1)
def _load_sicor_map_embedded() -> tuple[SicorManifest, dict[str, Any]]:
    manifest = get_sicor_manifest(local_dir=None)
    gz_bytes = _read_embedded_sicor_bytes(manifest.filename)
    if gz_bytes is None:
        return manifest, {}
    return manifest, _verify_and_parse_sicor(manifest, gz_bytes)


def clear_sicor_cache() -> None:
    """Limpa o cache em memória do snapshot embutido de SICOR."""
    _load_sicor_map_embedded.cache_clear()


def _load_sicor_map(*, local_dir: Path | None = None) -> tuple[SicorManifest, dict[str, Any]]:
    resolved = _resolve_local_dir(local_dir)
    if resolved is None:
        return _load_sicor_map_embedded()

    manifest = get_sicor_manifest(local_dir=resolved)
    gz_bytes: bytes | None = None

    data_path = resolved / manifest.filename
    if data_path.exists() or data_path.is_symlink():
        gz_bytes = _read_regular_file_nofollow(data_path, MAX_SICOR_GZ_BYTES)

    if gz_bytes is None:
        gz_bytes = _read_embedded_sicor_bytes(manifest.filename)

    if gz_bytes is None:
        return manifest, {}

    return manifest, _verify_and_parse_sicor(manifest, gz_bytes)


def _program_candidates(programa: str | None) -> tuple[str, tuple[str, ...], bool]:
    """Retorna ``(label_programa, chaves_busca, preferir_uf)``."""
    if programa is None or not programa.strip():
        return "pronaf", ("pronaf", "pronamp", "demais", "empresarial"), False
    norm = _normalize_text(programa).replace(" ", "_")
    if norm == "empresarial":
        return "empresarial", ("empresarial", "demais"), True
    if norm == "outros":
        return norm, ("outros", "demais"), False
    return norm, (norm,), False


def _pick_key(mapping: Any, candidates: tuple[str, ...]) -> tuple[str | None, Any]:
    if not isinstance(mapping, dict):
        return None, None
    for key in candidates:
        if key in mapping:
            return key, mapping[key]
    return None, None


def _hydrate_if_rows(
    rows_raw: Any,
    ifs_dict: dict[str, Any],
    *,
    is_uf: bool,
) -> tuple[SicorInstituicaoAtiva, ...]:
    if not isinstance(rows_raw, list):
        return ()
    items: list[SicorInstituicaoAtiva] = []
    for row in rows_raw:
        if not isinstance(row, list) or len(row) < 3:
            continue
        raw_id = _to_int(row[0], field_name="if_id")
        meta = ifs_dict.get(str(raw_id))
        if not isinstance(meta, list) or len(meta) < 2:
            continue
        pct_vol = _to_decimal_opt(row[3], field_name="pct_vol") if is_uf and len(row) >= 4 else None
        p50 = _to_decimal_opt(row[4], field_name="p50") if is_uf and len(row) >= 5 else None
        items.append(
            SicorInstituicaoAtiva(
                if_id=raw_id,
                nome=str(meta[0]),
                segmento=str(meta[1]),
                operacoes_count=_to_int(row[1], field_name="n"),
                participacao_ops_pct=_to_decimal(row[2], field_name="pct_ops"),
                participacao_vol_pct=pct_vol,
                taxa_p50_pct=p50,
            )
        )
    return tuple(items)


def _hydrate_taxa(
    juros_uf: Any,
    uf: str,
    prog_candidates: tuple[str, ...],
    fin_key: str,
) -> tuple[str | None, SicorTaxaPraticada | None]:
    if not isinstance(juros_uf, dict):
        return None, None
    uf_map = juros_uf.get(uf)
    prog_key, prog_map = _pick_key(uf_map, prog_candidates)
    if prog_key is None or not isinstance(prog_map, dict):
        return None, None
    raw = prog_map.get(fin_key)
    if not isinstance(raw, dict):
        return prog_key, None
    return prog_key, SicorTaxaPraticada(
        programa=prog_key,
        finalidade=fin_key,
        n_operacoes=_to_int(raw["n"], field_name="n"),
        volume_total_brl=_to_decimal(raw["vol"], field_name="vol"),
        p25_pct=_to_decimal_opt(raw.get("p25"), field_name="p25"),
        p50_pct=_to_decimal_opt(raw.get("p50"), field_name="p50"),
        p75_pct=_to_decimal_opt(raw.get("p75"), field_name="p75"),
        media_ponderada_pct=_to_decimal_opt(raw.get("mp"), field_name="mp"),
        pct_pos_fixado=_to_decimal_opt(raw.get("pos_pct"), field_name="pos_pct"),
        pct_taxa_zero=_to_decimal_opt(raw.get("z_pct"), field_name="z_pct"),
        valor_medio_ha_brl=_to_decimal_opt(raw.get("vl_ha"), field_name="vl_ha"),
    )


def _hydrate_proagro(
    proagro_uf: Any,
    uf: UfBrasil,
    cultura: str | None,
) -> tuple[SicorProagroResumo, ...]:
    if not isinstance(proagro_uf, dict):
        return ()
    rows_raw = proagro_uf.get(uf)
    if not isinstance(rows_raw, list):
        return ()
    cult_filter = _normalize_text(cultura) if cultura and cultura.strip() else None
    exact_matches: list[SicorProagroResumo] = []
    partial_matches: list[SicorProagroResumo] = []
    for raw in rows_raw:
        if not isinstance(raw, dict):
            continue
        cult_raw = str(raw.get("c", "")).strip()
        if not cult_raw:
            continue
        norm_cult = _normalize_text(cult_raw)
        is_exact = cult_filter is None or norm_cult == cult_filter
        is_partial = cult_filter is not None and cult_filter in norm_cult
        if not is_exact and not is_partial:
            continue
        item = SicorProagroResumo(
            uf=uf,
            cultura=cult_raw,
            modalidade=str(raw.get("m", "proagro_tradicional")),
            n_operacoes=_to_int(raw["n"], field_name="n"),
            valor_enquadrado_brl=_to_decimal(raw["enq"], field_name="enq"),
            adicional_total_brl=_to_decimal(raw["adic"], field_name="adic"),
            cops_count=_to_int(raw["cop"], field_name="cop"),
            frequencia_cop_pct=_to_decimal_opt(raw.get("fcop"), field_name="fcop"),
            cobertura_deferida_brl=_to_decimal_opt(raw.get("cob"), field_name="cob"),
            sinistralidade_sobre_adicional_pct=_to_decimal_opt(
                raw.get("sin_adic"), field_name="sin_adic"
            ),
            taxa_sinistro_custeio_pct=_to_decimal_opt(raw.get("sin_cust"), field_name="sin_cust"),
        )
        if is_exact:
            exact_matches.append(item)
        else:
            partial_matches.append(item)
    return tuple(exact_matches if exact_matches else partial_matches)


def get_sicor_municipio(
    codigo_ibge: int | str,
    *,
    programa: str | None = None,
    finalidade: str = "custeio",
    cultura: str | None = None,
    local_dir: Path | None = None,
) -> tuple[SicorManifest, SicorContextoCredito | None]:
    """Consulta contexto empírico SICOR/PROAGRO para município IBGE com fallback para UF."""
    ibge = _normalize_ibge(codigo_ibge)
    manifest, payload = _load_sicor_map(local_dir=local_dir)
    if manifest.status != "ok" or not payload:
        return manifest, None

    muni = get_municipio(ibge)
    uf: UfBrasil = muni.uf

    ifs_dict = payload.get("ifs", {})
    if not isinstance(ifs_dict, dict):
        ifs_dict = {}

    prog_label, prog_candidates, prefer_uf = _program_candidates(programa)
    fin_key = _normalize_text(finalidade).replace(" ", "_") or "custeio"

    # Fallback automático município -> UF (exceto empresarial, que prioriza UF para evitar viés).
    instituicoes: tuple[SicorInstituicaoAtiva, ...] = ()
    nivel_geo: NivelGeograficoIfs | None = None
    escopo_ifs: EscopoIfs | None = None
    resolved_prog: str | None = None

    ifs_muni_all = payload.get("ifs_muni", {})
    ifs_uf_all = payload.get("ifs_uf", {})
    taxa_p50_muni: Decimal | None = None

    if not prefer_uf and isinstance(ifs_muni_all, dict):
        muni_entry = ifs_muni_all.get(ibge)
        m_key, m_val = _pick_key(muni_entry, prog_candidates)
        if m_key is not None and isinstance(m_val, dict):
            hydrated = _hydrate_if_rows(m_val.get("ifs"), ifs_dict, is_uf=False)
            if hydrated:
                instituicoes = hydrated
                nivel_geo = "municipio"
                escopo_ifs = "credito_publico_e_proagro"
                resolved_prog = m_key
                taxa_p50_muni = _to_decimal_opt(m_val.get("p50"), field_name="p50_muni")

    if not instituicoes and isinstance(ifs_uf_all, dict):
        uf_entry = ifs_uf_all.get(uf)
        u_key, u_val = _pick_key(uf_entry, prog_candidates)
        if u_key is not None:
            hydrated = _hydrate_if_rows(u_val, ifs_dict, is_uf=True)
            if hydrated:
                instituicoes = hydrated
                nivel_geo = "uf"
                escopo_ifs = "universo_completo_uf"
                if resolved_prog is None:
                    resolved_prog = u_key

    taxa_candidates = (resolved_prog,) if resolved_prog is not None else prog_candidates
    t_key, taxa = _hydrate_taxa(payload.get("juros_uf"), uf, taxa_candidates, fin_key)
    if resolved_prog is None and t_key is not None:
        resolved_prog = t_key

    proagro = _hydrate_proagro(payload.get("proagro_uf"), uf, cultura)

    if not instituicoes and taxa is None and not proagro:
        return manifest, None

    final_programa = (
        prog_label if programa is not None and programa.strip() else (resolved_prog or prog_label)
    )
    return manifest, SicorContextoCredito(
        codigo_ibge=ibge,
        uf=uf,
        municipio=muni.name,
        safra_credito=manifest.safra_credito,
        safras_proagro=manifest.safras_proagro,
        programa=final_programa,
        finalidade=fin_key,
        nivel_geografico_ifs=nivel_geo,
        escopo_ifs=escopo_ifs,
        instituicoes_ativas=instituicoes,
        taxa_p50_municipal_pct=taxa_p50_muni,
        taxa_praticada=taxa,
        proagro_resumo=proagro,
        fonte=manifest.fonte,
        aviso_legal=SICOR_AVISO_PADRAO,
    )


__all__ = [
    "MAX_SICOR_GZ_BYTES",
    "MAX_SICOR_UNCOMPRESSED_BYTES",
    "SICOR_AVISO_PADRAO",
    "SICOR_DATA_FILENAME",
    "SICOR_MANIFEST_FILENAME",
    "EscopoIfs",
    "NivelGeograficoIfs",
    "SicorContextoCredito",
    "SicorInstituicaoAtiva",
    "SicorManifest",
    "SicorProagroResumo",
    "SicorTaxaPraticada",
    "clear_sicor_cache",
    "get_sicor_manifest",
    "get_sicor_municipio",
]
