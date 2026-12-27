/**
 * Motor determinístico de Compras Públicas da Agricultura Familiar (PNAE & PAA).
 * Espelho exato de `src/campo_br/rules/pnae_paa.py` com aritmética BigInt pura.
 */

import {
  AVISO_LEGAL_CAMPO,
  R_CEM,
  R_ZERO,
  rAdd,
  rDiv,
  rFixed,
  rMul,
  rSub,
  rat,
  selectParamsVersion,
} from "./money.js";

export const CROSS_LINK_DIREITOS_BR_PAA = "https://vstiago.github.io/direitos-br/paa/";

const URL_LEI_11947 = "https://www.planalto.gov.br/ccivil_03/_ato2007-2010/2009/lei/l11947.htm";
const URL_LEI_15226 = "https://www.planalto.gov.br/ccivil_03/_ato2023-2026/2025/lei/l15226.htm";
const URL_LEI_14628 = "https://www.planalto.gov.br/ccivil_03/_ato2023-2026/2023/lei/l14628.htm";
const URL_FNDE = "https://www.gov.br/fnde/pt-br/acesso-a-informacao/acoes-e-programas/programas/pnae";

const VALID_PERFIS = ["individual", "grupo_informal", "grupo_formal"];
const VALID_VERSIONS = ["2026-12", "2027-01"];
const VALID_UFS = new Set([
  "AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT",
  "PA", "PB", "PE", "PI", "PR", "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO",
]);

function fmtPctBr2(value) {
  const fixed = typeof value === "string" ? value.trim() : rFixed(value, 2);
  return fixed.replace(".", ",");
}

function assertStrictInt(raw, fieldName, min, max, defaultValue = undefined) {
  if (raw === undefined) {
    if (defaultValue !== undefined) return defaultValue;
    throw new Error(`Campo '${fieldName}' é obrigatório.`);
  }
  if (typeof raw === "boolean" || raw === null) {
    throw new Error(`Campo '${fieldName}' deve ser um número inteiro.`);
  }
  let val;
  if (typeof raw === "number") {
    if (!Number.isInteger(raw) || !Number.isSafeInteger(raw)) {
      throw new Error(`Campo '${fieldName}' deve ser um número inteiro válido.`);
    }
    val = raw;
  } else if (typeof raw === "string") {
    const trimmed = raw.trim();
    if (!trimmed || !/^-?\d+$/.test(trimmed)) {
      throw new Error(`Campo '${fieldName}' deve conter apenas dígitos inteiros.`);
    }
    val = Number(trimmed);
    if (!Number.isSafeInteger(val)) {
      throw new Error(`Campo '${fieldName}' fora da faixa inteira segura.`);
    }
  } else {
    throw new Error(`Tipo inválido para '${fieldName}'.`);
  }
  if (val < min || val > max) {
    throw new Error(`Campo '${fieldName}' deve estar entre ${min} e ${max}.`);
  }
  return val;
}

function assertStrictBool(raw, fieldName, defaultValue = false) {
  if (raw === undefined) return defaultValue;
  if (typeof raw !== "boolean") {
    throw new Error(`Campo '${fieldName}' deve ser verdadeiro ou falso.`);
  }
  return raw;
}

function assertStrictNonNegDecimal(raw, fieldName, defaultValue = "0.00") {
  if (raw === undefined) return rat(defaultValue);
  if (typeof raw === "boolean" || raw === null) {
    throw new Error(`Campo '${fieldName}' deve ser um valor numérico válido.`);
  }
  if (typeof raw === "number" && !Number.isInteger(raw)) {
    throw new Error(`Campo '${fieldName}' não aceita float; use string decimal exata.`);
  }
  if (typeof raw === "string" && !raw.trim()) {
    throw new Error(`Campo '${fieldName}' não pode ficar vazio.`);
  }
  const value = rat(raw);
  if (value.n < 0n) {
    throw new Error(`Campo '${fieldName}' não pode ser negativo.`);
  }
  return value;
}

function assertOptionalCodigoIbge(raw) {
  if (raw === undefined || raw === null || raw === "") return null;
  if (typeof raw === "boolean") {
    throw new Error("Código IBGE inválido: booleano não permitido.");
  }
  if (typeof raw === "number") {
    if (!Number.isInteger(raw) || raw < 1000000 || raw > 9999999) {
      throw new Error("Código IBGE inválido. Informe exatamente 7 dígitos numéricos.");
    }
    return String(raw);
  }
  if (typeof raw === "string") {
    const trimmed = raw.trim();
    if (!/^\d{7}$/.test(trimmed)) {
      throw new Error("Código IBGE inválido. Informe exatamente 7 dígitos numéricos.");
    }
    return trimmed;
  }
  throw new Error("Código IBGE inválido.");
}

function buildChecklistDocumental(acrescimoOrgPct) {
  const acrescimoTxt = fmtPctBr2(acrescimoOrgPct);
  return [
    "Cadastro Nacional da Agricultura Familiar (CAF) ativa ou DAP válida (emitida via EMATER/ATER ou entidade habilitada — nunca informe o número neste aplicativo).",
    "Projeto de Venda de Gêneros Alimentícios da Agricultura Familiar para Alimentação Escolar assinado conforme o modelo oficial da chamada pública.",
    "Dispensa de registro sanitário para frutas, hortaliças, raízes e tubérculos in natura (Lei nº 15.226/2025), mantendo boas práticas de higiene e rastreabilidade.",
    "Para produtos processados ou de origem animal/bebidas, apresentar o registro sanitário aplicável (SIM, SIE, SIF ou SISBI) exigido no edital.",
    `Para produção orgânica ou agroecológica (acréscimo de até +${acrescimoTxt}%), manter certificação oficial ou controle social em Organização de Controle Social (OCS).`,
    "Declaração de que os gêneros alimentícios são produzidos pelo próprio agricultor ou pelo grupo/organização fornecedora.",
  ];
}

function buildCitacoes(p) {
  return [
    {
      norma: "Lei nº 11.947/2009 (alterada pela Lei nº 15.226/2025)",
      dispositivo: "Art. 14",
      url_oficial: URL_LEI_15226,
      resumo: `Eleva a cota mínima obrigatória do PNAE de ${fmtPctBr2(p.pnae_cota_historica_pct)}% para ${fmtPctBr2(p.pnae_cota_minima_pct)}% a partir de 01/01/2026 e simplifica requisitos sanitários para vegetais in natura.`,
      provisional: Boolean(p.provisional),
    },
    {
      norma: "Resoluções CD/FNDE nº 4/2026 e nº 17/2026",
      dispositivo: "Regulamento operacional PNAE",
      url_oficial: URL_FNDE,
      resumo:
        "Define regras de chamada pública, tetos individuais por CAF/entidade executora e critérios de preço referencial para alimentos orgânicos e agroecológicos.",
      provisional: Boolean(p.provisional),
    },
    {
      norma: "Lei nº 11.947/2009",
      dispositivo: "Texto base do PNAE",
      url_oficial: URL_LEI_11947,
      resumo: "Institui o atendimento da alimentação escolar com apoio à agricultura familiar.",
      provisional: false,
    },
    {
      norma: "Lei nº 14.628/2023",
      dispositivo: "Programa de Aquisição de Alimentos (PAA)",
      url_oficial: URL_LEI_14628,
      resumo:
        "Disciplina a modalidade Compra com Doação Simultânea (CDS) e demais mecanismos de compra pública da agricultura familiar.",
      provisional: Boolean(p.provisional),
    },
  ];
}

/**
 * Simula cota mínima PNAE (45% Lei nº 15.226/2025), teto de venda, preço orgânico e PAA CDS.
 */
export function simularPnaePaa(input, paramsPayload, versionOrDate = null, pncpContext = null) {
  const perfil = input?.perfil_fornecedor ?? "individual";
  if (!VALID_PERFIS.includes(perfil)) {
    throw new Error("Perfil de fornecedor PNAE inválido.");
  }
  const numAgricultoresRaw = assertStrictInt(
    input?.numero_agricultores_caf,
    "número de agricultores CAF",
    1,
    10000,
    1,
  );
  const numEntidades = assertStrictInt(
    input?.num_entidades_executoras,
    "número de entidades executoras",
    1,
    100,
    1,
  );
  const recursoFederal = assertStrictNonNegDecimal(
    input?.recurso_federal_entidade_anual,
    "recurso federal anual",
  );
  const precoConvencional = assertStrictNonNegDecimal(
    input?.preco_convencional_kg,
    "preço convencional por kg",
  );
  const organico = assertStrictBool(
    input?.producao_organica_agroecologica,
    "produção orgânica/agroecológica",
    false,
  );
  const uf = String(input?.uf ?? "MG").trim().toUpperCase();
  if (!VALID_UFS.has(uf)) {
    throw new Error(`UF inválida: '${uf}'.`);
  }
  const codigoIbge = assertOptionalCodigoIbge(input?.codigo_ibge);

  const versaoReq = versionOrDate ?? input?.versao_normativa ?? "2027-01";
  if (
    versionOrDate === null &&
    input?.versao_normativa !== undefined &&
    !VALID_VERSIONS.includes(input.versao_normativa)
  ) {
    throw new Error(`Versão normativa inválida: '${input.versao_normativa}'.`);
  }

  const ver = selectParamsVersion(paramsPayload, versaoReq);
  const p = ver.pnae_paa;

  const alertas = [];
  let nAgricultores = numAgricultoresRaw;
  if (perfil === "individual") {
    nAgricultores = 1;
    if (numAgricultoresRaw > 1) {
      alertas.push(
        "Para perfil 'individual', foi considerado apenas 1 agricultor com CAF ativa no cálculo do teto PNAE.",
      );
    }
  }

  const cotaMinPct = rat(p.pnae_cota_minima_pct);
  const cotaHistPct = rat(p.pnae_cota_historica_pct);
  const evolucaoPp = rSub(cotaMinPct, cotaHistPct);

  const cotaMinBrlStr = rFixed(rDiv(rMul(recursoFederal, cotaMinPct), R_CEM), 2);
  const cotaHistBrlStr = rFixed(rDiv(rMul(recursoFederal, cotaHistPct), R_CEM), 2);
  const difEvolBrlStr = rFixed(rSub(rat(cotaMinBrlStr), rat(cotaHistBrlStr)), 2);

  const tetoInd = rat(rFixed(rat(p.pnae_teto_individual_anual), 2));
  const tetoIndStr = rFixed(tetoInd, 2);
  const tetoVendaTotalStr = rFixed(
    rMul(rMul(tetoInd, rat(nAgricultores)), rat(numEntidades)),
    2,
  );

  const acrescimoPct = rat(p.pnae_acrescimo_organicos_max_pct);
  const precoConvStr = rFixed(precoConvencional, 2);
  const precoConvQuant = rat(precoConvStr);
  const precoMaxStr = organico
    ? rFixed(rDiv(rMul(precoConvQuant, rAdd(R_CEM, acrescimoPct)), R_CEM), 2)
    : precoConvStr;

  const paaTetoStr = rFixed(rat(p.paa_teto_cds_individual_anual), 2);

  alertas.push(
    `Evolução legal PNAE: a Lei nº 15.226/2025 elevou a cota mínima obrigatória de ${fmtPctBr2(cotaHistPct)}% para ${fmtPctBr2(cotaMinPct)}% (+${fmtPctBr2(evolucaoPp)} p.p.) a partir de 01/01/2026.`,
  );
  if (perfil === "grupo_formal") {
    alertas.push(
      "Grupo formal (cooperativa/associação): verifique eventual limite organizacional específico por DAP/CAF jurídica e entidade executora previsto nas Resoluções CD/FNDE nº 4/2026 e nº 17/2026.",
    );
  }
  if (organico) {
    alertas.push(
      `Acréscimo de até +${fmtPctBr2(acrescimoPct)}% para orgânicos e agroecológicos exige comprovação formal (certificação ou OCS) no edital.`,
    );
  }

  const pncpStatus = pncpContext?.status ?? "aguardando_coleta";
  const pncpGeradoEm = pncpContext?.gerado_em ?? "";
  const editais = Array.isArray(pncpContext?.editais) ? pncpContext.editais : [];
  const pncpTotalUf = Number(pncpContext?.total_uf ?? editais.length);
  let pncpMsg;
  if (pncpStatus !== "ok") {
    pncpMsg =
      "Radar PNCP rural aguardando coleta inicial da API pública oficial. Consulte diretamente https://pncp.gov.br/ ou a secretaria de educação do município.";
  } else if (editais.length === 0) {
    const filtroLocal = codigoIbge ? ` (IBGE ${codigoIbge})` : "";
    pncpMsg = `Snapshot PNCP atualizado em ${pncpGeradoEm}: nenhum edital aberto encontrado para ${uf}${filtroLocal} com filtro PNAE/PAA.`;
  } else {
    pncpMsg = `${editais.length} edital(is) aberto(s) encontrado(s) no snapshot PNCP de ${pncpGeradoEm} para ${uf}.`;
  }

  return {
    versao_parametros: ver.meta.version,
    provisional: Boolean(p.provisional),
    perfil_fornecedor: perfil,
    numero_agricultores_considerado: nAgricultores,
    num_entidades_executoras: numEntidades,
    uf,
    codigo_ibge: codigoIbge,
    pnae_cota_minima_pct: rFixed(cotaMinPct, 2),
    pnae_cota_historica_pct: rFixed(cotaHistPct, 2),
    pnae_evolucao_pp: rFixed(evolucaoPp, 2),
    pnae_cota_minima_brl: cotaMinBrlStr,
    pnae_cota_historica_brl: cotaHistBrlStr,
    pnae_diferenca_evolucao_brl: difEvolBrlStr,
    pnae_teto_individual_por_entidade_brl: tetoIndStr,
    pnae_teto_venda_total_brl: tetoVendaTotalStr,
    producao_organica_agroecologica: organico,
    pnae_acrescimo_organicos_max_pct: rFixed(acrescimoPct, 2),
    preco_convencional_kg_brl: precoConvStr,
    preco_max_referencial_kg_brl: precoMaxStr,
    paa_teto_cds_individual_anual_brl: paaTetoStr,
    cross_link_direitos_br: CROSS_LINK_DIREITOS_BR_PAA,
    checklist_documental: buildChecklistDocumental(p.pnae_acrescimo_organicos_max_pct),
    pncp_status: pncpStatus,
    pncp_gerado_em: pncpGeradoEm,
    pncp_status_mensagem: pncpMsg,
    pncp_total_uf: pncpTotalUf,
    editais_pncp: editais,
    alertas,
    citacoes: buildCitacoes(p),
    aviso_legal: AVISO_LEGAL_CAMPO,
  };
}

export { R_ZERO };
