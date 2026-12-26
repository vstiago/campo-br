/**
 * Motor determinístico de enquadramento do Segurado Especial (Lei nº 8.213/1991).
 * Espelho exato de `src/campo_br/rules/segurado_especial.py` com aritmética BigInt pura.
 */

import {
  AVISO_LEGAL_CAMPO,
  R_ZERO,
  rCmp,
  rDiv,
  rFixed,
  rMul,
  rToPlainString,
  rat,
  selectParamsVersion,
} from "./money.js";

export const CROSS_LINK_DIREITOS_BR_INSS = "https://vstiago.github.io/direitos-br/inss/";

const URL_LEI_8213 = "https://www.planalto.gov.br/ccivil_03/leis/l8213cons.htm";
const URL_DEC_3048 = "https://www.planalto.gov.br/ccivil_03/decreto/d3048.htm";
const URL_LEI_13846 = "https://www.planalto.gov.br/ccivil_03/_ato2019-2022/2019/lei/l13846.htm";
const VALID_VERSIONS = ["2026-12", "2027-01"];
const VALID_SEXOS = ["M", "F"];

function fmtDecBrMin(value, minDecimals = 0) {
  const text = typeof value === "string" ? value.trim() : rToPlainString(value, 6);
  if (text.includes(".")) {
    const [intPart, rawFrac] = text.split(".", 2);
    let frac = rawFrac.replace(/0+$/, "");
    if (frac.length < minDecimals) {
      frac = frac.padEnd(minDecimals, "0");
    }
    return frac ? `${intPart},${frac}` : intPart;
  }
  if (minDecimals > 0) {
    return `${text},${"0".repeat(minDecimals)}`;
  }
  return text;
}

function assertStrictInt(raw, fieldName, min, max, defaultValue = undefined) {
  if (raw === undefined) {
    if (defaultValue !== undefined) return defaultValue;
    throw new Error(`Campo '${fieldName}' é obrigatório.`);
  }
  if (typeof raw === "boolean" || raw === null) {
    throw new Error(`Campo '${fieldName}' deve ser um número inteiro.`);
  }
  let val;
  if (typeof raw === "number") {
    if (!Number.isInteger(raw) || !Number.isSafeInteger(raw)) {
      throw new Error(`Campo '${fieldName}' deve ser um número inteiro válido.`);
    }
    val = raw;
  } else if (typeof raw === "string") {
    const trimmed = raw.trim();
    if (!trimmed || !/^-?\d+$/.test(trimmed)) {
      throw new Error(`Campo '${fieldName}' deve conter apenas dígitos inteiros.`);
    }
    val = Number(trimmed);
    if (!Number.isSafeInteger(val)) {
      throw new Error(`Campo '${fieldName}' fora da faixa inteira segura.`);
    }
  } else {
    throw new Error(`Tipo inválido para '${fieldName}'.`);
  }
  if (val < min || val > max) {
    throw new Error(`Campo '${fieldName}' deve estar entre ${min} e ${max}.`);
  }
  return val;
}

function assertStrictBool(raw, fieldName, defaultValue = false) {
  if (raw === undefined) return defaultValue;
  if (typeof raw !== "boolean") {
    throw new Error(`Campo '${fieldName}' deve ser verdadeiro ou falso.`);
  }
  return raw;
}

function assertStrictDecimal(raw, fieldName, { gtZero = false } = {}) {
  if (typeof raw === "boolean" || raw === null || raw === undefined) {
    throw new Error(`Campo '${fieldName}' é obrigatório.`);
  }
  if (typeof raw === "string" && !raw.trim()) {
    throw new Error(`Campo '${fieldName}' não pode ficar vazio.`);
  }
  const value = rat(raw);
  if (gtZero && rCmp(value, R_ZERO) <= 0) {
    throw new Error(`Campo '${fieldName}' deve ser maior que zero.`);
  }
  return value;
}

function assertStrictCodigoIbge(raw) {
  if (typeof raw === "boolean" || raw === null || raw === undefined) {
    throw new Error("Código IBGE inválido. Informe exatamente 7 dígitos numéricos.");
  }
  if (typeof raw === "number") {
    if (!Number.isInteger(raw) || raw < 1000000 || raw > 9999999) {
      throw new Error("Código IBGE inválido. Informe exatamente 7 dígitos numéricos.");
    }
    return String(raw);
  }
  if (typeof raw === "string") {
    const trimmed = raw.trim();
    if (!/^\d{7}$/.test(trimmed)) {
      throw new Error("Código IBGE inválido. Informe exatamente 7 dígitos numéricos.");
    }
    return trimmed;
  }
  throw new Error("Código IBGE inválido. Informe exatamente 7 dígitos numéricos.");
}

function buildChecklistProvas() {
  return [
    "Autodeclaração do segurado especial (anexo oficial do INSS, Lei nº 13.846/2019) ratificada por bases públicas ou entidades conveniadas.",
    "Notas fiscais de entrada/saída ou talão/bloco de produtor rural comprovando comercialização da produção em regime familiar.",
    "Cadastro Nacional da Agricultura Familiar (CAF) ou DAP histórica dentro do prazo de validade (nunca informe o número neste aplicativo).",
    "Contratos de parceria, meação, arrendamento ou comodato rural devidamente assinados e com indicação da área explorada.",
    "Comprovantes cadastrais e tributários rurais (ITR, CCIR, declaração de imposto rural ou registro sindical rural) — apenas para guardar e apresentar ao INSS.",
    "Documentos contemporâneos que vinculem o grupo familiar ao campo: histórico escolar, certidões civis, ficha de saúde, título eleitoral ou comprovante de residência rural.",
  ];
}

function buildCitacoes(sp) {
  return [
    {
      norma: "Lei nº 8.213/1991",
      dispositivo: "Art. 11, VII, §§ 7º, 8º, 9º e 14; art. 39, I; art. 48, § 1º",
      url_oficial: URL_LEI_8213,
      resumo:
        "Define o segurado especial (até 4 MF, auxílio eventual até 120 pessoas-dia/ano, atividade urbana até 120 dias/ano) e a aposentadoria por idade rural (60 anos homem, 55 anos mulher, 180 meses de efetivo exercício).",
      provisional: Boolean(sp.provisional),
    },
    {
      norma: "Decreto nº 3.048/1999",
      dispositivo: "Art. 9º, VII",
      url_oficial: URL_DEC_3048,
      resumo:
        "Regulamenta os requisitos e hipóteses de descaracterização da condição de segurado especial no Regime Geral de Previdência Social (RGPS).",
      provisional: Boolean(sp.provisional),
    },
    {
      norma: "Lei nº 13.846/2019",
      dispositivo: "Art. 24 (alterou art. 106 da Lei nº 8.213/1991)",
      url_oficial: URL_LEI_13846,
      resumo:
        "Estabelece a autodeclaração do segurado especial ratificada por bases governamentais para comprovação do tempo de atividade rural.",
      provisional: Boolean(sp.provisional),
    },
  ];
}

/**
 * Avalia enquadramento como Segurado Especial e aposentadoria por idade rural.
 */
export function avaliarSeguradoEspecial(input, municipio, paramsPayload, versionOrDate = null) {
  const codigoIbge = assertStrictCodigoIbge(input?.codigo_ibge ?? municipio?.code_muni);
  if (!municipio || String(municipio.code_muni) !== codigoIbge) {
    throw new Error(`Município IBGE não encontrado: ${codigoIbge}.`);
  }

  const areaTotal = assertStrictDecimal(input?.area_total_ha, "área total", { gtZero: true });
  const pessoasDiaEventual = assertStrictInt(
    input?.pessoas_dia_eventual_ano,
    "pessoas-dia de auxílio eventual",
    0,
    3650,
    0,
  );
  const possuiEmpregadoPermanente = assertStrictBool(
    input?.possui_empregado_permanente,
    "empregado permanente",
    false,
  );
  const diasAtividadeUrbana = assertStrictInt(
    input?.dias_atividade_urbana_ano,
    "dias de atividade urbana",
    0,
    365,
    0,
  );
  const possuiCnpjOuEmpresa = assertStrictBool(
    input?.possui_cnpj_ou_empresa,
    "possui CNPJ ou empresa",
    false,
  );
  const outraFonteRenda = assertStrictBool(
    input?.outra_fonte_renda_descaracterizante,
    "outra fonte de renda descaracterizante",
    false,
  );
  const sexo = input?.sexo;
  if (!VALID_SEXOS.includes(sexo)) {
    throw new Error("Campo 'sexo' deve ser 'M' ou 'F'.");
  }
  const idadeAnos = assertStrictInt(input?.idade_anos, "idade", 16, 120);
  const anosAtividadeRural = assertStrictInt(
    input?.anos_atividade_rural,
    "anos de atividade rural",
    0,
    100,
  );
  const possuiCafAtiva = assertStrictBool(input?.possui_caf_ativa, "possui CAF ativa", false);

  const versaoReq = versionOrDate ?? input?.versao_normativa ?? "2027-01";
  if (versionOrDate === null && input?.versao_normativa !== undefined && !VALID_VERSIONS.includes(input.versao_normativa)) {
    throw new Error(`Versão normativa inválida: '${input.versao_normativa}'.`);
  }

  const ver = selectParamsVersion(paramsPayload, versaoReq);
  const sp = ver.segurado_especial;
  const mfHa = rat(String(municipio.mf_ha));
  const maxMf = rat(sp.max_modulos_fiscais);

  // Comparação EXATA sem arredondamento intermediário.
  const limite4Mf = rMul(mfHa, maxMf);
  const dentroLimite4Mf = rCmp(areaTotal, limite4Mf) <= 0;
  const modulosFiscaisExibicao = rFixed(rDiv(areaTotal, mfHa), 4);

  const maxMfTxt = fmtDecBrMin(sp.max_modulos_fiscais);
  const limiteHaTxt = fmtDecBrMin(limite4Mf);
  const areaTxt = fmtDecBrMin(areaTotal);

  const riscos = [];
  const alertas = [];

  if (!dentroLimite4Mf) {
    riscos.push(
      `Área explorada (${areaTxt} ha) acima do limite exato de ${maxMfTxt} módulos fiscais em ${municipio.name}/${municipio.uf} (${limiteHaTxt} ha).`,
    );
  }
  if (possuiEmpregadoPermanente) {
    riscos.push(
      "Contratação de empregado permanente descaracteriza o regime de economia familiar (Lei nº 8.213/1991, art. 11, VII).",
    );
  }
  if (pessoasDiaEventual > sp.max_pessoas_dia_ano) {
    riscos.push(
      `Auxílio eventual de terceiros (${pessoasDiaEventual} pessoas-dia/ano) excede o teto legal de ${sp.max_pessoas_dia_ano} pessoas-dia por ano civil (Lei nº 8.213/1991, art. 11, VII c/c § 7º).`,
    );
  }
  if (diasAtividadeUrbana > sp.max_dias_atividade_urbana_ano) {
    riscos.push(
      `Atividade remunerada urbana (${diasAtividadeUrbana} dias/ano) excede o limite legal de ${sp.max_dias_atividade_urbana_ano} dias por ano civil (Lei nº 8.213/1991, art. 11, § 9º, III).`,
    );
  }
  if (possuiCnpjOuEmpresa) {
    riscos.push(
      "Existência de registro empresarial ou participação societária gera risco real de descaracterização do regime de economia familiar (Lei nº 8.213/1991, art. 11, § 14). Exceção educativa: o art. 11, §§ 8º e 9º da Lei nº 8.213/1991 preserva o segurado especial em hipóteses restritas (como atividade artesanal com matéria-prima própria, turismo rural até 120 dias/ano ou atividade remunerada até 120 dias/ano), e MEI rural/sociedade rural deve ser analisado com cautela — confirme no INSS ou com advogado.",
    );
  }
  if (outraFonteRenda) {
    riscos.push(
      "Outra fonte de renda não excetuada pelo art. 11, §§ 8º e 9º da Lei nº 8.213/1991 afasta o enquadramento como segurado especial.",
    );
  }

  const enquadrado = riscos.length === 0;
  const statusEnquadramento = enquadrado ? "enquadrado" : "desenquadrado";

  const idadeMinima = sexo === "M" ? sp.idade_aposentadoria_homem : sp.idade_aposentadoria_mulher;
  const mesesCarenciaExigidos = sp.carencia_meses;
  const mesesCarenciaEstimados = anosAtividadeRural * 12;
  const anosFaltantesIdade = Math.max(0, idadeMinima - idadeAnos);
  const anosFaltantesTempo =
    mesesCarenciaEstimados < mesesCarenciaExigidos
      ? Math.trunc((mesesCarenciaExigidos - mesesCarenciaEstimados + 11) / 12)
      : 0;
  const elegivelAposentadoriaRural =
    enquadrado && idadeAnos >= idadeMinima && mesesCarenciaEstimados >= mesesCarenciaExigidos;

  const funruralSePct = fmtDecBrMin(ver.funrural.segurado_especial.total, 2);
  const compatibilidadePoliticas = [
    possuiCafAtiva
      ? "CAF (Cadastro Nacional da Agricultura Familiar): situação informada como ativa."
      : "CAF (Cadastro Nacional da Agricultura Familiar): recomendada para comprovar acesso a políticas públicas rurais (emitida via EMATER/ATER ou entidade habilitada).",
    dentroLimite4Mf
      ? `PRONAF: o limite fundiário de até ${maxMfTxt} módulos fiscais é compatível com o critério de área do PRONAF; a concessão também exige critérios de renda e origem.`
      : `PRONAF: área acima de ${maxMfTxt} módulos fiscais inviabiliza o enquadramento fundiário geral do PRONAF.`,
    "PAA (Programa de Aquisição de Alimentos): produtores enquadrados na agricultura familiar com CAF ativa podem participar de chamadas públicas e compras institucionais.",
    `FUNRURAL: alíquota total sobre a comercialização da produção rural de ${funruralSePct}% (previdência, RAT e SENAR somados), sem opção de substituição pela folha de pagamento.`,
  ];

  if (!enquadrado) {
    alertas.push(
      "Há pelo menos um fator de risco ou descaracterização. Caso perca a condição de segurado especial, o produtor passa a contribuir como contribuinte individual rural para manter cobertura previdenciária.",
    );
  } else if (pessoasDiaEventual === sp.max_pessoas_dia_ano) {
    alertas.push(
      `Auxílio eventual exatamente no teto legal de ${sp.max_pessoas_dia_ano} pessoas-dia/ano: qualquer contratação adicional no mesmo ano civil descaracteriza o enquadramento.`,
    );
  }
  if (enquadrado && diasAtividadeUrbana === sp.max_dias_atividade_urbana_ano) {
    alertas.push(
      `Atividade urbana exatamente no teto legal de ${sp.max_dias_atividade_urbana_ano} dias/ano: dias adicionais no mesmo ano civil afastam a condição de segurado especial.`,
    );
  }

  if (elegivelAposentadoriaRural) {
    alertas.push(
      "Pelos dados informados, há atendimento dos requisitos de idade e tempo mínimo para aposentadoria por idade rural. A concessão depende da comprovação material no INSS.",
    );
  } else {
    alertas.push(
      `Faltam ${anosFaltantesIdade} ano(s) de idade e ${anosFaltantesTempo} ano(s) de atividade rural para a regra específica de aposentadoria por idade rural (${idadeMinima} anos e ${Math.trunc(mesesCarenciaExigidos / 12)} anos de exercício rural).`,
    );
  }

  alertas.push(
    "Este módulo avalia exclusivamente regras específicas do Segurado Especial rural. Para aposentadoria híbrida, regras de transição ou demais benefícios do INSS, utilize o simulador geral do direitos-br.",
  );
  if (!possuiCafAtiva) {
    alertas.push(
      "Manter a CAF ativa na EMATER/ATER facilita a comprovação da atividade familiar e o acesso ao PRONAF e ao PAA.",
    );
  }

  return {
    versao_parametros: ver.meta.version,
    provisional: Boolean(sp.provisional),
    codigo_ibge: String(municipio.code_muni),
    municipio_nome: municipio.name,
    uf: municipio.uf,
    modulo_fiscal_ha: rToPlainString(mfHa),
    limite_4_mf_ha: rToPlainString(limite4Mf),
    modulos_fiscais_exibicao: modulosFiscaisExibicao,
    dentro_limite_4_mf: dentroLimite4Mf,
    enquadrado,
    status_enquadramento: statusEnquadramento,
    riscos_descaracterizacao: riscos,
    elegivel_aposentadoria_rural: elegivelAposentadoriaRural,
    idade_minima_aposentadoria: idadeMinima,
    meses_carencia_exigidos: mesesCarenciaExigidos,
    meses_carencia_estimados: mesesCarenciaEstimados,
    anos_faltantes_idade: anosFaltantesIdade,
    anos_faltantes_tempo: anosFaltantesTempo,
    compatibilidade_politicas: compatibilidadePoliticas,
    checklist_provas: buildChecklistProvas(),
    alertas,
    cross_link_direitos_br: CROSS_LINK_DIREITOS_BR_INSS,
    citacoes: buildCitacoes(sp),
    aviso_legal: AVISO_LEGAL_CAMPO,
  };
}
