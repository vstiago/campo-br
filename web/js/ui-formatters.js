/**
 * Helpers puros e testáveis de apresentação cidadã, classificação de erros,
 * KPIs compatíveis com report-core.js e tabelas responsivas do campo-br.
 */

export const TRACK_LABELS = Object.freeze({
  auto: "Automática",
  familiar: "Agricultura familiar",
  medio_empresarial: "Médio / empresarial",
  tecnico: "Técnico (ATER / Contador)",
});

export const PORTE_LABELS = Object.freeze({
  minifundio: "Minifúndio (< 1 MF)",
  pequena: "Pequena propriedade (1 a 4 MF)",
  media: "Média propriedade (4 a 15 MF)",
  grande: "Grande propriedade (> 15 MF)",
});

export const FUNRURAL_OPTION_LABELS = Object.freeze({
  folha: "Folha de pagamento",
  comercializacao: "Comercialização",
  empate: "Empate técnico",
  somente_comercializacao: "Somente comercialização",
});

export const REFORMA_STATUS_LABELS = Object.freeze({
  nao_contribuinte: "Não contribuinte (isento até R$ 3,6M)",
  contribuinte_obrigatorio: "Contribuinte obrigatório",
  contribuinte_voluntario: "Contribuinte opcional",
  produtor_integrado: "Produtor integrado",
});

export const REFORMA_REC_LABELS = Object.freeze({
  manter_nao_contribuinte: "Manter isenção (não contribuinte)",
  avaliar_opcao_voluntaria: "Avaliar opção voluntária",
  regime_regular_obrigatorio: "Regime regular obrigatório",
  avaliar_com_contador: "Avaliar com contador rural",
});

export const GARANTIA_SAFRA_LABELS = Object.freeze({
  elegivel: "Elegível",
  inelegivel: "Inelegível",
  pendente_confirmacao: "Pendente de confirmação",
  nao_aplicavel: "Fora da área SUDENE / AM",
});

export const CALENDAR_PROFILE_LABELS = Object.freeze({
  segurado_especial: "Segurado Especial",
  pf_contribuinte: "Produtor PF (Contribuinte Individual)",
  pj_rural: "Produtor PJ Rural",
  familiar_pronaf: "Agricultor Familiar (PRONAF)",
});

export const CALENDAR_PRIORITY_LABELS = Object.freeze({
  critica: "Crítica",
  alta: "Alta",
  media: "Média",
  baixa: "Baixa",
  info: "Informativa",
  informativa: "Informativa",
});

export const PGPM_STATUS_LABELS = Object.freeze({
  abaixo: "Abaixo do preço mínimo",
  acima: "Acima do preço mínimo",
  igual: "Igual ao preço mínimo",
  abaixo_do_minimo: "Abaixo do preço mínimo",
  acima_do_minimo: "Acima do preço mínimo",
  igual_ao_minimo: "Igual ao preço mínimo",
});

export const CONTRACT_RISK_LABELS = Object.freeze({
  baixo: "Baixo",
  medio: "Médio",
  alto: "Alto",
});

export const MODULE_TITLE_LABELS = Object.freeze({
  "raio-x": "Raio-X 60s",
  zarc: "ZARC 2026/27",
  funrural: "FUNRURAL 2027",
  "reforma-rural": "Reforma Rural (LC 214)",
  "credito-safra": "Crédito Safra & PROAGRO",
  "garantia-safra": "Garantia-Safra",
  "terra-itr": "Terra & ITR",
  "irpf-lcdpr": "IRPF & LCDPR",
  "calendario-campo": "Calendário Rural",
  "segurado-especial": "Segurado Especial",
  "trabalho-rural": "Trabalho Rural",
  "compras-publicas": "PNAE 45% & PAA",
  "pgpm-pgpaf": "PGPM & PGPAF",
  "contratos-agrarios": "Contratos Agrários",
  "pf-vs-pj-rural": "PF vs. PJ Rural",
  "renegociacao-credito": "Renegociação Rural (MCR 2-6-4)",
  "romaneio-graos": "Romaneio de Grãos",
  pecuaria: "Pecuária & Lotação ITR",
  "boi-gordo": "Boi Gordo",
  "pecuaria-leite": "Pecuária Leiteira",
  "campo-util": "Canivete Agronômico",
  calagem: "Calagem de Solo",
  semeadura: "Taxa de Semeadura",
  "calibracao-pulverizador": "Calibração de Pulverizador",
  "medidas-agrarias": "Medidas Agrárias",
  "energia-irrigacao": "Energia & Irrigação",
  "delta-t-clima": "Delta-T 72h",
});

const LABEL_MAPS = Object.freeze({
  track: TRACK_LABELS,
  porte: PORTE_LABELS,
  funrural: FUNRURAL_OPTION_LABELS,
  reforma_status: REFORMA_STATUS_LABELS,
  reforma_rec: REFORMA_REC_LABELS,
  garantia_safra: GARANTIA_SAFRA_LABELS,
  calendar_profile: CALENDAR_PROFILE_LABELS,
  calendar_priority: CALENDAR_PRIORITY_LABELS,
  pgpm_status: PGPM_STATUS_LABELS,
  contract_risk: CONTRACT_RISK_LABELS,
  module: MODULE_TITLE_LABELS,
});

const FIELD_HUMAN_LABELS = Object.freeze({
  peso_bruto_kg: "Peso bruto (kg)",
  tara_kg: "Tara do caminhão (kg)",
  umidade_pct: "Umidade (%)",
  impureza_pct: "Impureza (%)",
  avariados_pct: "Avariados (%)",
  area_total_ha: "Área total (ha)",
  area_pastagem_ha: "Área de pastagem (ha)",
  receita_bruta_anual_brl: "Receita bruta anual (R$)",
  despesas_dedutiveis_anual_brl: "Despesas dedutíveis anuais (R$)",
  folha_salarial_anual_brl: "Folha salarial anual (R$)",
  aliquota_media_insumos_pct: "Alíquota média dos insumos (%)",
  calcular_funrural: "Cálculo do FUNRURAL",
  saldo_devedor_brl: "Saldo devedor (R$)",
  valor_financiado_brl: "Valor financiado (R$)",
  valor_parcela_vencendo_brl: "Valor da parcela vencendo (R$)",
  taxa_contratual_anual_pct: "Taxa contratual anual (%)",
  taxa_inadimplencia_anual_pct: "Taxa de inadimplência anual (%)",
  multa_atraso_pct: "Multa por atraso (%)",
  data_vencimento_parcela: "Data de vencimento da parcela",
  data_protocolo_previsto: "Data prevista do protocolo",
  produto_pgpaf: "Produto PGPAF",
  prazo_total_meses: "Prazo total (meses)",
  carencia_meses: "Carência (meses)",
  prazo_anos: "Prazo (anos)",
  carencia_anos: "Carência (anos)",
  rendimento_carcaca_pct: "Rendimento de carcaça (%)",
  temperatura_c: "Temperatura (°C)",
  umidade_relativa_pct: "Umidade relativa (%)",
});

const PII_ERROR_RE =
  /privacidade|não é permitido|nao e permitido|detectad[oa]s? no texto|inscrição estadual|\b(?:CPF|CNPJ|CAR|CCIR|NIRF|CIB|CAF|DAP|SISBOV|GTA|brinco|placa|defensivos?|agrot[oó]xicos?|receitu[aá]rios?|herbicidas?|inseticidas?|fungicidas?|coordenadas|unidade_consumidora|numero_uc|codigo_uc|instalacao|medidor|fatura_pdf|conta_luz_pdf|principio_ativo|ingrediente_ativo)\b/i;

/**
 * Converte um identificador interno (slug) para rótulo legível e acentuado em pt-BR.
 * @param {keyof typeof LABEL_MAPS} kind
 * @param {unknown} rawValue
 * @returns {string}
 */
export function humanizeSlug(kind, rawValue) {
  if (rawValue === null || rawValue === undefined || rawValue === "") return "—";
  const str = String(rawValue).trim();
  if (!str) return "—";
  const map = LABEL_MAPS[kind];
  if (map) {
    if (Object.prototype.hasOwnProperty.call(map, str)) return map[str];
    const lower = str.toLowerCase();
    if (Object.prototype.hasOwnProperty.call(map, lower)) return map[lower];
    const snake = lower.replace(/\s+/g, "_");
    if (Object.prototype.hasOwnProperty.call(map, snake)) return map[snake];
  }
  return str.replace(/_/g, " ");
}

/**
 * Substitui identificadores snake_case técnicos em mensagens de validação por nomes amigáveis.
 * @param {string} text
 * @returns {string}
 */
export function humanizeErrorFields(text) {
  let out = String(text || "").trim();
  for (const [key, label] of Object.entries(FIELD_HUMAN_LABELS)) {
    out = out.replace(new RegExp(`\\b${key}\\b`, "g"), label);
  }
  return out;
}

/**
 * Classifica um erro de formulário entre bloqueio de privacidade/segurança e erro de validação.
 * @param {unknown} err
 * @returns {{ kind: "pii" | "validation", prefix: string, message: string }}
 */
export function classifyUiError(err) {
  const raw =
    err && typeof err === "object" && "message" in err && typeof err.message === "string"
      ? err.message
      : String(err || "Verifique os valores informados.");
  const message = humanizeErrorFields(raw);
  if (PII_ERROR_RE.test(raw)) {
    return {
      kind: "pii",
      prefix: "Entrada bloqueada por privacidade: ",
      message,
    };
  }
  return {
    kind: "validation",
    prefix: "Verifique os dados informados: ",
    message,
  };
}

/**
 * Cria um cartão KPI compatível com ecobr-kit/report-core.js (.kpi-box + data-share-*).
 * @param {Document} doc
 * @param {string} label
 * @param {string} value
 * @param {string} [sub]
 * @param {boolean} [highlight]
 * @returns {HTMLElement}
 */
export function createKpiElement(doc, label, value, sub = "", highlight = false) {
  const card = doc.createElement("div");
  card.className = highlight ? "kpi-card kpi-box is-highlight" : "kpi-card kpi-box";
  card.setAttribute("data-share-highlight", "true");

  const lbl = doc.createElement("div");
  lbl.className = "kpi-label";
  lbl.setAttribute("data-share-label", "true");
  lbl.textContent = String(label ?? "");
  card.appendChild(lbl);

  const val = doc.createElement("div");
  val.className = "kpi-value";
  val.setAttribute("data-share-value", "true");
  val.textContent = String(value ?? "");
  card.appendChild(val);

  if (sub) {
    const subEl = doc.createElement("div");
    subEl.className = "kpi-sub";
    subEl.setAttribute("data-share-sub", "true");
    subEl.textContent = String(sub);
    card.appendChild(subEl);
  }

  return card;
}

/**
 * Cria uma tabela sempre encapsulada em .table-wrap para impedir overflow horizontal em 375px.
 * @param {Document} doc
 * @param {string[]} headers
 * @param {Array<Array<string | Node>>} rows
 * @param {{ className?: string, tableClassName?: string, caption?: string }} [options]
 * @returns {HTMLElement}
 */
export function createResponsiveTable(doc, headers, rows, options = {}) {
  const wrap = doc.createElement("div");
  wrap.className = options.className ? `table-wrap ${options.className}` : "table-wrap";

  const table = doc.createElement("table");
  table.className = options.tableClassName || "data-table";

  if (options.caption) {
    const cap = doc.createElement("caption");
    cap.textContent = options.caption;
    table.appendChild(cap);
  }

  const thead = doc.createElement("thead");
  const headTr = doc.createElement("tr");
  for (const h of headers) {
    const th = doc.createElement("th");
    th.setAttribute("scope", "col");
    th.textContent = h;
    headTr.appendChild(th);
  }
  thead.appendChild(headTr);
  table.appendChild(thead);

  const tbody = doc.createElement("tbody");
  for (const row of rows) {
    const tr = doc.createElement("tr");
    for (const cell of row) {
      const td = doc.createElement("td");
      if (cell !== null && typeof cell === "object" && "nodeType" in cell) {
        td.appendChild(cell);
      } else {
        td.textContent = String(cell ?? "");
      }
      tr.appendChild(td);
    }
    tbody.appendChild(tr);
  }
  table.appendChild(tbody);
  wrap.appendChild(table);
  return wrap;
}
