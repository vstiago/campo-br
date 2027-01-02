/**
 * Motor determinístico em JS/BigInt de Energia Elétrica Rural & Irrigação (WBS 11.1).
 * Paridade integral byte-a-byte com `src/campo_br/rules/energia_irrigacao.py`.
 */

import {
  R_CEM,
  R_DOZE,
  R_ZERO,
  rCmp,
  rDiv,
  rFixed,
  rMax,
  rMin,
  rMul,
  rSub,
  rat,
  selectParamsVersion,
} from "./money.js";
import { assertNoRuralPii } from "./pii.js";

export const AVISO_LEGAL_ENERGIA_IRRIGACAO =
  "Simulação informativa e educacional baseada na REN ANEEL nº 1.000/2021 (arts. 186 e 207), " +
  "na Lei nº 10.438/2002 (art. 25, § 3º), no Decreto nº 7.891/2013, na Lei nº 15.235/2025, " +
  "na REN ANEEL nº 1.147/2025, na Portaria Normativa MME nº 137/2026 e na REN ANEEL " +
  "nº 1.162/2026. As tarifas finais variam conforme distribuidora local, bandeira tarifária, " +
  "demanda contratada (Grupo A) e tributos estaduais/federais (ICMS, PIS e COFINS). " +
  "Este cálculo NÃO substitui análise da concessionária de energia, engenheiro eletricista, " +
  "engenheiro agrônomo, contador rural, EMATER/ATER ou órgão ambiental competente.";

export const REGIOES_TARIFARIAS = [
  "nordeste_mg_poligono",
  "norte_centro_oeste_mg_demais",
  "demais_regioes",
];

export const GRUPOS_TARIFARIOS = ["grupo_a", "grupo_b"];
export const UNIDADES_POTENCIA = ["cv", "kw"];
export const ATIVIDADES_ENERGIA = ["irrigacao", "aquicultura"];

export const REGIAO_LABELS = {
  nordeste_mg_poligono: "Região I — Nordeste + MG Polígono da Seca (A: 90% · B: 73%)",
  norte_centro_oeste_mg_demais: "Região II — Norte, Centro-Oeste e demais MG (A: 80% · B: 67%)",
  demais_regioes: "Região III — Sul e demais Sudeste (A: 70% · B: 60%)",
};

const ALLOWED_KEYS = new Set([
  "potencia_valor",
  "unidade_potencia",
  "rendimento_motor_pct",
  "horas_diarias_totais",
  "horas_diarias_beneficio",
  "dias_mes",
  "tarifa_brl_kwh",
  "atividade",
  "regiao_tarifaria",
  "grupo_tarifario",
  "investimento_automacao_brl",
  "classe_rural_ativa",
  "possui_licenca_ambiental",
  "possui_outorga_agua",
  "dispensa_licenca_ou_outorga",
  "medicao_separada_ou_programada",
  "inclui_carregamento_bateria_bess",
  "competencia",
  "code_muni",
  "distribuidora_sigla",
]);

function checkExtraKeys(obj) {
  for (const key of Object.keys(obj)) {
    if (!ALLOWED_KEYS.has(key)) {
      throw new Error(`Campo desconhecido em energia_irrigacao: '${key}'.`);
    }
  }
}

function fmtPtBr(decimalStr) {
  return String(decimalStr).replace(".", ",");
}

function fmtHorasExact(r) {
  let den = r.d;
  let c2 = 0;
  let c5 = 0;
  while (den % 2n === 0n) {
    den /= 2n;
    c2 += 1;
  }
  while (den % 5n === 0n) {
    den /= 5n;
    c5 += 1;
  }
  const scale = Math.max(c2, c5);
  const mult = 2n ** BigInt(scale - c2) * 5n ** BigInt(scale - c5);
  const intVal = r.n * mult;
  if (scale === 0) return `${intVal.toString()},00`;
  const digits = intVal.toString().padStart(scale + 1, "0");
  const intPart = digits.slice(0, -scale);
  let fracPart = digits.slice(-scale).replace(/0+$/, "");
  if (fracPart.length < 2) fracPart = fracPart.padEnd(2, "0");
  return `${intPart},${fracPart}`;
}

function parseStrictRat(raw, fieldName, { min = null, max = null, gt = null, le = null } = {}) {
  if (raw === null || raw === undefined || raw === "") {
    throw new Error(`Campo '${fieldName}' é obrigatório.`);
  }
  if (typeof raw === "boolean") {
    throw new Error(`Campo '${fieldName}' não aceita booleano.`);
  }
  if (typeof raw === "number" && !Number.isInteger(raw)) {
    throw new Error(`Campo '${fieldName}' rejeitou float IEEE-754; use string decimal exata.`);
  }
  const val = rat(raw);
  if (gt !== null && rCmp(val, rat(gt)) <= 0) {
    throw new Error(`Campo '${fieldName}' deve ser maior que ${gt}.`);
  }
  if (min !== null && rCmp(val, rat(min)) < 0) {
    throw new Error(`Campo '${fieldName}' deve ser maior ou igual a ${min}.`);
  }
  if (max !== null && rCmp(val, rat(max)) > 0) {
    throw new Error(`Campo '${fieldName}' deve ser menor ou igual a ${max}.`);
  }
  if (le !== null && rCmp(val, rat(le)) > 0) {
    throw new Error(`Campo '${fieldName}' deve ser menor ou igual a ${le}.`);
  }
  return val;
}

function parseOptionalStrictRat(raw, fieldName, bounds = {}) {
  if (raw === null || raw === undefined || raw === "") return null;
  return parseStrictRat(raw, fieldName, bounds);
}

function parseStrictInt(raw, fieldName, { defaultVal, min, max }) {
  if (raw === undefined || raw === null) return defaultVal;
  if (typeof raw === "boolean" || typeof raw !== "number" || !Number.isInteger(raw)) {
    throw new Error(`Campo '${fieldName}' exige inteiro estrito entre ${min} e ${max}.`);
  }
  if (raw < min || raw > max) {
    throw new Error(`Campo '${fieldName}' deve estar entre ${min} e ${max}.`);
  }
  return raw;
}

function parseStrictBool(raw, fieldName) {
  if (raw === undefined) return false;
  if (typeof raw !== "boolean") {
    throw new Error(`Campo '${fieldName}' exige booleano estrito (true ou false).`);
  }
  return raw;
}

function buildCitations(ep) {
  return [
    {
      norma: "REN ANEEL nº 1.000/2021",
      dispositivo: "Arts. 186 e 207 (descontos irrigação/aquicultura e revisão trienal)",
      url_oficial: ep.url_ren_1000,
      resumo:
        "Define descontos regionais sobre TUSD+TE para 8h30/dia em irrigação e " +
        "aquicultura (Grupo A/B: 90%/73%, 80%/67%, 70%/60%) e revisão cadastral " +
        `a cada ${ep.revisao_cadastral_anos} anos com aviso prévio de ` +
        `${ep.aviso_previo_revisao_meses} meses.`,
      provisional: false,
    },
    {
      norma: "Lei nº 15.235/2025, REN ANEEL nº 1.147/2025 e Portaria Normativa MME nº 137/2026",
      dispositivo: "Flexibilização da janela de 8h30/dia (fora do pico 17h00-21h30)",
      url_oficial: ep.url_lei_15235,
      resumo: ep.nota_flexibilizacao_2026,
      provisional: false,
    },
    {
      norma: "Lei nº 10.438/2002",
      dispositivo: "Art. 25, § 3º (incidência sobre bandeira tarifária)",
      url_oficial: ep.url_lei_10438,
      resumo: ep.nota_bandeira_lei_10438,
      provisional: false,
    },
    {
      norma: "Decreto nº 7.891/2013",
      dispositivo: "Extinção gradual do desconto geral B2 rural",
      url_oficial: ep.url_decreto_7891,
      resumo: ep.nota_extincao_b2_rural,
      provisional: false,
    },
    {
      norma: "REN ANEEL nº 1.162/2026",
      dispositivo: "Inelegibilidade de armazenamento em baterias (BESS)",
      url_oficial: ep.url_ren_1000,
      resumo: ep.nota_bess_ren_1162,
      provisional: false,
    },
  ];
}

function buildChecklist(flags, grupoTarifario, ep) {
  const licencaOk =
    (flags.possui_licenca_ambiental && flags.possui_outorga_agua) ||
    flags.dispensa_licenca_ou_outorga;
  let licStatus;
  let licDetalhe;
  if (licencaOk) {
    licStatus = "ok";
    licDetalhe =
      flags.dispensa_licenca_ou_outorga &&
      !(flags.possui_licenca_ambiental && flags.possui_outorga_agua)
        ? "Dispensa legal informada pelo produtor; mantenha o comprovante de dispensa " +
          "arquivado para fiscalização e revisão cadastral."
        : "Licença ambiental e outorga de uso da água informadas como vigentes.";
  } else {
    licStatus = "pendente";
    licDetalhe =
      "Pendente confirmar licença ambiental e outorga de água vigentes (ou dispensa " +
      "emitida pelo órgão competente) exigidas pela distribuidora.";
  }

  const visitaGrupo =
    grupoTarifario === "grupo_a"
      ? " No Grupo A é obrigatória visita técnica presencial da distribuidora."
      : "";

  return [
    {
      codigo: "classe_rural",
      titulo: "Subclasse rural ativa (B2 / Grupo A Rural)",
      status: flags.classe_rural_ativa ? "ok" : "pendente",
      detalhe: flags.classe_rural_ativa
        ? "Unidade informada como já enquadrada na classe rural."
        : "Solicite ou confirme o enquadramento na subclasse rural junto à distribuidora.",
      base_legal: "REN ANEEL nº 1.000/2021, arts. 180 e 186",
    },
    {
      codigo: "licenciamento_agua",
      titulo: "Licença ambiental e outorga de água (ou dispensa)",
      status: licStatus,
      detalhe: licDetalhe,
      base_legal: "REN ANEEL nº 1.000/2021, art. 186",
    },
    {
      codigo: "medicao_horarios",
      titulo: "Medição dedicada e horários registrados em contrato",
      status: flags.medicao_separada_ou_programada ? "ok" : "pendente",
      detalhe: flags.medicao_separada_ou_programada
        ? "Medição separada/programada declarada. Mantenha os horários acordados " +
          `(contínuos ou em até ${ep.max_periodos_flexiveis_mme137} períodos, múltiplos ` +
          `de 30 min, fora do pico ${ep.janela_pico_vedada_label}).`
        : "É necessário circuito com medição separada/programada e registro em contrato " +
          `dos horários (antes ${ep.janela_historica_label}; agora até ` +
          `${ep.max_periodos_flexiveis_mme137} períodos fora de ${ep.janela_pico_vedada_label}).`,
      base_legal: "Lei nº 15.235/2025; REN ANEEL nº 1.147/2025; Portaria MME nº 137/2026",
    },
    {
      codigo: "revisao_trienal",
      titulo: `Revisão cadastral a cada ${ep.revisao_cadastral_anos} anos`,
      status: "atencao",
      detalhe:
        `A distribuidora revisa o cadastro a cada ${ep.revisao_cadastral_anos} anos, ` +
        `com aviso prévio de ${ep.aviso_previo_revisao_meses} meses.${visitaGrupo}`,
      base_legal: "REN ANEEL nº 1.000/2021, art. 207",
    },
    {
      codigo: "elegibilidade_carga_bess",
      titulo: "Vedação ao carregamento de baterias (BESS)",
      status: flags.inclui_carregamento_bateria_bess ? "bloqueante" : "ok",
      detalhe: flags.inclui_carregamento_bateria_bess
        ? ep.nota_bess_ren_1162
        : "Sem carregamento de baterias (BESS) declarado no circuito com benefício.",
      base_legal: "REN ANEEL nº 1.162/2026",
    },
  ];
}

export function calcularEnergiaIrrigacao(input, paramsPayload, competenciaOverride = null) {
  assertNoRuralPii(input, "Energia elétrica rural e irrigação");
  if (!input || typeof input !== "object" || Array.isArray(input)) {
    throw new Error("Entrada de energia e irrigação deve ser um objeto.");
  }
  checkExtraKeys(input);

  const unidadePotencia = input.unidade_potencia ?? "cv";
  if (!UNIDADES_POTENCIA.includes(unidadePotencia)) {
    throw new Error(`Unidade de potência inválida: '${unidadePotencia}'.`);
  }
  const atividade = input.atividade ?? "irrigacao";
  if (!ATIVIDADES_ENERGIA.includes(atividade)) {
    throw new Error(`Atividade inválida: '${atividade}'.`);
  }
  const regiaoTarifaria = input.regiao_tarifaria ?? "demais_regioes";
  if (!REGIOES_TARIFARIAS.includes(regiaoTarifaria)) {
    throw new Error(`Região tarifária inválida: '${regiaoTarifaria}'.`);
  }
  const grupoTarifario = input.grupo_tarifario ?? "grupo_b";
  if (!GRUPOS_TARIFARIOS.includes(grupoTarifario)) {
    throw new Error(`Grupo tarifário inválido: '${grupoTarifario}'.`);
  }

  const potenciaValor = parseStrictRat(input.potencia_valor, "potencia_valor", {
    gt: "0",
    le: "100000",
  });
  const rendimentoPct =
    input.rendimento_motor_pct !== undefined &&
    input.rendimento_motor_pct !== null &&
    input.rendimento_motor_pct !== ""
      ? parseStrictRat(input.rendimento_motor_pct, "rendimento_motor_pct", {
          min: "1",
          max: "100",
        })
      : rat("100.00");
  const horasTotais = parseStrictRat(input.horas_diarias_totais, "horas_diarias_totais", {
    gt: "0",
    le: "24",
  });
  const horasBenOpt = parseOptionalStrictRat(
    input.horas_diarias_beneficio,
    "horas_diarias_beneficio",
    { min: "0", max: "24" },
  );
  const diasMes = parseStrictInt(input.dias_mes, "dias_mes", {
    defaultVal: 30,
    min: 1,
    max: 31,
  });
  const tarifaOpt = parseOptionalStrictRat(input.tarifa_brl_kwh, "tarifa_brl_kwh", {
    min: "0",
    max: "20",
  });
  const investimentoOpt = parseOptionalStrictRat(
    input.investimento_automacao_brl,
    "investimento_automacao_brl",
    { min: "0", max: "10000000" },
  );

  const flags = {
    classe_rural_ativa: parseStrictBool(input.classe_rural_ativa, "classe_rural_ativa"),
    possui_licenca_ambiental: parseStrictBool(
      input.possui_licenca_ambiental,
      "possui_licenca_ambiental",
    ),
    possui_outorga_agua: parseStrictBool(input.possui_outorga_agua, "possui_outorga_agua"),
    dispensa_licenca_ou_outorga: parseStrictBool(
      input.dispensa_licenca_ou_outorga,
      "dispensa_licenca_ou_outorga",
    ),
    medicao_separada_ou_programada: parseStrictBool(
      input.medicao_separada_ou_programada,
      "medicao_separada_ou_programada",
    ),
    inclui_carregamento_bateria_bess: parseStrictBool(
      input.inclui_carregamento_bateria_bess,
      "inclui_carregamento_bateria_bess",
    ),
  };

  if (input.code_muni !== undefined && input.code_muni !== null && input.code_muni !== "") {
    if (typeof input.code_muni === "boolean") {
      throw new Error("Código IBGE inválido: booleano não permitido.");
    }
    const rawMuni = String(input.code_muni).trim();
    if (!/^[0-9]{7}$/.test(rawMuni)) {
      throw new Error("Código IBGE inválido. Informe 7 dígitos.");
    }
  }
  if (
    input.distribuidora_sigla !== undefined &&
    input.distribuidora_sigla !== null &&
    input.distribuidora_sigla !== ""
  ) {
    if (typeof input.distribuidora_sigla !== "string") {
      throw new Error("Campo 'distribuidora_sigla' exige texto.");
    }
    if (
      input.distribuidora_sigla.length > 60 ||
      // eslint-disable-next-line no-control-regex
      /[\x00-\x1f\x7f]/.test(input.distribuidora_sigla)
    ) {
      throw new Error("Identificador de distribuidora inválido.");
    }
  }

  const ref = competenciaOverride || input.competencia || null;
  const params = selectParamsVersion(paramsPayload, ref);
  const ep = params.energia_irrigacao;

  const regiaoCfg = ep.descontos[regiaoTarifaria];
  const descontoPct = rat(
    grupoTarifario === "grupo_a" ? regiaoCfg.grupo_a_pct : regiaoCfg.grupo_b_pct,
  );

  const cvParaKw = rat(ep.cv_para_kw);
  const potMec = unidadePotencia === "cv" ? rMul(potenciaValor, cvParaKw) : potenciaValor;
  const rendFrac = rDiv(rendimentoPct, R_CEM);
  const potEle = rDiv(potMec, rendFrac);

  const limiteDiario = rat(ep.limite_diario_beneficio_horas);
  let horasSolicitadas;
  let tetoExcedido;
  if (horasBenOpt === null) {
    horasSolicitadas = rMin(horasTotais, limiteDiario);
    tetoExcedido = false;
  } else {
    horasSolicitadas = horasBenOpt;
    tetoExcedido = rCmp(horasSolicitadas, limiteDiario) > 0;
  }
  const horasAplicadas = rMin(rMin(horasSolicitadas, limiteDiario), horasTotais);
  const horasFora = rSub(horasTotais, horasAplicadas);

  const diasRat = rat(diasMes);
  const consumoTotal = rMul(rMul(potEle, horasTotais), diasRat);
  const consumoBen = rMul(rMul(potEle, horasAplicadas), diasRat);
  const consumoFora = rSub(consumoTotal, consumoBen);

  const usouTarifaRef = tarifaOpt === null;
  const tarifaStr = usouTarifaRef ? ep.tarifa_referencia_default_brl_kwh : null;
  const tarifaRat = usouTarifaRef ? rat(ep.tarifa_referencia_default_brl_kwh) : tarifaOpt;
  const descFrac = rDiv(descontoPct, R_CEM);

  const custoSemMensalStr = rFixed(rMul(consumoTotal, tarifaRat), 2);
  const economiaMensalStr = rFixed(rMul(rMul(consumoBen, tarifaRat), descFrac), 2);
  const custoSemMensalRat = rat(custoSemMensalStr);
  const economiaMensalRat = rat(economiaMensalStr);
  const custoComMensalRat = rMax(R_ZERO, rSub(custoSemMensalRat, economiaMensalRat));
  const custoComMensalStr = rFixed(custoComMensalRat, 2);

  const custoSemAnualStr = rFixed(rMul(custoSemMensalRat, R_DOZE), 2);
  const economiaAnualStr = rFixed(rMul(economiaMensalRat, R_DOZE), 2);
  const custoComAnualStr = rFixed(rMul(custoComMensalRat, R_DOZE), 2);

  const alertas = [];
  if (usouTarifaRef) {
    alertas.push(
      `Foi utilizada a tarifa mediana ilustrativa de R$ ${fmtPtBr(tarifaStr)}/kWh ` +
        "(editável). Informe a tarifa cheia da sua distribuidora para estimativa personalizada.",
    );
  }
  if (tetoExcedido) {
    alertas.push(
      `As horas solicitadas no horário especial (${fmtHorasExact(horasSolicitadas)} h/dia) ` +
        `excedem o teto legal de ${fmtPtBr(rFixed(limiteDiario, 2))} h/dia (8h30/dia). ` +
        "O desconto foi aplicado até o limite legal; o excedente foi calculado na tarifa cheia.",
    );
  }
  if (horasBenOpt !== null && rCmp(horasSolicitadas, horasTotais) > 0) {
    alertas.push(
      "As horas com benefício informadas superam o total de horas diárias de operação " +
        "e foram limitadas às horas totais.",
    );
  }
  if (flags.inclui_carregamento_bateria_bess) {
    alertas.push(ep.nota_bess_ren_1162);
  }

  let investimentoStr = null;
  let paybackStr = null;
  if (investimentoOpt !== null) {
    investimentoStr = rFixed(investimentoOpt, 2);
    const invQuant = rat(investimentoStr);
    if (rCmp(invQuant, R_ZERO) > 0) {
      if (rCmp(economiaMensalRat, R_ZERO) > 0) {
        paybackStr = rFixed(rDiv(invQuant, economiaMensalRat), 2);
      } else {
        alertas.push(
          "Não foi possível calcular o payback simples porque a economia mensal " +
            "estimada é R$ 0,00.",
        );
      }
    } else {
      alertas.push(
        "Investimento de automação/adequação informado é zero (R$ 0,00); " +
          "payback simples não aplicável.",
      );
    }
  }

  alertas.push(ep.nota_flexibilizacao_2026);
  alertas.push(ep.nota_bandeira_lei_10438);
  alertas.push(
    "Tarifas finais variam por distribuidora, bandeira tarifária e tributos (ICMS, PIS e " +
      "COFINS); no Grupo A há cobrança específica de demanda contratada.",
  );

  const notaFormula =
    `P_mec (kW) = P_cv * ${fmtPtBr(ep.cv_para_kw)} (quando em cv); ` +
    "P_el (kW) = P_mec / (rendimento / 100); " +
    "Consumo (kWh/mês) = P_el * horas/dia * dias/mês; " +
    "Economia = Consumo_benefício * Tarifa * (Desconto% / 100).";

  return {
    versao_parametros: params.meta.version,
    provisional: Boolean(ep.provisional),
    atividade,
    regiao_tarifaria: regiaoTarifaria,
    regiao_nome: regiaoCfg.nome,
    grupo_tarifario: grupoTarifario,
    unidade_potencia: unidadePotencia,
    potencia_informada: rFixed(potenciaValor, 4),
    rendimento_motor_pct: rFixed(rendimentoPct, 2),
    potencia_mecanica_kw: rFixed(potMec, 4),
    potencia_eletrica_kw: rFixed(potEle, 4),
    dias_mes: diasMes,
    horas_diarias_totais: rFixed(horasTotais, 2),
    horas_diarias_beneficio_solicitadas: rFixed(horasSolicitadas, 2),
    horas_beneficio_limite_legal: rFixed(limiteDiario, 2),
    horas_beneficio_aplicadas: rFixed(horasAplicadas, 2),
    horas_fora_beneficio: rFixed(horasFora, 2),
    teto_horas_excedido: tetoExcedido,
    tarifa_brl_kwh: rFixed(tarifaRat, 4),
    usou_tarifa_referencia: usouTarifaRef,
    desconto_pct: rFixed(descontoPct, 2),
    consumo_mensal_total_kwh: rFixed(consumoTotal, 2),
    consumo_mensal_beneficio_kwh: rFixed(consumoBen, 2),
    consumo_mensal_fora_kwh: rFixed(consumoFora, 2),
    custo_sem_beneficio_mensal_brl: custoSemMensalStr,
    economia_mensal_brl: economiaMensalStr,
    custo_com_beneficio_mensal_brl: custoComMensalStr,
    economia_anual_brl: economiaAnualStr,
    custo_sem_beneficio_anual_brl: custoSemAnualStr,
    custo_com_beneficio_anual_brl: custoComAnualStr,
    investimento_automacao_brl: investimentoStr,
    payback_simples_meses: paybackStr,
    revisao_cadastral_anos: ep.revisao_cadastral_anos,
    aviso_previo_revisao_meses: ep.aviso_previo_revisao_meses,
    max_periodos_flexiveis_mme137: ep.max_periodos_flexiveis_mme137,
    nota_formula: notaFormula,
    nota_extincao_b2_rural: ep.nota_extincao_b2_rural,
    checklist_enquadramento: buildChecklist(flags, grupoTarifario, ep),
    referencia_aneel: null,
    alertas,
    citacoes: buildCitations(ep),
    aviso_legal: AVISO_LEGAL_ENERGIA_IRRIGACAO,
  };
}
