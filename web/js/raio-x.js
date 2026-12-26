/**
 * Orquestrador Raio-X do Produtor Rural em 60s e parser/builder de deep-links `#s=`.
 * Espelho exato de `src/campo_br/rules/raio_x.py` (100% Zero-PII e BigInt).
 */

import { analisarContratoAgrario } from "./contratos-agrarios.js";
import { calcularCreditoSafra } from "./credito-safra.js";
import { calcularEnergiaIrrigacao } from "./energia-irrigacao.js";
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
import { calcularPecuaria } from "./pecuaria.js";
import { compararPfVsPjRural } from "./pf-vs-pj-rural.js";
import { simularPgpmPgpaf } from "./pgpm-pgpaf.js";
import { assertNoRuralPii } from "./pii.js";
import { calcularReformaRural } from "./reforma-rural.js";
import { avaliarRenegociacaoCredito } from "./renegociacao-credito.js";
import { calcularTerraItr } from "./terra-itr.js";
import { buildHistoricoClimatico, consultarZarcOffline, listarCulturasDoShard } from "./zarc.js";

const SEVERIDADE_RANK = { critico: 0, alto: 1, medio: 2, info: 3 };
const REFORMA_PROXIMIDADE_PCT = rat("80");
const PF_VS_PJ_ALERTA_MIN_RBA_BRL = rat("1000000.00");
const S2ID_SECA_ALTO_MIN = 5;
const UFS_NORTE_CO_MG = new Set([
  "AC",
  "AP",
  "AM",
  "PA",
  "RO",
  "RR",
  "TO",
  "DF",
  "GO",
  "MT",
  "MS",
  "MG",
]);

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
  const numericFields = new Set([
    "code_muni",
    "area_total_ha",
    "area_app_ha",
    "area_reserva_legal_ha",
    "area_utilizada_ha",
    "receita_bruta_anual_brl",
    "folha_salarial_anual_brl",
    "renda_familiar_anual_brl",
    "pct_venda_b2b_cooperativa",
    "pct_receita_jan_fev",
    "ano_referencia",
    "cota_parte_parceria_pct",
    "despesas_dedutiveis_anual_brl",
    "saldo_devedor_rural_brl",
    "taxa_contratual_anual_pct",
    "area_pastagem_ha",
    "cabecas_bovinas_equivalentes",
    "vacas_adultas",
    "bois_terminacao",
    "potencia_irrigacao_cv",
    "horas_irrigacao_dia",
  ]);
  const piiPayload = {};
  if (input && typeof input === "object") {
    for (const [key, val] of Object.entries(input)) {
      if (
        numericFields.has(key) &&
        (typeof val === "number" ||
          (typeof val === "string" && /^\s*\d+(?:[.,]\d+)?\s*$/.test(val)))
      ) {
        piiPayload[key] = "";
      } else {
        piiPayload[key] = val;
      }
    }
  }
  assertNoRuralPii(piiPayload, "Entrada Raio-X bloqueada");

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
      titulo: "Receita próxima ao corte de contribuinte IBS/CBS",
      detalhe: `Utilizou ${fmtPctBr(reforma.percentual_limite_utilizado_pct)}% do limite de não contribuinte.`,
      data_limite: null,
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
    const grupoB = credito.elegivel_pronaf_grupo_b ? " (elegível ao Grupo B)" : "";
    alertas.push({
      severidade: "info",
      modulo: "credito-safra",
      titulo: `Enquadramento Plano Safra ${credito.safra}: ${credito.enquadramento_plano_safra.toUpperCase()}`,
      detalhe: `Linha de referência '${credito.simulacao.linha_nome}'${grupoB} com taxa nominal de ${fmtPctBr(credito.simulacao.taxa_nominal_anual_pct)}% a.a.`,
      data_limite: null,
      provisional: false,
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

  const { oportunidades: modulosV2, alertasV2, linksV2 } = buildV2Opportunities({
    input,
    muni,
    params,
    paramsPayload,
    credito,
    historico,
    possuiCaf,
    perfilProdutor,
    baseUrl,
  });
  if (alertasV2.length) {
    alertas.push(...alertasV2);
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
    provisional: Boolean(
      terra.provisional ||
        funrural.provisional ||
        reforma.provisional ||
        credito.provisional ||
        alertas.some((a) => Boolean(a.provisional)),
    ),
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
    modulos_complementares_v2: modulosV2,
    links_modulos_v2: linksV2,
    deeplinks,
    share_hash: shareHash,
    aviso_legal: AVISO_LEGAL_CAMPO,
  };
}

function normalizeAscii(value) {
  return String(value ?? "")
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .trim()
    .replace(/\s+/g, " ");
}

function resolveRegiaoTarifaria(muni) {
  if (muni.sudene || muni.semiarido) return "nordeste_mg_poligono";
  if (UFS_NORTE_CO_MG.has(String(muni.uf || "").toUpperCase())) {
    return "norte_centro_oeste_mg_demais";
  }
  return "demais_regioes";
}

function findPgpafProductForUf(cultura, uf, paramsPayload) {
  const target = normalizeAscii(cultura);
  if (!target) return null;
  const entries = paramsPayload?.pgpm_pgpaf?.pgpaf;
  if (!Array.isArray(entries)) return null;
  const ufEntries = entries.filter((e) => String(e.uf).toUpperCase() === String(uf).toUpperCase());
  for (const entry of ufEntries) {
    if (normalizeAscii(entry.produto) === target) return entry.produto;
  }
  const candidates = ufEntries.filter((entry) => {
    const norm = normalizeAscii(entry.produto);
    if (!norm.startsWith(target) || norm === "cesta de produtos") return false;
    if (target === "feijao" && norm.includes("caupi")) return false;
    return true;
  });
  if (!candidates.length) return null;
  let best = candidates[0];
  for (const item of candidates.slice(1)) {
    if (rCmp(rat(item.bonus_pct), rat(best.bonus_pct)) > 0) best = item;
  }
  return best.produto;
}

function hasInputVal(value) {
  return value !== undefined && value !== null && String(value).trim() !== "";
}

function buildV2Opportunities({
  input,
  muni,
  params,
  paramsPayload,
  credito,
  historico,
  possuiCaf,
  perfilProdutor,
  baseUrl,
}) {
  const oportunidades = [];
  const alertasV2 = [];
  const linksV2 = {};
  const prefix = String(baseUrl || "").replace(/\/+$/, "");
  const verNorm = params.meta.version;
  const verLiteral = verNorm === "2026-12" || verNorm === "2027-01" ? verNorm : "2027-01";

  const add = ({
    modulo,
    severidade,
    titulo,
    resumo,
    economiaEstimadaBrl = null,
    regimeSugerido = null,
    dataLimite = null,
    provisional = false,
  }) => {
    const link = `${prefix}/${modulo}/`;
    linksV2[modulo] = link;
    oportunidades.push({
      modulo,
      severidade,
      titulo,
      resumo,
      economia_estimada_brl: economiaEstimadaBrl,
      regime_sugerido: regimeSugerido,
      data_limite: dataLimite,
      provisional: Boolean(provisional),
      deeplink: link,
    });
    alertasV2.push({
      severidade,
      modulo,
      titulo,
      detalhe: resumo,
      data_limite: dataLimite,
      provisional: Boolean(provisional),
      deeplink: link,
    });
  };

  // 1) Contratos Agrários (opcional)
  const hasCota = hasInputVal(input.cota_parte_parceria_pct);
  if (Boolean(input.tem_contrato_parceria) || hasCota) {
    const cotaPct = hasCota ? String(input.cota_parte_parceria_pct) : "20.00";
    const inicio = hasInputVal(input.data_inicio_contrato)
      ? String(input.data_inicio_contrato)
      : String(params.meta.effective_from);
    const contratoRes = analisarContratoAgrario(
      {
        tipo_contrato: "parceria",
        modalidade_parceria: input.modalidade_parceria || "terra_nua",
        cota_parte_pct: cotaPct,
        data_inicio: inicio,
        receita_anual_brl: String(input.receita_bruta_anual_brl || "0"),
        versao_normativa: verLiteral,
      },
      paramsPayload,
      verLiteral,
    );
    const teto = contratoRes.teto_parceria;
    const risco = contratoRes.risco_falsa_parceria;
    let sevC = "info";
    let titC = "Contrato de parceria dentro do teto legal";
    if (teto.excede_teto) {
      sevC = "alto";
      titC = "Contrato de parceria: cota-parte acima do teto legal";
    } else if (risco.nivel_risco === "alto") {
      sevC = "alto";
      titC = "Contrato de parceria: risco alto de falsa parceria";
    } else if (risco.nivel_risco === "medio") {
      sevC = "medio";
      titC = "Contrato de parceria: atenção a risco de falsa parceria";
    }
    const resumoC = `Cota-parte pactuada de ${fmtPctBr(teto.cota_informada_pct)}% frente ao teto de ${fmtPctBr(teto.teto_legal_pct)}% (${teto.alinea_legal}). Risco de falsa parceria: ${risco.nivel_risco}. Prazo mínimo legal: ${contratoRes.prazo.prazo_minimo_anos} anos.`;
    add({
      modulo: "contratos-agrarios",
      severidade: sevC,
      titulo: titC,
      resumo: resumoC,
      provisional: Boolean(contratoRes.provisional),
    });
  }

  // 2) PF vs. PJ Rural 2027 (opcional completo ou alerta educativo >= R$ 1M)
  const hasDesp = hasInputVal(input.despesas_dedutiveis_anual_brl);
  const rbaRat = rat(input.receita_bruta_anual_brl || "0");
  if (Boolean(input.incluir_pf_vs_pj) || hasDesp) {
    const desp = hasDesp ? String(input.despesas_dedutiveis_anual_brl) : "0";
    const folha = hasInputVal(input.folha_salarial_anual_brl)
      ? String(input.folha_salarial_anual_brl)
      : "0";
    const pfPjRes = compararPfVsPjRural(
      {
        receita_bruta_anual_brl: String(input.receita_bruta_anual_brl || "0"),
        despesas_dedutiveis_anual_brl: desp,
        folha_salarial_anual_brl: folha,
        versao_normativa: verLiteral,
      },
      paramsPayload,
      verLiteral,
    );
    const melhor = pfPjRes.regime_mais_economico;
    const econ = pfPjRes.economia_vs_segundo_brl;
    const isPjMelhor = melhor !== "pf" && rCmp(rat(econ), R_ZERO) > 0;
    add({
      modulo: "pf-vs-pj-rural",
      severidade: isPjMelhor ? "medio" : "info",
      titulo: isPjMelhor
        ? "Comparativo PF vs. PJ Rural: avaliar regime tributário"
        : "Comparativo PF vs. PJ Rural: PF segue mais econômico",
      resumo: `Menor carga tributária estimada: '${melhor}' (diferença de ${rFormatBrl(econ)}/ano frente ao 2º colocado; não inclui custos contábeis/societários). Confirme com contador rural.`,
      economiaEstimadaBrl: econ,
      regimeSugerido: melhor,
      provisional: Boolean(pfPjRes.provisional),
    });
  } else if (rCmp(rbaRat, PF_VS_PJ_ALERTA_MIN_RBA_BRL) >= 0) {
    add({
      modulo: "pf-vs-pj-rural",
      severidade: "info",
      titulo: "Avaliar comparativo PF vs. PJ Rural 2027",
      resumo: `RBA estimada de ${rFormatBrl(rbaRat)} justifica comparar PF Rural vs. PJ (Lucro Presumido e Real) considerando a transição CBS/IBS, LC nº 224/2025 e Lei nº 15.270/2025. Informe despesas dedutíveis ou acesse o módulo PF vs. PJ Rural.`,
      provisional: Boolean(params.reforma_rural?.provisional || params.pj_rural?.provisional),
    });
  }

  // 3) Renegociação MCR 2-6-4 / S2iD (opcional ou oportunidade climática municipal)
  const rp = params.renegociacao_credito;
  const temHistoricoClim = Boolean(
    historico.alerta_historico_seca || historico.alerta_historico_excesso_hidrico,
  );
  const hasSaldo = hasInputVal(input.saldo_devedor_rural_brl);
  const hasTaxa = hasInputVal(input.taxa_contratual_anual_pct);
  if (hasSaldo) {
    const prazoTxt = formatDateBr(rp.nota_extraordinaria_prazo_contratacao);
    let resumoRen;
    if (hasTaxa) {
      const renRes = avaliarRenegociacaoCredito(
        {
          code_muni: muni.code_muni,
          saldo_devedor_brl: String(input.saldo_devedor_rural_brl),
          taxa_contratual_anual_pct: String(input.taxa_contratual_anual_pct),
          frustracao_safra: temHistoricoClim,
          dificuldade_comercializacao: !temHistoricoClim,
        },
        muni,
        paramsPayload,
        verLiteral,
      );
      resumoRen = `Saldo devedor de ${rFormatBrl(input.saldo_devedor_rural_brl)} (status MCR 2-6-4: '${renRes.status_enquadramento}'). Verifique protocolo formal antes do vencimento e a linha extraordinária da ${rp.nota_extraordinaria_lei} (prazo: ${prazoTxt}).`;
    } else {
      resumoRen = `Saldo devedor informado de ${rFormatBrl(input.saldo_devedor_rural_brl)}. Avalie requisitos de alongamento (MCR 2-6-4 / Súmula 298 STJ) e a ${rp.nota_extraordinaria_lei} (prazo de contratação: ${prazoTxt}).`;
    }
    add({
      modulo: "renegociacao-credito",
      severidade: temHistoricoClim ? "alto" : "medio",
      titulo: "Possível alongamento MCR 2-6-4 / Súmula 298 STJ",
      resumo: resumoRen,
      dataLimite: rp.nota_extraordinaria_prazo_contratacao,
      provisional: Boolean(rp.provisional),
    });
  } else if (temHistoricoClim) {
    const prazoTxt = formatDateBr(rp.nota_extraordinaria_prazo_contratacao);
    add({
      modulo: "renegociacao-credito",
      severidade: "info",
      titulo: "Verificar elegibilidade MCR 2-6-4 (histórico S2iD/DOU)",
      resumo: `${muni.name}/${muni.uf} possui decretos S2iD/DOU registrados. Em caso de dívida rural, verifique possibilidade de alongamento (MCR 2-6-4 / Súmula 298 STJ) e a ${rp.nota_extraordinaria_lei} (prazo: ${prazoTxt}).`,
      dataLimite: rp.nota_extraordinaria_prazo_contratacao,
      provisional: Boolean(rp.provisional),
    });
  }

  // 4) Pecuária / Lotação ITR (opcional)
  const hasPastagem = hasInputVal(input.area_pastagem_ha);
  const hasCab = hasInputVal(input.cabecas_bovinas_equivalentes);
  const hasVacas = hasInputVal(input.vacas_adultas);
  const hasBois = hasInputVal(input.bois_terminacao);
  if (hasPastagem && rCmp(rat(String(input.area_pastagem_ha)), rat(String(input.area_total_ha))) > 0) {
    throw new Error("'area_pastagem_ha' não pode exceder 'area_total_ha'.");
  }
  if (hasPastagem && (hasCab || hasVacas || hasBois)) {
    let vacasQ = 0;
    let boisQ = 0;
    if (hasVacas || hasBois) {
      vacasQ = hasVacas ? Number(input.vacas_adultas) : 0;
      boisQ = hasBois ? Number(input.bois_terminacao) : 0;
    } else {
      vacasQ = Number(input.cabecas_bovinas_equivalentes);
    }
    const pecRes = calcularPecuaria(
      {
        code_muni: muni.code_muni,
        area_total_imovel_ha: String(input.area_total_ha),
        area_pastagem_ha: String(input.area_pastagem_ha),
        vacas: vacasQ,
        bois_terminacao: boisQ,
        competencia: verLiteral,
      },
      paramsPayload,
      muni,
      verLiteral,
    );
    const lot = pecRes.lotacao_itr;
    const abaixo = !lot.dispensado_indice_lotacao && !lot.atende_lotacao_minima;
    if (abaixo) {
      add({
        modulo: "pecuaria",
        severidade: "alto",
        titulo: "Pecuária: risco de queda de GU no ITR",
        resumo: `Lotação estimada de ${fmtPctBr(pecRes.ua_por_ha)} UA/ha (${fmtPctBr(pecRes.lotacao_itr_cab_ha)} cab. ajust./ha) abaixo do índice referencial (${fmtPctBr(lot.indice_lotacao_minimo_cab_ha)} cab./ha). Excedente não aceito estimado: ${fmtPctBr(lot.excedente_pastagem_nao_aceita_ha)} ha.`,
        provisional: Boolean(pecRes.provisional),
      });
    } else {
      const statusDisp = lot.dispensado_indice_lotacao
        ? "imóvel dispensado do índice pela área"
        : "atende ao índice referencial";
      add({
        modulo: "pecuaria",
        severidade: "info",
        titulo: "Pecuária: lotação zootécnica dentro da referência",
        resumo: `Lotação estimada de ${fmtPctBr(pecRes.ua_por_ha)} UA/ha em ${fmtPctBr(String(input.area_pastagem_ha))} ha de pastagem (${statusDisp}).`,
        provisional: Boolean(pecRes.provisional),
      });
    }
  }

  // 5) Bônus PGPAF no PRONAF (opcional automático se elegível e cultura no catálogo da UF)
  const elegivelPronaf =
    credito.enquadramento_plano_safra === "pronaf" || credito.atende_criterios_area_renda_pronaf;
  if (elegivelPronaf && hasInputVal(input.cultura_principal)) {
    const prodMatch = findPgpafProductForUf(input.cultura_principal, muni.uf, paramsPayload);
    if (prodMatch) {
      const pgRes = simularPgpmPgpaf(
        {
          uf: muni.uf,
          modalidade: "custeio",
          produto_pgpaf: prodMatch,
          valor_parcela_brl: "0",
          possui_caf_ativo: possuiCaf,
          pessoa_fisica: perfilProdutor !== "pj_rural",
        },
        paramsPayload,
      );
      if (rCmp(rat(pgRes.pgpaf.bonus_pct_tabela), R_ZERO) > 0) {
        add({
          modulo: "pgpm-pgpaf",
          severidade: "info",
          titulo: `Bônus PGPAF disponível para ${prodMatch} (${muni.uf})`,
          resumo: `A Portaria SAF/MDA vigente indica desconto de ${fmtPctBr(pgRes.pgpaf.bonus_pct_tabela)}% para ${prodMatch} em ${muni.uf} (teto custeio ${rFormatBrl(pgRes.pgpaf.teto_anual_brl)}/ano). Simule o abatimento real na parcela.`,
          provisional: Boolean(pgRes.provisional),
        });
      }
    }
  }

  // 6) Energia Elétrica / Irrigação (opcional)
  if (hasInputVal(input.potencia_irrigacao_cv) && hasInputVal(input.horas_irrigacao_dia)) {
    const regiao = resolveRegiaoTarifaria(muni);
    const engRes = calcularEnergiaIrrigacao(
      {
        potencia_valor: String(input.potencia_irrigacao_cv),
        unidade_potencia: "cv",
        horas_diarias_totais: String(input.horas_irrigacao_dia),
        regiao_tarifaria: regiao,
        competencia: verLiteral,
      },
      paramsPayload,
      verLiteral,
    );
    add({
      modulo: "energia-irrigacao",
      severidade: "info",
      titulo: "Energia rural: economia estimada na irrigação (8h30/dia)",
      resumo: `Desconto de ${fmtPctBr(engRes.desconto_pct)}% (${engRes.regiao_nome}): economia estimada de ${rFormatBrl(engRes.economia_mensal_brl)}/mês (${rFormatBrl(engRes.economia_anual_brl)}/ano) pela REN ANEEL nº 1.000/2021 e Portaria MME nº 137/2026 (tarifa ilustrativa editável).`,
      economiaEstimadaBrl: engRes.economia_anual_brl,
      provisional: Boolean(engRes.provisional),
    });
  }

  return { oportunidades, alertasV2, linksV2 };
}
