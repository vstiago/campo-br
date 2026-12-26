/**
 * Motor determinístico exato (BigInt racional, zero float IEEE-754) para
 * Pecuária (Corte & Leite) + Taxa de Lotação do ITR (WBS 10.2).
 *
 * Paridade exata com `src/campo_br/rules/pecuaria.py`.
 */

import {
  R_CEM,
  R_ONE,
  R_ZERO,
  parseDecimalParts,
  rCmp,
  rDiv,
  rFixed,
  rMax,
  rMin,
  rMul,
  rSub,
  rAdd,
  rToPlainString,
  rat,
  selectParamsVersion,
} from "./money.js";
import { assertNoRuralPii } from "./pii.js";
import {
  AMAZONIA_OCIDENTAL_UFS,
  AMAZONIA_ORIENTAL_UFS_INTEGRAL,
  PANTANAL_UFS,
} from "./terra-itr.js";

export const AVISO_LEGAL_PECUARIA =
  "Resultado informativo e educacional com base na Lei nº 9.393/1996, na IN SRF nº 256/2002 " +
  "(Anexo I), no Manual DITR 2026 da Receita Federal e em referenciais zootécnicos da Embrapa " +
  "(1 UA = 450 kg PV). Os índices reais de manejo e lotação dependem da capacidade de suporte " +
  "local da pastagem, e a conferência fiscal definitiva do ITR exige o índice municipal exato " +
  "do Anexo I da IN SRF nº 256/2002. Este cálculo NÃO substitui engenheiro agrônomo, " +
  "zootecnista, médico veterinário, contador rural, EMATER/ATER ou orientação da Receita Federal.";

const VALID_REGIOES = new Set([
  "amazonia_ocidental_pantanal",
  "amazonia_oriental_semiarido",
  "demais",
]);
const VALID_ZONAS = new Set(["zp1", "zp2", "zp3", "zp4", "zp5"]);
const VALID_COMPETENCIAS = new Set(["2026-12", "2027-01"]);

const ALLOWED_KEYS = new Set([
  "code_muni",
  "regiao_itr",
  "area_total_imovel_ha",
  "area_pastagem_ha",
  "area_outras_utilizadas_ha",
  "area_aproveitavel_total_ha",
  "area_tributavel_ha",
  "vtn_total_brl",
  "zona_pecuaria",
  "indice_lotacao_override_cab_ha",
  "touros",
  "vacas",
  "bois_terminacao",
  "novilhos_recria",
  "bezerros",
  "equinos",
  "bubalinos",
  "ovinos_caprinos",
  "boi_gordo",
  "leite",
  "competencia",
]);

const ALLOWED_BOI_KEYS = new Set([
  "quantidade_cabecas_venda",
  "peso_vivo_medio_kg",
  "quebra_transporte_pct",
  "rendimento_carcaca_pct",
  "preco_arroba_brl",
  "custo_total_lote_brl",
]);

const ALLOWED_LEITE_KEYS = new Set([
  "producao_diaria_litros",
  "custo_por_litro_brl",
  "preco_recebido_litro_brl",
  "custo_fixo_mensal_brl",
]);

const MAX_AREA_HA = rat("1000000.00");
const MAX_VTN_BRL = rat("10000000000.00");
const MAX_PRECO_BRL = rat("1000000.00");
const MAX_CUSTO_LOTE_BRL = rat("1000000000.00");
const MAX_REBANHO = 5000000;
const MAX_PESO_BOI_KG = rat("2000.00");
const MAX_INDICE_OVERRIDE = rat("20.00");
const MAX_LEITE_LITROS_DIA = rat("1000000.00");

const GU_80 = rat("80");
const GU_65 = rat("65");
const GU_50 = rat("50");
const GU_30 = rat("30");

function fmtPtBrRaw(rawStr, r) {
  if (typeof rawStr === "string") {
    const trimmed = rawStr.trim();
    if (trimmed) {
      const parts = parseDecimalParts(trimmed);
      const neg = parts.intVal < 0n;
      const absV = neg ? -parts.intVal : parts.intVal;
      const s = absV.toString().padStart(parts.scale + 1, "0");
      const intPart = s.slice(0, s.length - parts.scale) || "0";
      const fracPart = parts.scale > 0 ? s.slice(s.length - parts.scale) : "";
      return (neg ? "-" : "") + (fracPart ? `${intPart},${fracPart}` : intPart);
    }
  }
  return rToPlainString(r).replace(".", ",");
}

function fmtPtBrFixed(r, places) {
  return rFixed(r, places).replace(".", ",");
}

function fmtPyStrDecimal(rawStr, r) {
  if (typeof rawStr === "string") {
    const trimmed = rawStr.trim();
    if (trimmed) {
      const parts = parseDecimalParts(trimmed);
      const neg = parts.intVal < 0n;
      const absV = neg ? -parts.intVal : parts.intVal;
      const s = absV.toString().padStart(parts.scale + 1, "0");
      const intPart = s.slice(0, s.length - parts.scale) || "0";
      const fracPart = parts.scale > 0 ? s.slice(s.length - parts.scale) : "";
      return (neg ? "-" : "") + (fracPart ? `${intPart}.${fracPart}` : intPart);
    }
  }
  return rToPlainString(r);
}

function parseStrictDecimalInput(raw, fieldName, { required = false, defaultValue = null } = {}) {
  if (raw === undefined || raw === null) {
    if (required) {
      throw new Error(`Campo '${fieldName}' é obrigatório.`);
    }
    if (defaultValue === null) {
      return { value: null, rawStr: null };
    }
    return { value: rat(defaultValue), rawStr: defaultValue };
  }
  if (typeof raw === "boolean") {
    throw new Error(`Campo '${fieldName}' não aceita booleano.`);
  }
  if (typeof raw === "number") {
    if (!Number.isFinite(raw) || !Number.isInteger(raw)) {
      throw new Error(
        `Campo '${fieldName}' rejeitou float/não-inteiro para preservar aritmética exata; use string decimal.`,
      );
    }
    return { value: rat(raw), rawStr: String(raw) };
  }
  if (typeof raw === "bigint") {
    return { value: rat(raw), rawStr: raw.toString() };
  }
  if (typeof raw !== "string") {
    throw new Error(`Campo '${fieldName}' possui tipo inválido.`);
  }
  const cleaned = raw.replace(/\u00a0/g, " ").trim();
  if (!cleaned) {
    throw new Error(`Campo '${fieldName}' está vazio.`);
  }
  if (cleaned.includes("_")) {
    throw new Error(`Campo '${fieldName}' possui separador '_' inválido.`);
  }
  let s = cleaned;
  let sign = "";
  if (s[0] === "+" || s[0] === "-") {
    sign = s[0];
    s = s.slice(1).trim();
  }
  if (s.toUpperCase().startsWith("R$")) {
    s = s.slice(2).trim();
  }
  if (!s) {
    throw new Error(`Campo '${fieldName}' está vazio.`);
  }
  if (s[0] === "+" || s[0] === "-") {
    if (sign) {
      throw new Error(`Campo '${fieldName}' possui sinal duplicado.`);
    }
    sign = s[0];
    s = s.slice(1).trim();
  }
  s = sign + s.replace(/\s+/g, "");
  if (s.includes(",") && s.includes(".")) {
    if (s.lastIndexOf(",") > s.lastIndexOf(".")) {
      s = s.replace(/\./g, "").replace(",", ".");
    } else {
      s = s.replace(/,/g, "");
    }
  } else if (s.includes(",")) {
    if ((s.match(/,/g) || []).length > 1) {
      throw new Error(`Campo '${fieldName}' possui formato decimal inválido.`);
    }
    s = s.replace(",", ".");
  }
  if (!/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$/.test(s)) {
    throw new Error(`Campo '${fieldName}' possui formato decimal inválido: '${raw}'.`);
  }
  return { value: rat(s), rawStr: s };
}

function parseStrictInt(raw, fieldName, { defaultValue = 0, min = 0, max = MAX_REBANHO } = {}) {
  if (raw === undefined || raw === null) {
    return defaultValue;
  }
  if (typeof raw === "boolean" || typeof raw !== "number" || !Number.isInteger(raw)) {
    throw new Error(`Campo '${fieldName}' exige número inteiro estrito.`);
  }
  if (raw < min || raw > max) {
    throw new Error(`Campo '${fieldName}' fora da faixa permitida (${min} a ${max}).`);
  }
  return raw;
}

function parseCodeMuni(raw) {
  if (raw === undefined || raw === null) return null;
  if (typeof raw === "boolean") {
    throw new Error("Campo 'code_muni' não aceita booleano.");
  }
  let code;
  if (typeof raw === "number") {
    if (!Number.isInteger(raw)) {
      throw new Error("Campo 'code_muni' deve ser inteiro de 7 dígitos.");
    }
    code = raw;
  } else if (typeof raw === "string") {
    const trimmed = raw.trim();
    if (!/^\d{7}$/.test(trimmed)) {
      throw new Error("Campo 'code_muni' deve conter exatamente 7 dígitos numéricos.");
    }
    code = Number(trimmed);
  } else {
    throw new Error("Campo 'code_muni' inválido.");
  }
  if (code < 1000000 || code > 9999999) {
    throw new Error("Campo 'code_muni' fora do intervalo IBGE (1000000-9999999).");
  }
  return code;
}

function assertOnlyAllowedKeys(obj, allowed, label) {
  if (!obj || typeof obj !== "object" || Array.isArray(obj)) {
    throw new Error(`Entrada inválida para ${label}.`);
  }
  for (const key of Object.keys(obj)) {
    if (!allowed.has(key)) {
      throw new Error(`Campo não reconhecido em ${label}: '${key}'.`);
    }
  }
}

function assertRange(r, fieldName, { gt = null, ge = null, lt = null, le = null } = {}) {
  if (gt !== null && rCmp(r, gt) <= 0) {
    throw new Error(`Campo '${fieldName}' deve ser > ${rToPlainString(gt)}.`);
  }
  if (ge !== null && rCmp(r, ge) < 0) {
    throw new Error(`Campo '${fieldName}' deve ser >= ${rToPlainString(ge)}.`);
  }
  if (lt !== null && rCmp(r, lt) >= 0) {
    throw new Error(`Campo '${fieldName}' deve ser < ${rToPlainString(lt)}.`);
  }
  if (le !== null && rCmp(r, le) > 0) {
    throw new Error(`Campo '${fieldName}' deve ser <= ${rToPlainString(le)}.`);
  }
}

function resolveRegiaoDispensaItr(muni) {
  if (AMAZONIA_OCIDENTAL_UFS.has(muni.uf)) {
    return ["amazonia_ocidental_pantanal", `${muni.name}/${muni.uf} pertence à Amazônia Ocidental.`];
  }
  if (PANTANAL_UFS.has(muni.uf) && muni.bioma === "Pantanal") {
    return [
      "amazonia_ocidental_pantanal",
      `${muni.name}/${muni.uf} possui bioma municipal predominante 'Pantanal'. Confirme no imóvel se a área pertence ao Pantanal Mato-Grossense/Sul-Mato-Grossense.`,
    ];
  }
  const isAmOr =
    AMAZONIA_ORIENTAL_UFS_INTEGRAL.has(muni.uf) ||
    (muni.uf === "MA" && Boolean(muni.amazonia_legal));
  if (isAmOr) {
    return ["amazonia_oriental_semiarido", `${muni.name}/${muni.uf} pertence à Amazônia Oriental.`];
  }
  if (muni.semiarido) {
    return [
      "amazonia_oriental_semiarido",
      `${muni.name}/${muni.uf} pertence ao Semiárido (proxy conservadora do Polígono das Secas para a dispensa do índice de lotação do ITR).`,
    ];
  }
  return ["demais", `${muni.name}/${muni.uf} enquadra-se na faixa geral ('demais municípios').`];
}

function lookupItrFaixa(areaTotal, faixas) {
  for (const faixa of faixas) {
    const withinMin = rCmp(areaTotal, rat(faixa.area_min_exclusiva_ha)) > 0;
    const withinMax =
      faixa.area_max_ha == null || rCmp(areaTotal, rat(faixa.area_max_ha)) <= 0;
    if (withinMin && withinMax) {
      return faixa;
    }
  }
  throw new Error(`Nenhuma faixa de alíquota do ITR encontrada para ${rToPlainString(areaTotal)} ha.`);
}

function lookupItrAliquotaStr(faixa, areaUtilizada, areaAproveitavel) {
  if (rCmp(areaAproveitavel, R_ZERO) === 0) return faixa.gu_acima_80_pct;
  const utilScaled = rMul(areaUtilizada, R_CEM);
  if (rCmp(utilScaled, rMul(GU_80, areaAproveitavel)) > 0) return faixa.gu_acima_80_pct;
  if (rCmp(utilScaled, rMul(GU_65, areaAproveitavel)) > 0) return faixa.gu_acima_65_ate_80_pct;
  if (rCmp(utilScaled, rMul(GU_50, areaAproveitavel)) > 0) return faixa.gu_acima_50_ate_65_pct;
  if (rCmp(utilScaled, rMul(GU_30, areaAproveitavel)) > 0) return faixa.gu_acima_30_ate_50_pct;
  return faixa.gu_ate_30_pct;
}

function classificarFaixaGu(areaUtilizada, areaAproveitavel) {
  const utilScaled = rMul(areaUtilizada, R_CEM);
  if (rCmp(utilScaled, rMul(GU_80, areaAproveitavel)) > 0) return ">80";
  if (rCmp(utilScaled, rMul(GU_65, areaAproveitavel)) > 0) return "65-80";
  if (rCmp(utilScaled, rMul(GU_50, areaAproveitavel)) > 0) return "50-65";
  if (rCmp(utilScaled, rMul(GU_30, areaAproveitavel)) > 0) return "30-50";
  return "<=30";
}

function limiarDispensaPorRegiao(pp, regiao) {
  if (regiao === "amazonia_ocidental_pantanal") {
    return pp.limiar_dispensa_amazonia_ocidental_pantanal_ha;
  }
  if (regiao === "amazonia_oriental_semiarido") {
    return pp.limiar_dispensa_amazonia_oriental_semiarido_ha;
  }
  return pp.limiar_dispensa_demais_ha;
}

function buildCitations(pp) {
  return [
    {
      norma: "Lei nº 9.393/1996",
      dispositivo: "Art. 10, § 1º, V, 'b' e Anexo",
      url_oficial: pp.url_lei_9393,
      resumo:
        "Define a área de pastagem aceita no cálculo do Grau de Utilização (GU) " +
        "do ITR, observados os índices de lotação mínima por zona pecuária, e a " +
        "tabela progressiva de alíquotas.",
      provisional: false,
    },
    {
      norma: "IN SRF nº 256/2002 / Manual DITR 2026 (RFB)",
      dispositivo: "Anexo I — Índices de lotação mínima e dispensa por área total",
      url_oficial: pp.url_manual_ditr,
      resumo:
        `Dispensa de índice abaixo de ${fmtPtBrRaw(pp.limiar_dispensa_amazonia_ocidental_pantanal_ha)} ha ` +
        "(Amazônia Ocidental/Pantanal), " +
        `${fmtPtBrRaw(pp.limiar_dispensa_amazonia_oriental_semiarido_ha)} ha ` +
        "(Amazônia Oriental/Polígono das Secas) ou " +
        `${fmtPtBrRaw(pp.limiar_dispensa_demais_ha)} ha (demais municípios). ` +
        "Cabeças ajustadas: grande porte = 1,00; médio porte (ovinos/caprinos) = 0,25. " +
        "Tabela ZP1-ZP5 simplificada é provisória (use o override municipal exato).",
      provisional: Boolean(pp.provisional),
    },
    {
      norma: "Referenciais zootécnicos Embrapa",
      dispositivo: `Unidade Animal (1 UA = ${fmtPtBrRaw(pp.ua_referencia_kg)} kg PV)`,
      url_oficial: pp.url_embrapa,
      resumo:
        "Coeficientes médios de conversão de categorias do rebanho em Unidade Animal " +
        "(UA) para planejamento de manejo de pastagem — distintos das cabeças ajustadas " +
        "fiscais do ITR.",
      provisional: false,
    },
  ];
}

/**
 * Calcula UA/ha, lotação mínima do ITR, impacto em GU/alíquota, boi gordo e leite.
 *
 * @param {object} input Entrada anônima Zero-PII.
 * @param {object} paramsPayload Conteúdo de `web/data/params.json`.
 * @param {object|null} muni Objeto municipal opcional (quando `code_muni` informado).
 * @param {string|null} refVersion Versão/data normativa opcional (`"2026-12"` ou `"2027-01"`).
 */
export function calcularPecuaria(input, paramsPayload, muni = null, refVersion = null) {
  assertNoRuralPii(input, "pecuaria");
  assertOnlyAllowedKeys(input, ALLOWED_KEYS, "pecuaria");

  if (input.competencia !== undefined && input.competencia !== null) {
    if (typeof input.competencia !== "string" || !VALID_COMPETENCIAS.has(input.competencia)) {
      throw new Error(`Competência inválida: '${input.competencia}'.`);
    }
  }
  const codeMuni = parseCodeMuni(input.code_muni);
  if (codeMuni !== null && (!muni || Number(muni.code_muni) !== codeMuni)) {
    throw new Error(`Município IBGE ${codeMuni} não carregado para cálculo de pecuária.`);
  }

  let regiaoOverride = null;
  if (input.regiao_itr !== undefined && input.regiao_itr !== null) {
    if (typeof input.regiao_itr !== "string" || !VALID_REGIOES.has(input.regiao_itr)) {
      throw new Error(`regiao_itr inválida: '${input.regiao_itr}'.`);
    }
    regiaoOverride = input.regiao_itr;
  }

  const zonaCodigo = input.zona_pecuaria ?? "zp3";
  if (typeof zonaCodigo !== "string" || !VALID_ZONAS.has(zonaCodigo)) {
    throw new Error(`zona_pecuaria inválida: '${zonaCodigo}'.`);
  }

  const areaTotalP = parseStrictDecimalInput(input.area_total_imovel_ha, "area_total_imovel_ha");
  if (areaTotalP.value !== null) {
    assertRange(areaTotalP.value, "area_total_imovel_ha", { gt: R_ZERO, le: MAX_AREA_HA });
  }
  const areaPastP = parseStrictDecimalInput(input.area_pastagem_ha, "area_pastagem_ha", {
    required: true,
  });
  assertRange(areaPastP.value, "area_pastagem_ha", { gt: R_ZERO, le: MAX_AREA_HA });

  const areaOutrasP = parseStrictDecimalInput(
    input.area_outras_utilizadas_ha,
    "area_outras_utilizadas_ha",
    { defaultValue: "0.00" },
  );
  assertRange(areaOutrasP.value, "area_outras_utilizadas_ha", { ge: R_ZERO, le: MAX_AREA_HA });

  const areaAprovP = parseStrictDecimalInput(
    input.area_aproveitavel_total_ha,
    "area_aproveitavel_total_ha",
  );
  if (areaAprovP.value !== null) {
    assertRange(areaAprovP.value, "area_aproveitavel_total_ha", { gt: R_ZERO, le: MAX_AREA_HA });
  }
  const areaTribP = parseStrictDecimalInput(input.area_tributavel_ha, "area_tributavel_ha");
  if (areaTribP.value !== null) {
    assertRange(areaTribP.value, "area_tributavel_ha", { gt: R_ZERO, le: MAX_AREA_HA });
  }
  const vtnP = parseStrictDecimalInput(input.vtn_total_brl, "vtn_total_brl");
  if (vtnP.value !== null) {
    assertRange(vtnP.value, "vtn_total_brl", { ge: R_ZERO, le: MAX_VTN_BRL });
  }
  const indiceOverrideP = parseStrictDecimalInput(
    input.indice_lotacao_override_cab_ha,
    "indice_lotacao_override_cab_ha",
  );
  if (indiceOverrideP.value !== null) {
    assertRange(indiceOverrideP.value, "indice_lotacao_override_cab_ha", {
      gt: R_ZERO,
      le: MAX_INDICE_OVERRIDE,
    });
  }

  // Consistência de áreas
  const areaUtilDeclExact = rAdd(areaPastP.value, areaOutrasP.value);
  if (areaAprovP.value !== null && rCmp(areaUtilDeclExact, areaAprovP.value) > 0) {
    throw new Error(
      "Soma de area_pastagem_ha + area_outras_utilizadas_ha não pode superar area_aproveitavel_total_ha.",
    );
  }
  if (areaTotalP.value !== null) {
    if (rCmp(areaUtilDeclExact, areaTotalP.value) > 0) {
      throw new Error(
        "Soma de area_pastagem_ha + area_outras_utilizadas_ha não pode superar area_total_imovel_ha.",
      );
    }
    if (areaAprovP.value !== null && rCmp(areaAprovP.value, areaTotalP.value) > 0) {
      throw new Error("area_aproveitavel_total_ha não pode superar area_total_imovel_ha.");
    }
    if (areaTribP.value !== null && rCmp(areaTribP.value, areaTotalP.value) > 0) {
      throw new Error("area_tributavel_ha não pode superar area_total_imovel_ha.");
    }
  }
  if (
    areaTribP.value !== null &&
    areaAprovP.value !== null &&
    rCmp(areaAprovP.value, areaTribP.value) > 0
  ) {
    throw new Error("area_aproveitavel_total_ha não pode superar area_tributavel_ha.");
  }

  const counts = {
    touros: parseStrictInt(input.touros, "touros"),
    vacas: parseStrictInt(input.vacas, "vacas"),
    bois_terminacao: parseStrictInt(input.bois_terminacao, "bois_terminacao"),
    novilhos_recria: parseStrictInt(input.novilhos_recria, "novilhos_recria"),
    bezerros: parseStrictInt(input.bezerros, "bezerros"),
    equinos: parseStrictInt(input.equinos, "equinos"),
    bubalinos: parseStrictInt(input.bubalinos, "bubalinos"),
    ovinos_caprinos: parseStrictInt(input.ovinos_caprinos, "ovinos_caprinos"),
  };

  let boiInput = null;
  if (input.boi_gordo !== undefined && input.boi_gordo !== null) {
    assertOnlyAllowedKeys(input.boi_gordo, ALLOWED_BOI_KEYS, "boi_gordo");
    const qtdBoi = parseStrictInt(input.boi_gordo.quantidade_cabecas_venda, "quantidade_cabecas_venda");
    const pesoVivoP = parseStrictDecimalInput(input.boi_gordo.peso_vivo_medio_kg, "peso_vivo_medio_kg", {
      required: true,
    });
    assertRange(pesoVivoP.value, "peso_vivo_medio_kg", { gt: R_ZERO, le: MAX_PESO_BOI_KG });
    const quebraP = parseStrictDecimalInput(
      input.boi_gordo.quebra_transporte_pct,
      "quebra_transporte_pct",
      { defaultValue: "0.00" },
    );
    assertRange(quebraP.value, "quebra_transporte_pct", { ge: R_ZERO, lt: rat("50") });
    const rendP = parseStrictDecimalInput(
      input.boi_gordo.rendimento_carcaca_pct,
      "rendimento_carcaca_pct",
      { required: true },
    );
    assertRange(rendP.value, "rendimento_carcaca_pct", { gt: R_ZERO, le: R_CEM });
    const precoArrP = parseStrictDecimalInput(input.boi_gordo.preco_arroba_brl, "preco_arroba_brl", {
      required: true,
    });
    assertRange(precoArrP.value, "preco_arroba_brl", { ge: R_ZERO, le: MAX_PRECO_BRL });
    const custoLoteP = parseStrictDecimalInput(
      input.boi_gordo.custo_total_lote_brl,
      "custo_total_lote_brl",
    );
    if (custoLoteP.value !== null) {
      assertRange(custoLoteP.value, "custo_total_lote_brl", { ge: R_ZERO, le: MAX_CUSTO_LOTE_BRL });
    }
    boiInput = {
      quantidade_cabecas_venda: qtdBoi,
      peso_vivo_medio_kg: pesoVivoP.value,
      quebra_transporte_pct: quebraP.value,
      rendimento_carcaca_pct: rendP.value,
      preco_arroba_brl: precoArrP.value,
      custo_total_lote_brl: custoLoteP.value,
    };
  }

  let leiteInput = null;
  if (input.leite !== undefined && input.leite !== null) {
    assertOnlyAllowedKeys(input.leite, ALLOWED_LEITE_KEYS, "leite");
    const prodDiaP = parseStrictDecimalInput(
      input.leite.producao_diaria_litros,
      "producao_diaria_litros",
      { required: true },
    );
    assertRange(prodDiaP.value, "producao_diaria_litros", { ge: R_ZERO, le: MAX_LEITE_LITROS_DIA });
    const custoLP = parseStrictDecimalInput(input.leite.custo_por_litro_brl, "custo_por_litro_brl", {
      required: true,
    });
    assertRange(custoLP.value, "custo_por_litro_brl", { ge: R_ZERO, le: MAX_PRECO_BRL });
    const precoLP = parseStrictDecimalInput(
      input.leite.preco_recebido_litro_brl,
      "preco_recebido_litro_brl",
      { required: true },
    );
    assertRange(precoLP.value, "preco_recebido_litro_brl", { ge: R_ZERO, le: MAX_PRECO_BRL });
    const custoFixoP = parseStrictDecimalInput(
      input.leite.custo_fixo_mensal_brl,
      "custo_fixo_mensal_brl",
    );
    if (custoFixoP.value !== null) {
      assertRange(custoFixoP.value, "custo_fixo_mensal_brl", { ge: R_ZERO, le: MAX_CUSTO_LOTE_BRL });
    }
    leiteInput = {
      producao_diaria_litros: prodDiaP.value,
      custo_por_litro_brl: custoLP.value,
      preco_recebido_litro_brl: precoLP.value,
      custo_fixo_mensal_brl: custoFixoP.value,
    };
  }

  const ref = refVersion ?? input.competencia ?? null;
  const params = selectParamsVersion(paramsPayload, ref);
  const pp = params.pecuaria;
  const itrParams = params.itr;

  const alertas = [];
  const citacoes = buildCitations(pp);

  // 1. Resolução municipal / região de dispensa ITR
  let modulosFiscais = null;
  let regiaoItr;
  let regiaoJustificativa;

  if (codeMuni !== null && muni !== null) {
    const [regMuni, justMuni] = resolveRegiaoDispensaItr(muni);
    if (areaTotalP.value !== null) {
      modulosFiscais = rFixed(rDiv(areaTotalP.value, rat(muni.mf_ha)), 4);
    }
    if (regiaoOverride !== null) {
      regiaoItr = regiaoOverride;
      if (regiaoOverride !== regMuni) {
        regiaoJustificativa =
          `Override manual '${regiaoOverride}' aplicado (divergente da ` +
          `classificação municipal de ${muni.name}/${muni.uf}: '${regMuni}').`;
        alertas.push(regiaoJustificativa);
      } else {
        regiaoJustificativa = justMuni;
      }
    } else {
      regiaoItr = regMuni;
      regiaoJustificativa = justMuni;
    }
  } else if (regiaoOverride !== null) {
    regiaoItr = regiaoOverride;
    regiaoJustificativa = `Região informada manualmente pelo usuário: '${regiaoOverride}'.`;
  } else {
    regiaoItr = "demais";
    regiaoJustificativa =
      "Município/região não informado: adotada a faixa geral ('demais municípios').";
  }

  const limiarStr = limiarDispensaPorRegiao(pp, regiaoItr);
  const limiarDispensa = rat(limiarStr);

  // 2. Rebanho agregado: UA (Embrapa) vs Cabeças Ajustadas (ITR / IN SRF 256/2002)
  const categoriasOut = [];
  let cabecasTotais = 0;
  let cabecasGrande = 0;
  let cabecasMedio = 0;
  let uaTotalExact = R_ZERO;
  let cabAjustExact = R_ZERO;

  const fatorGrande = rat(pp.fator_itr_grande_porte);
  const fatorMedio = rat(pp.fator_itr_medio_porte);

  for (const cat of pp.categorias) {
    const qtd = counts[cat.campo_entrada];
    const qtdRat = rat(qtd);
    const fatorItrStr = cat.porte_itr === "grande" ? pp.fator_itr_grande_porte : pp.fator_itr_medio_porte;
    const fatorItrRat = cat.porte_itr === "grande" ? fatorGrande : fatorMedio;
    const uaSubExact = rMul(qtdRat, rat(cat.coef_ua));
    const cabSubExact = rMul(qtdRat, fatorItrRat);

    cabecasTotais += qtd;
    if (cat.porte_itr === "grande") cabecasGrande += qtd;
    else cabecasMedio += qtd;
    uaTotalExact = rAdd(uaTotalExact, uaSubExact);
    cabAjustExact = rAdd(cabAjustExact, cabSubExact);

    categoriasOut.push({
      codigo: cat.codigo,
      nome: cat.nome,
      quantidade: qtd,
      porte_itr: cat.porte_itr,
      coef_ua: cat.coef_ua,
      ua_subtotal: rFixed(uaSubExact, 2),
      fator_itr: fatorItrStr,
      cabecas_ajustadas_itr_subtotal: rFixed(cabSubExact, 2),
    });
  }

  const uaPorHaExact = rDiv(uaTotalExact, areaPastP.value);
  const lotacaoItrExact = rDiv(cabAjustExact, areaPastP.value);

  if (cabecasMedio > 0) {
    const equivMedio = rMul(rat(cabecasMedio), fatorMedio);
    alertas.push(
      `Atenção à regra fiscal de médio porte: ${cabecasMedio} ovino(s)/caprino(s) ` +
        `correspondem a ${fmtPtBrFixed(equivMedio, 2)} ` +
        "cabeças ajustadas no ITR (fator 0,25 — 4 para 1, IN SRF nº 256/2002), " +
        "valor diferente do peso em UA para manejo zootécnico.",
    );
  }

  // 3. Enquadramento de lotação mínima do ITR
  const zona = pp.zonas_pecuaria.find((z) => z.codigo === zonaCodigo);
  if (!zona) {
    throw new Error(`Zona pecuária não configurada: '${zonaCodigo}'.`);
  }

  let indiceMin;
  let indiceMinRaw;
  let indiceOrigem;
  let indiceProvisional;

  if (indiceOverrideP.value !== null) {
    indiceMin = indiceOverrideP.value;
    indiceMinRaw = indiceOverrideP.rawStr;
    indiceOrigem = "override_usuario";
    indiceProvisional = false;
  } else {
    indiceMin = rat(zona.indice_cab_ha);
    indiceMinRaw = zona.indice_cab_ha;
    indiceOrigem = "zona_referencial_provisoria";
    indiceProvisional = Boolean(zona.provisional);
    alertas.push(
      `Índice de lotação mínima de ${fmtPtBrRaw(indiceMinRaw)} cab. ajust./ha obtido da ` +
        `tabela referencial provisória (${zona.nome}). Confirme o índice oficial do seu ` +
        "município no Anexo I da IN SRF nº 256/2002 e use o campo de override " +
        "para cálculo exato.",
    );
  }

  const areaCalcExact = rDiv(cabAjustExact, indiceMin);
  const atendeIndiceNumerico = rCmp(cabAjustExact, rMul(indiceMin, areaPastP.value)) >= 0;

  let dispensado;
  let motivoEnq;
  if (areaTotalP.value === null) {
    dispensado = false;
    motivoEnq =
      "Área total do imóvel não informada: simulada sujeição ao índice de lotação mínima " +
      `(${fmtPyStrDecimal(indiceMinRaw, indiceMin)} cab. ajust./ha). Imóveis abaixo de ${limiarStr} ha nesta ` +
      "região são dispensados na DITR.";
    alertas.push(
      `Área total não informada: assumida sujeição ao índice de lotação mínima. ` +
        `Se o imóvel tiver área total inferior a ${fmtPtBrRaw(limiarStr)} ha, ` +
        "a pastagem declarada é aceita integralmente sem corte pelo índice (Manual DITR 2026).",
    );
  } else if (rCmp(areaTotalP.value, limiarDispensa) < 0) {
    dispensado = true;
    motivoEnq =
      `Imóvel com área total (${fmtPyStrDecimal(areaTotalP.rawStr, areaTotalP.value)} ha) inferior ao limite ` +
      `regional de ${limiarStr} ha: dispensado da aplicação do índice de lotação ` +
      "mínima na DITR (área de pastagem declarada aceita integralmente).";
  } else {
    dispensado = false;
    motivoEnq =
      `Imóvel com área total (${fmtPyStrDecimal(areaTotalP.rawStr, areaTotalP.value)} ha) igual ou superior a ` +
      `${limiarStr} ha: sujeito ao índice de lotação mínima (IN SRF nº 256/2002).`;
  }

  let areaAceitaExact;
  let excedenteExact;
  let atendeLotacaoMinima;
  if (dispensado) {
    areaAceitaExact = areaPastP.value;
    excedenteExact = R_ZERO;
    atendeLotacaoMinima = true;
  } else {
    areaAceitaExact = rMin(areaPastP.value, areaCalcExact);
    excedenteExact = rMax(R_ZERO, rSub(areaPastP.value, areaAceitaExact));
    atendeLotacaoMinima = atendeIndiceNumerico;
    if (!atendeLotacaoMinima) {
      alertas.push(
        `Lotação abaixo do índice mínimo do ITR (${fmtPtBrFixed(lotacaoItrExact, 2)} vs. ` +
          `${fmtPtBrRaw(indiceMinRaw)} cab. ajust./ha): ` +
          `${fmtPtBrFixed(excedenteExact, 2)} ha de pastagem excedente não seriam aceitos ` +
          "no Grau de Utilização (GU) da DITR.",
      );
    }
  }

  const lotacaoItr = {
    regiao_itr: regiaoItr,
    regiao_justificativa: regiaoJustificativa,
    limiar_dispensa_ha: rFixed(limiarDispensa, 2),
    area_total_imovel_ha: areaTotalP.value !== null ? rFixed(areaTotalP.value, 2) : null,
    dispensado_indice_lotacao: dispensado,
    motivo_enquadramento: motivoEnq,
    zona_pecuaria: zonaCodigo,
    zona_nome: zona.nome,
    indice_origem: indiceOrigem,
    indice_lotacao_minimo_cab_ha: rFixed(indiceMin, 2),
    indice_provisional: indiceProvisional,
    area_pastagem_declarada_ha: rFixed(areaPastP.value, 2),
    area_pastagem_calculada_ha: rFixed(areaCalcExact, 2),
    area_pastagem_aceita_itr_ha: rFixed(areaAceitaExact, 2),
    excedente_pastagem_nao_aceita_ha: rFixed(excedenteExact, 2),
    atende_lotacao_minima: atendeLotacaoMinima,
  };

  // 4. Impacto no Grau de Utilização (GU) e alíquota da matriz 6x5 do ITR
  let impactoGu = null;
  if (areaAprovP.value !== null) {
    const areaAprov = areaAprovP.value;
    const areaUtilAceitaExact = rAdd(areaAceitaExact, areaOutrasP.value);
    const guDeclExact = rDiv(rMul(areaUtilDeclExact, R_CEM), areaAprov);
    const guAceitoExact = rDiv(rMul(areaUtilAceitaExact, R_CEM), areaAprov);
    const faixaDecl = classificarFaixaGu(areaUtilDeclExact, areaAprov);
    const faixaAceita = classificarFaixaGu(areaUtilAceitaExact, areaAprov);
    const quedaFaixaGu = faixaDecl !== faixaAceita;

    let aliqDeclStr = null;
    let aliqAceitaStr = null;
    let houveAumento = false;
    let vtntEstStr = null;
    let itrDeclEstStr = null;
    let itrAceitoEstStr = null;
    let impactoItrStr = null;

    if (areaTotalP.value !== null) {
      const faixaArea = lookupItrFaixa(areaTotalP.value, itrParams.faixas_aliquota);
      aliqDeclStr = lookupItrAliquotaStr(faixaArea, areaUtilDeclExact, areaAprov);
      aliqAceitaStr = lookupItrAliquotaStr(faixaArea, areaUtilAceitaExact, areaAprov);
      const aliqDeclRat = rat(aliqDeclStr);
      const aliqAceitaRat = rat(aliqAceitaStr);
      houveAumento = rCmp(aliqAceitaRat, aliqDeclRat) > 0;

      if (vtnP.value !== null) {
        let areaTrib;
        if (areaTribP.value !== null) {
          areaTrib = areaTribP.value;
        } else {
          areaTrib = areaAprov;
          alertas.push(
            "Área tributável não informada ao estimar o ITR com VTN: adotada a " +
              "área aproveitável total como aproximação conservadora (sem incluir " +
              "eventuais benfeitorias tributáveis).",
          );
        }
        const vtntExact = rDiv(rMul(vtnP.value, areaTrib), areaTotalP.value);
        vtntEstStr = rFixed(vtntExact, 2);
        const vtntRounded = rat(vtntEstStr);
        const itrDeclRawStr = rFixed(rDiv(rMul(vtntRounded, aliqDeclRat), R_CEM), 2);
        const itrAceitoRawStr = rFixed(rDiv(rMul(vtntRounded, aliqAceitaRat), R_CEM), 2);
        const itrDeclRaw = rat(itrDeclRawStr);
        const itrAceitoRaw = rat(itrAceitoRawStr);
        const impMinStr = rFixed(rat(itrParams.imposto_minimo), 2);
        const impMin = rat(impMinStr);
        itrDeclEstStr =
          rCmp(itrDeclRaw, R_ZERO) > 0 && rCmp(itrDeclRaw, impMin) < 0 ? impMinStr : itrDeclRawStr;
        itrAceitoEstStr =
          rCmp(itrAceitoRaw, R_ZERO) > 0 && rCmp(itrAceitoRaw, impMin) < 0
            ? impMinStr
            : itrAceitoRawStr;
        impactoItrStr = rFixed(rSub(rat(itrAceitoEstStr), rat(itrDeclEstStr)), 2);
      }
    }

    if (quedaFaixaGu) {
      let msgGu =
        `Alerta ITR: a restrição de lotação reduz o GU de ` +
        `${fmtPtBrFixed(guDeclExact, 2)}% ` +
        `(faixa ${faixaDecl}) para ${fmtPtBrFixed(guAceitoExact, 2)}% ` +
        `(faixa ${faixaAceita})`;
      if (aliqDeclStr !== null && aliqAceitaStr !== null && houveAumento) {
        msgGu +=
          `, elevando a alíquota do ITR de ${fmtPtBrRaw(aliqDeclStr)}% para ` +
          `${fmtPtBrRaw(aliqAceitaStr)}%`;
        if (impactoItrStr !== null) {
          msgGu += ` (+R$ ${fmtPtBrRaw(impactoItrStr)})`;
        }
      }
      msgGu += ".";
      alertas.push(msgGu);
    }

    impactoGu = {
      area_aproveitavel_total_ha: rFixed(areaAprov, 2),
      area_outras_utilizadas_ha: rFixed(areaOutrasP.value, 2),
      area_utilizada_declarada_ha: rFixed(areaUtilDeclExact, 2),
      area_utilizada_aceita_itr_ha: rFixed(areaUtilAceitaExact, 2),
      gu_declarado_pct: rFixed(guDeclExact, 2),
      faixa_gu_declarada: faixaDecl,
      gu_aceito_itr_pct: rFixed(guAceitoExact, 2),
      faixa_gu_aceita_itr: faixaAceita,
      queda_faixa_gu: quedaFaixaGu,
      aliquota_itr_declarada_pct: aliqDeclStr,
      aliquota_itr_aceita_itr_pct: aliqAceitaStr,
      houve_aumento_aliquota_itr: houveAumento,
      vtn_total_brl: vtnP.value !== null ? rFixed(vtnP.value, 2) : null,
      vtnt_estimado_brl: vtntEstStr,
      itr_declarado_estimado_brl: itrDeclEstStr,
      itr_aceito_estimado_brl: itrAceitoEstStr,
      impacto_itr_brl: impactoItrStr,
    };
  }

  // 5. Boi Gordo (@ = 15 kg carcaça)
  let boiOut = null;
  if (boiInput !== null) {
    const fatorPosQuebra = rSub(R_ONE, rDiv(boiInput.quebra_transporte_pct, R_CEM));
    const pesoPosQuebraExact = rMul(boiInput.peso_vivo_medio_kg, fatorPosQuebra);
    const pesoCarcacaExact = rMul(
      pesoPosQuebraExact,
      rDiv(boiInput.rendimento_carcaca_pct, R_CEM),
    );
    const arrobasCabExact = rDiv(pesoCarcacaExact, rat(pp.arroba_kg));
    const arrobasLoteExact = rMul(arrobasCabExact, rat(boiInput.quantidade_cabecas_venda));
    const receitaLoteExact = rMul(arrobasLoteExact, boiInput.preco_arroba_brl);

    let custoStr = null;
    let margemLoteStr = null;
    let margemArrobaStr = null;
    if (boiInput.custo_total_lote_brl !== null) {
      custoStr = rFixed(boiInput.custo_total_lote_brl, 2);
      const margemLoteExact = rSub(receitaLoteExact, boiInput.custo_total_lote_brl);
      margemLoteStr = rFixed(margemLoteExact, 2);
      if (rCmp(arrobasLoteExact, R_ZERO) > 0) {
        margemArrobaStr = rFixed(rDiv(margemLoteExact, arrobasLoteExact), 2);
      }
    }

    boiOut = {
      quantidade_cabecas_venda: boiInput.quantidade_cabecas_venda,
      peso_vivo_medio_kg: rFixed(boiInput.peso_vivo_medio_kg, 2),
      quebra_transporte_pct: rFixed(boiInput.quebra_transporte_pct, 2),
      peso_vivo_pos_quebra_kg: rFixed(pesoPosQuebraExact, 2),
      rendimento_carcaca_pct: rFixed(boiInput.rendimento_carcaca_pct, 2),
      peso_carcaca_kg: rFixed(pesoCarcacaExact, 2),
      arrobas_liquidas_cab: rFixed(arrobasCabExact, 4),
      arrobas_liquidas_lote: rFixed(arrobasLoteExact, 2),
      preco_arroba_brl: rFixed(boiInput.preco_arroba_brl, 2),
      receita_bruta_lote_brl: rFixed(receitaLoteExact, 2),
      custo_total_lote_brl: custoStr,
      margem_lote_brl: margemLoteStr,
      margem_por_arroba_brl: margemArrobaStr,
      arrobas_por_ha: rFixed(rDiv(arrobasLoteExact, areaPastP.value), 2),
      receita_por_ha_brl: rFixed(rDiv(receitaLoteExact, areaPastP.value), 2),
    };
  }

  // 6. Pecuária Leiteira (base 30 dias/mês)
  let leiteOut = null;
  if (leiteInput !== null) {
    const diasRat = rat(pp.dias_mes_leite);
    const margemUnitExact = rSub(leiteInput.preco_recebido_litro_brl, leiteInput.custo_por_litro_brl);
    const prodMensalExact = rMul(leiteInput.producao_diaria_litros, diasRat);
    const receitaMensalExact = rMul(prodMensalExact, leiteInput.preco_recebido_litro_brl);
    const custoVarMensalExact = rMul(prodMensalExact, leiteInput.custo_por_litro_brl);
    const custoFixoExact =
      leiteInput.custo_fixo_mensal_brl !== null ? leiteInput.custo_fixo_mensal_brl : R_ZERO;
    const margemMensalExact = rSub(rSub(receitaMensalExact, custoVarMensalExact), custoFixoExact);

    let peLitrosDiaStr = null;
    if (leiteInput.custo_fixo_mensal_brl !== null && rCmp(leiteInput.custo_fixo_mensal_brl, R_ZERO) > 0) {
      if (rCmp(margemUnitExact, R_ZERO) > 0) {
        peLitrosDiaStr = rFixed(
          rDiv(leiteInput.custo_fixo_mensal_brl, rMul(margemUnitExact, diasRat)),
          2,
        );
      } else {
        alertas.push(
          "Ponto de equilíbrio do leite indeterminado: preço recebido por litro " +
            "não cobre o custo variável por litro (margem unitária <= R$ 0,00).",
        );
      }
    }

    alertas.push(
      `Cálculo mensal da pecuária leiteira padronizado em ${pp.dias_mes_leite} dias/mês.`,
    );

    leiteOut = {
      dias_mes_base: pp.dias_mes_leite,
      producao_diaria_litros: rFixed(leiteInput.producao_diaria_litros, 2),
      producao_mensal_litros: rFixed(prodMensalExact, 2),
      custo_por_litro_brl: rFixed(leiteInput.custo_por_litro_brl, 2),
      preco_recebido_litro_brl: rFixed(leiteInput.preco_recebido_litro_brl, 2),
      margem_unitaria_litro_brl: rFixed(margemUnitExact, 2),
      receita_mensal_brl: rFixed(receitaMensalExact, 2),
      custo_variavel_mensal_brl: rFixed(custoVarMensalExact, 2),
      custo_fixo_mensal_brl:
        leiteInput.custo_fixo_mensal_brl !== null
          ? rFixed(leiteInput.custo_fixo_mensal_brl, 2)
          : null,
      margem_mensal_brl: rFixed(margemMensalExact, 2),
      ponto_equilibrio_litros_dia: peLitrosDiaStr,
    };
  }

  return {
    versao_parametros: params.meta.version,
    provisional: Boolean(pp.provisional || indiceProvisional),
    municipio_nome: muni ? muni.name : null,
    municipio_uf: muni ? muni.uf : null,
    code_muni: muni ? Number(muni.code_muni) : null,
    modulos_fiscais: modulosFiscais,
    ua_referencia_kg: rFixed(rat(pp.ua_referencia_kg), 2),
    arroba_kg: rFixed(rat(pp.arroba_kg), 2),
    area_pastagem_ha: rFixed(areaPastP.value, 2),
    cabecas_totais: cabecasTotais,
    cabecas_grande_porte: cabecasGrande,
    cabecas_medio_porte: cabecasMedio,
    ua_total: rFixed(uaTotalExact, 2),
    ua_por_ha: rFixed(uaPorHaExact, 4),
    cabecas_ajustadas_itr: rFixed(cabAjustExact, 2),
    lotacao_itr_cab_ha: rFixed(lotacaoItrExact, 4),
    categorias: categoriasOut,
    lotacao_itr: lotacaoItr,
    impacto_gu_itr: impactoGu,
    boi_gordo: boiOut,
    leite: leiteOut,
    nota_ua_vs_itr: pp.nota_ua_vs_itr,
    nota_zonas_pecuaria: pp.nota_zonas_pecuaria,
    alertas,
    citacoes,
    aviso_legal: AVISO_LEGAL_PECUARIA,
  };
}
