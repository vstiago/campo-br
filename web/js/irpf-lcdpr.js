/**
 * Motor deterministico IRPF Atividade Rural (Real vs. 20%) e obrigatoriedade LCDPR.
 * Espelho exato de `src/campo_br/rules/irpf_lcdpr.py` com aritmetica BigInt pura.
 */

import {
  AVISO_LEGAL_CAMPO,
  R_CEM,
  R_ONE,
  R_ZERO,
  fmtPctBr,
  rAbs,
  rAdd,
  rCmp,
  rDiv,
  rFixed,
  rFormatBrl,
  rMax,
  rMin,
  rMul,
  rNeg,
  rSub,
  rat,
  selectParamsVersion,
} from "./money.js";

const URL_LEI_8023 = "https://www.planalto.gov.br/ccivil_03/leis/l8023.htm";
const URL_LEI_9250 = "https://www.planalto.gov.br/ccivil_03/leis/l9250.htm";
const URL_RECEITA = "https://www.gov.br/receitafederal/pt-br";

function buildChecklistDespesas() {
  return [
    {
      categoria: "custeio",
      item: "Sementes, fertilizantes, corretivos e defensivos",
      dedutivel: true,
      regra_pratica:
        "Dedutíveis no mês do efetivo pagamento (regime de caixa), comprovados por nota fiscal emitida em nome do produtor.",
      base_legal: "Lei nº 8.023/1990, art. 4º; IN SRF nº 83/2001, art. 7º",
    },
    {
      categoria: "custeio",
      item: "Mão de obra, encargos trabalhistas e serviços terceirizados rurais",
      dedutivel: true,
      regra_pratica:
        "Salários, 13º, férias, INSS/FGTS do empregado rural e prestação de serviços ligados diretamente à exploração entram na data do pagamento.",
      base_legal: "IN SRF nº 83/2001, art. 7º",
    },
    {
      categoria: "investimento",
      item: "Tratores, colheitadeiras, implementos e benfeitorias",
      dedutivel: true,
      regra_pratica:
        "Considerados investimentos integrais na atividade rural no mês do pagamento (dispensa depreciação no livro-caixa rural).",
      base_legal: "Lei nº 8.023/1990, art. 4º, § 2º; IN SRF nº 83/2001, art. 8º",
    },
    {
      categoria: "financeiro",
      item: "Juros e encargos de custeio ou investimento rural",
      dedutivel: true,
      regra_pratica:
        "Os juros efetivamente pagos em financiamentos rurais são dedutíveis; o principal financiado segue a regra de aquisição/pagamento do bem.",
      base_legal: "IN SRF nº 83/2001, arts. 8º e 11",
    },
    {
      categoria: "nao_dedutivel",
      item: "Aquisição de terra nua",
      dedutivel: false,
      regra_pratica:
        "Não é investimento dedutível na apuração da atividade rural; compõe o custo de aquisição para eventual apuração de ganho de capital.",
      base_legal: "IN SRF nº 83/2001, art. 8º, § 2º",
    },
    {
      categoria: "nao_dedutivel",
      item: "Despesas pessoais ou da família e amortização de empréstimo sem bem vinculado",
      dedutivel: false,
      regra_pratica:
        "Gastos sem vínculo com a exploração rural e parcelas de dívida fora das hipóteses de investimento/custeio não entram no livro-caixa rural.",
      base_legal: "IN SRF nº 83/2001, art. 9º",
    },
  ];
}

export function calcularIrpfAnual(baseRat, ip) {
  const baseStr = rFixed(baseRat, 2);
  const base = rat(baseStr);
  if (rCmp(base, R_ZERO) <= 0) {
    return {
      base_calculo_brl: "0.00",
      faixa_aliquota_pct: "0.00",
      parcela_deduzir_brl: "0.00",
      imposto_tabela_brl: "0.00",
      reducao_lei_15270_brl: "0.00",
      imposto_devido_brl: "0.00",
      aliquota_efetiva_pct: "0.00",
    };
  }

  const faixas = ip.tabela_progressiva_anual;
  let faixaSelecionada = faixas[faixas.length - 1];
  for (const faixa of faixas) {
    if (faixa.base_max === null || faixa.base_max === undefined || rCmp(base, rat(faixa.base_max)) <= 0) {
      faixaSelecionada = faixa;
      break;
    }
  }

  const impostoTabelaBruto = rSub(
    rDiv(rMul(base, rat(faixaSelecionada.aliquota_pct)), R_CEM),
    rat(faixaSelecionada.parcela_deduzir),
  );
  const impostoTabela = rMax(R_ZERO, rat(rFixed(impostoTabelaBruto, 2)));

  let reducaoMax;
  if (rCmp(base, rat(ip.reducao_anual_teto_isencao)) <= 0) {
    reducaoMax = rat(rFixed(rat(ip.reducao_anual_valor_isencao_max), 2));
  } else if (rCmp(base, rat(ip.reducao_anual_limite_superior)) <= 0) {
    const reducaoCalc = rat(
      rFixed(
        rSub(
          rat(ip.reducao_anual_constante_a),
          rMul(rat(ip.reducao_anual_coeficiente_b), base),
        ),
        2,
      ),
    );
    reducaoMax = rMax(R_ZERO, reducaoCalc);
  } else {
    reducaoMax = R_ZERO;
  }

  const reducaoAplicada = rMin(impostoTabela, reducaoMax);
  const impostoDevido = rMax(R_ZERO, rSub(impostoTabela, reducaoAplicada));
  const aliquotaEfetiva = rFixed(rDiv(rMul(impostoDevido, R_CEM), base), 2);

  return {
    base_calculo_brl: baseStr,
    faixa_aliquota_pct: rFixed(rat(faixaSelecionada.aliquota_pct), 2),
    parcela_deduzir_brl: rFixed(rat(faixaSelecionada.parcela_deduzir), 2),
    imposto_tabela_brl: rFixed(impostoTabela, 2),
    reducao_lei_15270_brl: rFixed(reducaoAplicada, 2),
    imposto_devido_brl: rFixed(impostoDevido, 2),
    aliquota_efetiva_pct: aliquotaEfetiva,
  };
}

function buildCitations(ip) {
  return [
    {
      norma: "Lei nº 8.023/1990",
      dispositivo: "Arts. 4º, 5º e 14",
      url_oficial: URL_LEI_8023,
      resumo:
        "Apuração do resultado real da atividade rural e compensação integral de prejuízos de anos anteriores (sem trava de 30% na pessoa física).",
      provisional: false,
    },
    {
      norma: "Lei nº 9.250/1995",
      dispositivo: "Art. 18",
      url_oficial: URL_LEI_9250,
      resumo:
        "Opção pelo arbitramento de 20% sobre a receita bruta da atividade rural quando não há opção pelo resultado real ou para maior economia tributária.",
      provisional: false,
    },
    {
      norma: "Lei nº 15.270/2025",
      dispositivo: "Art. 11-A da Lei nº 9.250/1995",
      url_oficial: URL_LEI_9250,
      resumo: `Redução anual do IRPF até o teto de transição (${rFormatBrl(rat(ip.reducao_anual_teto_isencao))} a ${rFormatBrl(rat(ip.reducao_anual_limite_superior))}).`,
      provisional: Boolean(ip.provisional),
    },
    {
      norma: "IN SRF nº 83/2001",
      dispositivo: "Arts. 7º a 11",
      url_oficial: URL_RECEITA,
      resumo:
        "Regime de caixa na atividade rural: critérios de dedutibilidade de custeio, investimentos e bens não dedutíveis (como terra nua).",
      provisional: false,
    },
    {
      norma: "IN RFB nº 1.848/2018 e IN RFB nº 1.903/2019",
      dispositivo: "Obrigatoriedade do LCDPR",
      url_oficial: URL_RECEITA,
      resumo: `Obrigatoriedade do Livro Caixa Digital do Produtor Rural (LCDPR) para receita bruta anual individual estritamente superior a ${rFormatBrl(rat(ip.limite_lcdpr_anual))}.`,
      provisional: false,
    },
  ];
}

/**
 * Compara Resultado Real vs. Arbitramento de 20%, estima IRPF anual e checa LCDPR.
 */
export function calcularIrpfLcdpr(input, paramsPayload, versionOrDate = null) {
  const targetVer = versionOrDate ?? input.versao_normativa ?? "2027-01";
  const params = selectParamsVersion(paramsPayload, targetVer);
  const ip = params.irpf_rural;

  const receitaInput = rat(input.receita_bruta_anual ?? "0");
  const despesasInput = rat(input.despesas_custeio_investimento ?? "0");
  const prejuizoAnterior = rat(input.prejuizo_acumulado_anterior ?? "0");
  const outrasRendas = rat(input.outras_rendas_tributaveis_anuais ?? "0");
  const emParceria = Boolean(input.exploracao_em_parceria_ou_condominio);
  const pctInformado = rat(input.percentual_participacao_pct ?? "100.00");

  if (rCmp(receitaInput, R_ZERO) < 0 || rCmp(despesasInput, R_ZERO) < 0 || rCmp(prejuizoAnterior, R_ZERO) < 0 || rCmp(outrasRendas, R_ZERO) < 0) {
    throw new Error("Valores monetários devem ser não negativos.");
  }
  if (rCmp(pctInformado, R_ZERO) <= 0 || rCmp(pctInformado, R_CEM) > 0) {
    throw new Error("Percentual de participação deve estar entre > 0% e 100%.");
  }

  const alertas = [];
  let pctAplicado;
  let fator;
  if (emParceria) {
    pctAplicado = pctInformado;
    fator = rDiv(pctAplicado, R_CEM);
    alertas.push(
      `Exploração em parceria/condomínio: participação de ${fmtPctBr(rFixed(pctAplicado, 2))}% aplicada sem arredondamento intermediário sobre receita e despesas. No LCDPR, o limite de ${rFormatBrl(rat(ip.limite_lcdpr_anual))} é verificado individualmente pela cota de receita bruta de cada produtor (RFB Perguntas e Respostas LCDPR).`,
    );
  } else {
    pctAplicado = R_CEM;
    fator = R_ONE;
    if (rCmp(pctInformado, R_CEM) !== 0) {
      alertas.push(
        "Como a opção de parceria ou condomínio está desmarcada, foi considerado 100% da receita e despesas informadas. Ative a opção de parceria/condomínio para ratear automaticamente pelo percentual de participação.",
      );
    }
  }

  // Sem arredondamento intermediario
  const receitaProdutorExata = rMul(receitaInput, fator);
  const despesasProdutorExata = rMul(despesasInput, fator);
  const resultadoBrutoExato = rSub(receitaProdutorExata, despesasProdutorExata);

  let prejuizoExercicioExato;
  let prejuizoCompensadoExato;
  let baseRealExata;
  let novoPrejuizoAcumuladoExato;

  if (rCmp(resultadoBrutoExato, R_ZERO) <= 0) {
    prejuizoExercicioExato = rNeg(resultadoBrutoExato);
    prejuizoCompensadoExato = R_ZERO;
    baseRealExata = R_ZERO;
    novoPrejuizoAcumuladoExato = rAdd(prejuizoAnterior, prejuizoExercicioExato);
  } else {
    prejuizoExercicioExato = R_ZERO;
    prejuizoCompensadoExato = rMin(resultadoBrutoExato, prejuizoAnterior);
    baseRealExata = rSub(resultadoBrutoExato, prejuizoCompensadoExato);
    novoPrejuizoAcumuladoExato = rSub(prejuizoAnterior, prejuizoCompensadoExato);
  }

  const baseArbitradaExata = rMul(
    receitaProdutorExata,
    rDiv(rat(ip.percentual_arbitramento_pct), R_CEM),
  );

  const receitaProdutorStr = rFixed(receitaProdutorExata, 2);
  const despesasProdutorStr = rFixed(despesasProdutorExata, 2);
  const resultadoBrutoStr = rFixed(resultadoBrutoExato, 2);
  const prejuizoExercicioStr = rFixed(prejuizoExercicioExato, 2);
  const prejuizoCompensadoStr = rFixed(prejuizoCompensadoExato, 2);
  const novoPrejuizoStr = rFixed(novoPrejuizoAcumuladoExato, 2);
  const baseRealStr = rFixed(baseRealExata, 2);
  const baseArbitradaStr = rFixed(baseArbitradaExata, 2);
  const outrasRendasStr = rFixed(outrasRendas, 2);

  const irpfReal = calcularIrpfAnual(rAdd(baseRealExata, outrasRendas), ip);
  const irpfArbitrado = calcularIrpfAnual(rAdd(baseArbitradaExata, outrasRendas), ip);

  let irpfRuralIsoladoRealStr;
  let irpfRuralIsoladoArbitradoStr;
  if (rCmp(rat(outrasRendasStr), R_ZERO) > 0) {
    irpfRuralIsoladoRealStr = calcularIrpfAnual(baseRealExata, ip).imposto_devido_brl;
    irpfRuralIsoladoArbitradoStr = calcularIrpfAnual(baseArbitradaExata, ip).imposto_devido_brl;
  } else {
    irpfRuralIsoladoRealStr = irpfReal.imposto_devido_brl;
    irpfRuralIsoladoArbitradoStr = irpfArbitrado.imposto_devido_brl;
  }

  const difBaseStr = rFixed(rAbs(rSub(rat(baseRealStr), rat(baseArbitradaStr))), 2);

  const cmpIrpf = rCmp(rat(irpfReal.imposto_devido_brl), rat(irpfArbitrado.imposto_devido_brl));
  let opcaoMaisVantajosa;
  let economiaIrpfStr;
  if (cmpIrpf < 0) {
    opcaoMaisVantajosa = "resultado_real";
    economiaIrpfStr = rFixed(
      rSub(rat(irpfArbitrado.imposto_devido_brl), rat(irpfReal.imposto_devido_brl)),
      2,
    );
  } else if (cmpIrpf > 0) {
    opcaoMaisVantajosa = "arbitramento_20";
    economiaIrpfStr = rFixed(
      rSub(rat(irpfReal.imposto_devido_brl), rat(irpfArbitrado.imposto_devido_brl)),
      2,
    );
  } else {
    opcaoMaisVantajosa = "empate";
    economiaIrpfStr = "0.00";
  }

  const lcdprObrigatorio = rCmp(receitaProdutorExata, rat(ip.limite_lcdpr_anual)) > 0;
  const acimaRefDaa = rCmp(receitaProdutorExata, rat(ip.limite_obrigatoriedade_irpf_rural)) > 0;

  if (rCmp(prejuizoAnterior, R_ZERO) > 0 && opcaoMaisVantajosa === "arbitramento_20") {
    alertas.push(
      "ATENÇÃO: Há prejuízo acumulado anterior informado, mas a opção sugerida é o arbitramento de 20%. Quem opta pelo arbitramento NÃO pode compensar prejuízos de anos anteriores neste exercício nem acumular prejuízo do ano corrente (Lei nº 9.250/1995, art. 18).",
    );
  } else if (rCmp(rat(prejuizoCompensadoStr), R_ZERO) > 0) {
    alertas.push(
      `No resultado real, foi compensado ${rFormatBrl(rat(prejuizoCompensadoStr))} de prejuízo acumulado anterior (na atividade rural PF não existe trava de 30%).`,
    );
  }

  if (rCmp(rat(prejuizoExercicioStr), R_ZERO) > 0) {
    alertas.push(
      `Resultado real negativo apurou prejuízo do exercício de ${rFormatBrl(rat(prejuizoExercicioStr))}, acumulando saldo de ${rFormatBrl(rat(novoPrejuizoStr))} para compensação futura.`,
    );
  }

  if (lcdprObrigatorio) {
    alertas.push(
      `LCDPR OBRIGATÓRIO: a receita bruta individual estimada (${rFormatBrl(rat(receitaProdutorStr))}) supera estritamente ${rFormatBrl(rat(ip.limite_lcdpr_anual))} (IN RFB nº 1.848/2018 e nº 1.903/2019). Nunca envie arquivos LCDPR brutos para ferramentas públicas.`,
    );
  }

  if (acimaRefDaa) {
    alertas.push(
      `Receita bruta individual acima do valor de referência da DAA atividade rural (${rFormatBrl(rat(ip.limite_obrigatoriedade_irpf_rural))}). Confirme as demais hipóteses de obrigatoriedade na IN RFB anual do exercício.`,
    );
  }

  if (ip.provisional) {
    alertas.push(
      `Parâmetros '${params.meta.version}' [PROVISÓRIO]: tabela progressiva anual e redução da Lei nº 15.270/2025 referem-se à DAA exercício 2027 (ano-calendário 2026) e aguardam eventual atualização para o ano-calendário 2027.`,
    );
  }

  alertas.push(
    "No regime de caixa rural, despesas pagas com financiamento rural observam a data de pagamento ou regra específica da operação (IN SRF nº 83/2001).",
  );
  alertas.push(
    `Premissa conservadora: o teto estatutário de redução da Lei nº 15.270/2025 (${rFormatBrl(rat(ip.reducao_anual_valor_isencao_max))}) não aplica automaticamente o desconto simplificado anual (20%, até R$ 17.640,00) nesta simulação.`,
  );

  return {
    versao_parametros: params.meta.version,
    provisional: Boolean(ip.provisional),
    nota_normativa: ip.nota_normativa,
    exploracao_em_parceria_ou_condominio: emParceria,
    percentual_participacao_aplicado_pct: rFixed(pctAplicado, 2),
    receita_produtor_brl: receitaProdutorStr,
    despesas_produtor_brl: despesasProdutorStr,
    prejuizo_acumulado_anterior_brl: rFixed(prejuizoAnterior, 2),
    outras_rendas_tributaveis_anuais_brl: outrasRendasStr,
    resultado_bruto_real_brl: resultadoBrutoStr,
    prejuizo_exercicio_real_brl: prejuizoExercicioStr,
    prejuizo_compensado_real_brl: prejuizoCompensadoStr,
    novo_prejuizo_acumulado_real_brl: novoPrejuizoStr,
    base_tributavel_real_brl: baseRealStr,
    percentual_arbitramento_pct: rFixed(rat(ip.percentual_arbitramento_pct), 2),
    base_tributavel_arbitrada_brl: baseArbitradaStr,
    prejuizo_compensado_arbitrado_brl: "0.00",
    irpf_real: irpfReal,
    irpf_arbitrado: irpfArbitrado,
    irpf_rural_isolado_real_brl: irpfRuralIsoladoRealStr,
    irpf_rural_isolado_arbitrado_brl: irpfRuralIsoladoArbitradoStr,
    opcao_mais_vantajosa: opcaoMaisVantajosa,
    economia_estimada_irpf_brl: economiaIrpfStr,
    diferenca_base_tributavel_brl: difBaseStr,
    limite_lcdpr_anual_brl: rFixed(rat(ip.limite_lcdpr_anual), 2),
    lcdpr_obrigatorio: lcdprObrigatorio,
    limite_obrigatoriedade_irpf_rural_brl: rFixed(rat(ip.limite_obrigatoriedade_irpf_rural), 2),
    acima_referencia_daa_rural: acimaRefDaa,
    checklist_despesas: buildChecklistDespesas(),
    alertas,
    citacoes: buildCitations(ip),
    aviso_legal: AVISO_LEGAL_CAMPO,
  };
}
