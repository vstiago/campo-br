// @ts-check
/**
 * Aritmética decimal exata com BigInt (zero ponto flutuante IEEE-754).
 * Equivalente a `decimal.Decimal` com `ROUND_HALF_UP` no Python.
 */

/**
 * @typedef {object} DecimalParts
 * @property {bigint} intVal
 * @property {number} scale
 */

/**
 * @typedef {string | number | bigint | null | undefined} DecimalInput
 */

/**
 * @param {DecimalInput} raw
 * @returns {DecimalParts}
 */
export function parseDecimalParts(raw) {
  if (raw === null || raw === undefined || raw === "") {
    return { intVal: 0n, scale: 0 };
  }
  let str = String(raw).trim();
  if (!str) {
    return { intVal: 0n, scale: 0 };
  }
  if (str.includes(",") && !str.includes(".")) {
    str = str.replace(",", ".");
  } else if (str.includes(",") && str.includes(".")) {
    str = str.replace(/\./g, "").replace(",", ".");
  }
  const match = /^([+-])?(?:(\d+)(?:\.(\d*))?|\.(\d+))$/.exec(str);
  if (!match) {
    throw new Error(`Valor decimal inválido: '${raw}'.`);
  }
  const sign = match[1] === "-" ? -1n : 1n;
  const intPart = match[2] ?? "0";
  const fracPart = match[3] ?? match[4] ?? "";
  const combined = (intPart + fracPart).replace(/^0+(?=\d)/, "") || "0";
  return {
    intVal: sign * BigInt(combined),
    scale: fracPart.length,
  };
}

/**
 * @param {bigint} numerator
 * @param {bigint} denominator
 * @returns {bigint}
 */
export function divHalfUpBigInt(numerator, denominator) {
  if (denominator <= 0n) {
    throw new Error("Divisor deve ser positivo.");
  }
  if (numerator === 0n) {
    return 0n;
  }
  const negative = numerator < 0n;
  const absNum = negative ? -numerator : numerator;
  const q = absNum / denominator;
  const r = absNum % denominator;
  const rounded = r * 2n >= denominator ? q + 1n : q;
  return negative ? -rounded : rounded;
}

/**
 * @param {DecimalInput} raw
 * @param {number} targetScale
 * @returns {bigint}
 */
export function toScaled(raw, targetScale) {
  const { intVal, scale } = parseDecimalParts(raw);
  if (scale === targetScale) {
    return intVal;
  }
  if (scale < targetScale) {
    return intVal * 10n ** BigInt(targetScale - scale);
  }
  return divHalfUpBigInt(intVal, 10n ** BigInt(scale - targetScale));
}

/**
 * @param {DecimalInput} raw
 * @returns {bigint}
 */
export function toCents(raw) {
  return toScaled(raw, 2);
}

/**
 * @param {bigint} scaledVal
 * @param {number} [scale=2]
 * @returns {string}
 */
export function fromScaled(scaledVal, scale = 2) {
  const negative = scaledVal < 0n;
  const absVal = negative ? -scaledVal : scaledVal;
  const str = absVal.toString().padStart(scale + 1, "0");
  const intPart = str.slice(0, str.length - scale) || "0";
  const fracPart = scale > 0 ? str.slice(str.length - scale) : "";
  const prefix = negative ? "-" : "";
  return scale > 0 ? `${prefix}${intPart}.${fracPart}` : `${prefix}${intPart}`;
}

/**
 * @param {bigint} cents
 * @returns {string}
 */
export function fromCents(cents) {
  return fromScaled(cents, 2);
}

/**
 * @param {bigint} cents
 * @returns {string}
 */
export function centsToFixed(cents) {
  return fromScaled(cents, 2);
}

/**
 * @param {DecimalInput} rawA
 * @param {DecimalInput} rawB
 * @param {number} [resultScale=2]
 * @returns {bigint}
 */
export function mulDecimalHalfUp(rawA, rawB, resultScale = 2) {
  const a = parseDecimalParts(rawA);
  const b = parseDecimalParts(rawB);
  const totalScale = a.scale + b.scale;
  const prod = a.intVal * b.intVal;
  if (totalScale === resultScale) return prod;
  if (totalScale < resultScale) {
    return prod * 10n ** BigInt(resultScale - totalScale);
  }
  return divHalfUpBigInt(prod, 10n ** BigInt(totalScale - resultScale));
}

/**
 * @param {DecimalInput} rawA
 * @param {DecimalInput} rawB
 * @returns {-1 | 0 | 1}
 */
export function compareDecimal(rawA, rawB) {
  const a = parseDecimalParts(rawA);
  const b = parseDecimalParts(rawB);
  const maxScale = Math.max(a.scale, b.scale);
  const va = a.intVal * 10n ** BigInt(maxScale - a.scale);
  const vb = b.intVal * 10n ** BigInt(maxScale - b.scale);
  if (va < vb) return -1;
  if (va > vb) return 1;
  return 0;
}

/**
 * @param {bigint} cents
 * @returns {string}
 */
export function formatBrlFromCents(cents) {
  const negative = cents < 0n;
  const absVal = negative ? -cents : cents;
  const str = absVal.toString().padStart(3, "0");
  const rawInt = str.slice(0, str.length - 2) || "0";
  const fracPart = str.slice(str.length - 2);
  const groupedInt = rawInt.replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  const prefix = negative ? "-" : "";
  return `R$ ${prefix}${groupedInt},${fracPart}`;
}

/**
 * @param {DecimalInput} decimalStr
 * @returns {string}
 */
export function formatBrlStr(decimalStr) {
  return formatBrlFromCents(toCents(decimalStr));
}

/**
 * @param {bigint} totalCents
 * @param {number | string} numMembers
 * @returns {bigint}
 */
export function perCapitaCents(totalCents, numMembers) {
  const n = BigInt(Math.max(1, Math.trunc(Number(numMembers) || 1)));
  return divHalfUpBigInt(totalCents, n);
}

/**
 * @param {bigint} totalCents
 * @param {number | string} numMembers
 * @param {bigint} limitCents
 * @returns {boolean}
 */
export function withinPerCapitaLimit(totalCents, numMembers, limitCents) {
  const n = BigInt(Math.max(1, Math.trunc(Number(numMembers) || 1)));
  return totalCents <= limitCents * n;
}
