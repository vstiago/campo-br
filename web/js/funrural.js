/**
 * Motor determinístico do comparador FUNRURAL 2026/2027 (comercialização vs. folha).
 * Espelho exato de `src/campo_br/rules/funrural.py` com aritmética BigInt pura.
 */

import {
  AVISO_LEGAL_CAMPO,
  R_CEM,
  R_DOZE,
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

const R_DOIS = rat("2");

function resolveAnoReferencia(input, params) {
  if (input.ano_referencia !== null && input.ano_referencia !== undefined && input.ano_referencia !== "") {
    return Number(input.ano_referencia);
  }
  const year = Number(String(params.meta.effective_from).slice(0, 4));
  if (year === 2026 || year === 2027) return year;
  throw new Error(`Ano da versão de parâmetros (${year}) não suportado sem ano_referencia explícito.`);
}

function selectAliquotas(perfil, fp, anoReferencia) {
  if (perfil === "segurado_especial") {
    return [fp.segurado_especial, fp.segurado_especial];
  }
  if (perfil === "pf_contribuinte_individual") {
    return anoReferencia === 2026 ? [fp.pf_jan_fev, fp.pf_jan_fev] : [fp.pf_jan_fev, fp.pf_mar_dez];
  }
  return anoReferencia === 2026 ? [fp.pj_jan_fev, fp.pj_jan_fev] : [fp.pj_jan_fev, fp.pj_mar_dez];
}

function buildCitations(perfil, aliqJanFev, aliqMarDez, fp, anoReferencia) {
  const citacoes = [];
  if (perfil === "segurado_especial") {
    citacoes.push(
      {
        norma: "Lei nº 8.212/1991",
        dispositivo: "Arts. 12, VII, e 25, I e II",
        url_oficial: "https://www.planalto.gov.br/ccivil_03/leis/l8212cons.htm",
        resumo: "Contribuição do segurado especial exclusivamente sobre a comercialização da produção rural.",
        provisional: false,
      },
      {
        norma: "Lei nº 10.256/2001",
        dispositivo: "Art. 1º",
        url_oficial: "https://www.planalto.gov.br/ccivil_03/leis/leis_2001/l10256.htm",
        resumo: "Base de cálculo e incidência sobre a comercialização da produção rural.",
        provisional: false,
      },
      {
        norma: "Lei nº 9.528/1997",
        dispositivo: "Art. 6º",
        url_oficial: "https://www.planalto.gov.br/ccivil_03/leis/l9528.htm",
        resumo: "Contribuição ao SENAR sobre a comercialização da produção rural.",
        provisional: false,
      },
    );
    return citacoes;
  }

  if (perfil === "pf_contribuinte_individual") {
    citacoes.push(
      {
        norma: "Lei nº 8.212/1991",
        dispositivo: "Arts. 22 e 25, § 13",
        url_oficial: "https://www.planalto.gov.br/ccivil_03/leis/l8212cons.htm",
        resumo: "Alíquotas da comercialização e opção anual irretratável pela folha (patronal + RAT x FAP).",
        provisional: false,
      },
      {
        norma: "Lei nº 13.606/2018",
        dispositivo: "Art. 14",
        url_oficial: "https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2018/lei/l13606.htm",
        resumo: "Opção anual irretratável pela folha de pagamento na atividade rural PF.",
        provisional: false,
      },
      {
        norma: "Lei nº 9.528/1997",
        dispositivo: "Art. 6º",
        url_oficial: "https://www.planalto.gov.br/ccivil_03/leis/l9528.htm",
        resumo: "SENAR sobre a comercialização mantido mesmo na opção pela folha.",
        provisional: false,
      },
    );
  } else {
    citacoes.push(
      {
        norma: "Lei nº 8.870/1994",
        dispositivo: "Art. 25, §§ 1º e 7º",
        url_oficial: "https://www.planalto.gov.br/ccivil_03/leis/l8870.htm",
        resumo: "Opção anual irretratável da PJ rural pela folha substitui Previdência + RAT, mantendo SENAR sobre comercialização.",
        provisional: false,
      },
      {
        norma: "Lei nº 13.606/2018",
        dispositivo: "Art. 15",
        url_oficial: "https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2018/lei/l13606.htm",
        resumo: "Incluiu § 7º no art. 25 da Lei nº 8.870/1994.",
        provisional: false,
      },
      {
        norma: "IN RFB nº 2.110/2022",
        dispositivo: "Opção anual na competência janeiro",
        url_oficial: null,
        resumo: "Formalização anual irretratável da opção pela folha na atividade rural.",
        provisional: false,
      },
    );
  }

  citacoes.push({
    norma: "LC nº 224/2025 e IN RFB nº 2.321/2026",
    dispositivo: "Majoração sobre Previdência e RAT (comercialização)",
    url_oficial: null,
    resumo: `Alíquota aplicada em 2026 e jan-fev/2027 (${fmtPctBr(aliqJanFev.total)}% no perfil).`,
    provisional: Boolean(aliqJanFev.provisional),
  });

  if (
    anoReferencia === 2027 &&
    (rCmp(rat(aliqMarDez.total), rat(aliqJanFev.total)) !== 0 || aliqMarDez.provisional)
  ) {
    citacoes.push({
      norma: "LC nº 239/2026",
      dispositivo: `Vigência prevista a partir de ${formatDateBr(fp.data_vigencia_lc239)}`,
      url_oficial: null,
      resumo: `Projeção para mar-dez/2027 (${fmtPctBr(aliqMarDez.total)}%), pendente de ato regulamentar da RFB.`,
      provisional: Boolean(aliqMarDez.provisional),
    });
  }
  return citacoes;
}

/**
 * Compara FUNRURAL sobre comercialização vs. folha com aritmética BigInt exata.
 */
export function calcularFunrural(input, paramsPayload, versionOrDate = null) {
  const params = selectParamsVersion(paramsPayload, versionOrDate);
  const fp = params.funrural;
  const perfil = input.perfil || "pf_contribuinte_individual";
  const anoReferencia = resolveAnoReferencia(input, params);
  const [aliqJanFev, aliqMarDez] = selectAliquotas(perfil, fp, anoReferencia);

  const alertas = [];
  const metaYear = Number(String(params.meta.effective_from).slice(0, 4));
  if (anoReferencia === 2027 && perfil !== "segurado_especial" && metaYear < 2027) {
    alertas.push(
      `Atenção: ano_referencia=2027 avaliado com a versão de parâmetros '${params.meta.version}' (pré-2027). Utilize '2027-01' para projetar o ano híbrido sob a LC nº 239/2026.`,
    );
  }

  const receitaTotalStr = rFixed(rat(input.receita_bruta_anual_brl ?? "0"), 2);
  const receitaTotal = rat(receitaTotalStr);

  let receitaJanFevStr;
  if (
    input.percentual_receita_jan_fev_pct === null ||
    input.percentual_receita_jan_fev_pct === undefined ||
    input.percentual_receita_jan_fev_pct === ""
  ) {
    receitaJanFevStr = rFixed(rDiv(rMul(receitaTotal, R_DOIS), R_DOZE), 2);
    if (perfil !== "segurado_especial" && anoReferencia === 2027) {
      alertas.push(
        "Distribuição linear padrão aplicada (2/12 = 16,6667% em jan-fev e 10/12 em mar-dez). Informe o percentual jan-fev para propriedades sazonais.",
      );
    }
  } else {
    receitaJanFevStr = rFixed(rDiv(rMul(receitaTotal, rat(input.percentual_receita_jan_fev_pct)), R_CEM), 2);
  }

  const receitaJanFev = rat(receitaJanFevStr);
  const receitaMarDez = rSub(receitaTotal, receitaJanFev);
  const receitaMarDezStr = rFixed(receitaMarDez, 2);

  const prevRatJanFev = rAdd(rat(aliqJanFev.prev), rat(aliqJanFev.rat));
  const prevRatMarDez = rAdd(rat(aliqMarDez.prev), rat(aliqMarDez.rat));

  const comercPrevRatJanFev = rat(rFixed(rDiv(rMul(receitaJanFev, prevRatJanFev), R_CEM), 2));
  const comercPrevRatMarDez = rat(rFixed(rDiv(rMul(receitaMarDez, prevRatMarDez), R_CEM), 2));
  const comercPrevRatTotal = rAdd(comercPrevRatJanFev, comercPrevRatMarDez);

  const comercSenarJanFev = rat(rFixed(rDiv(rMul(receitaJanFev, rat(aliqJanFev.senar)), R_CEM), 2));
  const comercSenarMarDez = rat(rFixed(rDiv(rMul(receitaMarDez, rat(aliqMarDez.senar)), R_CEM), 2));
  const comercSenarTotal = rAdd(comercSenarJanFev, comercSenarMarDez);

  const comercTotal = rAdd(comercPrevRatTotal, comercSenarTotal);
  const aliqEfetivaComerc =
    rCmp(receitaTotal, R_ZERO) === 0
      ? "0.0000"
      : rFixed(rDiv(rMul(comercTotal, R_CEM), receitaTotal), 4);

  const aliqMarDezProvisoria = Boolean(aliqMarDez.provisional);
  const provisional = Boolean(aliqJanFev.provisional || aliqMarDez.provisional);

  if (perfil === "segurado_especial") {
    alertas.push(
      `Segurado especial não é elegível à opção pela folha: recolhe exclusivamente sobre a comercialização (${fmtPctBr(aliqJanFev.total)}% fixo).`,
    );
    const folhaInput = rat(input.folha_salarial_anual_brl ?? "0");
    if (rCmp(folhaInput, R_ZERO) > 0) {
      alertas.push(
        "Empregados permanentes descaracterizam o Segurado Especial; apenas mão de obra eventual até 120 pessoas-dia/ano é tolerada (Lei nº 8.212/1991, art. 12, § 8º, III).",
      );
    }
    return {
      versao_parametros: params.meta.version,
      provisional,
      ano_referencia: anoReferencia,
      perfil,
      receita_jan_fev_brl: receitaJanFevStr,
      receita_mar_dez_brl: receitaMarDezStr,
      aliquota_jan_fev_pct: aliqJanFev.total,
      aliquota_mar_dez_pct: aliqMarDez.total,
      aliquota_efetiva_comercializacao_pct: aliqEfetivaComerc,
      comercializacao_prev_rat_brl: rFixed(comercPrevRatTotal, 2),
      comercializacao_senar_brl: rFixed(comercSenarTotal, 2),
      comercializacao_total_brl: rFixed(comercTotal, 2),
      folha_elegivel_opcao: false,
      folha_aliquota_patronal_rat_fap_pct: "0.0000",
      folha_prev_rat_brl: "0.00",
      folha_senar_sobre_comercializacao_brl: "0.00",
      folha_total_brl: "0.00",
      ponto_equilibrio_folha_brl: null,
      ponto_equilibrio_folha_pct_receita: null,
      opcao_mais_economica: "nao_aplicavel",
      economia_anual_brl: "0.00",
      prazo_opcao: null,
      aliquota_mar_dez_provisoria: aliqMarDezProvisoria,
      alertas,
      citacoes: buildCitations(perfil, aliqJanFev, aliqMarDez, fp, anoReferencia),
      aviso_legal: AVISO_LEGAL_CAMPO,
    };
  }

  const folhaTotalInput = rat(rFixed(rat(input.folha_salarial_anual_brl ?? "0"), 2));
  const ratPct =
    input.rat_folha_pct === null || input.rat_folha_pct === undefined || input.rat_folha_pct === ""
      ? rat(fp.rat_padrao_pct)
      : rat(input.rat_folha_pct);
  const fapVal =
    input.fap === null || input.fap === undefined || input.fap === ""
      ? rat(fp.fap_padrao)
      : rat(input.fap);

  const folhaPctExact = rAdd(rat(fp.folha_patronal_pct), rMul(ratPct, fapVal));
  const folhaAliqStr = rFixed(folhaPctExact, 4);
  const taxaFolhaComparada = rDiv(folhaPctExact, R_CEM);
  const folhaPrevRat = rat(rFixed(rMul(folhaTotalInput, taxaFolhaComparada), 2));
  const folhaSenar = comercSenarTotal;
  const folhaTotal = rAdd(folhaPrevRat, folhaSenar);

  const senarLabel =
    aliqJanFev.senar === aliqMarDez.senar
      ? `${fmtPctBr(aliqJanFev.senar)}%`
      : `${fmtPctBr(aliqJanFev.senar)}% em jan-fev e ${fmtPctBr(aliqMarDez.senar)}% em mar-dez`;

  if (perfil === "pf_contribuinte_individual") {
    alertas.push(
      `Para produtor rural PF, o SENAR (${senarLabel} sobre a receita bruta) permanece devido mesmo na opção pela folha (Lei nº 9.528/1997, art. 6º); o ponto de equilíbrio compara apenas Previdência + RAT.`,
    );
  } else {
    alertas.push(
      `Para PJ rural, o SENAR (${senarLabel} sobre a receita bruta) permanece devido mesmo na opção pela folha (Lei nº 8.870/1994, art. 25, § 7º; IN RFB nº 2.110/2022).`,
    );
  }

  let peBrl = null;
  let pePctReceita = null;
  if (rCmp(taxaFolhaComparada, R_ZERO) > 0) {
    const peStr = rFixed(rDiv(comercPrevRatTotal, taxaFolhaComparada), 2);
    peBrl = peStr;
    pePctReceita =
      rCmp(receitaTotal, R_ZERO) === 0
        ? null
        : rFixed(rDiv(rMul(rat(peStr), R_CEM), receitaTotal), 4);
  } else {
    alertas.push("Ponto de equilíbrio não calculado porque a alíquota sobre a folha é 0,00%.");
  }

  let opcaoMaisEconomica;
  let economiaAnual;
  const cmp = rCmp(folhaTotal, comercTotal);
  if (cmp < 0) {
    opcaoMaisEconomica = "folha";
    economiaAnual = rSub(comercTotal, folhaTotal);
  } else if (cmp > 0) {
    opcaoMaisEconomica = "comercializacao";
    economiaAnual = rSub(folhaTotal, comercTotal);
  } else {
    opcaoMaisEconomica = "empate";
    economiaAnual = R_ZERO;
  }

  alertas.push(
    "FGTS e descontos previdenciários/fiscais retidos dos empregados ficam fora desta comparação por serem custos comuns a ambos os regimes.",
  );

  let prazoOpcao = null;
  if (anoReferencia === 2027) {
    const prazoStr = formatDateBr(fp.prazo_opcao_janeiro_2027);
    const baseOpcao =
      perfil === "pf_contribuinte_individual"
        ? 'Lei nº 8.212/1991, art. 25, § 13, e art. 30, I, "b"; Lei nº 13.606/2018; IN RFB nº 2.110/2022'
        : 'Lei nº 8.870/1994, art. 25, § 7º; Lei nº 8.212/1991, art. 30, I, "b"; Lei nº 13.606/2018; IN RFB nº 2.110/2022';
    prazoOpcao = {
      descricao: `Opção anual irretratável na competência janeiro/2027 (via eSocial/DCTFWeb) entre comercialização e folha de pagamento, válida para todo o ano de 2027. Como 20/02/2027 cai em sábado, o vencimento antecipa para ${prazoStr}.`,
      prazo_quantidade: 0,
      unidade: "dias_corridos",
      data_limite: fp.prazo_opcao_janeiro_2027,
      base_legal: baseOpcao,
      provisional: false,
    };
    alertas.push(
      `A opção exercida na competência janeiro/2027 (vencimento em ${prazoStr}) é irretratável para todo o ano-calendário de 2027.`,
    );
  } else {
    alertas.push(
      "Para 2026, a opção entre comercialização e folha também é irretratável na competência janeiro.",
    );
  }

  if (aliqMarDezProvisoria) {
    alertas.push(
      `ATENÇÃO: A alíquota projetada de mar-dez/2027 (${fmtPctBr(aliqMarDez.total)}%, vigência prevista em ${formatDateBr(fp.data_vigencia_lc239)}) é PROVISÓRIA e aguarda IN RFB da LC nº 239/2026.`,
    );
  }

  return {
    versao_parametros: params.meta.version,
    provisional,
    ano_referencia: anoReferencia,
    perfil,
    receita_jan_fev_brl: receitaJanFevStr,
    receita_mar_dez_brl: receitaMarDezStr,
    aliquota_jan_fev_pct: aliqJanFev.total,
    aliquota_mar_dez_pct: aliqMarDez.total,
    aliquota_efetiva_comercializacao_pct: aliqEfetivaComerc,
    comercializacao_prev_rat_brl: rFixed(comercPrevRatTotal, 2),
    comercializacao_senar_brl: rFixed(comercSenarTotal, 2),
    comercializacao_total_brl: rFixed(comercTotal, 2),
    folha_elegivel_opcao: true,
    folha_aliquota_patronal_rat_fap_pct: folhaAliqStr,
    folha_prev_rat_brl: rFixed(folhaPrevRat, 2),
    folha_senar_sobre_comercializacao_brl: rFixed(folhaSenar, 2),
    folha_total_brl: rFixed(folhaTotal, 2),
    ponto_equilibrio_folha_brl: peBrl,
    ponto_equilibrio_folha_pct_receita: pePctReceita,
    opcao_mais_economica: opcaoMaisEconomica,
    economia_anual_brl: rFixed(economiaAnual, 2),
    prazo_opcao: prazoOpcao,
    aliquota_mar_dez_provisoria: aliqMarDezProvisoria,
    alertas,
    citacoes: buildCitations(perfil, aliqJanFev, aliqMarDez, fp, anoReferencia),
    aviso_legal: AVISO_LEGAL_CAMPO,
  };
}
