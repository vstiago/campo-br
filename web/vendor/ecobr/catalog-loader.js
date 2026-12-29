// @ts-check
/**
 * Carregador seguro de catálogos e shards offline com validação de URL,
 * integridade SHA-256/tamanho ANTES da descompressão gzip limitada e Cache API.
 * Compatível com navegadores modernos e Node.js >= 22 (WebCrypto + DecompressionStream).
 */

const SHA256_HEX_RE = /^[0-9a-f]{64}$/;
const DATA_URL_CTRL_CHAR_RE = /[\u0000-\u001f\u007f-\u009f\u200b\ufeff]/;
const DATA_URL_SCHEME_RE = /^[A-Za-z][A-Za-z0-9+.-]*:/;
const DATA_URL_PARENT_SEG_RE = /(?:^|\/)\.\.(?:\/|$)/;
const DATA_URL_DOT_SEG_RE = /(?:^|\/)\.\.?(?:\/|$)/;
const DEFAULT_MAX_DECOMPRESSED_BYTES = 64 * 1024 * 1024;

/**
 * Converte ArrayBuffer ou ArrayBufferView em Uint8Array sem copiar quando possível.
 * @param {ArrayBuffer | ArrayBufferView} input
 * @param {string} [label]
 * @returns {Uint8Array<ArrayBuffer>}
 */
function toUint8Array(input, label = "bytes") {
  if (input instanceof ArrayBuffer) {
    return new Uint8Array(input);
  }
  if (ArrayBuffer.isView(input)) {
    const copy = new Uint8Array(input.byteLength);
    copy.set(new Uint8Array(input.buffer, input.byteOffset, input.byteLength));
    return copy;
  }
  throw new TypeError(`'${label}' deve ser ArrayBuffer ou ArrayBufferView.`);
}

/**
 * Decodifica percent-encoding iterativamente com limite fixo de passadas,
 * falhando fechado em sequências inválidas ou aninhamento excessivo.
 * @param {string} raw
 * @param {string} [label]
 * @param {number} [maxPasses]
 * @returns {string}
 */
export function decodeUrlIteratively(raw, label = "baseUrl", maxPasses = 5) {
  let current = raw;
  for (let pass = 0; pass < maxPasses; pass += 1) {
    let next;
    try {
      next = decodeURIComponent(current);
    } catch {
      throw new Error(`'${label}' contém codificação percentual inválida: '${raw}'.`);
    }
    if (next === current) {
      return current;
    }
    current = next;
  }
  throw new Error(`'${label}' contém codificação percentual aninhada excessiva.`);
}

/**
 * Valida `baseUrl` para datasets offline (HTTPS, HTTP de mesma origem ou caminho relativo seguro).
 * Bloqueia HTTP cross-origin (ou sem origem), protocol-relative (`//`), traversal (`.`/`..`),
 * esquemas inseguros, backslashes, credenciais embutidas, query/fragment, caracteres de controle,
 * portas com zero à esquerda e variantes percent-encoded (inclusive duplamente codificadas).
 * @param {string} rawUrl
 * @param {{ trailingSlash?: boolean }} [options]
 * @returns {string}
 */
export function validateSafeDataBaseUrl(rawUrl, { trailingSlash = false } = {}) {
  if (typeof rawUrl !== "string" || rawUrl.trim() === "") {
    throw new TypeError("'baseUrl' deve ser string não vazia.");
  }
  if (DATA_URL_CTRL_CHAR_RE.test(rawUrl)) {
    throw new Error("'baseUrl' não pode conter caracteres de controle.");
  }
  const trimmed = rawUrl.trim();
  if (trimmed !== rawUrl) {
    throw new Error("'baseUrl' não pode conter espaços nas extremidades.");
  }
  if (trimmed.includes("\\")) {
    throw new Error("'baseUrl' não pode conter barra invertida ('\\').");
  }
  if (trimmed.includes("?") || trimmed.includes("#")) {
    throw new Error("'baseUrl' não pode conter query string ('?') ou fragmento ('#').");
  }
  const decoded = decodeUrlIteratively(trimmed, "baseUrl");
  if (
    decoded.includes("\\") ||
    decoded.includes("?") ||
    decoded.includes("#") ||
    DATA_URL_CTRL_CHAR_RE.test(decoded) ||
    decoded !== decoded.trim()
  ) {
    throw new Error("'baseUrl' contém sequência de caminho insegura.");
  }

  if (DATA_URL_SCHEME_RE.test(trimmed) || DATA_URL_SCHEME_RE.test(decoded)) {
    const lowerTrimmed = trimmed.toLowerCase();
    const isHttps = lowerTrimmed.startsWith("https://");
    const isHttp = lowerTrimmed.startsWith("http://");
    if (!isHttps && !isHttp) {
      throw new Error(
        `'baseUrl' deve usar HTTPS, HTTP de mesma origem ou caminho relativo seguro (recebido: '${trimmed}').`,
      );
    }
    const schemeLen = isHttps ? "https://".length : "http://".length;
    const rawAuthority = trimmed.slice(schemeLen).split(/[/?#]/, 1)[0];
    if (!rawAuthority || rawAuthority.includes("@")) {
      throw new Error("'baseUrl' não pode conter credenciais embutidas.");
    }
    const decodedAuthority = decodeUrlIteratively(rawAuthority, "baseUrl");
    if (decodedAuthority.includes("@")) {
      throw new Error("'baseUrl' não pode conter credenciais embutidas.");
    }
    const rawPortMatch = /:(\d+)$/.exec(rawAuthority);
    const decodedPortMatch = /:(\d+)$/.exec(decodedAuthority);
    if (
      (rawPortMatch && rawPortMatch[1].startsWith("0")) ||
      (decodedPortMatch && decodedPortMatch[1].startsWith("0"))
    ) {
      throw new Error("'baseUrl' absoluta não pode conter porta com zero à esquerda.");
    }
    let parsed;
    try {
      parsed = new URL(trimmed);
    } catch {
      throw new Error(`'baseUrl' absoluta inválida: '${trimmed}'.`);
    }
    if (!parsed.hostname) {
      throw new Error(`'baseUrl' absoluta inválida (host ausente): '${trimmed}'.`);
    }
    if (isHttp) {
      const currentOrigin =
        typeof globalThis.location?.origin === "string" ? globalThis.location.origin : "";
      if (
        !currentOrigin ||
        currentOrigin === "null" ||
        parsed.protocol !== "http:" ||
        parsed.origin !== currentOrigin
      ) {
        throw new Error(
          `'baseUrl' HTTP só é permitida na mesma origem (use HTTPS para origens externas; recebido: '${trimmed}').`,
        );
      }
    } else if (parsed.protocol !== "https:") {
      throw new Error(`'baseUrl' HTTPS inválida: '${trimmed}'.`);
    }
    if (parsed.username || parsed.password) {
      throw new Error("'baseUrl' não pode conter credenciais embutidas.");
    }
    const rawPathPart = trimmed.slice(schemeLen).split("/").slice(1).join("/");
    const decodedPathPart = decodeUrlIteratively(rawPathPart, "baseUrl");
    if (
      DATA_URL_DOT_SEG_RE.test(rawPathPart) ||
      DATA_URL_DOT_SEG_RE.test(parsed.pathname) ||
      DATA_URL_DOT_SEG_RE.test(decodedPathPart)
    ) {
      throw new Error("'baseUrl' não pode conter segmento '.' ou '..'.");
    }
  } else {
    if (trimmed.startsWith("//") || decoded.startsWith("//")) {
      throw new Error("'baseUrl' protocol-relative não é permitido; use HTTPS ou caminho relativo.");
    }
    if (DATA_URL_PARENT_SEG_RE.test(trimmed) || DATA_URL_PARENT_SEG_RE.test(decoded)) {
      throw new Error("'baseUrl' relativa não pode conter segmento '..'.");
    }
    // Permite apenas um prefixo literal "./" no início; demais segmentos "." (ou "%2e") são rejeitados.
    const rawRest = trimmed.startsWith("./") ? trimmed.slice(2) : trimmed;
    if (trimmed.startsWith("./") && rawRest.startsWith("/")) {
      throw new Error("'baseUrl' relativa degenerada não é permitida (use './caminho').");
    }
    const decodedRest = decodeUrlIteratively(rawRest, "baseUrl");
    if (DATA_URL_DOT_SEG_RE.test(rawRest) || DATA_URL_DOT_SEG_RE.test(decodedRest)) {
      throw new Error("'baseUrl' relativa não pode conter segmento '.' ou '..'.");
    }
  }
  const normalized = trimmed.replace(/\/+$/, "");
  if (normalized === "" || normalized === ".") {
    throw new Error(`'baseUrl' relativa degenerada não é permitida: '${rawUrl}'.`);
  }
  return trailingSlash ? `${normalized}/` : normalized;
}

/**
 * Calcula digest SHA-256 hexadecimal em minúsculas usando WebCrypto (`crypto.subtle`).
 * @param {ArrayBuffer | ArrayBufferView} bytes
 * @returns {Promise<string>}
 */
export async function sha256Hex(bytes) {
  const data = toUint8Array(bytes, "bytes");
  const subtle = globalThis.crypto?.subtle;
  if (!subtle || typeof subtle.digest !== "function") {
    throw new Error("WebCrypto (crypto.subtle.digest) indisponível neste ambiente.");
  }
  const digestBuffer = await subtle.digest("SHA-256", data);
  const digestBytes = new Uint8Array(digestBuffer);
  let hex = "";
  for (let i = 0; i < digestBytes.length; i += 1) {
    hex += digestBytes[i].toString(16).padStart(2, "0");
  }
  return hex;
}

/**
 * Comparação em tempo constante de strings ASCII de mesmo comprimento.
 * @param {string} a
 * @param {string} b
 * @returns {boolean}
 */
function equalConstantTime(a, b) {
  if (a.length !== b.length) {
    return false;
  }
  let diff = 0;
  for (let i = 0; i < a.length; i += 1) {
    diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  }
  return diff === 0;
}

/**
 * Valida tamanho (opcional) e SHA-256 hexadecimal obrigatório (64 chars) de bytes brutos.
 * @param {ArrayBuffer | ArrayBufferView} bytes
 * @param {{ expectedSha256: string, expectedSizeBytes?: number, label?: string }} options
 * @returns {Promise<Uint8Array<ArrayBuffer>>}
 */
export async function verifyBytesIntegrity(
  bytes,
  { expectedSha256, expectedSizeBytes, label = "recurso" },
) {
  if (typeof expectedSha256 !== "string") {
    throw new Error(`SHA-256 esperado ausente ou inválido para '${label}'.`);
  }
  const normalizedExpected = expectedSha256.trim().toLowerCase();
  if (!SHA256_HEX_RE.test(normalizedExpected)) {
    throw new Error(`SHA-256 esperado inválido (64 hex) para '${label}'.`);
  }
  const data = toUint8Array(bytes, label);
  if (expectedSizeBytes !== undefined) {
    if (
      typeof expectedSizeBytes !== "number" ||
      !Number.isSafeInteger(expectedSizeBytes) ||
      expectedSizeBytes <= 0
    ) {
      throw new Error(`Tamanho esperado inválido para '${label}'.`);
    }
    if (data.byteLength !== expectedSizeBytes) {
      throw new Error(
        `Tamanho divergente para '${label}': esperado ${expectedSizeBytes} bytes, recebido ${data.byteLength} bytes.`,
      );
    }
  }
  const actualSha = await sha256Hex(data);
  if (!equalConstantTime(actualSha, normalizedExpected)) {
    throw new Error(
      `SHA-256 divergente para '${label}': esperado ${normalizedExpected}, obtido ${actualSha}.`,
    );
  }
  return data;
}

/**
 * Descomprime bytes gzip com verificação de magic bytes e limite estrito incremental
 * para bloquear gzip bombs no navegador.
 * @param {ArrayBuffer | ArrayBufferView} bytes
 * @param {{ maxDecompressedBytes?: number, label?: string }} [options]
 * @returns {Promise<Uint8Array<ArrayBuffer>>}
 */
export async function gunzipBytes(
  bytes,
  { maxDecompressedBytes = DEFAULT_MAX_DECOMPRESSED_BYTES, label = "recurso" } = {},
) {
  if (
    typeof maxDecompressedBytes !== "number" ||
    !Number.isSafeInteger(maxDecompressedBytes) ||
    maxDecompressedBytes <= 0
  ) {
    throw new Error(`'maxDecompressedBytes' inválido para '${label}'.`);
  }
  const data = toUint8Array(bytes, label);
  if (data.byteLength < 2 || data[0] !== 0x1f || data[1] !== 0x8b) {
    throw new Error(`Conteúdo de '${label}' não é um arquivo gzip válido.`);
  }
  if (typeof globalThis.DecompressionStream !== "function") {
    throw new Error("DecompressionStream('gzip') indisponível neste ambiente.");
  }

  const stream = new globalThis.DecompressionStream("gzip");
  const writer = stream.writable.getWriter();
  const writePromise = writer.write(data).then(
    () => writer.close(),
    (err) => {
      throw err;
    },
  );
  // Evita unhandledRejection caso reader.cancel() interrompa a escrita antes do fim.
  writePromise.catch(() => {});

  const reader = stream.readable.getReader();
  /** @type {Uint8Array[]} */
  const chunks = [];
  let total = 0;
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) {
        break;
      }
      if (value) {
        total += value.byteLength;
        if (total > maxDecompressedBytes) {
          await reader.cancel("maxDecompressedBytes exceeded").catch(() => {});
          throw new Error(
            `Descompressão gzip de '${label}' excedeu limite seguro (${maxDecompressedBytes} bytes).`,
          );
        }
        chunks.push(value);
      }
    }
    await writePromise;
  } catch (err) {
    await reader.cancel().catch(() => {});
    throw err;
  } finally {
    reader.releaseLock();
  }

  const out = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) {
    out.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return out;
}

/**
 * Verifica tamanho + SHA-256 ESTRITAMENTE ANTES de descomprimir o gzip e fazer JSON.parse.
 * @param {ArrayBuffer | ArrayBufferView} bytes
 * @param {{ expectedSha256: string, expectedSizeBytes?: number, maxDecompressedBytes?: number, label?: string }} options
 * @returns {Promise<any>}
 */
export async function verifyAndGunzipJson(
  bytes,
  {
    expectedSha256,
    expectedSizeBytes,
    maxDecompressedBytes = DEFAULT_MAX_DECOMPRESSED_BYTES,
    label = "recurso",
  },
) {
  const verified = await verifyBytesIntegrity(bytes, {
    expectedSha256,
    expectedSizeBytes,
    label,
  });
  const plain = await gunzipBytes(verified, { maxDecompressedBytes, label });
  const text = new TextDecoder("utf-8", { fatal: true }).decode(plain);
  return JSON.parse(text);
}

/**
 * Lê bytes armazenados na Cache API se disponível; retorna null em qualquer indisponibilidade.
 * @param {string} url
 * @param {string} cacheName
 * @returns {Promise<Uint8Array<ArrayBuffer> | null>}
 */
export async function readCachedBytes(url, cacheName) {
  const cacheStorage = globalThis.caches;
  if (!cacheStorage || typeof cacheStorage.open !== "function" || !cacheName) {
    return null;
  }
  try {
    const cache = await cacheStorage.open(cacheName);
    const match = await cache.match(url);
    if (!match || !match.ok) {
      return null;
    }
    const buf = await match.arrayBuffer();
    return new Uint8Array(buf);
  } catch {
    return null;
  }
}

/**
 * Persiste bytes já verificados na Cache API, ignorando falhas de quota/indisponibilidade.
 * @param {string} url
 * @param {string} cacheName
 * @param {ArrayBuffer | ArrayBufferView} bytes
 * @param {{ contentType?: string }} [options]
 * @returns {Promise<boolean>}
 */
export async function writeVerifiedCacheBytes(
  url,
  cacheName,
  bytes,
  { contentType = "application/gzip" } = {},
) {
  const cacheStorage = globalThis.caches;
  if (!cacheStorage || typeof cacheStorage.open !== "function" || !cacheName) {
    return false;
  }
  try {
    const data = toUint8Array(bytes, "cacheBytes");
    const cache = await cacheStorage.open(cacheName);
    const response = new Response(data, {
      status: 200,
      headers: { "Content-Type": contentType },
    });
    await cache.put(url, response);
    return true;
  } catch {
    return false;
  }
}

/**
 * Fluxo completo offline-first: lê cache -> verifica SHA-256/tamanho -> em falha ou miss
 * busca rede (com limite streaming pré-hash `maxRawBytes`, sem retentar HTTP 4xx determinístico,
 * e 1 retry `cache: "no-store"` em cache obsoleto/corrompido ou 5xx/rede/integridade) ->
 * verifica -> parseia (com ou sem gunzip) -> valida -> grava bytes verificados no cache.
 * @param {string} url
 * @param {{
 *   cacheName?: string,
 *   expectedSha256: string,
 *   expectedSizeBytes?: number,
 *   maxRawBytes?: number,
 *   maxDecompressedBytes?: number,
 *   label?: string,
 *   validator?: (parsed: any) => void,
 *   gzip?: boolean,
 *   fetchImpl?: typeof globalThis.fetch,
 *   initialFetchCache?: RequestCache,
 * }} options
 * @returns {Promise<any>}
 */
export async function fetchVerifyAndCacheJson(
  url,
  {
    cacheName = "",
    expectedSha256,
    expectedSizeBytes,
    maxRawBytes,
    maxDecompressedBytes = DEFAULT_MAX_DECOMPRESSED_BYTES,
    label = "recurso",
    validator,
    gzip = true,
    fetchImpl,
    initialFetchCache,
  },
) {
  const rawLimit = maxRawBytes ?? expectedSizeBytes ?? DEFAULT_MAX_DECOMPRESSED_BYTES;
  if (!Number.isInteger(rawLimit) || rawLimit < 0) {
    throw new RangeError(`maxRawBytes inválido para '${label}': esperado inteiro >= 0.`);
  }

  /**
   * @param {Uint8Array<ArrayBuffer>} rawBytes
   * @returns {Promise<{ parsed: any, verified: Uint8Array<ArrayBuffer> }>}
   */
  const decodeVerified = async (rawBytes) => {
    const verified = await verifyBytesIntegrity(rawBytes, {
      expectedSha256,
      expectedSizeBytes,
      label,
    });
    const plain = gzip
      ? await gunzipBytes(verified, { maxDecompressedBytes, label })
      : verified;
    const text = new TextDecoder("utf-8", { fatal: true }).decode(plain);
    const parsed = JSON.parse(text);
    if (typeof validator === "function") {
      validator(parsed);
    }
    return { parsed, verified };
  };

  let hadCachedEntry = false;
  if (cacheName) {
    const cached = await readCachedBytes(url, cacheName);
    if (cached) {
      hadCachedEntry = true;
      try {
        const { parsed } = await decodeVerified(cached);
        return parsed;
      } catch {
        // Cache corrompido ou obsoleto: segue para refetch único com no-store.
      }
    }
  }

  const doFetch = fetchImpl ?? globalThis.fetch;
  if (typeof doFetch !== "function") {
    throw new Error(`Fetch indisponível para carregar '${label}'.`);
  }

  /**
   * @param {RequestInit | undefined} init
   * @returns {Promise<Uint8Array<ArrayBuffer>>}
   */
  const fetchBytes = async (init) => {
    const resp = await doFetch(url, init);
    if (!resp.ok) {
      const httpErr = /** @type {Error & { httpStatus?: number }} */ (
        new Error(`Falha ao carregar '${label}' (HTTP ${resp.status}).`)
      );
      httpErr.httpStatus = resp.status;
      throw httpErr;
    }
    const makeOverflowError = () => {
      const err = /** @type {Error & { noRetry?: boolean }} */ (
        new Error(`Resposta bruta de '${label}' excedeu limite seguro (${rawLimit} bytes).`)
      );
      err.noRetry = true;
      return err;
    };
    const contentLengthHeader = resp.headers?.get?.("content-length");
    if (contentLengthHeader && /^\d+$/.test(contentLengthHeader.trim())) {
      const declared = Number(contentLengthHeader.trim());
      if (Number.isFinite(declared) && declared > rawLimit) {
        await resp.body?.cancel?.().catch(() => {});
        throw makeOverflowError();
      }
    }
    if (resp.body && typeof resp.body.getReader === "function") {
      const reader = resp.body.getReader();
      /** @type {Uint8Array[]} */
      const chunks = [];
      let total = 0;
      try {
        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          if (!value) continue;
          const chunk = value instanceof Uint8Array ? value : new Uint8Array(value);
          total += chunk.byteLength;
          if (total > rawLimit) {
            await reader.cancel().catch(() => {});
            throw makeOverflowError();
          }
          chunks.push(chunk);
        }
      } finally {
        reader.releaseLock?.();
      }
      const out = new Uint8Array(total);
      let offset = 0;
      for (const chunk of chunks) {
        out.set(chunk, offset);
        offset += chunk.byteLength;
      }
      return out;
    }
    const buf = await resp.arrayBuffer();
    if (buf.byteLength > rawLimit) {
      throw makeOverflowError();
    }
    return new Uint8Array(buf);
  };

  let lastErr;
  /** @type {RequestInit[]} */
  const attempts = hadCachedEntry
    ? [{ cache: "no-store" }]
    : [initialFetchCache ? { cache: initialFetchCache } : {}, { cache: "no-store" }];
  for (let i = 0; i < attempts.length; i += 1) {
    try {
      const raw = await fetchBytes(attempts[i]);
      const { parsed, verified } = await decodeVerified(raw);
      if (cacheName) {
        await writeVerifiedCacheBytes(url, cacheName, verified, {
          contentType: gzip ? "application/gzip" : "application/json; charset=utf-8",
        });
      }
      return parsed;
    } catch (err) {
      lastErr = err;
      const meta = /** @type {{ httpStatus?: number, noRetry?: boolean }} */ (err);
      if (meta?.noRetry) {
        break;
      }
      if (
        !hadCachedEntry &&
        typeof meta?.httpStatus === "number" &&
        meta.httpStatus >= 400 &&
        meta.httpStatus < 500
      ) {
        break;
      }
    }
  }
  throw lastErr ?? new Error(`Falha ao carregar e validar '${label}'.`);
}
