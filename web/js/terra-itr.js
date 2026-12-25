/**
 * Motor determinístico de Terra, ITR, Módulos Fiscais e Código Florestal.
 * Espelho exato de `src/campo_br/rules/terra_itr.py` com aritmética BigInt pura.
 */

import {
  AVISO_LEGAL_CAMPO,
  R_CEM,
  R_ZERO,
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

export const AMAZONIA_OCIDENTAL_UFS = new Set(["AC", "AM", "RO", "RR"]);
export const AMAZONIA_ORIENTAL_UFS_INTEGRAL = new Set(["PA", "AP", "TO", "MT"]);
export const PANTANAL_UFS = new Set(["MT", "MS"]);

const PORTE_MINIFUNDIO_MAX_EXCLUSIVO_MF = rat("1");
const PORTE_PEQUENA_MAX_MF = rat("4");
const PORTE_MEDIA_MAX_MF = rat("15");

const GU_COL_80 = rat("80");
const GU_COL_65 = rat("65");
const GU_COL_50 = rat("50");
const GU_COL_30 = rat("30");

const URL_CF88 = "https://www.planalto.gov.br/ccivil_03/constituicao/constituicao.htm";
const URL_LEI_9393 = "https://www.planalto.gov.br/ccivil_03/leis/l9393.htm";
const URL_LEI_4504 = "https://www.planalto.gov.br/ccivil_03/leis/l4504.htm";
const URL_LEI_8629 = "https://www.planalto.gov.br/ccivil_03/leis/l8629.htm";
const URL_LEI_12651 = "https://www.planalto.gov.br/ccivil_03/_ato2011-2014/2012/lei/l12651.htm";

const MF_SOURCE_AREA_OPERACIONAL = "area_operacional_ibge_fallback";
const MF_SOURCE_DISTRITO_ESTADUAL = "distrito_estadual_ref_fallback";
const MF_SOURCE_PARENT_MUNICIPALITY = "incra_parent_municipality_fallback";
const CODE_BOA_ESPERANCA_DO_NORTE = 5101837;

function classificarPorteFundiario(areaTotal, mfHa) {
  if (rCmp(areaTotal, rMul(PORTE_MINIFUNDIO_MAX_EXCLUSIVO_MF, mfHa)) < 0) return "minifundio";
  if (rCmp(areaTotal, rMul(PORTE_PEQUENA_MAX_MF, mfHa)) <= 0) return "pequena";
  if (rCmp(areaTotal, rMul(PORTE_MEDIA_MAX_MF, mfHa)) <= 0) return "media";
  return "grande";
}

function appendMfSourceAlerts(muni, alertas, citacoes) {
  if (muni.mf_source === MF_SOURCE_AREA_OPERACIONAL) {
    alertas.push(
      `ATENÇÃO: '${muni.name}/${muni.uf}' (IBGE ${muni.code_muni}) é um corpo hídrico operacional do IBGE sem imóveis rurais cadastrados no INCRA (mf_source=${muni.mf_source}). O módulo fiscal de ${muni.mf_ha} ha é apenas uma referência lindeira de fallback.`,
    );
  } else if (muni.mf_source === MF_SOURCE_DISTRITO_ESTADUAL) {
    alertas.push(
      `ATENÇÃO: '${muni.name}/${muni.uf}' (IBGE ${muni.code_muni}) é Distrito Estadual (art. 15 do ADCT), ausente na tabela municipal rural do INCRA 2013 (mf_source=${muni.mf_source}). Adotado o módulo fiscal referencial de ${muni.mf_ha} ha (capital Recife) apenas para simulação indicativa.`,
    );
    citacoes.push({
      norma: "ADCT (Constituição Federal de 1988)",
      dispositivo: "Art. 15",
      url_oficial: `${URL_CF88}#adct`,
      resumo: "Regime constitucional do Distrito Estadual de Fernando de Noronha.",
      provisional: false,
    });
  } else if (muni.mf_source === MF_SOURCE_PARENT_MUNICIPALITY) {
    alertas.push(
      `ATENÇÃO: '${muni.name}/${muni.uf}' (IBGE ${muni.code_muni}) é município recém-instalado (01/01/2025) sem linha própria na tabela INCRA 2013 (mf_source=${muni.mf_source}). Adotado o módulo fiscal de ${muni.mf_ha} ha com base nos municípios de origem (Sorriso/MT e Nova Ubiratã/MT).`,
    );
  }
}

function resolvePequenaGleba(muni, input, itr, alertas) {
  if (AMAZONIA_OCIDENTAL_UFS.has(muni.uf)) {
    if (input.imovel_no_pantanal === true) {
      alertas.push(
        `Override imovel_no_pantanal=True desconsiderado em ${muni.uf}: o município já pertence à Amazônia Ocidental.`,
      );
    }
    return ["amazonia_ocidental_pantanal", rat(itr.pequena_gleba_amazonia_ocidental_pantanal_ha)];
  }
  if (PANTANAL_UFS.has(muni.uf)) {
    if (input.imovel_no_pantanal === true) {
      return ["amazonia_ocidental_pantanal", rat(itr.pequena_gleba_amazonia_ocidental_pantanal_ha)];
    }
    if (input.imovel_no_pantanal == null && muni.bioma === "Pantanal") {
      alertas.push(
        `Limite de pequena gleba do Pantanal (${itr.pequena_gleba_amazonia_ocidental_pantanal_ha} ha) aplicado pelo bioma municipal predominante 'Pantanal' em ${muni.name}/${muni.uf}.`,
      );
      return ["amazonia_ocidental_pantanal", rat(itr.pequena_gleba_amazonia_ocidental_pantanal_ha)];
    }
  } else if (input.imovel_no_pantanal === true) {
    alertas.push(
      `Override imovel_no_pantanal=True desconsiderado para ${muni.uf}: a faixa legal do Pantanal aplica-se apenas a MT e MS.`,
    );
  }

  const isAmazoniaOriental =
    AMAZONIA_ORIENTAL_UFS_INTEGRAL.has(muni.uf) || (muni.uf === "MA" && Boolean(muni.amazonia_legal));
  if (isAmazoniaOriental) {
    return [
      "amazonia_oriental_poligono_secas",
      rat(itr.pequena_gleba_amazonia_oriental_poligono_secas_ha),
    ];
  }
  if (input.imovel_em_poligono_secas === true) {
    return [
      "amazonia_oriental_poligono_secas",
      rat(itr.pequena_gleba_amazonia_oriental_poligono_secas_ha),
    ];
  }
  if (input.imovel_em_poligono_secas == null && muni.semiarido) {
    alertas.push(
      `Limite de pequena gleba do Polígono das Secas (${itr.pequena_gleba_amazonia_oriental_poligono_secas_ha} ha) aplicado usando o recorte municipal do Semiárido como proxy conservadora.`,
    );
    return [
      "amazonia_oriental_poligono_secas",
      rat(itr.pequena_gleba_amazonia_oriental_poligono_secas_ha),
    ];
  }
  return ["demais_regioes", rat(itr.pequena_gleba_demais_regioes_ha)];
}

function resolveReservaLegalPct(muni, input, cf, alertas) {
  if (!muni.amazonia_legal) {
    if (input.vegetacao_floresta_amazonia !== null && input.vegetacao_floresta_amazonia !== undefined) {
      alertas.push(
        `Parâmetro vegetacao_floresta_amazonia desconsiderado: ${muni.name}/${muni.uf} está fora da Amazônia Legal (aplica-se ${cf.rl_demais_regioes_pct}%).`,
      );
    }
    return rat(cf.rl_demais_regioes_pct);
  }
  if (input.vegetacao_floresta_amazonia === true) return rat(cf.rl_amazonia_floresta_pct);
  if (input.vegetacao_floresta_amazonia === false) return rat(cf.rl_amazonia_cerrado_pct);

  if (muni.bioma === "Amazônia") {
    alertas.push(
      `Reserva Legal de ${cf.rl_amazonia_floresta_pct}% estimada pelo bioma municipal 'Amazônia' em ${muni.name}/${muni.uf}. Confirme no CAR/ZEE a fitofisionomia.`,
    );
    return rat(cf.rl_amazonia_floresta_pct);
  }
  if (muni.bioma === "Cerrado") {
    if (Number(muni.code_muni) === CODE_BOA_ESPERANCA_DO_NORTE) {
      alertas.push(
        "Boa Esperança do Norte/MT está em zona de transição Cerrado/Amazônia. Confirme a fitofisionomia real no CAR/ZEE antes de dimensionar a Reserva Legal.",
      );
    } else {
      alertas.push(
        `Reserva Legal de ${cf.rl_amazonia_cerrado_pct}% estimada pelo bioma municipal 'Cerrado' em ${muni.name}/${muni.uf}.`,
      );
    }
    return rat(cf.rl_amazonia_cerrado_pct);
  }
  alertas.push(
    `Bioma municipal '${muni.bioma}' dentro da Amazônia Legal (${muni.name}/${muni.uf}): aplicado percentual referencial conservador de ${cf.rl_amazonia_cerrado_pct}%.`,
  );
  return rat(cf.rl_amazonia_cerrado_pct);
}

function lookupItrFaixa(areaTotal, faixas) {
  for (const faixa of faixas) {
    const minOk = rCmp(areaTotal, rat(faixa.area_min_exclusiva_ha)) > 0;
    const maxOk = faixa.area_max_ha === null || rCmp(areaTotal, rat(faixa.area_max_ha)) <= 0;
    if (minOk && maxOk) return faixa;
  }
  throw new Error(`Nenhuma faixa de alíquota do ITR encontrada para ${rToPlainString(areaTotal)} ha.`);
}

function lookupItrAliquota(faixa, areaUtilizada, areaAproveitavel) {
  if (rCmp(areaAproveitavel, R_ZERO) === 0) return rat(faixa.gu_acima_80_pct);
  const utilScaled = rMul(areaUtilizada, R_CEM);
  if (rCmp(utilScaled, rMul(GU_COL_80, areaAproveitavel)) > 0) return rat(faixa.gu_acima_80_pct);
  if (rCmp(utilScaled, rMul(GU_COL_65, areaAproveitavel)) > 0) return rat(faixa.gu_acima_65_ate_80_pct);
  if (rCmp(utilScaled, rMul(GU_COL_50, areaAproveitavel)) > 0) return rat(faixa.gu_acima_50_ate_65_pct);
  if (rCmp(utilScaled, rMul(GU_COL_30, areaAproveitavel)) > 0) return rat(faixa.gu_acima_30_ate_50_pct);
  return rat(faixa.gu_ate_30_pct);
}

/**
 * Calcula módulos fiscais, porte fundiário, Reserva Legal, pequena gleba e ITR.
 */
export function calcularTerraItr(input, muni, paramsPayload, versionOrDate = null) {
  const params = selectParamsVersion(paramsPayload, versionOrDate);
  const itr = params.itr;
  const cf = params.codigo_florestal;

  const areaTotal = rat(input.area_total_ha);
  if (rCmp(areaTotal, R_ZERO) <= 0) {
    throw new Error("A área total (ha) deve ser maior que zero.");
  }
  const areaAppRl = rat(input.area_app_rl_protegida_ha ?? "0");
  const areaOutras = rat(input.area_outras_nao_tributaveis_ha ?? "0");
  const areaUtilizada = rat(input.area_utilizada_ha ?? "0");
  const mfHa = rat(muni.mf_ha);

  if (rCmp(rAdd(areaAppRl, areaOutras), areaTotal) > 0) {
    throw new Error("A soma de APP/RL e outras áreas não pode superar a área total do imóvel.");
  }

  const areaTributavel = rSub(areaTotal, areaAppRl);
  const areaAproveitavel = rSub(areaTributavel, areaOutras);
  if (rCmp(areaUtilizada, areaAproveitavel) > 0) {
    throw new Error("A área utilizada não pode superar a área aproveitável.");
  }

  const alertas = [];
  const citacoes = [
    {
      norma: "Constituição Federal de 1988",
      dispositivo: "Art. 153, § 4º, inciso II",
      url_oficial: URL_CF88,
      resumo: "Imunidade do ITR sobre pequenas glebas rurais exploradas pelo proprietário que não possua outro imóvel.",
      provisional: false,
    },
    {
      norma: "Lei nº 9.393/1996",
      dispositivo: "Arts. 2º, 10, 11 e Anexo",
      url_oficial: URL_LEI_9393,
      resumo: "Limites de pequena gleba rural (100/50/30 ha), áreas tributável/aproveitável, VTNt, GU e matriz 6x5.",
      provisional: Boolean(itr.provisional),
    },
    {
      norma: "Lei nº 4.504/1964 (Estatuto da Terra)",
      dispositivo: "Art. 4º, IV",
      url_oficial: URL_LEI_4504,
      resumo: "Conceito legal de minifúndio (imóvel rural inferior a 1 módulo fiscal).",
      provisional: false,
    },
    {
      norma: "Lei nº 8.629/1993",
      dispositivo: "Art. 4º",
      url_oficial: URL_LEI_8629,
      resumo: "Classificação fundiária em módulos fiscais: pequena (1–4 MF), média (>4–15 MF) e grande (>15 MF).",
      provisional: false,
    },
    {
      norma: "Lei nº 12.651/2012 (Código Florestal)",
      dispositivo: "Art. 12",
      url_oficial: URL_LEI_12651,
      resumo: "Percentuais mínimos de Reserva Legal (Amazônia Legal: 80% floresta / 35% cerrado; demais regiões: 20%).",
      provisional: Boolean(cf.provisional),
    },
  ];

  appendMfSourceAlerts(muni, alertas, citacoes);

  const modulosFiscais = rFixed(rDiv(areaTotal, mfHa), 4);
  const porteFundiario = classificarPorteFundiario(areaTotal, mfHa);

  const rlPct = resolveReservaLegalPct(muni, input, cf, alertas);
  const rlAreaObrigatoria = rDiv(rMul(areaTotal, rlPct), R_CEM);
  const rlAreaObrigatoriaStr = rFixed(rlAreaObrigatoria, 2);
  const rlArt67Elegivel = rCmp(areaTotal, rMul(rat(cf.art67_max_modulos_fiscais), mfHa)) <= 0;

  if (rlArt67Elegivel) {
    citacoes.push({
      norma: "Lei nº 12.651/2012 (Código Florestal)",
      dispositivo: "Art. 67",
      url_oficial: URL_LEI_12651,
      resumo: `Imóveis com até ${cf.art67_max_modulos_fiscais} MF em ${formatDateBr(cf.marco_temporal_consolidacao)} podem constituir RL com a vegetação nativa existente naquela data.`,
      provisional: Boolean(cf.provisional),
    });
  }

  let rlDeficit = null;
  let rlExcedente = null;
  if (input.area_rl_existente_ha !== null && input.area_rl_existente_ha !== undefined && input.area_rl_existente_ha !== "") {
    const diff = rSub(rat(rlAreaObrigatoriaStr), rat(input.area_rl_existente_ha));
    if (rCmp(diff, R_ZERO) > 0) {
      rlDeficit = rFixed(diff, 2);
      rlExcedente = "0.00";
      if (rlArt67Elegivel) {
        alertas.push(
          `Déficit nominal de Reserva Legal de ${rlDeficit} ha frente à regra geral (${rFixed(rlPct, 2)}%). Como o imóvel tem até ${cf.art67_max_modulos_fiscais} MF, pode ser elegível ao art. 67 da Lei nº 12.651/2012 (marco ${formatDateBr(cf.marco_temporal_consolidacao)}).`,
        );
      }
    } else {
      rlDeficit = "0.00";
      rlExcedente = rFixed(rNeg(diff), 2);
    }
  }

  const [pequenaGlebaRegiao, pequenaGlebaLimite] = resolvePequenaGleba(muni, input, itr, alertas);
  const possuiOutro = Boolean(input.possui_outro_imovel);
  const explFamilia = input.exploracao_proprietario_ou_familia !== false;
  const dentroLimiteGleba = rCmp(areaTotal, pequenaGlebaLimite) <= 0;
  const pequenaGlebaImune = dentroLimiteGleba && !possuiOutro && explFamilia;

  if (dentroLimiteGleba && !pequenaGlebaImune) {
    const motivos = [];
    if (possuiOutro) motivos.push("o proprietário possui outro imóvel rural");
    if (!explFamilia) motivos.push("não há exploração exclusiva pelo proprietário ou família");
    alertas.push(
      `Área (${rToPlainString(areaTotal)} ha) dentro do limite regional da pequena gleba (${rFixed(pequenaGlebaLimite, 2)} ha), porém sem imunidade do ITR porque ${motivos.join(" e ")}.`,
    );
  }

  if (rCmp(areaOutras, R_ZERO) > 0) {
    alertas.push(
      "Outras áreas foram deduzidas da área aproveitável, mantendo-as na base tributável (tratamento conservador de benfeitorias úteis/necessárias, art. 10, § 1º, IV, Lei nº 9.393/1996).",
    );
  }

  let guPct;
  if (rCmp(areaAproveitavel, R_ZERO) === 0) {
    guPct = "100.00";
    alertas.push(
      rCmp(areaTributavel, R_ZERO) === 0
        ? "100% da área está em APP/RL ou área protegida (área tributável e aproveitável iguais a 0 ha). Aplicada faixa GU > 80% sem divisão por zero (art. 11, § 1º, Lei nº 9.393/1996)."
        : "Área aproveitável igual a 0 ha. Aplicada faixa GU > 80% sem divisão por zero (art. 11, § 1º, Lei nº 9.393/1996).",
    );
  } else {
    guPct = rFixed(rDiv(rMul(areaUtilizada, R_CEM), areaAproveitavel), 2);
  }

  const faixa = lookupItrFaixa(areaTotal, itr.faixas_aliquota);
  const aliquota = lookupItrAliquota(faixa, areaUtilizada, areaAproveitavel);

  let vtntBrl = null;
  let itrBrutoBrl = null;
  let itrDevidoBrl = null;
  let itrMinimoAplicado = false;

  if (input.vtn_total_brl !== null && input.vtn_total_brl !== undefined && input.vtn_total_brl !== "") {
    const vtnTotal = rat(input.vtn_total_brl);
    const vtntStr = rFixed(rDiv(rMul(vtnTotal, areaTributavel), areaTotal), 2);
    const itrBrutoStr = rFixed(rDiv(rMul(rat(vtntStr), aliquota), R_CEM), 2);
    const impostoMinStr = rFixed(rat(itr.imposto_minimo), 2);
    vtntBrl = vtntStr;
    itrBrutoBrl = itrBrutoStr;
    if (pequenaGlebaImune) {
      itrDevidoBrl = "0.00";
    } else if (rCmp(rat(itrBrutoStr), R_ZERO) > 0 && rCmp(rat(itrBrutoStr), rat(impostoMinStr)) < 0) {
      itrDevidoBrl = impostoMinStr;
      itrMinimoAplicado = true;
      alertas.push(
        `Aplicado imposto mínimo legal de ${rFormatBrl(impostoMinStr)} (art. 11, § 2º, Lei nº 9.393/1996), pois o ITR bruto (${rFormatBrl(itrBrutoStr)}) é superior a R$ 0,00 e inferior ao piso normativo.`,
      );
    } else {
      itrDevidoBrl = itrBrutoStr;
    }
  }

  return {
    versao_parametros: params.meta.version,
    provisional: Boolean(itr.provisional || cf.provisional),
    municipio: muni,
    mf_ha: rToPlainString(mfHa),
    mf_source: muni.mf_source,
    modulos_fiscais: modulosFiscais,
    porte_fundiario: porteFundiario,
    rl_percentual_obrigatorio: rFixed(rlPct, 2),
    rl_area_obrigatoria_ha: rlAreaObrigatoriaStr,
    rl_art67_elegivel: rlArt67Elegivel,
    rl_marco_temporal_consolidacao: cf.marco_temporal_consolidacao,
    rl_deficit_ha: rlDeficit,
    rl_excedente_ha: rlExcedente,
    pequena_gleba_regiao: pequenaGlebaRegiao,
    pequena_gleba_limite_ha: rFixed(pequenaGlebaLimite, 2),
    pequena_gleba_imune: pequenaGlebaImune,
    area_tributavel_ha: rToPlainString(areaTributavel),
    area_aproveitavel_ha: rToPlainString(areaAproveitavel),
    vtnt_brl: vtntBrl,
    grau_utilizacao_pct: guPct,
    aliquota_itr_pct: rFixed(aliquota, 2),
    itr_bruto_brl: itrBrutoBrl,
    itr_devido_brl: itrDevidoBrl,
    itr_minimo_aplicado: itrMinimoAplicado,
    alertas,
    citacoes,
    aviso_legal: AVISO_LEGAL_CAMPO,
  };
}
