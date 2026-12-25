/**
 * Serialização segura e sem dados pessoais em fragmento de URL (`#...&s=...` ou `#s=...`).
 * Nunca utiliza query strings (`?`) para manter dados 100% no aparelho.
 */

import { containsPiiInInput } from "./pii-guard.js";

export const MAX_SHARE_PAYLOAD_CHARS = 4096;

export function base64UrlEncodeUtf8(text) {
  const bytes = new TextEncoder().encode(String(text ?? ""));
  let bin = "";
  for (const byte of bytes) {
    bin += String.fromCharCode(byte);
  }
  return btoa(bin).replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/g, "");
}

export function base64UrlDecodeUtf8(encoded) {
  const normalized = String(encoded ?? "")
    .trim()
    .replaceAll("-", "+")
    .replaceAll("_", "/");
  if (!normalized || !/^[A-Za-z0-9+/]+$/.test(normalized)) {
    throw new Error("Codificação Base64URL inválida.");
  }
  const padLen = (4 - (normalized.length % 4)) % 4;
  const bin = atob(normalized + "=".repeat(padLen));
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i += 1) {
    bytes[i] = bin.charCodeAt(i);
  }
  return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
}

export function sanitizeShareFields(
  fields,
  { allowedFieldIds = null, defaultFields = null, piiOptions = {} } = {},
) {
  if (!fields || typeof fields !== "object" || Array.isArray(fields)) {
    return {};
  }
  const clean = {};
  for (const [k, v] of Object.entries(fields)) {
    if (allowedFieldIds && !allowedFieldIds.has(k)) continue;
    const piiReason = containsPiiInInput({ [k]: v }, new Set(), piiOptions);
    if (piiReason) {
      throw new Error(piiReason);
    }
    if (v === undefined || v === null || v === "") continue;
    if (defaultFields && Object.prototype.hasOwnProperty.call(defaultFields, k)) {
      if (String(v) === String(defaultFields[k])) continue;
    }
    clean[k] = v;
  }
  return clean;
}

export function encodeSharePayload(
  payload,
  { maxChars = MAX_SHARE_PAYLOAD_CHARS, piiOptions = {} } = {},
) {
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
    throw new Error("Dados compartilháveis inválidos.");
  }
  const piiReason = containsPiiInInput(payload, new Set(), piiOptions);
  if (piiReason) {
    throw new Error(piiReason);
  }
  const jsonText = JSON.stringify(payload);
  if (jsonText.length > maxChars) {
    throw new Error("Estado compartilhado excede o tamanho máximo permitido.");
  }
  return base64UrlEncodeUtf8(jsonText);
}

export function decodeSharePayload(
  encoded,
  { maxChars = MAX_SHARE_PAYLOAD_CHARS, piiOptions = {} } = {},
) {
  if (typeof encoded !== "string" || !encoded || encoded.length > maxChars * 6) {
    return null;
  }
  try {
    const jsonText = base64UrlDecodeUtf8(encoded);
    if (jsonText.length > maxChars) {
      return null;
    }
    const parsed = JSON.parse(jsonText);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      return null;
    }
    if (containsPiiInInput(parsed, new Set(), piiOptions)) {
      return null;
    }
    return parsed;
  } catch {
    return null;
  }
}

export function buildFragmentShareUrl({
  baseUrl = "",
  slug = "",
  payload = {},
  format = "slug_and_s",
  maxChars = MAX_SHARE_PAYLOAD_CHARS,
  piiOptions = {},
} = {}) {
  const encoded = encodeSharePayload(payload, { maxChars, piiOptions });
  const cleanBase = String(baseUrl || "").split("#")[0].split("?")[0];
  const cleanSlug = String(slug || "").replace(/^#/, "").trim();
  const fragment =
    format === "s_only" || !cleanSlug ? `#s=${encoded}` : `#${cleanSlug}&s=${encoded}`;
  return `${cleanBase}${fragment}`;
}

export function parseFragmentShareHash(
  rawHash,
  { maxChars = MAX_SHARE_PAYLOAD_CHARS, piiOptions = {} } = {},
) {
  if (typeof rawHash !== "string" || !rawHash.startsWith("#")) {
    return null;
  }
  const trimmed = rawHash.slice(1).trim();
  if (!trimmed) return null;

  const ampParts = trimmed.split("&");
  let slug = null;
  let encoded = null;

  for (const part of ampParts) {
    if (part.startsWith("s=")) {
      encoded = part.slice(2);
    } else if (!slug && !part.includes("=")) {
      slug = part;
    }
  }

  if (!encoded) {
    const params = new URLSearchParams(trimmed);
    encoded = params.get("s");
  }
  if (!encoded) return null;

  const payload = decodeSharePayload(encoded, { maxChars, piiOptions });
  if (!payload) return null;

  return { slug, s: encoded, payload };
}
