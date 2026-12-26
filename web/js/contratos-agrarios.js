/**
 * Motor deterministico de Contratos Agrarios (Arrendamento vs. Parceria Rural).
 * Espelho exato de `src/campo_br/rules/contratos_agrarios.py` com aritmetica BigInt pura
 * e reuso direto de `irpf-lcdpr.js` e `calendario-campo.js` (UTC puro).
 */

import { buildIcsContent } from "./calendario-campo.js";
import { calcularIrpfAnual, calcularIrpfLcdpr } from "./irpf-lcdpr.js";
import {
  R_CEM,
  R_ZERO,
  fmtPctBr,
  formatDateBr,
  rAdd,
  rCmp,
  rDiv,
  rFixed,
  rFormatBrl,
  rMin,
  rMul,
  rSub,
  rat,
  selectParamsVersion,
} from "./money.js";

const URL_LEI_4504 = "https://www.planalto.gov.br/ccivil_03/leis/l4504.htm";
const URL_LEI_11443 = "https://www.planalto.gov.br/ccivil_03/_ato2007-2010/2007/lei/l11443.htm";
const URL_DEC_59566 = "https://www.planalto.gov.br/ccivil_03/decreto/antigos/d59566.htm";
const URL_LEI_8023 = "https://www.planalto.gov.br/ccivil_03/leis/l8023.htm";
const URL_LEI_5889 = "https://www.planalto.gov.br/ccivil_03/leis/l5889.htm";
const URL_RECEITA = "https://www.gov.br/receitafederal/pt-br";

export const AVISO_LEGAL_CONTRATOS_AGRARIOS =
  "Resultado informativo e educacional baseado exclusivamente na legislação federal vigente " +
  "(Estatuto da Terra — Lei nº 4.504/1964, Decreto nº 59.566/1966, Lei nº 8.023/1990, " +
  "IN SRF nº 83/2001 e Lei nº 5.889/1973) e nos parâmetros anônimos informados. " +
  "Não substitui orientação de advogado agrarista, contador rural, engenheiro agrônomo " +
  "ou assistência técnica e extensão rural (EMATER/ATER). Nunca informe nomes das partes, " +
  "CPF, CNPJ, matrícula, número de CAR/CCIR ou minutas contratuais.";

const VALID_TIPOS = new Set(["arrendamento", "parceria"]);
const VALID_MODALIDADES = new Set([
  "terra_nua",
  "terra_preparada",
  "terra_preparada_moradia",
  "conjunto_benfeitorias",
  "maquinas_insumos_cria",
  "pecuaria_ultra_extensiva",
]);
const VALID_ATIVIDADES = new Set([
  "lavoura_temporaria",
  "pecuaria_pequeno_medio_porte",
  "parceria",
  "lavoura_permanente",
  "pecuaria_grande_porte",
  "exploracao_florestal",
]);

function pad2(n) {
  return String(n).padStart(2, "0");
}

function daysInMonthUtc(year, month1To12) {
  const dt = new Date(0);
  dt.setUTCFullYear(year, month1To12, 0);
  return dt.getUTCDate();
}

function parseIsoUtc(raw, fieldName) {
  const s = String(raw ?? "").trim();
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s);
  if (!m) {
    throw new Error(`Data inválida em ${fieldName}; use o formato YYYY-MM-DD.`);
  }
  const year = Number(m[1]);
  const month = Number(m[2]);
  const day = Number(m[3]);
  if (month < 1 || month > 12 || day < 1 || day > daysInMonthUtc(year, month)) {
    throw new Error(`Data calendárica inexistente em ${fieldName}: ${s}.`);
  }
  return { year, month, day };
}

function formatIsoYmd(ymd) {
  return `${String(ymd.year).padStart(4, "0")}-${pad2(ymd.month)}-${pad2(ymd.day)}`;
}

function addYearsExact(ymd, years) {
  const targetYear = ymd.year + years;
  const lastDay = daysInMonthUtc(targetYear, ymd.month);
  return { year: targetYear, month: ymd.month, day: Math.min(ymd.day, lastDay) };
}

function subMonthsExact(ymd, months) {
  const totalMonths = ymd.year * 12 + (ymd.month - 1) - months;
  const targetYear = Math.floor(totalMonths / 12);
  const zeroBasedMonth = totalMonths - targetYear * 12;
  const targetMonth = zeroBasedMonth + 1;
  const lastDay = daysInMonthUtc(targetYear, targetMonth);
  return { year: targetYear, month: targetMonth, day: Math.min(ymd.day, lastDay) };
}

function subDaysExact(ymd, days) {
  const dt = new Date(0);
  dt.setUTCFullYear(ymd.year, ymd.month - 1, ymd.day - days);
  return {
    year: dt.getUTCFullYear(),
    month: dt.getUTCMonth() + 1,
    day: dt.getUTCDate(),
  };
}

function resolverTetoParceria(modalidade, cp) {
  if (modalidade === "terra_nua") {
    return ['alínea "a"', "Apenas terra nua", cp.teto_parceria_terra_nua_pct];
  }
  if (modalidade === "terra_preparada") {
    return ['alínea "b"', "Terra preparada", cp.teto_parceria_terra_preparada_pct];
  }
  if (modalidade === "terra_preparada_moradia") {
    return ['alínea "c"', "Terra preparada + moradia", cp.teto_parceria_terra_preparada_moradia_pct];
  }
  if (modalidade === "conjunto_benfeitorias") {
    return ['alínea "d"', "Conjunto básico de benfeitorias", cp.teto_parceria_conjunto_benfeitorias_pct];
  }
  if (modalidade === "maquinas_insumos_cria") {
    return [
      'alínea "e"',
      "Terra preparada + moradia + benfeitorias + máquinas/sementes/tração ou >50% cria",
      cp.teto_parceria_maquinas_insumos_cria_pct,
    ];
  }
  return [
    'alínea "f"',
    "Zonas de pecuária ultra-extensiva (>25% cria + meação leite + comissão ≥5%)",
    cp.teto_parceria_pecuaria_ultra_extensiva_pct,
  ];
}

function resolverPrazoMinimoAnos(atividade, cp) {
  if (atividade === "lavoura_temporaria") return Number(cp.prazo_min_lavoura_temporaria_anos);
  if (atividade === "pecuaria_pequeno_medio_porte") return Number(cp.prazo_min_pecuaria_pequeno_medio_anos);
  if (atividade === "parceria") return Number(cp.prazo_min_parceria_anos);
  if (atividade === "lavoura_permanente") return Number(cp.prazo_min_lavoura_permanente_anos);
  if (atividade === "pecuaria_grande_porte") return Number(cp.prazo_min_pecuaria_grande_anos);
  return Number(cp.prazo_min_exploracao_florestal_anos);
}

function buildContractIcs(prazo, tipoContrato) {
  const tipoLabel = tipoContrato === "parceria" ? "Parceria Rural" : "Arrendamento Rural";
  const fimIso = prazo.data_fim_referencia;
  const fimBr = formatDateBr(fimIso);
  const limBr = formatDateBr(prazo.data_limite_notificacao);

  const eventos = [
    {
      codigo: `contrato-agrario-lembrete-${tipoContrato}-${fimIso}`,
      data_limite: prazo.data_lembrete_antecipado,
      competencia: `Vencimento ${fimBr}`,
      titulo: `${tipoLabel}: Lembrete antecipado (${prazo.lembrete_antecipado_dias} dias antes do limite de notificação)`,
      categoria: "contrato_agrario",
      criticidade: "alta",
      descricao: `Preparar notificação extrajudicial de retomada ou preferência (${tipoLabel}) com vencimento em ${fimBr}. Prazo final de notificação: ${limBr}.`,
      base_legal: "Lei nº 4.504/1964, art. 95, IV/V; Decreto nº 59.566/1966, art. 22",
      url_oficial: URL_DEC_59566,
      provisional: false,
    },
    {
      codigo: `contrato-agrario-notificacao-${tipoContrato}-${fimIso}`,
      data_limite: prazo.data_limite_notificacao,
      competencia: `Vencimento ${fimBr}`,
      titulo: `${tipoLabel}: Data-limite da notificação de retomada/preferência (${prazo.antecedencia_notificacao_meses} meses)`,
      categoria: "contrato_agrario",
      criticidade: "critica",
      descricao: `Último dia da antecedência legal de ${prazo.antecedencia_notificacao_meses} meses para notificar retomada ou não renovação do contrato com término em ${fimBr}, evitando renovação compulsória automática por igual prazo.`,
      base_legal: "Lei nº 4.504/1964, art. 95, IV/V; Decreto nº 59.566/1966, art. 22",
      url_oficial: URL_DEC_59566,
      provisional: false,
    },
  ];
  eventos.sort((a, b) => {
    const dc = a.data_limite.localeCompare(b.data_limite);
    return dc !== 0 ? dc : a.codigo.localeCompare(b.codigo);
  });

  const anoFim = Number(fimIso.slice(0, 4));
  const filename = `notificacao-${tipoContrato}-${fimIso}.ics`;
  const icsContent = buildIcsContent(tipoLabel, anoFim, eventos, 0, true);
  return { filename, icsContent };
}

function buildCitations(provisionalIrpf) {
  return [
    {
      norma: "Lei nº 4.504/1964 (Estatuto da Terra)",
      dispositivo: "Arts. 95 e 96 (redação Lei nº 11.443/2007)",
      url_oficial: URL_LEI_4504,
      resumo:
        "Define tetos de cota-parte na parceria rural (20% a 75%), teto do arrendamento (15%/30% do valor cadastral), prazos mínimos e notificação de 6 meses.",
      provisional: false,
    },
    {
      norma: "Lei nº 11.443/2007",
      dispositivo: "Alteração do art. 96, VI do Estatuto da Terra",
      url_oficial: URL_LEI_11443,
      resumo:
        "Atualizou as faixas e requisitos materiais para os limites percentuais de participação do proprietário na parceria rural.",
      provisional: false,
    },
    {
      norma: "Decreto nº 59.566/1966",
      dispositivo: "Arts. 13, II; 17; 18 e 22",
      url_oficial: URL_DEC_59566,
      resumo:
        "Regulamenta prazos mínimos (3/5/7 anos), teto do preço do arrendamento, exigência de fixação em dinheiro (art. 18) e notificação prévia de 6 meses.",
      provisional: false,
    },
    {
      norma: "Lei nº 8.023/1990 e IN SRF nº 83/2001",
      dispositivo: "Atividade Rural PF vs. Aluguel/Arrendamento",
      url_oficial: URL_LEI_8023,
      resumo:
        "Parceria legítima (com partilha efetiva de risco) é tributada como atividade rural (Real vs. 20%); arrendamento é tributado como rendimento de aluguel PF.",
      provisional: Boolean(provisionalIrpf),
    },
    {
      norma: "Lei nº 5.889/1973",
      dispositivo: "Vínculo empregatício rural",
      url_oficial: URL_LEI_5889,
      resumo:
        "Subordinação direta, pessoalidade e controle de horário em falsa parceria geram risco de reconhecimento de relação de emprego rural.",
      provisional: false,
    },
    {
      norma: "Receita Federal do Brasil",
      dispositivo: "Tabela anual IRPF e Lei nº 15.270/2025",
      url_oficial: URL_RECEITA,
      resumo: "Referência para simulação do imposto anual estimado do proprietário.",
      provisional: Boolean(provisionalIrpf),
    },
  ];
}

/**
 * Analisa contratos agrarios (arrendamento vs. parceria rural) em aritmetica BigInt exata.
 */
export function analisarContratoAgrario(input, paramsPayload, versionOrDate = null) {
  const targetVer = versionOrDate ?? input.versao_normativa ?? "2027-01";
  const params = selectParamsVersion(paramsPayload, targetVer);
  const cp = params.contratos_agrarios;
  const ip = params.irpf_rural;

  const tipoContrato = String(input.tipo_contrato ?? "parceria");
  if (!VALID_TIPOS.has(tipoContrato)) {
    throw new Error(`tipo_contrato inválido: ${tipoContrato}.`);
  }
  const modalidade = String(input.modalidade_parceria ?? "terra_nua");
  if (!VALID_MODALIDADES.has(modalidade)) {
    throw new Error(`modalidade_parceria inválida: ${modalidade}.`);
  }
  const atividade = String(input.atividade_contrato ?? "lavoura_temporaria");
  if (!VALID_ATIVIDADES.has(atividade)) {
    throw new Error(`atividade_contrato inválida: ${atividade}.`);
  }

  const cotaInput = rat(input.cota_parte_pct ?? "20.00");
  if (rCmp(cotaInput, R_ZERO) <= 0 || rCmp(cotaInput, R_CEM) > 0) {
    throw new Error("cota_parte_pct deve estar entre > 0% e 100%.");
  }

  const dataInicioYmd = parseIsoUtc(input.data_inicio, "data_inicio");
  const dataInicioIso = formatIsoYmd(dataInicioYmd);
  const hasFimPrevista =
    input.data_fim_prevista !== null &&
    input.data_fim_prevista !== undefined &&
    String(input.data_fim_prevista).trim() !== "";
  const dataFimPrevistaYmd = hasFimPrevista
    ? parseIsoUtc(input.data_fim_prevista, "data_fim_prevista")
    : null;
  const dataFimPrevistaIso = dataFimPrevistaYmd ? formatIsoYmd(dataFimPrevistaYmd) : null;
  if (dataFimPrevistaIso !== null && dataFimPrevistaIso <= dataInicioIso) {
    throw new Error("data_fim_prevista deve ser posterior a data_inicio.");
  }

  const hasValorCadastral =
    input.valor_imovel_cadastral_brl !== null &&
    input.valor_imovel_cadastral_brl !== undefined &&
    String(input.valor_imovel_cadastral_brl).trim() !== "";
  const valorCadastralExato = hasValorCadastral ? rat(input.valor_imovel_cadastral_brl) : null;
  if (valorCadastralExato !== null && rCmp(valorCadastralExato, R_ZERO) <= 0) {
    throw new Error("valor_imovel_cadastral_brl deve ser maior que zero.");
  }

  const arrendParcialIntensivo = Boolean(input.arrendamento_parcial_intensivo);
  const receitaPropExata = rat(input.receita_anual_brl ?? "0");
  const despesasPropExata = rat(input.despesas_anuais_brl ?? "0");
  const prejuizoAntExato = rat(input.prejuizo_acumulado_anterior_brl ?? "0");
  const outrasRendasExato = rat(input.outras_rendas_tributaveis_anuais_brl ?? "0");

  const hasValorArr =
    input.valor_arrendamento_anual_brl !== null &&
    input.valor_arrendamento_anual_brl !== undefined &&
    String(input.valor_arrendamento_anual_brl).trim() !== "";
  const valorArrExato = hasValorArr ? rat(input.valor_arrendamento_anual_brl) : receitaPropExata;

  if (
    rCmp(receitaPropExata, R_ZERO) < 0 ||
    rCmp(despesasPropExata, R_ZERO) < 0 ||
    rCmp(prejuizoAntExato, R_ZERO) < 0 ||
    rCmp(outrasRendasExato, R_ZERO) < 0 ||
    rCmp(valorArrExato, R_ZERO) < 0
  ) {
    throw new Error("Valores monetários devem ser não negativos.");
  }

  const pagamentoFixo = Boolean(input.pagamento_fixo_sem_risco);
  const partilhaPrejuizo =
    input.partilha_prejuizo_caso_fortuito !== undefined
      ? Boolean(input.partilha_prejuizo_caso_fortuito)
      : true;
  const subordinacao = Boolean(input.subordinacao_trabalhista);
  const incluirIcs = input.incluir_ics !== undefined ? Boolean(input.incluir_ics) : true;

  const alertas = [];

  // 1. Teto legal da parceria rural (art. 96, VI)
  const [alinea, descModalidade, tetoParceriaRaw] = resolverTetoParceria(modalidade, cp);
  const cotaStr = rFixed(cotaInput, 2);
  const tetoParceriaStr = rFixed(rat(tetoParceriaRaw), 2);
  const cotaQ = rat(cotaStr);
  const tetoParceriaQ = rat(tetoParceriaStr);
  const excedeTetoParceria = rCmp(cotaQ, tetoParceriaQ) > 0;
  const excessoParceriaStr = excedeTetoParceria ? rFixed(rSub(cotaQ, tetoParceriaQ), 2) : "0.00";

  const tetoParceria = {
    modalidade,
    alinea_legal: alinea,
    descricao_modalidade: descModalidade,
    teto_legal_pct: tetoParceriaStr,
    cota_informada_pct: cotaStr,
    excede_teto: excedeTetoParceria,
    excesso_pp: excessoParceriaStr,
    base_legal: `Lei nº 4.504/1964, art. 96, VI, ${alinea} (redação Lei nº 11.443/2007)`,
  };
  if (excedeTetoParceria) {
    alertas.push(
      `RISCO DE NULIDADE PARCIAL: a cota-parte informada (${fmtPctBr(cotaStr)}%) supera o teto legal de ${fmtPctBr(tetoParceriaStr)}% (${alinea}) em ${fmtPctBr(excessoParceriaStr)} p.p. (Lei nº 4.504/1964, art. 96, VI).`,
    );
  }

  // 2. Teto opcional do preço anual do arrendamento (art. 95, XII + Dec. 59.566/1966, art. 17)
  const valorArrStr = rFixed(valorArrExato, 2);
  const pctTetoArrRaw = arrendParcialIntensivo
    ? cp.teto_arrendamento_parcial_intensivo_pct
    : cp.teto_arrendamento_geral_pct;
  const pctTetoArrStr = rFixed(rat(pctTetoArrRaw), 2);

  let valorCadastralStr = null;
  let tetoArrStr = null;
  let excedeTetoArr = null;
  let excessoArrStr = null;
  if (valorCadastralExato !== null) {
    valorCadastralStr = rFixed(valorCadastralExato, 2);
    const tetoArrExato = rMul(valorCadastralExato, rDiv(rat(pctTetoArrRaw), R_CEM));
    tetoArrStr = rFixed(tetoArrExato, 2);
    const valorArrQ = rat(valorArrStr);
    const tetoArrQ = rat(tetoArrStr);
    excedeTetoArr = rCmp(valorArrQ, tetoArrQ) > 0;
    excessoArrStr = excedeTetoArr ? rFixed(rSub(valorArrQ, tetoArrQ), 2) : "0.00";
    if (excedeTetoArr) {
      alertas.push(
        `Preço anual do arrendamento (${rFormatBrl(rat(valorArrStr))}) excede o teto legal de ${fmtPctBr(pctTetoArrStr)}% do valor cadastral (${rFormatBrl(rat(tetoArrStr))}) em ${rFormatBrl(rat(excessoArrStr))} (Decreto nº 59.566/1966, art. 17).`,
      );
    }
  }

  const notaDinheiro =
    "O preço do arrendamento rural deve ser obrigatoriamente fixado em DINHEIRO " +
    "(Decreto nº 59.566/1966, art. 18). Cláusula que fixa pagamento em quantidade fixa " +
    "de frutos, sacas ou arrobas é nula/vedada pela jurisprudência do STJ.";

  const tetoArrendamento = {
    valor_imovel_cadastral_brl: valorCadastralStr,
    arrendamento_parcial_intensivo: arrendParcialIntensivo,
    percentual_teto_pct: pctTetoArrStr,
    teto_anual_brl: tetoArrStr,
    valor_arrendamento_anual_brl: valorArrStr,
    excede_teto: excedeTetoArr,
    excesso_brl: excessoArrStr,
    nota_pagamento_em_dinheiro: notaDinheiro,
    base_legal: "Lei nº 4.504/1964, art. 95, XII; Decreto nº 59.566/1966, arts. 17 e 18",
  };
  alertas.push(notaDinheiro);

  // 3. Prazos mínimos e janela de notificação de 6 meses
  const prazoMinAnos = resolverPrazoMinimoAnos(atividade, cp);
  const dataFimMinYmd = addYearsExact(dataInicioYmd, prazoMinAnos);
  const dataFimMinIso = formatIsoYmd(dataFimMinYmd);
  let cumprePrazo = null;
  let dataFimRefYmd = dataFimMinYmd;
  let dataFimRefIso = dataFimMinIso;
  if (dataFimPrevistaYmd !== null && dataFimPrevistaIso !== null) {
    cumprePrazo = dataFimPrevistaIso >= dataFimMinIso;
    dataFimRefYmd = dataFimPrevistaYmd;
    dataFimRefIso = dataFimPrevistaIso;
    if (!cumprePrazo) {
      alertas.push(
        `Prazo previsto (${formatDateBr(dataFimPrevistaIso)}) é inferior ao prazo mínimo legal de ${prazoMinAnos} anos (término mínimo em ${formatDateBr(dataFimMinIso)}). Pelo Estatuto da Terra, o prazo mínimo legal é irrenunciável.`,
      );
    }
  }

  const antMeses = Number(cp.antecedencia_notificacao_meses);
  const lembDias = Number(cp.lembrete_antecipado_notificacao_dias);
  const dataLimNotifYmd = subMonthsExact(dataFimRefYmd, antMeses);
  const dataLembYmd = subDaysExact(dataLimNotifYmd, lembDias);
  const dataLimNotifIso = formatIsoYmd(dataLimNotifYmd);
  const dataLembIso = formatIsoYmd(dataLembYmd);

  const prazo = {
    atividade_contrato: atividade,
    prazo_minimo_anos: prazoMinAnos,
    data_inicio: dataInicioIso,
    data_fim_minima_legal: dataFimMinIso,
    data_fim_prevista: dataFimPrevistaIso,
    data_fim_referencia: dataFimRefIso,
    cumpre_prazo_minimo: cumprePrazo,
    antecedencia_notificacao_meses: antMeses,
    lembrete_antecipado_dias: lembDias,
    data_limite_notificacao: dataLimNotifIso,
    data_lembrete_antecipado: dataLembIso,
    base_legal:
      "Lei nº 4.504/1964, arts. 95, IV/V e 96, I; Decreto nº 59.566/1966, arts. 13, II e 22",
  };
  alertas.push(
    `Janela de notificação de retomada/preferência: até ${formatDateBr(dataLimNotifIso)} (${antMeses} meses antes de ${formatDateBr(dataFimRefIso)}). Sem notificação tempestiva, ocorre renovação compulsória automática por prazo igual.`,
  );

  // 4. Detector de risco de "Falsa Parceria"
  const motivos = [];
  if (pagamentoFixo) {
    motivos.push(
      "Pagamento fixo sem risco produtivo (valor fixo em R$ ou quantidade fixa de sacas/arrobas independente da safra) descaracteriza a parceria rural.",
    );
  }
  if (!partilhaPrejuizo) {
    motivos.push(
      "Ausência de partilha de prejuízos em caso fortuito/força maior (seca, geada, praga) afasta o risco compartilhado exigido pelo art. 96 do Estatuto da Terra.",
    );
  }
  if (subordinacao) {
    motivos.push(
      "Subordinação direta, ordens contínuas, horário ou pessoalidade geram risco de vínculo empregatício rural (Lei nº 5.889/1973).",
    );
  }
  if (excedeTetoParceria) {
    motivos.push(
      `Cota-parte do proprietário (${fmtPctBr(cotaStr)}%) ultrapassa o teto legal de ${fmtPctBr(tetoParceriaStr)}% (${alinea}) do art. 96, VI do Estatuto da Terra.`,
    );
  }

  const pontuacao = motivos.length;
  let nivelRisco = "baixo";
  if (pontuacao > 0) {
    if (pagamentoFixo || subordinacao || pontuacao >= 2) {
      nivelRisco = "alto";
    } else {
      nivelRisco = "medio";
    }
  }

  const alertaRfb =
    "Parceria descaracterizada pode ser tributada como ARRENDAMENTO pela Receita Federal " +
    "(glosa das deduções de despesas rurais e perda da opção de arbitramento de 20%, com " +
    "cobrança da diferença + multa e juros) e gerar passivo trabalhista (Lei nº 5.889/1973) " +
    "quando houver subordinação direta.";

  if (nivelRisco !== "baixo") {
    alertas.push(`ALERTA DE FALSA PARCERIA (risco ${nivelRisco.toUpperCase()}): ${alertaRfb}`);
  }

  const riscoFalsaParceria = {
    nivel_risco: nivelRisco,
    pontuacao_fatores: pontuacao,
    motivos,
    alerta_rfb_trabalhista: alertaRfb,
  };

  // 5. Comparativo IRPF Anual do Proprietário (reuso exato de irpf-lcdpr.js)
  const arrendCombinado = calcularIrpfAnual(rAdd(valorArrExato, outrasRendasExato), ip);
  const arrendIsolado =
    rCmp(outrasRendasExato, R_ZERO) > 0
      ? calcularIrpfAnual(valorArrExato, ip)
      : arrendCombinado;

  const parceriaRes = calcularIrpfLcdpr(
    {
      receita_bruta_anual: input.receita_anual_brl ?? "0",
      despesas_custeio_investimento: input.despesas_anuais_brl ?? "0",
      prejuizo_acumulado_anterior: input.prejuizo_acumulado_anterior_brl ?? "0",
      outras_rendas_tributaveis_anuais: input.outras_rendas_tributaveis_anuais_brl ?? "0",
      exploracao_em_parceria_ou_condominio: false,
      percentual_participacao_pct: "100.00",
      versao_normativa: params.meta.version,
    },
    paramsPayload,
    params.meta.version,
  );

  let parceriaMelhorCombStr;
  let parceriaMelhorIsoStr;
  if (parceriaRes.opcao_mais_vantajosa === "resultado_real") {
    parceriaMelhorCombStr = parceriaRes.irpf_real.imposto_devido_brl;
    parceriaMelhorIsoStr = parceriaRes.irpf_rural_isolado_real_brl;
  } else if (parceriaRes.opcao_mais_vantajosa === "arbitramento_20") {
    parceriaMelhorCombStr = parceriaRes.irpf_arbitrado.imposto_devido_brl;
    parceriaMelhorIsoStr = parceriaRes.irpf_rural_isolado_arbitrado_brl;
  } else {
    parceriaMelhorCombStr = rFixed(
      rMin(
        rat(parceriaRes.irpf_real.imposto_devido_brl),
        rat(parceriaRes.irpf_arbitrado.imposto_devido_brl),
      ),
      2,
    );
    parceriaMelhorIsoStr = rFixed(
      rMin(
        rat(parceriaRes.irpf_rural_isolado_real_brl),
        rat(parceriaRes.irpf_rural_isolado_arbitrado_brl),
      ),
      2,
    );
  }

  const receitaPropStr = rFixed(receitaPropExata, 2);
  const receitaPropQ = rat(receitaPropStr);
  const parceriaAliqEfetivaIso =
    rCmp(receitaPropQ, R_ZERO) > 0
      ? rFixed(rDiv(rMul(rat(parceriaMelhorIsoStr), R_CEM), receitaPropQ), 2)
      : "0.00";

  const economiaRat = rSub(rat(arrendCombinado.imposto_devido_brl), rat(parceriaMelhorCombStr));
  const economiaStr = rFixed(economiaRat, 2);
  const cmpEcon = rCmp(rat(economiaStr), R_ZERO);
  let regimeMaisEconomico = "empate";
  if (cmpEcon > 0) regimeMaisEconomico = "parceria_legitima";
  else if (cmpEcon < 0) regimeMaisEconomico = "arrendamento";

  const comparativoIrpf = {
    valor_arrendamento_anual_brl: valorArrStr,
    arrendamento_irpf_combinado: arrendCombinado,
    arrendamento_irpf_isolado_brl: arrendIsolado.imposto_devido_brl,
    arrendamento_aliquota_efetiva_isolada_pct: arrendIsolado.aliquota_efetiva_pct,
    parceria_legitima: parceriaRes,
    parceria_melhor_imposto_combinado_brl: parceriaMelhorCombStr,
    parceria_melhor_imposto_isolado_brl: parceriaMelhorIsoStr,
    parceria_aliquota_efetiva_isolada_pct: parceriaAliqEfetivaIso,
    economia_parceria_legitima_brl: economiaStr,
    regime_mais_economico: regimeMaisEconomico,
    aviso_condicional_parceria:
      "A tributação como atividade rural (Resultado Real ou arbitramento de 20%) só é válida " +
      "se a parceria for REAL e efetivamente executada com partilha de riscos e resultados " +
      "(Lei nº 8.023/1990; IN SRF nº 83/2001). Na locação/arrendamento, o rendimento é " +
      "tributado integralmente pela tabela progressiva PF, sem dedução de despesas rurais.",
  };

  if (ip.provisional) {
    alertas.push(
      `Parâmetros '${params.meta.version}' [PROVISÓRIO]: a tabela progressiva anual do IRPF e a redução da Lei nº 15.270/2025 aguardam confirmação para o ano-calendário 2027.`,
    );
  }

  let icsFilename = null;
  let icsContent = null;
  if (incluirIcs) {
    const built = buildContractIcs(prazo, tipoContrato);
    icsFilename = built.filename;
    icsContent = built.icsContent;
  }

  return {
    versao_parametros: params.meta.version,
    provisional: Boolean(cp.provisional || ip.provisional),
    tipo_contrato: tipoContrato,
    teto_parceria: tetoParceria,
    teto_arrendamento: tetoArrendamento,
    prazo,
    risco_falsa_parceria: riscoFalsaParceria,
    comparativo_irpf: comparativoIrpf,
    ics_filename: icsFilename,
    ics_content: icsContent,
    alertas,
    citacoes: buildCitations(Boolean(ip.provisional)),
    aviso_legal: AVISO_LEGAL_CONTRATOS_AGRARIOS,
  };
}
