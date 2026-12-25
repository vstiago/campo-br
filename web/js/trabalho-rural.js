/**
 * Motor determinístico trabalhista rural (Lei nº 5.889/1973 e FGTS).
 * Espelho exato de `src/campo_br/rules/trabalho_rural.py` com aritmética BigInt pura.
 */

import {
  AVISO_LEGAL_CAMPO,
  R_CEM,
  R_ZERO,
  fmtPctBr,
  rAdd,
  rCmp,
  rDiv,
  rFixed,
  rFormatBrl,
  rMul,
  rToPlainString,
  rat,
  selectParamsVersion,
} from "./money.js";

const URL_LEI_5889 = "https://www.planalto.gov.br/ccivil_03/leis/l5889.htm";
const URL_DEC_10854 = "https://www.planalto.gov.br/ccivil_03/_ato2019-2022/2021/decreto/d10854.htm";
const URL_LEI_8036 = "https://www.planalto.gov.br/ccivil_03/leis/l8036consol.htm";
const URL_CLT = "https://www.planalto.gov.br/ccivil_03/decreto-lei/del5452.htm";

const VALID_ATIVIDADES = ["lavoura", "pecuaria"];
const VALID_VERSIONS = ["2026-12", "2027-01"];
const R_DOZE = rat(12);
const R_QUATRO = rat(4);
const R_TRINTA_E_SEIS = rat(36);

function pad2(n) {
  return String(n).padStart(2, "0");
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

function assertStrictDecimal(raw, fieldName, { gtZero = false, min = null, max = null, defaultValue = undefined } = {}) {
  if (raw === undefined && defaultValue !== undefined) {
    return rat(defaultValue);
  }
  if (typeof raw === "boolean" || raw === null || raw === undefined) {
    throw new Error(`Campo '${fieldName}' é obrigatório.`);
  }
  if (typeof raw === "string" && !raw.trim()) {
    throw new Error(`Campo '${fieldName}' não pode ficar vazio.`);
  }
  const value = rat(raw);
  if (gtZero && rCmp(value, R_ZERO) <= 0) {
    throw new Error(`Campo '${fieldName}' deve ser maior que zero.`);
  }
  if (min !== null && rCmp(value, rat(min)) < 0) {
    throw new Error(`Campo '${fieldName}' deve ser maior ou igual a ${min}.`);
  }
  if (max !== null && rCmp(value, rat(max)) > 0) {
    throw new Error(`Campo '${fieldName}' deve ser menor ou igual a ${max}.`);
  }
  return value;
}

function buildCitacoes(tp) {
  return [
    {
      norma: "Lei nº 5.889/1973",
      dispositivo: "Arts. 7º, 9º e 14",
      url_oficial: URL_LEI_5889,
      resumo:
        "Define trabalho noturno rural (lavoura 21h-05h, pecuária 20h-04h), hora cheia de 60 minutos, adicional de 25%, descontos máximos sobre o salário mínimo (20% moradia e 25% alimentação) e contrato de safra.",
      provisional: Boolean(tp.provisional),
    },
    {
      norma: "Decreto nº 10.854/2021",
      dispositivo: "Disposições sobre trabalho rural",
      url_oficial: URL_DEC_10854,
      resumo: "Consolida normas infralegais trabalhistas aplicáveis ao meio rural.",
      provisional: Boolean(tp.provisional),
    },
    {
      norma: "Lei nº 8.036/1990",
      dispositivo: "Art. 15 (CF/1988, art. 7º, III)",
      url_oficial: URL_LEI_8036,
      resumo:
        "Estende o FGTS de 8% ao trabalhador rural, substituindo a indenização de 1/12 prevista originalmente no art. 14 da Lei nº 5.889/1973.",
      provisional: Boolean(tp.provisional),
    },
    {
      norma: "CLT (Decreto-Lei nº 5.452/1943)",
      dispositivo: "Art. 479 (aplicação subsidiária)",
      url_oficial: URL_CLT,
      resumo:
        "Indenização pela metade da remuneração restante em caso de rescisão antecipada sem justa causa de contrato por prazo determinado/safra.",
      provisional: false,
    },
  ];
}

/**
 * Calcula adicional noturno rural, descontos in natura sobre SM e contrato de safra.
 */
export function calcularTrabalhoRural(input, paramsPayload, versionOrDate = null) {
  const tipoAtividade = input?.tipo_atividade;
  if (!VALID_ATIVIDADES.includes(tipoAtividade)) {
    throw new Error("Campo 'tipo_atividade' deve ser 'lavoura' ou 'pecuaria'.");
  }

  const sal = assertStrictDecimal(input?.salario_base_mensal, "salário-base mensal", {
    gtZero: true,
  });
  const horas = assertStrictDecimal(input?.horas_noturnas_mes, "horas noturnas no mês", {
    min: 0,
    max: 400,
    defaultValue: "0",
  });
  const divisor = assertStrictInt(input?.divisor_horas_mes, "divisor de horas", 100, 300, 220);
  const contratoSafra = assertStrictBool(input?.contrato_safra, "contrato de safra", false);
  const mesesSafra = assertStrictInt(input?.meses_safra, "meses da safra", 0, 24, 0);
  const descMoradiaPct = assertStrictDecimal(
    input?.desconto_moradia_pct,
    "desconto de moradia (%)",
    { min: 0, max: 100, defaultValue: "0.00" },
  );
  const descAlimentacaoPct = assertStrictDecimal(
    input?.desconto_alimentacao_pct,
    "desconto de alimentação (%)",
    { min: 0, max: 100, defaultValue: "0.00" },
  );

  if (versionOrDate === null && input?.versao_normativa !== undefined && !VALID_VERSIONS.includes(input.versao_normativa)) {
    throw new Error(`Versão normativa inválida: '${input.versao_normativa}'.`);
  }
  const versaoReq = versionOrDate ?? input?.versao_normativa ?? "2027-01";
  const ver = selectParamsVersion(paramsPayload, versaoReq);
  const tp = ver.trabalho_rural;
  const sm = rat(ver.salario_minimo.valor);
  const smProv = Boolean(ver.salario_minimo.provisional);

  const janelaLabel =
    tipoAtividade === "lavoura"
      ? `${pad2(tp.lavoura_inicio_hora)}h00 às ${pad2(tp.lavoura_fim_hora)}h00`
      : `${pad2(tp.pecuaria_inicio_hora)}h00 às ${pad2(tp.pecuaria_fim_hora)}h00`;

  const divRat = rat(divisor);
  const adPct = rat(tp.adicional_noturno_pct);
  const divCem = rMul(divRat, R_CEM);

  // Multiplicação antes da divisão para zero drift intermediário.
  const valorHoraNormal = rFixed(rDiv(sal, divRat), 2);
  const valorAdicionalPorHora = rFixed(rDiv(rMul(sal, adPct), divCem), 2);
  const valorHoraNoturnaTotal = rFixed(rDiv(rMul(sal, rAdd(R_CEM, adPct)), divCem), 2);
  const totalAdicionalNoturnoMesStr = rFixed(rDiv(rMul(rMul(sal, horas), adPct), divCem), 2);
  const totalAdicionalNoturnoMes = rat(totalAdicionalNoturnoMesStr);
  const remuneracaoMensalEstimada = rFixed(rAdd(sal, totalAdicionalNoturnoMes), 2);

  // Descontos in natura sobre o salário mínimo vigente (art. 9º da Lei nº 5.889/1973).
  const maxMoradiaPct = rat(tp.desconto_max_moradia_pct);
  const maxAlimentacaoPct = rat(tp.desconto_max_alimentacao_pct);
  const tetoMoradiaValor = rFixed(rDiv(rMul(sm, maxMoradiaPct), R_CEM), 2);
  const tetoAlimentacaoValor = rFixed(rDiv(rMul(sm, maxAlimentacaoPct), R_CEM), 2);
  const descontoMoradiaValor = rFixed(rDiv(rMul(sm, descMoradiaPct), R_CEM), 2);
  const descontoAlimentacaoValor = rFixed(rDiv(rMul(sm, descAlimentacaoPct), R_CEM), 2);
  const descontoMoradiaExcede = rCmp(descMoradiaPct, maxMoradiaPct) > 0;
  const descontoAlimentacaoExcede = rCmp(descAlimentacaoPct, maxAlimentacaoPct) > 0;

  const alertas = [];
  if (smProv) {
    alertas.push(
      `O salário mínimo de referência (${rFormatBrl(sm)}) nesta versão normativa é provisório; os tetos de moradia e alimentação serão atualizados após decreto oficial.`,
    );
  }
  if (descontoMoradiaExcede) {
    alertas.push(
      `Desconto de moradia (${fmtPctBr(rToPlainString(descMoradiaPct))}% do salário mínimo) excede o limite legal de ${fmtPctBr(tp.desconto_max_moradia_pct)}% (${rFormatBrl(tetoMoradiaValor)}) previsto no art. 9º, 'a', da Lei nº 5.889/1973.`,
    );
  }
  if (descontoAlimentacaoExcede) {
    alertas.push(
      `Desconto de alimentação (${fmtPctBr(rToPlainString(descAlimentacaoPct))}% do salário mínimo) excede o limite legal de ${fmtPctBr(tp.desconto_max_alimentacao_pct)}% (${rFormatBrl(tetoAlimentacaoValor)}) previsto no art. 9º, 'b', da Lei nº 5.889/1973.`,
    );
  }

  alertas.push(
    `Os descontos de moradia e alimentação incidem sempre sobre o salário mínimo vigente (${rFormatBrl(sm)}), nunca sobre o salário contratual, e exigem autorização prévia do trabalhador (salvo moradia em caráter coletivo não descontável).`,
  );

  if (rCmp(horas, R_ZERO) > 0) {
    alertas.push(
      "Quando habitual, o adicional noturno gera reflexos em DSR (descanso semanal remunerado), 13º salário, férias + 1/3 e FGTS. Este simulador inclui o adicional na base de 13º, férias e FGTS da safra; o DSR depende do calendário mensal de dias úteis, domingos e feriados.",
    );
  }

  let estimativaSafra = null;
  if (contratoSafra && mesesSafra > 0) {
    const mesesRat = rat(mesesSafra);
    const fgtsPct = rat(tp.fgts_pct);
    const remunExata = rAdd(sal, totalAdicionalNoturnoMes);
    const fgtsMensalStr = rFixed(rDiv(rMul(remunExata, fgtsPct), R_CEM), 2);
    const fgtsTotalStr = rFixed(rDiv(rMul(rMul(remunExata, fgtsPct), mesesRat), R_CEM), 2);
    const decimoTerceiroStr = rFixed(rDiv(rMul(remunExata, mesesRat), R_DOZE), 2);
    // (remun * meses / 12) * (4 / 3) = remun * meses * 4 / 36 sem arredondar intermediário
    const feriasMaisTercoStr = rFixed(
      rDiv(rMul(rMul(remunExata, mesesRat), R_QUATRO), R_TRINTA_E_SEIS),
      2,
    );
    const totalNormalStr = rFixed(
      rAdd(rAdd(rat(fgtsTotalStr), rat(decimoTerceiroStr)), rat(feriasMaisTercoStr)),
      2,
    );

    estimativaSafra = {
      meses_safra: mesesSafra,
      remuneracao_base_mensal_brl: rFixed(remunExata, 2),
      fgts_pct: tp.fgts_pct,
      fgts_mensal_brl: fgtsMensalStr,
      fgts_total_safra_brl: fgtsTotalStr,
      decimo_terceiro_prop_brl: decimoTerceiroStr,
      ferias_mais_terco_prop_brl: feriasMaisTercoStr,
      total_estimado_rescisao_normal_brl: totalNormalStr,
      nota_multa_fgts: `No término normal do contrato de safra não há multa de 40% sobre o FGTS nem aviso prévio (saque integral liberado). Em rescisão antecipada sem justa causa por iniciativa do empregador aplica-se a indenização do art. 479 da CLT (metade da remuneração restante até o fim previsto). O FGTS de ${fmtPctBr(tp.fgts_pct)}% substitui a indenização de 1/12 do art. 14 da Lei nº 5.889/1973 (CF/1988, art. 7º, III).`,
      nota_avos:
        "Para 13º salário e férias proporcionais, a fração igual ou superior a 15 dias trabalhados no mês conta como 1/12 avo integral.",
    };
  } else if (contratoSafra && mesesSafra === 0) {
    alertas.push(
      "Contrato de safra marcado, mas duração informada é 0 mês — informe de 1 a 24 meses para estimar FGTS, 13º e férias proporcionais.",
    );
  }

  const comparativoUrbanoNota = `No trabalho rural (Lei nº 5.889/1973, art. 7º), o adicional noturno é de ${fmtPctBr(tp.adicional_noturno_pct)}% com hora cheia de ${tp.hora_noturna_minutos} minutos. Na CLT urbana o adicional é de 20%, porém a hora noturna é reduzida (52min30s), e a janela urbana é das 22h00 às 05h00.`;

  return {
    versao_parametros: ver.meta.version,
    provisional: Boolean(tp.provisional || smProv),
    salario_minimo_referencia_brl: ver.salario_minimo.valor,
    salario_minimo_provisional: smProv,
    tipo_atividade: tipoAtividade,
    janela_noturna_label: janelaLabel,
    hora_noturna_minutos: tp.hora_noturna_minutos,
    adicional_noturno_pct: tp.adicional_noturno_pct,
    divisor_horas_mes: divisor,
    horas_noturnas_mes: rToPlainString(horas),
    valor_hora_normal: valorHoraNormal,
    valor_adicional_por_hora: valorAdicionalPorHora,
    total_adicional_noturno_mes: totalAdicionalNoturnoMesStr,
    valor_hora_noturna_total: valorHoraNoturnaTotal,
    remuneracao_mensal_estimada: remuneracaoMensalEstimada,
    desconto_moradia_pct: rToPlainString(descMoradiaPct),
    desconto_moradia_valor: descontoMoradiaValor,
    desconto_moradia_limite_pct: tp.desconto_max_moradia_pct,
    teto_moradia_valor: tetoMoradiaValor,
    desconto_moradia_excede_limite: descontoMoradiaExcede,
    desconto_alimentacao_pct: rToPlainString(descAlimentacaoPct),
    desconto_alimentacao_valor: descontoAlimentacaoValor,
    desconto_alimentacao_limite_pct: tp.desconto_max_alimentacao_pct,
    teto_alimentacao_valor: tetoAlimentacaoValor,
    desconto_alimentacao_excede_limite: descontoAlimentacaoExcede,
    comparativo_urbano_nota: comparativoUrbanoNota,
    estimativa_safra: estimativaSafra,
    alertas,
    citacoes: buildCitacoes(tp),
    aviso_legal: AVISO_LEGAL_CAMPO,
  };
}
