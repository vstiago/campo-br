/**
 * Orquestrador Raio-X do Produtor Rural em 60s e parser/builder de deep-links `#s=`.
 * Espelho exato de `src/campo_br/rules/raio_x.py` (100% Zero-PII e BigInt).
 */

import { calcularCreditoSafra } from "./credito-safra.js";
import { calcularFunrural } from "./funrural.js";
import {
  AVISO_LEGAL_CAMPO,
  R_CEM,
  R_ZERO,
  fmtPctBr,
  formatDateBr,
  rCmp,
  rFixed,
  rFormatBrl,
  rMul,
  rToPlainString,
  rat,
  selectParamsVersion,
} from "./money.js";
import { assertNoRuralPii } from "./pii.js";
import { calcularReformaRural } from "./reforma-rural.js";
import { calcularTerraItr } from "./terra-itr.js";
import { buildHistoricoClimatico, consultarZarcOffline, listarCulturasDoShard } from "./zarc.js";

const SEVERIDADE_RANK = { critico: 0, alto: 1, medio: 2, info: 3 };
const REFORMA_PROXIMIDADE_PCT = rat("80");
const S2ID_SECA_ALTO_MIN = 5;

const PERFIL_FUNRURAL_MAP = {
  pf_familiar_caf: "segurado_especial",
  pf_produtor: "pf_contribuinte_individual",
  pj_rural: "pj_rural",
};

const TIPO_PESSOA_MAP = {
  pf_familiar_caf: "pf",
  pf_produtor: "pf",
  pj_rural: "pj",
};

export const SAFE_DEEPLINK_KEYS = new Set([
  "m",
  "a",
  "r",
  "pr",
  "f",
  "pf",
  "tp",
  "cfv",
  "crv",
  "c",
  "s",
  "yr",
  "v",
  "t",
]);

const NUMERIC_DEEPLINK_KEYS = new Set(["m", "a", "r", "pr", "f", "yr"]);

/**
 * Codifica um objeto de estado estrito (Zero-PII) no formato `#s=...`.
 */
export function buildSafeDeeplink(basePrefix, modulo, state) {
  const clean = {};
  const checkObj = {};
  for (const [k, v] of Object.entries(state || {})) {
    if (v === undefined || v === null || v === "") continue;
    if (!SAFE_DEEPLINK_KEYS.has(k)) {
      throw new Error(`Chave não permitida no deep-link #s=: '${k}'.`);
    }
    const strVal = String(v);
    clean[k] = strVal;
    checkObj[k] = NUMERIC_DEEPLINK_KEYS.has(k) ? "" : strVal;
  }
  assertNoRuralPii(checkObj, "Deep-link #s= bloqueado");
  const qs = new URLSearchParams(clean).toString();
  const prefix = String(basePrefix || "").replace(/\/+$/, "");
  return modulo ? `${prefix}/${modulo}/#s=${qs}` : `#s=${qs}`;
}

/**
 * Lê e valida fragmentos `#s=` da URL (Zero-PII).
 */
export function parseSafeDeeplinkHash(hashStr) {
  const raw = String(hashStr ?? "");
  const idx = raw.indexOf("s=");
  if (idx === -1) return null;
  const encoded = raw.slice(idx + 2);
  const params = new URLSearchParams(encoded);
  const parsed = {};
  const checkObj = {};
  for (const [k, v] of params.entries()) {
    if (!SAFE_DEEPLINK_KEYS.has(k)) continue;
    parsed[k] = v;
    checkObj[k] = NUMERIC_DEEPLINK_KEYS.has(k) ? "" : v;
  }
  assertNoRuralPii(checkObj, "Parâmetro de link bloqueado");
  return parsed;
}

function selecionarTrilha(input, credito) {
  if (input.modo_visao && input.modo_visao !== "auto") {
    return [input.modo_visao, `Trilha '${input.modo_visao}' selecionada explicitamente.`];
  }
  if (
    input.perfil_produtor !== "pj_rural" &&
    (credito.enquadramento_plano_safra === "pronaf" || credito.atende_criterios_area_renda_pronaf)
  ) {
    return [
      "familiar",
      "Perfil PF dentro dos critérios de área (módulos fiscais), receita bruta anual e origem agropecuária da agricultura familiar (PRONAF).",
    ];
  }
  return [
    "medio_empresarial",
    "Imóvel, receita bruta anual ou natureza jurídica acima dos critérios de agricultura familiar.",
  ];
}

/**
 * Executa o diagnóstico completo Raio-X do Produtor Rural (5 módulos + alertas rankeados).
 */
export function calcularRaioX(input, muni, paramsPayload, zarcShard = null, options = {}) {
  assertNoRuralPii(
    {
      code_muni: input.code_muni,
      cultura_principal: input.cultura_principal || "",
      solo: input.solo || "",
    },
    "Entrada Raio-X bloqueada",
  );

  const params = selectParamsVersion(paramsPayload, options.versionOrDate || input.params_version || null);
  const perfilProdutor = input.perfil_produtor || "pf_produtor";
  const perfilFunrural = PERFIL_FUNRURAL_MAP[perfilProdutor] || "pf_contribuinte_individual";
  const tipoPessoa = TIPO_PESSOA_MAP[perfilProdutor] || "pf";
  const possuiCaf =
    perfilProdutor === "pf_familiar_caf" ? true : Boolean(input.possui_caf_ativo);
  const possuiCar = Boolean(input.possui_car_validado);
  const anoRef =
    input.ano_referencia !== null && input.ano_referencia !== undefined && input.ano_referencia !== ""
      ? Number(input.ano_referencia)
      : Number(String(params.meta.effective_from).slice(0, 4));
  const baseUrl = options.baseUrl ?? "";

  const terra = calcularTerraItr(
    {
      code_muni: muni.code_muni,
      area_total_ha: input.area_total_ha,
      possui_outro_imovel: false,
      exploracao_proprietario_ou_familia: true,
    },
    muni,
    paramsPayload,
    params.meta.version,
  );

  const funrural = calcularFunrural(
    {
      perfil: perfilFunrural,
      ano_referencia: anoRef,
      receita_bruta_anual_brl: input.receita_bruta_anual_brl,
      folha_salarial_anual_brl: input.folha_salarial_anual_brl || "0",
    },
    paramsPayload,
    params.meta.version,
  );

  const reforma = calcularReformaRural(
    {
      tipo_pessoa: tipoPessoa,
      receita_bruta_anual_brl: input.receita_bruta_anual_brl,
      produtor_integrado: Boolean(input.produtor_integrado),
      optar_regime_regular: Boolean(input.optar_regime_regular),
    },
    paramsPayload,
    params.meta.version,
  );

  const credito = calcularCreditoSafra(
    {
      code_muni: muni.code_muni,
      area_total_ha: input.area_total_ha,
      renda_bruta_anual_brl: input.receita_bruta_anual_brl,
      pct_renda_agropecuaria: input.percentual_renda_agropecuaria_pct ?? "100",
      possui_caf_ativo: possuiCaf,
      possui_car_validado: possuiCar,
      valor_financiado_brl: input.valor_financiado_brl || "100000",
      prazo_total_meses: input.prazo_total_meses || 36,
      carencia_meses: input.carencia_meses || 6,
      sistema_amortizacao: input.sistema_amortizacao || "sac",
      juros_na_carencia: input.juros_na_carencia || "pagar",
    },
    muni,
    paramsPayload,
    params.meta.version,
  );

  const historico = buildHistoricoClimatico(muni, []);
  const culturasDisponiveis = zarcShard ? listarCulturasDoShard(zarcShard, muni.code_muni) : [];
  const zarc = input.cultura_principal
    ? consultarZarcOffline(muni, zarcShard, {
        cultura: input.cultura_principal,
        solo: input.solo || null,
      })
    : null;

  const [trilha, trilhaMotivo] = selecionarTrilha(input, credito);
  const rStr = rFixed(rat(input.receita_bruta_anual_brl), 2);
  const aStr = rToPlainString(rat(input.area_total_ha));
  const prStr = rToPlainString(rat(input.percentual_renda_agropecuaria_pct ?? "100"));

  const deeplinks = {
    "terra-itr": buildSafeDeeplink(baseUrl, "terra-itr", {
      m: muni.code_muni,
      a: aStr,
      t: trilha,
      v: params.meta.version,
    }),
    funrural: buildSafeDeeplink(baseUrl, "funrural", {
      pf: perfilFunrural,
      r: rStr,
      ...(input.folha_salarial_anual_brl ? { f: rFixed(rat(input.folha_salarial_anual_brl), 2) } : {}),
      yr: anoRef,
      t: trilha,
      v: params.meta.version,
    }),
    "reforma-rural": buildSafeDeeplink(baseUrl, "reforma-rural", {
      tp: tipoPessoa,
      r: rStr,
      t: trilha,
      v: params.meta.version,
    }),
    "credito-safra": buildSafeDeeplink(baseUrl, "credito-safra", {
      m: muni.code_muni,
      a: aStr,
      r: rStr,
      pr: prStr,
      cfv: possuiCaf ? "1" : "0",
      crv: possuiCar ? "1" : "0",
      ...(input.cultura_principal ? { c: input.cultura_principal } : {}),
      t: trilha,
      v: params.meta.version,
    }),
    zarc: buildSafeDeeplink(baseUrl, "zarc", {
      m: muni.code_muni,
      ...(input.cultura_principal ? { c: input.cultura_principal } : {}),
      ...(input.solo ? { s: input.solo } : {}),
      t: trilha,
      v: params.meta.version,
    }),
  };

  const alertas = [];
  if (funrural.prazo_opcao) {
    alertas.push({
      severidade: funrural.prazo_opcao.data_limite ? "critico" : "alto",
      modulo: "funrural",
      titulo: `Prazo irretratável FUNRURAL (${formatDateBr(funrural.prazo_opcao.data_limite)})`,
      detalhe: `${funrural.prazo_opcao.descricao} Opção mais econômica estimada: ${funrural.opcao_mais_economica} (economia de ${rFormatBrl(funrural.economia_anual_brl)}/ano).`,
      data_limite: funrural.prazo_opcao.data_limite,
      provisional: funrural.prazo_opcao.provisional,
      deeplink: deeplinks.funrural,
    });
  }
  if (funrural.aliquota_mar_dez_provisoria) {
    alertas.push({
      severidade: "alto",
      modulo: "funrural",
      titulo: "FUNRURAL mar-dez/2027 provisório (LC nº 239/2026)",
      detalhe: `Alíquota projetada de ${fmtPctBr(funrural.aliquota_mar_dez_pct)}% aguarda IN RFB.`,
      data_limite: params.funrural.data_vigencia_lc239,
      provisional: true,
      deeplink: deeplinks.funrural,
    });
  }
  if (reforma.enquadramento === "contribuinte_obrigatorio") {
    alertas.push({
      severidade: "critico",
      modulo: "reforma-rural",
      titulo: "Contribuinte obrigatório do IBS/CBS (LC nº 214/2025)",
      detalhe: `Receita anual (${rFormatBrl(reforma.receita_bruta_anual_brl)}) atingiu ou superou ${rFormatBrl(reforma.limite_nao_contribuinte_brl)}. Início previsto: ${formatDateBr(reforma.inicio_cobranca_efetiva)}.`,
      data_limite: reforma.inicio_cobranca_efetiva,
      provisional: reforma.provisional,
      deeplink: deeplinks["reforma-rural"],
    });
  } else if (
    rCmp(
      rMul(rat(reforma.receita_bruta_anual_brl), R_CEM),
      rMul(rat(reforma.limite_nao_contribuinte_brl), REFORMA_PROXIMIDADE_PCT),
    ) >= 0
  ) {
    alertas.push({
      severidade: "medio",
      modulo: "reforma-rural",
      titulo: "Receita próxima ao corte IBS/CBS (R$ 3,6M)",
      detalhe: `Utilizou ${fmtPctBr(reforma.percentual_limite_utilizado_pct)}% do limite de não contribuinte.`,
      data_limite: null,
      provisional: reforma.provisional,
      deeplink: deeplinks["reforma-rural"],
    });
  }
  if (reforma.dispensa_cnpj_aplicavel) {
    alertas.push({
      severidade: "info",
      modulo: "reforma-rural",
      titulo: `Dispensa de CNPJ técnico até ${formatDateBr(reforma.dispensa_cnpj_ate)}`,
      detalhe: "PF não contribuinte fora do regime regular mantém dispensa legal de CNPJ técnico.",
      data_limite: reforma.dispensa_cnpj_ate,
      provisional: false,
      deeplink: deeplinks["reforma-rural"],
    });
  }
  if (credito.atende_criterios_area_renda_pronaf && !credito.possui_caf_ativo) {
    alertas.push({
      severidade: "alto",
      modulo: "credito-safra",
      titulo: "CAF/DAP pendente para acessar PRONAF",
      detalhe: "Área, renda e origem rural atendem ao PRONAF, mas é necessário CAF/DAP ativo.",
      data_limite: null,
      provisional: false,
      deeplink: deeplinks["credito-safra"],
    });
  } else {
    alertas.push({
      severidade: "info",
      modulo: "credito-safra",
      titulo: `Plano Safra ${credito.safra}: ${credito.enquadramento_plano_safra.toUpperCase()}`,
      detalhe: `Linha de referência '${credito.simulacao.linha_nome}' com taxa nominal de ${fmtPctBr(credito.simulacao.taxa_nominal_anual_pct)}% a.a.`,
      data_limite: null,
      provisional: credito.provisional,
      deeplink: deeplinks["credito-safra"],
    });
  }
  if (terra.rl_art67_elegivel) {
    alertas.push({
      severidade: "info",
      modulo: "terra-itr",
      titulo: "Elegível à consolidação de Reserva Legal (art. 67)",
      detalhe: `Imóvel com ${fmtPctBr(terra.modulos_fiscais)} MF (marco ${formatDateBr(terra.rl_marco_temporal_consolidacao)}).`,
      data_limite: null,
      provisional: false,
      deeplink: deeplinks["terra-itr"],
    });
  }
  if (historico.alerta_historico_seca) {
    alertas.push({
      severidade: historico.s2id_seca_count >= S2ID_SECA_ALTO_MIN ? "alto" : "medio",
      modulo: "zarc",
      titulo: `${historico.s2id_seca_count} decreto(s) históricos de estiagem/seca`,
      detalhe: `Município ${muni.name}/${muni.uf} possui histórico S2iD/DOU de seca. Priorize janelas de risco 20%.`,
      data_limite: null,
      provisional: false,
      deeplink: deeplinks.zarc,
    });
  }
  if (zarc?.contem_safra_fallback) {
    alertas.push({
      severidade: "alto",
      modulo: "zarc",
      titulo: "ZARC utilizando fallback de safra anterior",
      detalhe: `Janelas retornadas incluem ${zarc.safras_encontradas.join(", ")}. Confirme portaria vigente no MAPA.`,
      data_limite: null,
      provisional: false,
      deeplink: deeplinks.zarc,
    });
  }
  if (rCmp(rat(input.receita_bruta_anual_brl || "0"), R_ZERO) === 0) {
    alertas.push({
      severidade: "info",
      modulo: "raio-x",
      titulo: "Receita bruta informada é R$ 0,00",
      detalhe: "Informe a receita bruta anual estimada para comparar FUNRURAL e Reforma Tributária.",
      data_limite: null,
      provisional: false,
      deeplink: deeplinks.funrural,
    });
  }

  alertas.sort((a, b) => {
    const rDiff = SEVERIDADE_RANK[a.severidade] - SEVERIDADE_RANK[b.severidade];
    if (rDiff !== 0) return rDiff;
    const da = a.data_limite || "9999-12-31";
    const db = b.data_limite || "9999-12-31";
    if (da !== db) return da.localeCompare(db);
    return a.titulo.localeCompare(b.titulo, "pt-BR");
  });

  const shareHash = buildSafeDeeplink("", "", {
    m: muni.code_muni,
    a: aStr,
    r: rStr,
    pr: prStr,
    ...(input.folha_salarial_anual_brl ? { f: rFixed(rat(input.folha_salarial_anual_brl), 2) } : {}),
    pf: perfilFunrural,
    tp: tipoPessoa,
    cfv: possuiCaf ? "1" : "0",
    crv: possuiCar ? "1" : "0",
    ...(input.cultura_principal ? { c: input.cultura_principal } : {}),
    ...(input.solo ? { s: input.solo } : {}),
    yr: anoRef,
    v: params.meta.version,
    t: trilha,
  });

  return {
    versao_parametros: params.meta.version,
    provisional: Boolean(terra.provisional || funrural.provisional || reforma.provisional || credito.provisional),
    municipio: muni,
    trilha_recomendada: trilha,
    trilha_motivo: trilhaMotivo,
    terra_itr: terra,
    funrural,
    reforma_rural: reforma,
    credito_safra: credito,
    zarc,
    historico_climatico: historico,
    culturas_disponiveis: culturasDisponiveis,
    alertas,
    deeplinks,
    share_hash: shareHash,
    aviso_legal: AVISO_LEGAL_CAMPO,
  };
}
