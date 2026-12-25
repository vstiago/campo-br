// @ts-check
/**
 * Helpers compartilhados para registro seguro de ferramentas WebMCP no navegador.
 */

import { containsPiiInInput } from "./pii-guard.js";

/** @typedef {import("./pii-guard.js").PiiOptions} PiiOptions */

/**
 * @typedef {object} WebMcpAnnotations
 * @property {boolean} [readOnlyHint]
 * @property {boolean} [destructiveHint]
 * @property {boolean} [idempotentHint]
 * @property {boolean} [openWorldHint]
 */

/**
 * @typedef {object} WebMcpToolDefinition
 * @property {string} name
 * @property {string} [description]
 * @property {Record<string, unknown>} [inputSchema]
 * @property {WebMcpAnnotations} [annotations]
 * @property {(input: Record<string, unknown>, ...rest: unknown[]) => unknown} execute
 */

/**
 * @typedef {object} WebMcpModelContext
 * @property {(descriptor: WebMcpToolDefinition, opts?: { signal?: AbortSignal }) => unknown} registerTool
 */

/**
 * @typedef {object} WebMcpBatchResult
 * @property {boolean} supported
 * @property {number} registeredCount
 * @property {Array<{ name: string, error: string }>} errors
 * @property {boolean} [skipped]
 */

/**
 * @typedef {object} WebMcpBatchOptions
 * @property {WebMcpModelContext | null} [modelContext]
 * @property {boolean} [returnEnvelope]
 * @property {PiiOptions} [piiOptions]
 * @property {boolean} [throwOnPii]
 * @property {AbortSignal | null} [signal]
 * @property {boolean} [wrapExecute]
 */

/** @type {Readonly<Required<WebMcpAnnotations>>} */
export const DEFAULT_READONLY_ANNOTATIONS = Object.freeze({
  readOnlyHint: true,
  destructiveHint: false,
  idempotentHint: true,
  openWorldHint: false,
});

/**
 * @param {(Navigator & { modelContext?: WebMcpModelContext }) | { modelContext?: WebMcpModelContext } | null} [navObj=null]
 * @param {(Document & { modelContext?: WebMcpModelContext }) | { modelContext?: WebMcpModelContext } | null} [docObj=null]
 * @returns {WebMcpModelContext | null}
 */
export function getModelContext(navObj = null, docObj = null) {
  const n = /** @type {{ modelContext?: WebMcpModelContext } | null} */ (
    navObj || (typeof navigator !== "undefined" ? navigator : null)
  );
  const d = /** @type {{ modelContext?: WebMcpModelContext } | null} */ (
    docObj || (typeof document !== "undefined" ? document : null)
  );
  const mc = d?.modelContext || n?.modelContext || null;
  if (!mc || typeof mc.registerTool !== "function") {
    return null;
  }
  return mc;
}

/**
 * @param {(input: Record<string, unknown>, ...rest: unknown[]) => unknown} handler
 * @param {{ returnEnvelope?: boolean, piiOptions?: PiiOptions, throwOnPii?: boolean }} [options]
 * @returns {(input: Record<string, unknown> | undefined, ...rest: unknown[]) => Promise<unknown>}
 */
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

/**
 * @param {WebMcpToolDefinition[]} tools
 * @param {WebMcpBatchOptions} [options]
 * @returns {WebMcpBatchResult}
 */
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
  /** @type {Array<{ name: string, error: string }>} */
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

/**
 * @param {WebMcpToolDefinition[]} tools
 * @param {WebMcpBatchOptions} [options]
 * @returns {Promise<WebMcpBatchResult>}
 */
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
  /** @type {Array<{ name: string, error: string }>} */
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

/**
 * @param {{ modelContext?: WebMcpModelContext | null, piiOptions?: PiiOptions }} [options]
 */
export function createScopedWebMcpController({ modelContext = null, piiOptions = {} } = {}) {
  const mc = modelContext || getModelContext();
  /** @type {AbortController | null} */
  let coreController = null;
  /** @type {AbortController | null} */
  let scopedController = null;
  /** @type {string | null} */
  let currentScopeKey = null;

  /**
   * @param {WebMcpToolDefinition[]} tools
   * @param {WebMcpBatchOptions} [opts]
   * @returns {WebMcpBatchResult}
   */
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

  /**
   * @param {string | null} scopeKey
   * @param {WebMcpToolDefinition[]} tools
   * @param {WebMcpBatchOptions} [opts]
   * @returns {WebMcpBatchResult}
   */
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
