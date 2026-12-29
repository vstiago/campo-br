// @ts-check
/**
 * Normalização textual PT-BR, seleção versionada de parâmetros por data ISO
 * e exponenciação decimal exata com BigInt (`ROUND_HALF_UP`).
 */

import { divHalfUpBigInt } from "./decimal-math.js";

const ISO_DATE_RE = /^(\d{4})-(\d{2})-(\d{2})$/;

/**
 * Remove diacríticos (NFKD), colapsa espaços e converte para maiúsculas ou minúsculas.
 * @param {unknown} value
 * @param {{ caseMode?: "upper" | "lower" }} [options]
 * @returns {string}
 */
export function foldText(value, { caseMode = "upper" } = {}) {
  if (caseMode !== "upper" && caseMode !== "lower") {
    throw new RangeError(`'caseMode' inválido: '${caseMode}'. Use 'upper' ou 'lower'.`);
  }
  const clean = String(value ?? "")
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/\s+/g, " ")
    .trim();
  return caseMode === "lower" ? clean.toLowerCase() : clean.toUpperCase();
}

/**
 * Alias de `foldText(value, { caseMode: "lower" })` para buscas case/acento-insensíveis.
 * @param {unknown} value
 * @returns {string}
 */
export function normalizeText(value) {
  return foldText(value, { caseMode: "lower" });
}

/**
 * Valida data ISO estrita `YYYY-MM-DD` (incluindo validade de calendário).
 * @param {string} raw
 * @param {string} [label]
 * @returns {string}
 */
function assertStrictIsoDate(raw, label = "referenceDateIso") {
  if (typeof raw !== "string") {
    throw new TypeError(`'${label}' deve ser string no formato YYYY-MM-DD.`);
  }
  const trimmed = raw.trim();
  const match = ISO_DATE_RE.exec(trimmed);
  if (!match) {
    throw new Error(`'${label}' inválida: '${raw}'. Use o formato YYYY-MM-DD.`);
  }
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const dt = new Date(Date.UTC(year, month - 1, day));
  if (
    dt.getUTCFullYear() !== year ||
    dt.getUTCMonth() + 1 !== month ||
    dt.getUTCDate() !== day
  ) {
    throw new Error(`'${label}' inexistente no calendário: '${raw}'.`);
  }
  return trimmed;
}

/**
 * Seleciona a tabela normativa vigente em `referenceDateIso`.
 * Suporta tanto `{ versions: [...] }` (campo-br/mei-br/direitos-br) quanto
 * `{ parametros: { ... }, default_competencia }` (saude-br/estudante-br).
 * @param {any} bundle
 * @param {string | null | undefined} [referenceDateIso]
 * @returns {any}
 */
export function selectParamsByDate(bundle, referenceDateIso) {
  if (!bundle || typeof bundle !== "object") {
    throw new TypeError("Bundle de parâmetros inválido.");
  }

  /** @type {any[]} */
  let entries = [];
  if (Array.isArray(bundle.versions)) {
    entries = bundle.versions.slice();
  } else if (bundle.parametros && typeof bundle.parametros === "object") {
    if (
      (referenceDateIso === null || referenceDateIso === undefined || referenceDateIso === "") &&
      typeof bundle.default_competencia === "string" &&
      Object.hasOwn(bundle.parametros, bundle.default_competencia)
    ) {
      return bundle.parametros[bundle.default_competencia];
    }
    entries = Object.values(bundle.parametros);
  } else {
    throw new Error("Bundle de parâmetros sem 'versions' ou 'parametros'.");
  }

  if (entries.length === 0) {
    throw new Error("Bundle de parâmetros não possui versões disponíveis.");
  }

  entries.sort((a, b) => {
    const da = String(a?.meta?.effective_from ?? "");
    const db = String(b?.meta?.effective_from ?? "");
    if (da < db) return -1;
    if (da > db) return 1;
    return 0;
  });

  if (referenceDateIso === null || referenceDateIso === undefined || referenceDateIso === "") {
    return entries[entries.length - 1];
  }

  const refIso = assertStrictIsoDate(referenceDateIso, "referenceDateIso");
  let selected = entries[0];
  for (const candidate of entries) {
    const eff = candidate?.meta?.effective_from;
    if (typeof eff === "string" && ISO_DATE_RE.test(eff) && eff <= refIso) {
      selected = candidate;
    }
  }
  return selected;
}

/**
 * Exponenciação exata em BigInt escalado (`scaleDigits` casas decimais) usando
 * exponenciação rápida e arredondamento `ROUND_HALF_UP` a cada multiplicação.
 * @param {bigint} baseScaled
 * @param {number} expInt
 * @param {number} scaleDigits
 * @returns {bigint}
 */
export function powScaledBigInt(baseScaled, expInt, scaleDigits) {
  if (typeof baseScaled !== "bigint") {
    throw new TypeError("'baseScaled' deve ser bigint.");
  }
  if (typeof expInt !== "number" || !Number.isSafeInteger(expInt) || expInt < 0) {
    throw new RangeError("'expInt' deve ser inteiro não negativo seguro.");
  }
  if (typeof scaleDigits !== "number" || !Number.isSafeInteger(scaleDigits) || scaleDigits < 0) {
    throw new RangeError("'scaleDigits' deve ser inteiro não negativo seguro.");
  }
  const scaleFactor = 10n ** BigInt(scaleDigits);
  let result = scaleFactor;
  let base = baseScaled;
  let exp = expInt;
  while (exp > 0) {
    if ((exp & 1) === 1) {
      result = scaleDigits > 0 ? divHalfUpBigInt(result * base, scaleFactor) : result * base;
    }
    exp = Math.floor(exp / 2);
    if (exp > 0) {
      base = scaleDigits > 0 ? divHalfUpBigInt(base * base, scaleFactor) : base * base;
    }
  }
  return result;
}
