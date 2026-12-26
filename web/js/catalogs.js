/**
 * Carregador seguro de catálogos estáticos com verificação SHA-256 (SubtleCrypto)
 * ANTES da descompressão nativa (`DecompressionStream("gzip")`) e persistência em Cache API.
 *
 * Zero dependências externas, compatível com navegador e Node v22 (via WebCrypto).
 */

import { normalizeText } from "./money.js";

export const ZARC_CACHE_NAME = "campo-br-zarc-runtime";
export const PNCP_CACHE_NAME = "campo-br-pncp-runtime";
export const VTN_CACHE_NAME = "campo-br-vtn-runtime";
export const SISSER_CACHE_NAME = "campo-br-sisser-runtime";
export const CULTIVARES_CACHE_NAME = "campo-br-cultivares-runtime";
export const APP_ROOT_URL = new URL("../", import.meta.url);

const VALID_UFS = new Set([
  "AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT",
  "PA", "PB", "PE", "PI", "PR", "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO",
]);

const memCache = {
  params: null,
  municipiosManifest: null,
  municipios: null,
  byCode: null,
  zarcManifest: null,
  zarcShards: new Map(),
  pncpManifest: null,
  pncpShards: new Map(),
  vtnManifest: null,
  vtnData: null,
  sisserManifest: null,
  sisserData: null,
  cultivaresManifest: null,
  cultivaresData: null,
};

function resolveDataUrl(relPath) {
  return new URL(relPath, APP_ROOT_URL).href;
}

function bytesToHex(buffer) {
  const arr = new Uint8Array(buffer);
  let out = "";
  for (let i = 0; i < arr.length; i += 1) {
    out += arr[i].toString(16).padStart(2, "0");
  }
  return out;
}

/**
 * Calcula SHA-256 hexadecimal via WebCrypto (`crypto.subtle.digest`).
 */
export async function sha256Hex(arrayBuffer) {
  const digest = await globalThis.crypto.subtle.digest("SHA-256", arrayBuffer);
  return bytesToHex(digest).toLowerCase();
}

/**
 * Verifica integridade (tamanho e SHA-256) ANTES de descomprimir com DecompressionStream('gzip').
 */
export async function verifyAndGunzipJson(gzBytes, { expectedSha256, expectedSizeBytes, label }) {
  const raw =
    gzBytes instanceof ArrayBuffer
      ? new Uint8Array(gzBytes)
      : new Uint8Array(gzBytes.buffer, gzBytes.byteOffset, gzBytes.byteLength);
  const expSize = Number(expectedSizeBytes);
  if (!Number.isInteger(expSize) || expSize <= 0) {
    throw new Error(`Manifesto sem tamanho esperado válido para ${label}.`);
  }
  if (raw.byteLength !== expSize) {
    throw new Error(
      `Integridade rejeitada para ${label}: tamanho esperado ${expSize} bytes, obtido ${raw.byteLength} bytes.`,
    );
  }
  if (!expectedSha256) {
    throw new Error(`Manifesto sem SHA-256 obrigatório para ${label}.`);
  }
  const actualSha = await sha256Hex(raw);
  const expSha = String(expectedSha256).trim().toLowerCase();
  if (actualSha !== expSha) {
    throw new Error(
      `SHA-256 inválido para ${label}: esperado ${expSha}, obtido ${actualSha}.`,
    );
  }
  if (typeof globalThis.DecompressionStream !== "function") {
    throw new Error("Navegador sem suporte a DecompressionStream('gzip'). Atualize o navegador.");
  }
  const stream = new Response(raw).body.pipeThrough(new globalThis.DecompressionStream("gzip"));
  const text = await new Response(stream).text();
  return JSON.parse(text);
}

async function readCachedBytes(url, cacheName) {
  if (typeof globalThis.caches === "undefined" || !cacheName) return null;
  try {
    const cache = await globalThis.caches.open(cacheName);
    const cached = await cache.match(url);
    if (cached && cached.ok) {
      return await cached.arrayBuffer();
    }
  } catch {
    // Cache API indisponível (ex.: aba anônima restrita).
  }
  return null;
}

async function writeVerifiedCacheBytes(url, cacheName, rawBytes) {
  if (typeof globalThis.caches === "undefined" || !cacheName) return;
  try {
    const cache = await globalThis.caches.open(cacheName);
    await cache.put(
      url,
      new Response(rawBytes.slice(0), {
        status: 200,
        headers: { "Content-Type": "application/gzip" },
      }),
    );
  } catch {
    // Ignora falha de cota no armazenamento local.
  }
}

async function fetchBytes(url, fetchInit = undefined) {
  const resp = fetchInit ? await fetch(url, fetchInit) : await fetch(url);
  if (!resp.ok) {
    throw new Error(`Falha ao baixar ${url} (HTTP ${resp.status}).`);
  }
  return await resp.arrayBuffer();
}

async function fetchBytesWithOptionalCache(url, cacheName = null) {
  const cached = await readCachedBytes(url, cacheName);
  if (cached) return { buf: cached, fromCache: true };
  return { buf: await fetchBytes(url), fromCache: false };
}

async function fetchVerifyAndCacheGz(url, cacheName, verifyOpts, validator = null) {
  const { buf, fromCache } = await fetchBytesWithOptionalCache(url, cacheName);
  try {
    const parsed = await verifyAndGunzipJson(buf, verifyOpts);
    if (validator) validator(parsed);
    if (!fromCache) {
      await writeVerifiedCacheBytes(url, cacheName, buf);
    }
    return parsed;
  } catch (err) {
    if (!fromCache) throw err;
    // Cache local corrompido/obsoleto: refaz 1 fetch na rede sem cache HTTP e revalida antes de gravar.
    const freshBuf = await fetchBytes(url, { cache: "no-store" });
    const parsed = await verifyAndGunzipJson(freshBuf, verifyOpts);
    if (validator) validator(parsed);
    await writeVerifiedCacheBytes(url, cacheName, freshBuf);
    return parsed;
  }
}

export async function loadParamsPayload() {
  if (memCache.params) return memCache.params;
  const resp = await fetch(resolveDataUrl("data/params.json"));
  if (!resp.ok) {
    throw new Error(`Não foi possível carregar data/params.json (HTTP ${resp.status}).`);
  }
  memCache.params = await resp.json();
  return memCache.params;
}

function decodeMunicipiosPayload(payload) {
  const units = payload.units;
  const latLonScale = Number(units.lat_lon_scale);
  const mfScale = BigInt(units.mf_scale);
  const fmpScale = BigInt(units.fmp_scale);
  const adaptaScale = Number(units.adapta_scale);
  const bits = units.flags_bits;
  const bitAmz = Number(bits.amazonia_legal);
  const bitSud = Number(bits.sudene);
  const bitSemi = Number(bits.semiarido);

  const { ufs, mf_sources: mfSources, biomas, adapta_classes: adaptaClasses } = payload.dicts;
  const [
    cCode, cName, cUf, cLat, cLon, cMf, cFmp, cMfSrc, cBioma, cFlags,
    cSecaCnt, cExcCnt, cSecaLast, cAdPres, cAd2030, cAd2050, cAdCls,
  ] = payload.data;

  const scaleIntToDecStr = (val, scaleBig) => {
    if (val === null || val === undefined) return null;
    if (scaleBig === 1n) return String(val);
    const n = BigInt(val);
    const neg = n < 0n;
    const abs = neg ? -n : n;
    const sStr = scaleBig.toString();
    const places = sStr.length - 1;
    const digits = abs.toString().padStart(places + 1, "0");
    return `${neg ? "-" : ""}${digits.slice(0, -places)}.${digits.slice(-places)}`;
  };

  const scaleAdapta = (val) => {
    if (val === null || val === undefined) return null;
    return scaleIntToDecStr(val, BigInt(adaptaScale));
  };

  const all = [];
  const byCode = new Map();
  for (let i = 0; i < cCode.length; i += 1) {
    const flags = Number(cFlags[i]);
    const item = {
      code_muni: Number(cCode[i]),
      name: String(cName[i]),
      norm_name: normalizeText(cName[i]),
      uf: ufs[Number(cUf[i])],
      centroid_lat: Number(cLat[i]) / latLonScale,
      centroid_lon: Number(cLon[i]) / latLonScale,
      mf_ha: scaleIntToDecStr(cMf[i], mfScale),
      fmp_ha: scaleIntToDecStr(cFmp[i], fmpScale),
      mf_source: mfSources[Number(cMfSrc[i])],
      bioma: biomas[Number(cBioma[i])],
      amazonia_legal: Boolean(flags & bitAmz),
      sudene: Boolean(flags & bitSud),
      semiarido: Boolean(flags & bitSemi),
      s2id_seca_count: Number(cSecaCnt[i]),
      s2id_excesso_hidrico_count: Number(cExcCnt[i]),
      s2id_seca_ultimo_ano: cSecaLast[i] === null ? null : Number(cSecaLast[i]),
      adapta_drought_present: scaleAdapta(cAdPres[i]),
      adapta_drought_2030_pess: scaleAdapta(cAd2030[i]),
      adapta_drought_2050_pess: scaleAdapta(cAd2050[i]),
      adapta_drought_class: cAdCls[i] === null ? null : adaptaClasses[Number(cAdCls[i])],
    };
    all.push(item);
    byCode.set(item.code_muni, item);
  }
  return { all, byCode };
}

export async function loadMunicipiosCatalog() {
  if (memCache.municipios) {
    return { manifest: memCache.municipiosManifest, all: memCache.municipios, byCode: memCache.byCode };
  }
  const manResp = await fetch(resolveDataUrl("data/municipios-manifest.json"));
  if (!manResp.ok) {
    throw new Error(`Não foi possível carregar data/municipios-manifest.json (HTTP ${manResp.status}).`);
  }
  const manifest = await manResp.json();
  const artifact = manifest.artifact;
  const gzBuf = await fetchBytes(resolveDataUrl(`data/${artifact.filename}`));
  const payload = await verifyAndGunzipJson(gzBuf, {
    expectedSha256: artifact.sha256,
    expectedSizeBytes: artifact.size_bytes,
    label: artifact.filename,
  });
  const { all, byCode } = decodeMunicipiosPayload(payload);
  memCache.municipiosManifest = manifest;
  memCache.municipios = all;
  memCache.byCode = byCode;
  return { manifest, all, byCode };
}

export function searchMunicipiosInMemory(all, query, limit = 15) {
  const q = String(query ?? "").trim();
  if (!q) return [];
  if (/^\d{7}$/.test(q)) {
    const code = Number(q);
    return all.filter((m) => m.code_muni === code).slice(0, limit);
  }
  const norm = normalizeText(q);
  if (!norm) return [];
  const exact = [];
  const prefix = [];
  const contains = [];
  for (const m of all) {
    const label = `${m.norm_name} ${m.uf.toLowerCase()}`;
    if (m.norm_name === norm || label === norm) exact.push(m);
    else if (m.norm_name.startsWith(norm)) prefix.push(m);
    else if (m.norm_name.includes(norm) || label.includes(norm)) contains.push(m);
  }
  return [...exact, ...prefix, ...contains].slice(0, limit);
}

export async function loadZarcManifest() {
  if (memCache.zarcManifest) return memCache.zarcManifest;
  const resp = await fetch(resolveDataUrl("data/zarc/zarc-manifest.json"));
  if (!resp.ok) {
    throw new Error(`Não foi possível carregar zarc-manifest.json (HTTP ${resp.status}).`);
  }
  memCache.zarcManifest = await resp.json();
  return memCache.zarcManifest;
}

export async function isZarcUfCached(uf) {
  const code = String(uf || "").trim().toUpperCase();
  if (!VALID_UFS.has(code)) return false;
  if (memCache.zarcShards.has(code)) return true;
  if (typeof globalThis.caches === "undefined") return false;
  try {
    const manifest = await loadZarcManifest();
    const entry = manifest.ufs[code];
    if (!entry) return false;
    const cache = await globalThis.caches.open(ZARC_CACHE_NAME);
    const hit = await cache.match(resolveDataUrl(`data/zarc/${entry.filename}`));
    return Boolean(hit);
  } catch {
    return false;
  }
}

export async function loadZarcShardForUf(uf) {
  const code = String(uf || "").trim().toUpperCase();
  if (!VALID_UFS.has(code)) {
    throw new Error(`UF inválida para shard ZARC: '${uf}'.`);
  }
  if (memCache.zarcShards.has(code)) {
    return memCache.zarcShards.get(code);
  }
  const manifest = await loadZarcManifest();
  const entry = manifest.ufs[code];
  if (!entry) {
    throw new Error(`Shard ZARC não encontrado no manifesto para UF ${code}.`);
  }
  if (!/^zarc-[A-Z]{2}\.json\.gz$/.test(String(entry.filename || ""))) {
    throw new Error(`Nome de shard ZARC inválido no manifesto: '${entry.filename}'.`);
  }
  const url = resolveDataUrl(`data/zarc/${entry.filename}`);
  const { buf: gzBuf, fromCache } = await fetchBytesWithOptionalCache(url, ZARC_CACHE_NAME);
  const shard = await verifyAndGunzipJson(gzBuf, {
    expectedSha256: entry.sha256,
    expectedSizeBytes: entry.size_bytes,
    label: entry.filename,
  });
  if (shard.uf !== code || Number(shard.row_count) !== Number(entry.row_count)) {
    throw new Error(`Metadados divergentes no shard ZARC ${code}.`);
  }
  if (!fromCache) {
    await writeVerifiedCacheBytes(url, ZARC_CACHE_NAME, gzBuf);
  }
  memCache.zarcShards.set(code, shard);
  return shard;
}

/**
 * Consulta opcional de chuva 72h no Open-Meteo estritamente pelo centróide público IBGE.
 * Só deve ser chamada após clique explícito do usuário.
 */
export async function fetchOpenMeteoCentroid72h(muni) {
  const latNum = Number(muni?.centroid_lat);
  const lonNum = Number(muni?.centroid_lon);
  if (
    !Number.isFinite(latNum) ||
    !Number.isFinite(lonNum) ||
    latNum < -90 ||
    latNum > 90 ||
    lonNum < -180 ||
    lonNum > 180
  ) {
    throw new Error("Coordenadas de centróide IBGE inválidas.");
  }
  const lat = latNum.toFixed(4);
  const lon = lonNum.toFixed(4);
  const url = `https://api.open-meteo.com/v1/forecast?latitude=${encodeURIComponent(lat)}&longitude=${encodeURIComponent(lon)}&hourly=precipitation&past_days=3&forecast_days=0&timezone=UTC`;
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 5000);
  try {
    const resp = await fetch(url, { signal: ctrl.signal, redirect: "error" });
    if (!resp.ok) {
      throw new Error(`Open-Meteo retornou HTTP ${resp.status}.`);
    }
    const data = await resp.json();
    const list = data?.hourly?.precipitation;
    if (!Array.isArray(list)) {
      throw new Error("Formato inesperado na resposta do Open-Meteo.");
    }
    const sample = list.slice(-72);
    let tenthsSum = 0;
    let hours = 0;
    for (const v of sample) {
      if (typeof v === "number" && Number.isFinite(v) && v >= 0) {
        tenthsSum += Math.round(v * 10);
        hours += 1;
      }
    }
    const mm = (tenthsSum / 10).toFixed(1).replace(".", ",");
    return { status: "ok", chuva_72h_mm: mm, horas_analisadas: hours };
  } finally {
    clearTimeout(timer);
  }
}

export async function loadPncpManifest() {
  if (memCache.pncpManifest) return memCache.pncpManifest;
  const resp = await fetch(resolveDataUrl("data/pncp/pncp-manifest.json"));
  if (!resp.ok) {
    throw new Error(`Não foi possível carregar pncp-manifest.json (HTTP ${resp.status}).`);
  }
  memCache.pncpManifest = await resp.json();
  return memCache.pncpManifest;
}

export async function loadPncpShardForUf(uf) {
  const code = String(uf || "").trim().toUpperCase();
  if (!VALID_UFS.has(code)) {
    throw new Error(`UF inválida para shard PNCP: '${uf}'.`);
  }
  const manifest = await loadPncpManifest();
  if (manifest.status !== "ok") {
    return { manifest, editais: [], total_uf: 0 };
  }
  const entry = manifest.shards?.[code];
  if (!entry) {
    return { manifest, editais: [], total_uf: 0 };
  }
  if (memCache.pncpShards.has(code)) {
    const cachedShard = memCache.pncpShards.get(code);
    return { manifest, editais: cachedShard.items || [], total_uf: Number(entry.count || 0) };
  }
  if (!/^pncp-[A-Z]{2}\.json\.gz$/.test(String(entry.filename || ""))) {
    throw new Error(`Nome de shard PNCP inválido no manifesto: '${entry.filename}'.`);
  }
  const url = resolveDataUrl(`data/pncp/${entry.filename}`);
  const shard = await fetchVerifyAndCacheGz(
    url,
    PNCP_CACHE_NAME,
    {
      expectedSha256: entry.sha256,
      expectedSizeBytes: entry.size_bytes,
      label: entry.filename,
    },
    (parsed) => {
      if (parsed.uf !== code) {
        throw new Error(`Metadados divergentes no shard PNCP ${code}.`);
      }
    },
  );
  memCache.pncpShards.set(code, shard);
  return { manifest, editais: shard.items || [], total_uf: Number(entry.count || 0) };
}

export async function loadVtnReferencia() {
  if (memCache.vtnData && memCache.vtnManifest) {
    return { manifest: memCache.vtnManifest, data: memCache.vtnData };
  }
  const resp = await fetch(resolveDataUrl("data/vtn/vtn-manifest.json"));
  if (!resp.ok) {
    throw new Error(`Não foi possível carregar vtn-manifest.json (HTTP ${resp.status}).`);
  }
  const manifest = await resp.json();
  memCache.vtnManifest = manifest;
  if (manifest.status !== "ok") {
    memCache.vtnData = {};
    return { manifest, data: memCache.vtnData };
  }
  if (String(manifest.filename || "") !== "vtn-referencia.json.gz") {
    throw new Error(`Nome de arquivo VTN inválido: '${manifest.filename}'.`);
  }
  const url = resolveDataUrl(`data/vtn/${manifest.filename}`);
  const payload = await fetchVerifyAndCacheGz(url, VTN_CACHE_NAME, {
    expectedSha256: manifest.sha256,
    expectedSizeBytes: manifest.size_bytes,
    label: manifest.filename,
  });
  memCache.vtnData = payload;
  return { manifest, data: payload };
}

export async function loadSisserResumo() {
  if (memCache.sisserData && memCache.sisserManifest) {
    return { manifest: memCache.sisserManifest, data: memCache.sisserData };
  }
  const resp = await fetch(resolveDataUrl("data/sisser/sisser-manifest.json"));
  if (!resp.ok) {
    throw new Error(`Não foi possível carregar sisser-manifest.json (HTTP ${resp.status}).`);
  }
  const manifest = await resp.json();
  memCache.sisserManifest = manifest;
  if (manifest.status !== "ok") {
    memCache.sisserData = {};
    return { manifest, data: memCache.sisserData };
  }
  if (String(manifest.filename || "") !== "sisser-resumo.json.gz") {
    throw new Error(`Nome de arquivo SISSER inválido: '${manifest.filename}'.`);
  }
  const url = resolveDataUrl(`data/sisser/${manifest.filename}`);
  const payload = await fetchVerifyAndCacheGz(url, SISSER_CACHE_NAME, {
    expectedSha256: manifest.sha256,
    expectedSizeBytes: manifest.size_bytes,
    label: manifest.filename,
  });
  memCache.sisserData = payload;
  return { manifest, data: payload };
}

export async function loadCultivaresManifest() {
  if (memCache.cultivaresManifest) return memCache.cultivaresManifest;
  const resp = await fetch(resolveDataUrl("data/cultivares/cultivares-manifest.json"));
  if (!resp.ok) {
    throw new Error(`Não foi possível carregar cultivares-manifest.json (HTTP ${resp.status}).`);
  }
  memCache.cultivaresManifest = await resp.json();
  return memCache.cultivaresManifest;
}

export async function loadCultivaresResumo() {
  if (memCache.cultivaresData && memCache.cultivaresManifest) {
    return { manifest: memCache.cultivaresManifest, data: memCache.cultivaresData };
  }
  const manifest = await loadCultivaresManifest();
  if (manifest.status !== "ok") {
    memCache.cultivaresData = {};
    return { manifest, data: memCache.cultivaresData };
  }
  if (String(manifest.filename || "") !== "cultivares-resumo.json.gz") {
    throw new Error(`Nome de arquivo de cultivares inválido: '${manifest.filename}'.`);
  }
  const url = resolveDataUrl(`data/cultivares/${manifest.filename}`);
  const payload = await fetchVerifyAndCacheGz(url, CULTIVARES_CACHE_NAME, {
    expectedSha256: manifest.sha256,
    expectedSizeBytes: manifest.size_bytes,
    label: manifest.filename,
  });
  memCache.cultivaresData = payload;
  return { manifest, data: payload };
}
