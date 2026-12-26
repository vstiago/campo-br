/**
 * Motor determinístico do Simulador PGPAF & Comparador PGPM.
 * Espelho exato de `src/campo_br/rules/pgpm_pgpaf.py` com aritmética BigInt pura.
 */

import {
  AVISO_LEGAL_CAMPO,
  R_CEM,
  R_ZERO,
  formatDateBr,
  normalizeText,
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
} from "./money.js";

const URL_LEI_11326 = "https://www.planalto.gov.br/ccivil_03/_ato2004-2006/2006/lei/l11326.htm";
const URL_DECRETO_5996 = "https://www.planalto.gov.br/ccivil_03/_ato2004-2006/2006/decreto/d5996.htm";
const URL_DL_79 = "https://www.planalto.gov.br/ccivil_03/decreto-lei/del0079.htm";
const URL_MDA_PGPAF =
  "https://www.gov.br/mda/pt-br/acesso-a-informacao/acoes-e-programas/programas-projetos-acoes-obras-e-atividades/programa-de-garantia-de-precos-para-a-agricultura-familiar-pgpaf";
const URL_GOVBR_SERVICO_PGPAF =
  "https://www.gov.br/pt-br/servicos/acessar-o-programa-de-garantia-de-precos-para-a-agricultura-familiar-pgpaf";

const CESTA_OFFICIAL_NAME = "cesta de produtos";

const INSTRUMENTOS_CONAB = [
  "AGF (Aquisição do Governo Federal)",
  "PEP (Prêmio para Escoamento de Produto)",
  "PEPRO (Prêmio Equalizador Pago ao Produtor Rural)",
  "EGF / Contrato de Opção de Venda",
];

const VALID_UFS = new Set([
  "AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT",
  "PA", "PB", "PE", "PI", "PR", "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO",
]);

const VALID_MODALIDADES = new Set(["custeio", "investimento"]);
const VALID_LINHAS_PRONAF = new Set([
  "tradicional",
  "a",
  "a_c",
  "b",
  "mulher",
  "jovem",
  "mais_alimentos",
  "agroecologia",
  "eco",
  "agroindustria",
  "floresta",
  "cotas_partes",
]);

function fmtPctBr2(value) {
  const fixed = typeof value === "string" ? rFixed(rat(value), 2) : rFixed(value, 2);
  return fixed.replace(".", ",");
}

function assertStrictBool(raw, fieldName, defaultValue) {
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

function assertOptionalNonNegDecimal(raw, fieldName) {
  if (raw === undefined || raw === null || raw === "") return null;
  return assertStrictNonNegDecimal(raw, fieldName);
}

function assertOptionalPosDecimal(raw, fieldName) {
  if (raw === undefined || raw === null || raw === "") return null;
  const val = assertStrictNonNegDecimal(raw, fieldName);
  if (val.n <= 0n) {
    throw new Error(`Campo '${fieldName}' deve ser maior que zero.`);
  }
  return val;
}

function matchCestaComponent(componentNorm, entryNorm) {
  if (componentNorm === "feijao") {
    if (entryNorm.includes("caupi")) return false;
    return (
      entryNorm === "feijao" ||
      entryNorm === "feijao comum" ||
      entryNorm === "feijao cores" ||
      entryNorm === "feijao preto"
    );
  }
  if (componentNorm === "milho") return entryNorm === "milho";
  if (componentNorm === "leite") return entryNorm === "leite";
  if (componentNorm === "raiz de mandioca" || componentNorm === "mandioca") {
    return entryNorm === "raiz de mandioca" || entryNorm === "mandioca";
  }
  return entryNorm === componentNorm;
}

function resolveCestaUf(catalog, uf) {
  const regras = catalog.pgpaf_regras;
  const ufEntries = catalog.pgpaf.filter((e) => e.uf === uf);
  const officialRow = ufEntries.find((e) => normalizeText(e.produto) === CESTA_OFFICIAL_NAME) || null;
  const pesoPct = rat(regras.cesta_peso_produto_pct);

  const componentes = [];
  let somaContrib = R_ZERO;
  let temVariantes = false;

  for (const comp of regras.cesta_produtos) {
    const compNorm = normalizeText(comp);
    const matches = ufEntries.filter((e) => matchCestaComponent(compNorm, normalizeText(e.produto)));
    if (matches.length > 0) {
      let chosen = matches[0];
      for (let i = 1; i < matches.length; i += 1) {
        if (rCmp(rat(matches[i].bonus_pct), rat(chosen.bonus_pct)) > 0) {
          chosen = matches[i];
        }
      }
      let notaComp = null;
      if (matches.length > 1) {
        temVariantes = true;
        notaComp = `Múltiplas variantes encontradas na UF; selecionado maior bônus (${chosen.produto}: ${fmtPctBr2(chosen.bonus_pct)}%).`;
      }
      const chosenBonus = rat(chosen.bonus_pct);
      const contribExact = rat(rFixed(rDiv(rMul(chosenBonus, pesoPct), R_CEM), 4));
      somaContrib = rat(rFixed(rAdd(somaContrib, contribExact), 4));
      componentes.push({
        componente: comp,
        produto_portaria: chosen.produto,
        peso_pct: rFixed(pesoPct, 2),
        bonus_produto_pct: rFixed(chosenBonus, 2),
        contribuicao_pct: rFixed(contribExact, 2),
        presente_na_uf: true,
        nota: notaComp,
      });
    } else {
      componentes.push({
        componente: comp,
        produto_portaria: null,
        peso_pct: rFixed(pesoPct, 2),
        bonus_produto_pct: "0.00",
        contribuicao_pct: "0.00",
        presente_na_uf: false,
        nota: null,
      });
    }
  }

  const somaArredStr = rFixed(somaContrib, 2);
  let bonusCestaStr;
  let encontrado;
  let nota = String(regras.cesta_nota || "");
  if (officialRow !== null) {
    bonusCestaStr = rFixed(rat(officialRow.bonus_pct), 2);
    encontrado = true;
  } else {
    bonusCestaStr = somaArredStr;
    encontrado = rCmp(rat(somaArredStr), R_ZERO) > 0;
    if (temVariantes) {
      nota += " Variantes na mesma UF resolvidas pelo maior bônus vigente.";
    }
  }

  const caupiEntry = ufEntries.find((e) => normalizeText(e.produto).includes("caupi")) || null;
  if (caupiEntry !== null) {
    nota += ` Atenção: ${caupiEntry.produto} consta para ${uf} com ${fmtPctBr2(caupiEntry.bonus_pct)}%, mas não integra a cesta oficial — só é usado se for produto principal (≥ 35% da renda).`;
  }

  return { bonusCestaStr, encontrado, componentes, nota };
}

function findPgpafEntry(catalog, uf, produto) {
  const target = normalizeText(produto);
  return catalog.pgpaf.find((e) => e.uf === uf && normalizeText(e.produto) === target) || null;
}

function findPgpmEntry(catalog, uf, produto, oesteBa) {
  const target = normalizeText(produto);
  const candidates = catalog.pgpm.filter((e) => normalizeText(e.produto) === target);
  if (candidates.length === 0) return null;
  if (uf === "BA" && oesteBa) {
    for (const entry of candidates) {
      const notaNorm = normalizeText(entry.nota || "");
      const regNorm = normalizeText(entry.regiao || "");
      if (
        notaNorm.includes("inclui oeste da ba") ||
        regNorm.includes("oeste ba") ||
        regNorm.includes("oeste da ba")
      ) {
        return entry;
      }
    }
  }
  return candidates.find((e) => Array.isArray(e.ufs) && e.ufs.includes(uf)) || null;
}

function buildCitacoes(catalog) {
  const meta = catalog.pgpaf_meta;
  const regras = catalog.pgpaf_regras;
  return [
    {
      norma: meta.portaria,
      dispositivo: meta.dou_publicacao,
      url_oficial: URL_MDA_PGPAF,
      resumo: `Tabela oficial de preços de garantia, preços de mercado e percentuais de bônus PGPAF (mês de referência ${meta.mes_referencia_precos}; vigência ${formatDateBr(meta.vigencia_inicio)} a ${formatDateBr(meta.vigencia_fim)}).`,
      provisional: Boolean(meta.provisional),
    },
    {
      norma: "Lei nº 11.326/2006 e Decreto nº 5.996/2006",
      dispositivo: "Art. 3º, § 3º / Regulamento PGPAF",
      url_oficial: URL_LEI_11326,
      resumo:
        "Institui a Política Nacional da Agricultura Familiar e o Programa de Garantia de Preços para a Agricultura Familiar (PGPAF).",
      provisional: false,
    },
    {
      norma: "Decreto nº 5.996/2006; MCR 10-15; Resolução CMN nº 5.312/2026",
      dispositivo: "MCR 10-15-3-c e MCR 10-15-14",
      url_oficial: URL_DECRETO_5996,
      resumo:
        "Exige CAF ativo no Pronaf na data de pagamento; operações prorrogadas usam a nova data de vencimento; veda linhas agroindústria, floresta e cotas-partes.",
      provisional: Boolean(regras.provisional),
    },
    {
      norma: "gov.br/mda — Limites anuais e ordem de abatimento PGPAF",
      dispositivo: "Orientações oficiais (11/02/2026)",
      url_oficial: URL_GOVBR_SERVICO_PGPAF,
      resumo:
        "Teto anual de R$ 5.000,00 (custeio) e R$ 2.000,00 (investimento) por agricultor(a)/instituição financeira/ano civil; abate Proagro Mais e bônus de adimplência antes de aplicar o PGPAF.",
      provisional: false,
    },
    {
      norma: "Decreto-Lei nº 79/1966; Portarias MAPA nº 934/2026 e nº 895/2026",
      dispositivo: "PGPM Safra 2026/2027",
      url_oficial: URL_DL_79,
      resumo:
        "Fixa os preços mínimos oficiais de produtos agropecuários por região/UF para referência dos instrumentos públicos de apoio à comercialização (CONAB).",
      provisional: false,
    },
  ];
}

/**
 * Lista produtos PGPAF mapeados para suas UFs ordenadas.
 */
export function listarProdutosPgpaf(paramsPayload) {
  const catalog = paramsPayload?.pgpm_pgpaf;
  if (!catalog || !Array.isArray(catalog.pgpaf)) return {};
  const map = new Map();
  for (const entry of catalog.pgpaf) {
    if (!map.has(entry.produto)) map.set(entry.produto, new Set());
    map.get(entry.produto).add(entry.uf);
  }
  const out = {};
  for (const prod of [...map.keys()].sort()) {
    out[prod] = [...map.get(prod)].sort();
  }
  return out;
}

/**
 * Lista produtos PGPM mapeados para suas UFs ordenadas.
 */
export function listarProdutosPgpm(paramsPayload) {
  const catalog = paramsPayload?.pgpm_pgpaf;
  if (!catalog || !Array.isArray(catalog.pgpm)) return {};
  const map = new Map();
  for (const entry of catalog.pgpm) {
    if (!map.has(entry.produto)) map.set(entry.produto, new Set());
    for (const uf of entry.ufs || []) map.get(entry.produto).add(uf);
  }
  const out = {};
  for (const prod of [...map.keys()].sort()) {
    out[prod] = [...map.get(prod)].sort();
  }
  return out;
}

/**
 * Executa o simulador PGPAF e comparador PGPM com aritmética BigInt pura.
 */
export function simularPgpmPgpaf(input, paramsPayload) {
  const catalog = paramsPayload?.pgpm_pgpaf;
  if (!catalog || !catalog.pgpaf_regras || !catalog.pgpaf_meta) {
    throw new Error("Catálogo PGPM/PGPAF ausente ou sem seção [pgpaf_regras].");
  }
  const meta = catalog.pgpaf_meta;
  const regras = catalog.pgpaf_regras;

  const uf = String(input?.uf ?? "BA").trim().toUpperCase();
  if (!VALID_UFS.has(uf)) {
    throw new Error(`UF inválida: '${uf}'.`);
  }
  const modalidade = String(input?.modalidade ?? "custeio").trim().toLowerCase();
  if (!VALID_MODALIDADES.has(modalidade)) {
    throw new Error("Modalidade PGPAF inválida. Use 'custeio' ou 'investimento'.");
  }
  const linhaPronaf = String(input?.linha_pronaf ?? "tradicional").trim().toLowerCase();
  if (!VALID_LINHAS_PRONAF.has(linhaPronaf)) {
    throw new Error(`Linha Pronaf inválida: '${linhaPronaf}'.`);
  }

  const parcelaIn = assertStrictNonNegDecimal(input?.valor_parcela_brl, "valor da parcela");
  const redProagroIn = assertStrictNonNegDecimal(input?.reducao_proagro_mais_brl, "redução Proagro Mais");
  const redAdimpIn = assertStrictNonNegDecimal(input?.reducao_bonus_adimplencia_brl, "bônus de adimplência");
  const jaUsadoIn = assertStrictNonNegDecimal(input?.bonus_ja_utilizado_ano_brl, "bônus já utilizado no ano");
  const partRendaIn = assertStrictNonNegDecimal(
    input?.participacao_produto_renda_pct,
    "participação do produto na renda",
    "100.00",
  );
  if (rCmp(partRendaIn, R_CEM) > 0) {
    throw new Error("Campo 'participação do produto na renda' não pode exceder 100%.");
  }

  const usarCestaFlag = assertStrictBool(input?.usar_cesta_investimento, "usar cesta no investimento", false);
  const possuiCafAtivo = assertStrictBool(input?.possui_caf_ativo, "CAF ativo", true);
  const pagtoEmDia = assertStrictBool(input?.pagamento_ate_vencimento, "pagamento até o vencimento", true);
  const pessoaFisica = assertStrictBool(input?.pessoa_fisica, "pessoa física", true);
  const ativNaoAgro = assertStrictBool(input?.atividade_nao_agropecuaria, "atividade não agropecuária", false);
  const oesteBa = assertStrictBool(input?.oeste_ba, "Oeste da Bahia", false);

  const precoRecebidoPgpafIn = assertOptionalNonNegDecimal(
    input?.preco_recebido_pgpaf_brl,
    "preço recebido PGPAF",
  );
  const precoRecebidoPgpmIn = assertOptionalNonNegDecimal(
    input?.preco_recebido_pgpm_brl,
    "preço recebido PGPM",
  );
  const qtdPgpmIn = assertOptionalPosDecimal(input?.quantidade_unidades_pgpm, "quantidade PGPM");

  const alertas = [];
  const motivos = [];
  const linhasExcluidas = new Set(regras.linhas_excluidas || []);

  if (!possuiCafAtivo) {
    motivos.push(
      "CAF ativo no Pronaf é obrigatório na data do pagamento (MCR 10-15-14; Resolução CMN nº 5.312/2026).",
    );
  }
  if (!pagtoEmDia) {
    motivos.push(
      "Pagamento fora do vencimento ou inadimplente perde o desconto PGPAF (operações prorrogadas consideram a nova data de vencimento — MCR 10-15-3-c).",
    );
  }
  if (!pessoaFisica) {
    motivos.push("Pessoa jurídica não é elegível ao PGPAF (exclusivo para pessoa física Pronaf).");
  }
  if (linhasExcluidas.has(linhaPronaf)) {
    motivos.push(
      `Linha Pronaf '${linhaPronaf}' não é elegível ao PGPAF (vedações: agroindústria, floresta e cotas-partes).`,
    );
  }
  if (modalidade === "investimento" && ativNaoAgro) {
    motivos.push("Investimento em atividade não agropecuária não é elegível ao desconto PGPAF.");
  }
  const elegivel = motivos.length === 0;

  const corte = rat(regras.investimento_corte_produto_principal_pct);
  const prodRaw = String(input?.produto_pgpaf ?? "").trim();
  const usarCesta =
    modalidade === "investimento" &&
    (usarCestaFlag ||
      rCmp(partRendaIn, corte) < 0 ||
      !prodRaw ||
      normalizeText(prodRaw) === CESTA_OFFICIAL_NAME);

  let criterio;
  let produtoConsiderado;
  let unidade = null;
  let encontrado = false;
  let precoGarantiaStr = null;
  let precoMercadoStr = null;
  let bonusPctTabelaStr;
  let cestaComponentes = [];
  let cestaRegraNota = null;

  if (usarCesta) {
    criterio = "cesta_oficial";
    produtoConsiderado = "Cesta de produtos";
    unidade = "NSA";
    const resolved = resolveCestaUf(catalog, uf);
    bonusPctTabelaStr = resolved.bonusCestaStr;
    encontrado = resolved.encontrado;
    cestaComponentes = resolved.componentes;
    cestaRegraNota = resolved.nota;
    if (
      modalidade === "investimento" &&
      !usarCestaFlag &&
      prodRaw &&
      rCmp(partRendaIn, corte) < 0
    ) {
      alertas.push(
        `No investimento, participação de ${fmtPctBr2(partRendaIn)}% ficou abaixo de ${fmtPctBr2(corte)}%: aplicada a cesta oficial de 4 produtos.`,
      );
    }
    if (!encontrado) {
      alertas.push(
        `A cesta oficial não consta para a UF ${uf} na ${meta.portaria}; o bônus vigente considerado na tabela é 0,00%.`,
      );
    }
  } else {
    criterio = "produto_principal";
    if (!prodRaw) {
      throw new Error("Informe 'produto_pgpaf' para modalidade custeio.");
    }
    const entry = findPgpafEntry(catalog, uf, prodRaw);
    if (entry !== null) {
      produtoConsiderado = entry.produto;
      unidade = entry.unidade;
      encontrado = true;
      precoGarantiaStr =
        entry.preco_garantia !== null && entry.preco_garantia !== undefined
          ? rFixed(rat(entry.preco_garantia), 2)
          : null;
      precoMercadoStr =
        entry.preco_mercado !== null && entry.preco_mercado !== undefined
          ? rFixed(rat(entry.preco_mercado), 2)
          : null;
      bonusPctTabelaStr = rFixed(rat(entry.bonus_pct), 2);
      if (normalizeText(entry.produto) === CESTA_OFFICIAL_NAME) {
        criterio = "cesta_oficial";
        const resolved = resolveCestaUf(catalog, uf);
        cestaComponentes = resolved.componentes;
        cestaRegraNota = resolved.nota;
        if (modalidade === "custeio") {
          alertas.push(
            "A 'Cesta de produtos' destina-se às operações de investimento (quando nenhum produto atinge 35% da renda); confirme o enquadramento com a instituição financeira.",
          );
        }
      }
    } else {
      produtoConsiderado = prodRaw;
      unidade = null;
      encontrado = false;
      bonusPctTabelaStr = "0.00";
      alertas.push(
        `O produto '${prodRaw}' não consta na ${meta.portaria} para a UF ${uf}; o bônus vigente considerado na tabela é 0,00%.`,
      );
    }
  }

  if (encontrado && rCmp(rat(bonusPctTabelaStr), R_ZERO) === 0) {
    alertas.push(`O bônus vigente na tabela para '${produtoConsiderado}'/${uf} é 0,00%.`);
  }

  const bonusPctAplicadoStr = elegivel ? bonusPctTabelaStr : "0.00";
  const bonusPctAplicado = rat(bonusPctAplicadoStr);

  const precoRecebidoInfStr =
    precoRecebidoPgpafIn !== null ? rFixed(precoRecebidoPgpafIn, 2) : null;
  const difGarantiaStr =
    precoRecebidoInfStr !== null && precoGarantiaStr !== null
      ? rFixed(rSub(rat(precoRecebidoInfStr), rat(precoGarantiaStr)), 2)
      : null;
  const difMercadoStr =
    precoRecebidoInfStr !== null && precoMercadoStr !== null
      ? rFixed(rSub(rat(precoRecebidoInfStr), rat(precoMercadoStr)), 2)
      : null;

  const parcelaStr = rFixed(parcelaIn, 2);
  const redProagroStr = rFixed(redProagroIn, 2);
  const redAdimpStr = rFixed(redAdimpIn, 2);
  const parcela = rat(parcelaStr);
  const redProagro = rat(redProagroStr);
  const redAdimp = rat(redAdimpStr);

  const baseCalculo = rMax(R_ZERO, rSub(rSub(parcela, redProagro), redAdimp));
  const baseCalculoStr = rFixed(baseCalculo, 2);
  const bonusBrutoStr = rFixed(rDiv(rMul(baseCalculo, bonusPctAplicado), R_CEM), 2);
  const bonusBruto = rat(bonusBrutoStr);

  const tetoAnualStr = rFixed(
    rat(modalidade === "custeio" ? regras.teto_anual_custeio : regras.teto_anual_investimento),
    2,
  );
  const tetoAnual = rat(tetoAnualStr);
  const jaUsadoStr = rFixed(jaUsadoIn, 2);
  const jaUsado = rat(jaUsadoStr);
  const tetoReman = rMax(R_ZERO, rSub(tetoAnual, jaUsado));
  const tetoRemanStr = rFixed(tetoReman, 2);

  const bonusEstimado = rMin(bonusBruto, tetoReman);
  const bonusEstimadoStr = rFixed(bonusEstimado, 2);
  const limitadoTeto = elegivel && rCmp(bonusBruto, tetoReman) > 0;
  const parcelaLiquidaStr = rFixed(rMax(R_ZERO, rSub(baseCalculo, bonusEstimado)), 2);

  if (rCmp(rAdd(redProagro, redAdimp), parcela) > 0) {
    alertas.push(
      "As reduções prévias (Proagro Mais + bônus de adimplência) superaram o valor da parcela; a base de cálculo do PGPAF foi limitada a R$ 0,00.",
    );
  }
  if (limitadoTeto) {
    alertas.push(
      `O desconto bruto calculado excedeu o teto anual remanescente de ${modalidade} (teto oficial por agricultor/instituição/ano civil).`,
    );
  }

  const antecipacaoNota =
    modalidade === "custeio"
      ? `Liquidação antecipada no custeio: permitida até ${regras.antecipacao_custeio_dias} dias antes do vencimento, após o início da colheita (confirme com a instituição financeira).`
      : `Liquidação antecipada no investimento: permitida até ${regras.antecipacao_investimento_dias} dias antes do vencimento (confirme com a instituição financeira).`;

  alertas.push(
    `Vigência da tabela PGPAF (${meta.portaria}): ${formatDateBr(meta.vigencia_inicio)} a ${formatDateBr(meta.vigencia_fim)} (mês de referência de preços: ${meta.mes_referencia_precos}).`,
  );

  const pgpafRes = {
    elegivel,
    motivos_inelegibilidade: motivos,
    modalidade,
    uf,
    criterio_calculo: criterio,
    produto_considerado: produtoConsiderado,
    unidade,
    produto_encontrado_na_portaria: encontrado,
    preco_garantia_brl: precoGarantiaStr,
    preco_mercado_brl: precoMercadoStr,
    preco_recebido_informado_brl: precoRecebidoInfStr,
    diferenca_preco_garantia_brl: difGarantiaStr,
    diferenca_preco_mercado_brl: difMercadoStr,
    bonus_pct_tabela: bonusPctTabelaStr,
    bonus_pct_aplicado: bonusPctAplicadoStr,
    cesta_componentes: cestaComponentes,
    cesta_regra_nota: cestaRegraNota,
    valor_parcela_brl: parcelaStr,
    reducao_proagro_mais_brl: redProagroStr,
    reducao_bonus_adimplencia_brl: redAdimpStr,
    base_calculo_apos_abatimentos_brl: baseCalculoStr,
    bonus_bruto_calculado_brl: bonusBrutoStr,
    teto_anual_brl: tetoAnualStr,
    bonus_ja_utilizado_ano_brl: jaUsadoStr,
    teto_anual_remanescente_brl: tetoRemanStr,
    bonus_estimado_brl: bonusEstimadoStr,
    limitado_pelo_teto: limitadoTeto,
    parcela_liquida_estimada_brl: parcelaLiquidaStr,
    antecipacao_dias_nota: antecipacaoNota,
    portaria: meta.portaria,
    dou_publicacao: meta.dou_publicacao,
    mes_referencia_precos: meta.mes_referencia_precos,
    vigencia_inicio: meta.vigencia_inicio,
    vigencia_fim: meta.vigencia_fim,
  };

  let pgpmRes = null;
  const prodPgpmRaw = String(input?.produto_pgpm ?? "").trim();
  if (prodPgpmRaw && precoRecebidoPgpmIn !== null) {
    const pgpmEntry = findPgpmEntry(catalog, uf, prodPgpmRaw, oesteBa);
    if (pgpmEntry === null) {
      throw new Error(
        `Produto PGPM '${prodPgpmRaw}' não encontrado para a UF ${uf} no catálogo '${catalog.meta.version}'.`,
      );
    }
    const pAntStr = rFixed(rat(pgpmEntry.preco_anterior), 2);
    const pMinStr = rFixed(rat(pgpmEntry.preco_minimo), 2);
    const pRecStr = rFixed(precoRecebidoPgpmIn, 2);
    const pMin = rat(pMinStr);
    const pRec = rat(pRecStr);

    const difUnit = rSub(pRec, pMin);
    const difUnitStr = rFixed(difUnit, 2);
    const difPctStr = rFixed(rDiv(rMul(difUnit, R_CEM), pMin), 2);
    const cmp = rCmp(difUnit, R_ZERO);
    const situacao = cmp < 0 ? "abaixo" : cmp > 0 ? "acima" : "igual";
    const abaixo = situacao === "abaixo";

    let valTotalDifStr = null;
    let valTotalRecStr = null;
    let valTotalMinStr = null;
    let qtdOut = null;
    if (qtdPgpmIn !== null) {
      qtdOut =
        typeof input.quantidade_unidades_pgpm === "string"
          ? rToPlainString(input.quantidade_unidades_pgpm.trim())
          : rToPlainString(qtdPgpmIn);
      valTotalDifStr = rFixed(rMul(rat(difUnitStr), qtdPgpmIn), 2);
      valTotalRecStr = rFixed(rMul(pRec, qtdPgpmIn), 2);
      valTotalMinStr = rFixed(rMul(pMin, qtdPgpmIn), 2);
    }

    if (abaixo) {
      alertas.push(
        `PGPM: preço recebido abaixo do mínimo oficial para ${pgpmEntry.produto} (${pgpmEntry.regiao}). Verifique avisos e leilões ativos da CONAB (AGF, PEP, PEPRO, EGF/Contrato de Opção); sujeito a disponibilidade orçamentária.`,
      );
    }

    pgpmRes = {
      produto: pgpmEntry.produto,
      regiao: pgpmEntry.regiao,
      especificacao: pgpmEntry.especificacao,
      unidade: pgpmEntry.unidade,
      portaria: pgpmEntry.portaria,
      vigencia_inicio: pgpmEntry.vigencia_inicio,
      vigencia_fim: pgpmEntry.vigencia_fim,
      preco_anterior_brl: pAntStr,
      preco_minimo_brl: pMinStr,
      preco_recebido_brl: pRecStr,
      diferenca_unitaria_brl: difUnitStr,
      diferenca_pct: difPctStr,
      abaixo_do_minimo: abaixo,
      situacao,
      quantidade_unidades: qtdOut,
      valor_total_diferenca_brl: valTotalDifStr,
      valor_total_recebido_brl: valTotalRecStr,
      valor_total_minimo_brl: valTotalMinStr,
      instrumentos_conab: abaixo ? [...INSTRUMENTOS_CONAB] : [],
      nota: pgpmEntry.nota ?? null,
    };
  } else if (prodPgpmRaw || precoRecebidoPgpmIn !== null) {
    alertas.push("Para o comparativo PGPM, informe ambos o produto e o preço recebido por unidade.");
  }

  return {
    versao_catalogo: catalog.meta.version,
    provisional: Boolean(catalog.meta.provisional || meta.provisional || regras.provisional),
    uf,
    pgpaf: pgpafRes,
    pgpm: pgpmRes,
    alertas,
    citacoes: buildCitacoes(catalog),
    aviso_legal: AVISO_LEGAL_CAMPO,
  };
}
