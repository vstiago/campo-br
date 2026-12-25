"""Política estrita Zero-PII rural: bloqueio de identificadores pessoais, fundiários e GPS exato."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from typing import Any

PROHIBITED_PII_KEYS: frozenset[str] = frozenset(
    {
        # Identificação pessoal e fiscal
        "cpf",
        "cnpj",
        "rg",
        "nis",
        "pis",
        "pasep",
        "nit",
        "cnh",
        "cei",
        "caepf",
        "titulo_eleitoral",
        "inscricao_estadual",
        "ie",
        "inscricao_municipal",
        "im",
        "nome",
        "name",
        "nome_completo",
        "produtor_nome",
        "nome_produtor",
        "proprietario",
        "titular",
        "arrendatario",
        "meeiro",
        "parceiro",
        "conjuge",
        "razao_social",
        "nome_fantasia",
        # Contato, endereço, banco e Pix
        "endereco",
        "address",
        "logradouro",
        "cep",
        "email",
        "e_mail",
        "telefone",
        "celular",
        "whatsapp",
        "chave_pix",
        "pix",
        "conta_bancaria",
        "numero_conta",
        "agencia",
        "numero_cartao",
        "cartao_credito",
        "cvv",
        "senha",
        "token",
        "codigo_acesso",
        # Documentos fiscais / bancários
        "chave_nfe",
        "numero_nfe",
        "chave_nfpe",
        "numero_nfpe",
        "nota_produtor",
        "talao_produtor",
        "codigo_barras",
        "linha_digitavel",
        # Identificadores fundiários e cadastrais rurais
        "car",
        "codigo_car",
        "car_code",
        "numero_car",
        "recibo_car",
        "sicar",
        "codigo_sicar",
        "ccir",
        "numero_ccir",
        "codigo_incra",
        "codigo_imovel_incra",
        "sncr",
        "nirf",
        "numero_nirf",
        "codigo_nirf",
        "cib",
        "numero_cib",
        "codigo_cib",
        "numero_ditr",
        "itr_recibo",
        "caf",
        "numero_caf",
        "codigo_caf",
        "dap",
        "numero_dap",
        "codigo_dap",
        "pronaf_dap",
        "ufpa",
        "matricula",
        "numero_matricula",
        "matricula_imovel",
        "cartorio",
        "registro_imovel",
        "numero_cri",
        "transcricao",
        "comarca_registro",
        "processo_car",
        "processo_judicial",
        # Coordenadas exatas e geometrias de propriedade privada
        "lat",
        "lon",
        "lng",
        "latitude",
        "longitude",
        "coords",
        "coordenadas",
        "coordenada_exata",
        "coordenadas_imovel",
        "coordenadas_propriedade",
        "lat_imovel",
        "lon_imovel",
        "lat_propriedade",
        "lon_propriedade",
        "latitude_propriedade",
        "longitude_propriedade",
        "ponto_gps",
        "gps",
        "utm",
        "poligono",
        "shapefile",
        "geojson",
        "kml",
        "wkt",
        "memorial_descritivo",
    }
)

_UF_PATTERN = (
    r"(?:AC|AL|AM|AP|BA|CE|DF|ES|GO|MA|MG|MS|MT|PA|PB|PE|PI|PR|RJ|RN|RO|RR|RS|SC|SE|SP|TO)"
)

_FORMATTED_CAR_RE = re.compile(
    rf"\b{_UF_PATTERN}-\d{{7}}-(?:[0-9A-Fa-f]{{32}}|(?:[0-9A-Fa-f]{{4}}[\s.-]){{7}}[0-9A-Fa-f]{{4}})\b"
)
_FORMATTED_CPF_RE = re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")
_SPACED_CPF_RE = re.compile(r"(?<!\d)\d{3}\s\d{3}\s\d{3}\s\d{2}(?!\d)")
_FORMATTED_CNPJ_RE = re.compile(r"\b\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\b")
_FORMATTED_NIS_RE = re.compile(r"\b\d{3}\.\d{5}\.\d{2}-\d\b")
_FORMATTED_CCIR_RE = re.compile(r"\b\d{3}\.\d{3}\.\d{3}\.\d{3}-\d\b|(?<!\d)\d{12}-\d(?!\d)")
_LABELED_CCIR_RE = re.compile(
    r"\bCCIR\s*(?:n[°º.]?\s*)?[:#-]?\s*(?=[\d.\s/-]*\d)\d[\d.\s/-]{5,18}\b",
    re.IGNORECASE,
)
_FORMATTED_NIRF_CIB_RE = re.compile(r"\b\d\.\d{3}\.\d{3}-\d\b")
_LABELED_NIRF_CIB_RE = re.compile(
    r"\b(?:NIRF|CIB)\s*(?:n[°º.]?\s*)?[:#-]?\s*(?=[0-9A-Za-z.\s/-]*\d)[0-9A-Za-z][0-9A-Za-z.\s/-]{5,14}\b",
    re.IGNORECASE,
)
_LABELED_CAF_DAP_RE = re.compile(
    r"\b(?:CAF|DAP|UFPA)\s*(?:n[°º.]?\s*)?[:#-]?\s*(?=[A-Z0-9./-]*\d)[A-Z0-9][A-Z0-9./-]{4,28}\b",
    re.IGNORECASE,
)
_STANDALONE_DAP_RE = re.compile(
    r"\b(?:SDW|DFA|DFV|MDA)\d{8,14}[A-Z0-9-]{0,6}\b",
    re.IGNORECASE,
)
_LABELED_MATRICULA_RE = re.compile(
    r"\bmatr[ií]cula\s*(?:n[°º.]?\s*)?[:#-]?\s*(?:do\s+im[oó]vel\s*)?(?=[\d.-]*\d)\d[\d.-]{1,12}\b",
    re.IGNORECASE,
)
_NFE_KEY_RE = re.compile(r"(?<!\d)\d{44}(?!\d)")
_FOURTEEN_DIGITS_RE = re.compile(r"(?<!\d)\d{14}(?!\d)")
_THIRTEEN_DIGITS_RE = re.compile(r"(?<!\d)\d{13}(?!\d)")
_ELEVEN_DIGITS_RE = re.compile(r"(?<!\d)\d{11}(?!\d)")
_FORMATTED_CEP_RE = re.compile(r"(?<!\d)\d{5}-\d{3}(?!\d)")
_FORMATTED_PHONE_RE = re.compile(r"(?<!\d)(?:\+55\s*)?\(?\d{2}\)?\s*9?\d{4}-\d{4}(?!\d)")
_UUID_PIX_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-5][0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}\b"
)
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_EXACT_COORD_PAIR_RE = re.compile(r"[-+]?\d{1,2}\.\d{4,}\s*[,;/]\s*[-+]?\d{1,3}\.\d{4,}")
_LABELED_EXACT_COORD_RE = re.compile(
    r"\b(?:lat(?:itude)?|lon(?:gitude)?|lng)\s*[:=]\s*[-+]?\d{1,3}\.\d{4,}",
    re.IGNORECASE,
)
_DMS_COORD_RE = re.compile(
    r"\d{1,3}\s*°\s*\d{1,2}\s*['\u2032]\s*\d{1,2}(?:[.,]\d+)?\s*[\"\u2033]\s*[NSEWO]",
    re.IGNORECASE,
)
_UTM_COORD_RE = re.compile(
    r"\b\d{1,2}[C-HJ-NP-X]\s+\d{6}(?:[.,]\d+)?\s+\d{7}(?:[.,]\d+)?\b",
)


def _normalize_key(key: object) -> str:
    raw = unicodedata.normalize("NFKD", str(key)).encode("ascii", "ignore").decode("ascii")
    return raw.strip().lower().replace("-", "_").replace(" ", "_")


def detect_pii_in_string(value: str) -> str | None:
    """Detecta padrões de PII pessoal, fundiária/rural ou coordenadas exatas de imóvel."""
    if _FORMATTED_CAR_RE.search(value):
        return "Possível código de recibo do CAR detectado no texto."
    if _FORMATTED_CPF_RE.search(value):
        return "Possível CPF formatado detectado no texto."
    if _SPACED_CPF_RE.search(value):
        return "Possível CPF com espaços detectado no texto."
    if _FORMATTED_CNPJ_RE.search(value):
        return "Possível CNPJ formatado detectado no texto."
    if _FORMATTED_NIS_RE.search(value):
        return "Possível NIS/PIS/PASEP formatado detectado no texto."
    if _FORMATTED_CCIR_RE.search(value) or _LABELED_CCIR_RE.search(value):
        return "Possível número de CCIR/INCRA detectado no texto."
    if _FORMATTED_NIRF_CIB_RE.search(value) or _LABELED_NIRF_CIB_RE.search(value):
        return "Possível número de NIRF/CIB detectado no texto."
    if _STANDALONE_DAP_RE.search(value) or _LABELED_CAF_DAP_RE.search(value):
        return "Possível número de CAF/DAP detectado no texto."
    if _LABELED_MATRICULA_RE.search(value):
        return "Possível número de matrícula de imóvel detectado no texto."
    if _NFE_KEY_RE.search(value):
        return "Sequência de 44 dígitos (possível chave NF-e/NFP-e) detectada no texto."
    if _FORMATTED_CEP_RE.search(value):
        return "Possível CEP formatado detectado no texto."
    if _FORMATTED_PHONE_RE.search(value):
        return "Possível telefone formatado detectado no texto."
    if _FOURTEEN_DIGITS_RE.search(value):
        return "Sequência de 14 dígitos (possível CNPJ/chave) detectada no texto."
    if _THIRTEEN_DIGITS_RE.search(value):
        return "Sequência de 13 dígitos (possível CCIR/código INCRA) detectada no texto."
    if _ELEVEN_DIGITS_RE.search(value):
        return "Sequência de 11 dígitos (possível CPF/NIS/telefone) detectada no texto."
    if _UUID_PIX_RE.search(value):
        return "Possível chave aleatória Pix (UUID) detectada no texto."
    if _EMAIL_RE.search(value):
        return "Possível endereço de e-mail detectado no texto."
    if (
        _EXACT_COORD_PAIR_RE.search(value)
        or _LABELED_EXACT_COORD_RE.search(value)
        or _DMS_COORD_RE.search(value)
        or _UTM_COORD_RE.search(value)
    ):
        return "Possíveis coordenadas exatas de propriedade privada detectadas no texto."
    return None


def _scan_value(value: Any) -> None:
    if isinstance(value, str):
        reason = detect_pii_in_string(value)
        if reason is not None:
            raise ValueError(
                f"Dado pessoal/fundiário rejeitado pela política Zero-PII: {reason}"
            )
    elif isinstance(value, list | tuple | set | frozenset):
        for item in value:
            _scan_value(item)
    elif isinstance(value, Mapping):
        for key, item in value.items():
            if _normalize_key(key) in PROHIBITED_PII_KEYS:
                raise ValueError(
                    f"Campo identificador rejeitado pela política Zero-PII: '{key}'. "
                    "Nunca informe CPF, CNPJ, CAR, CCIR, NIRF/CIB, CAF/DAP, matrícula "
                    "ou coordenadas exatas de propriedade privada."
                )
            _scan_value(item)


def assert_no_pii_in_mapping(payload: Mapping[str, Any]) -> None:
    """Valida recursivamente que um mapeamento não contém chaves nem padrões de PII rural."""
    _scan_value(payload)


__all__ = [
    "PROHIBITED_PII_KEYS",
    "assert_no_pii_in_mapping",
    "detect_pii_in_string",
]
