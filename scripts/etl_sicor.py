"""ETL Zero-PII do SICOR/PROAGRO (Banco Central do Brasil — Dados Abertos).

Invariante de privacidade e rigor estatístico:
Os microdados públicos do SICOR/PROAGRO contêm chaves de operação (``REF_BACEN``,
``NU_ORDEM``), agência (``AGENCIA_IF``) e CNPJs de 14 dígitos (``CNPJ_IF``). Este ETL
aplica whitelist estrita de colunas, executa joins efêmeros exclusivamente em memória
(descartados com ``.clear()`` imediatamente após a agregação) e nunca persiste
identificadores de operação, agência ou CNPJ.

Toda a aritmética usa ``Decimal`` exato com ``ROUND_HALF_UP`` (zero ``float``), 100%
``stdlib`` em streaming sobre arquivos ``.gz`` ou ``.csv`` abertos com ``O_NOFOLLOW``.

Salvaguardas estatísticas obrigatórias:
1. Recorte estrito por ano-safra (``DT_EMISSAO`` em ``YYYY-07-01``..``(YYYY+1)-06-30``).
2. Exclusão de renegociações (``SICOR_LISTA_RENEGOCIACAO`` / flags de renegociação)
   das distribuições de juros de contratação nova.
3. Separação pré-fixado vs. pós-fixado (``CD_TIPO_ENCARG_FINANC``): quartis
   ``P25``/``P50``/``P75`` (por operação) e média ponderada apenas em operações
   pré-fixadas com taxa positiva; exposição de ``pos_pct`` e ``z_pct``.
4. Fórmula oficial BCB de área financiada:
   ``VL_AREA_INFORMADA * VL_PARC_CREDITO / (VL_PARC_CREDITO + VL_REC_PROPRIO)``
   (ou ``VL_AREA_FINANC`` quando presente e > 0), usada apenas em custeio agrícola.
5. Supressão estrita ``k = 10`` (``MIN_N_BUCKET = 10``) em todos os buckets; omissão
   de ``p25``/``p75`` quando ``n < 20`` (``MIN_N_QUARTIS = 20``); nunca emite ``min``/``max``.
6. Janela fechada multi-safra para PROAGRO separando ``proagro_mais`` (PRONAF) vs.
   ``proagro_tradicional`` e COP solicitada vs. cobertura julgada/deferida.
7. Guarda dinâmica de compactação visando ``<= 250 KB`` gzip (teto rígido 500 KB).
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
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any, BinaryIO, Literal
from zoneinfo import ZoneInfo

from campo_br.catalog._fs import (
    assert_safe_https_gov_url,
    http_get_bytes_with_backoff,
)
from campo_br.catalog._fs import (
    read_bytes_nofollow as _fs_read_bytes_nofollow,
)
from campo_br.catalog._fs import (
    write_bytes_nofollow as _write_bytes_nofollow,
)
from campo_br.catalog.municipios import list_all_municipios

ROOT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_PKG_DATA_DIR = ROOT_DIR / "src" / "campo_br" / "data"

SICOR_SCHEMA_VERSION = "campo-br-sicor-v1"
SICOR_FILENAME = "sicor-resumo.json.gz"
SICOR_MANIFEST_FILENAME = "sicor-manifest.json"
SICOR_FONTE = "Banco Central do Brasil — SICOR/PROAGRO (Dados Abertos)"
SICOR_LICENSE = "Dados Abertos BCB (Lei 12.527/2011)"
SICOR_SOURCE_URL = (
    "https://www.bcb.gov.br/estabilidadefinanceira/creditorural?modalAberto=sobre_sicor"
)
SICOR_BASE_DATA_URL = "https://www.bcb.gov.br/htms/sicor/DadosBrutos/"

DEFAULT_SAFRA_CREDITO = "2025/2026"
DEFAULT_SAFRAS_PROAGRO: tuple[str, ...] = ("2022/2023", "2023/2024", "2024/2025")

MIN_N_BUCKET = 10
MIN_N_QUARTIS = 20

TARGET_GZIP_BYTES = 250 * 1024
MAX_WHEEL_DATA_BYTES = 500 * 1024
MAX_DOWNLOAD_BYTES = 512 * 1024 * 1024
MAX_UNCOMPRESSED_CSV_BYTES = 2 * 1024 * 1024 * 1024

BRT_TZ = ZoneInfo("America/Sao_Paulo")
USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

_ZERO = Decimal("0")
_CEM = Decimal("100")
_CENTAVOS = Decimal("0.01")
_GZIP_MAGIC = b"\x1f\x8b"

IBGE_UF_BY_CODE: dict[str, str] = {
    "11": "RO",
    "12": "AC",
    "13": "AM",
    "14": "RR",
    "15": "PA",
    "16": "AP",
    "17": "TO",
    "21": "MA",
    "22": "PI",
    "23": "CE",
    "24": "RN",
    "25": "PB",
    "26": "PE",
    "27": "AL",
    "28": "SE",
    "29": "BA",
    "31": "MG",
    "32": "ES",
    "33": "RJ",
    "35": "SP",
    "41": "PR",
    "42": "SC",
    "43": "RS",
    "50": "MS",
    "51": "MT",
    "52": "GO",
    "53": "DF",
}
VALID_UFS: frozenset[str] = frozenset(IBGE_UF_BY_CODE.values())

# Documentação explícita de colunas sensíveis / identificadoras nunca persistidas.
_FORBIDDEN_PII_COLUMNS: frozenset[str] = frozenset(
    {
        "ref_bacen",
        "nu_ordem",
        "agencia_if",
        "cd_agencia",
        "nr_agencia",
        "cnpj_if",
        "cd_cnpj_if",
        "nr_cnpj_if",
        "cnpj_basico",
        "cnpj_inst_financ",
        "cpf_cnpj",
        "nr_cpf_cnpj",
        "nu_cpf_cnpj",
        "cd_cpf_cnpj_beneficiario",
        "nm_beneficiario",
        "nm_tomador",
        "nm_produtor",
        "nm_razao_social_tomador",
        "nirf",
        "ccir",
        "car",
        "cod_imovel",
        "cd_imovel",
        "latitude",
        "longitude",
        "wkt_poligono",
        "coordenadas",
    }
)

# Whitelists estritas por tabela (Seções 1, 2 e 3 do SICOR/BCB).
_IF_ALIASES: dict[str, str] = {
    "cnpj_if": "cnpj_if",
    "cd_cnpj_if": "cnpj_if",
    "nr_cnpj_if": "cnpj_if",
    "cnpj_basico": "cnpj_if",
    "cnpj": "cnpj_if",
    "cnpj_inst_financ": "cnpj_if",
    "cod_if": "cnpj_if",
    "cd_inst_financ": "cnpj_if",
    "nome_if": "nome_if",
    "nm_if": "nome_if",
    "nome_instituicao": "nome_if",
    "nm_instituicao": "nome_if",
    "nome": "nome_if",
    "razao_social": "nome_if",
    "segmento_if": "segmento_if",
    "sg_segmento": "segmento_if",
    "segmento": "segmento_if",
    "tp_segmento": "segmento_if",
    "tipo_if": "segmento_if",
    "tp_if": "segmento_if",
    "categoria_if": "segmento_if",
}

_PROGRAMA_ALIASES: dict[str, str] = {
    "cd_programa": "codigo",
    "codigo": "codigo",
    "cod_programa": "codigo",
    "nome_programa": "descricao",
    "nm_programa": "descricao",
    "descricao": "descricao",
    "ds_programa": "descricao",
    "programa": "descricao",
}

_EMPREENDIMENTO_ALIASES: dict[str, str] = {
    "cd_empreendimento": "codigo",
    "codigo": "codigo",
    "cod_empreendimento": "codigo",
    "finalidade": "finalidade",
    "ds_finalidade": "finalidade",
    "nm_finalidade": "finalidade",
    "cd_finalidade": "finalidade",
    "atividade": "atividade",
    "ds_atividade": "atividade",
    "nm_atividade": "atividade",
    "cd_atividade": "atividade",
    "produto": "produto",
    "nm_produto": "produto",
    "ds_produto": "produto",
    "cultura": "produto",
    "nm_cultura": "produto",
}

_TIPO_ENCARGO_ALIASES: dict[str, str] = {
    "cd_tipo_encarg_financ": "codigo",
    "cd_tipo_encargo": "codigo",
    "codigo": "codigo",
    "cod_tipo_encargo": "codigo",
    "descricao": "descricao",
    "ds_tipo_encargo": "descricao",
    "nm_tipo_encargo": "descricao",
    "tipo_encargo": "descricao",
    "nome": "descricao",
}

_TIPO_SEGURO_ALIASES: dict[str, str] = {
    "cd_tipo_seguro": "codigo",
    "codigo": "codigo",
    "cod_tipo_seguro": "codigo",
    "descricao": "descricao",
    "ds_tipo_seguro": "descricao",
    "nm_tipo_seguro": "descricao",
    "tipo_seguro": "descricao",
    "nome": "descricao",
}

_COMPLEMENTO_ALIASES: dict[str, str] = {
    "ref_bacen": "ref_bacen",
    "nu_ordem": "nu_ordem",
    "cd_ibge": "codigo_ibge",
    "cod_ibge": "codigo_ibge",
    "codigo_ibge": "codigo_ibge",
    "cd_municipio": "codigo_ibge",
    "cd_geocmu": "codigo_ibge",
}

_RENEG_ALIASES: dict[str, str] = {
    "ref_bacen": "ref_bacen",
}

_COP_ALIASES: dict[str, str] = {
    "ref_bacen": "ref_bacen",
    "nu_ordem": "nu_ordem",
}

_PARCELAS_PROAGRO_ALIASES: dict[str, str] = {
    "ref_bacen": "ref_bacen",
    "nu_ordem": "nu_ordem",
    "vl_enquadrado": "vl_enquadrado",
    "vl_enquadr_proagro": "vl_enquadrado",
    "vl_base_calculo": "vl_enquadrado",
    "vl_parc_credito": "vl_enquadrado",
    "vl_credito": "vl_enquadrado",
    "vl_adicional": "vl_adicional",
    "vl_adicional_proagro": "vl_adicional",
    "vl_premio_proagro": "vl_adicional",
    "vl_adic_proagro": "vl_adicional",
}

_SUMULA_ALIASES: dict[str, str] = {
    "ref_bacen": "ref_bacen",
    "nu_ordem": "nu_ordem",
    "vl_cobertura_deferida": "vl_cob_total",
    "vl_cob_deferida": "vl_cob_total",
    "vl_deferido": "vl_cob_total",
    "vl_cobertura_aprovada": "vl_cob_total",
    "vl_indenizacao": "vl_cob_total",
    "vl_cobertura": "vl_cob_total",
    "vl_pago": "vl_cob_total",
    "vl_cob_cred_deferido": "vl_cob_cred",
    "vl_cob_rec_prop_deferido": "vl_cob_rec_prop",
    "cd_decisao": "decisao",
    "ds_decisao": "decisao",
    "decisao": "decisao",
    "situacao": "decisao",
    "status": "decisao",
    "st_julgamento": "decisao",
    "resultado": "decisao",
}

_OPERACAO_ALIASES: dict[str, str] = {
    "ref_bacen": "ref_bacen",
    "nu_ordem": "nu_ordem",
    "dt_emissao": "dt_emissao",
    "data_emissao": "dt_emissao",
    "cd_estado": "uf",
    "sg_uf": "uf",
    "uf": "uf",
    "cd_ibge": "codigo_ibge",
    "cod_ibge": "codigo_ibge",
    "codigo_ibge": "codigo_ibge",
    "cd_municipio": "codigo_ibge",
    "cd_geocmu": "codigo_ibge",
    "cnpj_if": "cnpj_if",
    "cd_cnpj_if": "cnpj_if",
    "nr_cnpj_if": "cnpj_if",
    "cnpj_basico": "cnpj_if",
    "cnpj_inst_financ": "cnpj_if",
    "cod_if": "cnpj_if",
    "cd_inst_financ": "cnpj_if",
    "cd_programa": "cd_programa",
    "programa": "cd_programa",
    "cd_empreendimento": "cd_empreendimento",
    "empreendimento": "cd_empreendimento",
    "cd_finalidade": "finalidade",
    "finalidade": "finalidade",
    "cd_atividade": "atividade",
    "atividade": "atividade",
    "cd_produto": "produto",
    "produto": "produto",
    "nm_produto": "produto",
    "cultura": "produto",
    "vl_parc_credito": "vl_parc_credito",
    "vl_contratado": "vl_parc_credito",
    "vl_credito": "vl_parc_credito",
    "vl_rec_proprio": "vl_rec_proprio",
    "vl_recursos_proprios": "vl_rec_proprio",
    "vl_juros": "vl_juros",
    "vl_taxa_juros": "vl_juros",
    "tx_juros": "vl_juros",
    "taxa_juros": "vl_juros",
    "cd_tipo_encarg_financ": "cd_tipo_encargo",
    "cd_tipo_encargo": "cd_tipo_encargo",
    "tp_encargo": "tp_encargo_inline",
    "tipo_encargo": "tp_encargo_inline",
    "vl_area_informada": "vl_area_informada",
    "area_informada": "vl_area_informada",
    "vl_area_financ": "vl_area_financ",
    "vl_area_financiada": "vl_area_financ",
    "area_financ": "vl_area_financ",
    "cd_tipo_seguro": "cd_tipo_seguro",
    "tipo_seguro": "cd_tipo_seguro",
    "cd_modalidade_seguro": "modalidade_proagro",
    "modalidade_proagro": "modalidade_proagro",
    "vl_adicional_proagro": "vl_adicional_proagro",
    "vl_adicional": "vl_adicional_proagro",
    "in_renegociacao": "reneg_flag",
    "fl_renegociacao": "reneg_flag",
    "st_renegociacao": "reneg_flag",
    "is_renegociacao": "reneg_flag",
    "ind_renegociacao": "reneg_flag",
    "renegociacao": "reneg_flag",
}

_COOP_SYSTEMS: tuple[tuple[str, str], ...] = (
    ("sicoob", "Sicoob (Sistema Cooperativo)"),
    ("bancoob", "Sicoob (Sistema Cooperativo)"),
    ("sicredi", "Sicredi (Sistema Cooperativo)"),
    ("cresol", "Cresol (Sistema Cooperativo)"),
    ("unicred", "Unicred (Sistema Cooperativo)"),
    ("ailos", "Ailos (Sistema Cooperativo)"),
    ("sisprime", "Sisprime (Sistema Cooperativo)"),
    ("confesol", "Confesol (Sistema Cooperativo)"),
)

_SAFRA_RE = re.compile(r"^(\d{4})/(\d{4})$")
_CNPJ_FMT_RE = re.compile(r"\b\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\b")
_CPF_FMT_RE = re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")
_DIGITS_11_14_RE = re.compile(r"(?<!\d)\d{11,14}(?!\d)")
_DEFERIDO_POS_RE = re.compile(r"\b(?:deferid[oa]s?|procedentes?|aprovad[oa]s?)\b")
_DEFERIDO_EXCL_RE = re.compile(
    r"(?:indeferid|nao[\s_-]+deferid|nao[\s_-]+aprovad|nao[\s_-]+procedent|"
    r"sem[\s_-]+deferimento|improced|sem[\s_-]+cobertura|em[\s_-]+analise|"
    r"pendente|anulad|desclassificad|extint|cancelad|negad|rejeitad|arquivad|desist)"
)


def _is_deferred_decision(raw_decisao: str) -> bool:
    """Aceita apenas decisões positivamente deferidas/procedentes/aprovadas."""
    norm = _normalize_text(raw_decisao)
    if not norm:
        return False
    if _DEFERIDO_EXCL_RE.search(norm):
        return False
    return _DEFERIDO_POS_RE.search(norm) is not None


RateKind = Literal["pre", "pos", "desconhecido"]
ProagroMod = Literal["proagro_mais", "proagro_tradicional"]


@dataclass(frozen=True)
class _IfInfo:
    nome: str
    segmento: str


@dataclass(frozen=True)
class _EmpreendimentoInfo:
    finalidade: str
    atividade: str
    produto: str


@dataclass
class _JurosBucket:
    n: int = 0
    vol: Decimal = _ZERO
    n_pos: int = 0
    n_taxa_zero: int = 0
    pre_valid_rates: list[Decimal] = field(default_factory=list)
    pre_valid_vol: Decimal = _ZERO
    pre_valid_weighted_sum: Decimal = _ZERO
    area_ops: int = 0
    area_vol: Decimal = _ZERO
    area_sum: Decimal = _ZERO


@dataclass
class _IfStats:
    n: int = 0
    vol: Decimal = _ZERO
    pre_valid_rates: list[Decimal] = field(default_factory=list)


@dataclass
class _GroupIfBucket:
    n: int = 0
    vol: Decimal = _ZERO
    pre_valid_rates: list[Decimal] = field(default_factory=list)
    by_if: dict[str, _IfStats] = field(default_factory=dict)


@dataclass
class _ProagroBucket:
    n: int = 0
    enq: Decimal = _ZERO
    adic: Decimal = _ZERO
    cop: int = 0
    cob: Decimal = _ZERO


@dataclass
class _DomainTables:
    ifs: dict[str, _IfInfo] = field(default_factory=dict)
    programas: dict[str, str] = field(default_factory=dict)
    empreendimentos: dict[str, _EmpreendimentoInfo] = field(default_factory=dict)
    tipos_encargo: dict[str, RateKind] = field(default_factory=dict)
    tipos_seguro: dict[str, str] = field(default_factory=dict)

    def clear(self) -> None:
        self.ifs.clear()
        self.programas.clear()
        self.empreendimentos.clear()
        self.tipos_encargo.clear()
        self.tipos_seguro.clear()


@dataclass
class _AggregationState:
    juros: dict[tuple[str, str, str], _JurosBucket] = field(default_factory=dict)
    ifs_uf: dict[tuple[str, str], _GroupIfBucket] = field(default_factory=dict)
    ifs_muni: dict[tuple[str, str], _GroupIfBucket] = field(default_factory=dict)
    proagro: dict[tuple[str, str, ProagroMod], _ProagroBucket] = field(default_factory=dict)
    if_info_by_key: dict[str, _IfInfo] = field(default_factory=dict)
    reneg_excluded: int = 0
    ops_credito: int = 0
    ops_proagro: int = 0
    skipped_rows: int = 0


def _normalize_text(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", ascii_only).strip().lower()


def _normalize_header(raw: str) -> str:
    return raw.strip().lstrip("\ufeff").lstrip("#").strip().lower()


def _normalize_code(raw: str | None) -> str:
    if not raw:
        return ""
    cleaned = raw.strip()
    if not cleaned:
        return ""
    if cleaned.isdigit():
        return cleaned.lstrip("0") or "0"
    return _normalize_text(cleaned)


def _normalize_if_key(raw: str | None) -> str:
    if not raw:
        return ""
    digits = re.sub(r"\D", "", raw)
    if len(digits) >= 8:
        return digits[:8]
    return _normalize_code(raw)


def _sanitize_if_name(raw_name: str) -> str:
    cleaned = _CNPJ_FMT_RE.sub("", raw_name)
    cleaned = _CPF_FMT_RE.sub("", cleaned)
    cleaned = _DIGITS_11_14_RE.sub("", cleaned)
    cleaned = re.sub(r"\s*[-\u2013—|/]+\s*$", "", cleaned)
    cleaned = re.sub(r"^\s*[-\u2013—|/]+\s*", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


_COOP_NAMES: frozenset[str] = frozenset(name for _, name in _COOP_SYSTEMS)


def _canonical_if_bucket_key(raw_if_key: str, info: _IfInfo) -> str:
    """Agrupa cooperativas do mesmo sistema sob chave canônica única."""
    if info.nome in _COOP_NAMES:
        return f"coop:{_normalize_text(info.nome)}"
    return raw_if_key


def _classify_if_info(raw_name: str, raw_segment: str) -> _IfInfo:
    clean_name = _sanitize_if_name(raw_name)
    norm_name = _normalize_text(clean_name)
    norm_seg = _normalize_text(raw_segment)

    for marker, system_name in _COOP_SYSTEMS:
        if marker in norm_name:
            return _IfInfo(nome=system_name, segmento="cooperativa")

    if not clean_name:
        clean_name = "Instituição Financeira"

    if any(k in norm_seg for k in ("cooperativ", "coop")):
        segmento = "cooperativa"
    elif "desenvolvimento" in norm_seg:
        segmento = "banco_desenvolvimento"
    elif any(k in norm_seg for k in ("public", "federal", "estatal")):
        segmento = "banco_publico"
    elif any(k in norm_seg for k in ("privad", "comercial", "multiplo")):
        segmento = "banco_privado"
    elif any(
        k in norm_name
        for k in (
            "banco do brasil",
            "caixa economica",
            "banco do nordeste",
            "banco da amazonia",
            "bndes",
        )
    ):
        segmento = "banco_publico"
    elif any(k in norm_name for k in ("cooperativ", "coop ")):
        segmento = "cooperativa"
    elif any(k in norm_name for k in ("desenvolvimento", "brde", "bdmg", "bandes")):
        segmento = "banco_desenvolvimento"
    elif "banco" in norm_name:
        segmento = "banco_privado"
    else:
        segmento = "outros"

    return _IfInfo(nome=clean_name, segmento=segmento)


def _classify_programa(raw: str) -> str:
    norm = _normalize_text(raw)
    if "pronaf" in norm:
        return "pronaf"
    if "pronamp" in norm:
        return "pronamp"
    return "demais"


def _resolve_programa(raw_code: str, programas: dict[str, str]) -> str:
    norm_raw = _normalize_text(raw_code)
    if "pronaf" in norm_raw:
        return "pronaf"
    if "pronamp" in norm_raw:
        return "pronamp"
    code = _normalize_code(raw_code)
    if code in programas:
        return programas[code]
    if code == "1":
        return "pronaf"
    if code == "50":
        return "pronamp"
    return "demais"


def _classify_finalidade(raw: str) -> str:
    norm = _normalize_text(raw)
    if "custeio" in norm or norm == "1":
        return "custeio"
    if "investimento" in norm or norm == "2":
        return "investimento"
    if "comercializa" in norm or norm == "3":
        return "comercializacao"
    if "industrializa" in norm or norm == "4":
        return "industrializacao"
    return "outras"


def _classify_atividade(raw: str) -> str:
    norm = _normalize_text(raw)
    if "pecuar" in norm or norm == "2":
        return "pecuaria"
    if "agric" in norm or norm == "1":
        return "agricola"
    return "outra"


def _normalize_cultura(raw: str) -> str:
    norm = _normalize_text(raw)
    if not norm:
        return "outras"
    slug = re.sub(r"[^a-z0-9]+", "_", norm).strip("_")
    return slug or "outras"


def _classify_rate_kind(raw_desc: str) -> RateKind:
    norm = _normalize_text(raw_desc)
    if not norm:
        return "desconhecido"
    if any(
        k in norm
        for k in (
            "pos-fix",
            "pos fix",
            "posfix",
            "selic",
            "cdi",
            "ipca",
            "tlp",
            "tjlp",
            "tj462",
            "tfc",
            "tlr",
            "poupanca",
            "igpm",
            "inpc",
            "variavel",
            "flutuante",
            "cambial",
            "dolar",
            "ptax",
            "euro",
            "misto",
            "hibrid",
            "indexad",
            "cesta",
        )
    ) or re.search(r"\btr\b|\bpos\b", norm):
        return "pos"
    if any(
        k in norm
        for k in (
            "pre-fix",
            "pre fix",
            "prefix",
            "taxa fixa",
            "juros fix",
            "fixa",
            "sem encarg",
            "encargos zero",
            "taxa zero",
            "0%",
        )
    ) or re.search(r"\bpre\b", norm):
        return "pre"
    return "desconhecido"


def _resolve_rate_kind(
    raw_code: str,
    raw_inline: str,
    tipos_encargo: dict[str, RateKind],
) -> RateKind:
    if raw_inline:
        inline_kind = _classify_rate_kind(raw_inline)
        if inline_kind != "desconhecido":
            return inline_kind
    code = _normalize_code(raw_code)
    if code and code in tipos_encargo:
        return tipos_encargo[code]
    if raw_code:
        desc_kind = _classify_rate_kind(raw_code)
        if desc_kind != "desconhecido":
            return desc_kind
    if code == "1":
        return "pre"
    return "desconhecido"


def _classify_tipo_seguro(raw_desc: str) -> str:
    norm = _normalize_text(raw_desc)
    if "proagro mais" in norm or "proagro_mais" in norm or "proagro/pronaf" in norm:
        return "proagro_mais"
    if "proagro" in norm:
        return "proagro_tradicional"
    return ""


def _parse_decimal_opt(raw: str | None) -> Decimal | None:
    if raw is None:
        return None
    cleaned = raw.replace("\u00a0", " ").replace("%", "").strip()
    if not cleaned or cleaned.upper() in {"-", "N/A", "NULL", "NONE", "NAN"}:
        return None
    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        cleaned = cleaned.replace(",", ".")
    try:
        dec = Decimal(cleaned)
    except InvalidOperation:
        return None
    if not dec.is_finite():
        return None
    return dec


def _parse_decimal_nonneg(raw: str | None) -> Decimal:
    val = _parse_decimal_opt(raw)
    if val is None or val < _ZERO:
        return _ZERO
    return val


def _parse_date(raw: str | None) -> date | None:
    if not raw:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    date_part = cleaned.split("T", 1)[0].split(" ", 1)[0]
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_part):
        try:
            return date.fromisoformat(date_part)
        except ValueError:
            return None
    if re.fullmatch(r"\d{2}/\d{2}/\d{4}", date_part):
        dd, mm, yyyy = date_part.split("/")
        try:
            return date(int(yyyy), int(mm), int(dd))
        except ValueError:
            return None
    if re.fullmatch(r"\d{8}", date_part):
        try:
            return date(int(date_part[0:4]), int(date_part[4:6]), int(date_part[6:8]))
        except ValueError:
            return None
    return None


def _is_truthy_flag(raw: str | None) -> bool:
    if not raw:
        return False
    return _normalize_text(raw) in {
        "1",
        "s",
        "sim",
        "t",
        "true",
        "y",
        "yes",
        "renegociacao",
        "renegociada",
    }


def parse_safra_window(safra: str) -> tuple[date, date]:
    """Converte ``YYYY/YYYY+1`` na janela fechada ``YYYY-07-01``..``(YYYY+1)-06-30``."""
    cleaned = safra.strip()
    match = _SAFRA_RE.match(cleaned)
    if match is None:
        raise ValueError("Formato de safra inválido (esperado YYYY/YYYY+1).")
    start_year = int(match.group(1))
    end_year = int(match.group(2))
    if end_year != start_year + 1:
        raise ValueError("Ano-safra deve ser consecutivo (esperado YYYY/YYYY+1).")
    return date(start_year, 7, 1), date(end_year, 6, 30)


def _q2(value: Decimal) -> Decimal:
    return value.quantize(_CENTAVOS, rounding=ROUND_HALF_UP)


def _fmt2(value: Decimal) -> str:
    return format(_q2(value), "f")


def _quantile_decimal(sorted_vals: list[Decimal], num: int, den: int) -> Decimal:
    """Percentil linear exato (método R-7) usando exclusivamente ``Decimal``."""
    n = len(sorted_vals)
    if n == 0:
        raise ValueError("Lista vazia para cálculo de quantil.")
    if n == 1:
        return sorted_vals[0]
    pos = (Decimal(num) * Decimal(n - 1)) / Decimal(den)
    lo = int(pos)
    hi = min(lo + 1, n - 1)
    frac = pos - Decimal(lo)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * frac


def compute_financed_area_ha(
    *,
    area_informada: Decimal | None,
    vl_parc_credito: Decimal,
    vl_rec_proprio: Decimal,
    area_financ: Decimal | None = None,
) -> Decimal | None:
    """Fórmula oficial BCB de área financiada para custeio agrícola.

    Usa ``VL_AREA_FINANC`` quando presente e > 0; caso contrário calcula
    ``VL_AREA_INFORMADA * VL_PARC_CREDITO / (VL_PARC_CREDITO + VL_REC_PROPRIO)``.
    """
    if area_financ is not None and area_financ > _ZERO:
        return area_financ
    if area_informada is None or area_informada <= _ZERO or vl_parc_credito <= _ZERO:
        return None
    denom = vl_parc_credito + max(vl_rec_proprio, _ZERO)
    if denom <= _ZERO:
        return None
    return (area_informada * vl_parc_credito) / denom


def _read_bytes_nofollow(path: Path, max_bytes: int = MAX_DOWNLOAD_BYTES) -> bytes:
    return _fs_read_bytes_nofollow(path, max_bytes)


class _BoundedPrefixBinaryReader(io.RawIOBase):
    """Stream binário com prefixo em memória e teto rígido contra gzip-bomb."""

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
            raise ValueError(f"Conteúdo excede limite seguro ({self._max_bytes} bytes).")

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
        if remaining is None or remaining < 0:
            raw = self._stream.read(left)
        else:
            raw = self._stream.read(min(remaining, left))
        if raw:
            self._read_total += len(raw)
            if self._read_total > self._max_bytes:
                raise ValueError(
                    f"Fluxo descompactado excede limite seguro ({self._max_bytes} bytes)."
                )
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


def _open_csv_stream_with_delimiter(path: Path) -> tuple[io.TextIOWrapper, str]:
    """Abre ``.csv`` ou ``.gz`` em streaming com ``O_NOFOLLOW`` e detecta delimitador."""
    if path.is_symlink():
        raise ValueError(f"Symlink recusado por segurança: '{path}'.")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(path), flags)
    except OSError as exc:
        raise ValueError(f"Falha ao abrir arquivo com O_NOFOLLOW '{path}': {exc}") from exc

    fd_owned = False
    gz_fh: gzip.GzipFile | None = None
    raw_fh: BinaryIO | None = None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise ValueError(f"Destino não é arquivo regular: '{path}'.")
        if st.st_size > MAX_DOWNLOAD_BYTES:
            raise ValueError(
                f"Arquivo excede limite seguro ({MAX_DOWNLOAD_BYTES} bytes): '{path}'."
            )
        raw_fh = os.fdopen(fd, "rb")
        fd_owned = True
        magic = raw_fh.read(2)
        raw_fh.seek(0)

        active_stream: BinaryIO
        if magic == _GZIP_MAGIC or path.suffix.lower() == ".gz":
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
        return wrapper, delimiter
    except Exception:
        try:
            if gz_fh is not None:
                gz_fh.close()
        finally:
            if raw_fh is not None:
                raw_fh.close()
            elif not fd_owned:
                os.close(fd)
        raise


def _open_csv_nofollow(path: Path) -> io.TextIOWrapper:
    """Abre ``.csv`` ou ``.gz`` em streaming com ``O_NOFOLLOW`` e detecção de encoding."""
    fh, _ = _open_csv_stream_with_delimiter(path)
    return fh


@contextmanager
def _open_csv_reader_nofollow(path: Path) -> Iterator[csv.DictReader[str]]:
    fh, delimiter = _open_csv_stream_with_delimiter(path)
    with fh:
        yield csv.DictReader(fh, delimiter=delimiter)


def _map_headers(
    fieldnames: list[str] | tuple[str, ...] | Any,
    aliases: dict[str, str],
    *,
    allow_join_keys: frozenset[str] = frozenset(),
) -> dict[str, str]:
    header_map: dict[str, str] = {}
    if not fieldnames:
        return header_map
    used_canon: set[str] = set()
    for raw_col in fieldnames:
        norm = _normalize_header(str(raw_col))
        if norm in _FORBIDDEN_PII_COLUMNS and norm not in allow_join_keys:
            continue
        canon = aliases.get(norm)
        if canon is not None and canon not in used_canon:
            header_map[str(raw_col)] = canon
            used_canon.add(canon)
    return header_map


def _build_muni_lookups() -> tuple[dict[str, str], dict[str, str]]:
    """Retorna ``(ibge_to_uf, name_not_used)`` — apenas código IBGE 7 dígitos -> UF."""
    by_code: dict[str, str] = {}
    for muni in list_all_municipios():
        by_code[str(muni.code_muni)] = muni.uf
    return by_code, {}


def _load_domain_ifs(path: Path) -> dict[str, _IfInfo]:
    ifs: dict[str, _IfInfo] = {}
    with _open_csv_reader_nofollow(path) as reader:
        header_map = _map_headers(
            reader.fieldnames,
            _IF_ALIASES,
            allow_join_keys=frozenset(
                {"cnpj_if", "cd_cnpj_if", "nr_cnpj_if", "cnpj_basico", "cnpj_inst_financ"}
            ),
        )
        for row in reader:
            clean = {canon: (row.get(orig) or "").strip() for orig, canon in header_map.items()}
            key = _normalize_if_key(clean.get("cnpj_if"))
            if not key:
                continue
            info = _classify_if_info(clean.get("nome_if", ""), clean.get("segmento_if", ""))
            ifs[key] = info
    return ifs


def _load_domain_programas(path: Path) -> dict[str, str]:
    programas: dict[str, str] = {}
    with _open_csv_reader_nofollow(path) as reader:
        header_map = _map_headers(reader.fieldnames, _PROGRAMA_ALIASES)
        for row in reader:
            clean = {canon: (row.get(orig) or "").strip() for orig, canon in header_map.items()}
            code = _normalize_code(clean.get("codigo"))
            if not code:
                continue
            programas[code] = _classify_programa(clean.get("descricao", ""))
    return programas


def _load_domain_empreendimentos(path: Path) -> dict[str, _EmpreendimentoInfo]:
    out: dict[str, _EmpreendimentoInfo] = {}
    with _open_csv_reader_nofollow(path) as reader:
        header_map = _map_headers(reader.fieldnames, _EMPREENDIMENTO_ALIASES)
        for row in reader:
            clean = {canon: (row.get(orig) or "").strip() for orig, canon in header_map.items()}
            code = _normalize_code(clean.get("codigo"))
            if not code:
                continue
            out[code] = _EmpreendimentoInfo(
                finalidade=_classify_finalidade(clean.get("finalidade", "")),
                atividade=_classify_atividade(clean.get("atividade", "")),
                produto=_normalize_cultura(clean.get("produto", "")),
            )
    return out


def _load_domain_tipos_encargo(path: Path) -> dict[str, RateKind]:
    out: dict[str, RateKind] = {}
    with _open_csv_reader_nofollow(path) as reader:
        header_map = _map_headers(reader.fieldnames, _TIPO_ENCARGO_ALIASES)
        for row in reader:
            clean = {canon: (row.get(orig) or "").strip() for orig, canon in header_map.items()}
            code = _normalize_code(clean.get("codigo"))
            if not code:
                continue
            out[code] = _classify_rate_kind(clean.get("descricao", ""))
    return out


def _load_domain_tipos_seguro(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    with _open_csv_reader_nofollow(path) as reader:
        header_map = _map_headers(reader.fieldnames, _TIPO_SEGURO_ALIASES)
        for row in reader:
            clean = {canon: (row.get(orig) or "").strip() for orig, canon in header_map.items()}
            code = _normalize_code(clean.get("codigo"))
            if not code:
                continue
            seg = _classify_tipo_seguro(clean.get("descricao", ""))
            if seg:
                out[code] = seg
    return out


def _load_complemento_map(path: Path, valid_ibge: dict[str, str]) -> dict[tuple[str, str], str]:
    out: dict[tuple[str, str], str] = {}
    with _open_csv_reader_nofollow(path) as reader:
        header_map = _map_headers(
            reader.fieldnames,
            _COMPLEMENTO_ALIASES,
            allow_join_keys=frozenset({"ref_bacen", "nu_ordem"}),
        )
        for row in reader:
            clean = {canon: (row.get(orig) or "").strip() for orig, canon in header_map.items()}
            ref = _normalize_code(clean.get("ref_bacen"))
            ordem = _normalize_code(clean.get("nu_ordem")) or "0"
            ibge = re.sub(r"\D", "", clean.get("codigo_ibge", ""))
            if ref and len(ibge) == 7 and ibge in valid_ibge:
                out[(ref, ordem)] = ibge
    return out


def _load_reneg_set(path: Path) -> set[str]:
    out: set[str] = set()
    with _open_csv_reader_nofollow(path) as reader:
        header_map = _map_headers(
            reader.fieldnames,
            _RENEG_ALIASES,
            allow_join_keys=frozenset({"ref_bacen"}),
        )
        for row in reader:
            clean = {canon: (row.get(orig) or "").strip() for orig, canon in header_map.items()}
            ref = _normalize_code(clean.get("ref_bacen"))
            if ref:
                out.add(ref)
    return out


def _load_cop_set(path: Path) -> set[tuple[str, str]]:
    out: set[tuple[str, str]] = set()
    with _open_csv_reader_nofollow(path) as reader:
        header_map = _map_headers(
            reader.fieldnames,
            _COP_ALIASES,
            allow_join_keys=frozenset({"ref_bacen", "nu_ordem"}),
        )
        for row in reader:
            clean = {canon: (row.get(orig) or "").strip() for orig, canon in header_map.items()}
            ref = _normalize_code(clean.get("ref_bacen"))
            ordem = _normalize_code(clean.get("nu_ordem")) or "0"
            if ref:
                out.add((ref, ordem))
    return out


def _load_parcelas_proagro_map(path: Path) -> dict[tuple[str, str], tuple[Decimal, Decimal]]:
    out: dict[tuple[str, str], tuple[Decimal, Decimal]] = {}
    with _open_csv_reader_nofollow(path) as reader:
        header_map = _map_headers(
            reader.fieldnames,
            _PARCELAS_PROAGRO_ALIASES,
            allow_join_keys=frozenset({"ref_bacen", "nu_ordem"}),
        )
        for row in reader:
            clean = {canon: (row.get(orig) or "").strip() for orig, canon in header_map.items()}
            ref = _normalize_code(clean.get("ref_bacen"))
            if not ref:
                continue
            ordem = _normalize_code(clean.get("nu_ordem")) or "0"
            enq = _parse_decimal_nonneg(clean.get("vl_enquadrado"))
            adic = _parse_decimal_nonneg(clean.get("vl_adicional"))
            prev_enq, prev_adic = out.get((ref, ordem), (_ZERO, _ZERO))
            out[(ref, ordem)] = (prev_enq + enq, prev_adic + adic)
    return out


def _load_sumula_map(path: Path) -> dict[tuple[str, str], Decimal]:
    out: dict[tuple[str, str], Decimal] = {}
    with _open_csv_reader_nofollow(path) as reader:
        header_map = _map_headers(
            reader.fieldnames,
            _SUMULA_ALIASES,
            allow_join_keys=frozenset({"ref_bacen", "nu_ordem"}),
        )
        has_decisao_col = "decisao" in header_map.values()
        for row in reader:
            clean = {canon: (row.get(orig) or "").strip() for orig, canon in header_map.items()}
            ref = _normalize_code(clean.get("ref_bacen"))
            if not ref:
                continue
            # Quando a coluna de decisão está presente, exige match positivo de deferimento
            # e rejeita strings vazias/desconhecidas ou termos excludentes. Quando a coluna
            # não existe no arquivo, assume-se pré-filtragem externa da tabela de súmulas.
            if has_decisao_col and not _is_deferred_decision(clean.get("decisao", "")):
                continue
            ordem = _normalize_code(clean.get("nu_ordem")) or "0"
            cob_total = _parse_decimal_opt(clean.get("vl_cob_total"))
            if cob_total is not None:
                cob = cob_total if cob_total > _ZERO else _ZERO
            else:
                cob = _parse_decimal_nonneg(clean.get("vl_cob_cred")) + _parse_decimal_nonneg(
                    clean.get("vl_cob_rec_prop")
                )
            if cob > _ZERO:
                key = (ref, ordem)
                out[key] = out.get(key, _ZERO) + cob
    return out


def _resolve_uf(raw_uf: str, ibge: str, valid_ibge: dict[str, str]) -> str:
    if ibge and ibge in valid_ibge:
        return valid_ibge[ibge]
    cleaned = raw_uf.strip().upper()
    if cleaned in VALID_UFS:
        return cleaned
    digits = re.sub(r"\D", "", cleaned)
    if digits in IBGE_UF_BY_CODE:
        return IBGE_UF_BY_CODE[digits]
    if len(digits) == 1:
        padded = digits.zfill(2)
        if padded in IBGE_UF_BY_CODE:
            return IBGE_UF_BY_CODE[padded]
    return ""


def _in_any_window(dt: date, windows: list[tuple[date, date]]) -> bool:
    return any(start <= dt <= end for start, end in windows)


def _accumulate_operacoes_reader(
    reader: csv.DictReader[str],
    *,
    state: _AggregationState,
    domains: _DomainTables,
    valid_ibge: dict[str, str],
    credito_window: tuple[date, date],
    proagro_windows: list[tuple[date, date]],
    complemento_map: dict[tuple[str, str], str],
    reneg_refs: set[str],
    parcelas_map: dict[tuple[str, str], tuple[Decimal, Decimal]],
    cop_set: set[tuple[str, str]],
    sumula_map: dict[tuple[str, str], Decimal],
    proagro_seen_ops: set[tuple[str, str]] | None = None,
    credito_seen_ops: set[tuple[str, str]] | None = None,
) -> None:
    header_map = _map_headers(
        reader.fieldnames,
        _OPERACAO_ALIASES,
        allow_join_keys=frozenset(
            {
                "ref_bacen",
                "nu_ordem",
                "cnpj_if",
                "cd_cnpj_if",
                "nr_cnpj_if",
                "cnpj_basico",
                "cnpj_inst_financ",
            }
        ),
    )
    if not header_map:
        return

    c_start, c_end = credito_window
    for row in reader:
        clean = {canon: (row.get(orig) or "").strip() for orig, canon in header_map.items()}
        dt_emissao = _parse_date(clean.get("dt_emissao"))
        if dt_emissao is None:
            state.skipped_rows += 1
            continue

        in_credito = c_start <= dt_emissao <= c_end
        in_proagro = _in_any_window(dt_emissao, proagro_windows)
        if not in_credito and not in_proagro:
            continue

        ref_bacen = _normalize_code(clean.get("ref_bacen"))
        nu_ordem = _normalize_code(clean.get("nu_ordem")) or "0"
        op_key = (ref_bacen, nu_ordem) if ref_bacen else None

        ibge = re.sub(r"\D", "", clean.get("codigo_ibge", ""))
        if len(ibge) != 7 or ibge not in valid_ibge:
            ibge = complemento_map.get(op_key, "") if op_key is not None else ""

        uf = _resolve_uf(clean.get("uf", ""), ibge, valid_ibge)
        if not uf:
            state.skipped_rows += 1
            continue

        programa = _resolve_programa(clean.get("cd_programa", ""), domains.programas)

        emp_code = _normalize_code(clean.get("cd_empreendimento"))
        emp = domains.empreendimentos.get(emp_code) if emp_code else None
        finalidade = (
            _classify_finalidade(clean["finalidade"])
            if clean.get("finalidade")
            else (emp.finalidade if emp is not None else "outras")
        )
        atividade = (
            _classify_atividade(clean["atividade"])
            if clean.get("atividade")
            else (emp.atividade if emp is not None else "outra")
        )
        cultura = (
            _normalize_cultura(clean["produto"])
            if clean.get("produto")
            else (emp.produto if emp is not None else "outras")
        )

        vl_parc = _parse_decimal_nonneg(clean.get("vl_parc_credito"))
        vl_rec_prop = _parse_decimal_nonneg(clean.get("vl_rec_proprio"))

        # --- Salvaguarda 1 & 2: Recorte safra crédito + exclusão renegociações ---
        if in_credito:
            dup_credito = False
            if op_key is not None and credito_seen_ops is not None:
                if op_key in credito_seen_ops:
                    dup_credito = True
                else:
                    credito_seen_ops.add(op_key)
            is_reneg = (
                False
                if dup_credito
                else (
                    (ref_bacen in reneg_refs if ref_bacen else False)
                    or _is_truthy_flag(clean.get("reneg_flag"))
                )
            )
            if dup_credito:
                pass
            elif is_reneg:
                state.reneg_excluded += 1
            else:
                state.ops_credito += 1
                rate_kind = _resolve_rate_kind(
                    clean.get("cd_tipo_encargo", ""),
                    clean.get("tp_encargo_inline", ""),
                    domains.tipos_encargo,
                )
                tx_juros = _parse_decimal_opt(clean.get("vl_juros"))

                j_key = (uf, programa, finalidade)
                jb = state.juros.get(j_key)
                if jb is None:
                    jb = _JurosBucket()
                    state.juros[j_key] = jb
                jb.n += 1
                jb.vol += vl_parc

                is_pre_valid = False
                if rate_kind == "pos":
                    jb.n_pos += 1
                elif rate_kind == "pre" and tx_juros is not None and tx_juros == _ZERO:
                    jb.n_taxa_zero += 1
                elif rate_kind == "pre" and tx_juros is not None and tx_juros > _ZERO:
                    is_pre_valid = True
                    jb.pre_valid_rates.append(tx_juros)
                    if vl_parc > _ZERO:
                        jb.pre_valid_vol += vl_parc
                        jb.pre_valid_weighted_sum += tx_juros * vl_parc

                # --- Salvaguarda 4: área financiada apenas em custeio agrícola ---
                if finalidade == "custeio" and atividade == "agricola" and vl_parc > _ZERO:
                    area_ha = compute_financed_area_ha(
                        area_informada=_parse_decimal_opt(clean.get("vl_area_informada")),
                        vl_parc_credito=vl_parc,
                        vl_rec_proprio=vl_rec_prop,
                        area_financ=_parse_decimal_opt(clean.get("vl_area_financ")),
                    )
                    if area_ha is not None and area_ha > _ZERO:
                        jb.area_ops += 1
                        jb.area_vol += vl_parc
                        jb.area_sum += area_ha

                # --- Acumulação por IF (UF e município) ---
                raw_if_key = _normalize_if_key(clean.get("cnpj_if"))
                if_key = ""
                if raw_if_key:
                    if_info = domains.ifs.get(
                        raw_if_key, _IfInfo(nome="Instituição Financeira", segmento="outros")
                    )
                    if_key = _canonical_if_bucket_key(raw_if_key, if_info)
                    if if_key not in state.if_info_by_key:
                        state.if_info_by_key[if_key] = if_info

                for group_dict, g_key in (
                    (state.ifs_uf, (uf, programa)),
                    (state.ifs_muni, (ibge, programa)) if ibge else (None, None),
                ):
                    if group_dict is None or g_key is None:
                        continue
                    gb = group_dict.get(g_key)
                    if gb is None:
                        gb = _GroupIfBucket()
                        group_dict[g_key] = gb
                    gb.n += 1
                    gb.vol += vl_parc
                    if is_pre_valid and tx_juros is not None:
                        gb.pre_valid_rates.append(tx_juros)
                    if if_key:
                        ist = gb.by_if.get(if_key)
                        if ist is None:
                            ist = _IfStats()
                            gb.by_if[if_key] = ist
                        ist.n += 1
                        ist.vol += vl_parc
                        if is_pre_valid and tx_juros is not None:
                            ist.pre_valid_rates.append(tx_juros)

        # --- Salvaguarda 6: janela fechada multi-safra para PROAGRO ---
        if in_proagro:
            parcela = parcelas_map.get(op_key) if op_key is not None else None
            seg_code = _normalize_code(clean.get("cd_tipo_seguro"))
            seg_kind = domains.tipos_seguro.get(seg_code, "") if seg_code else ""
            if not seg_kind and clean.get("cd_tipo_seguro"):
                seg_kind = _classify_tipo_seguro(clean["cd_tipo_seguro"])
            if not seg_kind and clean.get("modalidade_proagro"):
                seg_kind = _classify_tipo_seguro(clean["modalidade_proagro"])

            is_proagro = parcela is not None or bool(seg_kind)
            if not is_proagro:
                continue

            if op_key is not None and proagro_seen_ops is not None:
                if op_key in proagro_seen_ops:
                    continue
                proagro_seen_ops.add(op_key)

            # Não sobrescreve proagro_tradicional explícito mesmo quando programa == pronaf.
            if seg_kind == "proagro_tradicional":
                modalidade: ProagroMod = "proagro_tradicional"
            elif seg_kind == "proagro_mais":
                modalidade = "proagro_mais"
            else:
                modalidade = "proagro_mais" if programa == "pronaf" else "proagro_tradicional"

            if parcela is not None:
                enq_val = parcela[0] if parcela[0] > _ZERO else vl_parc
                adic_val = parcela[1]
            else:
                enq_val = vl_parc
                adic_val = _parse_decimal_nonneg(clean.get("vl_adicional_proagro"))

            pb_key = (uf, cultura, modalidade)
            pb = state.proagro.get(pb_key)
            if pb is None:
                pb = _ProagroBucket()
                state.proagro[pb_key] = pb
            pb.n += 1
            pb.enq += enq_val
            pb.adic += adic_val
            cob_val = sumula_map.get(op_key, _ZERO) if op_key is not None else _ZERO
            has_cop = (op_key in cop_set if op_key is not None else False) or (cob_val > _ZERO)
            if has_cop:
                pb.cop += 1
            if cob_val > _ZERO:
                pb.cob += cob_val
            state.ops_proagro += 1


def _finalize_juros_uf(
    juros: dict[tuple[str, str, str], _JurosBucket],
) -> dict[str, dict[str, dict[str, dict[str, Any]]]]:
    out: dict[str, dict[str, dict[str, dict[str, Any]]]] = {}
    for (uf, programa, finalidade), bucket in sorted(juros.items()):
        if bucket.n < MIN_N_BUCKET:
            continue
        item: dict[str, Any] = {
            "n": bucket.n,
            "vol": _fmt2(bucket.vol),
            "pos_pct": _fmt2((Decimal(bucket.n_pos) * _CEM) / Decimal(bucket.n)),
            "z_pct": _fmt2((Decimal(bucket.n_taxa_zero) * _CEM) / Decimal(bucket.n)),
        }
        pre_n = len(bucket.pre_valid_rates)
        if pre_n >= MIN_N_BUCKET:
            sorted_rates = sorted(bucket.pre_valid_rates)
            item["p50"] = _fmt2(_quantile_decimal(sorted_rates, 1, 2))
            if pre_n >= MIN_N_QUARTIS:
                item["p25"] = _fmt2(_quantile_decimal(sorted_rates, 1, 4))
                item["p75"] = _fmt2(_quantile_decimal(sorted_rates, 3, 4))
            if bucket.pre_valid_vol > _ZERO:
                item["mp"] = _fmt2(bucket.pre_valid_weighted_sum / bucket.pre_valid_vol)
        if bucket.area_ops >= MIN_N_BUCKET and bucket.area_sum > _ZERO:
            item["vl_ha"] = _fmt2(bucket.area_vol / bucket.area_sum)
        out.setdefault(uf, {}).setdefault(programa, {})[finalidade] = item
    return out


def _finalize_proagro_uf(
    proagro: dict[tuple[str, str, ProagroMod], _ProagroBucket],
) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for (uf, cultura, modalidade), bucket in sorted(proagro.items()):
        if bucket.n < MIN_N_BUCKET:
            continue
        row: dict[str, Any] = {
            "c": cultura,
            "m": modalidade,
            "n": bucket.n,
            "enq": _fmt2(bucket.enq),
            "adic": _fmt2(bucket.adic),
            "cop": bucket.cop,
            "fcop": _fmt2((Decimal(bucket.cop) * _CEM) / Decimal(bucket.n)),
        }
        # Supressão k=10 sobre cobertura julgada/sinistralidade quando 0 < cop < MIN_N_BUCKET.
        if bucket.cop == 0:
            row["cob"] = "0.00"
            if bucket.adic > _ZERO:
                row["sin_adic"] = "0.00"
            if bucket.enq > _ZERO:
                row["sin_cust"] = "0.00"
        elif bucket.cop >= MIN_N_BUCKET:
            row["cob"] = _fmt2(bucket.cob)
            if bucket.adic > _ZERO:
                row["sin_adic"] = _fmt2((bucket.cob * _CEM) / bucket.adic)
            if bucket.enq > _ZERO:
                row["sin_cust"] = _fmt2((bucket.cob * _CEM) / bucket.enq)
        out.setdefault(uf, []).append(row)
    return out


def _build_if_payload(
    state: _AggregationState,
    *,
    top_k_muni: int | None,
    muni_floor: int,
) -> tuple[
    dict[str, list[str]],
    dict[str, dict[str, list[list[Any]]]],
    dict[str, dict[str, dict[str, Any]]],
]:
    raw_ifs_uf: dict[str, dict[str, list[tuple[str, int, str, str, str | None]]]] = {}
    used_if_keys: set[str] = set()

    for (uf, programa), gb in sorted(state.ifs_uf.items()):
        if gb.n < MIN_N_BUCKET:
            continue
        surviving: list[tuple[str, _IfStats]] = [
            (if_key, ist) for if_key, ist in gb.by_if.items() if ist.n >= MIN_N_BUCKET
        ]
        if not surviving:
            continue
        surviving.sort(key=lambda pair: (-pair[1].n, pair[0]))
        rows: list[tuple[str, int, str, str, str | None]] = []
        for if_key, ist in surviving:
            pct_ops = _fmt2((Decimal(ist.n) * _CEM) / Decimal(gb.n))
            pct_vol = _fmt2((ist.vol * _CEM) / gb.vol) if gb.vol > _ZERO else "0.00"
            p50: str | None = None
            if len(ist.pre_valid_rates) >= MIN_N_BUCKET:
                p50 = _fmt2(_quantile_decimal(sorted(ist.pre_valid_rates), 1, 2))
            rows.append((if_key, ist.n, pct_ops, pct_vol, p50))
            used_if_keys.add(if_key)
        raw_ifs_uf.setdefault(uf, {})[programa] = rows

    raw_ifs_muni: dict[str, dict[str, tuple[int, str | None, list[tuple[str, int, str]]]]] = {}
    for (ibge, programa), gb in sorted(state.ifs_muni.items()):
        if gb.n < muni_floor:
            continue
        surviving = [(if_key, ist) for if_key, ist in gb.by_if.items() if ist.n >= MIN_N_BUCKET]
        if not surviving:
            continue
        surviving.sort(key=lambda pair: (-pair[1].n, pair[0]))
        if top_k_muni is not None:
            surviving = surviving[:top_k_muni]
        m_rows: list[tuple[str, int, str]] = []
        for if_key, ist in surviving:
            pct_ops = _fmt2((Decimal(ist.n) * _CEM) / Decimal(gb.n))
            m_rows.append((if_key, ist.n, pct_ops))
            used_if_keys.add(if_key)
        m_p50: str | None = None
        if len(gb.pre_valid_rates) >= MIN_N_BUCKET:
            m_p50 = _fmt2(_quantile_decimal(sorted(gb.pre_valid_rates), 1, 2))
        raw_ifs_muni.setdefault(ibge, {})[programa] = (gb.n, m_p50, m_rows)

    # Atribui IDs inteiros determinísticos apenas às IFs sobreviventes (zero CNPJ).
    ordered_keys = sorted(
        used_if_keys,
        key=lambda k: (
            state.if_info_by_key.get(k, _IfInfo("Instituição Financeira", "outros")).nome,
            state.if_info_by_key.get(k, _IfInfo("Instituição Financeira", "outros")).segmento,
            k,
        ),
    )
    id_map: dict[str, int] = {key: idx for idx, key in enumerate(ordered_keys, start=1)}
    ifs_dict: dict[str, list[str]] = {}
    anon_seq = 0
    for key, int_id in id_map.items():
        info = state.if_info_by_key.get(key, _IfInfo("Instituição Financeira", "outros"))
        nome = info.nome
        if nome == "Instituição Financeira":
            anon_seq += 1
            nome = f"Instituição Financeira #{anon_seq}"
        ifs_dict[str(int_id)] = [nome, info.segmento]

    ifs_uf_out: dict[str, dict[str, list[list[Any]]]] = {}
    for uf, uf_prog_map in raw_ifs_uf.items():
        for prog, rows in uf_prog_map.items():
            ranked_uf = sorted(rows, key=lambda r: (-r[1], id_map[r[0]]))
            ifs_uf_out.setdefault(uf, {})[prog] = [
                [id_map[k], n, p_ops, p_vol, p50] for k, n, p_ops, p_vol, p50 in ranked_uf
            ]

    ifs_muni_out: dict[str, dict[str, dict[str, Any]]] = {}
    for ibge, muni_prog_map in raw_ifs_muni.items():
        for prog, (n_tot, m_p50, m_rows) in muni_prog_map.items():
            ranked_muni = sorted(m_rows, key=lambda r: (-r[1], id_map[r[0]]))
            entry: dict[str, Any] = {
                "n": n_tot,
                "ifs": [[id_map[k], n, p_ops] for k, n, p_ops in ranked_muni],
            }
            if m_p50 is not None:
                entry["p50"] = m_p50
            ifs_muni_out.setdefault(ibge, {})[prog] = entry

    return ifs_dict, ifs_uf_out, ifs_muni_out


def _gzip_deterministic(payload_bytes: bytes) -> bytes:
    return gzip.compress(payload_bytes, compresslevel=9, mtime=0)


def _serialize_json_compact(payload: dict[str, Any]) -> bytes:
    return json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def _compact_state_to_payload(
    state: _AggregationState,
) -> tuple[dict[str, Any], bytes, bytes, list[str]]:
    """Aplica guarda dinâmica de compactação visando ``<= 250 KB`` gzip."""
    juros_uf = _finalize_juros_uf(state.juros)
    proagro_uf = _finalize_proagro_uf(state.proagro)
    compaction_notes: list[str] = []

    steps: tuple[tuple[int | None, int, str], ...] = (
        (None, MIN_N_BUCKET, ""),
        (5, MIN_N_BUCKET, "Compactação etapa 1: Top-5 IFs por município/programa."),
        (3, MIN_N_BUCKET, "Compactação etapa 2: Top-3 IFs por município/programa."),
        (3, 15, "Compactação etapa 3: Top-3 IFs e piso municipal elevado para n >= 15."),
        (3, 25, "Compactação etapa 4: Top-3 IFs e piso municipal elevado para n >= 25."),
    )

    payload: dict[str, Any] = {}
    uncompressed = b"{}"
    compressed = _gzip_deterministic(uncompressed)
    applied_note = ""

    for top_k, floor, note in steps:
        ifs_dict, ifs_uf, ifs_muni = _build_if_payload(
            state,
            top_k_muni=top_k,
            muni_floor=floor,
        )
        if not any((juros_uf, ifs_uf, ifs_muni, proagro_uf)):
            final_notes = [note] if note else []
            return {}, b"{}", _gzip_deterministic(b"{}"), final_notes
        payload = {
            "ifs": ifs_dict,
            "ifs_muni": ifs_muni,
            "ifs_uf": ifs_uf,
            "juros_uf": juros_uf,
            "proagro_uf": proagro_uf,
        }
        uncompressed = _serialize_json_compact(payload)
        compressed = _gzip_deterministic(uncompressed)
        applied_note = note
        if len(compressed) <= TARGET_GZIP_BYTES:
            break

    if applied_note:
        compaction_notes.append(applied_note)
    if len(compressed) > TARGET_GZIP_BYTES:
        compaction_notes.append(
            f"Artefato permaneceu acima do alvo de 250 KB ({len(compressed)} bytes gzip)."
        )
    return payload, uncompressed, compressed, compaction_notes


def aggregate_sicor_files(
    *,
    operacao_files: list[Path],
    safra_credito: str = DEFAULT_SAFRA_CREDITO,
    safras_proagro: tuple[str, ...] = DEFAULT_SAFRAS_PROAGRO,
    complemento_csv: Path | None = None,
    renegociacao_csv: Path | None = None,
    parcelas_proagro_csv: Path | None = None,
    cop_csv: Path | None = None,
    sumula_csv: Path | None = None,
    ifs_csv: Path | None = None,
    programa_csv: Path | None = None,
    empreendimento_csv: Path | None = None,
    tipo_encargo_csv: Path | None = None,
    tipo_seguro_csv: Path | None = None,
) -> tuple[dict[str, Any], bytes, bytes, dict[str, Any]]:
    """Executa ETL completo em streaming com descarte imediato de chaves efêmeras."""
    credito_window = parse_safra_window(safra_credito)
    proagro_windows = [parse_safra_window(s) for s in safras_proagro]
    valid_ibge, _ = _build_muni_lookups()

    domains = _DomainTables(
        ifs=_load_domain_ifs(ifs_csv) if ifs_csv else {},
        programas=_load_domain_programas(programa_csv) if programa_csv else {},
        empreendimentos=(
            _load_domain_empreendimentos(empreendimento_csv) if empreendimento_csv else {}
        ),
        tipos_encargo=_load_domain_tipos_encargo(tipo_encargo_csv) if tipo_encargo_csv else {},
        tipos_seguro=_load_domain_tipos_seguro(tipo_seguro_csv) if tipo_seguro_csv else {},
    )

    complemento_map = _load_complemento_map(complemento_csv, valid_ibge) if complemento_csv else {}
    reneg_refs = _load_reneg_set(renegociacao_csv) if renegociacao_csv else set()
    parcelas_map = _load_parcelas_proagro_map(parcelas_proagro_csv) if parcelas_proagro_csv else {}
    cop_set = _load_cop_set(cop_csv) if cop_csv else set()
    sumula_map = _load_sumula_map(sumula_csv) if sumula_csv else {}

    proagro_seen_ops: set[tuple[str, str]] = set()
    credito_seen_ops: set[tuple[str, str]] = set()
    state = _AggregationState()
    try:
        for op_path in operacao_files:
            with _open_csv_reader_nofollow(op_path) as reader:
                _accumulate_operacoes_reader(
                    reader,
                    state=state,
                    domains=domains,
                    valid_ibge=valid_ibge,
                    credito_window=credito_window,
                    proagro_windows=proagro_windows,
                    complemento_map=complemento_map,
                    reneg_refs=reneg_refs,
                    parcelas_map=parcelas_map,
                    cop_set=cop_set,
                    sumula_map=sumula_map,
                    proagro_seen_ops=proagro_seen_ops,
                    credito_seen_ops=credito_seen_ops,
                )
    finally:
        # Limpeza imediata de todos os mapas efêmeros com REF_BACEN / NU_ORDEM / CNPJ_IF.
        complemento_map.clear()
        reneg_refs.clear()
        parcelas_map.clear()
        cop_set.clear()
        sumula_map.clear()
        proagro_seen_ops.clear()
        credito_seen_ops.clear()
        domains.clear()

    payload, uncompressed, compressed, compaction_notes = _compact_state_to_payload(state)
    stats: dict[str, Any] = {
        "ops_credito": state.ops_credito,
        "ops_proagro": state.ops_proagro,
        "reneg_excluded": state.reneg_excluded,
        "skipped_rows": state.skipped_rows,
        "compaction_notes": compaction_notes,
    }
    return payload, uncompressed, compressed, stats


def probe_bcb_sicor_portal(*, timeout: float = 15.0) -> bytes:
    """Valida acesso HTTPS ``.gov.br`` ao diretório público do SICOR sem redirects."""
    safe_url = assert_safe_https_gov_url(SICOR_BASE_DATA_URL)
    _, data = http_get_bytes_with_backoff(
        safe_url,
        headers={"User-Agent": USER_AGENT, "Accept": "text/html, */*"},
        timeout=timeout,
        max_bytes=2 * 1024 * 1024,
    )
    return data


def write_sicor_artifacts(
    payload: dict[str, Any],
    *,
    uncompressed: bytes | None = None,
    compressed: bytes | None = None,
    pkg_data_dir: Path | None,
    web_out_dir: Path | None = None,
    gerado_em: str,
    status: str,
    safra_credito: str = DEFAULT_SAFRA_CREDITO,
    safras_proagro: tuple[str, ...] = DEFAULT_SAFRAS_PROAGRO,
    extra_notas: list[str] | None = None,
) -> dict[str, Any]:
    """Grava ``sicor-resumo.json.gz`` e ``sicor-manifest.json`` com SHA-256."""
    if uncompressed is None:
        uncompressed = _serialize_json_compact(payload)
    if compressed is None:
        compressed = _gzip_deterministic(uncompressed)
    sha256 = hashlib.sha256(compressed).hexdigest().lower()

    embedded_in_wheel = False
    if pkg_data_dir is not None:
        pkg_data_dir.mkdir(parents=True, exist_ok=True)
        pkg_root = pkg_data_dir.resolve()
        pkg_data_path = pkg_data_dir / SICOR_FILENAME
        if not pkg_data_path.resolve().is_relative_to(pkg_root):
            raise ValueError(f"Caminho SICOR de pacote inválido: '{pkg_data_path}'.")
        if len(compressed) <= MAX_WHEEL_DATA_BYTES:
            _write_bytes_nofollow(pkg_data_path, compressed)
            embedded_in_wheel = True
        elif pkg_data_path.exists() and not pkg_data_path.is_symlink():
            pkg_data_path.unlink()

    if web_out_dir is not None:
        web_out_dir.mkdir(parents=True, exist_ok=True)
        web_root = web_out_dir.resolve()
        web_data_path = web_out_dir / SICOR_FILENAME
        if not web_data_path.resolve().is_relative_to(web_root):
            raise ValueError(f"Caminho SICOR web inválido: '{web_data_path}'.")
        _write_bytes_nofollow(web_data_path, compressed)

    juros_uf = payload.get("juros_uf", {}) if isinstance(payload, dict) else {}
    ifs_uf = payload.get("ifs_uf", {}) if isinstance(payload, dict) else {}
    ifs_muni = payload.get("ifs_muni", {}) if isinstance(payload, dict) else {}
    ifs = payload.get("ifs", {}) if isinstance(payload, dict) else {}
    proagro_uf = payload.get("proagro_uf", {}) if isinstance(payload, dict) else {}

    all_ufs = set(juros_uf.keys()) | set(ifs_uf.keys()) | set(proagro_uf.keys())
    proagro_series_count = sum(len(rows) for rows in proagro_uf.values())

    notas = [
        "Agregação estrita Zero-PII: REF_BACEN, NU_ORDEM, AGENCIA_IF e CNPJs de 14 dígitos "
        "são descartados imediatamente após os joins efêmeros em memória.",
        f"Supressão k={MIN_N_BUCKET} em todos os buckets; quartis P25/P75 omitidos quando "
        f"n_pre_fixado < {MIN_N_QUARTIS}; valores min/max nunca são emitidos.",
    ]
    if extra_notas:
        notas.extend(extra_notas)

    manifest: dict[str, Any] = {
        "schema_version": SICOR_SCHEMA_VERSION,
        "status": status,
        "gerado_em": gerado_em,
        "fonte": SICOR_FONTE,
        "license": SICOR_LICENSE,
        "source_url": SICOR_SOURCE_URL,
        "safra_credito": safra_credito,
        "safras_proagro": list(safras_proagro),
        "min_n_bucket": MIN_N_BUCKET,
        "min_n_quartis": MIN_N_QUARTIS,
        "filename": SICOR_FILENAME,
        "sha256": sha256,
        "size_bytes": len(compressed),
        "uncompressed_size_bytes": len(uncompressed),
        "ufs_count": len(all_ufs),
        "municipios_count": len(ifs_muni),
        "ifs_count": len(ifs),
        "proagro_series_count": proagro_series_count,
        "embedded_in_wheel": embedded_in_wheel,
        "notas": notas,
    }
    manifest_bytes = (
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")

    if pkg_data_dir is not None:
        _write_bytes_nofollow(pkg_data_dir / SICOR_MANIFEST_FILENAME, manifest_bytes)
    if web_out_dir is not None:
        _write_bytes_nofollow(web_out_dir / SICOR_MANIFEST_FILENAME, manifest_bytes)
    return manifest


def _parse_safras_list(raw: str) -> tuple[str, ...]:
    items = tuple(part.strip() for part in raw.split(",") if part.strip())
    if not items:
        raise ValueError("Informe ao menos um ano-safra em --safras-proagro.")
    for item in items:
        parse_safra_window(item)
    return items


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="ETL Zero-PII do SICOR/PROAGRO (BCB) com 7 salvaguardas estatísticas."
    )
    parser.add_argument(
        "--operacao-csv",
        type=Path,
        action="append",
        default=None,
        help="Arquivo .gz ou .csv de SICOR_OPERACAO_BASICA_ESTADO_*.gz (repetível).",
    )
    parser.add_argument("--complemento-csv", type=Path, default=None)
    parser.add_argument("--renegociacao-csv", type=Path, default=None)
    parser.add_argument("--parcelas-proagro-csv", type=Path, default=None)
    parser.add_argument("--cop-csv", type=Path, default=None)
    parser.add_argument("--sumula-csv", type=Path, default=None)
    parser.add_argument("--ifs-csv", type=Path, default=None)
    parser.add_argument("--programa-csv", type=Path, default=None)
    parser.add_argument("--empreendimento-csv", type=Path, default=None)
    parser.add_argument("--tipo-encargo-csv", type=Path, default=None)
    parser.add_argument("--tipo-seguro-csv", type=Path, default=None)
    parser.add_argument("--safra-credito", type=str, default=DEFAULT_SAFRA_CREDITO)
    parser.add_argument(
        "--safras-proagro",
        type=str,
        default=",".join(DEFAULT_SAFRAS_PROAGRO),
    )
    parser.add_argument("--pkg-data-dir", type=Path, default=DEFAULT_PKG_DATA_DIR)
    parser.add_argument(
        "--web-out-dir",
        type=Path,
        default=None,
        help="Diretório web opcional (ex.: web/data/sicor).",
    )
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument(
        "--no-network",
        action="store_true",
        help="Não consulta a rede; gera manifesto honesto aguardando_coleta.",
    )
    args = parser.parse_args(argv)

    parse_safra_window(args.safra_credito)
    safras_proagro = _parse_safras_list(args.safras_proagro)
    gerado_em = datetime.now(UTC).astimezone(BRT_TZ).isoformat(timespec="seconds")

    payload: dict[str, Any] = {}
    uncompressed = b"{}"
    compressed = _gzip_deterministic(uncompressed)
    extra_notas: list[str] = []
    status = "aguardando_coleta"

    if args.operacao_csv:
        try:
            payload, uncompressed, compressed, stats = aggregate_sicor_files(
                operacao_files=args.operacao_csv,
                safra_credito=args.safra_credito,
                safras_proagro=safras_proagro,
                complemento_csv=args.complemento_csv,
                renegociacao_csv=args.renegociacao_csv,
                parcelas_proagro_csv=args.parcelas_proagro_csv,
                cop_csv=args.cop_csv,
                sumula_csv=args.sumula_csv,
                ifs_csv=args.ifs_csv,
                programa_csv=args.programa_csv,
                empreendimento_csv=args.empreendimento_csv,
                tipo_encargo_csv=args.tipo_encargo_csv,
                tipo_seguro_csv=args.tipo_seguro_csv,
            )
        except Exception as exc:
            print(
                f"[sicor] Erro ao processar microdados locais ({type(exc).__name__}); "
                "artefatos existentes não foram sobrescritos.",
                file=sys.stderr,
            )
            return 1
        extra_notas.append(
            f"Operações processadas: crédito={stats['ops_credito']}, "
            f"proagro={stats['ops_proagro']}, "
            f"renegociações excluídas={stats['reneg_excluded']}."
        )
        extra_notas.extend(stats["compaction_notes"])
        status = "ok" if payload else "aguardando_coleta"
    elif not args.no_network:
        try:
            probe_bcb_sicor_portal(timeout=args.timeout)
            extra_notas.append(
                "Diretório BCB acessível; forneça os microdados via --operacao-csv "
                "(workflow anual etl-sicor.yml)."
            )
        except Exception as exc:
            print(
                f"[sicor] Coleta indisponível ({type(exc).__name__}); "
                "gerando manifesto aguardando_coleta.",
                file=sys.stderr,
            )
            payload = {}
            uncompressed = b"{}"
            compressed = _gzip_deterministic(uncompressed)
            extra_notas = ["Coleta indisponível neste ambiente: aguardando execução anual."]
            status = "aguardando_coleta"
    else:
        extra_notas.append("Coleta inicial offline (--no-network): aguardando microdados BCB.")

    manifest = write_sicor_artifacts(
        payload,
        uncompressed=uncompressed,
        compressed=compressed,
        pkg_data_dir=args.pkg_data_dir,
        web_out_dir=args.web_out_dir,
        gerado_em=gerado_em,
        status=status,
        safra_credito=args.safra_credito,
        safras_proagro=safras_proagro,
        extra_notas=extra_notas,
    )
    print(
        f"OK [sicor]: status={manifest['status']} ufs={manifest['ufs_count']} "
        f"municipios={manifest['municipios_count']} ifs={manifest['ifs_count']} "
        f"proagro_series={manifest['proagro_series_count']} size_bytes={manifest['size_bytes']} "
        f"sha256={manifest['sha256'][:12]}…"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
