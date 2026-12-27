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
import {
  buildFragmentShareUrl,
  parseFragmentShareHash,
} from "../vendor/ecobr/share-state-core.js";
import { createSharedStateStore } from "../vendor/ecobr/shared-state-core.js";
import { detectRuralPiiInString, RURAL_PROHIBITED_KEYS } from "./pii.js";
import { parseSafeDeeplinkHash } from "./raio-x.js";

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
 * Monta a barra de ações padronizada do ecossistema (Imprimir, Copiar resumo, Copiar link, QR)
 * usando ecobr-kit/report-core.js.
 * @param {HTMLElement} toolbarHost
 * @param {{
 *   doc?: Document,
 *   title: string,
 *   slug: string,
 *   competencia?: string,
 *   formEl: HTMLElement | null,
 *   resultEl: HTMLElement | null,
 *   getShareUrl: () => string | null,
 *   legalNotice?: string,
 * }} options
 */
export function mountCampoReportToolbar(toolbarHost, options) {
  const doc = options.doc || toolbarHost.ownerDocument;
  const qrBox = doc.createElement("div");
  qrBox.className = "share-qr-popover is-hidden";
  qrBox.setAttribute("data-report-toolbar", "true");

  const statusEl = doc.createElement("span");
  statusEl.className = "small-muted report-status-msg";
  statusEl.setAttribute("aria-live", "polite");

  const setStatus = (msg) => {
    statusEl.textContent = msg;
    if (typeof setTimeout === "function") {
      setTimeout(() => {
        if (statusEl.textContent === msg) statusEl.textContent = "";
      }, 2800);
    }
  };

  const buildSummary = () => {
    const paramsLines = options.formEl ? collectPanelParameters(options.formEl) : [];
    const resultLines = options.resultEl ? extractResultLines(options.resultEl) : [];
    return buildPlainTextSummary({
      appName: "campo-br (Ecossistema Aberto BR)",
      title: options.title,
      competencia: options.competencia || "Base 2026-12 / 2027-01",
      paramsLines,
      resultLines,
      legalNotice:
        options.legalNotice ||
        "Resultado informativo e offline. Não substitui agrônomo, contador rural, EMATER/ATER ou banco.",
    });
  };

  mountReportToolbar(toolbarHost, {
    doc,
    buttons: [
      {
        label: "Imprimir / PDF",
        title: "Imprimir dossiê A4 ou salvar em PDF",
        onClick: () => {
          const paramsLines = options.formEl ? collectPanelParameters(options.formEl) : [];
          populatePrintDossier({
            headerEl: doc.getElementById("print-dossier-header"),
            footerEl: doc.getElementById("print-dossier-footer"),
            appName: "campo-br — Ecossistema Aberto BR",
            title: options.title,
            competencia: options.competencia || "Base 2026-12 / 2027-01",
            paramsLines,
            shareUrl: options.getShareUrl() || "",
            legalNotice:
              options.legalNotice ||
              "Resultado informativo e offline. Não substitui agrônomo, contador rural, EMATER/ATER ou banco.",
            doc,
          });
          if (typeof window !== "undefined" && typeof window.print === "function") {
            window.print();
          }
        },
      },
      {
        label: "Copiar resumo",
        title: "Copiar resumo estruturado dos KPIs",
        onClick: async () => {
          const ok = await copyTextToClipboard(buildSummary(), { doc });
          setStatus(ok ? "Resumo copiado!" : "Não foi possível copiar.");
        },
      },
      {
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
          } else {
            qrBox.classList.add("is-hidden");
          }
        },
      },
    ],
  });

  toolbarHost.appendChild(statusEl);
  toolbarHost.appendChild(qrBox);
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
