/**
 * Guarda Zero-PII rural: compõe `../vendor/ecobr/pii-guard.js` com os padrões
 * fundiários e cadastrais de `src/campo_br/core/zero_pii.py`.
 */

import {
  FORBIDDEN_PII_KEYS as ECOBR_FORBIDDEN_KEYS,
  containsPiiValue as ecobrContainsPiiValue,
} from "../vendor/ecobr/pii-guard.js";

export const RURAL_PROHIBITED_KEYS = new Set([
  ...ECOBR_FORBIDDEN_KEYS,
  // Identificadores pessoais/rurais adicionais
  "cei",
  "caepf",
  "ie_produtor",
  "titulo_eleitoral",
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
  "e_mail",
  "nota_produtor",
  "talao_produtor",
  "chave_nfpe",
  "numero_nfpe",
  // Transporte, armazenagem e identificação de carga/romaneio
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
  // Identificação individual animal / trânsito pecuário
  "sisbov",
  "numero_sisbov",
  "codigo_sisbov",
  "brinco",
  "numero_brinco",
  "gta",
  "numero_gta",
  // Guarda estrita anti-receituário agronômico (Lei nº 14.785/2023)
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
  // Identificadores de unidade consumidora / fatura de energia elétrica
  "unidade_consumidora",
  "numero_uc",
  "codigo_uc",
  "codigo_instalacao",
  "numero_instalacao",
  "numero_medidor",
  "conta_luz_pdf",
  "fatura_pdf",
  // Fundiários / cadastrais rurais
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
  "cartorio",
  "registro_imovel",
  "numero_cri",
  "transcricao",
  "comarca_registro",
  "processo_car",
  // Coordenadas exatas e geometrias de propriedade privada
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
]);

const PROHIBITED_KEY_TOKENS = new Set([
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
]);

// Frases compostas bloqueadas (evitam falso positivo em "receita" ou "produto").
const PROHIBITED_KEY_PHRASES = [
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
];

const ALLOWED_BOOLEAN_COMPOSITE_KEYS = new Set([
  "exploracao_proprietario_ou_familia",
  "possui_caf_ativo",
  "possui_car_validado",
  "possui_caf_ativa",
  "possui_cnpj_ou_empresa",
  "aliquota_zero_pis_cofins",
]);

const ALLOWED_OPTIONAL_BOOLEAN_COMPOSITE_KEYS = new Set(["imovel_em_poligono_secas"]);

const ALLOWED_INTEGER_COMPOSITE_KEYS = new Map([["numero_agricultores_caf", [1, 10000]]]);

const ALLOWED_COMPOSITE_KEYS = new Set([
  "centroid_lat",
  "centroid_lon",
  "lat_centroide",
  "lon_centroide",
  "centroide_lat",
  "centroide_lon",
  ...ALLOWED_BOOLEAN_COMPOSITE_KEYS,
  ...ALLOWED_OPTIONAL_BOOLEAN_COMPOSITE_KEYS,
  ...ALLOWED_INTEGER_COMPOSITE_KEYS.keys(),
]);

const UF_PATTERN =
  "(?:AC|AL|AM|AP|BA|CE|DF|ES|GO|MA|MG|MS|MT|PA|PB|PE|PI|PR|RJ|RN|RO|RR|RS|SC|SE|SP|TO)";

const YEAR_OR_SAFRA_RE = /^(?:19|20)\d{2}(?:\/(?:19|20)?\d{2})?$/;
const WORD_PLUS_YEAR_RE = /^[A-Za-z]+(?:19|20)\d{2,}$/;

export const FORMATTED_CAR_RE = new RegExp(
  `\\b${UF_PATTERN}-\\d{7}-(?:[0-9A-Fa-f]{32}|(?:[0-9A-Fa-f]{4}[\\s.-]){7}[0-9A-Fa-f]{4})\\b`,
  "i",
);
const FORMATTED_CNPJ_ALNUM_RE =
  /\b[0-9A-Za-z]{2}\.[0-9A-Za-z]{3}\.[0-9A-Za-z]{3}\/[0-9A-Za-z]{4}-\d{2}\b/;
const LABELED_CNPJ_RE = /\bCNPJ\s*(?:n[°º.]?\s*)?[:#-]?\s*[0-9A-Za-z]{12}\d{2}\b/i;
const ALNUM_CNPJ_COMPACT_RE = /(?<![0-9A-Za-z_-])[0-9A-Za-z]{12}\d{2}(?![0-9A-Za-z_-])/g;
const FORMATTED_CCIR_RE = /\b\d{3}\.\d{3}\.\d{3}\.\d{3}-\d\b|(?<!\d)\d{12}-\d(?!\d)/;
const LABELED_CCIR_RE =
  /\bCCIR\s*(?<marker>n[°º.]?\s*|[:#-]\s*)?(?<token>(?=[\d./-]*\d)\d[\d./-]{3,18})\b/gi;
const FORMATTED_NIRF_CIB_RE = /\b\d\.\d{3}\.\d{3}-\d\b/;
const LABELED_NIRF_CIB_RE =
  /\b(?:NIRF|CIB)\s*(?<marker>n[°º.]?\s*|[:#-]\s*)?(?<token>(?=[0-9A-Za-z./-]*\d)[0-9A-Za-z][0-9A-Za-z./-]{3,14})\b/gi;
const LABELED_CAF_DAP_RE =
  /\b(?:CAF|DAP|UFPA)\s*(?<marker>n[°º.]?\s*|[:#/-]\s*)?(?<token>(?=[A-Z0-9./-]*\d)[A-Z0-9][A-Z0-9./-]{3,28})\b/gi;
export const STANDALONE_DAP_RE = /\b(?:SDW|DFA|DFV|MDA)\d{8,14}[A-Z0-9-]{0,6}\b/i;
const LABELED_MATRICULA_RE =
  /\bmatr[ií]cula\s*(?:do\s+im[oó]vel\s*)?(?<marker>n[°º.]?\s*|[:#-]\s*)?(?<token>(?=[\d.-]*\d)\d[\d.-]{1,12})\b/gi;
const SPACED_NFE_KEY_RE = /(?<!\d)(?:\d{4}[\s.-]){10}\d{4}(?!\d)/;
const THIRTEEN_DIGITS_RE = /(?<!\d)\d{13}(?!\d)/;
const EXACT_COORD_PAIR_RE =
  /(?<![\d.,+-])(?<a>[-+]?\d{1,3}[.,]\d{4,})\s*(?:[,;/]|\s+)\s*(?<b>[-+]?\d{1,3}[.,]\d{4,})(?![\d.,])/g;
const LABELED_EXACT_COORD_RE =
  /\b(?:lat(?:itude)?|lon(?:gitude)?|lng)(?:\s*[:=]\s*|\s+)[-+]?\d{1,3}[.,]\d{4,}\b/i;
const WKT_GEOM_RE =
  /\b(?:POINT|MULTIPOINT|LINESTRING|MULTILINESTRING|POLYGON|MULTIPOLYGON)(?:\s+(?:ZM|Z|M))?\s*(?:\(\s*){1,3}[-+]?\d{1,3}(?:\.\d+)?\s+[-+]?\d{1,3}(?:\.\d+)?/i;
const DMS_COORD_RE =
  /\d{1,3}\s*°\s*\d{1,2}\s*['\u2032]\s*\d{1,2}(?:[.,]\d+)?\s*["\u2033]\s*[NSEWO]/i;
const UTM_COORD_RE = /\b\d{1,2}[C-HJ-NP-X]\s+\d{6}(?:[.,]\d+)?\s+\d{7}(?:[.,]\d+)?\b/;

function normalizeKey(key) {
  return String(key ?? "")
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/([a-z0-9])([A-Z])/g, "$1_$2")
    .replace(/[^a-zA-Z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "")
    .toLowerCase();
}

function isProhibitedKey(key) {
  const norm = normalizeKey(key);
  if (ALLOWED_COMPOSITE_KEYS.has(norm)) return false;
  if (RURAL_PROHIBITED_KEYS.has(norm)) return true;
  if (norm.split("_").some((tok) => PROHIBITED_KEY_TOKENS.has(tok))) return true;
  const padded = `_${norm}_`;
  return PROHIBITED_KEY_PHRASES.some((phrase) => padded.includes(`_${phrase}_`));
}

function matchesLabeledId(regex, value) {
  regex.lastIndex = 0;
  let match;
  while ((match = regex.exec(value)) !== null) {
    const marker = (match.groups?.marker ?? "").trim();
    const token = (match.groups?.token ?? "").trim().replace(/[.,;]+$/, "");
    if (!marker && YEAR_OR_SAFRA_RE.test(token)) continue;
    return true;
  }
  return false;
}

function hasCompactAlnumCnpj(value) {
  if (LABELED_CNPJ_RE.test(value)) return true;
  ALNUM_CNPJ_COMPACT_RE.lastIndex = 0;
  let match;
  while ((match = ALNUM_CNPJ_COMPACT_RE.exec(value)) !== null) {
    const token = match[0];
    const prefix = token.slice(0, 12);
    if (/^\d+$/.test(prefix) || /^[A-Za-z]+$/.test(prefix)) continue;
    if (WORD_PLUS_YEAR_RE.test(token)) continue;
    if (/\d/.test(prefix) && /[A-Za-z]/.test(prefix)) return true;
  }
  return false;
}

function hasExactCoordPair(value) {
  EXACT_COORD_PAIR_RE.lastIndex = 0;
  let match;
  while ((match = EXACT_COORD_PAIR_RE.exec(value)) !== null) {
    const a = Number(match.groups.a.replace(",", "."));
    const b = Number(match.groups.b.replace(",", "."));
    if (!Number.isFinite(a) || !Number.isFinite(b)) continue;
    const validLatLon = Math.abs(a) <= 90 && Math.abs(b) <= 180;
    const validLonLat = Math.abs(b) <= 90 && Math.abs(a) <= 180;
    if ((validLatLon || validLonLat) && (a < 0 || b < 0)) {
      return true;
    }
  }
  return false;
}

export function detectRuralPiiInString(value) {
  const str = String(value ?? "");
  if (!str) return null;
  if (FORMATTED_CAR_RE.test(str)) {
    return "Possível código de recibo do CAR detectado no texto.";
  }
  if (FORMATTED_CNPJ_ALNUM_RE.test(str)) {
    return "Possível CNPJ formatado detectado no texto.";
  }
  if (FORMATTED_CCIR_RE.test(str) || matchesLabeledId(LABELED_CCIR_RE, str)) {
    return "Possível número de CCIR/INCRA detectado no texto.";
  }
  if (FORMATTED_NIRF_CIB_RE.test(str) || matchesLabeledId(LABELED_NIRF_CIB_RE, str)) {
    return "Possível número de NIRF/CIB detectado no texto.";
  }
  if (STANDALONE_DAP_RE.test(str) || matchesLabeledId(LABELED_CAF_DAP_RE, str)) {
    return "Possível número de CAF/DAP detectado no texto.";
  }
  if (matchesLabeledId(LABELED_MATRICULA_RE, str)) {
    return "Possível número de matrícula de imóvel detectado no texto.";
  }
  if (SPACED_NFE_KEY_RE.test(str)) {
    return "Sequência de 44 dígitos (possível chave NF-e/NFP-e) detectada no texto.";
  }
  if (hasCompactAlnumCnpj(str)) {
    return "Possível CNPJ alfanumérico detectado no texto.";
  }
  if (THIRTEEN_DIGITS_RE.test(str)) {
    return "Sequência de 13 dígitos (possível CCIR/código INCRA) detectada no texto.";
  }
  const baseHit = ecobrContainsPiiValue(str);
  if (baseHit) {
    return baseHit;
  }
  if (
    WKT_GEOM_RE.test(str) ||
    hasExactCoordPair(str) ||
    LABELED_EXACT_COORD_RE.test(str) ||
    DMS_COORD_RE.test(str) ||
    UTM_COORD_RE.test(str)
  ) {
    return "Possíveis coordenadas exatas de propriedade privada detectadas no texto.";
  }
  return null;
}

export function containsRuralPii(value, seen = new Set()) {
  if (value === null || value === undefined) return null;
  if (typeof value === "string") return detectRuralPiiInString(value);
  if (typeof value === "bigint") return detectRuralPiiInString(value.toString());
  if (typeof value === "number") {
    return Number.isInteger(value) ? detectRuralPiiInString(String(value)) : null;
  }
  if (typeof value !== "object") return null;
  if (seen.has(value)) return null;
  seen.add(value);
  if (Array.isArray(value)) {
    for (const item of value) {
      const hit = containsRuralPii(item, seen);
      if (hit) return hit;
    }
    return null;
  }
  for (const [key, item] of Object.entries(value)) {
    const norm = normalizeKey(key);
    if (ALLOWED_BOOLEAN_COMPOSITE_KEYS.has(norm)) {
      if (typeof item !== "boolean") {
        return `Campo booleano '${key}' aceita apenas true ou false (nunca número ou código).`;
      }
      continue;
    }
    if (ALLOWED_OPTIONAL_BOOLEAN_COMPOSITE_KEYS.has(norm)) {
      if (item !== null && item !== undefined && typeof item !== "boolean") {
        return `Campo booleano '${key}' aceita apenas true, false ou null.`;
      }
      continue;
    }
    if (ALLOWED_INTEGER_COMPOSITE_KEYS.has(norm)) {
      const [minV, maxV] = ALLOWED_INTEGER_COMPOSITE_KEYS.get(norm);
      if (typeof item !== "number" || !Number.isInteger(item) || item < minV || item > maxV) {
        return `Campo inteiro '${key}' aceita apenas contagem inteira entre ${minV} e ${maxV} (nunca código de documento).`;
      }
      continue;
    }
    if (isProhibitedKey(key)) {
      return `Campo identificador '${key}' não é permitido sem cadastro pessoal (CPF, CNPJ, CAR, CCIR, NIRF/CIB, CAF/DAP, matrícula ou GPS exato).`;
    }
    const nested = containsRuralPii(item, seen);
    if (nested) return nested;
  }
  return null;
}

export function assertNoRuralPii(value, context = "") {
  const hit = containsRuralPii(value);
  if (hit) {
    throw new Error(context ? `${context}: ${hit}` : hit);
  }
}
