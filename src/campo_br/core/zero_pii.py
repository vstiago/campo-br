"""Política estrita Zero-PII rural: bloqueio de identificadores pessoais, fundiários e GPS exato."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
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
        "ie_produtor",
        "inscricao_municipal",
        "im",
        "nome",
        "name",
        "nome_completo",
        "produtor_nome",
        "nome_produtor",
        "nome_trabalhador",
        "trabalhador_nome",
        "nome_empregador",
        "empregador_nome",
        "ctps",
        "numero_ctps",
        "serie_ctps",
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
        # Transporte, armazenagem e identificação de carga/romaneio
        "placa",
        "placa_veiculo",
        "placa_caminhao",
        "motorista",
        "nome_motorista",
        "cerealista",
        "nome_cerealista",
        "armazem_cnpj",
        "cnpj_armazem",
        "romaneio_numero",
        "numero_romaneio",
        "fazenda",
        "nome_fazenda",
        # Identificação individual animal / trânsito pecuário
        "sisbov",
        "numero_sisbov",
        "codigo_sisbov",
        "brinco",
        "numero_brinco",
        "gta",
        "numero_gta",
        # Guarda estrita anti-receituário agronômico (Lei nº 14.785/2023)
        "defensivo",
        "defensivos",
        "agrotoxico",
        "agrotoxicos",
        "principio_ativo",
        "principios_ativos",
        "ingrediente_ativo",
        "ingredientes_ativos",
        "receita_agronomica",
        "receituario",
        "receituario_agronomico",
        "produto_comercial",
        "marca_comercial",
        "dose_produto",
        "dose_ia",
        "dose_defensivo",
        "dose_agrotoxico",
        "laudo_pdf",
        "nome_comercial",
        "calda_receita",
        "herbicida",
        "herbicidas",
        "inseticida",
        "inseticidas",
        "fungicida",
        "fungicidas",
        # Identificadores de unidade consumidora / fatura de energia elétrica
        "unidade_consumidora",
        "numero_uc",
        "codigo_uc",
        "codigo_instalacao",
        "numero_instalacao",
        "numero_medidor",
        "conta_luz_pdf",
        "fatura_pdf",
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

# Tokens usados para bloquear chaves compostas (ex.: cpf_produtor, numero_do_ccir, coord_lat)
# sem gerar falso positivo em palavras comuns ("cargo", "carta") ou centróides municipais.
_PROHIBITED_KEY_TOKENS: frozenset[str] = frozenset(
    {
        "cpf",
        "cnpj",
        "nis",
        "pis",
        "pasep",
        "nit",
        "cnh",
        "ctps",
        "cei",
        "caepf",
        "email",
        "telefone",
        "celular",
        "whatsapp",
        "pix",
        "cvv",
        "senha",
        "token",
        "cep",
        "endereco",
        "address",
        "logradouro",
        "car",
        "sicar",
        "ccir",
        "sncr",
        "nirf",
        "cib",
        "ditr",
        "caf",
        "dap",
        "ufpa",
        "matricula",
        "cartorio",
        "cri",
        "lat",
        "lon",
        "lng",
        "latitude",
        "longitude",
        "coord",
        "coords",
        "coordenada",
        "coordenadas",
        "gps",
        "utm",
        "poligono",
        "shapefile",
        "geojson",
        "kml",
        "wkt",
        "nfe",
        "nfpe",
        "proprietario",
        "titular",
        "arrendatario",
        "conjuge",
        "placa",
        "motorista",
        "cerealista",
        "fazenda",
        "sisbov",
        "brinco",
        "gta",
        "defensivo",
        "defensivos",
        "agrotoxico",
        "agrotoxicos",
        "receituario",
        "herbicida",
        "herbicidas",
        "inseticida",
        "inseticidas",
        "fungicida",
        "fungicidas",
    }
)

# Frases compostas bloqueadas (evitam falso positivo em "receita" ou "produto").
_PROHIBITED_KEY_PHRASES: tuple[str, ...] = (
    "principio_ativo",
    "principios_ativos",
    "ingrediente_ativo",
    "ingredientes_ativos",
    "receita_agronomica",
    "receituario_agronomico",
    "produto_comercial",
    "marca_comercial",
    "dose_produto",
    "dose_ia",
    "dose_defensivo",
    "dose_agrotoxico",
    "laudo_pdf",
    "nome_comercial",
    "calda_receita",
    "unidade_consumidora",
    "numero_uc",
    "codigo_uc",
    "codigo_instalacao",
    "numero_instalacao",
    "numero_medidor",
    "conta_luz_pdf",
    "fatura_pdf",
)

# Flags booleanas que mencionam termos regulados sem carregar identificadores reais.
_ALLOWED_BOOLEAN_COMPOSITE_KEYS: frozenset[str] = frozenset(
    {
        # Flag booleana de requisito legal da imunidade do ITR (CF art. 153, § 4º, II).
        "exploracao_proprietario_ou_familia",
        # Flags booleanas do Plano Safra (WBS 3.4); nunca contêm número de CAF/DAP nem código CAR.
        "possui_caf_ativo",
        "possui_car_validado",
        # Flags booleanas do Segurado Especial (WBS 7.2); nunca contêm número de CAF/DAP nem CNPJ.
        "possui_caf_ativa",
        "possui_cnpj_ou_empresa",
        # Flag booleana do comparador PF vs. PJ Rural (WBS 9.2); nunca contém número de NIS/PIS.
        "aliquota_zero_pis_cofins",
    }
)

_ALLOWED_OPTIONAL_BOOLEAN_COMPOSITE_KEYS: frozenset[str] = frozenset(
    {
        # Flag booleana opcional da macrorregião legal "Polígono das Secas" (Lei nº 9.393/1996).
        "imovel_em_poligono_secas",
    }
)

_ALLOWED_INTEGER_COMPOSITE_KEYS: dict[str, tuple[int, int]] = {
    # Contagem anônima de agricultores com CAF ativa no grupo PNAE (nunca código/número de CAF).
    "numero_agricultores_caf": (1, 10000),
}

_ALLOWED_COMPOSITE_KEYS: frozenset[str] = frozenset(
    {
        "centroid_lat",
        "centroid_lon",
        "lat_centroide",
        "lon_centroide",
        "centroide_lat",
        "centroide_lon",
        *_ALLOWED_BOOLEAN_COMPOSITE_KEYS,
        *_ALLOWED_OPTIONAL_BOOLEAN_COMPOSITE_KEYS,
        *_ALLOWED_INTEGER_COMPOSITE_KEYS.keys(),
    }
)

_UF_PATTERN = (
    r"(?:AC|AL|AM|AP|BA|CE|DF|ES|GO|MA|MG|MS|MT|PA|PB|PE|PI|PR|RJ|RN|RO|RR|RS|SC|SE|SP|TO)"
)

_YEAR_OR_SAFRA_RE = re.compile(r"^(?:19|20)\d{2}(?:/(?:19|20)?\d{2})?$")
_WORD_PLUS_YEAR_RE = re.compile(r"^[A-Za-z]+(?:19|20)\d{2,}$")

_FORMATTED_CAR_RE = re.compile(
    rf"\b{_UF_PATTERN}-\d{{7}}-(?:[0-9A-Fa-f]{{32}}|(?:[0-9A-Fa-f]{{4}}[\s.-]){{7}}[0-9A-Fa-f]{{4}})\b",
    re.IGNORECASE,
)
_FORMATTED_CPF_RE = re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")
_SPACED_CPF_RE = re.compile(r"(?<!\d)\d{3}\s\d{3}\s\d{3}\s\d{2}(?!\d)")
# CNPJ tradicional e alfanumérico (IN RFB nº 2.229/2024: 12 alfanuméricos + 2 DV numéricos)
_FORMATTED_CNPJ_RE = re.compile(
    r"\b[0-9A-Za-z]{2}\.[0-9A-Za-z]{3}\.[0-9A-Za-z]{3}/[0-9A-Za-z]{4}-\d{2}\b"
)
_LABELED_CNPJ_RE = re.compile(
    r"\bCNPJ\s*(?:n[°º.]?\s*)?[:#-]?\s*[0-9A-Za-z]{12}\d{2}\b",
    re.IGNORECASE,
)
_ALNUM_CNPJ_COMPACT_RE = re.compile(r"(?<![0-9A-Za-z_-])[0-9A-Za-z]{12}\d{2}(?![0-9A-Za-z_-])")
_FORMATTED_NIS_RE = re.compile(r"\b\d{3}\.\d{5}\.\d{2}-\d\b")
_FORMATTED_CCIR_RE = re.compile(r"\b\d{3}\.\d{3}\.\d{3}\.\d{3}-\d\b|(?<!\d)\d{12}-\d(?!\d)")
_LABELED_CCIR_RE = re.compile(
    r"\bCCIR\s*(?P<marker>n[°º.]?\s*|[:#-]\s*)?(?P<token>(?=[\d./-]*\d)\d[\d./-]{3,18})\b",
    re.IGNORECASE,
)
_FORMATTED_NIRF_CIB_RE = re.compile(r"\b\d\.\d{3}\.\d{3}-\d\b")
_LABELED_NIRF_CIB_RE = re.compile(
    r"\b(?:NIRF|CIB)\s*(?P<marker>n[°º.]?\s*|[:#-]\s*)?"
    r"(?P<token>(?=[0-9A-Za-z./-]*\d)[0-9A-Za-z][0-9A-Za-z./-]{3,14})\b",
    re.IGNORECASE,
)
_LABELED_CAF_DAP_RE = re.compile(
    r"\b(?:CAF|DAP|UFPA)\s*(?P<marker>n[°º.]?\s*|[:#/-]\s*)?(?P<token>(?=[A-Z0-9./-]*\d)[A-Z0-9][A-Z0-9./-]{3,28})\b",
    re.IGNORECASE,
)
_STANDALONE_DAP_RE = re.compile(
    r"\b(?:SDW|DFA|DFV|MDA)\d{8,14}[A-Z0-9-]{0,6}\b",
    re.IGNORECASE,
)
_LABELED_MATRICULA_RE = re.compile(
    r"\bmatr[ií]cula\s*(?:do\s+im[oó]vel\s*)?(?P<marker>n[°º.]?\s*|[:#-]\s*)?(?P<token>(?=[\d.-]*\d)\d[\d.-]{1,12})\b",
    re.IGNORECASE,
)
_NFE_KEY_RE = re.compile(r"(?<!\d)\d{44}(?!\d)")
_SPACED_NFE_KEY_RE = re.compile(r"(?<!\d)(?:\d{4}[\s.-]){10}\d{4}(?!\d)")
_FOURTEEN_DIGITS_RE = re.compile(r"(?<!\d)\d{14}(?!\d)")
_THIRTEEN_DIGITS_RE = re.compile(r"(?<!\d)\d{13}(?!\d)")
_ELEVEN_DIGITS_RE = re.compile(r"(?<!\d)\d{11}(?!\d)")
_FORMATTED_CEP_RE = re.compile(r"(?<!\d)\d{5}-\d{3}(?!\d)")
_FORMATTED_PHONE_RE = re.compile(r"(?<!\d)(?:\+55\s*)?\(?\d{2}\)?\s*9?\d{4}-\d{4}(?!\d)")
_UUID_PIX_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[1-5][0-9a-fA-F]{3}-[89abAB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}\b"
)
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_EXACT_COORD_PAIR_RE = re.compile(
    r"(?<![\d.,+-])(?P<a>[-+]?\d{1,3}[.,]\d{4,})\s*(?:[,;/]|\s+)\s*"
    r"(?P<b>[-+]?\d{1,3}[.,]\d{4,})(?![\d.,])"
)
_LABELED_EXACT_COORD_RE = re.compile(
    r"\b(?:lat(?:itude)?|lon(?:gitude)?|lng)(?:\s*[:=]\s*|\s+)[-+]?\d{1,3}[.,]\d{4,}\b",
    re.IGNORECASE,
)
_WKT_GEOM_RE = re.compile(
    r"\b(?:POINT|MULTIPOINT|LINESTRING|MULTILINESTRING|POLYGON|MULTIPOLYGON)"
    r"(?:\s+(?:ZM|Z|M))?\s*(?:\(\s*){1,3}[-+]?\d{1,3}(?:\.\d+)?\s+[-+]?\d{1,3}(?:\.\d+)?",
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
    camel_split = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", raw)
    return re.sub(r"[^a-zA-Z0-9]+", "_", camel_split).strip("_").lower()


def _is_prohibited_key(key: object) -> bool:
    normalized = _normalize_key(key)
    if normalized in _ALLOWED_COMPOSITE_KEYS:
        return False
    if normalized in PROHIBITED_PII_KEYS:
        return True
    tokens = set(normalized.split("_"))
    if tokens & _PROHIBITED_KEY_TOKENS:
        return True
    padded = f"_{normalized}_"
    return any(f"_{phrase}_" in padded for phrase in _PROHIBITED_KEY_PHRASES)


def _has_compact_alnum_cnpj(value: str) -> bool:
    if _LABELED_CNPJ_RE.search(value):
        return True
    for match in _ALNUM_CNPJ_COMPACT_RE.finditer(value):
        token = match.group(0)
        prefix = token[:12]
        if prefix.isdigit() or prefix.isalpha():
            continue
        if _WORD_PLUS_YEAR_RE.fullmatch(token):
            continue
        if any(ch.isdigit() for ch in prefix) and any(ch.isalpha() for ch in prefix):
            return True
    return False


def _matches_labeled_id(pattern: re.Pattern[str], value: str) -> bool:
    for match in pattern.finditer(value):
        marker = (match.group("marker") or "").strip()
        token = match.group("token").strip().rstrip(".,;")
        if not marker and _YEAR_OR_SAFRA_RE.fullmatch(token):
            continue
        return True
    return False


def _has_exact_coord_pair(value: str) -> bool:
    for match in _EXACT_COORD_PAIR_RE.finditer(value):
        try:
            first = Decimal(match.group("a").replace(",", "."))
            second = Decimal(match.group("b").replace(",", "."))
        except InvalidOperation:
            continue
        valid_lat_lon = abs(first) <= 90 and abs(second) <= 180
        valid_lon_lat = abs(second) <= 90 and abs(first) <= 180
        if (valid_lat_lon or valid_lon_lat) and (first < 0 or second < 0):
            return True
    return False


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
    if _FORMATTED_CCIR_RE.search(value) or _matches_labeled_id(_LABELED_CCIR_RE, value):
        return "Possível número de CCIR/INCRA detectado no texto."
    if _FORMATTED_NIRF_CIB_RE.search(value) or _matches_labeled_id(_LABELED_NIRF_CIB_RE, value):
        return "Possível número de NIRF/CIB detectado no texto."
    if _STANDALONE_DAP_RE.search(value) or _matches_labeled_id(_LABELED_CAF_DAP_RE, value):
        return "Possível número de CAF/DAP detectado no texto."
    if _matches_labeled_id(_LABELED_MATRICULA_RE, value):
        return "Possível número de matrícula de imóvel detectado no texto."
    if _NFE_KEY_RE.search(value) or _SPACED_NFE_KEY_RE.search(value):
        return "Sequência de 44 dígitos (possível chave NF-e/NFP-e) detectada no texto."
    if _FORMATTED_CEP_RE.search(value):
        return "Possível CEP formatado detectado no texto."
    if _FORMATTED_PHONE_RE.search(value):
        return "Possível telefone formatado detectado no texto."
    if _FOURTEEN_DIGITS_RE.search(value):
        return "Sequência de 14 dígitos (possível CNPJ/chave) detectada no texto."
    if _has_compact_alnum_cnpj(value):
        return "Possível CNPJ alfanumérico detectado no texto."
    if _THIRTEEN_DIGITS_RE.search(value):
        return "Sequência de 13 dígitos (possível CCIR/código INCRA) detectada no texto."
    if _ELEVEN_DIGITS_RE.search(value):
        return "Sequência de 11 dígitos (possível CPF/NIS/telefone) detectada no texto."
    if _UUID_PIX_RE.search(value):
        return "Possível chave aleatória Pix (UUID) detectada no texto."
    if _EMAIL_RE.search(value):
        return "Possível endereço de e-mail detectado no texto."
    if (
        _WKT_GEOM_RE.search(value)
        or _has_exact_coord_pair(value)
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
            raise ValueError(f"Dado pessoal/fundiário rejeitado pela política Zero-PII: {reason}")
    elif isinstance(value, list | tuple | set | frozenset):
        for item in value:
            _scan_value(item)
    elif isinstance(value, Mapping):
        for key, item in value.items():
            normalized_key = _normalize_key(key)
            if normalized_key in _ALLOWED_BOOLEAN_COMPOSITE_KEYS:
                if not isinstance(item, bool):
                    raise ValueError(
                        f"Campo booleano rejeitado pela política Zero-PII: '{key}' "
                        "aceita exclusivamente True ou False (nunca número ou código)."
                    )
                continue
            if normalized_key in _ALLOWED_OPTIONAL_BOOLEAN_COMPOSITE_KEYS:
                if item is not None and not isinstance(item, bool):
                    raise ValueError(
                        f"Campo booleano rejeitado pela política Zero-PII: '{key}' "
                        "aceita exclusivamente True, False ou None."
                    )
                continue
            if normalized_key in _ALLOWED_INTEGER_COMPOSITE_KEYS:
                min_v, max_v = _ALLOWED_INTEGER_COMPOSITE_KEYS[normalized_key]
                if (
                    isinstance(item, bool)
                    or not isinstance(item, int)
                    or not (min_v <= item <= max_v)
                ):
                    raise ValueError(
                        f"Campo inteiro rejeitado pela política Zero-PII: '{key}' "
                        f"aceita exclusivamente inteiro entre {min_v} e {max_v} "
                        "(nunca booleano ou número de documento)."
                    )
                continue
            if _is_prohibited_key(key):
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
