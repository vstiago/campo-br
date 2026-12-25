/**
 * Aritmética decimal e racional exata com BigInt (zero ponto flutuante IEEE-754).
 * Camada construída sobre `../vendor/ecobr/decimal-math.js` para paridade exata
 * com `decimal.Decimal` (`ROUND_HALF_UP`) do Python.
 */

import {
  compareDecimal,
  divHalfUpBigInt,
  formatBrlFromCents,
  formatBrlStr,
  fromCents,
  fromScaled,
  mulDecimalHalfUp,
  parseDecimalParts,
  toCents,
  toScaled,
} from "../vendor/ecobr/decimal-math.js";

export {
  compareDecimal,
  divHalfUpBigInt,
  formatBrlFromCents,
  formatBrlStr,
  fromCents,
  fromScaled,
  mulDecimalHalfUp,
  parseDecimalParts,
  toCents,
  toScaled,
};

export const CALC_SCALE = 40;
const CALC_BASE = 10n ** BigInt(CALC_SCALE);

export const AVISO_LEGAL_CAMPO =
  "Resultado informativo e educacional baseado exclusivamente na legislação federal vigente, " +
  "nos dados públicos oficiais compilados e nos parâmetros anônimos informados. " +
  "Não substitui orientação de engenheiro agrônomo (nem Receita Agronômica ou laudo PROAGRO), " +
  "contador rural, assistência técnica e extensão rural (EMATER/ATER) ou análise de instituição " +
  "financeira. Em emergências climáticas ou desastres, acione a Defesa Civil (199), " +
  "Bombeiros (193) ou SAMU (192).";

function gcdBigInt(a, b) {
  let x = a < 0n ? -a : a;
  let y = b < 0n ? -b : b;
  while (y !== 0n) {
    const t = x % y;
    x = y;
    y = t;
  }
  return x === 0n ? 1n : x;
}

function normRat(n, d) {
  if (d === 0n) {
    throw new Error("Divisão por zero em aritmética decimal exata.");
  }
  if (n === 0n) {
    return { n: 0n, d: 1n };
  }
  let num = n;
  let den = d;
  if (den < 0n) {
    num = -num;
    den = -den;
  }
  const g = gcdBigInt(num, den);
  return { n: num / g, d: den / g };
}

/**
 * Converte string/int/bigint/racional para racional exato `{ n: BigInt, d: BigInt }`.
 * Rejeita `number` não-inteiro para evitar contaminação por IEEE-754.
 */
export function rat(raw) {
  if (raw !== null && typeof raw === "object" && typeof raw.n === "bigint" && typeof raw.d === "bigint") {
    return normRat(raw.n, raw.d);
  }
  if (typeof raw === "bigint") {
    return { n: raw, d: 1n };
  }
  if (typeof raw === "number") {
    if (!Number.isFinite(raw)) {
      throw new Error(`Valor numérico inválido: ${raw}.`);
    }
    if (!Number.isInteger(raw)) {
      throw new Error(`Float IEEE-754 não permitido em cálculo exato: ${raw}. Informe string decimal.`);
    }
    return { n: BigInt(raw), d: 1n };
  }
  if (raw === null || raw === undefined || raw === "") {
    return { n: 0n, d: 1n };
  }
  const { intVal, scale } = parseDecimalParts(raw);
  return normRat(intVal, 10n ** BigInt(scale));
}

export const R_ZERO = Object.freeze({ n: 0n, d: 1n });
export const R_ONE = Object.freeze({ n: 1n, d: 1n });
export const R_CEM = Object.freeze({ n: 100n, d: 1n });
export const R_DOZE = Object.freeze({ n: 12n, d: 1n });

export function rAdd(a, b) {
  const x = rat(a);
  const y = rat(b);
  return normRat(x.n * y.d + y.n * x.d, x.d * y.d);
}

export function rSub(a, b) {
  const x = rat(a);
  const y = rat(b);
  return normRat(x.n * y.d - y.n * x.d, x.d * y.d);
}

export function rMul(a, b) {
  const x = rat(a);
  const y = rat(b);
  return normRat(x.n * y.n, x.d * y.d);
}

export function rDiv(a, b) {
  const x = rat(a);
  const y = rat(b);
  if (y.n === 0n) {
    throw new Error("Divisão por zero em aritmética decimal exata.");
  }
  return normRat(x.n * y.d, x.d * y.n);
}

export function rNeg(a) {
  const x = rat(a);
  return { n: -x.n, d: x.d };
}

export function rAbs(a) {
  const x = rat(a);
  return { n: x.n < 0n ? -x.n : x.n, d: x.d };
}

export function rCmp(a, b) {
  const x = rat(a);
  const y = rat(b);
  const lhs = x.n * y.d;
  const rhs = y.n * x.d;
  if (lhs < rhs) return -1;
  if (lhs > rhs) return 1;
  return 0;
}

export function rMax(a, b) {
  return rCmp(a, b) >= 0 ? rat(a) : rat(b);
}

export function rMin(a, b) {
  return rCmp(a, b) <= 0 ? rat(a) : rat(b);
}

/**
 * Arredonda um racional exato com ROUND_HALF_UP para `places` casas decimais,
 * retornando o inteiro BigInt escalado por `10^places`.
 */
export function rToScaled(value, places = 2) {
  const x = rat(value);
  const factor = 10n ** BigInt(places);
  return divHalfUpBigInt(x.n * factor, x.d);
}

/**
 * Retorna string ASCII fixa com exatamente `places` casas decimais (ROUND_HALF_UP).
 */
export function rFixed(value, places = 2) {
  return fromScaled(rToScaled(value, places), places);
}

export function rQuantize(value, places = 2) {
  const scaled = rToScaled(value, places);
  return normRat(scaled, 10n ** BigInt(places));
}

export function rCents(value) {
  return rToScaled(value, 2);
}

export function rFromCents(cents) {
  return normRat(BigInt(cents), 100n);
}

export function rFormatBrl(value) {
  return formatBrlFromCents(rCents(value));
}

/**
 * Formata um racional exato ou string decimal em pt-BR (vírgula decimal, sem notação científica).
 */
export function formatDecBr(value, places = null) {
  if (places !== null) {
    return rFixed(value, places).replace(".", ",");
  }
  const s = typeof value === "string" ? value.trim() : rToPlainString(value);
  return s.replace(".", ",");
}

/**
 * Converte um racional com denominador potência de 10 (ou string) em string decimal exata.
 */
export function rToPlainString(value, fallbackPlaces = 4) {
  if (typeof value === "string") {
    const parts = parseDecimalParts(value);
    return fromScaled(parts.intVal, parts.scale);
  }
  const x = rat(value);
  if (x.n === 0n) return "0";
  let den = x.d;
  let twos = 0;
  let fives = 0;
  while (den % 2n === 0n) {
    den /= 2n;
    twos += 1;
  }
  while (den % 5n === 0n) {
    den /= 5n;
    fives += 1;
  }
  if (den === 1n) {
    const scale = Math.max(twos, fives);
    return fromScaled(rToScaled(x, scale), scale);
  }
  return rFixed(x, fallbackPlaces);
}

/**
 * Formata string decimal ASCII "1.63" -> "1,63" ou racional -> pt-BR.
 */
export function fmtPctBr(value, places = null) {
  return formatDecBr(value, places);
}

/**
 * Formata data ISO "YYYY-MM-DD" para "DD/MM/YYYY".
 */
export function formatDateBr(isoDate) {
  if (!isoDate) return "";
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(isoDate).trim());
  if (!match) return String(isoDate);
  return `${match[3]}/${match[2]}/${match[1]}`;
}

/**
 * Normaliza texto para comparação sem acentos, minúsculo e sem espaços extras.
 */
export function normalizeText(value) {
  return String(value ?? "")
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .trim()
    .replace(/\s+/g, " ");
}

/**
 * Calcula `base^exp` com `base` escalado em `CALC_BASE` (10^40), retornando valor escalado em `CALC_BASE`.
 */
export function powScaledBigInt(baseScaled, exp) {
  let result = CALC_BASE;
  let b = BigInt(baseScaled);
  let e = Math.trunc(Number(exp));
  while (e > 0) {
    if (e & 1) {
      result = divHalfUpBigInt(result * b, CALC_BASE);
    }
    e >>= 1;
    if (e > 0) {
      b = divHalfUpBigInt(b * b, CALC_BASE);
    }
  }
  return result;
}

/**
 * Raiz 12ª inteira exata de `target >= 0` usando Newton-Raphson em BigInt puro.
 * Retorna o maior inteiro `r` tal que `r^12 <= target`, refinado até convergência exata.
 */
function nthRootFloorBigInt(target, n) {
  if (target <= 0n) return 0n;
  if (target === 1n) return 1n;
  const nBig = BigInt(n);
  const nm1 = nBig - 1n;
  const bitLen = BigInt(target.toString(2).length);
  let x = 1n << ((bitLen + nBig - 1n) / nBig);
  while (true) {
    const xPow = x ** nm1;
    const next = (nm1 * x + target / xPow) / nBig;
    if (next >= x) {
      return x;
    }
    x = next;
  }
}

/**
 * Converte taxa anual efetiva (% a.a.) em taxa mensal efetiva decimal unitária:
 * `i_m = (1 + i_a)^(1/12) - 1`
 * Implementada em BigInt puro com 40 dígitos decimais (zero float / Math.pow).
 */
export function taxaAnualParaMensalEfetivaScaled(taxaAnualPct) {
  const ta = rat(taxaAnualPct);
  if (rCmp(ta, R_ZERO) <= 0) {
    return 0n;
  }
  // 1 + i_a = (100 + ta) / 100
  const onePlusIa = rAdd(R_ONE, rDiv(ta, R_CEM));
  const scaled12 = CALC_BASE ** 12n;
  const target = divHalfUpBigInt(onePlusIa.n * scaled12, onePlusIa.d);
  const root = nthRootFloorBigInt(target, 12);
  // Verifica se root + 1 fica mais próximo (arredondamento ROUND_HALF_UP do último bit)
  const r0Diff = target - root ** 12n;
  const r1Diff = (root + 1n) ** 12n - target;
  const best = r1Diff <= r0Diff ? root + 1n : root;
  return best - CALC_BASE;
}

/**
 * Retorna `i_m` como racional exato `{ n, d }` com escala 10^40.
 */
export function taxaAnualParaMensalEfetiva(taxaAnualPct) {
  const scaled = taxaAnualParaMensalEfetivaScaled(taxaAnualPct);
  return normRat(scaled, CALC_BASE);
}

/**
 * Retorna `CALC_BASE` para cálculos de amortização de alta precisão.
 */
export function getCalcBase() {
  return CALC_BASE;
}

/**
 * Carrega a versão normativa desejada do objeto `params.json` exportado.
 * Aceita `"2026-12"`, `"2027-01"`, data `"YYYY-MM-DD"` ou `null`/`undefined` (mais recente).
 */
export function selectParamsVersion(paramsPayload, versionOrDate = null) {
  const versions = Array.isArray(paramsPayload?.versions) ? paramsPayload.versions : [];
  if (versions.length === 0) {
    throw new Error("Payload de parâmetros inválido ou vazio.");
  }
  const sorted = [...versions].sort((a, b) =>
    String(a.meta.effective_from).localeCompare(String(b.meta.effective_from)),
  );
  if (!versionOrDate) {
    return sorted[sorted.length - 1];
  }
  const token = String(versionOrDate).trim();
  const exact = sorted.find((v) => v.meta.version === token);
  if (exact) return exact;
  if (/^\d{4}-\d{2}-\d{2}$/.test(token)) {
    const eligible = sorted.filter((v) => String(v.meta.effective_from) <= token);
    if (eligible.length > 0) return eligible[eligible.length - 1];
    throw new Error(`Nenhuma versão de parâmetros vigente para a data ${token}.`);
  }
  throw new Error(`Versão normativa desconhecida: '${token}'.`);
}
