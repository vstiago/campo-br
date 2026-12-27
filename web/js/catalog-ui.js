/**
 * Catálogo unificado do Hub (5 categorias balanceadas · 26 ferramentas),
 * 6 atalhos de triagem orientada à dor, links discáveis tel: e mapa de hashes legados.
 */

export const HUB_CATEGORIES = Object.freeze([
  Object.freeze({
    id: "diagnostico-clima",
    title: "Diagnóstico, Terra & Clima",
    shortTitle: "Terra & Clima",
    description: "Visão integrada em 60s, janelas ZARC, pulverização Delta-T, ITR e agenda rural.",
  }),
  Object.freeze({
    id: "tributos-contratos",
    title: "Tributação & Contratos",
    shortTitle: "Tributos & Contratos",
    description: "FUNRURAL 2027, Reforma (LC 214), IRPF/LCDPR, PF vs. PJ e contratos agrários.",
  }),
  Object.freeze({
    id: "credito-mercado",
    title: "Crédito, Seguro & Mercado",
    shortTitle: "Crédito & Mercado",
    description: "Plano Safra/PROAGRO, Garantia-Safra, MCR 2-6-4, PGPM/PGPAF e PNAE 45%/PAA.",
  }),
  Object.freeze({
    id: "manejo-balanca",
    title: "Manejo, Balança & Energia",
    shortTitle: "Manejo & Balança",
    description: "Romaneio de grãos, irrigação noturna, calagem, semeadura, pulverizador e medidas.",
  }),
  Object.freeze({
    id: "pecuaria-trabalho",
    title: "Pecuária, Previdência & Trabalho",
    shortTitle: "Pecuária & Trabalho",
    description: "Lotação UA/ITR, boi gordo, leite, Segurado Especial INSS e trabalho rural.",
  }),
]);

export const HUB_TOOLS = Object.freeze([
  // 1. Diagnóstico, Terra & Clima (5)
  Object.freeze({
    slug: "raio-x",
    title: "Raio-X do Produtor em 60s",
    shortTitle: "Raio-X 60s",
    category: "diagnostico-clima",
    summary: "Diagnóstico integrado de porte, FUNRURAL, Reforma 2027, Plano Safra e alertas prioritários.",
    keywords: "diagnostico propriedade resumo completo trilha familiar medio empresarial",
    tracks: Object.freeze(["familiar", "medio_empresarial", "tecnico"]),
    featured: true,
    badge: "Comece aqui",
  }),
  Object.freeze({
    slug: "zarc",
    title: "ZARC 2026/27 & Risco Climático",
    shortTitle: "ZARC 2026/27",
    category: "diagnostico-clima",
    summary: "36 decêndios de plantio por município, cultura e solo (AD1–AD6) + histórico de seca.",
    keywords: "plantio janela chuva seca s2id adaptabrasil solo ad1 ad6 proagro",
    tracks: Object.freeze(["familiar", "medio_empresarial", "tecnico"]),
    featured: false,
    badge: "Offline por UF",
  }),
  Object.freeze({
    slug: "delta-t-clima",
    title: "Janela de Pulverização Delta-T 72h",
    shortTitle: "Delta-T 72h",
    category: "diagnostico-clima",
    summary: "Cálculo psicrométrico offline (Stull) + previsão 72h opcional no centróide do município.",
    keywords: "pulverizacao vento umidade temperatura bulbo umido clima janela aplicacao",
    tracks: Object.freeze(["medio_empresarial", "tecnico"]),
    featured: false,
    badge: "Sem receituário",
  }),
  Object.freeze({
    slug: "terra-itr",
    title: "Terra, ITR, Módulos Fiscais & CAR",
    shortTitle: "Terra & ITR",
    category: "diagnostico-clima",
    summary: "Módulos fiscais em 5.573 municípios, Reserva Legal, Pequena Gleba imune, ITR e VTN 2026.",
    keywords: "modulo fiscal reserva legal codigo florestal art 67 vtn rfb pequena gleba ditr",
    tracks: Object.freeze(["familiar", "medio_empresarial", "tecnico"]),
    featured: false,
    badge: "5.573 municípios",
  }),
  Object.freeze({
    slug: "calendario-campo",
    title: "Calendário Rural Offline (.ics)",
    shortTitle: "Calendário Rural",
    category: "diagnostico-clima",
    summary: "Agenda pronta para celular com prazos fiscais e de crédito 2026/2027 e alertas automáticos.",
    keywords: "agenda prazos ics google apple outlook vencimento funrural ditr lcdpr",
    tracks: Object.freeze(["familiar", "medio_empresarial", "tecnico"]),
    featured: false,
    badge: "Exporta .ics",
  }),

  // 2. Tributação & Contratos (5)
  Object.freeze({
    slug: "funrural",
    title: "FUNRURAL 2027 (Comercialização × Folha)",
    shortTitle: "FUNRURAL 2027",
    category: "tributos-contratos",
    summary: "Decisão irretratável até 19/02/2027 no ano híbrido, SENAR mantido e ponto de equilíbrio.",
    keywords: "previdencia rural folha receita comercializacao senar lc 239 lc 224",
    tracks: Object.freeze(["medio_empresarial", "tecnico"]),
    featured: false,
    badge: "Prazo 19/02/2027",
  }),
  Object.freeze({
    slug: "reforma-rural",
    title: "Reforma Tributária Rural (LC 214/2025)",
    shortTitle: "Reforma Rural",
    category: "tributos-contratos",
    summary: "Corte de R$ 3,6 milhões/ano, dispensa de CNPJ técnico, crédito presumido e opção voluntária.",
    keywords: "ibs cbs imposto 2027 cnpj tecnico credito presumido cooperativa b2b",
    tracks: Object.freeze(["medio_empresarial", "tecnico"]),
    featured: false,
    badge: "Corte R$ 3,6M",
  }),
  Object.freeze({
    slug: "irpf-lcdpr",
    title: "IRPF Rural (Real × 20%) & LCDPR",
    shortTitle: "IRPF & LCDPR",
    category: "tributos-contratos",
    summary: "Compara resultado real (compensação integral de prejuízo) vs. 20% e obrigatoriedade LCDPR.",
    keywords: "imposto de renda livro caixa produtor rural prejuizo 4,8 milhoes receita federal",
    tracks: Object.freeze(["medio_empresarial", "tecnico"]),
    featured: false,
    badge: "LCDPR R$ 4,8M",
  }),
  Object.freeze({
    slug: "pf-vs-pj-rural",
    title: "Comparador PF vs. PJ Rural 2027",
    shortTitle: "PF vs. PJ Rural",
    category: "tributos-contratos",
    summary: "Compara PF Rural, Lucro Presumido e Lucro Real com pró-labore, dividendos e IBS/CBS.",
    keywords: "pessoa fisica juridica holding agricola lucro presumido real dividendos",
    tracks: Object.freeze(["medio_empresarial", "tecnico"]),
    featured: false,
    badge: "3 regimes",
  }),
  Object.freeze({
    slug: "contratos-agrarios",
    title: "Contratos Agrários (Arrendamento × Parceria)",
    shortTitle: "Contratos Agrários",
    category: "tributos-contratos",
    summary: "Tetos de cota-parte (20%–75%), prazos mínimos, alerta de 6 meses (.ics) e falsa parceria.",
    keywords: "estatuto da terra arrendamento parceria cota parte retomada notificacao irpf",
    tracks: Object.freeze(["medio_empresarial", "tecnico"]),
    featured: false,
    badge: "Alerta 6 meses",
  }),

  // 3. Crédito, Seguro & Mercado (5)
  Object.freeze({
    slug: "credito-safra",
    title: "Plano Safra 2026/27 & PROAGRO",
    shortTitle: "Crédito Safra",
    category: "credito-mercado",
    summary: "Enquadramento PRONAF/PRONAMP/Empresarial, parcelas SAC/Price, carência, CAR e SISSER.",
    keywords: "financiamento custeio investimento pronaf pronamp proagro juros parcelas sisser",
    tracks: Object.freeze(["familiar", "medio_empresarial", "tecnico"]),
    featured: false,
    badge: "SAC & Price",
  }),
  Object.freeze({
    slug: "garantia-safra",
    title: "Garantia-Safra (Gatilho 40%)",
    shortTitle: "Garantia-Safra",
    category: "credito-mercado",
    summary: "Elegibilidade no Semiárido/SUDENE, renda familiar sem aposentadoria rural e gatilho de 40%.",
    keywords: "semiarido sudene seca perda safra 40% beneficio 1200 caf agricultura familiar",
    tracks: Object.freeze(["familiar", "tecnico"]),
    featured: false,
    badge: "Lei 15.236/2025",
  }),
  Object.freeze({
    slug: "renegociacao-credito",
    title: "Renegociação de Crédito Rural (MCR 2-6-4)",
    shortTitle: "Renegociação Rural",
    category: "credito-mercado",
    summary: "Valida direito ao alongamento (Súmula 298 STJ), cruza decretos S2iD e simula novo prazo.",
    keywords: "alongamento divida rural banco frustracao safra sumula 298 protocolo vencimento",
    tracks: Object.freeze(["familiar", "medio_empresarial", "tecnico"]),
    featured: false,
    badge: "MCR 2-6-4",
  }),
  Object.freeze({
    slug: "pgpm-pgpaf",
    title: "PGPAF (Bônus PRONAF) & Preço Mínimo PGPM",
    shortTitle: "PGPM & PGPAF",
    category: "credito-mercado",
    summary: "Desconto automático na parcela PRONAF (Portarias DOU) e comparador com preço mínimo CONAB.",
    keywords: "conab bonus desconto parcela pronaf preco minimo garantia dou",
    tracks: Object.freeze(["familiar", "medio_empresarial", "tecnico"]),
    featured: false,
    badge: "Portarias DOU",
  }),
  Object.freeze({
    slug: "compras-publicas",
    title: "Compras Públicas (PNAE 45%, PAA & PNCP)",
    shortTitle: "PNAE & PAA",
    category: "credito-mercado",
    summary: "Cota mínima de 45% na merenda escolar, +30% orgânicos, tetos por CAF e 35 editais PNCP.",
    keywords: "merenda escolar alimentacao escolar pnae 45 paa pncp editais cooperativa caf",
    tracks: Object.freeze(["familiar", "tecnico"]),
    featured: false,
    badge: "Cota 45% + PNCP",
  }),

  // 4. Manejo, Balança & Energia (6)
  Object.freeze({
    slug: "romaneio-graos",
    title: "Romaneio & Desconto de Grãos",
    shortTitle: "Romaneio de Grãos",
    category: "manejo-balanca",
    summary: "Conferência na balança: umidade, impurezas, avariados, cascata vs. linear e quebra técnica.",
    keywords: "balanca soja milho arroz feijao trigo umidade impureza saca 60 kg armazem",
    tracks: Object.freeze(["medio_empresarial", "tecnico"]),
    featured: false,
    badge: "Uso na balança",
  }),
  Object.freeze({
    slug: "energia-irrigacao",
    title: "Energia Elétrica Rural & Irrigação",
    shortTitle: "Energia & Irrigação",
    category: "manejo-balanca",
    summary: "Desconto de 60% a 90% na tarifa noturna (8h30/dia), potência cv/kW e retorno de automação.",
    keywords: "luz rural aneel ren 1000 irrigacao noturna pivo bomba eletrica tarifa desconto",
    tracks: Object.freeze(["familiar", "medio_empresarial", "tecnico"]),
    featured: false,
    badge: "60%–90% noturno",
  }),
  Object.freeze({
    slug: "calagem",
    title: "Calagem de Solo (IAC & 5ª Aproximação)",
    shortTitle: "Calagem",
    category: "manejo-balanca",
    summary: "Necessidade de calcário (t/ha e total) por saturação por bases (V%) ou alumínio/Ca+Mg.",
    keywords: "calcario solo prnt ctc v1 v2 aluminio acidez analise solo adubacao",
    tracks: Object.freeze(["familiar", "medio_empresarial", "tecnico"]),
    featured: false,
    badge: "Offline no campo",
  }),
  Object.freeze({
    slug: "semeadura",
    title: "Taxa de Semeadura & População",
    shortTitle: "Semeadura",
    category: "manejo-balanca",
    summary: "Calcula valor cultural (VC%), sementes por metro linear e kg/ha pela massa de mil sementes.",
    keywords: "plantadeira semente metro linear pms germinacao pureza valor cultural populacao",
    tracks: Object.freeze(["familiar", "medio_empresarial", "tecnico"]),
    featured: false,
    badge: "Sementes/m e kg/ha",
  }),
  Object.freeze({
    slug: "calibracao-pulverizador",
    title: "Calibração Hidráulica de Pulverizador",
    shortTitle: "Pulverizador (L/ha)",
    category: "manejo-balanca",
    summary: "Volume de calda (L/ha), vazão de ponta e autonomia de tanque — estritamente físico/hidráulico.",
    keywords: "calda litros por hectare vazao bico velocidade barra autonomia tanque",
    tracks: Object.freeze(["familiar", "medio_empresarial", "tecnico"]),
    featured: false,
    badge: "Lei 14.785/2023",
  }),
  Object.freeze({
    slug: "medidas-agrarias",
    title: "Conversor de Medidas Agrárias Regionais",
    shortTitle: "Medidas Agrárias",
    category: "manejo-balanca",
    summary: "Converte hectares, alqueires (Paulista, Mineiro, Baiano, Norte), tarefas, braças e arrobas.",
    keywords: "hectare alqueire paulista mineiro baiano tarefa braca quarta saco arroba",
    tracks: Object.freeze(["familiar", "medio_empresarial", "tecnico"]),
    featured: false,
    badge: "Exato offline",
  }),

  // 5. Pecuária, Previdência & Trabalho (5)
  Object.freeze({
    slug: "pecuaria",
    title: "Lotação de Pastagem (UA/ha) & ITR",
    shortTitle: "Lotação & ITR",
    category: "pecuaria-trabalho",
    summary: "Unidade Animal (Embrapa 450 kg) vs. cabeças ajustadas do ITR, dispensa regional e Grau de Utilização.",
    keywords: "pastagem lotacao ua unidade animal rebanho cabecas itr grau utilizacao embrapa",
    tracks: Object.freeze(["medio_empresarial", "tecnico"]),
    featured: false,
    badge: "UA × ITR",
  }),
  Object.freeze({
    slug: "boi-gordo",
    title: "Boi Gordo — Arrobas & Margem do Lote",
    shortTitle: "Boi Gordo",
    category: "pecuaria-trabalho",
    summary: "Rendimento de carcaça, quebra de transporte, arrobas líquidas por cabeça e margem do lote.",
    keywords: "arroba carcaca frigorifico gado corte peso vivo quebra margem lucro",
    tracks: Object.freeze(["medio_empresarial", "tecnico"]),
    featured: false,
    badge: "Corte & arrobas",
  }),
  Object.freeze({
    slug: "pecuaria-leite",
    title: "Pecuária Leiteira — Margem & Equilíbrio",
    shortTitle: "Pecuária Leiteira",
    category: "pecuaria-trabalho",
    summary: "Receita bruta mensal (30 dias), margem por litro e produção mínima de equilíbrio no mês.",
    keywords: "leite laticinio litro custo fixo margem mensal vacas producao equilibrio",
    tracks: Object.freeze(["familiar", "medio_empresarial", "tecnico"]),
    featured: false,
    badge: "Base 30 dias",
  }),
  Object.freeze({
    slug: "segurado-especial",
    title: "Segurado Especial & Aposentadoria Rural",
    shortTitle: "Segurado Especial",
    category: "pecuaria-trabalho",
    summary: "Checagem exata de 4 MF, teto de 120 dias/ano, regras INSS (60H/55M + 15 anos) e provas.",
    keywords: "inss aposentadoria rural 4 modulos fiscais 120 dias caf dap segurado especial",
    tracks: Object.freeze(["familiar", "tecnico"]),
    featured: false,
    badge: "INSS 135",
  }),
  Object.freeze({
    slug: "trabalho-rural",
    title: "Trabalho Rural (Noturno, Moradia & Safra)",
    shortTitle: "Trabalho Rural",
    category: "pecuaria-trabalho",
    summary: "Adicional noturno de 25% (hora de 60 min), tetos de moradia (20%) e alimentação (25%) e safra.",
    keywords: "adicional noturno 25% contrato safra moradia alimentacao fgts 13 ferias lei 5889",
    tracks: Object.freeze(["medio_empresarial", "tecnico"]),
    featured: false,
    badge: "Lei 5.889/1973",
  }),
]);

export const HUB_TRIAGE_SHORTCUTS = Object.freeze([
  Object.freeze({
    id: "diagnostico-60s",
    title: "Quero um diagnóstico geral da propriedade em 60s",
    subtitle: "Enquadramento, FUNRURAL, Reforma 2027, Plano Safra e alertas",
    targetSlug: "raio-x",
    filterCategory: "",
    filterTrack: "",
    slugs: Object.freeze(["raio-x", "terra-itr", "calendario-campo"]),
  }),
  Object.freeze({
    id: "plantio-clima",
    title: "Quando posso plantar ou pulverizar com segurança?",
    subtitle: "Janelas ZARC (PROAGRO), histórico de seca e Delta-T 72h",
    targetSlug: "zarc",
    filterCategory: "diagnostico-clima",
    filterTrack: "",
    slugs: Object.freeze(["zarc", "delta-t-clima", "calendario-campo"]),
  }),
  Object.freeze({
    id: "impostos-2027",
    title: "FUNRURAL, IRPF ou Reforma 2027: qual paga menos?",
    subtitle: "Compare regimes antes da decisão irretratável de fevereiro",
    targetSlug: "funrural",
    filterCategory: "tributos-contratos",
    filterTrack: "",
    slugs: Object.freeze(["funrural", "reforma-rural", "irpf-lcdpr", "pf-vs-pj-rural", "contratos-agrarios"]),
  }),
  Object.freeze({
    id: "quebra-divida",
    title: "Tive quebra de safra ou dificuldade para pagar o banco",
    subtitle: "Alongamento MCR 2-6-4, Garantia-Safra 40% e bônus PGPAF",
    targetSlug: "renegociacao-credito",
    filterCategory: "credito-mercado",
    filterTrack: "",
    slugs: Object.freeze(["renegociacao-credito", "garantia-safra", "credito-safra", "pgpm-pgpaf"]),
  }),
  Object.freeze({
    id: "balanca-campo",
    title: "Estou na balança ou regulando máquinas no campo",
    subtitle: "Romaneio de grãos, calagem, semeadura, pulverizador e energia",
    targetSlug: "romaneio-graos",
    filterCategory: "manejo-balanca",
    filterTrack: "",
    slugs: Object.freeze([
      "romaneio-graos",
      "calagem",
      "semeadura",
      "calibracao-pulverizador",
      "medidas-agrarias",
      "energia-irrigacao",
    ]),
  }),
  Object.freeze({
    id: "agricultura-familiar",
    title: "Sou agricultor familiar (PRONAF, PNAE 45%, INSS)",
    subtitle: "Destaca programas da agricultura familiar e aposentadoria rural",
    targetSlug: "segurado-especial",
    filterCategory: "",
    filterTrack: "familiar",
    slugs: Object.freeze([
      "segurado-especial",
      "credito-safra",
      "garantia-safra",
      "pgpm-pgpaf",
      "compras-publicas",
      "terra-itr",
    ]),
  }),
]);

export const EMERGENCY_LINKS = Object.freeze([
  Object.freeze({ label: "Defesa Civil 199", href: "tel:199", title: "Emergências climáticas e desastres" }),
  Object.freeze({ label: "Bombeiros 193", href: "tel:193", title: "Incêndios rurais e resgate" }),
  Object.freeze({ label: "SAMU 192", href: "tel:192", title: "Urgência médica" }),
  Object.freeze({ label: "INSS 135", href: "tel:135", title: "Atendimento Previdência / Segurado Especial" }),
  Object.freeze({ label: "ANEEL 167", href: "tel:167", title: "Reclamações sobre tarifa rural e energia" }),
  Object.freeze({
    label: "Ouvidoria MAPA (Fala.BR)",
    href: "https://falabr.cgu.gov.br/",
    title: "Plataforma oficial de ouvidoria federal",
  }),
]);

export const LEGACY_HASH_MAP = Object.freeze({
  "campo-util": Object.freeze({ slug: "campo-util", hubCategory: "manejo-balanca" }),
  pgpm: Object.freeze({ slug: "pgpm-pgpaf", mode: "pgpm" }),
  pgpaf: Object.freeze({ slug: "pgpm-pgpaf", mode: "pgpaf" }),
  pncp: Object.freeze({ slug: "compras-publicas", mode: "pncp" }),
  pnae: Object.freeze({ slug: "compras-publicas", mode: "pnae" }),
  proagro: Object.freeze({ slug: "credito-safra", mode: "proagro" }),
  "garantia-safra": Object.freeze({ slug: "garantia-safra", mode: "garantia-safra" }),
  "boi-gordo": Object.freeze({ slug: "boi-gordo", mode: "boi-gordo" }),
  "pecuaria-leite": Object.freeze({ slug: "pecuaria-leite", mode: "leite" }),
  calagem: Object.freeze({ slug: "calagem", mode: "calagem" }),
  semeadura: Object.freeze({ slug: "semeadura", mode: "semeadura" }),
  "calibracao-pulverizador": Object.freeze({ slug: "calibracao-pulverizador", mode: "calibracao" }),
  "medidas-agrarias": Object.freeze({ slug: "medidas-agrarias", mode: "medidas" }),
});

/**
 * Normaliza texto para busca acento-insensível.
 * @param {unknown} raw
 * @returns {string}
 */
export function normalizeText(raw) {
  return String(raw || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .trim();
}

/**
 * Resolve um hash legado ou de ferramenta (ex.: "#pgpm", "#campo-util", "#zarc").
 * @param {string} rawHash
 * @param {readonly { slug: string }[]} [tools]
 * @returns {{ slug: string, mode?: string, hubCategory?: string } | null}
 */
export function resolveLegacyHash(rawHash, tools = HUB_TOOLS) {
  const cleaned = String(rawHash || "")
    .replace(/^#/, "")
    .split("&")[0]
    .trim()
    .toLowerCase();
  if (!cleaned || cleaned.startsWith("s=")) return null;
  if (cleaned === "hub" || cleaned === "inicio") return { slug: "hub" };
  if (Object.prototype.hasOwnProperty.call(LEGACY_HASH_MAP, cleaned)) {
    return { ...LEGACY_HASH_MAP[cleaned] };
  }
  if (tools.some((t) => t.slug === cleaned)) {
    return { slug: cleaned };
  }
  return null;
}

/**
 * Filtra ferramentas do Hub por consulta textual, categoria e triagem.
 * Nota: `track` destaca/ordena sem ocultar ferramentas (princípio não-excludente).
 * @param {readonly typeof HUB_TOOLS[number][]} tools
 * @param {{ query?: string, category?: string, triageId?: string, track?: string }} [filters]
 * @returns {Array<typeof HUB_TOOLS[number] & { recommendedForTrack: boolean }>}
 */
export function filterHubTools(
  tools = HUB_TOOLS,
  { query = "", category = "", triageId = "", track = "auto" } = {},
) {
  const q = normalizeText(query);
  const triage = triageId ? HUB_TRIAGE_SHORTCUTS.find((t) => t.id === triageId) || null : null;
  const activeTrack = track && track !== "auto" ? track : "";

  return tools
    .filter((tool) => {
      if (category && tool.category !== category) return false;
      if (triage && !triage.slugs.includes(tool.slug)) return false;
      if (!q) return true;
      const haystack = normalizeText(`${tool.title} ${tool.shortTitle} ${tool.summary} ${tool.keywords} ${tool.slug}`);
      return q.split(/\s+/).every((tok) => haystack.includes(tok));
    })
    .map((tool) => ({
      ...tool,
      recommendedForTrack: Boolean(activeTrack && tool.tracks.includes(activeTrack)),
    }));
}

/**
 * Constrói lista de itens para eco-shell.js createCommandPalette().
 * @param {readonly typeof HUB_TOOLS[number][]} [tools]
 * @param {readonly typeof HUB_CATEGORIES[number][]} [categories]
 */
export function buildCommandPaletteItems(tools = HUB_TOOLS, categories = HUB_CATEGORIES) {
  const catById = new Map(categories.map((c) => [c.id, c.shortTitle]));
  return tools.map((tool) => ({
    id: tool.slug,
    title: tool.title,
    subtitle: tool.summary,
    category: catById.get(tool.category) || tool.category,
    keywords: `${tool.shortTitle} ${tool.keywords} ${tool.slug}`,
  }));
}

/**
 * @typedef {{
 *   portal: "mei-br" | "direitos-br" | "estudante-br" | "atlas-risco-br",
 *   title: string,
 *   subtitle: string,
 *   url: string,
 *   supportsMuniHash?: boolean,
 * }} EcosystemCompanionLink
 */

/** @type {Readonly<Record<string, readonly EcosystemCompanionLink[]>>} */
export const ECOSYSTEM_COMPANION_BY_TOOL = Object.freeze({
  "pf-vs-pj-rural": Object.freeze([
    Object.freeze({
      portal: "mei-br",
      title: "Exportação de Produtos — Exporta Fácil / DU-E (mei-br)",
      subtitle: "Simule IOF 0%, imunidades constitucionais, Drawback e 5 regimes ao exportar produção agro",
      url: "https://vstiago.github.io/mei-br/exportacao-produtos/",
    }),
    Object.freeze({
      portal: "mei-br",
      title: "Simples Nacional vs. Lucro Presumido (mei-br)",
      subtitle: "Compare o Simples Nacional com Lucro Presumido para agroindústria ou prestação de serviços",
      url: "https://vstiago.github.io/mei-br/simples-vs-presumido/",
    }),
  ]),
  "reforma-rural": Object.freeze([
    Object.freeze({
      portal: "mei-br",
      title: "Exportação de Produtos — IBS/CBS Alíquota Zero (mei-br)",
      subtitle: "Simule exportação de bens agroalimentares, créditos de insumos e transição 2027–2033",
      url: "https://vstiago.github.io/mei-br/exportacao-produtos/",
    }),
    Object.freeze({
      portal: "mei-br",
      title: "Reforma Tributária na ME / Simples (mei-br)",
      subtitle: "Compare o regime híbrido IBS/CBS da Microempresa com o produtor rural não contribuinte",
      url: "https://vstiago.github.io/mei-br/reforma-tributaria-me/",
    }),
    Object.freeze({
      portal: "direitos-br",
      title: "Cashback da Reforma Tributária (direitos-br)",
      subtitle: "Devolução de CBS/IBS na conta de luz, gás e cesta básica para famílias no CadÚnico",
      url: "https://vstiago.github.io/direitos-br/cashback-reforma/",
    }),
  ]),
  funrural: Object.freeze([
    Object.freeze({
      portal: "mei-br",
      title: "Exportação de Produtos — Imunidade na Saída (mei-br)",
      subtitle: "Simule DU-E, Exporta Fácil e carga tributária efetiva em exportações agroalimentares",
      url: "https://vstiago.github.io/mei-br/exportacao-produtos/",
    }),
  ]),
  "compras-publicas": Object.freeze([
    Object.freeze({
      portal: "direitos-br",
      title: "PAA — Guia Social da Agricultura Familiar (direitos-br)",
      subtitle: "Requisitos de acesso, CadÚnico e modalidades do Programa de Aquisição de Alimentos",
      url: "https://vstiago.github.io/direitos-br/paa/",
    }),
    Object.freeze({
      portal: "mei-br",
      title: "Vender para o Governo — Licitações PNCP (mei-br)",
      subtitle: "Editais exclusivos ME/EPP e Contrata+Brasil para agroindústrias e fornecedores com CNPJ",
      url: "https://vstiago.github.io/mei-br/vender-governo/",
    }),
    Object.freeze({
      portal: "estudante-br",
      title: "Merenda Escolar (PNAE), Creche & PNATE (estudante-br)",
      subtitle: "Acompanhe a cota de 45% de alimentos da agricultura familiar sob a ótica da escola e família",
      url: "https://vstiago.github.io/estudante-br/creche-transporte/",
    }),
  ]),
  "renegociacao-credito": Object.freeze([
    Object.freeze({
      portal: "atlas-risco-br",
      title: "Histórico de Decretos S2iD/DOU & Alertas (atlas-risco-br)",
      subtitle: "Consulte reconhecimentos federais de estiagem/enchente no município para instruir o MCR 2-6-4",
      url: "https://vstiago.github.io/atlas-risco-br/",
      supportsMuniHash: true,
    }),
    Object.freeze({
      portal: "direitos-br",
      title: "Renegociação de Dívidas — Superendividamento (direitos-br)",
      subtitle: "Regras da Lei nº 14.181/2021 para dívidas civis e de consumo fora do crédito rural",
      url: "https://vstiago.github.io/direitos-br/superendividamento/",
    }),
  ]),
  "garantia-safra": Object.freeze([
    Object.freeze({
      portal: "atlas-risco-br",
      title: "Alertas Climáticos & Histórico S2iD/DOU (atlas-risco-br)",
      subtitle: "Confira estiagens, secas e decretos federais registrados no seu município",
      url: "https://vstiago.github.io/atlas-risco-br/",
      supportsMuniHash: true,
    }),
  ]),
  "delta-t-clima": Object.freeze([
    Object.freeze({
      portal: "atlas-risco-br",
      title: "Mapa de Chuvas, Calor & Alertas INMET/CEMADEN (atlas-risco-br)",
      subtitle: "Acompanhe avisos severos de chuva e ondas de calor em tempo real no município",
      url: "https://vstiago.github.io/atlas-risco-br/",
      supportsMuniHash: true,
    }),
  ]),
  zarc: Object.freeze([
    Object.freeze({
      portal: "atlas-risco-br",
      title: "Mapa de Risco Climático & Desastres (atlas-risco-br)",
      subtitle: "Consulte áreas de risco, pluviômetros CEMADEN e histórico S2iD/DOU do município",
      url: "https://vstiago.github.io/atlas-risco-br/",
      supportsMuniHash: true,
    }),
  ]),
  "segurado-especial": Object.freeze([
    Object.freeze({
      portal: "direitos-br",
      title: "Simulador Geral de Aposentadoria INSS (direitos-br)",
      subtitle: "Regras de transição, aposentadoria híbrida e demais benefícios previdenciários urbanos",
      url: "https://vstiago.github.io/direitos-br/inss/",
    }),
    Object.freeze({
      portal: "mei-br",
      title: "Conflitos MEI × Benefícios & INSS (mei-br)",
      subtitle: "Verifique o impacto de abrir CNPJ MEI na condição de Segurado Especial rural",
      url: "https://vstiago.github.io/mei-br/conflitos-mei/",
    }),
  ]),
  "irpf-lcdpr": Object.freeze([
    Object.freeze({
      portal: "direitos-br",
      title: "IRPF Anual — Simplificado × Completo (direitos-br)",
      subtitle: "Calcule o IRPF geral da pessoa física somando rendimentos tributáveis e redutor Lei 15.270",
      url: "https://vstiago.github.io/direitos-br/irpf-anual/",
    }),
    Object.freeze({
      portal: "mei-br",
      title: "Imposto de Renda do MEI — Parcela Isenta (mei-br)",
      subtitle: "Separe rendimentos do MEI e da atividade rural na mesma declaração anual do IRPF",
      url: "https://vstiago.github.io/mei-br/mei-irpf/",
    }),
  ]),
  "trabalho-rural": Object.freeze([
    Object.freeze({
      portal: "direitos-br",
      title: "Adicionais CLT Urbanos — Hora Extra e Noturno (direitos-br)",
      subtitle: "Compare o adicional noturno urbano (20%, 22h–5h) com o rural (25%, Lei 5.889/73)",
      url: "https://vstiago.github.io/direitos-br/adicionais-clt/",
    }),
    Object.freeze({
      portal: "mei-br",
      title: "Contratar 1 ou 2 Funcionários no MEI (mei-br)",
      subtitle: "Custo total de folha, FGTS e INSS patronal para contratação sob regime MEI",
      url: "https://vstiago.github.io/mei-br/funcionario-mei/",
    }),
  ]),
  "energia-irrigacao": Object.freeze([
    Object.freeze({
      portal: "direitos-br",
      title: "Conta de Luz & Tarifa Social ANEEL (direitos-br)",
      subtitle: "Direitos do consumidor residencial, ressarcimento de danos elétricos e Tarifa Social",
      url: "https://vstiago.github.io/direitos-br/aneel/",
    }),
  ]),
  "contratos-agrarios": Object.freeze([
    Object.freeze({
      portal: "direitos-br",
      title: "Inquilinato e Aluguel Urbano (direitos-br)",
      subtitle: "Regras da Lei do Inquilinato (Lei 8.245/91) para imóveis residenciais e comerciais urbanos",
      url: "https://vstiago.github.io/direitos-br/inquilinato/",
    }),
  ]),
  "credito-safra": Object.freeze([
    Object.freeze({
      portal: "direitos-br",
      title: "PRONAF Rural — Guia Rápido (direitos-br)",
      subtitle: "Visão resumida de acesso familiar, CadÚnico e linhas sociais rurais",
      url: "https://vstiago.github.io/direitos-br/pronaf/",
    }),
    Object.freeze({
      portal: "mei-br",
      title: "Crédito MEI e ME — ProCred 360 & Pronampe (mei-br)",
      subtitle: "Simule financiamento urbano para CNPJ MEI/ME e compare taxas com o Plano Safra",
      url: "https://vstiago.github.io/mei-br/credito-mei/",
    }),
  ]),
});

/**
 * Retorna links contextuais dos portais irmãos para uma ferramenta do campo-br.
 * Quando `muniCode` (7 dígitos IBGE, Zero-PII) é informado, anexa `#muni=` ao Atlas Risco.
 * @param {string} slug
 * @param {{ muniCode?: string | number | null }} [opts]
 * @returns {Array<{ portal: string, title: string, subtitle: string, url: string }>}
 */
export function getCompanionEcosystemLinks(slug, { muniCode = null } = {}) {
  const raw = ECOSYSTEM_COMPANION_BY_TOOL[slug] || [];
  const cleanMuni = String(muniCode ?? "").replace(/\D/g, "");
  const hasValidMuni = /^\d{7}$/.test(cleanMuni);
  return raw.map((item) => ({
    portal: item.portal,
    title: item.title,
    subtitle: item.subtitle,
    url: item.supportsMuniHash && hasValidMuni ? `${item.url}#muni=${cleanMuni}` : item.url,
  }));
}
