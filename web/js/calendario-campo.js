/**
 * Motor deterministico do calendario rural offline com geracao .ics RFC 5545.
 * Espelho exato de `src/campo_br/rules/calendario_campo.py` (UTC puro, sem timezone local).
 */

import { AVISO_LEGAL_CAMPO, rCmp, rFormatBrl, rat, selectParamsVersion } from "./money.js";

export const DTSTAMP_FIXO = "20261225T120000Z";

const URL_RECEITA = "https://www.gov.br/receitafederal/pt-br";
const URL_ESOCIAL = "https://www.gov.br/esocial/pt-br";
const URL_PLANALTO_13606 = "https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2018/lei/l13606.htm";
const URL_PLANALTO_9393 = "https://www.planalto.gov.br/ccivil_03/leis/l9393.htm";
const URL_PLANALTO_8023 = "https://www.planalto.gov.br/ccivil_03/leis/l8023.htm";
const URL_GOV_INCRA = "https://www.gov.br/incra/pt-br";
const URL_GOV_MDA = "https://www.gov.br/mda/pt-br";
const URL_GOV_MAPA = "https://www.gov.br/agricultura/pt-br";

function pad2(n) {
  return String(n).padStart(2, "0");
}

function makeUtcDate(year, month, day) {
  return new Date(Date.UTC(year, month - 1, day));
}

function addDaysUtc(dt, days) {
  return new Date(dt.getTime() + days * 86400000);
}

function formatIsoUtc(dt) {
  return `${dt.getUTCFullYear()}-${pad2(dt.getUTCMonth() + 1)}-${pad2(dt.getUTCDate())}`;
}

function formatCompactUtc(dt) {
  return `${dt.getUTCFullYear()}${pad2(dt.getUTCMonth() + 1)}${pad2(dt.getUTCDate())}`;
}

function parseIsoUtc(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso).trim());
  if (!m) throw new Error(`Data ISO inválida: ${iso}`);
  return makeUtcDate(Number(m[1]), Number(m[2]), Number(m[3]));
}

function nextBusinessDayWeekendOnly(dt) {
  const wd = dt.getUTCDay(); // 0=dom, 6=sab
  if (wd === 6) return addDaysUtc(dt, 2);
  if (wd === 0) return addDaysUtc(dt, 1);
  return dt;
}

function prevBusinessDayWeekendOnly(dt) {
  const wd = dt.getUTCDay();
  if (wd === 6) return addDaysUtc(dt, -1);
  if (wd === 0) return addDaysUtc(dt, -2);
  return dt;
}

function lastBusinessDayOfMonth(year, month) {
  // dia 0 do proximo mes = ultimo dia do mes atual
  const lastDay = new Date(Date.UTC(year, month, 0));
  return prevBusinessDayWeekendOnly(lastDay);
}

function firstBusinessDayOfMonth(year, month) {
  return nextBusinessDayWeekendOnly(makeUtcDate(year, month, 1));
}

function sanitizeIcsSingleLine(text) {
  return String(text ?? "")
    .replace(/\r/g, " ")
    .replace(/\n/g, " ")
    .trim();
}

function escapeIcsText(text) {
  return String(text ?? "")
    .replace(/\r\n/g, "\n")
    .replace(/\r/g, "\n")
    .replace(/\\/g, "\\\\")
    .replace(/\n/g, "\\n")
    .replace(/,/g, "\\,")
    .replace(/;/g, "\\;");
}

function perfilLabels(perfil) {
  if (perfil === "segurado_especial") return ["Segurado Especial", "segurado-especial"];
  if (perfil === "pj_rural") return ["PJ Rural", "pj-rural"];
  return ["PF Contribuinte", "pf-contribuinte"];
}

export function buildIcsContent(perfilLabel, ano, eventos, diasAntecedencia, incluirVespera) {
  const alarmDays = [];
  if (diasAntecedencia > 0) alarmDays.push(diasAntecedencia);
  if (incluirVespera && !alarmDays.includes(1)) alarmDays.push(1);

  const calName = `campo-br ${perfilLabel} ${ano}`;
  const lines = [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//campo-br//Calendario Rural//PT-BR",
    "CALSCALE:GREGORIAN",
    "METHOD:PUBLISH",
    `X-WR-CALNAME:${escapeIcsText(calName)}`,
  ];

  for (const ev of eventos) {
    const d0 = parseIsoUtc(ev.data_limite);
    const d1 = addDaysUtc(d0, 1);
    const startCompact = formatCompactUtc(d0);
    const endCompact = formatCompactUtc(d1);
    const safeCodigo = sanitizeIcsSingleLine(ev.codigo);
    const safeUrl = sanitizeIcsSingleLine(ev.url_oficial);
    const descFull = `${ev.descricao} | Competencia: ${ev.competencia} | Base legal: ${ev.base_legal} | Canal oficial: ${safeUrl}`;
    lines.push(
      "BEGIN:VEVENT",
      `UID:campo-br-${safeCodigo}@vstiago.github.io`,
      `DTSTAMP:${DTSTAMP_FIXO}`,
      `DTSTART;VALUE=DATE:${startCompact}`,
      `DTEND;VALUE=DATE:${endCompact}`,
      `SUMMARY:${escapeIcsText(ev.titulo)}`,
      `DESCRIPTION:${escapeIcsText(descFull)}`,
      `CATEGORIES:${sanitizeIcsSingleLine(ev.categoria).toUpperCase()}`,
      `URL:${safeUrl}`,
    );
    for (const d of alarmDays) {
      lines.push(
        "BEGIN:VALARM",
        `TRIGGER:-P${d}D`,
        "ACTION:DISPLAY",
        `DESCRIPTION:${escapeIcsText(ev.titulo)}`,
        "END:VALARM",
      );
    }
    lines.push("END:VEVENT");
  }

  lines.push("END:VCALENDAR", "");
  return lines.join("\r\n");
}

const VALID_PERFIS = new Set(["segurado_especial", "pf_contribuinte", "pj_rural"]);
const VALID_UFS = new Set([
  "AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS", "MT",
  "PA", "PB", "PE", "PI", "PR", "RJ", "RN", "RO", "RR", "RS", "SC", "SE", "SP", "TO",
]);

function formatBrUtc(dt) {
  return `${pad2(dt.getUTCDate())}/${pad2(dt.getUTCMonth() + 1)}/${dt.getUTCFullYear()}`;
}

/**
 * Gera calendario rural deterministico e arquivo .ics RFC 5545 offline.
 */
export function gerarCalendarioCampo(input, paramsPayload, versionOrDate = null) {
  const targetVer = versionOrDate ?? input.versao_normativa ?? "2027-01";
  const params = selectParamsVersion(paramsPayload, targetVer);

  const cal = params.calendario_rural;
  const irpfP = params.irpf_rural;
  const refP = params.reforma_rural;
  const gsP = params.garantia_safra;

  const ano = Number(input.ano_calendario ?? 2027);
  if (ano !== 2026 && ano !== 2027) {
    throw new Error("ano_calendario deve ser 2026 ou 2027.");
  }
  const perfil = input.perfil_produtor || "pf_contribuinte";
  if (!VALID_PERFIS.has(perfil)) {
    throw new Error(`perfil_produtor inválido: ${perfil}.`);
  }
  const receita = rat(input.receita_bruta_anual ?? "0");
  if (rCmp(receita, rat("0")) < 0) {
    throw new Error("receita_bruta_anual deve ser não negativa.");
  }
  const possuiEmpregados = Boolean(input.possui_empregados);
  const participaGs = Boolean(input.participa_garantia_safra);
  const uf = String(input.uf || "MG").trim().toUpperCase();
  if (!VALID_UFS.has(uf)) {
    throw new Error(`UF inválida: ${uf}.`);
  }
  const rawDias = input.dias_antecedencia ?? 7;
  const diasNum = Number(rawDias);
  if (!Number.isFinite(diasNum) || !Number.isInteger(diasNum) || diasNum < 0 || diasNum > 60) {
    throw new Error("dias_antecedencia deve ser um inteiro entre 0 e 60.");
  }
  const diasAntecedencia = diasNum;
  const incluirVespera = input.incluir_vespera !== undefined ? Boolean(input.incluir_vespera) : true;

  const eventos = [];
  const alertas = [];

  // 1. FUNRURAL opcao anual irretratavel
  if (perfil === "pf_contribuinte" || perfil === "pj_rural") {
    const prazoFunrural =
      ano === 2027 ? cal.prazo_opcao_funrural : formatIsoUtc(prevBusinessDayWeekendOnly(makeUtcDate(2026, 2, 20)));
    eventos.push({
      codigo: `funrural-opcao-${ano}`,
      data_limite: prazoFunrural,
      competencia: `Janeiro/${ano}`,
      titulo: `FUNRURAL ${ano}: Opcao Anual Irretratavel (Comercializacao vs. Folha)`,
      categoria: "funrural",
      criticidade: "critica",
      descricao:
        "Definir na competencia janeiro (via eSocial/DCTFWeb) a opcao irretratavel para todo o ano-calendario. Mesmo na opcao pela folha, o SENAR permanece sobre a comercializacao.",
      base_legal: "Lei no 13.606/2018; IN RFB no 2.110/2022",
      url_oficial: URL_ESOCIAL,
      provisional: false,
    });
  } else {
    alertas.push(
      "Segurado especial nao possui opcao anual pela folha no FUNRURAL; recolhe exclusivamente sobre a comercializacao.",
    );
  }

  // 2. Inicio cobranca CBS / CNPJ tecnico (2027)
  if (
    ano === 2027 &&
    perfil !== "segurado_especial" &&
    rCmp(receita, rat(refP.limite_nao_contribuinte_anual)) >= 0
  ) {
    const cbsProvisoria = Boolean(cal.provisional || refP.provisional);
    const cbsDate = parseIsoUtc(cal.inicio_cbs_cnpj_tecnico);
    const cbsComp = `${cbsDate.getUTCFullYear()}-${pad2(cbsDate.getUTCMonth() + 1)}`;
    const cbsDataBr = formatBrUtc(cbsDate);
    eventos.push({
      codigo: "reforma-cbs-cnpj-tecnico-2027",
      data_limite: cal.inicio_cbs_cnpj_tecnico,
      competencia: cbsComp,
      titulo: `CBS / CNPJ Tecnico Rural (LC 214/2025)${cbsProvisoria ? " [PROVISORIO]" : ""}`,
      categoria: "reforma_tributaria",
      criticidade: "critica",
      descricao: `Receita igual ou superior a ${rFormatBrl(rat(refP.limite_nao_contribuinte_anual))}: verificar enquadramento obrigatorio em IBS/CBS e CNPJ tecnico conforme regulamentacao federal.`,
      base_legal: "LC no 214/2025 (arts. 164-168); acordo STF 21/12/2026 (provisorio)",
      url_oficial: URL_RECEITA,
      provisional: cbsProvisoria,
    });
    if (cbsProvisoria) {
      alertas.push(
        `A data de inicio da CBS e CNPJ tecnico (${cbsDataBr}) reflete o acordo STF de 21/12/2026 e permanece PROVISORIA ate referendo e ato regulamentar.`,
      );
    }
  }

  // 3. IRPF Atividade Rural / LCDPR (ultimo dia util de maio)
  const prazoIrpf = formatIsoUtc(lastBusinessDayOfMonth(ano, cal.irpf_lcdpr_mes));
  if (perfil === "pf_contribuinte") {
    const lcdprObrig = rCmp(receita, rat(irpfP.limite_lcdpr_anual)) > 0;
    const tituloIrpf = lcdprObrig
      ? `Entrega IRPF Atividade Rural e LCDPR Obrigatorio (ano-base ${ano - 1})`
      : `Prazo IRPF Atividade Rural / DAA (ano-base ${ano - 1})`;
    const descIrpf = lcdprObrig
      ? `Receita bruta anual acima de ${rFormatBrl(rat(irpfP.limite_lcdpr_anual))}: transmissao obrigatoria do LCDPR e da DAA atividade rural ate o ultimo dia util de maio.`
      : `Conferir apuracao pelo resultado real ou arbitramento de 20% e obrigatoriedade DAA (referencia ${rFormatBrl(rat(irpfP.limite_obrigatoriedade_irpf_rural))}).`;
    eventos.push({
      codigo: `irpf-lcdpr-${ano}`,
      data_limite: prazoIrpf,
      competencia: `Ano-base ${ano - 1}`,
      titulo: tituloIrpf,
      categoria: "irpf_lcdpr",
      criticidade: lcdprObrig ? "critica" : "alta",
      descricao: descIrpf,
      base_legal: "Lei no 8.023/1990; IN RFB no 1.848/2018 e no 1.903/2019",
      url_oficial: URL_RECEITA,
      provisional: false,
    });
  } else if (
    perfil === "segurado_especial" &&
    rCmp(receita, rat(irpfP.limite_obrigatoriedade_irpf_rural)) > 0
  ) {
    eventos.push({
      codigo: `irpf-rural-ref-${ano}`,
      data_limite: prazoIrpf,
      competencia: `Ano-base ${ano - 1}`,
      titulo: `Conferencia DAA Atividade Rural (ano-base ${ano - 1})`,
      categoria: "irpf_lcdpr",
      criticidade: "alta",
      descricao: `Receita bruta informada acima da referencia de ${rFormatBrl(rat(irpfP.limite_obrigatoriedade_irpf_rural))}. Confirmar se ha obrigatoriedade de entrega da DAA na IN RFB do exercicio.`,
      base_legal: "Lei no 8.023/1990; IN RFB DAA anual",
      url_oficial: URL_RECEITA,
      provisional: false,
    });
  }

  // 4. Abertura do Plano Safra
  eventos.push({
    codigo: `plano-safra-abertura-${ano}`,
    data_limite: formatIsoUtc(makeUtcDate(ano, cal.inicio_plano_safra_mes, cal.inicio_plano_safra_dia)),
    competencia: `Safra ${ano}/${ano + 1}`,
    titulo: `Abertura do Plano Safra ${ano}/${ano + 1}`,
    categoria: "plano_safra",
    criticidade: "media",
    descricao:
      "Inicio da vigencia das novas linhas, tetos e taxas de juros de custeio e investimento rural (PRONAF, PRONAMP e Empresarial).",
    base_legal: "Lei no 11.326/2006; MCR Cap. 10; Resolucoes CMN anuais",
    url_oficial: URL_GOV_MAPA,
    provisional: false,
  });

  // 5. DITR
  eventos.push({
    codigo: `ditr-abertura-${ano}`,
    data_limite: formatIsoUtc(firstBusinessDayOfMonth(ano, cal.ditr_inicio_mes)),
    competencia: `Exercicio ${ano}`,
    titulo: `Abertura do periodo de entrega da DITR ${ano}`,
    categoria: "ditr",
    criticidade: "media",
    descricao:
      "Separar dados de area total, APP/Reserva Legal (ADA/IBAMA quando aplicavel), area utilizada e VTN municipal antes de transmitir a declaracao do ITR.",
    base_legal: "Lei no 9.393/1996; IN RFB DITR anual",
    url_oficial: URL_RECEITA,
    provisional: false,
  });
  eventos.push({
    codigo: `ditr-prazo-final-${ano}`,
    data_limite: formatIsoUtc(lastBusinessDayOfMonth(ano, cal.ditr_fim_mes)),
    competencia: `Exercicio ${ano}`,
    titulo: `Prazo final de entrega da DITR ${ano}`,
    categoria: "ditr",
    criticidade: "critica",
    descricao:
      "Ultimo dia util previsto de setembro para entrega da DITR e pagamento da quota unica ou 1a quota do ITR (confirmar portaria/IN RFB do exercicio).",
    base_legal: "Lei no 9.393/1996; IN RFB DITR anual",
    url_oficial: URL_RECEITA,
    provisional: false,
  });

  // 6. CCIR (taxa anual INCRA)
  eventos.push({
    codigo: `ccir-incra-info-${ano}`,
    data_limite: formatIsoUtc(firstBusinessDayOfMonth(ano, 10)),
    competencia: `Exercicio ${ano}`,
    titulo: `Marco informativo: CCIR / Taxa de Servicos Cadastrais INCRA (${ano})`,
    categoria: "ccir",
    criticidade: "info",
    descricao:
      "Conferir liberacao e quitacao anual do Certificado de Cadastro de Imovel Rural (CCIR) no portal oficial do INCRA. Nunca informe o numero aqui.",
    base_legal: "Lei no 4.947/1966; normas anuais do INCRA",
    url_oficial: URL_GOV_INCRA,
    provisional: false,
  });

  // 7. Garantia-Safra
  if (participaGs) {
    if (Array.isArray(gsP.estados_habilitados) && gsP.estados_habilitados.includes(uf)) {
      eventos.push({
        codigo: `garantia-safra-adesao-${ano}`,
        data_limite: formatIsoUtc(prevBusinessDayWeekendOnly(makeUtcDate(ano, 11, 30))),
        competencia: `Safra ${ano}/${ano + 1}`,
        titulo: `Garantia-Safra (${uf}): Conferir adesao e boleto municipal`,
        categoria: "garantia_safra",
        criticidade: "alta",
        descricao:
          "Confirmar junto a secretaria municipal de agricultura ou EMATER o prazo oficial estadual SAF/MDA de inscricao e pagamento do boleto de adesao.",
        base_legal: "Lei no 10.420/2002; Lei no 15.236/2025; Decreto no 12.889/2026",
        url_oficial: URL_GOV_MDA,
        provisional: false,
      });
    } else {
      alertas.push(
        `Garantia-Safra nao adicionado: a UF ${uf} nao consta na lista de estados habilitados nos parametros vigentes.`,
      );
    }
  }

  // 8. Folha / eSocial rural (dia 20 antecipado para dia util anterior se fds)
  if (possuiEmpregados) {
    for (let m = 1; m <= 12; m += 1) {
      const dueDt = prevBusinessDayWeekendOnly(makeUtcDate(ano, m, 20));
      const compM = m === 1 ? 12 : m - 1;
      const compY = m === 1 ? ano - 1 : ano;
      const compStr = `${compY}-${pad2(compM)}`;
      eventos.push({
        codigo: `esocial-folha-rural-${ano}-${pad2(m)}`,
        data_limite: formatIsoUtc(dueDt),
        competencia: compStr,
        titulo: `Folha / eSocial Rural e DCTFWeb (${pad2(compM)}/${compY})`,
        categoria: "folha_esocial",
        criticidade: "alta",
        descricao:
          "Transmitir eventos de folha rural no eSocial e quitar contribuicoes previdenciarias via DCTFWeb (recolhimento dia 20 antecipado para o dia util anterior quando nao ha expediente bancario).",
        base_legal: 'Lei no 8.212/1991, art. 30, I, "b"; Manual eSocial',
        url_oficial: URL_ESOCIAL,
        provisional: false,
      });
    }
  }

  eventos.sort((a, b) => {
    const dc = a.data_limite.localeCompare(b.data_limite);
    return dc !== 0 ? dc : a.codigo.localeCompare(b.codigo);
  });

  const [perfilLabel, perfilSlug] = perfilLabels(perfil);
  const icsFilename = `calendario-rural-${perfilSlug}-${ano}.ics`;
  const icsContent = buildIcsContent(perfilLabel, ano, eventos, diasAntecedencia, incluirVespera);

  alertas.push(
    "Os ajustes de vencimento consideram apenas sabados e domingos; confirme eventuais feriados nacionais, estaduais ou municipais no calendario oficial do orgao.",
  );

  const citacoes = [
    {
      norma: "Lei nº 13.606/2018 e IN RFB nº 2.110/2022",
      dispositivo: "Opcao anual irretratavel na competencia janeiro",
      url_oficial: URL_PLANALTO_13606,
      resumo: "Disciplina o prazo da opcao entre comercializacao e folha no FUNRURAL.",
      provisional: false,
    },
    {
      norma: "Lei nº 9.393/1996",
      dispositivo: "DITR anual",
      url_oficial: URL_PLANALTO_9393,
      resumo: "Regulamenta declaracao e pagamento anual do ITR (agosto/setembro).",
      provisional: false,
    },
    {
      norma: "Lei nº 8.023/1990 e IN RFB nº 1.848/2018",
      dispositivo: "DAA atividade rural e LCDPR",
      url_oficial: URL_PLANALTO_8023,
      resumo: "Disciplina prazo e obrigacoes da apuracao do IRPF rural e LCDPR.",
      provisional: false,
    },
    {
      norma: "LC nº 214/2025 e Acordo STF 21/12/2026",
      dispositivo: "Transicao CBS / CNPJ tecnico rural",
      url_oficial: URL_RECEITA,
      resumo: "Marco de inicio previsto para contribuintes acima de R$ 3,6M/ano.",
      provisional: Boolean(cal.provisional),
    },
  ];

  return {
    versao_parametros: params.meta.version,
    provisional: Boolean(cal.provisional),
    ano_calendario: ano,
    perfil_produtor: perfil,
    uf,
    total_eventos: eventos.length,
    eventos_criticos: eventos.filter((e) => e.criticidade === "critica").length,
    ics_filename: icsFilename,
    ics_content: icsContent,
    eventos,
    alertas,
    citacoes,
    aviso_legal: AVISO_LEGAL_CAMPO,
  };
}
