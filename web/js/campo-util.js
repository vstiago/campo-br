/**
 * Motor determinístico em JS/BigInt do Canivete Agronômico Offline (WBS 10.3).
 * Paridade integral byte-a-byte com `src/campo_br/rules/campo_util.py`.
 */

import {
  R_CEM,
  R_ZERO,
  rAdd,
  rCmp,
  rDiv,
  rFixed,
  rMax,
  rMul,
  rSub,
  rat,
  selectParamsVersion,
} from "./money.js";
import { assertNoRuralPii } from "./pii.js";

export const AVISO_LEGAL_CAMPO_UTIL =
  "Resultado informativo e educacional com base em fórmulas técnicas clássicas da Embrapa, " +
  "do Boletim Técnico 100 do IAC, da 5ª Aproximação (CFSEMG) e na Lei nº 14.785/2023. " +
  "Cálculos de calagem e semeadura exigem análise laboratorial de solo e acompanhamento de " +
  "engenheiro agrônomo. A calibração de pulverizador é exclusivamente física/hidráulica " +
  "(volume de calda em L/ha e autonomia de tanque) e NÃO recomenda nem prescreve defensivos, " +
  "princípios ativos ou doses comerciais: a aplicação de defensivos exige Receita Agronômica " +
  "emitida por profissional habilitado (Lei nº 14.785/2023). Este cálculo NÃO substitui " +
  "engenheiro agrônomo, contador rural, EMATER/ATER ou instituição financeira.";

export const UNIDADES_AREA = [
  "hectare",
  "metro_quadrado",
  "alqueire_paulista",
  "alqueire_mineiro_goiano",
  "alqueire_baiano",
  "alqueire_norte",
  "tarefa_baiana",
  "tarefa_sergipana",
  "tarefa_cearense",
  "quadra_sesmaria_rs",
];

export const UNIDADES_MASSA = ["quilograma", "arroba", "saca_60kg", "tonelada"];

export const AREA_LABELS = {
  hectare: "Hectare (ha)",
  metro_quadrado: "Metro quadrado (m²)",
  alqueire_paulista: "Alqueire Paulista (2,42 ha)",
  alqueire_mineiro_goiano: "Alqueire Mineiro/Goiano (4,84 ha)",
  alqueire_baiano: "Alqueire Baiano (9,68 ha)",
  alqueire_norte: "Alqueire do Norte (2,7225 ha)",
  tarefa_baiana: "Tarefa Baiana (0,4356 ha)",
  tarefa_sergipana: "Tarefa Sergipana (0,3025 ha)",
  tarefa_cearense: "Tarefa Cearense (0,363 ha)",
  quadra_sesmaria_rs: "Quadra de Sesmaria RS (87,12 ha)",
};

export const MASSA_LABELS = {
  quilograma: "Quilograma (kg)",
  arroba: "Arroba (15 kg)",
  saca_60kg: "Saca (60 kg)",
  tonelada: "Tonelada (1.000 kg)",
};

const R_FATOR_PMS_KG = rat("1000000");

const ALLOWED_TOP_KEYS = new Set(["calagem", "semeadura", "calibracao", "conversao", "competencia"]);
const ALLOWED_CALAGEM_KEYS = new Set([
  "metodo",
  "v1_pct",
  "v2_pct",
  "ctc_cmolc_dm3",
  "al_cmolc_dm3",
  "ca_mg_cmolc_dm3",
  "y_fator",
  "x_meta_ca_mg",
  "prnt_pct",
  "area_ha",
]);
const ALLOWED_SEMEADURA_KEYS = new Set([
  "populacao_desejada_plantas_ha",
  "sementes_por_metro_linear",
  "espacamento_linhas_m",
  "germinacao_pct",
  "pureza_pct",
  "pms_gramas",
  "area_ha",
]);
const ALLOWED_CALIBRACAO_KEYS = new Set([
  "vazao_bico_l_min",
  "velocidade_km_h",
  "espacamento_bicos_m",
  "volume_tanque_l",
  "area_ha",
]);
const ALLOWED_CONVERSAO_KEYS = new Set(["categoria", "valor", "unidade_origem"]);

function checkExtraKeys(obj, allowed, label) {
  for (const key of Object.keys(obj)) {
    if (!allowed.has(key)) {
      throw new Error(`Campo desconhecido em ${label}: '${key}'.`);
    }
  }
}

function fmtPtBr(decimalStr) {
  return String(decimalStr).replace(".", ",");
}

function parseStrictRat(raw, fieldName, { min = null, max = null, gt = null, le = null } = {}) {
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
  if (gt !== null && rCmp(val, rat(gt)) <= 0) {
    throw new Error(`Campo '${fieldName}' deve ser maior que ${gt}.`);
  }
  if (min !== null && rCmp(val, rat(min)) < 0) {
    throw new Error(`Campo '${fieldName}' deve ser maior ou igual a ${min}.`);
  }
  if (max !== null && rCmp(val, rat(max)) > 0) {
    throw new Error(`Campo '${fieldName}' deve ser menor ou igual a ${max}.`);
  }
  if (le !== null && rCmp(val, rat(le)) > 0) {
    throw new Error(`Campo '${fieldName}' deve ser menor ou igual a ${le}.`);
  }
  return val;
}

function parseOptionalStrictRat(raw, fieldName, bounds = {}) {
  if (raw === null || raw === undefined || raw === "") return null;
  return parseStrictRat(raw, fieldName, bounds);
}

const MAX_SAFE_BIGINT = BigInt(Number.MAX_SAFE_INTEGER);

function ceilRat(r) {
  if (r.n <= 0n) return 0;
  const q = (r.n + r.d - 1n) / r.d;
  if (q > MAX_SAFE_BIGINT) {
    throw new Error(
      `Número de viagens de tanque excede o limite inteiro seguro (${Number.MAX_SAFE_INTEGER}); revise vazão, velocidade, espaçamento, tanque ou área.`,
    );
  }
  return Number(q);
}

function buildCitations(cp) {
  return [
    {
      norma: "Lei nº 14.785/2023",
      dispositivo: "Receita Agronômica e prescrição de defensivos agrícolas",
      url_oficial: cp.url_lei_14785,
      resumo:
        "Exige Receita Agronômica emitida por profissional habilitado para aplicação " +
        "de defensivos agrícolas. O cálculo de calibração deste módulo é estritamente " +
        "físico/hidráulico (L/ha).",
      provisional: false,
    },
    {
      norma: "Boletim Técnico 100 do IAC",
      dispositivo: "Método de saturação por bases para calagem",
      url_oficial: cp.url_iac,
      resumo:
        "Fórmula clássica (CTC em cmolc/dm³): NC (t/ha) = ((V2 - V1) * CTC) / PRNT; " +
        `equivale a ((V2 - V1) * CTC_mmolc) / (${fmtPtBr(cp.calagem_divisor_prnt)} * PRNT) ` +
        `com 1 cmolc/dm³ = ${fmtPtBr(cp.calagem_divisor_prnt)} mmolc/dm³.`,
      provisional: Boolean(cp.provisional),
    },
    {
      norma: "5ª Aproximação (CFSEMG) / Embrapa Solos",
      dispositivo: "Método Al³⁺ / Ca+Mg, semeadura e calibração hidráulica",
      url_oficial: cp.url_embrapa,
      resumo:
        `Defaults referenciais editáveis Y=${fmtPtBr(cp.al_mg_fator_default)} e ` +
        `X=${fmtPtBr(cp.ca_mg_minimo_default)}; ` +
        `constante de pulverização=${fmtPtBr(cp.calibracao_fator_constante)}; ` +
        `1 ha = ${fmtPtBr(cp.semeadura_fator_gramas_ha)} m².`,
      provisional: Boolean(cp.provisional),
    },
  ];
}

function calcularCalagem(inp, cp) {
  if (!inp || typeof inp !== "object" || Array.isArray(inp)) {
    throw new Error("Bloco 'calagem' deve ser um objeto.");
  }
  checkExtraKeys(inp, ALLOWED_CALAGEM_KEYS, "calagem");
  const metodo = inp.metodo ?? "saturacao_bases";
  if (metodo !== "saturacao_bases" && metodo !== "aluminio_ca_mg") {
    throw new Error(`Método de calagem inválido: '${metodo}'.`);
  }
  const prnt = parseStrictRat(inp.prnt_pct, "prnt_pct", { gt: "0", le: "100" });
  const area = parseOptionalStrictRat(inp.area_ha, "area_ha", { gt: "0", le: "10000000.00" });
  const divisorPrnt = rat(cp.calagem_divisor_prnt);

  const alertas = [];
  let ncFrac = R_ZERO;
  let notaFormula = "";
  let notaEducativa = null;
  let yUtilizado = null;
  let xUtilizado = null;
  let fatorDefaultProvisional = false;

  if (metodo === "saturacao_bases") {
    const v1 = parseStrictRat(inp.v1_pct, "v1_pct", { min: "0", max: "100" });
    const v2 = parseStrictRat(inp.v2_pct, "v2_pct", { min: "0", max: "100" });
    const ctc = parseStrictRat(inp.ctc_cmolc_dm3, "ctc_cmolc_dm3", { gt: "0", le: "200.00" });
    if (rCmp(v2, v1) <= 0) {
      ncFrac = R_ZERO;
      notaEducativa =
        "A saturação por bases desejada (V2) é menor ou igual à saturação atual (V1): " +
        "necessidade de calagem calculada igual a 0,0000 t/ha.";
      alertas.push(notaEducativa);
    } else {
      const ctcMmolc = rMul(ctc, divisorPrnt);
      ncFrac = rDiv(rMul(rSub(v2, v1), ctcMmolc), rMul(divisorPrnt, prnt));
    }
    notaFormula =
      "NC = ((V2 - V1) * CTC) / PRNT [Boletim Técnico 100 IAC; CTC em cmolc/dm³, t/ha].";
  } else {
    const al = parseStrictRat(inp.al_cmolc_dm3, "al_cmolc_dm3", { min: "0", max: "100.00" });
    const caMg = parseStrictRat(inp.ca_mg_cmolc_dm3, "ca_mg_cmolc_dm3", {
      min: "0",
      max: "100.00",
    });
    const yOpt = parseOptionalStrictRat(inp.y_fator, "y_fator", { gt: "0", le: "20.00" });
    const xOpt = parseOptionalStrictRat(inp.x_meta_ca_mg, "x_meta_ca_mg", {
      gt: "0",
      le: "20.00",
    });
    const usedDefaultY = yOpt === null;
    const usedDefaultX = xOpt === null;
    yUtilizado = yOpt ?? rat(cp.al_mg_fator_default);
    xUtilizado = xOpt ?? rat(cp.ca_mg_minimo_default);
    fatorDefaultProvisional = usedDefaultY || usedDefaultX;
    const deficitCaMg = rMax(R_ZERO, rSub(xUtilizado, caMg));
    const baseExpr = rAdd(rMul(yUtilizado, al), deficitCaMg);
    ncFrac = rMul(baseExpr, rDiv(R_CEM, prnt));
    if (rCmp(ncFrac, R_ZERO) === 0) {
      notaEducativa =
        "Com Al³⁺ = 0 e Ca+Mg acima da meta X, a necessidade de calagem " +
        "pelo método Al³⁺ / Ca+Mg é 0,0000 t/ha.";
      alertas.push(notaEducativa);
    }
    if (fatorDefaultProvisional) {
      alertas.push(cp.nota_al_mg_metodo);
    }
    notaFormula =
      "NC = (Y * Al + max(0, X - (Ca + Mg))) * (100 / PRNT) " +
      `[5ª Aproximação; Y=${fmtPtBr(rFixed(yUtilizado, 2))}, X=${fmtPtBr(rFixed(xUtilizado, 2))}].`;
  }

  alertas.push(
    "Calagem depende de análise laboratorial recente de solo (profundidade 0-20 cm / 20-40 cm) " +
      "e recomendação de engenheiro agrônomo.",
  );

  return {
    result: {
      metodo,
      necessidade_t_ha: rFixed(ncFrac, 4),
      prnt_pct: rFixed(prnt, 2),
      area_ha: area !== null ? rFixed(area, 4) : null,
      necessidade_total_t: area !== null ? rFixed(rMul(ncFrac, area), 4) : null,
      y_fator_utilizado: yUtilizado !== null ? rFixed(yUtilizado, 2) : null,
      x_meta_ca_mg_utilizado: xUtilizado !== null ? rFixed(xUtilizado, 2) : null,
      fator_default_provisional: fatorDefaultProvisional,
      nota_formula: notaFormula,
      nota_educativa: notaEducativa,
    },
    alertas,
  };
}

function calcularSemeadura(inp, cp) {
  if (!inp || typeof inp !== "object" || Array.isArray(inp)) {
    throw new Error("Bloco 'semeadura' deve ser um objeto.");
  }
  checkExtraKeys(inp, ALLOWED_SEMEADURA_KEYS, "semeadura");
  const popOpt = parseOptionalStrictRat(
    inp.populacao_desejada_plantas_ha,
    "populacao_desejada_plantas_ha",
    { gt: "0", le: "50000000.00" },
  );
  const metroOpt = parseOptionalStrictRat(
    inp.sementes_por_metro_linear,
    "sementes_por_metro_linear",
    { gt: "0", le: "10000.00" },
  );
  if ((popOpt !== null) === (metroOpt !== null)) {
    throw new Error(
      "Informe exatamente um entre 'populacao_desejada_plantas_ha' e 'sementes_por_metro_linear'.",
    );
  }
  const esp = parseStrictRat(inp.espacamento_linhas_m, "espacamento_linhas_m", {
    gt: "0",
    le: "50.00",
  });
  const germ = parseStrictRat(inp.germinacao_pct, "germinacao_pct", { gt: "0", le: "100" });
  const pur = parseStrictRat(inp.pureza_pct, "pureza_pct", { gt: "0", le: "100" });
  const pms = parseStrictRat(inp.pms_gramas, "pms_gramas", { gt: "0", le: "5000.00" });
  const area = parseOptionalStrictRat(inp.area_ha, "area_ha", { gt: "0", le: "10000000.00" });

  const areaM2Ha = rat(cp.semeadura_fator_gramas_ha);
  const metrosHa = rDiv(areaM2Ha, esp);
  const vcPct = rDiv(rMul(germ, pur), R_CEM);
  const vcFrac = rDiv(vcPct, R_CEM);

  let modo;
  let semViaveisM;
  let semBrutasM;
  let semBrutasHa;
  let plantasEspHa;

  if (popOpt !== null) {
    modo = "populacao_ha";
    semViaveisM = rDiv(popOpt, metrosHa);
    semBrutasM = rDiv(semViaveisM, vcFrac);
    semBrutasHa = rMul(semBrutasM, metrosHa);
    plantasEspHa = popOpt;
  } else {
    modo = "sementes_metro";
    semBrutasM = metroOpt;
    semBrutasHa = rMul(semBrutasM, metrosHa);
    semViaveisM = rMul(semBrutasM, vcFrac);
    plantasEspHa = rMul(semBrutasHa, vcFrac);
  }

  const kgHa = rDiv(rMul(semBrutasHa, pms), R_FATOR_PMS_KG);
  const kgTotal = area !== null ? rFixed(rMul(kgHa, area), 4) : null;

  return {
    modo,
    valor_cultural_pct: rFixed(vcPct, 2),
    metros_lineares_por_ha: rFixed(metrosHa, 2),
    sementes_viaveis_m: rFixed(semViaveisM, 4),
    sementes_brutas_m: rFixed(semBrutasM, 4),
    sementes_brutas_ha: rFixed(semBrutasHa, 2),
    plantas_esperadas_ha: rFixed(plantasEspHa, 2),
    kg_por_ha: rFixed(kgHa, 4),
    area_ha: area !== null ? rFixed(area, 4) : null,
    kg_total: kgTotal,
    nota_formula:
      `VC% = (G * P) / 100; metros/ha = ${fmtPtBr(cp.semeadura_fator_gramas_ha)} / e; ` +
      "kg/ha = (sementes brutas/ha * PMS) / 1.000.000.",
  };
}

function calcularCalibracao(inp, cp) {
  if (!inp || typeof inp !== "object" || Array.isArray(inp)) {
    throw new Error("Bloco 'calibracao' deve ser um objeto.");
  }
  checkExtraKeys(inp, ALLOWED_CALIBRACAO_KEYS, "calibracao");
  const q = parseStrictRat(inp.vazao_bico_l_min, "vazao_bico_l_min", { gt: "0", le: "200.00" });
  const v = parseStrictRat(inp.velocidade_km_h, "velocidade_km_h", { gt: "0", le: "100.00" });
  const e = parseStrictRat(inp.espacamento_bicos_m, "espacamento_bicos_m", {
    gt: "0",
    le: "50.00",
  });
  const tanque = parseOptionalStrictRat(inp.volume_tanque_l, "volume_tanque_l", {
    gt: "0",
    le: "100000.00",
  });
  const area = parseOptionalStrictRat(inp.area_ha, "area_ha", { gt: "0", le: "10000000.00" });

  const fator = rat(cp.calibracao_fator_constante);
  const volLHa = rDiv(rMul(q, fator), rMul(v, e));
  const autonomia = tanque !== null ? rFixed(rDiv(tanque, volLHa), 4) : null;

  let volumeTotalL = null;
  let tanquesNecessarios = null;
  let tanquesViagensInteiras = null;
  if (area !== null) {
    const volTotalRat = rMul(volLHa, area);
    volumeTotalL = rFixed(volTotalRat, 2);
    if (tanque !== null) {
      const tanquesRat = rDiv(volTotalRat, tanque);
      tanquesNecessarios = rFixed(tanquesRat, 4);
      tanquesViagensInteiras = ceilRat(tanquesRat);
    }
  }

  return {
    result: {
      volume_calda_l_ha: rFixed(volLHa, 4),
      volume_tanque_l: tanque !== null ? rFixed(tanque, 2) : null,
      autonomia_ha_tanque: autonomia,
      area_ha: area !== null ? rFixed(area, 4) : null,
      volume_total_l: volumeTotalL,
      tanques_necessarios: tanquesNecessarios,
      tanques_viagens_inteiras: tanquesViagensInteiras,
      nota_formula:
        `V (L/ha) = (q * ${fmtPtBr(cp.calibracao_fator_constante)}) / (v * e), ` +
        "com q em L/min, v em km/h e e em m.",
      nota_lei_14785: cp.nota_calibracao_lei_14785,
    },
    alertas: [cp.nota_calibracao_lei_14785],
  };
}

function calcularConversao(inp, cp) {
  if (!inp || typeof inp !== "object" || Array.isArray(inp)) {
    throw new Error("Bloco 'conversao' deve ser um objeto.");
  }
  checkExtraKeys(inp, ALLOWED_CONVERSAO_KEYS, "conversao");
  const categoria = inp.categoria;
  if (categoria !== "area" && categoria !== "massa") {
    throw new Error(`Categoria de conversão inválida: '${categoria}'.`);
  }
  const valor = parseStrictRat(inp.valor, "valor", { min: "0", max: "1000000000.00" });
  const unidadeOrigem = inp.unidade_origem;

  let unidadeBase;
  let fatores;
  let lista;
  if (categoria === "area") {
    if (!UNIDADES_AREA.includes(unidadeOrigem)) {
      throw new Error(
        `Unidade '${unidadeOrigem}' não pertence à categoria 'area' (conversão cruzada área <-> massa proibida).`,
      );
    }
    unidadeBase = "hectare";
    fatores = cp.area_fatores_ha;
    lista = UNIDADES_AREA;
  } else {
    if (!UNIDADES_MASSA.includes(unidadeOrigem)) {
      throw new Error(
        `Unidade '${unidadeOrigem}' não pertence à categoria 'massa' (conversão cruzada massa <-> área proibida).`,
      );
    }
    unidadeBase = "quilograma";
    fatores = cp.massa_fatores_kg;
    lista = UNIDADES_MASSA;
  }

  const baseRat = rMul(valor, rat(fatores[unidadeOrigem]));
  const conversoes = {};
  for (const u of lista) {
    conversoes[u] = rFixed(rDiv(baseRat, rat(fatores[u])), 6);
  }

  return {
    categoria,
    unidade_origem: unidadeOrigem,
    valor_origem: rFixed(valor, 6),
    unidade_base: unidadeBase,
    valor_base: rFixed(baseRat, 6),
    conversoes,
    nota_conversao: cp.nota_conversao_regional,
  };
}

export function calcularCampoUtil(input, paramsPayload, competenciaOverride = null) {
  assertNoRuralPii(input, "Canivete agronômico");
  if (!input || typeof input !== "object" || Array.isArray(input)) {
    throw new Error("Entrada do canivete agronômico deve ser um objeto.");
  }
  checkExtraKeys(input, ALLOWED_TOP_KEYS, "campo_util");

  const hasAny =
    (input.calagem !== null && input.calagem !== undefined) ||
    (input.semeadura !== null && input.semeadura !== undefined) ||
    (input.calibracao !== null && input.calibracao !== undefined) ||
    (input.conversao !== null && input.conversao !== undefined);
  if (!hasAny) {
    throw new Error(
      "Informe pelo menos um sub-bloco de cálculo: 'calagem', 'semeadura', 'calibracao' ou 'conversao'.",
    );
  }

  const ref = competenciaOverride || input.competencia || null;
  const params = selectParamsVersion(paramsPayload, ref);
  const cp = params.campo_util;

  const alertas = [];
  let calagemRes = null;
  let semeaduraRes = null;
  let calibracaoRes = null;
  let conversaoRes = null;

  if (input.calagem !== null && input.calagem !== undefined) {
    const out = calcularCalagem(input.calagem, cp);
    calagemRes = out.result;
    alertas.push(...out.alertas);
  }
  if (input.semeadura !== null && input.semeadura !== undefined) {
    semeaduraRes = calcularSemeadura(input.semeadura, cp);
  }
  if (input.calibracao !== null && input.calibracao !== undefined) {
    const out = calcularCalibracao(input.calibracao, cp);
    calibracaoRes = out.result;
    alertas.push(...out.alertas);
  }
  if (input.conversao !== null && input.conversao !== undefined) {
    conversaoRes = calcularConversao(input.conversao, cp);
  }

  return {
    versao_parametros: params.meta.version,
    provisional: Boolean(cp.provisional),
    calagem: calagemRes,
    semeadura: semeaduraRes,
    calibracao: calibracaoRes,
    conversao: conversaoRes,
    alertas,
    citacoes: buildCitations(cp),
    aviso_legal: AVISO_LEGAL_CAMPO_UTIL,
  };
}
