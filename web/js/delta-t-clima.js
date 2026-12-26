/**
 * Motor determinístico da Janela Meteorológica de Pulverização 72h (Delta-T / Stull 2011).
 * Paridade integral byte-a-byte com `src/campo_br/rules/delta_t_clima.py`.
 *
 * Política de precisão numérica:
 * - `Math` IEEE-754 é restrito às funções transcendentais (`atan`, `sqrt`, `pow`)
 *   da aproximação psicrométrica empírica de Stull (2011), *J. Appl. Meteor. Climatol.*,
 *   50(11), 2267-2269.
 * - A conversão da aproximação para 2 casas decimais (`ROUND_HALF_UP`), todas as
 *   comparações de faixa (Delta-T, vento, chuva) e a validação de limites usam
 *   exclusivamente `BigInt` / racionais exatos (`./money.js`) com parâmetros de
 *   `web/data/params.json`.
 */

import {
  R_ZERO,
  rCmp,
  rFixed,
  rSub,
  rat,
  selectParamsVersion,
} from "./money.js";
import { assertNoRuralPii } from "./pii.js";

export const AVISO_LEGAL_DELTA_T_CLIMA =
  "Cálculo informativo e educacional da diferença psicrométrica Delta-T pela aproximação de " +
  "Stull (2011) com limiares operacionais de referência (Embrapa / FAO). " +
  "Quando consultada a previsão 72h online (Open-Meteo), os dados referem-se ao centróide " +
  "municipal público do IBGE e NÃO substituem estação meteorológica, termo-higrômetro ou " +
  "anemômetro local na lavoura. Este módulo NÃO recomenda defensivo agrícola, bico específico, " +
  "pressão ou dose — nos termos da Lei nº 14.785/2023, toda aplicação exige Receita Agronômica " +
  "emitida por engenheiro agrônomo habilitado. Não substitui agrônomo, EMATER/ATER, contador " +
  "rural ou instituição financeira.";

const OPEN_METEO_HOST = "api.open-meteo.com";
const OPEN_METEO_ENDPOINT = `https://${OPEN_METEO_HOST}/v1/forecast`;
const MAX_OPEN_METEO_BYTES = 262144;
const CACHE_KEY_PREFIX = "campo-br:delta-t-72h:";

async function readResponseJsonWithLimit(resp, maxBytes = MAX_OPEN_METEO_BYTES) {
  const clHeader = resp.headers?.get?.("content-length");
  if (clHeader != null && String(clHeader).trim() !== "") {
    const clVal = Number.parseInt(String(clHeader).trim(), 10);
    if (Number.isFinite(clVal) && clVal > maxBytes) {
      throw new Error(`Resposta do Open-Meteo excedeu o limite seguro de ${maxBytes} bytes.`);
    }
  }
  let text = "";
  if (resp.body && typeof resp.body.getReader === "function") {
    const reader = resp.body.getReader();
    const chunks = [];
    let totalBytes = 0;
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      const chunk = value instanceof Uint8Array ? value : new Uint8Array(value);
      totalBytes += chunk.byteLength;
      if (totalBytes > maxBytes) {
        if (typeof reader.cancel === "function") {
          await reader.cancel().catch(() => {});
        }
        throw new Error(`Resposta do Open-Meteo excedeu o limite seguro de ${maxBytes} bytes.`);
      }
      chunks.push(chunk);
    }
    const merged = new Uint8Array(totalBytes);
    let offset = 0;
    for (const chunk of chunks) {
      merged.set(chunk, offset);
      offset += chunk.byteLength;
    }
    text = new TextDecoder("utf-8", { fatal: false }).decode(merged);
  } else if (typeof resp.arrayBuffer === "function") {
    const buf = await resp.arrayBuffer();
    if (buf.byteLength > maxBytes) {
      throw new Error(`Resposta do Open-Meteo excedeu o limite seguro de ${maxBytes} bytes.`);
    }
    text = new TextDecoder("utf-8", { fatal: false }).decode(new Uint8Array(buf));
  } else {
    text = await resp.text();
    const byteLen = new TextEncoder().encode(text).byteLength;
    if (byteLen > maxBytes) {
      throw new Error(`Resposta do Open-Meteo excedeu o limite seguro de ${maxBytes} bytes.`);
    }
  }
  return JSON.parse(text);
}

const ROTULOS = Object.freeze({
  ideal: "Ideal",
  atencao: "Atenção",
  evitar: "Evitar",
});

const ALLOWED_PONTO_KEYS = new Set([
  "temperatura_c",
  "umidade_relativa_pct",
  "vento_kmh",
  "precipitacao_mm_h",
  "code_muni",
  "competencia",
]);

const ALLOWED_HORA_KEYS = new Set([
  "time",
  "temperature_2m",
  "relative_humidity_2m",
  "wind_speed_10m",
  "precipitation",
]);

const ALLOWED_SERIE_KEYS = new Set([
  "pontos",
  "code_muni",
  "fonte",
  "competencia",
]);

function checkExtraKeys(obj, allowed, scopeName) {
  for (const key of Object.keys(obj)) {
    if (!allowed.has(key)) {
      throw new Error(`Campo desconhecido em ${scopeName}: '${key}'.`);
    }
  }
}

function fmtPtBr(decimalStr) {
  return String(decimalStr).replace(".", ",");
}

function parseStrictRat(raw, fieldName, { min = null, max = null } = {}) {
  if (raw === null || raw === undefined || raw === "") {
    throw new Error(`Campo '${fieldName}' é obrigatório.`);
  }
  if (typeof raw === "boolean") {
    throw new Error(`Campo '${fieldName}' não aceita booleano.`);
  }
  if (typeof raw === "number" && !Number.isInteger(raw)) {
    throw new Error(`Campo '${fieldName}' rejeitou float IEEE-754; use string decimal exata.`);
  }
  const val = rat(raw);
  if (min !== null && rCmp(val, rat(min)) < 0) {
    throw new Error(`Campo '${fieldName}' deve ser maior ou igual a ${min}.`);
  }
  if (max !== null && rCmp(val, rat(max)) > 0) {
    throw new Error(`Campo '${fieldName}' deve ser menor ou igual a ${max}.`);
  }
  return val;
}

function parseOptionalCodeMuni(raw) {
  if (raw === null || raw === undefined || raw === "") return null;
  if (typeof raw === "boolean") {
    throw new Error("Código IBGE inválido: booleano não permitido.");
  }
  if (typeof raw === "number") {
    if (!Number.isInteger(raw) || raw < 1000000 || raw > 9999999) {
      throw new Error(`Código IBGE inválido: '${raw}'. Informe 7 dígitos.`);
    }
    return raw;
  }
  const cleaned = String(raw).trim();
  if (!/^[0-9]{7}$/.test(cleaned)) {
    throw new Error(`Código IBGE inválido: '${raw}'. Informe exatamente 7 dígitos numéricos.`);
  }
  return Number.parseInt(cleaned, 10);
}

/**
 * Calcula temperatura de bulbo úmido (Tw, °C) pela fórmula de Stull (2011).
 * `Math` IEEE-754 é restrito às funções transcendentais (`atan`, `sqrt`, `pow`).
 * A saída é fixada em 10 casas decimais (`toFixed(10)`) para conversão determinística
 * alinhada ao motor Python (`Decimal(f"{tw:.10f}")`).
 */
function stullWetBulbRawRat(tFixed, rhFixed, dp) {
  const t = Number(tFixed);
  const rh = Number(rhFixed);
  const c1 = Number(dp.stull_c1);
  const c2 = Number(dp.stull_c2);
  const c3 = Number(dp.stull_c3);
  const c4 = Number(dp.stull_c4);
  const c5 = Number(dp.stull_c5);
  const c6 = Number(dp.stull_c6);
  const rhExp = Number(dp.stull_rh_exp);

  const tw =
    t * Math.atan(c1 * Math.sqrt(rh + c2)) +
    Math.atan(t + rh) -
    Math.atan(rh - c3) +
    c4 * Math.pow(rh, rhExp) * Math.atan(c5 * rh) -
    c6;
  if (!Number.isFinite(tw)) {
    throw new Error("Resultado psicrométrico não finito na aproximação de Stull (2011).");
  }
  return rat(tw.toFixed(10));
}

function buildCitations(dp) {
  return [
    {
      norma: "Lei nº 14.785/2023",
      dispositivo: "Receita Agronômica obrigatória para aplicação de defensivos agrícolas",
      url_oficial: dp.url_lei_14785,
      resumo:
        "Este módulo tem caráter estritamente educativo e NÃO recomenda defensivos, " +
        "bicos específicos, pressões ou doses.",
      provisional: false,
    },
    {
      norma: "Referenciais Técnicos Embrapa / FAO (Tecnologia de Aplicação)",
      dispositivo: "Faixas operacionais educativas de Delta-T, vento e precipitação",
      url_oficial: dp.url_embrapa,
      resumo: dp.nota_limiares,
      provisional: Boolean(dp.provisional),
    },
    {
      norma: "Open-Meteo Weather Forecast API (previsão opcional no centróide IBGE)",
      dispositivo:
        "Séries horárias temperature_2m, relative_humidity_2m, " +
        "wind_speed_10m e precipitation",
      url_oficial: dp.url_open_meteo,
      resumo:
        "Usada apenas sob ação explícita do usuário (--online ou botão no app), " +
        "com unidade de vento explícita em km/h (wind_speed_unit=kmh) e sem envio de " +
        "coordenadas privadas da propriedade.",
      provisional: false,
    },
  ];
}

function classificarPonto(tRat, rhRat, ventoRat, chuvaRat, dp) {
  const tFixed = rFixed(tRat, 2);
  const rhFixed = rFixed(rhRat, 2);
  const ventoFixed = rFixed(ventoRat, 2);
  const chuvaFixed = rFixed(chuvaRat, 2);

  const tQ = rat(tFixed);
  const rhQ = rat(rhFixed);
  const ventoQ = rat(ventoFixed);
  const chuvaQ = rat(chuvaFixed);

  const twRaw = stullWetBulbRawRat(tFixed, rhFixed, dp);
  const twFixed = rFixed(twRaw, 2);
  const dtRawStr = rFixed(rSub(tQ, twRaw), 2);
  const dtRawQ = rat(dtRawStr);
  const saturaClamped = rCmp(dtRawQ, R_ZERO) < 0;
  const dtFixed = saturaClamped ? "0.00" : dtRawStr;
  const dtQ = rat(dtFixed);

  const foraFaixaStull =
    rCmp(tQ, rat(dp.stull_temp_min_c)) < 0 ||
    rCmp(tQ, rat(dp.stull_temp_max_c)) > 0 ||
    rCmp(rhQ, rat(dp.stull_rh_min_pct)) < 0 ||
    rCmp(rhQ, rat(dp.stull_rh_max_pct)) > 0;

  const dtIdealMin = rat(dp.delta_t_ideal_min_c);
  const dtIdealMax = rat(dp.delta_t_ideal_max_c);
  const dtAtencaoMax = rat(dp.delta_t_atencao_max_c);
  const ventoIdealMin = rat(dp.vento_ideal_min_kmh);
  const ventoIdealMax = rat(dp.vento_ideal_max_kmh);
  const ventoAtencaoMax = rat(dp.vento_atencao_max_kmh);
  const chuvaLimiar = rat(dp.chuva_limiar_evitar_mm_h);

  const motivosEvitar = [];
  const motivosAtencao = [];

  if (rCmp(dtQ, dtIdealMin) < 0) {
    motivosEvitar.push(
      `Delta-T abaixo de ${fmtPtBr(dp.delta_t_ideal_min_c)} °C ` +
        "(risco de inversão térmica ou escorrimento)",
    );
  } else if (rCmp(dtQ, dtAtencaoMax) > 0) {
    motivosEvitar.push(
      `Delta-T acima de ${fmtPtBr(dp.delta_t_atencao_max_c)} °C ` +
        "(risco de evaporação acelerada)",
    );
  } else if (rCmp(dtQ, dtIdealMax) > 0) {
    motivosAtencao.push(
      `Delta-T entre ${fmtPtBr(dp.delta_t_ideal_max_c)} e ` +
        `${fmtPtBr(dp.delta_t_atencao_max_c)} °C (atenção à evaporação das gotas)`,
    );
  }

  if (rCmp(chuvaQ, chuvaLimiar) >= 0) {
    motivosEvitar.push(`Chuva prevista (>= ${fmtPtBr(dp.chuva_limiar_evitar_mm_h)} mm/h)`);
  }

  if (rCmp(ventoQ, ventoAtencaoMax) > 0) {
    motivosEvitar.push(
      `Vento acima de ${fmtPtBr(dp.vento_atencao_max_kmh)} km/h (risco de deriva)`,
    );
  } else if (rCmp(ventoQ, ventoIdealMin) < 0) {
    motivosAtencao.push(
      `Vento abaixo de ${fmtPtBr(dp.vento_ideal_min_kmh)} km/h ` +
        "(risco de inversão térmica / ar parado)",
    );
  } else if (rCmp(ventoQ, ventoIdealMax) > 0) {
    motivosAtencao.push(
      `Vento entre ${fmtPtBr(dp.vento_ideal_max_kmh)} e ` +
        `${fmtPtBr(dp.vento_atencao_max_kmh)} km/h (atenção à deriva)`,
    );
  }

  let classificacao;
  let motivos;
  if (motivosEvitar.length > 0) {
    classificacao = "evitar";
    motivos = [...motivosEvitar, ...motivosAtencao];
  } else if (motivosAtencao.length > 0) {
    classificacao = "atencao";
    motivos = [...motivosAtencao];
  } else {
    classificacao = "ideal";
    motivos = ["Condições dentro das faixas de referência educativas (Embrapa / FAO)"];
  }

  return {
    temperatura_c: tFixed,
    umidade_relativa_pct: rhFixed,
    vento_kmh: ventoFixed,
    precipitacao_mm_h: chuvaFixed,
    temperatura_bulbo_umido_c: twFixed,
    delta_t_c: dtFixed,
    classificacao,
    rotulo_classificacao: ROTULOS[classificacao],
    fora_faixa_stull: foraFaixaStull,
    satura_clamped: saturaClamped,
    motivos,
  };
}

/**
 * Classifica uma leitura meteorológica manual/offline com paridade exata ao Python.
 * @param {Record<string, any>} input
 * @param {any} paramsPayload
 * @param {string | null} [versionOrDate=null]
 */
export function calcularDeltaTClima(input, paramsPayload, versionOrDate = null) {
  if (!input || typeof input !== "object" || Array.isArray(input)) {
    throw new Error("Entrada inválida para delta-t-clima.");
  }
  assertNoRuralPii(input);
  checkExtraKeys(input, ALLOWED_PONTO_KEYS, "delta_t_clima");

  const comp = input.competencia ?? versionOrDate ?? null;
  if (comp !== null && comp !== "2026-12" && comp !== "2027-01") {
    throw new Error(`Competência inválida em delta_t_clima: '${comp}'.`);
  }
  const params = selectParamsVersion(paramsPayload, comp);
  const dp = params.delta_t_clima;

  const tRat = parseStrictRat(input.temperatura_c, "temperatura_c", { min: "-20", max: "60" });
  const rhRat = parseStrictRat(input.umidade_relativa_pct, "umidade_relativa_pct", {
    min: "1",
    max: "100",
  });
  const ventoRat = parseStrictRat(input.vento_kmh, "vento_kmh", { min: "0", max: "150" });
  const chuvaRaw =
    input.precipitacao_mm_h === undefined || input.precipitacao_mm_h === null
      ? "0"
      : input.precipitacao_mm_h;
  const chuvaRat = parseStrictRat(chuvaRaw, "precipitacao_mm_h", { min: "0", max: "500" });
  const codeMuni = parseOptionalCodeMuni(input.code_muni);

  const res = classificarPonto(tRat, rhRat, ventoRat, chuvaRat, dp);
  const alertas = [];
  if (res.fora_faixa_stull) {
    alertas.push(dp.nota_validade_stull);
  }
  if (res.satura_clamped) {
    alertas.push(
      "Próximo à saturação (umidade muito alta), a aproximação de Stull (2011) gerou " +
        "Tw ligeiramente acima de T; Delta-T foi limitado a 0,00 °C.",
    );
  }

  return {
    versao_parametros: params.meta.version,
    provisional: Boolean(dp.provisional),
    temperatura_c: res.temperatura_c,
    umidade_relativa_pct: res.umidade_relativa_pct,
    vento_kmh: res.vento_kmh,
    precipitacao_mm_h: res.precipitacao_mm_h,
    temperatura_bulbo_umido_c: res.temperatura_bulbo_umido_c,
    delta_t_c: res.delta_t_c,
    classificacao: res.classificacao,
    rotulo_classificacao: res.rotulo_classificacao,
    fora_faixa_stull: res.fora_faixa_stull,
    motivos: res.motivos,
    alertas,
    code_muni: codeMuni,
    municipio_nome: null,
    municipio_uf: null,
    referencia_stull: dp.referencia_stull,
    nota_limiares: dp.nota_limiares,
    citacoes: buildCitations(dp),
    aviso_legal: AVISO_LEGAL_DELTA_T_CLIMA,
  };
}

/**
 * Classifica uma série horária (até 168h) e encontra a maior janela consecutiva Ideal.
 * @param {Array<Record<string, any>> | Record<string, any>} pontosOrSerie
 * @param {any} paramsPayload
 * @param {string | null} [versionOrDate=null]
 */
export function classificarSerieDeltaT(pontosOrSerie, paramsPayload, versionOrDate = null) {
  let pontos;
  let codeMuni = null;
  let fonte = "Entrada manual/offline";
  let comp = versionOrDate ?? null;

  if (Array.isArray(pontosOrSerie)) {
    pontos = pontosOrSerie;
  } else if (pontosOrSerie && typeof pontosOrSerie === "object") {
    assertNoRuralPii(pontosOrSerie);
    checkExtraKeys(pontosOrSerie, ALLOWED_SERIE_KEYS, "delta_t_serie");
    pontos = pontosOrSerie.pontos;
    codeMuni = parseOptionalCodeMuni(pontosOrSerie.code_muni);
    if (pontosOrSerie.fonte !== undefined && pontosOrSerie.fonte !== null) {
      fonte = String(pontosOrSerie.fonte).trim() || fonte;
    }
    if (pontosOrSerie.competencia !== undefined && pontosOrSerie.competencia !== null) {
      comp = pontosOrSerie.competencia;
    }
  } else {
    throw new Error("Série horária inválida para delta-t-clima.");
  }

  if (!Array.isArray(pontos) || pontos.length === 0 || pontos.length > 168) {
    throw new Error("A série horária deve conter entre 1 e 168 pontos.");
  }

  if (comp !== null && comp !== "2026-12" && comp !== "2027-01") {
    throw new Error(`Competência inválida em delta_t_serie: '${comp}'.`);
  }
  const params = selectParamsVersion(paramsPayload, comp);
  const dp = params.delta_t_clima;

  const horasOut = [];
  let horasIdeais = 0;
  let horasAtencao = 0;
  let horasEvitar = 0;
  let houveForaStull = false;
  let houveSatura = false;

  let bestStart = -1;
  let bestLen = 0;
  let curStart = -1;
  let curLen = 0;

  for (let idx = 0; idx < pontos.length; idx += 1) {
    const pt = pontos[idx];
    if (!pt || typeof pt !== "object" || Array.isArray(pt)) {
      throw new Error(`Ponto horário inválido no índice ${idx}.`);
    }
    assertNoRuralPii(pt);
    checkExtraKeys(pt, ALLOWED_HORA_KEYS, "delta_t_hora");
    const timeStr = String(pt.time ?? "").trim();
    if (!timeStr || timeStr.length > 40) {
      throw new Error(`Timestamp 'time' inválido no índice ${idx}.`);
    }
    const tRat = parseStrictRat(pt.temperature_2m, "temperature_2m", { min: "-20", max: "60" });
    const rhRat = parseStrictRat(pt.relative_humidity_2m, "relative_humidity_2m", {
      min: "1",
      max: "100",
    });
    const ventoRat = parseStrictRat(pt.wind_speed_10m, "wind_speed_10m", { min: "0", max: "150" });
    const chuvaRaw =
      pt.precipitation === undefined || pt.precipitation === null ? "0" : pt.precipitation;
    const chuvaRat = parseStrictRat(chuvaRaw, "precipitation", { min: "0", max: "500" });

    const res = classificarPonto(tRat, rhRat, ventoRat, chuvaRat, dp);
    if (res.fora_faixa_stull) houveForaStull = true;
    if (res.satura_clamped) houveSatura = true;

    if (res.classificacao === "ideal") {
      horasIdeais += 1;
      if (curLen === 0) curStart = idx;
      curLen += 1;
      if (curLen > bestLen) {
        bestStart = curStart;
        bestLen = curLen;
      }
    } else {
      if (res.classificacao === "atencao") {
        horasAtencao += 1;
      } else {
        horasEvitar += 1;
      }
      curStart = -1;
      curLen = 0;
    }

    horasOut.push({
      time: timeStr,
      temperatura_c: res.temperatura_c,
      umidade_relativa_pct: res.umidade_relativa_pct,
      vento_kmh: res.vento_kmh,
      precipitacao_mm_h: res.precipitacao_mm_h,
      temperatura_bulbo_umido_c: res.temperatura_bulbo_umido_c,
      delta_t_c: res.delta_t_c,
      classificacao: res.classificacao,
      rotulo_classificacao: res.rotulo_classificacao,
      fora_faixa_stull: res.fora_faixa_stull,
      motivos: res.motivos,
    });
  }

  let melhorJanela = null;
  let melhorJanelaResumo = "Nenhuma hora em classificação Ideal no horizonte analisado.";
  if (bestLen > 0 && bestStart >= 0) {
    melhorJanela = {
      inicio_time: horasOut[bestStart].time,
      fim_time: horasOut[bestStart + bestLen - 1].time,
      duracao_horas: bestLen,
    };
    melhorJanelaResumo =
      `${melhorJanela.inicio_time} até ${melhorJanela.fim_time} ` +
      `(${melhorJanela.duracao_horas} h consecutiva(s) em Ideal)`;
  }

  const alertas = [];
  if (houveForaStull) {
    alertas.push(dp.nota_validade_stull);
  }
  if (houveSatura) {
    alertas.push(
      "Em uma ou mais horas próximas à saturação, Delta-T foi limitado a 0,00 °C " +
        "devido à aproximação de Stull (2011).",
    );
  }

  return {
    versao_parametros: params.meta.version,
    provisional: Boolean(dp.provisional),
    total_horas: horasOut.length,
    horas_ideais: horasIdeais,
    horas_atencao: horasAtencao,
    horas_evitar: horasEvitar,
    melhor_janela: melhorJanela,
    melhor_janela_resumo: melhorJanelaResumo,
    horas: horasOut,
    code_muni: codeMuni,
    municipio_nome: null,
    municipio_uf: null,
    fonte,
    referencia_stull: dp.referencia_stull,
    nota_limiares: dp.nota_limiares,
    alertas,
    citacoes: buildCitations(dp),
    aviso_legal: AVISO_LEGAL_DELTA_T_CLIMA,
  };
}

function readCachedForecast(cacheKey, ttlMs) {
  try {
    const store = typeof localStorage !== "undefined" ? localStorage : null;
    if (!store) return null;
    const raw = store.getItem(cacheKey);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (
      !parsed ||
      typeof parsed !== "object" ||
      typeof parsed.savedAt !== "number" ||
      !Array.isArray(parsed.pontos)
    ) {
      return null;
    }
    if (Date.now() - parsed.savedAt > ttlMs) {
      store.removeItem(cacheKey);
      return null;
    }
    return parsed;
  } catch {
    return null;
  }
}

function writeCachedForecast(cacheKey, pontos) {
  try {
    const store = typeof localStorage !== "undefined" ? localStorage : null;
    if (!store) return;
    store.setItem(cacheKey, JSON.stringify({ savedAt: Date.now(), pontos }));
  } catch {
    // Sem espaço ou modo privado — prossegue sem cache.
  }
}

function numToExactStr(v) {
  if (typeof v === "string") return v.trim();
  if (typeof v === "number" && Number.isFinite(v)) {
    const s = String(v);
    if (!/[eE]/.test(s)) return s;
    return v.toFixed(6).replace(/\.?0+$/, "");
  }
  throw new Error("Valor meteorológico inválido na resposta do Open-Meteo.");
}

/**
 * Consulta opcional de previsão 72h no Open-Meteo estritamente pelo centróide público IBGE.
 * Só deve ser chamada após clique explícito do usuário. Nunca usa geolocation do navegador.
 * @param {{ code_muni: number | string, name: string, uf: string, centroid_lat: number, centroid_lon: number }} muni
 * @param {any} paramsPayload
 * @param {string | null} [versionOrDate=null]
 */
export async function fetchOpenMeteoDeltaT72h(muni, paramsPayload, versionOrDate = null) {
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
  const codeMuni = parseOptionalCodeMuni(muni?.code_muni);
  if (codeMuni === null) {
    throw new Error("Código IBGE municipal obrigatório para consultar previsão 72h.");
  }

  const params = selectParamsVersion(paramsPayload, versionOrDate);
  const dp = params.delta_t_clima;
  const ttlMs = Number(dp.cache_ttl_segundos || 1800) * 1000;
  const horizonte = Number(dp.horizonte_horas_padrao || 72);
  const cacheKey = `${CACHE_KEY_PREFIX}${codeMuni}`;
  const fonte = `Open-Meteo (${OPEN_METEO_HOST}) — centróide municipal IBGE`;

  const cached = readCachedForecast(cacheKey, ttlMs);
  if (cached) {
    const serie = classificarSerieDeltaT(
      { pontos: cached.pontos, code_muni: codeMuni, fonte },
      paramsPayload,
      versionOrDate,
    );
    serie.municipio_nome = muni.name || null;
    serie.municipio_uf = muni.uf || null;
    return {
      status: "ok",
      from_cache: true,
      fonte,
      code_muni: codeMuni,
      municipio_nome: muni.name || "",
      municipio_uf: muni.uf || "",
      mensagem:
        `Previsão ${serie.total_horas}h em cache local (${muni.name}/${muni.uf}): ` +
        `${serie.horas_ideais}h Ideal, ${serie.horas_atencao}h Atenção, ` +
        `${serie.horas_evitar}h Evitar.`,
      serie,
    };
  }

  const lat = latNum.toFixed(4);
  const lon = lonNum.toFixed(4);
  const url =
    `${OPEN_METEO_ENDPOINT}?latitude=${encodeURIComponent(lat)}` +
    `&longitude=${encodeURIComponent(lon)}` +
    "&hourly=temperature_2m,relative_humidity_2m,wind_speed_10m,precipitation" +
    "&wind_speed_unit=kmh&forecast_days=3&timezone=America%2FSao_Paulo";

  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 8000);
  try {
    const resp = await fetch(url, { signal: ctrl.signal, redirect: "error" });
    if (!resp.ok) {
      throw new Error(`Open-Meteo retornou HTTP ${resp.status}.`);
    }
    const data = await readResponseJsonWithLimit(resp);
    const hourly = data?.hourly;
    const times = hourly?.time;
    const temps = hourly?.temperature_2m;
    const rhs = hourly?.relative_humidity_2m;
    const winds = hourly?.wind_speed_10m;
    const precips = hourly?.precipitation;
    if (
      !Array.isArray(times) ||
      !Array.isArray(temps) ||
      !Array.isArray(rhs) ||
      !Array.isArray(winds) ||
      !Array.isArray(precips)
    ) {
      throw new Error("Formato inesperado na resposta do Open-Meteo.");
    }

    const total = Math.min(times.length, temps.length, rhs.length, winds.length, precips.length, horizonte);
    const pontos = [];
    for (let i = 0; i < total; i += 1) {
      if (typeof times[i] !== "string") continue;
      const tStr = times[i].trim();
      if (!tStr) continue;
      if (temps[i] == null || rhs[i] == null || winds[i] == null || precips[i] == null) continue;
      pontos.push({
        time: tStr,
        temperature_2m: numToExactStr(temps[i]),
        relative_humidity_2m: numToExactStr(rhs[i]),
        wind_speed_10m: numToExactStr(winds[i]),
        precipitation: numToExactStr(precips[i]),
      });
    }
    if (pontos.length === 0) {
      throw new Error("Nenhum ponto horário válido retornado pelo Open-Meteo.");
    }

    const serie = classificarSerieDeltaT(
      { pontos, code_muni: codeMuni, fonte },
      paramsPayload,
      versionOrDate,
    );
    writeCachedForecast(cacheKey, pontos);
    serie.municipio_nome = muni.name || null;
    serie.municipio_uf = muni.uf || null;
    return {
      status: "ok",
      from_cache: false,
      fonte,
      code_muni: codeMuni,
      municipio_nome: muni.name || "",
      municipio_uf: muni.uf || "",
      mensagem:
        `Previsão ${serie.total_horas}h obtida no centróide IBGE (${muni.name}/${muni.uf}): ` +
        `${serie.horas_ideais}h Ideal, ${serie.horas_atencao}h Atenção, ` +
        `${serie.horas_evitar}h Evitar.`,
      serie,
    };
  } finally {
    clearTimeout(timer);
  }
}
