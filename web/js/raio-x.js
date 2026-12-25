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

const VALID_PF_VALUES = new Set(["pf_contribuinte_individual", "pj_rural", "segurado_especial"]);
const VALID_TP_VALUES = new Set(["pf", "pj"]);
const VALID_BOOL_DIGITS = new Set(["0", "1"]);
const VALID_YR_VALUES = new Set(["2026", "2027"]);
const VALID_TRACK_VALUES = new Set(["auto", "familiar", "medio_empresarial", "tecnico"]);
const VALID_VERSION_RE = /^\d{4}-\d{2}$/;
const IBGE_CODE_RE = /^\d{7}$/;
const DECIMAL_ASCII_RE = /^\d+(?:\.\d+)?$/;
const HASH_S_RE = /(?:^|[#&])s=([^#]*)/;

const NUMERIC_MAX = {
  a: rat("100000000"),
  r: rat("1000000000000"),
  pr: rat("100"),
  f: rat("1000000000000"),
};

function validateDeeplinkEntry(key, rawValue) {
  const strVal = String(rawValue);
  if (key === "m") {
    if (!IBGE_CODE_RE.test(strVal)) {
      throw new Error(`Parâmetro 'm' inválido no deep-link #s=: esperado código IBGE de 7 dígitos.`);
    }
    return strVal;
  }
  if (key === "yr") {
    if (!VALID_YR_VALUES.has(strVal)) {
      throw new Error(`Parâmetro 'yr' inválido no deep-link #s=: '${strVal}'.`);
    }
    return strVal;
  }
  if (Object.hasOwn(NUMERIC_MAX, key)) {
    if (!DECIMAL_ASCII_RE.test(strVal)) {
      throw new Error(`Parâmetro numérico '${key}' inválido no deep-link #s=.`);
    }
    const val = rat(strVal);
    if (key === "a" && rCmp(val, R_ZERO) <= 0) {
      throw new Error("Parâmetro 'a' (área) deve ser maior que zero no deep-link #s=.");
    }
    if (rCmp(val, NUMERIC_MAX[key]) > 0) {
      throw new Error(`Parâmetro '${key}' fora da faixa permitida no deep-link #s=.`);
    }
    return strVal;
  }
  if (key === "pf") {
    if (!VALID_PF_VALUES.has(strVal)) {
      throw new Error(`Parâmetro 'pf' inválido no deep-link #s=: '${strVal}'.`);
    }
    return strVal;
  }
  if (key === "tp") {
    if (!VALID_TP_VALUES.has(strVal)) {
      throw new Error(`Parâmetro 'tp' inválido no deep-link #s=: '${strVal}'.`);
    }
    return strVal;
  }
  if (key === "cfv" || key === "crv") {
    if (!VALID_BOOL_DIGITS.has(strVal)) {
      throw new Error(`Parâmetro '${key}' inválido no deep-link #s=: esperado '0' ou '1'.`);
    }
    return strVal;
  }
  if (key === "t") {
    if (!VALID_TRACK_VALUES.has(strVal)) {
      throw new Error(`Parâmetro 't' inválido no deep-link #s=: '${strVal}'.`);
    }
    return strVal;
  }
  if (key === "v") {
    if (!VALID_VERSION_RE.test(strVal)) {
      throw new Error(`Parâmetro 'v' inválido no deep-link #s=: '${strVal}'.`);
    }
    return strVal;
  }
  // Campos textuais livres permitidos (c, s): passam estritamente pela guarda PII rural.
  assertNoRuralPii({ [key]: strVal }, "Parâmetro de deep-link #s= bloqueado");
  return strVal;
}

/**
 * Codifica um objeto de estado estrito (Zero-PII) no formato `#s=...`.
 */
export function buildSafeDeeplink(basePrefix, modulo, state) {
  const clean = {};
  for (const [k, v] of Object.entries(state || {})) {
    if (v === undefined || v === null || v === "") continue;
    if (!SAFE_DEEPLINK_KEYS.has(k)) {
      throw new Error(`Chave não permitida no deep-link #s=: '${k}'.`);
    }
    clean[k] = validateDeeplinkEntry(k, v);
  }
  const qs = new URLSearchParams(clean).toString();
  const prefix = String(basePrefix || "").replace(/\/+$/, "");
  return modulo ? `${prefix}/${modulo}/#s=${qs}` : `#s=${qs}`;
}

/**
 * Lê e valida fragmentos `#s=` da URL (Zero-PII).
 */
export function parseSafeDeeplinkHash(hashStr) {
  const raw = String(hashStr ?? "");
  const match = HASH_S_RE.exec(raw);
  if (!match) return null;
  const params = new URLSearchParams(match[1]);
  const parsed = {};
  for (const [k, v] of params.entries()) {
    if (!SAFE_DEEPLINK_KEYS.has(k)) continue;
    parsed[k] = validateDeeplinkEntry(k, v);
  }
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
  if (perfilProdutor === "pf_familiar_caf") {
    const maxMf = rat(params.plano_safra.pronaf_max_modulos_fiscais);
    const limiteAreaMf = rMul(maxMf, rat(muni.mf_ha));
    const prazoJan = formatDateBr(params.funrural.prazo_opcao_janeiro_2027);
    if (rCmp(rat(input.area_total_ha), limiteAreaMf) > 0) {
      alertas.push({
        severidade: "alto",
        modulo: "funrural",
        titulo: "Revisar enquadramento de Segurado Especial (> limite MF)",
        detalhe: `A área informada (${fmtPctBr(aStr)} ha) excede o limite exato de ${fmtPctBr(rToPlainString(maxMf))} módulos fiscais (${fmtPctBr(rToPlainString(limiteAreaMf))} ha em ${muni.name}/${muni.uf}, Lei nº 11.326/2006 e Lei nº 8.212/1991, art. 12, VII). Confirme eventual migração para 'pf_produtor' (prazo FUNRURAL 2027: ${prazoJan}).`,
        data_limite: null,
        provisional: false,
        deeplink: deeplinks.funrural,
      });
    }
    const rbaVal = rat(input.receita_bruta_anual_brl || "0");
    const limitePronaf = rat(params.plano_safra.pronaf_limite_renda_bruta_anual);
    const limiteReforma = rat(params.reforma_rural.limite_nao_contribuinte_anual);
    if (rCmp(rbaVal, limitePronaf) > 0 || rCmp(rbaVal, limiteReforma) >= 0) {
      const reformaExtra =
        rCmp(rbaVal, limiteReforma) >= 0
          ? ` e atinge/excede o corte da Reforma (${rFormatBrl(limiteReforma)})`
          : "";
      alertas.push({
        severidade: "alto",
        modulo: "funrural",
        titulo: "Revisar perfil pf_familiar_caf / CAF (RBA acima do limite PRONAF)",
        detalhe: `A RBA informada (${rFormatBrl(rbaVal)}) ultrapassa o teto do PRONAF (${rFormatBrl(limitePronaf)}, Lei nº 11.326/2006 / MCR)${reformaExtra}. Esses tetos regem CAF/PRONAF e IBS/CBS; a Lei nº 8.212/1991, art. 12, VII, não fixa teto monetário idêntico para Segurado Especial.`,
        data_limite: null,
        provisional: false,
        deeplink: deeplinks.funrural,
      });
    }
    const minPctRural = rat(params.plano_safra.pronaf_min_pct_renda_rural);
    const pctRuralVal = rat(input.percentual_renda_agropecuaria_pct ?? "100");
    if (rCmp(pctRuralVal, minPctRural) < 0) {
      alertas.push({
        severidade: "alto",
        modulo: "funrural",
        titulo: "Revisar perfil pf_familiar_caf / CAF (renda rural < mínimo PRONAF)",
        detalhe: `O percentual de renda agropecuária (${fmtPctBr(prStr)}%) está abaixo do mínimo de ${fmtPctBr(rToPlainString(minPctRural))}% do PRONAF/CAF (Lei nº 11.326/2006 / MCR). A Lei nº 8.212/1991, art. 12, VII, não impõe percentual idêntico para Segurado Especial.`,
        data_limite: null,
        provisional: false,
        deeplink: deeplinks.funrural,
      });
    }
    const folhaVal = rat(input.folha_salarial_anual_brl || "0");
    if (rCmp(folhaVal, R_ZERO) > 0) {
      alertas.push({
        severidade: "alto",
        modulo: "funrural",
        titulo: "Folha salarial informada para perfil Segurado Especial",
        detalhe:
          "Empregados permanentes descaracterizam o Segurado Especial (Lei nº 8.212/1991, art. 12, § 8º, III; tolerada apenas mão de obra eventual até 120 pessoas-dia/ano).",
        data_limite: null,
        provisional: false,
        deeplink: deeplinks.funrural,
      });
    }
  }

  for (const prazo of reforma.prazos || []) {
    if (prazo.data_limite === reforma.inicio_cobranca_efetiva) {
      let sevRef;
      let tituloRef;
      if (reforma.exige_cnpj_tecnico || reforma.enquadramento === "contribuinte_obrigatorio") {
        sevRef = "critico";
        tituloRef = prazo.provisional
          ? "Início provisório CBS/IBS e CNPJ técnico (Reforma 2027)"
          : "Início efetivo CBS/IBS e CNPJ técnico (LC nº 214/2025)";
      } else if (!reforma.exige_cnpj_tecnico && reforma.enquadramento === "nao_contribuinte") {
        sevRef = "info";
        tituloRef = prazo.provisional
          ? "Cronograma provisório CBS/IBS (Reforma 2027)"
          : "Início efetivo CBS/IBS (LC nº 214/2025)";
      } else {
        sevRef = prazo.provisional ? "alto" : "medio";
        tituloRef = prazo.provisional
          ? "Início provisório CBS/IBS (Reforma 2027)"
          : "Início efetivo CBS/IBS (LC nº 214/2025)";
      }
      alertas.push({
        severidade: sevRef,
        modulo: "reforma-rural",
        titulo: tituloRef,
        detalhe: prazo.descricao,
        data_limite: prazo.data_limite,
        provisional: Boolean(prazo.provisional),
        deeplink: deeplinks["reforma-rural"],
      });
    } else if (reforma.dispensa_cnpj_aplicavel && prazo.data_limite === reforma.dispensa_cnpj_ate) {
      alertas.push({
        severidade: "info",
        modulo: "reforma-rural",
        titulo: "Dispensa de CNPJ técnico para PF não contribuinte",
        detalhe: prazo.descricao,
        data_limite: prazo.data_limite,
        provisional: Boolean(prazo.provisional),
        deeplink: deeplinks["reforma-rural"],
      });
    }
  }

  if (reforma.enquadramento === "contribuinte_obrigatorio") {
    alertas.push({
      severidade: "alto",
      modulo: "reforma-rural",
      titulo: "Contribuinte obrigatório do IBS/CBS",
      detalhe: `Receita anual (${rFormatBrl(reforma.receita_bruta_anual_brl)}) atingiu ou superou ${rFormatBrl(reforma.limite_nao_contribuinte_brl)} (LC nº 214/2025, art. 164).`,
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
    const grupoB = credito.elegivel_pronaf_grupo_b ? " (elegível ao Grupo B)" : "";
    alertas.push({
      severidade: "info",
      modulo: "credito-safra",
      titulo: `Enquadramento Plano Safra ${credito.safra}: ${credito.enquadramento_plano_safra.toUpperCase()}`,
      detalhe: `Linha de referência '${credito.simulacao.linha_nome}'${grupoB} com taxa nominal de ${fmtPctBr(credito.simulacao.taxa_nominal_anual_pct)}% a.a.`,
      data_limite: null,
      provisional: credito.provisional,
      deeplink: deeplinks["credito-safra"],
    });
  }
  const gs = credito.garantia_safra;
  if (gs.municipio_elegivel) {
    const sevGs = gs.status_elegibilidade === "pendente_confirmacao" ? "medio" : "info";
    const partesGs = [];
    if (gs.motivos_inelegibilidade?.length) {
      partesGs.push(
        `Restrições: ${gs.motivos_inelegibilidade.map((item) => item.replace(/\.+$/, "")).join("; ")}.`,
      );
    }
    if (gs.criterios_pendentes?.length) {
      partesGs.push(
        `Pendências: ${gs.criterios_pendentes.map((item) => item.replace(/\.+$/, "")).join("; ")}.`,
      );
    }
    const complemento = partesGs.length ? ` ${partesGs.join(" ")}` : "";
    alertas.push({
      severidade: sevGs,
      modulo: "credito-safra",
      titulo: `Garantia-Safra ${gs.safra} (${gs.status_elegibilidade})`,
      detalhe: `Município habilitado (gatilho de perda de ${fmtPctBr(gs.gatilho_perda_pct)}%, cota ${rFormatBrl(gs.contribuicao_agricultor_brl)} → benefício ${rFormatBrl(gs.beneficio_valor_brl)}).${complemento}`,
      data_limite: null,
      provisional: Boolean(gs.provisional),
      deeplink: deeplinks["credito-safra"],
    });
  }
  if (terra.rl_art67_elegivel) {
    alertas.push({
      severidade: "info",
      modulo: "terra-itr",
      titulo: "Elegível à consolidação de Reserva Legal (art. 67)",
      detalhe: `Imóvel com ${fmtPctBr(terra.modulos_fiscais)} MF: regra geral de ${fmtPctBr(terra.rl_percentual_obrigatorio)}% (${fmtPctBr(terra.rl_area_obrigatoria_ha)} ha), com possível consolidação até o marco de ${formatDateBr(terra.rl_marco_temporal_consolidacao)} (confirme no CAR/PRA).`,
      data_limite: null,
      provisional: false,
      deeplink: deeplinks["terra-itr"],
    });
  } else {
    alertas.push({
      severidade: "medio",
      modulo: "terra-itr",
      titulo: `Reserva Legal obrigatória estimada em ${fmtPctBr(terra.rl_percentual_obrigatorio)}%`,
      detalhe: `Área estimada de ${fmtPctBr(terra.rl_area_obrigatoria_ha)} ha (imóvel com ${fmtPctBr(terra.modulos_fiscais)} MF, porte '${terra.porte_fundiario}'). Confirme a fitofisionomia no CAR/ZEE.`,
      data_limite: null,
      provisional: false,
      deeplink: deeplinks["terra-itr"],
    });
  }
  if (terra.pequena_gleba_imune) {
    alertas.push({
      severidade: "info",
      modulo: "terra-itr",
      titulo: "Imunidade de Pequena Gleba Rural (ITR)",
      detalhe: `Área dentro do limite regional de ${fmtPctBr(terra.pequena_gleba_limite_ha)} ha (art. 153, § 4º, II, CF e art. 2º da Lei nº 9.393/1996, condicionada a imóvel único explorado pelo proprietário ou família).`,
      data_limite: null,
      provisional: false,
      deeplink: deeplinks["terra-itr"],
    });
  }
  if (historico.alerta_historico_seca) {
    alertas.push({
      severidade: historico.s2id_seca_count >= S2ID_SECA_ALTO_MIN ? "alto" : "medio",
      modulo: "zarc",
      titulo: `Histórico S2iD/DOU: ${historico.s2id_seca_count} decreto(s) de seca`,
      detalhe: `Município ${muni.name}/${muni.uf} possui histórico S2iD/DOU de seca. Priorize janelas de risco 20%.`,
      data_limite: null,
      provisional: false,
      deeplink: deeplinks.zarc,
    });
  }
  if (historico.alerta_historico_excesso_hidrico) {
    alertas.push({
      severidade: "medio",
      modulo: "zarc",
      titulo: `Histórico S2iD/DOU: ${historico.s2id_excesso_hidrico_count} decreto(s) de excesso hídrico`,
      detalhe: `Município ${muni.name}/${muni.uf} possui histórico S2iD/DOU de excesso hídrico/inundação.`,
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
