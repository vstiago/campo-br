/**
 * Decodificador delta-RLE / Morton Z-curve e motor ZARC 2026/2027 offline.
 * Espelho exato de `src/campo_br/catalog/zarc.py` e `src/campo_br/rules/zarc.py`.
 */

import { AVISO_LEGAL_CAMPO, normalizeText } from "./money.js";

export const ATLAS_RISCO_PORTAL_BASE = "https://vstiago.github.io/atlas-risco-br/";
const SAFRA_FALLBACK = "2025/2026";
const DEC_DIGIT_MAP = Object.freeze({ 0: 0, 2: 20, 3: 30, 4: 40 });

export const AVISO_ANALISE_SOLO =
  "Este guia de classes AD1-AD6 (IN SPA/MAPA nº 1/2022) tem caráter exclusivamente educativo e referencial. NÃO substitui análise granulométrica laboratorial (teores de areia, silte e argila) nem enquadramento técnico assinado por engenheiro agrônomo. Solos com AD abaixo de 0,34 mm/cm ficam fora da faixa AD1.";

const MESES_PT = [
  [1, "Jan", 31],
  [2, "Fev", 28],
  [3, "Mar", 31],
  [4, "Abr", 30],
  [5, "Mai", 31],
  [6, "Jun", 30],
  [7, "Jul", 31],
  [8, "Ago", 31],
  [9, "Set", 30],
  [10, "Out", 31],
  [11, "Nov", 30],
  [12, "Dez", 31],
];

export const CALENDARIO_DECENDIOS = (() => {
  const out = [];
  let num = 1;
  for (const [mes, mesNome, ultimoDia] of MESES_PT) {
    const faixas = [
      [1, 1, 10],
      [2, 11, 20],
      [3, 21, ultimoDia],
    ];
    for (const [decNoMes, dIni, dFim] of faixas) {
      const periodo =
        mes === 2 && decNoMes === 3 ? "21-28/29 fev" : `${dIni}-${dFim} ${mesNome.toLowerCase()}`;
      out.push({
        numero: num,
        mes,
        mes_nome: mesNome,
        decendio_no_mes: decNoMes,
        periodo,
        rotulo: `${mesNome}/${decNoMes}º (${periodo})`,
      });
      num += 1;
    }
  }
  return Object.freeze(out);
})();

export const GUIA_SOLOS_AD = Object.freeze([
  {
    codigo_zarc: "11",
    classe: "AD1",
    ad_min_mm_cm: "0.34",
    ad_max_mm_cm: "0.46",
    faixa_ad_descricao: "0,34 a < 0,46 mm/cm",
    perfil_textural_educativo: "Solos de baixa retenção hídrica, muito arenosos ou com baixo teor de argila e silte.",
    nota_enquadramento: "Maior sensibilidade a veranicos; confirmar por análise laboratorial.",
  },
  {
    codigo_zarc: "12",
    classe: "AD2",
    ad_min_mm_cm: "0.46",
    ad_max_mm_cm: "0.61",
    faixa_ad_descricao: "0,46 a < 0,61 mm/cm",
    perfil_textural_educativo: "Solos de retenção hídrica baixa a média (arenosos a franco-arenosos).",
    nota_enquadramento: "Substitui gradualmente a antiga classificação Tipo 1/2.",
  },
  {
    codigo_zarc: "13",
    classe: "AD3",
    ad_min_mm_cm: "0.61",
    ad_max_mm_cm: "0.80",
    faixa_ad_descricao: "0,61 a < 0,80 mm/cm",
    perfil_textural_educativo: "Solos de retenção hídrica média (franco-arenosa a franco-argilo-arenosa).",
    nota_enquadramento: "Exige laudo laboratorial de areia, silte e argila.",
  },
  {
    codigo_zarc: "14",
    classe: "AD4",
    ad_min_mm_cm: "0.80",
    ad_max_mm_cm: "1.06",
    faixa_ad_descricao: "0,80 a < 1,06 mm/cm",
    perfil_textural_educativo: "Solos de retenção hídrica média a alta (média-argilosa a argilosa).",
    nota_enquadramento: "Confirmar profundidade efetiva e granulometria em laboratório credenciado.",
  },
  {
    codigo_zarc: "15",
    classe: "AD5",
    ad_min_mm_cm: "1.06",
    ad_max_mm_cm: "1.40",
    faixa_ad_descricao: "1,06 a < 1,40 mm/cm",
    perfil_textural_educativo: "Solos de alta retenção hídrica (argilosos a muito argilosos ou ricos em silte).",
    nota_enquadramento: "Menor exposição a veranicos curtos; não substitui laudo técnico.",
  },
  {
    codigo_zarc: "16",
    classe: "AD6",
    ad_min_mm_cm: "1.40",
    ad_max_mm_cm: "2.00",
    faixa_ad_descricao: ">= 1,40 mm/cm (ref. até 2,00 mm/cm)",
    perfil_textural_educativo: "Solos de muito alta retenção hídrica.",
    nota_enquadramento: "Exige análise laboratorial e recomendação de engenheiro agrônomo.",
  },
]);

const GUIA_SOLOS_BY_CODE = Object.fromEntries(GUIA_SOLOS_AD.map((g) => [g.codigo_zarc, g]));

export function descreverDecendio(numero) {
  const n = Math.trunc(Number(numero));
  if (n < 1 || n > 36) {
    throw new Error(`Decêndio inválido: ${numero}. Informe inteiro de 1 a 36.`);
  }
  return CALENDARIO_DECENDIOS[n - 1].rotulo;
}

export function gerarDeeplinkAtlasRisco(codeMuni) {
  const code = Math.trunc(Number(codeMuni));
  if (code < 1000000 || code > 9999999) {
    throw new Error(`Código IBGE inválido para deep-link: ${codeMuni}.`);
  }
  return `${ATLAS_RISCO_PORTAL_BASE}#muni=${code}`;
}

export function decodeDecendios(encoded) {
  const str = String(encoded ?? "");
  if (str.length !== 36) {
    throw new Error(`String de decêndios deve ter exatamente 36 dígitos; recebido ${str.length}.`);
  }
  const out = [];
  for (let i = 0; i < 36; i += 1) {
    const ch = str[i];
    if (!Object.hasOwn(DEC_DIGIT_MAP, ch)) {
      throw new Error(`Dígito de decêndio inválido na posição ${i + 1}: '${ch}'.`);
    }
    out.push(DEC_DIGIT_MAP[ch]);
  }
  return out;
}

export function expandDeltaRleMunis(expr) {
  if (!expr) return [];
  const out = [];
  let prev = 0;
  for (const token of String(expr).split(",")) {
    const dotIdx = token.indexOf(".");
    let start;
    let runLen;
    if (dotIdx !== -1) {
      start = prev + Number.parseInt(token.slice(0, dotIdx), 10);
      runLen = Number.parseInt(token.slice(dotIdx + 1), 10);
    } else {
      start = prev + Number.parseInt(token, 10);
      runLen = 1;
    }
    const end = start + runLen - 1;
    for (let i = start; i <= end; i += 1) {
      out.push(i);
    }
    prev = end;
  }
  return out;
}

function hasDeltaRleTarget(expr, targetGi) {
  if (!expr) return false;
  let prev = 0;
  for (const token of String(expr).split(",")) {
    const dotIdx = token.indexOf(".");
    let start;
    let runLen;
    if (dotIdx !== -1) {
      start = prev + Number.parseInt(token.slice(0, dotIdx), 10);
      runLen = Number.parseInt(token.slice(dotIdx + 1), 10);
    } else {
      start = prev + Number.parseInt(token, 10);
      runLen = 1;
    }
    const end = start + runLen - 1;
    if (targetGi >= start && targetGi <= end) return true;
    if (start > targetGi) return false;
    prev = end;
  }
  return false;
}

/**
 * Consulta linhas ZARC decodificadas a partir de um shard estadual já carregado.
 */
export function queryZarcShard(shard, codeMuni, filters = {}) {
  if (!shard || !Array.isArray(shard.g) || !Array.isArray(shard.d)) {
    return [];
  }
  const targetCode = Math.trunc(Number(codeMuni));
  const targetGi = shard.g.indexOf(targetCode);
  if (targetGi === -1) {
    return [];
  }

  const culturas = shard.culturas || [];
  const safras = shard.safras || [];
  const portarias = shard.portarias || [];
  const manejos = shard.manejos || [];
  const climas = shard.climas || [];
  const ciclos = shard.ciclos || [];
  const solos = shard.solos || [];
  const niveisManejo = shard.niveis_manejo || [];
  const produtividades = shard.produtividades || [];
  const janelas = shard.j || [];

  const cultNorm = filters.cultura ? normalizeText(filters.cultura) : null;
  const soloNorm = filters.solo ? String(filters.solo).trim().toUpperCase() : null;
  const manejoNorm = filters.manejo ? normalizeText(filters.manejo) : null;
  const safraNorm = filters.safra ? normalizeText(filters.safra) : null;
  const cicloNorm = filters.ciclo ? String(filters.ciclo).trim() : null;
  const nmNorm = filters.nivel_manejo
    ? String(filters.nivel_manejo).trim().toUpperCase().replace(/^NM/, "")
    : null;

  const rows = [];
  for (const group of shard.d) {
    const [cIdx, saIdx, pIdx, mIdx, clIdx, ciIdx, entries] = group;
    const cultVal = culturas[cIdx];
    if (cultNorm && !normalizeText(cultVal).includes(cultNorm)) continue;
    const safraVal = safras[saIdx];
    if (safraNorm && normalizeText(safraVal) !== safraNorm) continue;
    const cicloVal = ciclos[ciIdx];
    if (cicloNorm && cicloVal !== cicloNorm) continue;
    const manejoItem = manejos[mIdx];
    if (
      manejoNorm &&
      manejoItem.code.toLowerCase() !== manejoNorm &&
      !normalizeText(manejoItem.label).includes(manejoNorm)
    ) {
      continue;
    }
    const climaItem = climas[clIdx];
    const portVal = portarias[pIdx];

    for (const [soloIdx, nmIdx, prodIdx, encodedMap] of entries) {
      const soloItem = solos[soloIdx];
      if (soloNorm) {
        const sc = soloItem.code.toUpperCase();
        const sl = soloItem.label.toUpperCase();
        if (soloNorm !== sc && !sl.startsWith(soloNorm)) continue;
      }
      const nmRaw = niveisManejo[nmIdx] || "";
      if (nmNorm && nmRaw !== nmNorm) continue;
      const prodRaw = produtividades[prodIdx] || "";

      let jIdx = 0;
      for (const part of String(encodedMap).split("|")) {
        const sep = part.indexOf(":");
        if (sep === -1) continue;
        jIdx += Number.parseInt(part.slice(0, sep), 10);
        const munisExpr = part.slice(sep + 1);
        if (!hasDeltaRleTarget(munisExpr, targetGi)) continue;
        const decRaw = janelas[jIdx];
        const dec = decodeDecendios(decRaw);
        const dec20 = [];
        const dec30 = [];
        const dec40 = [];
        let melhor = null;
        for (let i = 0; i < 36; i += 1) {
          const v = dec[i];
          if (v === 20) dec20.push(i + 1);
          else if (v === 30) dec30.push(i + 1);
          else if (v === 40) dec40.push(i + 1);
          if (v > 0 && (melhor === null || v < melhor)) melhor = v;
        }
        rows.push({
          code_muni: targetCode,
          uf: shard.uf,
          cultura: cultVal,
          safra: safraVal,
          portaria: portVal,
          manejo_code: manejoItem.code,
          manejo_label: manejoItem.label,
          clima_code: climaItem.code,
          clima_label: climaItem.label,
          ciclo: cicloVal,
          solo_code: soloItem.code,
          solo_label: soloItem.label,
          solo_system: soloItem.system,
          nivel_manejo: nmRaw || null,
          produtividade: prodRaw || null,
          decendios_raw: decRaw,
          decendios: dec,
          decendios_20_pct: dec20,
          decendios_30_pct: dec30,
          decendios_40_pct: dec40,
          total_decendios_indicados: dec20.length + dec30.length + dec40.length,
          melhor_risco_pct: melhor,
          safra_fallback: safraVal === SAFRA_FALLBACK,
          guia_solo_ad: GUIA_SOLOS_BY_CODE[soloItem.code] || null,
        });
      }
    }
  }
  return rows;
}

export function listarCulturasDoShard(shard, codeMuni, safra = null) {
  const rows = queryZarcShard(shard, codeMuni, safra ? { safra } : {});
  return Array.from(new Set(rows.map((r) => r.cultura))).sort((a, b) => a.localeCompare(b, "pt-BR"));
}

export function buildHistoricoClimatico(muni, alertas = []) {
  const alertaSeca = Number(muni.s2id_seca_count || 0) > 0;
  const alertaExcesso = Number(muni.s2id_excesso_hidrico_count || 0) > 0;
  if (alertaSeca) {
    const ult = muni.s2id_seca_ultimo_ano ? ` (último registro em ${muni.s2id_seca_ultimo_ano})` : "";
    alertas.push(
      `Histórico S2iD/DOU: ${muni.name}/${muni.uf} registra ${muni.s2id_seca_count} decreto(s) de estiagem/seca${ult}. Priorize janelas de risco 20%.`,
    );
  }
  if (alertaExcesso) {
    alertas.push(
      `Histórico S2iD/DOU: ${muni.name}/${muni.uf} registra ${muni.s2id_excesso_hidrico_count} decreto(s) de excesso hídrico/inundação.`,
    );
  }
  return {
    s2id_seca_count: Number(muni.s2id_seca_count || 0),
    s2id_excesso_hidrico_count: Number(muni.s2id_excesso_hidrico_count || 0),
    s2id_seca_ultimo_ano: muni.s2id_seca_ultimo_ano ?? null,
    adapta_drought_present: muni.adapta_drought_present ?? null,
    adapta_drought_2030_pess: muni.adapta_drought_2030_pess ?? null,
    adapta_drought_2050_pess: muni.adapta_drought_2050_pess ?? null,
    adapta_drought_class: muni.adapta_drought_class ?? null,
    alerta_historico_seca: alertaSeca,
    alerta_historico_excesso_hidrico: alertaExcesso,
    atlas_risco_url: gerarDeeplinkAtlasRisco(muni.code_muni),
  };
}

/**
 * Avalia consulta ZARC offline completa com alertas e citações.
 */
export function consultarZarcOffline(muni, shard, filters = {}) {
  const alertas = [];
  const historico = buildHistoricoClimatico(muni, alertas);
  if (!shard) {
    alertas.push(
      `Shard estadual zarc-${muni.uf}.json.gz ainda não foi baixado para uso offline. Baixe a UF para visualizar as janelas de 36 decêndios.`,
    );
    return {
      status: "shard_indisponivel",
      municipio: muni,
      janelas: [],
      safras_encontradas: [],
      contem_safra_fallback: false,
      historico_climatico: historico,
      guia_solos_ad: GUIA_SOLOS_AD,
      aviso_analise_solo: AVISO_ANALISE_SOLO,
      alertas,
      citacoes: [
        {
          norma: "Dados Abertos MAPA — Tábua de Risco ZARC (CC-BY)",
          dispositivo: "Safra 2026/2027 e Perenes/Olerícolas",
          url_oficial:
            "https://dados.agricultura.gov.br/dataset/tabua-de-risco-zoneamento-agricola-de-risco-climatico",
          resumo: "Shards estaduais verificados por SHA-256 antes da descompressão.",
          provisional: false,
        },
      ],
      aviso_legal: AVISO_LEGAL_CAMPO,
    };
  }

  const janelas = queryZarcShard(shard, muni.code_muni, filters);
  const safras = Array.from(new Set(janelas.map((j) => j.safra))).sort();
  const contemFallback = janelas.some((j) => j.safra_fallback);
  if (contemFallback) {
    alertas.push(
      `ATENÇÃO: resultado inclui fallback da safra ${SAFRA_FALLBACK} por ausência de portaria 2026/2027 para este par município/cultura.`,
    );
  }
  const status = janelas.length > 0 ? "ok" : "sem_registros";
  if (status === "sem_registros") {
    alertas.push(
      `Nenhuma janela ZARC encontrada para os filtros aplicados em ${muni.name}/${muni.uf}.`,
    );
  }
  return {
    status,
    municipio: muni,
    janelas,
    safras_encontradas: safras,
    contem_safra_fallback: contemFallback,
    historico_climatico: historico,
    guia_solos_ad: GUIA_SOLOS_AD,
    aviso_analise_solo: AVISO_ANALISE_SOLO,
    alertas,
    citacoes: [
      {
        norma: "Dados Abertos MAPA — Tábua de Risco ZARC (CC-BY)",
        dispositivo: "Safra 2026/2027 e Perenes/Olerícolas",
        url_oficial:
          "https://dados.agricultura.gov.br/dataset/tabua-de-risco-zoneamento-agricola-de-risco-climatico",
        resumo: "Janelas de plantio de 36 decêndios com riscos 20%/30%/40% e classes de solo AD1-AD6.",
        provisional: false,
      },
      {
        norma: "IN SPA/MAPA nº 1/2022",
        dispositivo: "Classes de água disponível no solo (AD1–AD6)",
        url_oficial: "https://www.gov.br/agricultura/pt-br",
        resumo: "Enquadramento técnico depende de análise granulométrica laboratorial.",
        provisional: false,
      },
    ],
    aviso_legal: AVISO_LEGAL_CAMPO,
  };
}
