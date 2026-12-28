/**
 * Motor determinístico da Reforma Tributária no Campo (LC nº 214/2025, arts. 164-168).
 * Espelho exato de `src/campo_br/rules/reforma_rural.py` com aritmética BigInt pura.
 */

import {
  AVISO_LEGAL_CAMPO,
  R_CEM,
  R_ZERO,
  fmtPctBr,
  formatDateBr,
  rAdd,
  rCmp,
  rDiv,
  rFixed,
  rFormatBrl,
  rMul,
  rNeg,
  rSub,
  rToPlainString,
  rat,
  selectParamsVersion,
} from "./money.js";

const PCT_PROXIMIDADE_LIMITE = rat("80");

function calcularCreditoPresumido(valorOperacao, cPct) {
  if (rCmp(valorOperacao, R_ZERO) === 0 || rCmp(cPct, R_ZERO) === 0) {
    return "0.00";
  }
  return rFixed(rDiv(rMul(valorOperacao, cPct), rAdd(R_CEM, cPct)), 2);
}

function resolveAliquotaSaida(regimeProduto, rp) {
  const aliquotaPadrao = rAdd(rat(rp.cbs_efetiva_pct), rat(rp.ibs_teste_pct));
  if (regimeProduto === "cesta_basica_zero") {
    return ["100.00", R_ZERO];
  }
  if (regimeProduto === "redutor_60") {
    const redutor = rat(rp.redutor_agro_alimentos_pct);
    const fator = rDiv(rSub(R_CEM, redutor), R_CEM);
    return [rFixed(redutor, 2), rMul(aliquotaPadrao, fator)];
  }
  return ["0.00", aliquotaPadrao];
}

function buildDeadlines(dispensaCnpjAplicavel, rp) {
  const inicioStr = formatDateBr(rp.inicio_cobranca_efetiva);
  let descInicio = `Início previsto da cobrança efetiva de CBS (${fmtPctBr(rp.cbs_efetiva_pct)}%) + IBS teste (${fmtPctBr(rp.ibs_teste_pct)}%) e do CNPJ técnico para produtores enquadrados como contribuintes (${inicioStr}).`;
  if (rp.provisional) {
    descInicio +=
      " Prazo decorrente do acordo homologado no STF em 21/12/2026 (pendente de referendo no plenário).";
  }
  const prazos = [
    {
      descricao: descInicio,
      prazo_quantidade: 0,
      unidade: "dias_corridos",
      data_limite: rp.inicio_cobranca_efetiva,
      base_legal: rp.legal_basis,
      provisional: Boolean(rp.provisional),
    },
  ];
  if (dispensaCnpjAplicavel) {
    prazos.push({
      descricao: `Prazo de dispensa de inscrição no CNPJ técnico até ${formatDateBr(rp.dispensa_cnpj_ate)} para o produtor rural pessoa física não contribuinte fora do regime regular.`,
      prazo_quantidade: 0,
      unidade: "dias_corridos",
      data_limite: rp.dispensa_cnpj_ate,
      base_legal: "LC nº 214/2025, arts. 164 e 165; regulamentação RFB/CGIBS",
      provisional: false,
    });
  }
  return prazos;
}

function buildCitations(produtorIntegrado, rp) {
  const limiteStr = rFormatBrl(rp.limite_nao_contribuinte_anual);
  const dispensaStr = formatDateBr(rp.dispensa_cnpj_ate);
  const citacoes = [
    {
      norma: "EC nº 132/2023",
      dispositivo: "Sistema Tributário Nacional (IBS/CBS)",
      url_oficial: "https://www.planalto.gov.br/ccivil_03/constituicao/emendas/emc/emc132.htm",
      resumo: "Instituiu CBS (federal) e IBS (estadual/municipal) com não cumulatividade plena.",
      provisional: false,
    },
    {
      norma: "LC nº 214/2025",
      dispositivo: "Arts. 164 a 168",
      url_oficial: "https://www.planalto.gov.br/ccivil_03/leis/lcp/lcp214.htm",
      resumo: `Corte de ${limiteStr} para não contribuinte (art. 164), produtor integrado, dispensa CNPJ PF até ${dispensaStr} e crédito presumido CP = VO x C / (1 + C) (art. 168).`,
      provisional: false,
    },
    {
      norma: "LC nº 214/2025",
      dispositivo: "Anexo I (Cesta Básica) e Anexo IX (Redutor 60%)",
      url_oficial: "https://www.planalto.gov.br/ccivil_03/leis/lcp/lcp214.htm",
      resumo: `Redução de ${fmtPctBr(rp.redutor_agro_alimentos_pct)}% para insumos agropecuários e alimentos selecionados e alíquota zero para cesta básica.`,
      provisional: false,
    },
    {
      norma: "Decreto nº 12.955/2026 e Resolução do Senado Federal nº 61/2026",
      dispositivo: "Alíquotas de referência e cobrança efetiva 2027",
      url_oficial: null,
      resumo: `CBS referência ${fmtPctBr(rp.cbs_referencia_pct)}%, CBS efetiva ${fmtPctBr(rp.cbs_efetiva_pct)}% e IBS teste ${fmtPctBr(rp.ibs_teste_pct)}%.`,
      provisional: false,
    },
  ];
  if (produtorIntegrado) {
    citacoes.push({
      norma: "Lei nº 13.288/2016",
      dispositivo: "Contratos de integração vertical agropecuária",
      url_oficial: "https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2016/lei/l13288.htm",
      resumo: "Disciplina a relação entre produtor integrado e integradora (art. 164, II, LC 214).",
      provisional: false,
    });
  }
  if (Array.isArray(rp.credito_presumido_grupos) && rp.credito_presumido_grupos.length > 0) {
    citacoes.push({
      norma: "Portaria Conjunta MF/CGIBS nº 17/2026",
      dispositivo: "Anexo I (DOU 17/12/2026 - Edição Extra D)",
      url_oficial: null,
      resumo:
        "Define os percentuais oficiais C de crédito presumido (art. 168 da LC nº 214/2025) por grupo de produtos (de 1,595% para integrado até 4,400% no Grupo 3; 2,615% soja, 4,118% milho e 3,149% geral).",
      provisional: false,
    });
  }
  if (rp.provisional) {
    citacoes.push({
      norma: "Acordo MF/AGU/CG-IBS homologado no STF (21/12/2026)",
      dispositivo: `Adiamento proposto para ${formatDateBr(rp.inicio_cobranca_efetiva)}`,
      url_oficial: null,
      resumo: rp.nota_transicao,
      provisional: true,
    });
  }
  return citacoes;
}

function buildChecklist(tipoPessoa, enquadramento, dispensaCnpjAplicavel, rp) {
  const inicioStr = formatDateBr(rp.inicio_cobranca_efetiva);
  const dispensaStr = formatDateBr(rp.dispensa_cnpj_ate);
  const limiteStr = rFormatBrl(rp.limite_nao_contribuinte_anual);
  if (enquadramento === "nao_contribuinte") {
    return [
      {
        ordem: 1,
        canal: "Controle interno / Contador rural",
        acao: `Monitorar mensalmente a receita bruta acumulada frente ao limite anual de ${limiteStr} (LC nº 214/2025, art. 164).`,
      },
      {
        ordem: 2,
        canal: "SEFAZ Estadual",
        acao: "Continuar emitindo NFA-e/NF-e rural conforme regras estaduais, sem destaque de débito próprio de IBS/CBS.",
      },
      {
        ordem: 3,
        canal: "Arquivo fiscal",
        acao: "Guardar XMLs/DANFEs de aquisição de insumos, energia e serviços para reavaliar opção voluntária.",
      },
      {
        ordem: 4,
        canal: "Receita Federal / CGIBS",
        acao:
          Array.isArray(rp.credito_presumido_grupos) && rp.credito_presumido_grupos.length > 0
            ? dispensaCnpjAplicavel
              ? `Acompanhar a dispensa do CNPJ técnico até ${dispensaStr} (PF não contribuinte) e aplicar o percentual C de crédito presumido (art. 168) do grupo oficial da Portaria Conjunta MF/CGIBS nº 17/2026 para compradores PJ.`
              : "Aplicar o percentual C de crédito presumido (art. 168) do grupo oficial da Portaria Conjunta MF/CGIBS nº 17/2026 para compradores PJ e confirmar com contador rural o enquadramento da PJ."
            : dispensaCnpjAplicavel
              ? `Acompanhar a dispensa do CNPJ técnico até ${dispensaStr} (PF não contribuinte) e a publicação do percentual anual C de crédito presumido (art. 168) para compradores PJ.`
              : "Acompanhar a publicação do percentual anual C de crédito presumido (art. 168) para compradores PJ e confirmar com contador rural o enquadramento da PJ.",
      },
    ];
  }
  const steps = [];
  let ordem = 1;
  if (tipoPessoa === "pf") {
    steps.push({
      ordem: ordem++,
      canal: "Receita Federal (REDESIM / e-CAC)",
      acao: `Providenciar ou ativar inscrição no CNPJ técnico do produtor rural PF antes de ${inicioStr}.`,
    });
  }
  steps.push(
    {
      ordem: ordem++,
      canal: "Sistema emissor / SEFAZ",
      acao: "Emitir NF-e/NFA-e com destaque de IBS/CBS e correta classificação NCM/cClassTrib.",
    },
    {
      ordem: ordem++,
      canal: "Portal da Apuração Assistida (RFB / CGIBS)",
      acao: "Conferir mensalmente débitos de saída, créditos sobre insumos e retenções/split payment.",
    },
    {
      ordem: ordem,
      canal: "Contabilidade rural / RFB",
      acao: "Solicitar ressarcimento ou compensação de saldo credor acumulado quando aplicável.",
    },
  );
  return steps;
}

/**
 * Executa enquadramento, crédito presumido (art. 168) e simulação IBS/CBS no campo.
 */
export function calcularReformaRural(input, paramsPayload, versionOrDate = null) {
  const params = selectParamsVersion(paramsPayload, versionOrDate);
  const rp = params.reforma_rural;

  const tipoPessoa = input.tipo_pessoa || "pf";
  const produtorIntegrado = Boolean(input.produtor_integrado);
  const optarRegular = Boolean(input.optar_regime_regular);
  const regimeProduto = input.regime_produto || "redutor_60";

  const limiteStr = rFixed(rat(rp.limite_nao_contribuinte_anual), 2);
  const limite = rat(limiteStr);
  const receitaStr = rFixed(rat(input.receita_bruta_anual_brl ?? "0"), 2);
  const receitaTotal = rat(receitaStr);
  const abaixoLimite = rCmp(receitaTotal, limite) < 0;

  const margemAteLimite = abaixoLimite ? rSub(limite, receitaTotal) : R_ZERO;
  const excedenteLimite = rCmp(receitaTotal, limite) > 0 ? rSub(receitaTotal, limite) : R_ZERO;
  const pctLimiteUtilizado = rFixed(rDiv(rMul(receitaTotal, R_CEM), limite), 4);

  const elegivelNaoContribuinte = abaixoLimite || produtorIntegrado;
  let enquadramento;
  if (!elegivelNaoContribuinte) {
    enquadramento = "contribuinte_obrigatorio";
  } else if (optarRegular) {
    enquadramento = "contribuinte_optante_voluntario";
  } else {
    enquadramento = "nao_contribuinte";
  }

  const isPf = tipoPessoa === "pf";
  const dispensaCnpjAplicavel = isPf && enquadramento === "nao_contribuinte";
  const dispensaCnpjAte = dispensaCnpjAplicavel ? rp.dispensa_cnpj_ate : null;
  const exigeCnpjTecnico = isPf && enquadramento !== "nao_contribuinte";

  const aliqPadraoExact = rAdd(rat(rp.cbs_efetiva_pct), rat(rp.ibs_teste_pct));
  const [redutorAplicadoPct, aliqSaidaExact] = resolveAliquotaSaida(regimeProduto, rp);
  const hasAliqInsumos =
    input.aliquota_media_insumos_pct !== null &&
    input.aliquota_media_insumos_pct !== undefined &&
    input.aliquota_media_insumos_pct !== "";
  const aliqInsumosExact = hasAliqInsumos
    ? rat(input.aliquota_media_insumos_pct)
    : aliqPadraoExact;

  const pctB2b = rat(input.percentual_vendas_b2b_coop_pct ?? "100");
  const receitaB2bStr = rFixed(rDiv(rMul(receitaTotal, pctB2b), R_CEM), 2);
  const receitaB2b = rat(receitaB2bStr);
  const receitaConsFinal = rSub(receitaTotal, receitaB2b);

  const hasCPct =
    input.credito_presumido_c_pct !== null &&
    input.credito_presumido_c_pct !== undefined &&
    input.credito_presumido_c_pct !== "";
  const cDefault = rat(rp.credito_presumido_c_default_pct);
  const cpCProvisorio = !hasCPct && rCmp(cDefault, R_ZERO) === 0;
  const cPctExact = hasCPct ? rat(input.credito_presumido_c_pct) : cDefault;
  const fatorCpEfetivo =
    rCmp(cPctExact, R_ZERO) === 0
      ? "0.0000"
      : rFixed(rDiv(rMul(cPctExact, R_CEM), rAdd(R_CEM, cPctExact)), 4);

  let valorOpRef = null;
  let cpOpBrl = null;
  if (
    input.valor_operacao_credito_presumido_brl !== null &&
    input.valor_operacao_credito_presumido_brl !== undefined &&
    input.valor_operacao_credito_presumido_brl !== ""
  ) {
    valorOpRef = rFixed(rat(input.valor_operacao_credito_presumido_brl), 2);
    cpOpBrl = calcularCreditoPresumido(rat(valorOpRef), cPctExact);
  }
  const cpB2bAnualStr = calcularCreditoPresumido(receitaB2b, cPctExact);
  const cpB2bAnual = rat(cpB2bAnualStr);

  const debitoB2b = rat(rFixed(rDiv(rMul(receitaB2b, aliqSaidaExact), R_CEM), 2));
  const debitoConsFinal = rat(rFixed(rDiv(rMul(receitaConsFinal, aliqSaidaExact), R_CEM), 2));
  const debitoTotal = rAdd(debitoB2b, debitoConsFinal);

  const insumos = rat(rFixed(rat(input.insumos_tributados_anual_brl ?? "0"), 2));
  const creditoInsumos = rat(rFixed(rDiv(rMul(insumos, aliqInsumosExact), R_CEM), 2));
  const custoConf = rat(rFixed(rat(input.custo_conformidade_anual_brl ?? "0"), 2));

  const saldo = rSub(debitoTotal, creditoInsumos);
  let impostoLiquido = R_ZERO;
  let creditoAcumulado = R_ZERO;
  if (rCmp(saldo, R_ZERO) > 0) {
    impostoLiquido = saldo;
  } else if (rCmp(saldo, R_ZERO) < 0) {
    creditoAcumulado = rNeg(saldo);
  }

  // Impacto líquido econômico (premissa de repasse integral por fora no B2B)
  const impactoLiquido = rSub(
    rSub(rSub(creditoInsumos, cpB2bAnual), debitoConsFinal),
    custoConf,
  );

  let recomendacao;
  if (!elegivelNaoContribuinte) {
    recomendacao = "obrigatorio_regime_regular";
  } else if (rCmp(impactoLiquido, R_ZERO) > 0) {
    recomendacao = "avaliar_opcao_voluntaria";
  } else if (rCmp(impactoLiquido, R_ZERO) < 0) {
    recomendacao = "manter_nao_contribuinte";
  } else {
    recomendacao = "neutro";
  }

  const alertas = [];
  const inicioStr = formatDateBr(rp.inicio_cobranca_efetiva);
  if (rp.provisional) {
    alertas.push(
      `PROVISÓRIO (acordo STF de 21/12/2026, pendente de referendo no plenário): início efetivo da CBS (${fmtPctBr(rp.cbs_efetiva_pct)}%), do IBS teste (${fmtPctBr(rp.ibs_teste_pct)}%) e do CNPJ técnico proposto para ${inicioStr}.`,
    );
  } else {
    alertas.push(
      `Base normativa '${params.meta.version}': início efetivo da CBS (${fmtPctBr(rp.cbs_efetiva_pct)}%) e do IBS teste (${fmtPctBr(rp.ibs_teste_pct)}%) em ${inicioStr}.`,
    );
  }

  if (rCmp(receitaTotal, limite) === 0 && !produtorIntegrado) {
    alertas.push(
      `Receita exatamente igual ao limite de ${rFormatBrl(limite)}. Como o art. 164 exige receita estritamente inferior, o enquadramento é contribuinte obrigatório.`,
    );
  } else if (
    abaixoLimite &&
    !produtorIntegrado &&
    rCmp(rMul(receitaTotal, R_CEM), rMul(limite, PCT_PROXIMIDADE_LIMITE)) >= 0
  ) {
    alertas.push(
      `Atenção: receita bruta já atingiu ${fmtPctBr(pctLimiteUtilizado)}% do limite anual de ${rFormatBrl(limite)} (margem restante de ${rFormatBrl(margemAteLimite)}).`,
    );
  }

  if (dispensaCnpjAplicavel) {
    alertas.push(
      `Produtor rural PF não contribuinte fora do regime regular permanece dispensado de CNPJ técnico até ${formatDateBr(rp.dispensa_cnpj_ate)}.`,
    );
  }

  if (cpCProvisorio) {
    if (Array.isArray(rp.credito_presumido_grupos) && rp.credito_presumido_grupos.length > 0) {
      alertas.push(
        `Percentual C de crédito presumido do comprador PJ (art. 168) mantido no padrão ${fmtPctBr(rp.credito_presumido_c_default_pct)}% até escolha do grupo oficial da Portaria Conjunta MF/CGIBS nº 17/2026 (de 1,595% integrado até 4,400% Grupo 3; 2,615% soja, 4,118% milho e 3,149% geral). Informe credito_presumido_c_pct para simular com a alíquota do seu produto.`,
      );
    } else {
      alertas.push(
        `Percentual C de crédito presumido (art. 168) mantido no padrão ${fmtPctBr(rp.credito_presumido_c_default_pct)}% até ato anual conjunto MF/CGIBS.`,
      );
    }
  }

  if (!hasAliqInsumos && rCmp(insumos, R_ZERO) > 0) {
    alertas.push(
      `Premissa de insumos: adotada alíquota padrão cheia (${fmtPctBr(rFixed(aliqPadraoExact, 2))}%). Insumos do Anexo IX têm redutor de ${fmtPctBr(rp.redutor_agro_alimentos_pct)}%, portanto a alíquota cheia pode superestimar os créditos.`,
    );
  }

  alertas.push(
    "Premissa econômica do comparativo: assume repasse integral por fora do IBS/CBS ao comprador B2B (que aproveita crédito cheio). Se o preço bruto estiver travado em contrato, o fluxo de caixa direto pode ficar negativo.",
  );

  if (rCmp(creditoAcumulado, R_ZERO) > 0) {
    alertas.push(
      `Créditos de insumos superam débitos de saída em ${rFormatBrl(creditoAcumulado)}/ano (saldo credor sujeito a ressarcimento/compensação).`,
    );
  }

  return {
    versao_parametros: params.meta.version,
    provisional: Boolean(rp.provisional),
    tipo_pessoa: tipoPessoa,
    enquadramento,
    elegivel_nao_contribuinte: elegivelNaoContribuinte,
    limite_nao_contribuinte_brl: limiteStr,
    receita_bruta_anual_brl: receitaStr,
    margem_ate_limite_brl: rFixed(margemAteLimite, 2),
    excedente_limite_brl: rFixed(excedenteLimite, 2),
    percentual_limite_utilizado_pct: pctLimiteUtilizado,
    dispensa_cnpj_aplicavel: dispensaCnpjAplicavel,
    dispensa_cnpj_ate: dispensaCnpjAte,
    exige_cnpj_tecnico: exigeCnpjTecnico,
    inicio_cobranca_efetiva: rp.inicio_cobranca_efetiva,
    cbs_referencia_pct: rp.cbs_referencia_pct,
    cbs_efetiva_pct: rp.cbs_efetiva_pct,
    ibs_teste_pct: rp.ibs_teste_pct,
    aliquota_combinada_padrao_pct: rFixed(aliqPadraoExact, 2),
    regime_produto: regimeProduto,
    redutor_aplicado_pct: redutorAplicadoPct,
    aliquota_efetiva_saida_pct: rFixed(aliqSaidaExact, 4),
    aliquota_media_insumos_pct: rToPlainString(aliqInsumosExact),
    receita_b2b_coop_brl: receitaB2bStr,
    receita_consumidor_final_brl: rFixed(receitaConsFinal, 2),
    credito_presumido_c_pct: rToPlainString(cPctExact),
    credito_presumido_c_provisorio: cpCProvisorio,
    fator_credito_presumido_efetivo_pct: fatorCpEfetivo,
    valor_operacao_credito_presumido_brl: valorOpRef,
    credito_presumido_operacao_brl: cpOpBrl,
    credito_presumido_b2b_anual_brl: cpB2bAnualStr,
    debito_saida_b2b_brl: rFixed(debitoB2b, 2),
    debito_saida_consumidor_final_brl: rFixed(debitoConsFinal, 2),
    debito_saida_total_brl: rFixed(debitoTotal, 2),
    credito_insumos_estimado_brl: rFixed(creditoInsumos, 2),
    custo_conformidade_anual_brl: rFixed(custoConf, 2),
    saldo_ibs_cbs_regular_brl: rFixed(saldo, 2),
    imposto_liquido_a_recolher_regular_brl: rFixed(impostoLiquido, 2),
    credito_acumulado_regular_brl: rFixed(creditoAcumulado, 2),
    impacto_liquido_opcao_brl: rFixed(impactoLiquido, 2),
    recomendacao_regime: recomendacao,
    nota_transicao: rp.nota_transicao,
    prazos: buildDeadlines(dispensaCnpjAplicavel, rp),
    checklist_mensal: buildChecklist(tipoPessoa, enquadramento, dispensaCnpjAplicavel, rp),
    alertas,
    citacoes: buildCitations(produtorIntegrado, rp),
    aviso_legal: AVISO_LEGAL_CAMPO,
  };
}
