/**
 * Motor determinístico integrado PF vs. PJ Rural 2026/2027 (WBS 9.2).
 *
 * Orquestra diretamente os três motores oficiais já existentes (zero duplicação):
 * - calcularIrpfLcdpr / calcularIrpfAnual (IRPF Atividade Rural PF)
 * - calcularFunrural (FUNRURAL PF e PJ: comercialização vs. folha)
 * - calcularReformaRural (IBS/CBS LC nº 214/2025: corte R$ 3,6M PF e regime regular PJ)
 *
 * Aritmética 100% exata em BigInt racional (zero IEEE-754 float).
 */

import { calcularFunrural } from "./funrural.js";
import { calcularIrpfAnual, calcularIrpfLcdpr } from "./irpf-lcdpr.js";
import {
  R_CEM,
  R_DOZE,
  R_ZERO,
  fmtPctBr,
  rAdd,
  rCmp,
  rDiv,
  rFixed,
  rFormatBrl,
  rMax,
  rMin,
  rMul,
  rNeg,
  rQuantize,
  rSub,
  rToPlainString,
  rat,
  selectParamsVersion,
} from "./money.js";
import { assertNoRuralPii } from "./pii.js";
import { calcularReformaRural } from "./reforma-rural.js";

const URL_LEI_9249 = "https://www.planalto.gov.br/ccivil_03/leis/l9249.htm";
const URL_LEI_9430 = "https://www.planalto.gov.br/ccivil_03/leis/l9430.htm";
const URL_LEI_9250 = "https://www.planalto.gov.br/ccivil_03/leis/l9250.htm";
const URL_LC_214 = "https://www.planalto.gov.br/ccivil_03/leis/lcp/lcp214.htm";
const URL_LEI_8870 = "https://www.planalto.gov.br/ccivil_03/leis/l8870.htm";

export const AVISO_LEGAL_PF_VS_PJ_RURAL =
  "Resultado informativo e educacional baseado exclusivamente na legislação federal vigente, " +
  "nos parâmetros normativos anônimos e em estimativas simplificadas (custos não tributários " +
  "como honorários contábeis, escrituração digital ECD/ECF/SPED, abertura/alteração societária, " +
  "holding e planejamento sucessório ficam fora da comparação). " +
  "Não substitui orientação de contador rural, advogado tributarista, engenheiro agrônomo, " +
  "EMATER/ATER ou instituição financeira.";

const CUSTOS_OMITIDOS = [
  "IRRF/IRPF progressivo pessoal sobre o pró-labore dos sócios (a simulação contabiliza " +
    "apenas INSS individual 11%, INSS patronal 20% na folha e IRRF 10% sobre dividendos).",
  "Honorários contábeis mensais e anuais (escrituração PJ costuma ser maior que PF).",
  "Obrigações acessórias digitais (ECD, ECF, EFD-Contribuições/SPED, DCTFWeb e eSocial).",
  "Abertura, alteração contratual, certificado e-CNPJ e taxas de Junta Comercial.",
  "Planejamento sucessório, ITCMD, holding patrimonial e governança familiar.",
  "Custo de capital e eventuais restrições de acesso a linhas PRONAF/PRONAMP na PJ.",
];

const REGIMES_PRODUTO_VALIDOS = new Set(["redutor_60", "cesta_basica_zero", "aliquota_padrao"]);
const VERSOES_VALIDAS = new Set(["2026-12", "2027-01"]);

function safePct(parte, todo) {
  if (rCmp(todo, R_ZERO) <= 0) {
    return "0.00";
  }
  return rFixed(rDiv(rMul(parte, R_CEM), todo), 2);
}

function quantBrl(value) {
  return rQuantize(value, 2);
}

function parseNonNegBrl(raw, label) {
  const val = raw === null || raw === undefined || raw === "" ? R_ZERO : rat(raw);
  if (rCmp(val, R_ZERO) < 0) {
    throw new Error(`${label} deve ser >= 0.`);
  }
  return quantBrl(val);
}

function parseOptPct(raw, label, minVal = "0", maxVal = "100") {
  if (raw === null || raw === undefined || raw === "") {
    return null;
  }
  const val = rat(raw);
  if (rCmp(val, rat(minVal)) < 0 || rCmp(val, rat(maxVal)) > 0) {
    throw new Error(`${label} deve estar entre ${minVal} e ${maxVal}.`);
  }
  return rToPlainString(val);
}

function parseStrictInt(raw, fallback, minVal, maxVal, label) {
  if (raw === null || raw === undefined || raw === "") {
    return fallback;
  }
  if (typeof raw === "boolean") {
    throw new Error(`${label} não aceita booleano.`);
  }
  const parsed = typeof raw === "number" ? raw : Number.parseInt(String(raw).trim(), 10);
  if (!Number.isInteger(parsed) || parsed < minVal || parsed > maxVal) {
    throw new Error(`${label} deve ser inteiro entre ${minVal} e ${maxVal}.`);
  }
  if (typeof raw === "string" && !/^\d+$/.test(raw.trim())) {
    throw new Error(`${label} deve ser inteiro válido.`);
  }
  return parsed;
}

function calcularIrpjCsll(baseIrpj, baseCsll, pjp) {
  const bIrpj = rMax(R_ZERO, quantBrl(baseIrpj));
  const bCsll = rMax(R_ZERO, quantBrl(baseCsll));
  const irpjBasico = quantBrl(rDiv(rMul(bIrpj, rat(pjp.irpj_aliquota_pct)), R_CEM));
  const limiteAdic = quantBrl(rat(pjp.irpj_adicional_limite_anual));
  const excedenteAdic = rMax(R_ZERO, rSub(bIrpj, limiteAdic));
  const irpjAdicional = quantBrl(rDiv(rMul(excedenteAdic, rat(pjp.irpj_adicional_pct)), R_CEM));
  const irpjTotal = rAdd(irpjBasico, irpjAdicional);
  const csll = quantBrl(rDiv(rMul(bCsll, rat(pjp.csll_aliquota_pct)), R_CEM));
  return { irpjBasico, irpjAdicional, irpjTotal, csll };
}

function calcularDividendos(
  lucroDistribuivelAnual,
  numSocios,
  proLaboreAnualPorSocio,
  outrasRendasPfAnuais,
  distribuirMensalmente,
  pjp,
) {
  const lucro = rMax(R_ZERO, quantBrl(lucroDistribuivelAnual));
  const limiteMensal = quantBrl(rat(pjp.dividendo_isencao_mensal_brl));
  const limiteIrpfm = quantBrl(rat(pjp.irpfm_limite_anual_brl));
  const sociosRat = rat(numSocios);

  if (!distribuirMensalmente || rCmp(lucro, R_ZERO) <= 0) {
    const rendaSocio = quantBrl(rAdd(proLaboreAnualPorSocio, outrasRendasPfAnuais));
    return {
      distribuicao_mensal_ativa: distribuirMensalmente,
      lucro_distribuivel_anual_brl: rFixed(lucro, 2),
      dividendo_anual_por_socio_brl: "0.00",
      dividendo_mensal_por_socio_brl: "0.00",
      limite_isencao_mensal_brl: rFixed(limiteMensal, 2),
      irrf_incide: false,
      irrf_mensal_por_socio_brl: "0.00",
      irrf_anual_total_brl: "0.00",
      irrfAnualTotalRat: R_ZERO,
      renda_anual_estimada_por_socio_brl: rFixed(rendaSocio, 2),
      alerta_irpfm_anual: rCmp(rendaSocio, limiteIrpfm) > 0,
    };
  }

  const dividendoAnualSocio = quantBrl(rDiv(lucro, sociosRat));
  const dividendoMensalSocio = quantBrl(rDiv(lucro, rMul(sociosRat, R_DOZE)));
  const irrfIncide = rCmp(dividendoMensalSocio, limiteMensal) > 0;
  let irrfMensalSocio = R_ZERO;
  let irrfAnualTotal = R_ZERO;
  if (irrfIncide) {
    irrfMensalSocio = quantBrl(
      rDiv(rMul(dividendoMensalSocio, rat(pjp.dividendo_irrf_aliquota_pct)), R_CEM),
    );
    irrfAnualTotal = quantBrl(rMul(rMul(irrfMensalSocio, sociosRat), R_DOZE));
  }

  const rendaSocio = quantBrl(
    rAdd(rAdd(dividendoAnualSocio, proLaboreAnualPorSocio), outrasRendasPfAnuais),
  );
  const alertaIrpfm =
    rCmp(dividendoAnualSocio, limiteIrpfm) > 0 || rCmp(rendaSocio, limiteIrpfm) > 0;

  return {
    distribuicao_mensal_ativa: true,
    lucro_distribuivel_anual_brl: rFixed(lucro, 2),
    dividendo_anual_por_socio_brl: rFixed(dividendoAnualSocio, 2),
    dividendo_mensal_por_socio_brl: rFixed(dividendoMensalSocio, 2),
    limite_isencao_mensal_brl: rFixed(limiteMensal, 2),
    irrf_incide: irrfIncide,
    irrf_mensal_por_socio_brl: rFixed(irrfMensalSocio, 2),
    irrf_anual_total_brl: rFixed(irrfAnualTotal, 2),
    irrfAnualTotalRat: irrfAnualTotal,
    renda_anual_estimada_por_socio_brl: rFixed(rendaSocio, 2),
    alerta_irpfm_anual: alertaIrpfm,
  };
}

function stripInternalDividendFields(div) {
  const { irrfAnualTotalRat: _ignored, ...publicDiv } = div;
  return publicDiv;
}

function calcularPontoEquilibrioLpLr({
  receita,
  custosOperacionaisTotais,
  basePresumidaIrpj,
  basePresumidaCsll,
  irpjTotalLp,
  csllLp,
  consumoLp,
  consumoLr,
  consumoLrDedutivelBase,
  funruralPjMelhor,
  inssPatronalProLabore,
  pjp,
}) {
  const lucroOperacional = rSub(receita, custosOperacionaisTotais);
  const margemAtual = safePct(lucroOperacional, receita);
  const presuncaoIrpjPond = safePct(basePresumidaIrpj, receita);
  const presuncaoCsllPond = safePct(basePresumidaCsll, receita);

  if (rCmp(receita, R_ZERO) <= 0) {
    return {
      margem_operacional_atual_pct: "0.00",
      presuncao_irpj_ponderada_pct: "0.00",
      presuncao_csll_ponderada_pct: "0.00",
      margem_equilibrio_aproximada_pct: null,
      lucro_tributavel_equilibrio_brl: null,
      nota: "Informe receita bruta anual maior que zero para estimar o ponto de equilíbrio.",
    };
  }

  const tAlvo = rSub(rAdd(rAdd(irpjTotalLp, csllLp), consumoLp), consumoLr);
  if (rCmp(tAlvo, R_ZERO) <= 0) {
    return {
      margem_operacional_atual_pct: margemAtual,
      presuncao_irpj_ponderada_pct: presuncaoIrpjPond,
      presuncao_csll_ponderada_pct: presuncaoCsllPond,
      margem_equilibrio_aproximada_pct: null,
      lucro_tributavel_equilibrio_brl: null,
      nota:
        "Na estrutura de tributos sobre consumo atual, o diferencial de PIS/COFINS " +
        "supera o IRPJ+CSLL do Lucro Presumido; o Lucro Real exige mais créditos sobre " +
        "insumos ou enquadramento em alíquota zero/reforma para empatar.",
    };
  }

  const limiteAdic = quantBrl(rat(pjp.irpj_adicional_limite_anual));
  const r1 = rDiv(rAdd(rat(pjp.irpj_aliquota_pct), rat(pjp.csll_aliquota_pct)), R_CEM);
  const r2 = rDiv(
    rAdd(
      rAdd(rat(pjp.irpj_aliquota_pct), rat(pjp.irpj_adicional_pct)),
      rat(pjp.csll_aliquota_pct),
    ),
    R_CEM,
  );
  const t240 = rMul(limiteAdic, r1);
  const lEqExact =
    rCmp(tAlvo, t240) <= 0 ? rDiv(tAlvo, r1) : rAdd(limiteAdic, rDiv(rSub(tAlvo, t240), r2));
  const lEqBrl = rFixed(lEqExact, 2);
  const deducoesExtras = rAdd(
    rAdd(funruralPjMelhor, inssPatronalProLabore),
    consumoLrDedutivelBase,
  );
  const margemEqPct = rFixed(rDiv(rMul(rAdd(lEqExact, deducoesExtras), R_CEM), receita), 2);

  return {
    margem_operacional_atual_pct: margemAtual,
    presuncao_irpj_ponderada_pct: presuncaoIrpjPond,
    presuncao_csll_ponderada_pct: presuncaoCsllPond,
    margem_equilibrio_aproximada_pct: margemEqPct,
    lucro_tributavel_equilibrio_brl: lEqBrl,
    nota:
      "Margem operacional aproximada (receita - despesas - folha - pró-labore) / receita " +
      "em que a carga PJ (IRPJ + CSLL + consumo) do Lucro Real iguala a do Lucro " +
      `Presumido: ${fmtPctBr(margemEqPct)}% (antes do efeito pessoal de IRRF sobre ` +
      "dividendos). Abaixo dessa margem o Lucro Real tende a pagar menos; acima, o Lucro " +
      "Presumido tende a ser mais econômico.",
  };
}

function buildCitations(params, emReforma) {
  const pjp = params.pj_rural;
  const rp = params.reforma_rural;
  const citacoes = [
    {
      norma: "Lei nº 9.249/1995",
      dispositivo: "Arts. 15 e 20 (bases de presunção rural e adicional IRPJ)",
      url_oficial: URL_LEI_9249,
      resumo:
        "Base de presunção padrão da atividade rural " +
        `(${fmtPctBr(pjp.presuncao_irpj_base_pct)}% IRPJ e ${fmtPctBr(pjp.presuncao_csll_base_pct)}% CSLL), ` +
        `IRPJ de ${fmtPctBr(pjp.irpj_aliquota_pct)}% + adicional de ` +
        `${fmtPctBr(pjp.irpj_adicional_pct)}% acima de ${rFormatBrl(rat(pjp.irpj_adicional_limite_anual))}/ano ` +
        `e CSLL de ${fmtPctBr(pjp.csll_aliquota_pct)}%.`,
      provisional: false,
    },
    {
      norma: "Lei nº 9.430/1996",
      dispositivo: "Regimes Lucro Presumido e Lucro Real",
      url_oficial: URL_LEI_9430,
      resumo: "Disciplina apuração trimestral/anual de IRPJ e CSLL para pessoas jurídicas.",
      provisional: false,
    },
    {
      norma: "LC nº 224/2025",
      dispositivo: "Majoração +10% sobre presunção excedente a R$ 5.000.000,00/ano",
      url_oficial: null,
      resumo: pjp.nota_lc224_judicializacao,
      provisional: false,
    },
    {
      norma: "Lei nº 15.270/2025",
      dispositivo: "Art. 6º-A da Lei nº 9.250/1995 (dividendos e IRPFM)",
      url_oficial: URL_LEI_9250,
      resumo:
        `Retenção na fonte de ${fmtPctBr(pjp.dividendo_irrf_aliquota_pct)}% sobre o TOTAL de ` +
        `dividendos mensais pagos por sócio quando superiores a ${rFormatBrl(rat(pjp.dividendo_isencao_mensal_brl))}/mês, ` +
        `e alerta de IRPFM acima de ${rFormatBrl(rat(pjp.irpfm_limite_anual_brl))}/ano.`,
      provisional: false,
    },
    {
      norma: "Lei nº 8.212/1991 e Lei nº 8.870/1994",
      dispositivo: "FUNRURAL PF/PJ e contribuição previdenciária sobre pró-labore",
      url_oficial: URL_LEI_8870,
      resumo:
        `INSS individual do sócio (${fmtPctBr(pjp.inss_pro_labore_individual_pct)}% até o teto ` +
        `RGPS ${rFormatBrl(rat(pjp.inss_teto_brl))}) e patronal ` +
        `(${fmtPctBr(pjp.inss_patronal_pro_labore_pct)}%) quando a PJ opta pela folha.`,
      provisional: Boolean(pjp.provisional),
    },
  ];
  if (emReforma) {
    citacoes.push({
      norma: "LC nº 214/2025",
      dispositivo: "Arts. 164 a 168 (IBS/CBS no campo)",
      url_oficial: URL_LC_214,
      resumo:
        `Faixa de não contribuinte PF abaixo de ${rFormatBrl(rat(rp.limite_nao_contribuinte_anual))}/ano ` +
        "e regime regular de CBS/IBS para contribuintes PJ a partir da transição 2027.",
      provisional: Boolean(rp.provisional),
    });
  }
  return citacoes;
}

/**
 * Compara PF Rural (melhor regime), PJ Lucro Presumido e PJ Lucro Real Simplificado.
 */
export function compararPfVsPjRural(input, paramsPayload, versionOrDate = null) {
  assertNoRuralPii(input);

  const versao = versionOrDate ?? input.versao_normativa ?? "2027-01";
  if (!VERSOES_VALIDAS.has(String(versao)) && !/^\d{4}-\d{2}-\d{2}$/.test(String(versao))) {
    throw new Error(`Versão normativa inválida: '${versao}'.`);
  }
  const params = selectParamsVersion(paramsPayload, versao);
  const pjp = params.pj_rural;
  const rp = params.reforma_rural;
  if (!pjp) {
    throw new Error(`Parâmetros [pj_rural] ausentes na versão '${params.meta.version}'.`);
  }

  const regimeProduto = String(input.regime_produto_reforma ?? "redutor_60");
  if (!REGIMES_PRODUTO_VALIDOS.has(regimeProduto)) {
    throw new Error(`regime_produto_reforma inválido: '${regimeProduto}'.`);
  }

  const receita = parseNonNegBrl(input.receita_bruta_anual_brl, "receita_bruta_anual_brl");
  const despesasOperacionais = parseNonNegBrl(
    input.despesas_dedutiveis_anual_brl,
    "despesas_dedutiveis_anual_brl",
  );
  const folhaEmpregados = parseNonNegBrl(input.folha_salarial_anual_brl, "folha_salarial_anual_brl");
  const insumos = parseNonNegBrl(
    input.insumos_creditaveis_anual_brl,
    "insumos_creditaveis_anual_brl",
  );
  const outrasRendasPf = parseNonNegBrl(
    input.outras_rendas_pf_anuais_brl,
    "outras_rendas_pf_anuais_brl",
  );
  const prejuizoAnterior = parseNonNegBrl(
    input.prejuizo_acumulado_anterior_brl,
    "prejuizo_acumulado_anterior_brl",
  );
  const numSocios = parseStrictInt(input.num_socios, 1, 1, 50, "num_socios");
  const proLaboreMensalSocio = parseNonNegBrl(
    input.pro_labore_mensal_por_socio_brl,
    "pro_labore_mensal_por_socio_brl",
  );
  const aliquotaZeroPisCofins = Boolean(input.aliquota_zero_pis_cofins);
  let distribuirMensalmente = true;
  if (input.distribuir_lucros_mensalmente !== undefined && input.distribuir_lucros_mensalmente !== null) {
    if (typeof input.distribuir_lucros_mensalmente !== "boolean") {
      throw new Error("distribuir_lucros_mensalmente deve ser booleano (true ou false).");
    }
    distribuirMensalmente = input.distribuir_lucros_mensalmente;
  }

  const ratFolhaStr = parseOptPct(input.rat_folha_pct, "rat_folha_pct", "0", "3");
  const fapStr = parseOptPct(input.fap, "fap", "0.5", "2.0");
  const pctJanFevStr = parseOptPct(
    input.percentual_receita_jan_fev_pct,
    "percentual_receita_jan_fev_pct",
    "0",
    "100",
  );
  const aliqInsumosStr = parseOptPct(
    input.aliquota_media_insumos_pct,
    "aliquota_media_insumos_pct",
    "0",
    "100",
  );

  const metaYear = Number.parseInt(String(params.meta.effective_from).slice(0, 4), 10);
  const anoFunrural = metaYear >= 2027 ? 2027 : 2026;
  const emReforma = Boolean(pjp.substitui_pis_cofins_por_cbs_ibs);

  const sociosRat = rat(numSocios);
  const proLaboreAnualSocio = quantBrl(rMul(proLaboreMensalSocio, R_DOZE));
  const proLaboreAnualTotal = quantBrl(rMul(proLaboreAnualSocio, sociosRat));

  const receitaStr = rFixed(receita, 2);
  const folhaStr = rFixed(folhaEmpregados, 2);
  const insumosStr = rFixed(insumos, 2);

  const alertas = [];

  // ------------------------------------------------------------------
  // 1. Orquestração: CENÁRIO PF RURAL (melhor regime)
  // ------------------------------------------------------------------
  const funruralPf = calcularFunrural(
    {
      perfil: "pf_contribuinte_individual",
      receita_bruta_anual_brl: receitaStr,
      percentual_receita_jan_fev_pct: pctJanFevStr,
      folha_salarial_anual_brl: folhaStr,
      rat_folha_pct: ratFolhaStr,
      fap: fapStr,
      ano_referencia: anoFunrural,
    },
    paramsPayload,
    params.meta.version,
  );
  const funruralPfMelhor = rMin(
    rat(funruralPf.comercializacao_total_brl),
    rat(funruralPf.folha_total_brl),
  );

  // IN SRF nº 83/2001: FUNRURAL/SENAR pago é dedutível no Resultado Real PF,
  // garantindo simetria com a dedução de FUNRURAL PJ no Lucro Real.
  const despesasTotaisPf = rAdd(rAdd(despesasOperacionais, folhaEmpregados), funruralPfMelhor);
  const irpfRes = calcularIrpfLcdpr(
    {
      receita_bruta_anual: receitaStr,
      despesas_custeio_investimento: rFixed(despesasTotaisPf, 2),
      prejuizo_acumulado_anterior: rFixed(prejuizoAnterior, 2),
      outras_rendas_tributaveis_anuais: rFixed(outrasRendasPf, 2),
      exploracao_em_parceria_ou_condominio: false,
      percentual_participacao_pct: "100.00",
      versao_normativa: params.meta.version,
    },
    paramsPayload,
    params.meta.version,
  );

  let irpfRealMarginal;
  let irpfArbMarginal;
  if (rCmp(outrasRendasPf, R_ZERO) > 0) {
    const baseOutras = rat(
      calcularIrpfAnual(outrasRendasPf, params.irpf_rural).imposto_devido_brl,
    );
    irpfRealMarginal = rMax(R_ZERO, rSub(rat(irpfRes.irpf_real.imposto_devido_brl), baseOutras));
    irpfArbMarginal = rMax(
      R_ZERO,
      rSub(rat(irpfRes.irpf_arbitrado.imposto_devido_brl), baseOutras),
    );
  } else {
    irpfRealMarginal = rat(irpfRes.irpf_real.imposto_devido_brl);
    irpfArbMarginal = rat(irpfRes.irpf_arbitrado.imposto_devido_brl);
  }
  const irpfPfMelhor = rMin(irpfRealMarginal, irpfArbMarginal);

  const limiteNaoContribPf = quantBrl(rat(rp.limite_nao_contribuinte_anual));
  let ibsCbsPf = R_ZERO;
  let ibsCbsPfCredito = R_ZERO;
  let enquadramentoReformaPf = "nao_vigente_2026";
  if (emReforma) {
    const reformaPf = calcularReformaRural(
      {
        tipo_pessoa: "pf",
        receita_bruta_anual_brl: receitaStr,
        produtor_integrado: false,
        optar_regime_regular: false,
        regime_produto: regimeProduto,
        insumos_tributados_anual_brl: insumosStr,
        aliquota_media_insumos_pct: aliqInsumosStr,
      },
      paramsPayload,
      params.meta.version,
    );
    enquadramentoReformaPf = reformaPf.enquadramento;
    if (reformaPf.enquadramento === "nao_contribuinte") {
      ibsCbsPf = R_ZERO;
      ibsCbsPfCredito = R_ZERO;
      alertas.push(
        `PF Rural em ${params.meta.version}: receita abaixo de ` +
          `${rFormatBrl(limiteNaoContribPf)}/ano mantém condição de não contribuinte ` +
          "IBS/CBS (R$ 0,00 direto; LC nº 214/2025, art. 164). Avalie eventual opção " +
          "voluntária caso possua alto volume de créditos sobre insumos.",
      );
    } else {
      ibsCbsPf = rat(reformaPf.imposto_liquido_a_recolher_regular_brl);
      ibsCbsPfCredito = rat(reformaPf.credito_acumulado_regular_brl);
    }
  }

  const cargaPf = rAdd(rAdd(irpfPfMelhor, funruralPfMelhor), ibsCbsPf);
  const lucroLiqPf = rSub(rSub(rSub(receita, despesasOperacionais), folhaEmpregados), cargaPf);

  const cenarioPf = {
    regime: "pf",
    nome: "PF Rural (melhor regime)",
    opcao_irpf: irpfRes.opcao_mais_vantajosa,
    irpf_real_marginal_brl: rFixed(irpfRealMarginal, 2),
    irpf_arbitrado_marginal_brl: rFixed(irpfArbMarginal, 2),
    irpf_rural_melhor_brl: rFixed(irpfPfMelhor, 2),
    lcdpr_obrigatorio: Boolean(irpfRes.lcdpr_obrigatorio),
    opcao_funrural: funruralPf.opcao_mais_economica,
    funrural_comercializacao_brl: funruralPf.comercializacao_total_brl,
    funrural_folha_brl: funruralPf.folha_total_brl,
    funrural_melhor_brl: rFixed(funruralPfMelhor, 2),
    ibs_cbs_pf_brl: rFixed(ibsCbsPf, 2),
    ibs_cbs_credito_acumulado_brl: rFixed(ibsCbsPfCredito, 2),
    enquadramento_reforma_pf: enquadramentoReformaPf,
    carga_total_brl: rFixed(cargaPf, 2),
    aliquota_efetiva_pct: safePct(cargaPf, receita),
    lucro_liquido_estimado_brl: rFixed(lucroLiqPf, 2),
  };

  // ------------------------------------------------------------------
  // 2. Orquestração: FUNRURAL PJ + Pró-labore / INSS (zero dupla contagem)
  // ------------------------------------------------------------------
  const funruralPj = calcularFunrural(
    {
      perfil: "pj_rural",
      receita_bruta_anual_brl: receitaStr,
      percentual_receita_jan_fev_pct: pctJanFevStr,
      folha_salarial_anual_brl: folhaStr,
      rat_folha_pct: ratFolhaStr,
      fap: fapStr,
      ano_referencia: anoFunrural,
    },
    paramsPayload,
    params.meta.version,
  );
  const funruralPjMelhor = rMin(
    rat(funruralPj.comercializacao_total_brl),
    rat(funruralPj.folha_total_brl),
  );

  const tetoRgps = quantBrl(rat(pjp.inss_teto_brl));
  const baseInssMensalSocio = rMin(proLaboreMensalSocio, tetoRgps);
  const inssIndivMensalSocio = quantBrl(
    rDiv(rMul(baseInssMensalSocio, rat(pjp.inss_pro_labore_individual_pct)), R_CEM),
  );
  const inssIndivAnualTotal = quantBrl(rMul(rMul(inssIndivMensalSocio, sociosRat), R_DOZE));

  const inssPatronalAplicavel = funruralPj.opcao_mais_economica === "folha";
  const inssPatronalProLabore =
    inssPatronalAplicavel && rCmp(proLaboreAnualTotal, R_ZERO) > 0
      ? quantBrl(rDiv(rMul(proLaboreAnualTotal, rat(pjp.inss_patronal_pro_labore_pct)), R_CEM))
      : R_ZERO;

  const proLaboreInss = {
    num_socios: numSocios,
    pro_labore_mensal_por_socio_brl: rFixed(proLaboreMensalSocio, 2),
    pro_labore_anual_total_brl: rFixed(proLaboreAnualTotal, 2),
    teto_rgps_mensal_brl: rFixed(tetoRgps, 2),
    base_inss_mensal_por_socio_brl: rFixed(baseInssMensalSocio, 2),
    inss_individual_mensal_por_socio_brl: rFixed(inssIndivMensalSocio, 2),
    inss_individual_anual_total_brl: rFixed(inssIndivAnualTotal, 2),
    inss_patronal_aplicavel: inssPatronalAplicavel,
    inss_patronal_pro_labore_anual_brl: rFixed(inssPatronalProLabore, 2),
    regra_sem_dupla_contagem:
      "folha_salarial_anual_brl informa apenas empregados (enviada ao motor calcular_funrural). " +
      "O INSS patronal de 20% sobre pró-labore (sem RAT/FAP) é apurado separadamente e uma " +
      "única vez somente quando a PJ opta pela folha; na opção comercialização, a substituição " +
      "rural cobre a cota patronal. O INSS individual de 11% (limitado ao teto RGPS) é retido " +
      "do pró-labore do sócio e não é somado duas vezes como despesa operacional.",
  };

  // ------------------------------------------------------------------
  // 3. Orquestração: Consumo PJ (CBS/IBS em 2027 ou PIS/COFINS em 2026)
  // ------------------------------------------------------------------
  const perdaIsencaoPf36m = emReforma && rCmp(receita, limiteNaoContribPf) < 0;
  let consumoLp = R_ZERO;
  let consumoLpCred = R_ZERO;
  let consumoLpDesc = "";
  let consumoLr = R_ZERO;
  let consumoLrCred = R_ZERO;
  let consumoLrDedutivelBase = R_ZERO;
  let consumoLrDesc = "";

  if (emReforma) {
    const reformaPj = calcularReformaRural(
      {
        tipo_pessoa: "pj",
        receita_bruta_anual_brl: receitaStr,
        produtor_integrado: false,
        optar_regime_regular: true,
        regime_produto: regimeProduto,
        insumos_tributados_anual_brl: insumosStr,
        aliquota_media_insumos_pct: aliqInsumosStr,
      },
      paramsPayload,
      params.meta.version,
    );
    consumoLp = rat(reformaPj.imposto_liquido_a_recolher_regular_brl);
    consumoLpCred = rat(reformaPj.credito_acumulado_regular_brl);
    consumoLpDesc = "CBS/IBS líquido (regime regular PJ contribuinte — 2027)";

    consumoLr = consumoLp;
    consumoLrCred = consumoLpCred;
    consumoLrDedutivelBase = R_ZERO;
    consumoLrDesc = "CBS/IBS líquido (não cumulativo, fora da base do Lucro Real — 2027)";

    if (perdaIsencaoPf36m) {
      alertas.push(
        "PERDA DA FAIXA NÃO CONTRIBUINTE PF (LC nº 214/2025, art. 164): com receita " +
          `abaixo de ${rFormatBrl(limiteNaoContribPf)}/ano, a PF permanece fora da ` +
          "cobrança direta de CBS/IBS, enquanto este comparativo projeta a PJ no regime " +
          "regular contribuinte.",
      );
    }
  } else if (aliquotaZeroPisCofins) {
    consumoLp = R_ZERO;
    consumoLpCred = R_ZERO;
    consumoLpDesc = "PIS/COFINS cumulativo (alíquota zero/exportação/cesta básica)";
    consumoLr = R_ZERO;
    consumoLrCred = R_ZERO;
    consumoLrDedutivelBase = R_ZERO;
    consumoLrDesc = "PIS/COFINS não cumulativo (alíquota zero/exportação/cesta básica)";
  } else {
    const aliqCumul = rAdd(rat(pjp.pis_cumulativo_pct), rat(pjp.cofins_cumulativo_pct));
    consumoLp = quantBrl(rDiv(rMul(receita, aliqCumul), R_CEM));
    consumoLpCred = R_ZERO;
    consumoLpDesc =
      `PIS/COFINS cumulativo (${fmtPctBr(pjp.pis_cumulativo_pct)}% + ` +
      `${fmtPctBr(pjp.cofins_cumulativo_pct)}% = ${fmtPctBr(aliqCumul)}%)`;

    const aliqNc = rAdd(rat(pjp.pis_nao_cumulativo_pct), rat(pjp.cofins_nao_cumulativo_pct));
    const debitoNc = quantBrl(rDiv(rMul(receita, aliqNc), R_CEM));
    const creditoNc = quantBrl(rDiv(rMul(insumos, aliqNc), R_CEM));
    const saldoNc = rSub(debitoNc, creditoNc);
    consumoLr = rMax(R_ZERO, saldoNc);
    consumoLrCred = rMax(R_ZERO, rNeg(saldoNc));
    consumoLrDedutivelBase = consumoLr;
    consumoLrDesc =
      `PIS/COFINS não cumulativo líquido simplificado (${fmtPctBr(aliqNc)}% sobre ` +
      "receita - créditos sobre insumos creditáveis)";
  }

  // ------------------------------------------------------------------
  // 4. PJ Rural — LUCRO PRESUMIDO (LC nº 224/2025 somente no excedente)
  // ------------------------------------------------------------------
  const limiteLc224 = quantBrl(rat(pjp.lc224_limite_receita_anual));
  const receitaBaseLc224 = rMin(receita, limiteLc224);
  const receitaExcLc224 = rMax(R_ZERO, rSub(receita, limiteLc224));

  const pctIrpjExc = rMul(
    rat(pjp.presuncao_irpj_base_pct),
    rat(pjp.lc224_fator_majoracao_excedente),
  );
  const pctCsllExc = rMul(
    rat(pjp.presuncao_csll_base_pct),
    rat(pjp.lc224_fator_majoracao_excedente),
  );

  const basePresIrpj = quantBrl(
    rDiv(
      rAdd(
        rMul(receitaBaseLc224, rat(pjp.presuncao_irpj_base_pct)),
        rMul(receitaExcLc224, pctIrpjExc),
      ),
      R_CEM,
    ),
  );
  const basePresCsll = quantBrl(
    rDiv(
      rAdd(
        rMul(receitaBaseLc224, rat(pjp.presuncao_csll_base_pct)),
        rMul(receitaExcLc224, pctCsllExc),
      ),
      R_CEM,
    ),
  );

  const lpTax = calcularIrpjCsll(basePresIrpj, basePresCsll, pjp);
  const tributosPjLp = rAdd(
    rAdd(rAdd(rAdd(lpTax.irpjTotal, lpTax.csll), funruralPjMelhor), inssPatronalProLabore),
    consumoLp,
  );
  const custosOperacionaisTotais = rAdd(rAdd(despesasOperacionais, folhaEmpregados), proLaboreAnualTotal);
  const lucroDistribuivelLp = rMax(R_ZERO, rSub(rSub(receita, custosOperacionaisTotais), tributosPjLp));
  const divLp = calcularDividendos(
    lucroDistribuivelLp,
    numSocios,
    proLaboreAnualSocio,
    outrasRendasPf,
    distribuirMensalmente,
    pjp,
  );
  const cargaLp = rAdd(rAdd(tributosPjLp, inssIndivAnualTotal), divLp.irrfAnualTotalRat);
  const lucroLiqLp = rSub(rSub(rSub(receita, despesasOperacionais), folhaEmpregados), cargaLp);

  const cenarioLp = {
    regime: "pj_lucro_presumido",
    nome: "PJ Rural — Lucro Presumido",
    receita_faixa_base_lc224_brl: rFixed(receitaBaseLc224, 2),
    receita_excedente_lc224_brl: rFixed(receitaExcLc224, 2),
    base_irpj_brl: rFixed(basePresIrpj, 2),
    base_csll_brl: rFixed(basePresCsll, 2),
    irpj_basico_brl: rFixed(lpTax.irpjBasico, 2),
    irpj_adicional_brl: rFixed(lpTax.irpjAdicional, 2),
    irpj_total_brl: rFixed(lpTax.irpjTotal, 2),
    csll_brl: rFixed(lpTax.csll, 2),
    opcao_funrural: funruralPj.opcao_mais_economica,
    funrural_comercializacao_brl: funruralPj.comercializacao_total_brl,
    funrural_folha_brl: funruralPj.folha_total_brl,
    funrural_melhor_brl: rFixed(funruralPjMelhor, 2),
    inss_patronal_pro_labore_brl: rFixed(inssPatronalProLabore, 2),
    consumo_brl: rFixed(consumoLp, 2),
    consumo_credito_acumulado_brl: rFixed(consumoLpCred, 2),
    consumo_descricao: consumoLpDesc,
    tributos_pj_brl: rFixed(tributosPjLp, 2),
    inss_socios_individual_brl: rFixed(inssIndivAnualTotal, 2),
    dividendos: stripInternalDividendFields(divLp),
    carga_total_brl: rFixed(cargaLp, 2),
    aliquota_efetiva_pct: safePct(cargaLp, receita),
    lucro_liquido_estimado_brl: rFixed(lucroLiqLp, 2),
  };

  // ------------------------------------------------------------------
  // 5. PJ Rural — LUCRO REAL SIMPLIFICADO
  // ------------------------------------------------------------------
  const lucroTribLr = rMax(
    R_ZERO,
    rSub(
      rSub(rSub(rSub(receita, custosOperacionaisTotais), funruralPjMelhor), inssPatronalProLabore),
      consumoLrDedutivelBase,
    ),
  );
  const lrTax = calcularIrpjCsll(lucroTribLr, lucroTribLr, pjp);
  const tributosPjLr = rAdd(
    rAdd(rAdd(rAdd(lrTax.irpjTotal, lrTax.csll), funruralPjMelhor), inssPatronalProLabore),
    consumoLr,
  );
  const lucroDistribuivelLr = rMax(R_ZERO, rSub(rSub(receita, custosOperacionaisTotais), tributosPjLr));
  const divLr = calcularDividendos(
    lucroDistribuivelLr,
    numSocios,
    proLaboreAnualSocio,
    outrasRendasPf,
    distribuirMensalmente,
    pjp,
  );
  const cargaLr = rAdd(rAdd(tributosPjLr, inssIndivAnualTotal), divLr.irrfAnualTotalRat);
  const lucroLiqLr = rSub(rSub(rSub(receita, despesasOperacionais), folhaEmpregados), cargaLr);

  const cenarioLr = {
    regime: "pj_lucro_real",
    nome: "PJ Rural — Lucro Real Simplificado",
    receita_faixa_base_lc224_brl: rFixed(receitaBaseLc224, 2),
    receita_excedente_lc224_brl: rFixed(receitaExcLc224, 2),
    base_irpj_brl: rFixed(lucroTribLr, 2),
    base_csll_brl: rFixed(lucroTribLr, 2),
    irpj_basico_brl: rFixed(lrTax.irpjBasico, 2),
    irpj_adicional_brl: rFixed(lrTax.irpjAdicional, 2),
    irpj_total_brl: rFixed(lrTax.irpjTotal, 2),
    csll_brl: rFixed(lrTax.csll, 2),
    opcao_funrural: funruralPj.opcao_mais_economica,
    funrural_comercializacao_brl: funruralPj.comercializacao_total_brl,
    funrural_folha_brl: funruralPj.folha_total_brl,
    funrural_melhor_brl: rFixed(funruralPjMelhor, 2),
    inss_patronal_pro_labore_brl: rFixed(inssPatronalProLabore, 2),
    consumo_brl: rFixed(consumoLr, 2),
    consumo_credito_acumulado_brl: rFixed(consumoLrCred, 2),
    consumo_descricao: consumoLrDesc,
    tributos_pj_brl: rFixed(tributosPjLr, 2),
    inss_socios_individual_brl: rFixed(inssIndivAnualTotal, 2),
    dividendos: stripInternalDividendFields(divLr),
    carga_total_brl: rFixed(cargaLr, 2),
    aliquota_efetiva_pct: safePct(cargaLr, receita),
    lucro_liquido_estimado_brl: rFixed(lucroLiqLr, 2),
  };

  // ------------------------------------------------------------------
  // 6. Ranking Lado a Lado & Ponto de Equilíbrio LP vs. LR
  // ------------------------------------------------------------------
  const candidatos = [
    { order: 0, regime: "pf", nome: cenarioPf.nome, carga: cargaPf, aliq: cenarioPf.aliquota_efetiva_pct, lucro: lucroLiqPf },
    { order: 1, regime: "pj_lucro_presumido", nome: cenarioLp.nome, carga: cargaLp, aliq: cenarioLp.aliquota_efetiva_pct, lucro: lucroLiqLp },
    { order: 2, regime: "pj_lucro_real", nome: cenarioLr.nome, carga: cargaLr, aliq: cenarioLr.aliquota_efetiva_pct, lucro: lucroLiqLr },
  ];
  candidatos.sort((a, b) => {
    const cmp = rCmp(a.carga, b.carga);
    return cmp !== 0 ? cmp : a.order - b.order;
  });
  const vencedorCarga = candidatos[0].carga;
  const ranking = candidatos.map((item, idx) => ({
    posicao: idx + 1,
    regime: item.regime,
    nome: item.nome,
    carga_total_brl: rFixed(item.carga, 2),
    aliquota_efetiva_pct: item.aliq,
    lucro_liquido_estimado_brl: rFixed(item.lucro, 2),
    diferenca_vs_vencedor_brl: rFixed(rSub(item.carga, vencedorCarga), 2),
  }));
  const regimeVencedor = ranking[0].regime;
  const economiaVsSegundo = rSub(candidatos[1].carga, candidatos[0].carga);
  const economiaVsPf = rSub(cargaPf, candidatos[0].carga);

  const pontoEq = calcularPontoEquilibrioLpLr({
    receita,
    custosOperacionaisTotais,
    basePresumidaIrpj: basePresIrpj,
    basePresumidaCsll: basePresCsll,
    irpjTotalLp: lpTax.irpjTotal,
    csllLp: lpTax.csll,
    consumoLp,
    consumoLr,
    consumoLrDedutivelBase,
    funruralPjMelhor,
    inssPatronalProLabore,
    pjp,
  });

  // ------------------------------------------------------------------
  // 7. Alertas transparentes
  // ------------------------------------------------------------------
  const provisionalGeral = Boolean(
    pjp.provisional ||
      params.irpf_rural.provisional ||
      funruralPf.provisional ||
      funruralPj.provisional ||
      (emReforma && rp.provisional),
  );

  if (rCmp(receitaExcLc224, R_ZERO) > 0) {
    alertas.push(pjp.nota_lc224_judicializacao);
  }
  if (divLp.irrf_incide || divLr.irrf_incide) {
    alertas.push(
      "RETENÇÃO DE DIVIDENDOS (Lei nº 15.270/2025): quando o dividendo mensal por sócio " +
        `ultrapassa ${rFormatBrl(rat(pjp.dividendo_isencao_mensal_brl))}, incide IRRF de ` +
        `${fmtPctBr(pjp.dividendo_irrf_aliquota_pct)}% sobre o TOTAL distribuído naquele ` +
        "mês por sócio (e não apenas sobre o excedente).",
    );
  }
  if (divLp.alerta_irpfm_anual || divLr.alerta_irpfm_anual) {
    alertas.push(
      "ALERTA IRPFM (Lei nº 15.270/2025): a renda anual estimada por sócio supera " +
        `${rFormatBrl(rat(pjp.irpfm_limite_anual_brl))}/ano. Avalie com contador rural eventual ` +
        "apuração anual do Imposto de Renda Pessoa Física Mínimo (IRPFM).",
    );
  }
  if (provisionalGeral) {
    alertas.push(
      `Parâmetros '${params.meta.version}' [PROVISÓRIO]: projeção inclui regras ` +
        "transitórias/provisórias de 2027 (IBS/CBS sujeito ao acordo STF de 21/12/2026, " +
        "FUNRURAL mar-dez LC nº 239/2026 e teto RGPS 2027 pendente de portaria MPS/MF).",
    );
  }
  if (rCmp(proLaboreAnualTotal, R_ZERO) > 0) {
    alertas.push(
      "IRRF/IRPF SOBRE PRÓ-LABORE NÃO INCLUÍDO: o pró-labore anual informado " +
        `(${rFormatBrl(proLaboreAnualTotal)}) é deduzido da base do Lucro Real e dos ` +
        "dividendos distribuíveis, mas o IRRF/IRPF progressivo pessoal devido pelos sócios " +
        "sobre esse pró-labore não compõe a carga consolidada desta simulação.",
    );
  }
  if (inssPatronalAplicavel && rCmp(proLaboreAnualTotal, R_ZERO) > 0) {
    alertas.push(
      "Na opção pela folha do FUNRURAL PJ, o INSS patronal de " +
        `${fmtPctBr(pjp.inss_patronal_pro_labore_pct)}% sobre pró-labore ` +
        `(${rFormatBrl(inssPatronalProLabore)}/ano) foi acrescido uma única vez, sem ` +
        "dupla contagem com folha_salarial_anual_brl.",
    );
  }
  alertas.push(
    "Simetria de dedução: no Resultado Real PF, o FUNRURAL/SENAR apurado foi somado " +
      "às despesas dedutíveis (IN SRF nº 83/2001), assim como no Lucro Real PJ. Não inclua " +
      "folha, pró-labore, FUNRURAL/SENAR, INSS patronal ou tributos sobre consumo em " +
      "despesas_dedutiveis_anual_brl.",
  );
  alertas.push(
    "Estimativa simplificada: honorários contábeis, obrigações digitais (ECD/ECF/SPED), " +
      "abertura/manutenção societária e custos sucessórios/holding não estão incluídos.",
  );
  if (aliqInsumosStr === null && emReforma && rCmp(insumos, R_ZERO) > 0) {
    const fatorRem = rDiv(rSub(R_CEM, rat(rp.redutor_agro_alimentos_pct)), R_CEM);
    const aliqComb = rAdd(rat(rp.cbs_efetiva_pct), rat(rp.ibs_teste_pct));
    alertas.push(
      "Insumos na Reforma 2027: aliquota_media_insumos_pct não informada; adotada alíquota " +
        `padrão cheia (${fmtPctBr(rFixed(aliqComb, 2))}%). Para insumos com redutor agro de ` +
        `${fmtPctBr(rp.redutor_agro_alimentos_pct)}% (${fmtPctBr(rFixed(rMul(aliqComb, fatorRem), 2))}% efetivos), ` +
        "informe o percentual médio real.",
    );
  }
  if (!emReforma && !aliquotaZeroPisCofins && rCmp(insumos, R_ZERO) === 0) {
    alertas.push(
      "Em 2026-12 (Lucro Real), informe insumos_creditaveis_anual_brl para estimar créditos " +
        "de PIS/COFINS não cumulativo (9,25%) ou ative aliquota_zero_pis_cofins se aplicável.",
    );
  }

  return {
    versao_parametros: params.meta.version,
    provisional: provisionalGeral,
    em_reforma_tributaria: emReforma,
    perda_isencao_pf_3_6m: perdaIsencaoPf36m,
    limite_nao_contribuinte_pf_brl: rFixed(limiteNaoContribPf, 2),
    limite_lc224_brl: rFixed(limiteLc224, 2),
    receita_bruta_anual_brl: receitaStr,
    despesas_dedutiveis_anual_brl: rFixed(despesasOperacionais, 2),
    folha_salarial_anual_brl: folhaStr,
    insumos_creditaveis_anual_brl: insumosStr,
    pro_labore_inss: proLaboreInss,
    cenario_pf: cenarioPf,
    cenario_pj_lucro_presumido: cenarioLp,
    cenario_pj_lucro_real: cenarioLr,
    ranking,
    regime_mais_economico: regimeVencedor,
    economia_vs_segundo_brl: rFixed(economiaVsSegundo, 2),
    economia_vs_pf_brl: rFixed(economiaVsPf, 2),
    ponto_equilibrio_lp_lr: pontoEq,
    custos_omitidos: [...CUSTOS_OMITIDOS],
    nota_normativa: pjp.nota_normativa,
    alertas,
    citacoes: buildCitations(params, emReforma),
    aviso_legal: AVISO_LEGAL_PF_VS_PJ_RURAL,
  };
}
