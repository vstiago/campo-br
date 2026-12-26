/**
 * Motor determinístico exato (BigInt racional, zero float IEEE-754) para
 * Conferência de Romaneio & Desconto de Grãos (WBS 10.1).
 *
 * Paridade exata com `src/campo_br/rules/romaneio_graos.py`.
 */

import {
  R_CEM,
  R_ONE,
  R_ZERO,
  parseDecimalParts,
  rAbs,
  rAdd,
  rCmp,
  rDiv,
  rFixed,
  rMax,
  rMin,
  rMul,
  rSub,
  rToPlainString,
  rat,
  selectParamsVersion,
} from "./money.js";
import { assertNoRuralPii } from "./pii.js";

export const AVISO_LEGAL_ROMANEIO_GRAOS =
  "Resultado informativo e educacional com base na Lei nº 9.972/2000 e nas Instruções " +
  "Normativas de classificação vegetal do MAPA (IN nº 11/2007 alt. IN nº 37/2007, IN nº 60/2011, " +
  "IN nº 6/2009, IN nº 12/2008 e IN nº 38/2010). Este cálculo NÃO substitui laudo oficial de " +
  "classificação vegetal emitido por entidade credenciada no MAPA, pesagem em balança aferida " +
  "pelo INMETRO, contrato de armazenagem ou orientação de engenheiro agrônomo.";

const URL_LEI_9972 = "https://www.planalto.gov.br/ccivil_03/leis/l9972.htm";

const VALID_CULTURAS = new Set(["soja", "milho", "arroz", "feijao", "trigo"]);
const VALID_MODOS = new Set(["cascata", "linear"]);
const VALID_ORDENS = new Set(["umidade_impureza_avariados", "impureza_umidade_avariados"]);
const VALID_COMPETENCIAS = new Set(["2026-12", "2027-01"]);

const ALLOWED_KEYS = new Set([
  "cultura",
  "peso_bruto_kg",
  "tara_kg",
  "umidade_pct",
  "impureza_pct",
  "avariados_pct",
  "ardidos_pct",
  "esverdeados_pct",
  "quebrados_pct",
  "modo_desconto",
  "ordem_aplicacao",
  "umidade_base_pct",
  "impureza_base_pct",
  "avariados_base_pct",
  "quebra_tecnica_mensal_pct",
  "meses_armazenagem",
  "preco_saca_brl",
  "peso_liquido_romaneio_kg",
  "competencia",
]);

const MAX_PESO_KG = rat("1000000.00");
const MAX_PRECO_SACA_BRL = rat("100000.00");

function fmtPtBrRat(r) {
  return rToPlainString(r).replace(".", ",");
}

function fmtPtBrFixed(r, places) {
  return rFixed(r, places).replace(".", ",");
}

function fmtInputPtBr(rawStr, r) {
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
  return fmtPtBrRat(r);
}

function parseStrictDecimalInput(raw, fieldName, { required = false, defaultValue = "0.00" } = {}) {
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

function parseStrictInt(raw, fieldName, { defaultValue = 0, min = 0, max = 60 } = {}) {
  if (raw === undefined || raw === null) {
    return defaultValue;
  }
  if (typeof raw === "boolean" || typeof raw !== "number" || !Number.isInteger(raw)) {
    throw new Error(`Campo '${fieldName}' aceita exclusivamente número inteiro.`);
  }
  if (raw < min || raw > max) {
    throw new Error(`Campo '${fieldName}' deve estar entre ${min} e ${max}.`);
  }
  return raw;
}

function assertRange(val, fieldName, { gt = null, ge = null, lt = null, le = null } = {}) {
  if (gt !== null && rCmp(val, gt) <= 0) {
    throw new Error(`Campo '${fieldName}' deve ser maior que ${fmtPtBrRat(gt)}.`);
  }
  if (ge !== null && rCmp(val, ge) < 0) {
    throw new Error(`Campo '${fieldName}' deve ser maior ou igual a ${fmtPtBrRat(ge)}.`);
  }
  if (lt !== null && rCmp(val, lt) >= 0) {
    throw new Error(`Campo '${fieldName}' deve ser menor que ${fmtPtBrRat(lt)}.`);
  }
  if (le !== null && rCmp(val, le) > 0) {
    throw new Error(`Campo '${fieldName}' deve ser menor ou igual a ${fmtPtBrRat(le)}.`);
  }
}

function fmtDecimalDiffPtBr(rawA, rawB, diffRat) {
  const scaleA = rawA !== null ? parseDecimalParts(rawA).scale : 0;
  const scaleB = rawB !== null ? parseDecimalParts(rawB).scale : 0;
  const scale = Math.max(scaleA, scaleB);
  return fmtPtBrFixed(diffRat, scale);
}

/**
 * Potenciação inteira exata em racionais `{ n: BigInt, d: BigInt }`.
 */
function rPowInt(baseRat, exp) {
  let result = R_ONE;
  let b = rat(baseRat);
  let e = exp;
  while (e > 0) {
    if (e & 1) {
      result = rMul(result, b);
    }
    e >>= 1;
    if (e > 0) {
      b = rMul(b, b);
    }
  }
  return result;
}

function normZero(fixedStr) {
  return /^-0(?:\.0+)?$/.test(fixedStr) ? fixedStr.slice(1) : fixedStr;
}

function qFixed(r, places) {
  return normZero(rFixed(r, places));
}

function buildCitations(cultura, rp) {
  return [
    {
      norma: "Lei nº 9.972/2000",
      dispositivo: "Classificação obrigatória de produtos vegetais",
      url_oficial: URL_LEI_9972,
      resumo:
        "Estabelece a classificação oficial de produtos vegetais, subprodutos e resíduos " +
        "de valor econômico por entidade habilitada/credenciada junto ao MAPA.",
      provisional: false,
    },
    {
      norma: cultura.norma,
      dispositivo: cultura.referencia_tipo,
      url_oficial: cultura.url_oficial,
      resumo:
        `Limites referenciais para ${cultura.nome}: ` +
        `umidade ${fmtInputPtBr(cultura.umidade_base_pct, rat(cultura.umidade_base_pct))}%, ` +
        `impureza ${fmtInputPtBr(cultura.impureza_base_pct, rat(cultura.impureza_base_pct))}%, ` +
        `avariados ${fmtInputPtBr(cultura.avariados_base_pct, rat(cultura.avariados_base_pct))}%.`,
      provisional: Boolean(cultura.provisional),
    },
    {
      norma: "Fórmula física de quebra de umidade e quebra técnica",
      dispositivo: "Padrão técnico de secagem e armazenagem (CONAB/MAPA)",
      url_oficial: cultura.url_oficial,
      resumo: `${rp.nota_formula_umidade} ${rp.nota_quebra_tecnica}`,
      provisional: Boolean(rp.provisional),
    },
  ];
}

export function conferirRomaneioGraos(entrada, paramsPayload, versionOrDate = null) {
  if (!entrada || typeof entrada !== "object" || Array.isArray(entrada)) {
    throw new Error("Entrada de romaneio inválida.");
  }
  assertNoRuralPii(entrada, "Solicitação bloqueada pela política de privacidade");
  for (const key of Object.keys(entrada)) {
    if (!ALLOWED_KEYS.has(key)) {
      throw new Error(`Campo extra não permitido em romaneio-graos: '${key}'.`);
    }
  }

  if (typeof entrada.cultura !== "string" || !VALID_CULTURAS.has(entrada.cultura)) {
    throw new Error("Cultura inválida. Use: soja, milho, arroz, feijao ou trigo.");
  }
  const modoDesconto = entrada.modo_desconto ?? "cascata";
  if (typeof modoDesconto !== "string" || !VALID_MODOS.has(modoDesconto)) {
    throw new Error("modo_desconto inválido. Use: cascata ou linear.");
  }
  const ordemAplicacao = entrada.ordem_aplicacao ?? "umidade_impureza_avariados";
  if (typeof ordemAplicacao !== "string" || !VALID_ORDENS.has(ordemAplicacao)) {
    throw new Error(
      "ordem_aplicacao inválida. Use: umidade_impureza_avariados ou impureza_umidade_avariados.",
    );
  }
  const competencia = entrada.competencia ?? null;
  if (competencia !== null && (typeof competencia !== "string" || !VALID_COMPETENCIAS.has(competencia))) {
    throw new Error("competencia inválida. Use: 2026-12 ou 2027-01.");
  }

  const pesoBrutoP = parseStrictDecimalInput(entrada.peso_bruto_kg, "peso_bruto_kg", { required: true });
  const taraP = parseStrictDecimalInput(entrada.tara_kg, "tara_kg", { defaultValue: "0.00" });
  const umidadeP = parseStrictDecimalInput(entrada.umidade_pct, "umidade_pct", { required: true });
  const impurezaP = parseStrictDecimalInput(entrada.impureza_pct, "impureza_pct", { defaultValue: "0.00" });
  const avariadosP = parseStrictDecimalInput(entrada.avariados_pct, "avariados_pct", { defaultValue: "0.00" });
  const ardidosP = parseStrictDecimalInput(entrada.ardidos_pct, "ardidos_pct", { defaultValue: "0.00" });
  const esverdeadosP = parseStrictDecimalInput(entrada.esverdeados_pct, "esverdeados_pct", { defaultValue: "0.00" });
  const quebradosP = parseStrictDecimalInput(entrada.quebrados_pct, "quebrados_pct", { defaultValue: "0.00" });

  const umidadeBaseIn = parseStrictDecimalInput(entrada.umidade_base_pct, "umidade_base_pct", { defaultValue: null });
  const impurezaBaseIn = parseStrictDecimalInput(entrada.impureza_base_pct, "impureza_base_pct", { defaultValue: null });
  const avariadosBaseIn = parseStrictDecimalInput(entrada.avariados_base_pct, "avariados_base_pct", { defaultValue: null });
  const qtMensalIn = parseStrictDecimalInput(entrada.quebra_tecnica_mensal_pct, "quebra_tecnica_mensal_pct", { defaultValue: null });
  const precoSacaIn = parseStrictDecimalInput(entrada.preco_saca_brl, "preco_saca_brl", { defaultValue: null });
  const pesoRomaneioIn = parseStrictDecimalInput(entrada.peso_liquido_romaneio_kg, "peso_liquido_romaneio_kg", { defaultValue: null });
  const mesesArmazenagem = parseStrictInt(entrada.meses_armazenagem, "meses_armazenagem", {
    defaultValue: 0,
    min: 0,
    max: 60,
  });

  const pesoBruto = pesoBrutoP.value;
  const tara = taraP.value;
  const umidade = umidadeP.value;
  const impureza = impurezaP.value;
  const avariados = avariadosP.value;
  const ardidos = ardidosP.value;
  const esverdeados = esverdeadosP.value;
  const quebrados = quebradosP.value;

  assertRange(pesoBruto, "peso_bruto_kg", { gt: R_ZERO, le: MAX_PESO_KG });
  assertRange(tara, "tara_kg", { ge: R_ZERO, le: MAX_PESO_KG });
  if (rCmp(pesoBruto, tara) <= 0) {
    throw new Error("peso_bruto_kg deve ser estritamente maior que tara_kg.");
  }
  assertRange(umidade, "umidade_pct", { ge: R_ZERO, lt: R_CEM });
  assertRange(impureza, "impureza_pct", { ge: R_ZERO, le: R_CEM });
  assertRange(avariados, "avariados_pct", { ge: R_ZERO, le: R_CEM });
  assertRange(ardidos, "ardidos_pct", { ge: R_ZERO, le: R_CEM });
  assertRange(esverdeados, "esverdeados_pct", { ge: R_ZERO, le: R_CEM });
  assertRange(quebrados, "quebrados_pct", { ge: R_ZERO, le: R_CEM });
  if (umidadeBaseIn.value !== null) {
    assertRange(umidadeBaseIn.value, "umidade_base_pct", { ge: R_ZERO, lt: R_CEM });
  }
  if (impurezaBaseIn.value !== null) {
    assertRange(impurezaBaseIn.value, "impureza_base_pct", { ge: R_ZERO, le: R_CEM });
  }
  if (avariadosBaseIn.value !== null) {
    assertRange(avariadosBaseIn.value, "avariados_base_pct", { ge: R_ZERO, le: R_CEM });
  }
  if (qtMensalIn.value !== null) {
    assertRange(qtMensalIn.value, "quebra_tecnica_mensal_pct", { ge: R_ZERO, lt: R_CEM });
  }
  if (precoSacaIn.value !== null) {
    assertRange(precoSacaIn.value, "preco_saca_brl", { ge: R_ZERO, le: MAX_PRECO_SACA_BRL });
  }
  if (pesoRomaneioIn.value !== null) {
    assertRange(pesoRomaneioIn.value, "peso_liquido_romaneio_kg", { gt: R_ZERO, le: MAX_PESO_KG });
  }

  const ref = versionOrDate ?? competencia ?? null;
  const params = selectParamsVersion(paramsPayload, ref);
  const rp = params.romaneio_graos;
  const cultura = rp.culturas.find((c) => c.codigo === entrada.cultura);
  if (!cultura) {
    throw new Error(`Cultura não configurada nos parâmetros de romaneio: '${entrada.cultura}'.`);
  }

  const sacaKg = rat(rp.saca_kg);
  const pesoCargaExact = rSub(pesoBruto, tara);

  const umidadeBase = umidadeBaseIn.value !== null ? umidadeBaseIn.value : rat(cultura.umidade_base_pct);
  const umidadeBaseRaw = umidadeBaseIn.rawStr !== null ? umidadeBaseIn.rawStr : cultura.umidade_base_pct;
  const impurezaBase = impurezaBaseIn.value !== null ? impurezaBaseIn.value : rat(cultura.impureza_base_pct);
  const impurezaBaseRaw = impurezaBaseIn.rawStr !== null ? impurezaBaseIn.rawStr : cultura.impureza_base_pct;
  const avariadosBase = avariadosBaseIn.value !== null ? avariadosBaseIn.value : rat(cultura.avariados_base_pct);
  const avariadosBaseRaw = avariadosBaseIn.rawStr !== null ? avariadosBaseIn.rawStr : cultura.avariados_base_pct;
  const qtMensalPct = qtMensalIn.value !== null ? qtMensalIn.value : rat(rp.quebra_tecnica_padrao_mensal_pct);
  const qtMensalRaw = qtMensalIn.rawStr !== null ? qtMensalIn.rawStr : rp.quebra_tecnica_padrao_mensal_pct;

  const taxaUmidade =
    rCmp(umidade, umidadeBase) > 0
      ? rDiv(rSub(umidade, umidadeBase), rSub(R_CEM, umidadeBase))
      : R_ZERO;
  const excessoImpurezaPct = rMax(R_ZERO, rSub(impureza, impurezaBase));
  const excessoAvariadosPct = rMax(R_ZERO, rSub(avariados, avariadosBase));
  const taxaImpureza = rDiv(excessoImpurezaPct, R_CEM);
  const taxaAvariados = rDiv(excessoAvariadosPct, R_CEM);

  const obsUmidade =
    rCmp(taxaUmidade, R_ZERO) > 0
      ? `QU = (${fmtInputPtBr(umidadeP.rawStr, umidade)} - ${fmtInputPtBr(umidadeBaseRaw, umidadeBase)}) / (100 - ${fmtInputPtBr(umidadeBaseRaw, umidadeBase)})`
      : "Umidade dentro da base contratual/MAPA (sem desconto).";
  const obsImpureza =
    rCmp(taxaImpureza, R_ZERO) > 0
      ? `Excesso de ${fmtDecimalDiffPtBr(impurezaP.rawStr, impurezaBaseRaw, excessoImpurezaPct)} p.p. acima de ${fmtInputPtBr(impurezaBaseRaw, impurezaBase)}%.`
      : "Impureza dentro da tolerância base (sem desconto).";
  const obsAvariados =
    rCmp(taxaAvariados, R_ZERO) > 0
      ? `Excesso de ${fmtDecimalDiffPtBr(avariadosP.rawStr, avariadosBaseRaw, excessoAvariadosPct)} p.p. acima de ${fmtInputPtBr(avariadosBaseRaw, avariadosBase)}%.`
      : "Avariados dentro da tolerância base (sem desconto).";

  const ordemEtapas =
    ordemAplicacao === "umidade_impureza_avariados"
      ? [
          ["umidade", taxaUmidade, obsUmidade],
          ["impureza", taxaImpureza, obsImpureza],
          ["avariados", taxaAvariados, obsAvariados],
        ]
      : [
          ["impureza", taxaImpureza, obsImpureza],
          ["umidade", taxaUmidade, obsUmidade],
          ["avariados", taxaAvariados, obsAvariados],
        ];

  let pesoCascataCorrente = pesoCargaExact;
  const etapasCascata = [];
  for (const [nomeEtapa, taxa, obs] of ordemEtapas) {
    const pesoAntes = pesoCascataCorrente;
    const descontoEtapa = rMul(pesoAntes, taxa);
    const pesoDepois = rSub(pesoAntes, descontoEtapa);
    etapasCascata.push({
      etapa: nomeEtapa,
      peso_antes_kg: qFixed(pesoAntes, 2),
      taxa_pct: qFixed(rMul(taxa, R_CEM), 2),
      taxa_pct_precisa: qFixed(rMul(taxa, R_CEM), 4),
      desconto_kg: qFixed(descontoEtapa, 2),
      peso_depois_kg: qFixed(pesoDepois, 2),
      observacao: obs,
    });
    pesoCascataCorrente = pesoDepois;
  }
  const pesoPosCascata = pesoCascataCorrente;

  const somaTaxasLinear = rMin(R_ONE, rAdd(rAdd(taxaUmidade, taxaImpureza), taxaAvariados));
  const pesoPosLinear = rMul(pesoCargaExact, rSub(R_ONE, somaTaxasLinear));

  const fatorQt =
    mesesArmazenagem > 0 && rCmp(qtMensalPct, R_ZERO) > 0
      ? rPowInt(rSub(R_ONE, rDiv(qtMensalPct, R_CEM)), mesesArmazenagem)
      : R_ONE;
  const taxaQtAcumulada = rSub(R_ONE, fatorQt);

  const pesoLiquidoCascata = rMul(pesoPosCascata, fatorQt);
  const pesoLiquidoLinear = rMul(pesoPosLinear, fatorQt);

  let pesoPosClassificacao;
  let pesoLiquidoExact;
  const etapas = [];

  if (modoDesconto === "cascata") {
    pesoPosClassificacao = pesoPosCascata;
    pesoLiquidoExact = pesoLiquidoCascata;
    etapas.push(...etapasCascata);
  } else {
    pesoPosClassificacao = pesoPosLinear;
    pesoLiquidoExact = pesoLiquidoLinear;
    let pesoLinCorrente = pesoCargaExact;
    for (const [nomeEtapa, taxa, obs] of ordemEtapas) {
      const descontoEtapa = rMin(pesoLinCorrente, rMul(pesoCargaExact, taxa));
      const pesoDepois = rSub(pesoLinCorrente, descontoEtapa);
      etapas.push({
        etapa: `${nomeEtapa} (linear)`,
        peso_antes_kg: qFixed(pesoLinCorrente, 2),
        taxa_pct: qFixed(rMul(taxa, R_CEM), 2),
        taxa_pct_precisa: qFixed(rMul(taxa, R_CEM), 4),
        desconto_kg: qFixed(descontoEtapa, 2),
        peso_depois_kg: qFixed(pesoDepois, 2),
        observacao: `[Comparativo linear sobre peso inicial] ${obs}`,
      });
      pesoLinCorrente = pesoDepois;
    }
  }

  if (mesesArmazenagem > 0) {
    const descontoQt = rSub(pesoPosClassificacao, pesoLiquidoExact);
    etapas.push({
      etapa: "quebra_tecnica",
      peso_antes_kg: qFixed(pesoPosClassificacao, 2),
      taxa_pct: qFixed(rMul(taxaQtAcumulada, R_CEM), 2),
      taxa_pct_precisa: qFixed(rMul(taxaQtAcumulada, R_CEM), 4),
      desconto_kg: qFixed(descontoQt, 2),
      peso_depois_kg: qFixed(pesoLiquidoExact, 2),
      observacao: `Taxa composta de ${fmtInputPtBr(qtMensalRaw, qtMensalPct)}%/mês por ${mesesArmazenagem} mês(es): 1 - (1 - q)^m.`,
    });
  }

  const pesoCargaOutStr = qFixed(pesoCargaExact, 2);
  const pesoLiquidoOutStr = qFixed(pesoLiquidoExact, 2);
  const descontoTotalOutStr = qFixed(rSub(rat(pesoCargaOutStr), rat(pesoLiquidoOutStr)), 2);
  const descontoTotalPctStr =
    rCmp(pesoCargaExact, R_ZERO) > 0
      ? qFixed(rDiv(rMul(rSub(pesoCargaExact, pesoLiquidoExact), R_CEM), pesoCargaExact), 2)
      : "0.00";

  const sacasCargaStr = qFixed(rDiv(pesoCargaExact, sacaKg), 4);
  const sacasLiquidasStr = qFixed(rDiv(pesoLiquidoExact, sacaKg), 4);
  const sacasDescontadasStr = qFixed(rDiv(rSub(pesoCargaExact, pesoLiquidoExact), sacaKg), 4);

  let precoSacaStr = null;
  let valorBrutoStr = null;
  let valorLiquidoStr = null;
  let valorDescontadoStr = null;
  let precoSacaQuant = null;
  if (precoSacaIn.value !== null) {
    precoSacaStr = qFixed(precoSacaIn.value, 2);
    precoSacaQuant = rat(precoSacaStr);
    valorBrutoStr = qFixed(rMul(rDiv(pesoCargaExact, sacaKg), precoSacaQuant), 2);
    valorLiquidoStr = qFixed(rMul(rDiv(pesoLiquidoExact, sacaKg), precoSacaQuant), 2);
    valorDescontadoStr = qFixed(rSub(rat(valorBrutoStr), rat(valorLiquidoStr)), 2);
  }

  const diffClExact = rSub(pesoLiquidoCascata, pesoLiquidoLinear);
  const diffClKgStr = qFixed(diffClExact, 2);
  const diffClSacasStr = qFixed(rDiv(diffClExact, sacaKg), 4);
  const diffClBrlStr =
    precoSacaQuant !== null ? qFixed(rMul(rDiv(diffClExact, sacaKg), precoSacaQuant), 2) : null;

  const tolerancia = rat(rp.tolerancia_conferencia_kg);
  const alertas = [];
  let conferencia;
  if (pesoRomaneioIn.value === null) {
    conferencia = {
      peso_liquido_romaneio_kg: null,
      peso_liquido_calculado_kg: pesoLiquidoOutStr,
      tolerancia_kg: qFixed(tolerancia, 2),
      divergencia_kg: null,
      divergencia_sacas: null,
      divergencia_brl: null,
      status_conferencia: "nao_informado",
      resumo:
        "Informe o peso líquido do romaneio recebido para comparar automaticamente eventual diferença em kg, sacas de 60 kg e R$.",
    };
  } else {
    const divExact = rSub(pesoRomaneioIn.value, pesoLiquidoExact);
    const divKgStr = qFixed(divExact, 2);
    const divSacasStr = qFixed(rDiv(divExact, sacaKg), 4);
    const divBrlStr =
      precoSacaQuant !== null ? qFixed(rMul(rDiv(divExact, sacaKg), precoSacaQuant), 2) : null;
    let status;
    let resumoConf;
    if (rCmp(rAbs(divExact), tolerancia) <= 0) {
      status = "compativel";
      resumoConf = `Peso líquido do romaneio compatível com o cálculo (diferença de ${fmtPtBrFixed(rat(divKgStr), 2)} kg, dentro da tolerância de ${fmtPtBrFixed(tolerancia, 2)} kg).`;
    } else if (rCmp(divExact, R_ZERO) < 0) {
      status = "desconto_maior_no_romaneio";
      resumoConf = `Atenção: o romaneio descontou ${fmtPtBrFixed(rAbs(rat(divKgStr)), 2)} kg (${fmtPtBrFixed(rAbs(rat(divSacasStr)), 4)} sc) A MAIS que o cálculo físico.`;
      alertas.push(
        `${resumoConf} Verifique se o armazém usou tabela comercial própria, soma linear em vez de cascata, taxa de secagem em produto ou quebra técnica extra.`,
      );
    } else {
      status = "desconto_menor_no_romaneio";
      resumoConf = `O romaneio apresentou ${fmtPtBrFixed(rat(divKgStr), 2)} kg (${fmtPtBrFixed(rat(divSacasStr), 4)} sc) A MAIS de peso líquido que o cálculo estimado.`;
    }

    if (rCmp(pesoRomaneioIn.value, pesoCargaExact) > 0) {
      alertas.push(
        "Inconsistência de pesagem: o peso líquido informado no romaneio supera o peso da carga (peso bruto - tara).",
      );
    }

    conferencia = {
      peso_liquido_romaneio_kg: qFixed(pesoRomaneioIn.value, 2),
      peso_liquido_calculado_kg: pesoLiquidoOutStr,
      tolerancia_kg: qFixed(tolerancia, 2),
      divergencia_kg: divKgStr,
      divergencia_sacas: divSacasStr,
      divergencia_brl: divBrlStr,
      status_conferencia: status,
      resumo: resumoConf,
    };
  }

  // Enquadramento MAPA
  const itensAcima = [];
  const uMapa = rat(cultura.umidade_base_pct);
  const iMapa = rat(cultura.impureza_base_pct);
  const aMapa = rat(cultura.avariados_base_pct);
  if (rCmp(umidade, uMapa) > 0) {
    itensAcima.push(
      `Umidade ${fmtInputPtBr(umidadeP.rawStr, umidade)}% acima do padrão base (${fmtInputPtBr(cultura.umidade_base_pct, uMapa)}%).`,
    );
  }
  if (rCmp(impureza, iMapa) > 0) {
    itensAcima.push(
      `Impureza ${fmtInputPtBr(impurezaP.rawStr, impureza)}% acima do limite base (${fmtInputPtBr(cultura.impureza_base_pct, iMapa)}%).`,
    );
  }
  if (rCmp(avariados, aMapa) > 0) {
    itensAcima.push(
      `Avariados ${fmtInputPtBr(avariadosP.rawStr, avariados)}% acima do limite base (${fmtInputPtBr(cultura.avariados_base_pct, aMapa)}%).`,
    );
  }
  if (cultura.ardidos_max_pct !== null && cultura.ardidos_max_pct !== undefined) {
    const ardMax = rat(cultura.ardidos_max_pct);
    if (rCmp(ardidos, ardMax) > 0) {
      const msg = `Grãos ardidos/queimados (${fmtInputPtBr(ardidosP.rawStr, ardidos)}%) acima do sublimite referencial (${fmtInputPtBr(cultura.ardidos_max_pct, ardMax)}%) da ${cultura.norma}. Verificado apenas como alerta de enquadramento (sem dupla contagem com avariados).`;
      itensAcima.push(msg);
      alertas.push(msg);
    }
  }
  if (cultura.esverdeados_max_pct !== null && cultura.esverdeados_max_pct !== undefined) {
    const esvMax = rat(cultura.esverdeados_max_pct);
    if (rCmp(esverdeados, esvMax) > 0) {
      const msg = `Grãos esverdeados (${fmtInputPtBr(esverdeadosP.rawStr, esverdeados)}%) acima do sublimite referencial (${fmtInputPtBr(cultura.esverdeados_max_pct, esvMax)}%) da ${cultura.norma}. Pode implicar desclassificação ou deságio comercial.`;
      itensAcima.push(msg);
      alertas.push(msg);
    }
  }
  if (cultura.quebrados_max_pct !== null && cultura.quebrados_max_pct !== undefined) {
    const qMax = rat(cultura.quebrados_max_pct);
    if (rCmp(quebrados, qMax) > 0) {
      const msg = `Grãos quebrados/partidos (${fmtInputPtBr(quebradosP.rawStr, quebrados)}%) acima do sublimite referencial (${fmtInputPtBr(cultura.quebrados_max_pct, qMax)}%) da ${cultura.norma}.`;
      itensAcima.push(msg);
      alertas.push(msg);
    }
  }
  if (itensAcima.length > 0) {
    alertas.push(
      "Lote com índice(s) acima do padrão base de referência: confira a amostragem representativa (calador/homogeneizador) e exija laudo assinado por classificador habilitado (Lei nº 9.972/2000).",
    );
  }
  if (modoDesconto === "linear" && (rCmp(taxaUmidade, R_ZERO) > 0 || rCmp(taxaImpureza, R_ZERO) > 0)) {
    alertas.push(
      "Modo 'linear' selecionado apenas para comparação educativa: a soma simples tende a descontar mais peso do que a aplicação física sequencial (cascata).",
    );
  }
  if (rCmp(umidade, umidadeBase) > 0) {
    alertas.push(
      "Alguns armazéns utilizam tabelas comerciais próprias de umidade que diferem da fórmula física (Ui - Uf) / (100 - Uf). Confira sempre o contrato de recebimento.",
    );
  }
  if (cultura.provisional) {
    alertas.push(
      `Parâmetros de referência para ${cultura.nome} marcados como provisórios/simplificados — confirme os anexos específicos da ${cultura.norma} e o contrato da cooperativa.`,
    );
  }

  return {
    versao_parametros: params.meta.version,
    provisional: Boolean(rp.provisional || cultura.provisional),
    cultura: entrada.cultura,
    modo_desconto: modoDesconto,
    ordem_aplicacao: ordemAplicacao,
    saca_kg: qFixed(sacaKg, 2),
    peso_bruto_kg: qFixed(pesoBruto, 2),
    tara_kg: qFixed(tara, 2),
    peso_carga_kg: pesoCargaOutStr,
    umidade_apurada_pct: qFixed(umidade, 2),
    umidade_base_pct: qFixed(umidadeBase, 2),
    impureza_apurada_pct: qFixed(impureza, 2),
    impureza_base_pct: qFixed(impurezaBase, 2),
    avariados_apurada_pct: qFixed(avariados, 2),
    avariados_base_pct: qFixed(avariadosBase, 2),
    quebra_umidade_pct: qFixed(rMul(taxaUmidade, R_CEM), 2),
    quebra_umidade_pct_precisa: qFixed(rMul(taxaUmidade, R_CEM), 4),
    excesso_impureza_pct: qFixed(excessoImpurezaPct, 2),
    excesso_avariados_pct: qFixed(excessoAvariadosPct, 2),
    quebra_tecnica_mensal_pct: qFixed(qtMensalPct, 2),
    meses_armazenagem: mesesArmazenagem,
    quebra_tecnica_acumulada_pct: qFixed(rMul(taxaQtAcumulada, R_CEM), 4),
    peso_pos_classificacao_kg: qFixed(pesoPosClassificacao, 2),
    peso_liquido_kg: pesoLiquidoOutStr,
    desconto_total_kg: descontoTotalOutStr,
    desconto_total_pct: descontoTotalPctStr,
    sacas_carga: sacasCargaStr,
    sacas_liquidas: sacasLiquidasStr,
    sacas_descontadas: sacasDescontadasStr,
    preco_saca_brl: precoSacaStr,
    valor_bruto_carga_brl: valorBrutoStr,
    valor_descontado_brl: valorDescontadoStr,
    valor_liquido_brl: valorLiquidoStr,
    etapas,
    comparativo_cascata_linear: {
      peso_liquido_cascata_kg: qFixed(pesoLiquidoCascata, 2),
      peso_liquido_linear_kg: qFixed(pesoLiquidoLinear, 2),
      diferenca_cascata_vs_linear_kg: diffClKgStr,
      diferenca_cascata_vs_linear_sacas: diffClSacasStr,
      diferenca_cascata_vs_linear_brl: diffClBrlStr,
    },
    conferencia,
    enquadramento_mapa: {
      cultura: cultura.codigo,
      cultura_nome: cultura.nome,
      norma: cultura.norma,
      referencia_tipo: cultura.referencia_tipo,
      provisional: Boolean(cultura.provisional),
      dentro_padrao_base: itensAcima.length === 0,
      itens_acima_limite: itensAcima,
      observacao: cultura.observacao,
    },
    nota_formula_umidade: rp.nota_formula_umidade,
    nota_quebra_tecnica: rp.nota_quebra_tecnica,
    alertas,
    citacoes: buildCitations(cultura, rp),
    aviso_legal: AVISO_LEGAL_ROMANEIO_GRAOS,
  };
}
