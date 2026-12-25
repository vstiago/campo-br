// @ts-check
/**
 * Armazenamento de sessão compartilhado entre módulos de um mesmo portal.
 * Mantém valores comuns no sessionStorage sem envio de rede e com bloqueio de PII.
 */

import { containsPiiInInput } from "./pii-guard.js";

/** @typedef {import("./pii-guard.js").PiiOptions} PiiOptions */
/** @typedef {"bool" | "uf" | "int" | "money" | "text" | string} SharedFieldType */
/** @typedef {string | boolean} SharedFieldValue */

/**
 * @typedef {object} SharedFieldSpec
 * @property {SharedFieldType} [type]
 * @property {string} [label]
 * @property {readonly string[]} [controls]
 */

/**
 * @typedef {object} SharedStorageLike
 * @property {(key: string) => string | null} getItem
 * @property {(key: string, value: string) => void} setItem
 * @property {(key: string) => void} removeItem
 */

/**
 * @typedef {object} SharedStateOptions
 * @property {string} storageKey
 * @property {Record<string, SharedFieldSpec>} [fieldLinks]
 * @property {SharedStorageLike | null} [storage]
 * @property {PiiOptions} [piiOptions]
 */

/**
 * @typedef {object} SharedStateChip
 * @property {string} key
 * @property {string} label
 * @property {SharedFieldValue} value
 * @property {string} display
 */

/**
 * @typedef {object} SharedStatePrefillUpdate
 * @property {string} controlId
 * @property {string} key
 * @property {SharedFieldValue} value
 * @property {string} label
 */

/**
 * @param {SharedStorageLike | null | undefined} storage
 * @returns {SharedStorageLike | null}
 */
function resolveStorage(storage) {
  if (storage) return storage;
  try {
    return typeof window !== "undefined" ? window.sessionStorage : null;
  } catch {
    return null;
  }
}

/**
 * @param {SharedStateOptions} [options]
 */
export function createSharedStateStore({
  storageKey,
  fieldLinks = {},
  storage = null,
  piiOptions = {},
} = /** @type {SharedStateOptions} */ ({})) {
  if (!storageKey) {
    throw new Error("storageKey obrigatório para createSharedStateStore.");
  }

  /** @type {Readonly<Record<string, string>>} */
  const controlToKey = Object.freeze(
    Object.fromEntries(
      Object.entries(fieldLinks).flatMap(([key, spec]) =>
        (spec?.controls || []).map((controlId) => [controlId, key]),
      ),
    ),
  );

  let syncEnabled = true;
  /** @type {Set<string>} */
  const editedControls = new Set();

  /**
   * @param {string} key
   * @param {unknown} rawValue
   * @returns {SharedFieldValue | null}
   */
  const normalizeValue = (key, rawValue) => {
    const spec = fieldLinks[key];
    if (!spec) return null;
    if (spec.type === "bool") return Boolean(rawValue);
    if (spec.type === "uf") {
      const clean = String(rawValue ?? "").trim().toUpperCase();
      return /^[A-Z]{2}$/.test(clean) ? clean : null;
    }
    if (spec.type === "int") {
      if (rawValue === "" || rawValue === null || rawValue === undefined) return null;
      const num = Number(rawValue);
      if (!Number.isFinite(num) || num < 0) return null;
      return String(Math.round(num));
    }
    if (spec.type === "money") {
      const str = String(rawValue ?? "").trim().replace(",", ".");
      if (!str || containsPiiInInput(str, new Set(), piiOptions)) return null;
      const num = Number(str);
      if (!Number.isFinite(num) || num < 0) return null;
      return str;
    }
    const str = String(rawValue ?? "").trim();
    if (!str || containsPiiInInput(str, new Set(), piiOptions)) return null;
    return str;
  };

  /**
   * @param {SharedStorageLike | null} [customStorage=null]
   * @returns {Record<string, SharedFieldValue>}
   */
  const load = (customStorage = null) => {
    const store = resolveStorage(customStorage || storage);
    if (!store) return {};
    try {
      const raw = store.getItem(storageKey);
      if (!raw) return {};
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return {};
      /** @type {Record<string, SharedFieldValue>} */
      const clean = {};
      for (const [k, v] of Object.entries(parsed)) {
        const normalized = normalizeValue(k, v);
        if (normalized !== null) clean[k] = normalized;
      }
      return clean;
    } catch {
      return {};
    }
  };

  /**
   * @param {Record<string, SharedFieldValue> | null | undefined} profile
   * @param {SharedStorageLike | null} [customStorage=null]
   * @returns {void}
   */
  const save = (profile, customStorage = null) => {
    const store = resolveStorage(customStorage || storage);
    if (!store) return;
    try {
      store.setItem(storageKey, JSON.stringify(profile || {}));
    } catch {
      // Ignore quota / restricted storage errors.
    }
  };

  /**
   * @param {SharedStorageLike | null} [customStorage=null]
   * @returns {void}
   */
  const clear = (customStorage = null) => {
    editedControls.clear();
    const store = resolveStorage(customStorage || storage);
    if (!store) return;
    try {
      store.removeItem(storageKey);
    } catch {
      // Ignore storage errors.
    }
  };

  /**
   * @param {string} controlId
   * @returns {string | null}
   */
  const findKeyForControl = (controlId) => controlToKey[controlId] || null;

  /**
   * @param {HTMLElement | null} el
   * @param {SharedFieldSpec} spec
   * @param {SharedFieldValue} value
   * @returns {boolean}
   */
  const setControlSafely = (el, spec, value) => {
    if (!el || value === null || value === undefined) return false;
    if (spec.type === "bool") {
      const inputEl = /** @type {HTMLInputElement} */ (el);
      const next = Boolean(value);
      if (inputEl.checked === next) return false;
      inputEl.checked = next;
      return true;
    }
    const strVal = String(value);
    if (el.tagName === "SELECT") {
      const selectEl = /** @type {HTMLSelectElement} */ (el);
      const hasOption = [...(selectEl.options || [])].some((opt) => opt.value === strVal);
      if (!hasOption || selectEl.value === strVal) return false;
      selectEl.value = strVal;
      return true;
    }
    const inputEl = /** @type {HTMLInputElement | HTMLTextAreaElement} */ (el);
    if (inputEl.type === "number" && (spec.type === "int" || spec.type === "money")) {
      const numInput = /** @type {HTMLInputElement} */ (inputEl);
      const num = Number(strVal);
      if (numInput.min !== undefined && numInput.min !== "" && Number.isFinite(num) && num < Number(numInput.min)) {
        return false;
      }
      if (numInput.max !== undefined && numInput.max !== "" && Number.isFinite(num) && num > Number(numInput.max)) {
        return false;
      }
    }
    if (inputEl.value === strVal) return false;
    inputEl.value = strVal;
    return true;
  };

  /**
   * @param {string} controlId
   * @param {unknown} rawValue
   * @param {SharedStorageLike | null} [customStorage=null]
   * @returns {{ key: string, value: SharedFieldValue } | null}
   */
  const capture = (controlId, rawValue, customStorage = null) => {
    const key = findKeyForControl(controlId);
    if (!key) return null;
    const normalized = normalizeValue(key, rawValue);
    if (normalized === null) return null;
    const profile = load(customStorage);
    profile[key] = normalized;
    save(profile, customStorage);
    return { key, value: normalized };
  };

  /**
   * @param {string} controlId
   * @returns {void}
   */
  const markEdited = (controlId) => {
    if (controlId) editedControls.add(controlId);
  };

  /**
   * @param {Iterable<string> | null | undefined} controlIds
   * @returns {void}
   */
  const resetEditedForControls = (controlIds) => {
    for (const id of controlIds || []) {
      editedControls.delete(id);
    }
  };

  /**
   * @param {boolean} enabled
   * @returns {void}
   */
  const setSyncEnabled = (enabled) => {
    syncEnabled = Boolean(enabled);
  };

  /**
   * @returns {boolean}
   */
  const isSyncEnabled = () => syncEnabled;

  /**
   * @param {Iterable<string> | null | undefined} controlIds
   * @param {SharedStorageLike | null} [customStorage=null]
   * @returns {SharedStatePrefillUpdate[]}
   */
  const computePanelPrefill = (controlIds, customStorage = null) => {
    if (!syncEnabled) return [];
    const profile = load(customStorage);
    /** @type {SharedStatePrefillUpdate[]} */
    const updates = [];
    for (const controlId of controlIds || []) {
      if (editedControls.has(controlId)) continue;
      const key = findKeyForControl(controlId);
      if (!key || !Object.prototype.hasOwnProperty.call(profile, key)) continue;
      updates.push({ controlId, key, value: profile[key], label: fieldLinks[key]?.label || key });
    }
    return updates;
  };

  /**
   * @param {Document | null | undefined} doc
   * @param {{ sourceControlId?: string, customStorage?: SharedStorageLike | null }} [options]
   * @returns {string[]}
   */
  const applyToDocument = (doc, { sourceControlId = "", customStorage = null } = {}) => {
    if (!doc || !syncEnabled) return [];
    const profile = load(customStorage);
    /** @type {string[]} */
    const updatedIds = [];
    for (const [key, value] of Object.entries(profile)) {
      const spec = fieldLinks[key];
      if (!spec) continue;
      for (const targetId of spec.controls || []) {
        if (targetId === sourceControlId || editedControls.has(targetId)) continue;
        const targetEl = doc.getElementById(targetId);
        if (setControlSafely(targetEl, spec, value)) {
          updatedIds.push(targetId);
        }
      }
    }
    return updatedIds;
  };

  /**
   * @param {SharedStorageLike | null} [customStorage=null]
   * @returns {SharedStateChip[]}
   */
  const getSummaryChips = (customStorage = null) => {
    const profile = load(customStorage);
    /** @type {SharedStateChip[]} */
    const chips = [];
    for (const [key, value] of Object.entries(profile)) {
      const spec = fieldLinks[key];
      if (!spec) continue;
      let display = String(value);
      if (spec.type === "bool") {
        display = value ? "Sim" : "Não";
      } else if (spec.type === "money") {
        display = `R$ ${String(value).replace(".", ",")}`;
      }
      chips.push({ key, label: spec.label || key, value, display });
    }
    return chips;
  };

  /**
   * @param {SharedStorageLike | null} [customStorage=null]
   * @returns {{ syncEnabled: boolean, editedCount: number, profile: Record<string, SharedFieldValue> }}
   */
  const getStateSnapshot = (customStorage = null) => ({
    syncEnabled,
    editedCount: editedControls.size,
    profile: load(customStorage),
  });

  return {
    storageKey,
    fieldLinks,
    load,
    save,
    clear,
    normalizeValue,
    findKeyForControl,
    capture,
    markEdited,
    resetEditedForControls,
    setSyncEnabled,
    isSyncEnabled,
    computePanelPrefill,
    applyToDocument,
    getSummaryChips,
    getStateSnapshot,
  };
}
