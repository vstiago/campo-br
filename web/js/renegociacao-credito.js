/**
 * Motor determinístico de Renegociação & Alongamento de Crédito Rural (WBS 9.3).
 * Espelho exato de `src/campo_br/rules/renegociacao_credito.py` em BigInt puro.
 */

import { simularCronogramaAmortizacao } from "./credito-safra.js";
import {
  R_CEM,
  R_ZERO,
  fmtPctBr,
  formatDateBr,
  rAdd,
  rCmp,
  rDiv,
  rFixed,
  rMul,
  rSub,
  rat,
  selectParamsVersion,
} from "./money.js";

export const AVISO_LEGAL_RENEGOCIACAO_CREDITO =
  "Resultado informativo e educacional com base no MCR 2-6-4 (Lei nº 4.829/1965), " +
  "Súmula 298 do STJ, Resolução CMN nº 5.315/2026, Lei nº 15.577/2026 e Resolução CMN " +
  "nº 5.360/2026. Esta simulação NÃO constitui parecer jurídico, NÃO garante deferimento " +
  "automático pelo banco ou cooperativa e não substitui engenheiro agrônomo, contador rural, " +
  "advogado especializado, EMATER/ATER ou análise técnica da instituição financeira.";

const MAX_VALOR_BRL = rat("1000000000000.00");
const R_DUZENTOS = rat("200");
const R_CINQUENTA = rat("50");

function hasValue(val) {
  return val !== null && val !== undefined && val !== "";
}

function parseIsoDateUtcMs(iso, fieldName = "data") {
  if (typeof iso !== "string") {
    throw new Error(`${fieldName} inválida: use string ISO YYYY-MM-DD.`);
  }
  const cleaned = iso.trim();
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(cleaned);
  if (!m) {
    throw new Error(`${fieldName} inválida (${cleaned}): use YYYY-MM-DD.`);
  }
  const y = Number(m[1]);
  const mo = Number(m[2]);
  const d = Number(m[3]);
  const dt = new Date(0);
  dt.setUTCFullYear(y, mo - 1, d);
  dt.setUTCHours(0, 0, 0, 0);
  if (dt.getUTCFullYear() !== y || dt.getUTCMonth() !== mo - 1 || dt.getUTCDate() !== d) {
    throw new Error(`${fieldName} inválida no calendário (${cleaned}).`);
  }
  return dt.getTime();
}

function parseStrictDecimal(raw, fieldName, { min = null, minExclusive = false, max = null } = {}) {
  if (raw === null || raw === undefined || raw === "" || typeof raw === "boolean") {
    throw new Error(`${fieldName} deve ser um valor decimal válido.`);
  }
  const val = rat(raw);
  if (min !== null) {
    const cmp = rCmp(val, min);
    if (minExclusive ? cmp <= 0 : cmp < 0) {
      throw new Error(
        `${fieldName} deve ser ${minExclusive ? "maior que" : "maior ou igual a"} ${rFixed(min, 2)}.`,
      );
    }
  }
  if (max !== null && rCmp(val, max) > 0) {
    throw new Error(`${fieldName} deve ser menor ou igual a ${rFixed(max, 2)}.`);
  }
  return val;
}

function parseStrictInt(raw, fieldName, min, max, defaultValue) {
  if (raw === undefined || raw === null) {
    return defaultValue;
  }
  if (typeof raw === "boolean") {
    throw new Error(`${fieldName} deve ser um número inteiro (booleano não permitido).`);
  }
  let num;
  if (typeof raw === "number") {
    if (!Number.isFinite(raw) || !Number.isInteger(raw) || !Number.isSafeInteger(raw)) {
      throw new Error(`${fieldName} deve ser um número inteiro estrito.`);
    }
    num = raw;
  } else if (typeof raw === "string") {
    const cleaned = raw.trim();
    if (!/^\d+$/.test(cleaned)) {
      throw new Error(`${fieldName} deve ser um número inteiro válido.`);
    }
    num = Number(cleaned);
    if (!Number.isSafeInteger(num)) {
      throw new Error(`${fieldName} fora do intervalo inteiro seguro.`);
    }
  } else {
    throw new Error(`${fieldName} deve ser um número inteiro.`);
  }
  if (num < min || num > max) {
    throw new Error(`${fieldName} deve estar entre ${min} e ${max}.`);
  }
  return num;
}

function parseStrictBool(raw, fieldName, { nullable = false, defaultValue = false } = {}) {
  if (raw === undefined) return defaultValue;
  if (raw === null) {
    if (nullable) return null;
    throw new Error(`${fieldName} deve ser booleano (true ou false).`);
  }
  if (typeof raw !== "boolean") {
    throw new Error(`${fieldName} deve ser booleano (true ou false).`);
  }
  return raw;
}

function buildContextoClimatico(muni) {
  const seca = Number(muni.s2id_seca_count ?? 0);
  const excesso = Number(muni.s2id_excesso_hidrico_count ?? 0);
  const ultimoAno =
    muni.s2id_seca_ultimo_ano !== null && muni.s2id_seca_ultimo_ano !== undefined
      ? Number(muni.s2id_seca_ultimo_ano)
      : null;
  const droughtPresent = hasValue(muni.adapta_drought_present)
    ? String(muni.adapta_drought_present)
    : null;
  const droughtClass = muni.adapta_drought_class ?? null;
  const possuiAdverso = seca > 0 || excesso > 0;

  const partes = [];
  if (seca > 0) {
    const anoTxt = ultimoAno !== null ? ` (último registro em ${ultimoAno})` : "";
    partes.push(`${seca} registro(s) S2iD/DOU de estiagem/seca${anoTxt}`);
  }
  if (excesso > 0) {
    partes.push(`${excesso} registro(s) S2iD/DOU de excesso hídrico`);
  }
  if (droughtClass !== null) {
    partes.push(`classe de seca AdaptaBrasil: ${droughtClass}`);
  }

  let resumo;
  if (possuiAdverso) {
    resumo =
      `Em ${muni.name}/${muni.uf} constam ` +
      partes.join(", ") +
      ". O histórico municipal reforça o contexto documental de frustração de safra, " +
      "mas NÃO substitui o laudo agronômico individualizado da lavoura.";
  } else if (partes.length > 0) {
    resumo =
      `Em ${muni.name}/${muni.uf} não constam decretos históricos S2iD/DOU de seca ou ` +
      `excesso hídrico na base consolidada (${partes.join(", ")}). ` +
      "A comprovação individual por laudo agronômico com ART permanece indispensável.";
  } else {
    resumo =
      `Em ${muni.name}/${muni.uf} não constam decretos históricos S2iD/DOU de seca ou ` +
      "excesso hídrico na base consolidada. " +
      "A comprovação individual por laudo agronômico com ART permanece indispensável.";
  }

  return {
    s2id_seca_count: seca,
    s2id_excesso_hidrico_count: excesso,
    s2id_seca_ultimo_ano: ultimoAno,
    adapta_drought_present: droughtPresent,
    adapta_drought_class: droughtClass,
    possui_historico_adverso: possuiAdverso,
    resumo_contexto: resumo,
  };
}

function buildChecklistDocumental({
  possuiHistoricoS2id,
  vinculadoZarcProagro,
  proagroResolucao,
}) {
  const itens = [
    "Pedido formal administrativo por escrito, protocolado na agência ou cooperativa ANTES do vencimento da parcela (guardar via com número de protocolo, data ou AR).",
    "Laudo agronômico individualizado assinado por profissional habilitado com ART, descrevendo a causa, o período e o percentual estimado da perda ou dificuldade.",
    "Comprovação de capacidade de pagamento futura (fluxo de caixa projetado da atividade rural compatível com o novo cronograma alongado).",
    "Extrato atualizado da operação rural e demonstrativo do saldo devedor (mantenha esses documentos apenas junto à instituição financeira).",
  ];
  if (possuiHistoricoS2id) {
    itens.push(
      "Cópia de decreto municipal de emergência ou calamidade pública (S2iD/DOU) relacionado à estiagem/seca ou excesso hídrico, para reforçar o contexto técnico.",
    );
  }
  if (vinculadoZarcProagro) {
    itens.push(
      `Comprovação de vínculo ZARC/PROAGRO (${proagroResolucao}): portaria ZARC aplicável, comunicação de ocorrência de perdas e documentação de vistoria.`,
    );
  }
  return itens;
}

/**
 * Avalia elegibilidade ao alongamento MCR 2-6-4 / Súmula 298 STJ e simula cronograma SAC/Price.
 */
export function avaliarRenegociacaoCredito(
  input,
  muni,
  paramsPayload,
  versionOrDate = null,
) {
  const params = selectParamsVersion(paramsPayload, versionOrDate);
  const rp = params.renegociacao_credito;

  const saldoRaw = parseStrictDecimal(input.saldo_devedor_brl, "saldo_devedor_brl", {
    min: R_ZERO,
    minExclusive: true,
    max: MAX_VALOR_BRL,
  });
  const hasParcela = hasValue(input.valor_parcela_vencendo_brl);
  const parcelaRaw = hasParcela
    ? parseStrictDecimal(input.valor_parcela_vencendo_brl, "valor_parcela_vencendo_brl", {
        min: R_ZERO,
        max: MAX_VALOR_BRL,
      })
    : null;
  if (parcelaRaw !== null && rCmp(parcelaRaw, saldoRaw) > 0) {
    throw new Error("valor_parcela_vencendo_brl não pode exceder saldo_devedor_brl.");
  }

  const prazoAnos = parseStrictInt(input.prazo_anos, "prazo_anos", 1, 30, 5);
  const carenciaAnos = parseStrictInt(input.carencia_anos, "carencia_anos", 0, 10, 1);
  if (carenciaAnos >= prazoAnos) {
    throw new Error("carencia_anos deve ser estritamente menor que prazo_anos.");
  }

  const taxaContratual = parseStrictDecimal(
    input.taxa_contratual_anual_pct,
    "taxa_contratual_anual_pct",
    { min: R_ZERO, max: R_CEM },
  );
  const alertas = [];

  // 1. Hipóteses legais MCR 2-6-4
  const difComerc = parseStrictBool(input.dificuldade_comercializacao, "dificuldade_comercializacao");
  const frustSafra = parseStrictBool(input.frustracao_safra, "frustracao_safra");
  const ocorrPrej = parseStrictBool(input.ocorrencia_prejudicial, "ocorrencia_prejudicial");
  const hipoteses = [];
  if (difComerc) {
    hipoteses.push("Dificuldade temporária de comercialização dos produtos");
  }
  if (frustSafra) {
    hipoteses.push("Frustração de safra por fatores adversos");
  }
  if (ocorrPrej) {
    hipoteses.push("Ocorrência prejudicial ao desenvolvimento da exploração");
  }
  const temHipotese = hipoteses.length >= 1;

  // 2. Protocolo antes do vencimento
  const hasVenc = hasValue(input.data_vencimento_parcela);
  const hasProt = hasValue(input.data_protocolo_previsto);
  const vencMs = hasVenc
    ? parseIsoDateUtcMs(input.data_vencimento_parcela, "data_vencimento_parcela")
    : null;
  const protMs = hasProt
    ? parseIsoDateUtcMs(input.data_protocolo_previsto, "data_protocolo_previsto")
    : null;
  let protocoloDerivadoDeDatas = false;
  let diasAteVencimento = null;
  let protocoloAntes = parseStrictBool(input.protocolo_antes_vencimento, "protocolo_antes_vencimento", {
    nullable: true,
    defaultValue: null,
  });

  if (vencMs !== null && protMs !== null) {
    protocoloDerivadoDeDatas = true;
    diasAteVencimento = Math.round((vencMs - protMs) / 86400000);
    const derivado = diasAteVencimento > 0;
    if (protocoloAntes !== null && protocoloAntes !== derivado) {
      alertas.push(
        `Inconsistência corrigida automaticamente: o status de protocolo antes do vencimento foi derivado das datas informadas (protocolo ${formatDateBr(input.data_protocolo_previsto)} vs. vencimento ${formatDateBr(input.data_vencimento_parcela)}).`,
      );
    }
    protocoloAntes = derivado;
  }

  if (protocoloAntes === false) {
    if (diasAteVencimento === 0) {
      alertas.push(
        "ALERTA MÁXIMO: protocolo previsto para o próprio dia do vencimento. A prática administrativa e judicial exige protocolo formal COM NÚMERO ANTES da data de vencimento da parcela.",
      );
    } else {
      alertas.push(
        "ALERTA MÁXIMO: pedido após o vencimento fragiliza o enquadramento administrativo no MCR 2-6-4. O protocolo formal com comprovante deve ser apresentado ANTES do vencimento da parcela.",
      );
    }
  } else if (protocoloAntes === null) {
    alertas.push(
      "ALERTA MÁXIMO: informe as datas ou confirme que o pedido formal com protocolo será apresentado ANTES do vencimento da parcela.",
    );
  } else {
    alertas.push(
      "Protocolo prévio sinalizado: guarde a via protocolada (número de protocolo ou AR) com data anterior ao vencimento da parcela.",
    );
  }

  // 3. Classificação MCR 2-6-4 + Súmula 298 STJ
  const capacidadeFutura = parseStrictBool(
    input.capacidade_pagamento_futura,
    "capacidade_pagamento_futura",
  );
  let status;
  let enquadrado;
  let direitoSubjetivo;
  let resumoSumula;

  if (!temHipotese) {
    status = "nao_enquadrado";
    enquadrado = false;
    direitoSubjetivo = false;
    alertas.push(
      "Nenhuma das 3 hipóteses legais do MCR 2-6-4 foi marcada. Sem comprovação de dificuldade de comercialização, frustração de safra ou ocorrência prejudicial, o pedido não se enquadra na prorrogação obrigatória (mas pode ser negociado voluntariamente ou avaliado em linha extraordinária).",
    );
    resumoSumula =
      "Súmula 298 do STJ: o alongamento somente se configura como direito do devedor quando demonstrados os requisitos legais do MCR 2-6-4 (hipótese legal, capacidade futura de pagamento e pedido tempestivo).";
  } else if (capacidadeFutura && protocoloAntes === true) {
    status = "elegivel_com_requisitos";
    enquadrado = true;
    direitoSubjetivo = true;
    resumoSumula =
      "Súmula 298 do STJ: preenchidos os requisitos legais do MCR 2-6-4, o alongamento é DIREITO DO DEVEDOR (não mera liberalidade da instituição financeira), sujeito à comprovação técnica e análise documental formal.";
  } else {
    status = "elegivel_com_ressalvas";
    enquadrado = true;
    direitoSubjetivo = false;
    const pendencias = [];
    if (!capacidadeFutura) pendencias.push("comprovação de capacidade de pagamento futura");
    if (protocoloAntes !== true) {
      pendencias.push("protocolo administrativo formal antes do vencimento");
    }
    alertas.push(
      `Enquadramento com ressalvas: há hipótese legal do MCR 2-6-4 marcada, mas falta confirmar: ${pendencias.join(" e ")}.`,
    );
    resumoSumula =
      "Súmula 298 do STJ: o alongamento é direito do devedor quando preenchidos todos os requisitos do MCR 2-6-4. Regularize as pendências apontadas antes do vencimento.";
  }

  // 4. Contexto climático S2iD/DOU
  const contextoClimatico = buildContextoClimatico(muni);
  if (contextoClimatico.possui_historico_adverso && frustSafra) {
    alertas.push(
      `Histórico S2iD/DOU em ${muni.name}/${muni.uf} reforça o contexto de frustração de safra, mas o laudo agronômico individual da lavoura continua obrigatório.`,
    );
  }

  // 5. Simulação alongada (reutiliza helper exato SAC/Price de credito-safra.js)
  const simulacaoAlongada = simularCronogramaAmortizacao({
    principal_brl: input.saldo_devedor_brl,
    taxa_efetiva_anual_pct: taxaContratual,
    prazo_total_meses: prazoAnos * 12,
    carencia_meses: carenciaAnos * 12,
    sistema_amortizacao: input.sistema_amortizacao === "price" ? "price" : "sac",
    juros_na_carencia: input.juros_na_carencia === "capitalizar" ? "capitalizar" : "pagar",
    linha_codigo: "mcr_2_6_4_alongamento",
    linha_nome: "Alongamento MCR 2-6-4 (simulação contratual)",
    linha_enquadramento: "empresarial",
    linha_elegivel: enquadrado,
    motivos_inelegibilidade_linha: enquadrado
      ? []
      : ["Nenhuma hipótese legal do MCR 2-6-4 marcada; cronograma ilustrativo."],
    taxa_nominal_anual_pct: taxaContratual,
  });

  // 6. Comparativo Juros Contratuais vs. Inadimplência
  const taxaInadCustom = hasValue(input.taxa_inadimplencia_anual_pct);
  const multaCustom = hasValue(input.multa_atraso_pct);
  const taxaInad = taxaInadCustom
    ? parseStrictDecimal(input.taxa_inadimplencia_anual_pct, "taxa_inadimplencia_anual_pct", {
        min: R_ZERO,
        max: R_DUZENTOS,
      })
    : rat(rp.taxa_inadimplencia_default_anual_pct);
  const multaPct = multaCustom
    ? parseStrictDecimal(input.multa_atraso_pct, "multa_atraso_pct", {
        min: R_ZERO,
        max: R_CINQUENTA,
      })
    : rat(rp.multa_atraso_default_pct);

  const saldoQ = rat(rFixed(saldoRaw, 2));
  const baseMulta = rat(rFixed(parcelaRaw !== null ? parcelaRaw : saldoRaw, 2));
  const jurosContratuais12m = rat(rFixed(rDiv(rMul(saldoQ, taxaContratual), R_CEM), 2));
  const jurosMora12m = rat(rFixed(rDiv(rMul(saldoQ, taxaInad), R_CEM), 2));
  const multaAtraso = rat(rFixed(rDiv(rMul(baseMulta, multaPct), R_CEM), 2));
  const encargosInadTotal = rAdd(jurosMora12m, multaAtraso);
  const economia12m = rSub(encargosInadTotal, jurosContratuais12m);

  const taxaInadFmt = rFixed(taxaInad, 2);
  const multaFmt = rFixed(multaPct, 2);

  let notaCenario;
  if (taxaInadCustom && multaCustom) {
    notaCenario = `Cenário ilustrativo ajustado com os percentuais informados pelo usuário (mora ${fmtPctBr(taxaInadFmt)}% a.a. + multa ${fmtPctBr(multaFmt)}%). Confirme os encargos efetivos na cédula rural.`;
  } else if (taxaInadCustom) {
    notaCenario = `Cenário ilustrativo ajustado com mora informada pelo usuário (${fmtPctBr(taxaInadFmt)}% a.a.) e multa no padrão ilustrativo (${fmtPctBr(multaFmt)}%). Confirme os encargos efetivos na cédula rural.`;
  } else if (multaCustom) {
    notaCenario = `Cenário ilustrativo ajustado com mora no padrão ilustrativo (${fmtPctBr(taxaInadFmt)}% a.a.) e multa informada pelo usuário (${fmtPctBr(multaFmt)}%). Confirme os encargos efetivos na cédula rural.`;
  } else {
    notaCenario = rp.nota_encargos_ilustrativo;
  }

  const comparativoInadimplencia = {
    taxa_contratual_anual_pct: rFixed(taxaContratual, 2),
    taxa_inadimplencia_anual_pct: taxaInadFmt,
    multa_atraso_pct: multaFmt,
    taxa_inadimplencia_customizada: taxaInadCustom,
    multa_atraso_customizada: multaCustom,
    base_calculo_multa_brl: rFixed(baseMulta, 2),
    juros_contratuais_12m_brl: rFixed(jurosContratuais12m, 2),
    juros_mora_inadimplencia_12m_brl: rFixed(jurosMora12m, 2),
    multa_atraso_brl: rFixed(multaAtraso, 2),
    encargos_inadimplencia_12m_total_brl: rFixed(encargosInadTotal, 2),
    economia_estimada_12m_brl: rFixed(economia12m, 2),
    juros_totais_alongamento_brl: simulacaoAlongada.total_juros_brl,
    nota_cenario_ilustrativo: notaCenario,
  };

  // 7. Nota contextual separada: Linha extraordinária 2026/2027
  const prazoExtraBr = formatDateBr(rp.nota_extraordinaria_prazo_contratacao);
  const notaExtraordinaria = {
    lei: rp.nota_extraordinaria_lei,
    resolucao: rp.nota_extraordinaria_resolucao,
    prazo_contratacao: rp.nota_extraordinaria_prazo_contratacao,
    distinta_mcr_2_6_4: true,
    resumo: `DISTINTA do MCR 2-6-4 permanente: a ${rp.nota_extraordinaria_lei}, regulamentada pela ${rp.nota_extraordinaria_resolucao}, prevê linha extraordinária de composição de dívidas com prazo de contratação até ${prazoExtraBr}, sujeita às políticas de crédito e análise da instituição financeira.`,
  };

  // 8. Checklist documental estruturado
  const vinculadoZarc = parseStrictBool(input.vinculado_zarc_proagro, "vinculado_zarc_proagro");
  const checklistDocumental = buildChecklistDocumental({
    possuiHistoricoS2id: contextoClimatico.possui_historico_adverso,
    vinculadoZarcProagro: vinculadoZarc,
    proagroResolucao: rp.proagro_resolucao,
  });

  if (vinculadoZarc) {
    alertas.push(
      `Vínculo ZARC/PROAGRO (${rp.proagro_resolucao}): pedidos de prorrogação de custeio dependem do cumprimento das regras e comprovações de cobertura do PROAGRO.`,
    );
  }

  return {
    versao_parametros: params.meta.version,
    provisional: Boolean(rp.provisional),
    code_muni: Number(muni.code_muni),
    municipio_nome: muni.name,
    municipio_uf: muni.uf,
    status_enquadramento: status,
    enquadrado_mcr_2_6_4: enquadrado,
    hipoteses_atendidas: hipoteses,
    hipoteses_atendidas_count: hipoteses.length,
    capacidade_pagamento_futura: capacidadeFutura,
    protocolo_antes_vencimento: protocoloAntes,
    protocolo_derivado_de_datas: protocoloDerivadoDeDatas,
    dias_ate_vencimento: diasAteVencimento,
    direito_subjetivo_sumula_298: direitoSubjetivo,
    resumo_sumula_298: resumoSumula,
    contexto_climatico: contextoClimatico,
    simulacao_alongada: simulacaoAlongada,
    comparativo_inadimplencia: comparativoInadimplencia,
    nota_extraordinaria_2026: notaExtraordinaria,
    checklist_documental: checklistDocumental,
    alertas,
    citacoes: [
      {
        norma: "Lei nº 4.829/1965 e MCR 2-6-4",
        dispositivo: "Prorrogação / alongamento de dívida rural",
        url_oficial: "https://www.planalto.gov.br/ccivil_03/leis/l4829.htm",
        resumo:
          "Assegura a prorrogação do reembolso quando comprovada dificuldade temporária de comercialização, frustração de safra ou ocorrência prejudicial ao desenvolvimento da exploração, com capacidade futura de pagamento.",
        provisional: Boolean(rp.provisional),
      },
      {
        norma: "Súmula 298 do STJ",
        dispositivo: "Direito subjetivo ao alongamento",
        url_oficial:
          "https://www.stj.jus.br/docs_internet/revista/eletronica/stj-revista-sumulas-2011_23_capSumula298.pdf",
        resumo:
          "O alongamento de dívida originada de crédito rural não constitui faculdade da instituição financeira, mas direito do devedor nos termos da lei.",
        provisional: false,
      },
      {
        norma: rp.proagro_resolucao,
        dispositivo: "Vínculo ZARC / PROAGRO (MCR Cap. 12)",
        url_oficial: "https://www3.bcb.gov.br/mcr",
        resumo:
          "Condicionantes técnicas e documentais aplicáveis à prorrogação ou renegociação de operações de custeio vinculadas ao PROAGRO.",
        provisional: false,
      },
      {
        norma: `${rp.nota_extraordinaria_lei} e ${rp.nota_extraordinaria_resolucao}`,
        dispositivo: "Linha extraordinária de composição de dívidas 2026/2027",
        url_oficial: "https://www.planalto.gov.br/ccivil_03/",
        resumo: `Medida extraordinária distinta do MCR 2-6-4 permanente, com prazo de contratação até ${prazoExtraBr} e sujeita às políticas de crédito da IF.`,
        provisional: false,
      },
    ],
    aviso_legal: AVISO_LEGAL_RENEGOCIACAO_CREDITO,
  };
}
