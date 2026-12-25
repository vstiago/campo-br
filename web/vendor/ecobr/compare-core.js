// @ts-check
/**
 * Comparador exato de cenários (Cenário A × Cenário B) usando BigInt sem perda de centavos.
 */

import { centsToFixed, divHalfUpBigInt, formatBrlFromCents, toCents } from "./decimal-math.js";

/** @typedef {"money" | "pct" | "int"} MetricKind */
/** @typedef {"higher" | "lower" | "neutral"} MetricDirection */
/** @typedef {"good" | "warn" | "neutral"} CompareTone */

/**
 * @typedef {object} ScenarioMetricInput
 * @property {string} [key]
 * @property {string} [label]
 * @property {MetricKind} [kind]
 * @property {MetricDirection} [better]
 * @property {bigint} [rawCents]
 * @property {string | number | bigint} [value]
 * @property {string} [formatted]
 */

/**
 * @typedef {object} ScenarioMetric
 * @property {string} key
 * @property {string} label
 * @property {MetricKind} kind
 * @property {MetricDirection} better
 * @property {bigint} rawCents
 * @property {string} formatted
 */

/**
 * @typedef {object} ScenarioSnapshot
 * @property {string} id
 * @property {string} label
 * @property {string} summary
 * @property {ScenarioMetric[]} metrics
 */

/**
 * @typedef {object} CompareRow
 * @property {string} key
 * @property {string} label
 * @property {string} valueAFormatted
 * @property {string} valueBFormatted
 * @property {bigint} deltaCents
 * @property {string} deltaFormatted
 * @property {string} pctFormatted
 * @property {CompareTone} tone
 */

/**
 * @typedef {object} CompareResult
 * @property {number} metricsCount
 * @property {CompareRow[]} rows
 */

/**
 * @param {ScenarioMetricInput | null | undefined} metric
 * @returns {bigint}
 */
function toMetricCents(metric) {
  if (typeof metric?.rawCents === "bigint") {
    return metric.rawCents;
  }
  const kind = metric?.kind || "money";
  if (kind === "int") {
    const n = Math.trunc(Number(metric?.value ?? 0));
    return BigInt(Number.isFinite(n) ? n : 0);
  }
  try {
    return toCents(metric?.value ?? "0");
  } catch {
    return 0n;
  }
}

/**
 * @param {bigint} cents
 * @param {MetricKind} kind
 * @returns {string}
 */
function formatMetricValue(cents, kind) {
  if (kind === "money") return formatBrlFromCents(cents);
  if (kind === "pct") return `${centsToFixed(cents).replace(".", ",")}%`;
  return cents.toString();
}

/**
 * @param {{ id?: string, label?: string, summary?: string, metrics?: ScenarioMetricInput[] }} [input]
 * @returns {ScenarioSnapshot}
 */
export function createScenarioSnapshot({ id = "", label = "", summary = "", metrics = [] } = {}) {
  const normalized = (Array.isArray(metrics) ? metrics : []).map((m) => {
    const kind = /** @type {MetricKind} */ (m?.kind || "money");
    const rawCents = toMetricCents(m);
    return {
      key: String(m?.key || ""),
      label: String(m?.label || m?.key || ""),
      kind,
      better: /** @type {MetricDirection} */ (m?.better || "neutral"),
      rawCents,
      formatted: m?.formatted || formatMetricValue(rawCents, kind),
    };
  });
  return { id, label, summary, metrics: normalized };
}

/**
 * @param {ScenarioSnapshot | { metrics?: ScenarioMetricInput[] } | null | undefined} scenarioA
 * @param {ScenarioSnapshot | { metrics?: ScenarioMetricInput[] } | null | undefined} scenarioB
 * @returns {CompareResult}
 */
export function compareScenarios(scenarioA, scenarioB) {
  /** @type {readonly ScenarioMetricInput[]} */
  const metricsA = Array.isArray(scenarioA?.metrics) ? scenarioA.metrics : [];
  /** @type {readonly ScenarioMetricInput[]} */
  const metricsB = Array.isArray(scenarioB?.metrics) ? scenarioB.metrics : [];
  /** @type {Map<string | undefined, ScenarioMetricInput>} */
  const mapB = new Map(metricsB.map((m) => [m.key, m]));
  /** @type {CompareRow[]} */
  const rows = [];

  for (const rawA of metricsA) {
    const rawB = mapB.get(rawA.key);
    if (!rawB) continue;

    const kind = /** @type {MetricKind} */ (rawA.kind || "money");
    const kindB = /** @type {MetricKind} */ (rawB.kind || "money");
    if (kind !== kindB) continue;
    const cA = toMetricCents(rawA);
    const cB = toMetricCents(rawB);
    const delta = cB - cA;
    const absDelta = delta < 0n ? -delta : delta;
    const sign = delta > 0n ? "+" : delta < 0n ? "-" : "";

    let deltaFormatted = "Sem variação";
    if (delta !== 0n) {
      if (kind === "money") {
        deltaFormatted = `${sign}${formatBrlFromCents(absDelta)}`;
      } else if (kind === "pct") {
        deltaFormatted = `${sign}${centsToFixed(absDelta).replace(".", ",")} p.p.`;
      } else {
        deltaFormatted = `${sign}${absDelta.toString()}`;
      }
    }

    let pctFormatted = delta === 0n ? "0,00%" : "—";
    if (delta !== 0n && cA !== 0n) {
      const absA = cA < 0n ? -cA : cA;
      const relPctCents = divHalfUpBigInt(absDelta * 10000n, absA);
      pctFormatted = `${sign}${centsToFixed(relPctCents).replace(".", ",")}%`;
    }

    /** @type {CompareTone} */
    let tone = "neutral";
    const better = rawA.better || "neutral";
    if (delta !== 0n && better === "higher") {
      tone = delta > 0n ? "good" : "warn";
    } else if (delta !== 0n && better === "lower") {
      tone = delta < 0n ? "good" : "warn";
    }

    const key = String(rawA.key || "");
    rows.push({
      key,
      label: rawA.label || key,
      valueAFormatted: rawA.formatted || formatMetricValue(cA, kind),
      valueBFormatted: rawB.formatted || formatMetricValue(cB, kind),
      deltaCents: delta,
      deltaFormatted,
      pctFormatted,
      tone,
    });
  }

  return { metricsCount: rows.length, rows };
}

/**
 * @param {HTMLElement | null | undefined} hostEl
 * @param {CompareResult | null | undefined} comparison
 * @param {{ titleA?: string, titleB?: string, heading?: string, doc?: Document | null }} [options]
 * @returns {HTMLElement | null}
 */
export function renderCompareTable(
  hostEl,
  comparison,
  { titleA = "Cenário A", titleB = "Cenário B", heading = "Comparação de Cenários", doc = null } = {},
) {
  if (!hostEl) return null;
  const d = doc || hostEl.ownerDocument || (typeof document !== "undefined" ? document : null);
  if (!d) return null;

  hostEl.innerHTML = "";
  const card = d.createElement("section");
  card.className = "eco-compare-card";

  const head = d.createElement("div");
  head.className = "eco-compare-head";
  const h3 = d.createElement("h3");
  h3.textContent = heading;
  head.appendChild(h3);
  card.appendChild(head);

  const scrollWrap = d.createElement("div");
  scrollWrap.className = "eco-compare-scroll";

  const table = d.createElement("table");
  table.className = "eco-compare-table";

  const thead = d.createElement("thead");
  const headRow = d.createElement("tr");
  for (const colTitle of ["Indicador", titleA, titleB, "Diferença", "Variação %"]) {
    const th = d.createElement("th");
    th.scope = "col";
    th.textContent = colTitle;
    headRow.appendChild(th);
  }
  thead.appendChild(headRow);
  table.appendChild(thead);

  const tbody = d.createElement("tbody");
  for (const row of comparison?.rows || []) {
    const tr = d.createElement("tr");

    const tdLabel = d.createElement("td");
    tdLabel.textContent = row.label;
    tr.appendChild(tdLabel);

    const tdA = d.createElement("td");
    tdA.textContent = row.valueAFormatted;
    tr.appendChild(tdA);

    const tdB = d.createElement("td");
    tdB.textContent = row.valueBFormatted;
    tr.appendChild(tdB);

    const tdDelta = d.createElement("td");
    tdDelta.className = `eco-compare-delta is-${row.tone || "neutral"}`;
    tdDelta.textContent = row.deltaFormatted;
    tr.appendChild(tdDelta);

    const tdPct = d.createElement("td");
    tdPct.className = `eco-compare-delta is-${row.tone || "neutral"}`;
    tdPct.textContent = row.pctFormatted;
    tr.appendChild(tdPct);

    tbody.appendChild(tr);
  }
  table.appendChild(tbody);
  scrollWrap.appendChild(table);
  card.appendChild(scrollWrap);
  hostEl.appendChild(card);
  return card;
}
