/**
 * Sessão anônima estritamente em memória (Map — zero persistência em disco para dados do produtor),
 * compartilhamento #s= com retrocompatibilidade Raio-X v1/v2 e barra de relatório ecobr-kit.
 */

import {
  buildPlainTextSummary,
  collectPanelParameters,
  copyTextToClipboard,
  extractResultLines,
  mountReportToolbar,
  populatePrintDossier,
  renderShareQrInto,
} from "../vendor/ecobr/report-core.js";
import { containsPiiInInput } from "../vendor/ecobr/pii-guard.js";
import {
  base64UrlDecodeUtf8,
  buildFragmentShareUrl,
  parseFragmentShareHash,
} from "../vendor/ecobr/share-state-core.js";
import {
  buildSafeCardPayload,
  downloadResultCardPng,
} from "../vendor/ecobr/share-card.js";
import { createSharedStateStore } from "../vendor/ecobr/shared-state-core.js";
import {
  FORMATTED_CAR_RE,
  RURAL_PROHIBITED_KEYS,
  STANDALONE_DAP_RE,
  containsRuralPii,
  detectRuralPiiInString,
} from "./pii.js";
import { parseSafeDeeplinkHash } from "./raio-x.js";

export const SHARE_CARD_SLUGS = Object.freeze(
  new Set(["raio-x", "romaneio-graos", "funrural", "pf-vs-pj-rural"]),
);

const DEFAULT_REPORT_LEGAL_NOTICE =
  "Resultado informativo e offline. Não substitui agrônomo, contador rural, EMATER/ATER ou banco.";
const VALID_SLUG_RE = /^[a-z0-9-]+$/i;

/**
 * Adapter de armazenamento estritamente em memória (Map).
 * Nunca persiste dados financeiros ou da propriedade no navegador.
 */
export function createMemoryStorageAdapter() {
  /** @type {Map<string, string>} */
  const mem = new Map();
  return {
    /** @param {string} key */
    getItem(key) {
      return mem.has(key) ? mem.get(key) ?? null : null;
    },
    /** @param {string} key @param {string} value */
    setItem(key, value) {
      mem.set(String(key), String(value));
    },
    /** @param {string} key */
    removeItem(key) {
      mem.delete(String(key));
    },
    clear() {
      mem.clear();
    },
    get size() {
      return mem.size;
    },
  };
}

export const CAMPO_SHARED_KEYS = Object.freeze({
  municipio_ibge: Object.freeze({ type: "text", label: "Município IBGE", controls: [] }),
  uf: Object.freeze({ type: "uf", label: "UF", controls: [] }),
  area_total_ha: Object.freeze({ type: "money", label: "Área (ha)", controls: [] }),
  receita_bruta_anual: Object.freeze({ type: "money", label: "Receita anual", controls: [] }),
  folha_salarial_anual: Object.freeze({ type: "money", label: "Folha anual", controls: [] }),
  perfil_produtor: Object.freeze({ type: "text", label: "Perfil", controls: [] }),
  cultura_principal: Object.freeze({ type: "text", label: "Cultura", controls: [] }),
});

export const CAMPO_PII_OPTIONS = Object.freeze({
  extraForbiddenKeys: RURAL_PROHIBITED_KEYS,
});

const ALLOWED_PROFILES = new Set(["pf_familiar_caf", "pf_produtor", "pj_rural", "segurado_especial"]);

/**
 * Valida se um valor é seguro (sem PII rural) antes de entrar na sessão ou #s=.
 * @param {string} key
 * @param {unknown} value
 * @returns {boolean}
 */
export function isSafeCampoSessionValue(key, value) {
  if (value === null || value === undefined || value === "") return true;
  if (RURAL_PROHIBITED_KEYS.has(String(key).toLowerCase())) return false;
  const text = String(value).trim();
  if (!text) return true;
  if (key === "municipio_ibge") return /^\d{7}$/.test(text);
  if (key === "perfil_produtor") return ALLOWED_PROFILES.has(text);
  return detectRuralPiiInString(text) === null;
}

/**
 * Cria o store de sessão anônima em memória do campo-br.
 */
export function createCampoSessionStore() {
  const memoryStorage = createMemoryStorageAdapter();
  const baseStore = createSharedStateStore({
    storageKey: "campo-br:mem-session:v1",
    fieldLinks: CAMPO_SHARED_KEYS,
    storage: memoryStorage,
    piiOptions: CAMPO_PII_OPTIONS,
  });
  /** @type {Set<(state: Record<string, unknown>) => void>} */
  const listeners = new Set();

  const notify = () => {
    const snap = baseStore.load(memoryStorage);
    for (const fn of listeners) fn(snap);
  };

  return {
    memoryStorage,
    getAll: () => baseStore.load(memoryStorage),
    /** @param {string} key */
    get: (key) => {
      const snap = baseStore.load(memoryStorage);
      return Object.prototype.hasOwnProperty.call(snap, key) ? String(snap[key]) : "";
    },
    /** @param {Record<string, unknown>} patch */
    setMany(patch) {
      if (!baseStore.isSyncEnabled()) return baseStore.load(memoryStorage);
      const current = baseStore.load(memoryStorage);
      let changed = false;
      for (const [k, v] of Object.entries(patch || {})) {
        if (!Object.prototype.hasOwnProperty.call(CAMPO_SHARED_KEYS, k)) continue;
        if (!isSafeCampoSessionValue(k, v)) continue;
        const norm = baseStore.normalizeValue(k, v);
        if (norm !== null && current[k] !== norm) {
          current[k] = norm;
          changed = true;
        }
      }
      if (changed) {
        baseStore.save(current, memoryStorage);
        notify();
      }
      return baseStore.load(memoryStorage);
    },
    clear() {
      baseStore.clear(memoryStorage);
      notify();
    },
    isEnabled: () => baseStore.isSyncEnabled(),
    /** @param {boolean} enabled */
    setEnabled(enabled) {
      baseStore.setSyncEnabled(enabled);
      notify();
    },
    /** @param {(state: Record<string, unknown>) => void} fn */
    subscribe(fn) {
      listeners.add(fn);
      return () => listeners.delete(fn);
    },
  };
}

/**
 * Detecta se o hash segue o formato legado key=value (#s=m=5107925&a=50... ou #s=pf=...&r=...).
 * @param {string} hashStr
 * @returns {boolean}
 */
export function isLegacyRaioXShareHash(hashStr) {
  const raw = String(hashStr || "").trim().replace(/^#/, "");
  if (!raw.startsWith("s=")) return false;
  const body = raw.slice(2);
  return body.includes("=") && /(?:^|&)(?:m|a|r|pr|f|pf|tp|cfv|crv|c|s|yr|v|t)=/.test(body);
}

/**
 * Gera URL compartilhável segura (#<slug>&s=<b64>) bloqueando PII rural.
 * @param {string} baseUrl
 * @param {string} slug
 * @param {Record<string, unknown>} fields
 * @returns {{ url: string, strippedCount: number, tooLong: boolean } | null}
 */
export function encodeToolShareUrl(baseUrl, slug, fields) {
  /** @type {Record<string, string>} */
  const safeFields = {};
  let strippedCount = 0;
  for (const [k, v] of Object.entries(fields || {})) {
    if (v === null || v === undefined || v === "") continue;
    const str = String(v).trim();
    if (!str) continue;
    if (RURAL_PROHIBITED_KEYS.has(k.toLowerCase()) || detectRuralPiiInString(str) !== null) {
      strippedCount += 1;
      continue;
    }
    safeFields[k] = str;
  }
  try {
    const url = buildFragmentShareUrl({
      baseUrl,
      slug,
      payload: { slug, fields: safeFields },
      format: "slug_and_s",
      piiOptions: CAMPO_PII_OPTIONS,
    });
    return {
      url,
      strippedCount,
      tooLong: false,
    };
  } catch {
    return { url: "", strippedCount, tooLong: true };
  }
}

/**
 * Decodifica hash compartilhado suportando ambos os formatos:
 * 1) Legado key=value (#s=m=5107925&a=50... ou #s=pf=...&r=...) — preserva a rota atual (slug: "")
 * 2) Padrão ecobr-kit (#<slug>&s=<base64url>)
 * @param {string} hashStr
 */
export function decodeToolShareHash(hashStr) {
  const raw = String(hashStr || "").trim();
  if (!raw) return null;
  if (isLegacyRaioXShareHash(raw)) {
    const parsed = parseSafeDeeplinkHash(raw);
    if (!parsed) return null;
    return { format: "raio-x-legacy", slug: "", params: parsed };
  }
  const ecobr = parseFragmentShareHash(raw, { piiOptions: CAMPO_PII_OPTIONS });
  if (!ecobr) return null;
  const rawFields =
    ecobr.payload && typeof ecobr.payload.fields === "object" && ecobr.payload.fields !== null
      ? ecobr.payload.fields
      : ecobr.payload || {};
  /** @type {Record<string, string>} */
  const cleanFields = {};
  for (const [k, v] of Object.entries(rawFields)) {
    if (RURAL_PROHIBITED_KEYS.has(k.toLowerCase())) continue;
    if (detectRuralPiiInString(String(v)) !== null) continue;
    cleanFields[k] = String(v);
  }
  const resolvedSlug =
    ecobr.slug ||
    (typeof ecobr.payload?.slug === "string" ? ecobr.payload.slug : "");
  return { format: "ecobr-v1", slug: resolvedSlug, fields: cleanFields };
}

/**
 * Decodifica sequências percent-encoded válidas isoladamente quando `decodeURIComponent`
 * falha por causa de um byte inválido (ex.: `%FF` ou `%ZZ` em outra posição da string).
 * @param {string} raw
 * @returns {string}
 */
function decodeValidPercentRuns(raw) {
  return raw.replace(/(?:%[0-9A-Fa-f]{2})+/g, (run) => {
    try {
      return decodeURIComponent(run);
    } catch {
      return run.replace(/%[0-9A-Fa-f]{2}/g, (seq) => {
        try {
          return decodeURIComponent(seq);
        } catch {
          return seq;
        }
      });
    }
  });
}

/**
 * Decodifica percent-encoding iterativamente (até 5 passagens) sem lançar URIError
 * e sem abortar o restante da string diante de escapes inválidos isolados.
 * @param {string} raw
 * @returns {string}
 */
function decodePercentIteratively(raw) {
  let current = String(raw ?? "");
  for (let i = 0; i < 5; i += 1) {
    let next;
    try {
      next = decodeURIComponent(current);
    } catch {
      next = decodeValidPercentRuns(current);
    }
    if (next === current) break;
    current = next;
  }
  return current;
}

/**
 * Tenta decodificar um token `s=` como objeto/array JSON Base64URL (`ecobr-v1`).
 * @param {string} candidate
 * @returns {{ ok: true, value: Record<string, unknown> | unknown[] } | { ok: false }}
 */
function tryParseBase64Json(candidate) {
  try {
    const jsonText = base64UrlDecodeUtf8(candidate);
    const parsed = JSON.parse(jsonText);
    if (parsed && typeof parsed === "object") {
      return { ok: true, value: parsed };
    }
  } catch {
    // Não é um payload JSON Base64URL válido.
  }
  return { ok: false };
}

/**
 * Inspeciona um token `s=` (decodificado e cru) contra PII rural e genérica.
 * @param {string} rawToken
 * @param {string} decodedToken
 * @returns {string | null}
 */
function inspectShareTokenForPii(rawToken, decodedToken) {
  const candidates = [decodedToken, rawToken].filter(Boolean);
  if (candidates.length === 0) return null;

  const primary = tryParseBase64Json(decodedToken);
  if (primary.ok) {
    return containsRuralPii(primary.value) || containsPiiInInput(primary.value);
  }

  const strippedPercent = decodedToken.replace(/%[0-9A-Za-z]{0,2}/g, "");
  if (strippedPercent && strippedPercent !== decodedToken) {
    const strippedJson = tryParseBase64Json(strippedPercent);
    if (strippedJson.ok) {
      const hit = containsRuralPii(strippedJson.value) || containsPiiInInput(strippedJson.value);
      if (hit) return hit;
    }
    candidates.push(strippedPercent);
  }

  for (const cand of candidates) {
    if (FORMATTED_CAR_RE.test(cand) || STANDALONE_DAP_RE.test(cand)) {
      return detectRuralPiiInString(cand) || "Possível identificador rural detectado no link.";
    }
    const hit = detectRuralPiiInString(cand) || containsPiiInInput(cand);
    if (hit) return hit;
  }

  if (decodedToken.includes("%") || rawToken.includes("%")) {
    return "Token de compartilhamento contém codificação inválida.";
  }

  return null;
}

/**
 * Inspeciona uma URL de compartilhamento sem cegamente ocultar tokens `s=<...>`:
 * - Decodifica percent-encoding iterativamente (query e fragmento, até 5 passagens).
 * - Divide tanto o fragmento cru quanto o decodificado (cobrindo `%26`, `%3D`, `%73`).
 * - Para payloads `ecobr-v1` (base64url JSON), decodifica e audita recursivamente chaves e valores.
 * - Para tokens não-JSON ou legados, verifica o texto decodificado com todas as regras Zero-PII.
 * @param {string} rawUrl
 * @returns {string | null}
 */
function inspectShareUrlForPii(rawUrl) {
  const url = String(rawUrl || "");
  if (!url) return null;

  const hashIdx = url.indexOf("#");
  const rawBase = hashIdx === -1 ? url : url.slice(0, hashIdx);
  const decodedBase = decodePercentIteratively(rawBase);
  for (const part of [rawBase, decodedBase]) {
    const hit = detectRuralPiiInString(part) || containsPiiInInput(part);
    if (hit) return hit;
  }

  if (hashIdx === -1) return null;
  const rawFragment = url.slice(hashIdx + 1);
  if (!rawFragment) return null;

  const decodedFragment = decodePercentIteratively(rawFragment);
  if (isLegacyRaioXShareHash(`#${decodedFragment}`) || isLegacyRaioXShareHash(`#${rawFragment}`)) {
    return (
      detectRuralPiiInString(decodedFragment) ||
      detectRuralPiiInString(rawFragment) ||
      containsPiiInInput(decodedFragment)
    );
  }

  const fragmentParts = new Set([...rawFragment.split("&"), ...decodedFragment.split("&")]);
  for (const rawPart of fragmentParts) {
    if (!rawPart) continue;
    const decodedPart = decodePercentIteratively(rawPart);
    const decodedEq = decodedPart.indexOf("=");
    const rawEq = rawPart.indexOf("=");

    if (decodedEq === -1 && rawEq === -1) {
      const hit =
        detectRuralPiiInString(decodedPart) ||
        detectRuralPiiInString(rawPart) ||
        containsPiiInInput(decodedPart);
      if (hit) return hit;
      continue;
    }

    const decodedKey = decodedEq === -1 ? "" : decodedPart.slice(0, decodedEq).trim();
    const decodedVal = decodedEq === -1 ? "" : decodedPart.slice(decodedEq + 1);
    const rawVal = rawEq === -1 ? "" : rawPart.slice(rawEq + 1);

    if (decodedKey.toLowerCase() === "s") {
      const tokenHit = inspectShareTokenForPii(rawVal, decodedVal);
      if (tokenHit) return tokenHit;
      continue;
    }

    const kvHit =
      (decodedKey ? containsRuralPii({ [decodedKey]: decodedVal }) : null) ||
      detectRuralPiiInString(decodedPart) ||
      detectRuralPiiInString(rawPart) ||
      containsPiiInInput(decodedPart);
    if (kvHit) return kvHit;
  }

  return null;
}

/**
 * Exporta um cartão visual PNG offline com guarda Zero-PII rural (defesa em profundidade
 * antes de delegar ao `ecobr-kit/share-card.js`).
 * @param {{
 *   slug: string,
 *   title: string,
 *   subtitle?: string,
 *   category?: string,
 *   competencia?: string,
 *   resultEl?: Element | null,
 *   shareUrl?: string,
 *   legalNotice?: string,
 *   format?: "square" | "landscape",
 *   doc?: Document | null,
 * }} params
 * @returns {{ ok: true, filename: string, dataUrl: string } | { ok: false, error: string }}
 */
export function exportCampoShareCard({
  slug,
  title,
  subtitle = "",
  category = "Simulador Rural Offline",
  competencia = "",
  resultEl = null,
  shareUrl = "",
  legalNotice = "",
  format = "square",
  doc = null,
}) {
  const rawSlug = String(slug || "").trim();
  if (!rawSlug || !VALID_SLUG_RE.test(rawSlug)) {
    return {
      ok: false,
      error: "Cartão bloqueado para proteger sua privacidade: identificador de rota inválido.",
    };
  }
  const slugPiiHit = detectRuralPiiInString(rawSlug) || containsPiiInInput(rawSlug);
  if (slugPiiHit) {
    return {
      ok: false,
      error: `Cartão bloqueado para proteger sua privacidade: ${slugPiiHit}`,
    };
  }

  const rawUrl = String(shareUrl || "");
  const fieldsToCheck = [title, subtitle, category, competencia, legalNotice];
  for (const field of fieldsToCheck) {
    const piiHit = detectRuralPiiInString(field) || containsPiiInInput(field);
    if (piiHit) {
      return {
        ok: false,
        error: `Cartão bloqueado para proteger sua privacidade: ${piiHit}`,
      };
    }
  }

  const urlPiiHit = inspectShareUrlForPii(rawUrl);
  if (urlPiiHit) {
    return {
      ok: false,
      error: `Cartão bloqueado para proteger sua privacidade: ${urlPiiHit}`,
    };
  }

  const rawLines = resultEl
    ? extractResultLines(resultEl, {
        skipBoilerplate: true,
        includeHeader: false,
        maxLines: 10,
      })
    : [];
  const highlights = rawLines.filter(
    (line) => detectRuralPiiInString(line) === null && !containsPiiInInput(line),
  );

  const built = buildSafeCardPayload({
    siteId: "campo",
    appName: "campo-br",
    slug: rawSlug,
    title,
    subtitle,
    category,
    competencia,
    highlights,
    legalBasis: legalNotice || DEFAULT_REPORT_LEGAL_NOTICE,
    shareUrl: rawUrl,
  });
  if (!built.ok) {
    return built;
  }

  try {
    const filename = `campo-br-${rawSlug}-resumo.png`;
    const exported = downloadResultCardPng(built.payload, { format, filename, doc });
    if (!exported.ok) {
      return { ok: false, error: exported.error };
    }
    return { ok: true, filename: exported.filename, dataUrl: exported.dataUrl };
  } catch (err) {
    const msg =
      err instanceof Error && err.message
        ? err.message
        : "Não foi possível gerar o cartão PNG neste navegador.";
    return { ok: false, error: msg };
  }
}

/**
 * Monta a barra de ações padronizada do ecossistema (Imprimir, Copiar resumo, Copiar link, QR,
 * e opcionalmente Salvar cartão PNG) usando ecobr-kit/report-core.js.
 * @param {HTMLElement} toolbarHost
 * @param {{
 *   doc?: Document,
 *   title: string,
 *   slug: string,
 *   category?: string,
 *   subtitle?: string,
 *   competencia?: string,
 *   enableShareCard?: boolean,
 *   formEl: HTMLElement | null,
 *   resultEl: HTMLElement | null,
 *   getShareUrl: () => string | null,
 *   legalNotice?: string,
 * }} options
 * @returns {HTMLDivElement | null}
 */
export function mountCampoReportToolbar(toolbarHost, options) {
  const doc = options.doc || toolbarHost.ownerDocument;
  const safeSlug = String(options.slug || "tool").replace(/[^a-z0-9-]/gi, "") || "tool";
  const resolvedCompetencia = options.competencia || "Base 2026-12 / 2027-01";
  const resolvedLegalNotice = options.legalNotice || DEFAULT_REPORT_LEGAL_NOTICE;
  const shareCardEnabled =
    options.enableShareCard !== undefined
      ? Boolean(options.enableShareCard)
      : SHARE_CARD_SLUGS.has(options.slug);

  const qrBox = doc.createElement("div");
  qrBox.id = `share-qr-${safeSlug}`;
  qrBox.className = "share-qr-popover is-hidden";
  qrBox.setAttribute("role", "region");
  qrBox.setAttribute("aria-label", "QR Code do link da simulação");
  qrBox.setAttribute("data-report-toolbar", "true");

  const statusEl = doc.createElement("span");
  statusEl.className = "small-muted report-status-msg";
  statusEl.setAttribute("aria-live", "polite");

  /** @type {ReturnType<typeof setTimeout> | null} */
  let statusTimer = null;
  /** @param {string} msg */
  const setStatus = (msg) => {
    if (statusTimer !== null && typeof clearTimeout === "function") {
      clearTimeout(statusTimer);
      statusTimer = null;
    }
    statusEl.textContent = msg;
    if (typeof setTimeout === "function") {
      statusTimer = setTimeout(() => {
        statusTimer = null;
        if (statusEl.textContent === msg) statusEl.textContent = "";
      }, 2800);
    }
  };

  /** @type {HTMLButtonElement | null} */
  let qrBtn = null;
  const closeQr = (restoreFocus = false) => {
    if (qrBox.classList.contains("is-hidden")) return;
    qrBox.classList.add("is-hidden");
    qrBtn?.setAttribute("aria-expanded", "false");
    if (restoreFocus) qrBtn?.focus?.();
  };

  const buildSummary = () => {
    const paramsLines = options.formEl ? collectPanelParameters(options.formEl) : [];
    const resultLines = options.resultEl ? extractResultLines(options.resultEl) : [];
    return buildPlainTextSummary({
      appName: "campo-br (Ecossistema Aberto BR)",
      title: options.title,
      competencia: resolvedCompetencia,
      paramsLines,
      resultLines,
      legalNotice: resolvedLegalNotice,
    });
  };

  const buttonSpecs = [
    {
      action: "print",
      label: "Imprimir / PDF",
      title: "Imprimir dossiê A4 ou salvar em PDF",
      onClick: () => {
        const paramsLines = options.formEl ? collectPanelParameters(options.formEl) : [];
        populatePrintDossier({
          headerEl: doc.getElementById("print-dossier-header"),
          footerEl: doc.getElementById("print-dossier-footer"),
          appName: "campo-br — Ecossistema Aberto BR",
          title: options.title,
          category: options.category || "",
          competencia: resolvedCompetencia,
          paramsLines,
          shareUrl: options.getShareUrl() || "",
          legalNotice: resolvedLegalNotice,
          doc,
        });
        if (typeof window !== "undefined" && typeof window.print === "function") {
          window.print();
        }
      },
    },
    {
      action: "copy-summary",
      label: "Copiar resumo",
      title: "Copiar resumo estruturado dos KPIs",
      onClick: async () => {
        const ok = await copyTextToClipboard(buildSummary(), { doc });
        setStatus(ok ? "Resumo copiado!" : "Não foi possível copiar.");
      },
    },
    {
      action: "copy-link",
      label: "Copiar link",
      title: "Copiar link anônimo com os parâmetros preenchidos",
      onClick: async () => {
        const url = options.getShareUrl();
        if (!url) {
          setStatus("Link indisponível (verifique campos sem dados pessoais).");
          return;
        }
        const ok = await copyTextToClipboard(url, { doc });
        setStatus(ok ? "Link seguro copiado!" : "Não foi possível copiar o link.");
      },
    },
    {
      action: "qr",
      label: "QR Code",
      title: "Mostrar ou ocultar QR Code offline",
      onClick: () => {
        const url = options.getShareUrl();
        if (!url) {
          setStatus("QR indisponível para estes parâmetros.");
          return;
        }
        const isHidden = qrBox.classList.contains("is-hidden");
        if (isHidden) {
          renderShareQrInto(qrBox, url, { doc });
          qrBox.classList.remove("is-hidden");
          qrBtn?.setAttribute("aria-expanded", "true");
        } else {
          closeQr(false);
        }
      },
    },
  ];

  if (shareCardEnabled) {
    buttonSpecs.push({
      action: "share-card",
      label: "Salvar cartão PNG",
      title: "Baixar cartão visual PNG offline com QR Code",
      onClick: () => {
        const shareUrl = options.getShareUrl();
        if (!shareUrl) {
          setStatus("Cartão indisponível para estes parâmetros (verifique campos sem dados pessoais).");
          return;
        }
        const result = exportCampoShareCard({
          slug: options.slug,
          title: options.title,
          subtitle: options.subtitle || "",
          category: options.category || "Simulador Rural Offline",
          competencia: resolvedCompetencia,
          resultEl: options.resultEl,
          shareUrl,
          legalNotice: resolvedLegalNotice,
          format: "square",
          doc,
        });
        if (result.ok) {
          setStatus(`Cartão PNG salvo: ${result.filename}`);
        } else {
          setStatus(result.error || "Não foi possível gerar o cartão PNG.");
        }
      },
    });
  }

  const bar = mountReportToolbar(toolbarHost, {
    doc,
    buttons: buttonSpecs.map(({ label, onClick }) => ({ label, onClick })),
  });

  if (bar) {
    const renderedButtons =
      typeof bar.querySelectorAll === "function"
        ? Array.from(bar.querySelectorAll("button"))
        : Array.from(bar.children || []);
    buttonSpecs.forEach((spec, idx) => {
      const btn = renderedButtons[idx];
      if (!btn) return;
      btn.setAttribute("title", spec.title);
      btn.setAttribute("data-report-action", spec.action);
      if (spec.action === "qr") {
        qrBtn = /** @type {HTMLButtonElement} */ (btn);
        btn.setAttribute("aria-expanded", "false");
        btn.setAttribute("aria-controls", qrBox.id);
      }
    });
  }

  toolbarHost.appendChild(statusEl);
  toolbarHost.appendChild(qrBox);
  return bar;
}

/**
 * Renderiza a barra "Sessão anônima" com chips das chaves preenchidas em memória e botão Limpar.
 * @param {HTMLElement} hostEl
 * @param {ReturnType<typeof createCampoSessionStore>} store
 * @param {{ muniLookup?: (code: string) => string, onClear?: () => void }} [options]
 */
export function renderSessionSyncBar(hostEl, store, options = {}) {
  const doc = hostEl.ownerDocument;
  while (hostEl.firstChild) hostEl.removeChild(hostEl.firstChild);
  const state = store.getAll();
  const entries = Object.entries(state).filter(([, v]) => Boolean(v));
  if (entries.length === 0) {
    hostEl.classList.add("is-hidden");
    return;
  }
  hostEl.classList.remove("is-hidden");

  const label = doc.createElement("span");
  label.className = "session-sync-label";
  label.textContent = "Sessão anônima (só na memória):";
  hostEl.appendChild(label);

  const chips = doc.createElement("div");
  chips.className = "session-sync-chips";
  for (const [k, v] of entries) {
    const chip = doc.createElement("span");
    chip.className = "badge";
    const meta = CAMPO_SHARED_KEYS[k];
    const displayVal =
      k === "municipio_ibge" && typeof options.muniLookup === "function" ? options.muniLookup(v) || v : v;
    chip.textContent = `${meta ? meta.label : k}: ${displayVal}`;
    chips.appendChild(chip);
  }
  hostEl.appendChild(chips);

  const clearBtn = doc.createElement("button");
  clearBtn.type = "button";
  clearBtn.className = "eco-util-btn session-clear-btn";
  clearBtn.textContent = "Limpar sessão";
  clearBtn.addEventListener("click", () => {
    store.clear();
    if (typeof options.onClear === "function") options.onClear();
  });
  hostEl.appendChild(clearBtn);
}
