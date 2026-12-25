/**
 * Armazenamento de sessão compartilhado entre módulos de um mesmo portal.
 * Mantém valores comuns no sessionStorage sem envio de rede e com bloqueio de PII.
 */

import { containsPiiInInput } from "./pii-guard.js";

function resolveStorage(storage) {
  if (storage) return storage;
  try {
    return typeof window !== "undefined" ? window.sessionStorage : null;
  } catch {
    return null;
  }
}

export function createSharedStateStore({
  storageKey,
  fieldLinks = {},
  storage = null,
  piiOptions = {},
} = {}) {
  if (!storageKey) {
    throw new Error("storageKey obrigatório para createSharedStateStore.");
  }

  const controlToKey = Object.freeze(
    Object.fromEntries(
      Object.entries(fieldLinks).flatMap(([key, spec]) =>
        (spec?.controls || []).map((controlId) => [controlId, key]),
      ),
    ),
  );

  let syncEnabled = true;
  const editedControls = new Set();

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

  const load = (customStorage = null) => {
    const store = resolveStorage(customStorage || storage);
    if (!store) return {};
    try {
      const raw = store.getItem(storageKey);
      if (!raw) return {};
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return {};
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

  const save = (profile, customStorage = null) => {
    const store = resolveStorage(customStorage || storage);
    if (!store) return;
    try {
      store.setItem(storageKey, JSON.stringify(profile || {}));
    } catch {
      // Ignore quota / restricted storage errors.
    }
  };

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

  const findKeyForControl = (controlId) => controlToKey[controlId] || null;

  const setControlSafely = (el, spec, value) => {
    if (!el || value === null || value === undefined) return false;
    if (spec.type === "bool") {
      const next = Boolean(value);
      if (el.checked === next) return false;
      el.checked = next;
      return true;
    }
    const strVal = String(value);
    if (el.tagName === "SELECT") {
      const hasOption = [...(el.options || [])].some((opt) => opt.value === strVal);
      if (!hasOption || el.value === strVal) return false;
      el.value = strVal;
      return true;
    }
    if (el.type === "number" && (spec.type === "int" || spec.type === "money")) {
      const num = Number(strVal);
      if (el.min !== undefined && el.min !== "" && Number.isFinite(num) && num < Number(el.min)) {
        return false;
      }
      if (el.max !== undefined && el.max !== "" && Number.isFinite(num) && num > Number(el.max)) {
        return false;
      }
    }
    if (el.value === strVal) return false;
    el.value = strVal;
    return true;
  };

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

  const markEdited = (controlId) => {
    if (controlId) editedControls.add(controlId);
  };

  const resetEditedForControls = (controlIds) => {
    for (const id of controlIds || []) {
      editedControls.delete(id);
    }
  };

  const setSyncEnabled = (enabled) => {
    syncEnabled = Boolean(enabled);
  };

  const isSyncEnabled = () => syncEnabled;

  const computePanelPrefill = (controlIds, customStorage = null) => {
    if (!syncEnabled) return [];
    const profile = load(customStorage);
    const updates = [];
    for (const controlId of controlIds || []) {
      if (editedControls.has(controlId)) continue;
      const key = findKeyForControl(controlId);
      if (!key || !Object.prototype.hasOwnProperty.call(profile, key)) continue;
      updates.push({ controlId, key, value: profile[key], label: fieldLinks[key]?.label || key });
    }
    return updates;
  };

  const applyToDocument = (doc, { sourceControlId = "", customStorage = null } = {}) => {
    if (!doc || !syncEnabled) return [];
    const profile = load(customStorage);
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

  const getSummaryChips = (customStorage = null) => {
    const profile = load(customStorage);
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
