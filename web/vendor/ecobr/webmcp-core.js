/**
 * Helpers compartilhados para registro seguro de ferramentas WebMCP no navegador.
 */

import { containsPiiInInput } from "./pii-guard.js";

export const DEFAULT_READONLY_ANNOTATIONS = Object.freeze({
  readOnlyHint: true,
  destructiveHint: false,
  idempotentHint: true,
  openWorldHint: false,
});

export function getModelContext(navObj = null, docObj = null) {
  const n = navObj || (typeof navigator !== "undefined" ? navigator : null);
  const d = docObj || (typeof document !== "undefined" ? document : null);
  const mc = d?.modelContext || n?.modelContext || null;
  if (!mc || typeof mc.registerTool !== "function") {
    return null;
  }
  return mc;
}

export function wrapSafeToolExecute(
  handler,
  { returnEnvelope = false, piiOptions = {}, throwOnPii = true } = {},
) {
  return async (input, ...rest) => {
    const piiReason = containsPiiInInput(input, new Set(), piiOptions);
    if (piiReason) {
      if (returnEnvelope && !throwOnPii) {
        return { ok: false, error: piiReason };
      }
      throw new Error(piiReason);
    }
    try {
      const resultado = await handler(input || {}, ...rest);
      return returnEnvelope ? { ok: true, resultado } : resultado;
    } catch (err) {
      if (returnEnvelope) {
        return { ok: false, error: err instanceof Error ? err.message : String(err) };
      }
      throw err;
    }
  };
}

export function registerWebMcpToolsBatch(
  tools,
  {
    modelContext = null,
    returnEnvelope = false,
    piiOptions = {},
    throwOnPii = true,
    signal = null,
    wrapExecute = true,
  } = {},
) {
  const mc = modelContext || getModelContext();
  if (!mc) {
    return { supported: false, registeredCount: 0, errors: [] };
  }
  let registeredCount = 0;
  const errors = [];
  for (const spec of Array.isArray(tools) ? tools : []) {
    if (!spec?.name || typeof spec.execute !== "function") continue;
    const descriptor = {
      name: spec.name,
      description: spec.description || "",
      inputSchema: spec.inputSchema || { type: "object", properties: {} },
      annotations: spec.annotations || DEFAULT_READONLY_ANNOTATIONS,
      execute: wrapExecute
        ? wrapSafeToolExecute(spec.execute, { returnEnvelope, piiOptions, throwOnPii })
        : spec.execute,
    };
    try {
      const regOpts = signal ? { signal } : undefined;
      mc.registerTool(descriptor, regOpts);
      registeredCount += 1;
    } catch (err) {
      errors.push({ name: spec.name, error: err instanceof Error ? err.message : String(err) });
    }
  }
  return { supported: true, registeredCount, errors };
}

export async function registerWebMcpToolsBatchAsync(
  tools,
  {
    modelContext = null,
    returnEnvelope = false,
    piiOptions = {},
    throwOnPii = true,
    signal = null,
    wrapExecute = true,
  } = {},
) {
  const mc = modelContext || getModelContext();
  if (!mc) {
    return { supported: false, registeredCount: 0, errors: [] };
  }
  let registeredCount = 0;
  const errors = [];
  for (const spec of Array.isArray(tools) ? tools : []) {
    if (!spec?.name || typeof spec.execute !== "function") continue;
    const descriptor = {
      name: spec.name,
      description: spec.description || "",
      inputSchema: spec.inputSchema || { type: "object", properties: {} },
      annotations: spec.annotations || DEFAULT_READONLY_ANNOTATIONS,
      execute: wrapExecute
        ? wrapSafeToolExecute(spec.execute, { returnEnvelope, piiOptions, throwOnPii })
        : spec.execute,
    };
    try {
      const regOpts = signal ? { signal } : undefined;
      await Promise.resolve(mc.registerTool(descriptor, regOpts));
      registeredCount += 1;
    } catch (err) {
      errors.push({ name: spec.name, error: err instanceof Error ? err.message : String(err) });
    }
  }
  return { supported: true, registeredCount, errors };
}

export function createScopedWebMcpController({ modelContext = null, piiOptions = {} } = {}) {
  const mc = modelContext || getModelContext();
  let coreController = null;
  let scopedController = null;
  let currentScopeKey = null;

  const registerCore = (tools, opts = {}) => {
    coreController?.abort?.();
    coreController = typeof AbortController !== "undefined" ? new AbortController() : null;
    return registerWebMcpToolsBatch(tools, {
      modelContext: mc,
      piiOptions,
      signal: coreController?.signal || null,
      ...opts,
    });
  };

  const setScopedTools = (scopeKey, tools, opts = {}) => {
    if (scopeKey === currentScopeKey && scopedController) {
      return { supported: Boolean(mc), registeredCount: 0, errors: [], skipped: true };
    }
    scopedController?.abort?.();
    scopedController = typeof AbortController !== "undefined" ? new AbortController() : null;
    currentScopeKey = scopeKey;
    return registerWebMcpToolsBatch(tools, {
      modelContext: mc,
      piiOptions,
      signal: scopedController?.signal || null,
      ...opts,
    });
  };

  const destroy = () => {
    scopedController?.abort?.();
    coreController?.abort?.();
    scopedController = null;
    coreController = null;
    currentScopeKey = null;
  };

  return {
    isSupported: () => Boolean(mc),
    registerCore,
    setScopedTools,
    destroy,
  };
}
