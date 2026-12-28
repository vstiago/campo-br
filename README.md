# `campo-br`

<!-- mcp-name: io.github.vstiago/campo-br -->

> **Ferramentas determinísticas, gratuitas, 100% offline-first (PWA), Zero-PII e servidor MCP (`readOnlyHint=True`) para o produtor rural brasileiro — da agricultura familiar ao médio produtor, além de técnicos de extensão rural (ATER) e contadores do campo.**

> **AVISO INFORMATIVO E DE ESCOPO:**
> Ferramenta aberta de caráter **informativo e educacional**, baseada em legislação federal vigente e dados públicos oficiais compilados. Os resultados **não substituem** orientação de engenheiro agrônomo (nem Receita Agronômica ou laudo PROAGRO), contador rural, assistência técnica/extensão rural (EMATER/ATER) ou análise de instituição financeira. Em emergências climáticas ou desastres, acione a **Defesa Civil (199)**, **Bombeiros (193)** ou **SAMU (192)**.

- **Status atual:** `v0.7.0` — **GitHub Pages no ar** em [vstiago.github.io/campo-br](https://vstiago.github.io/campo-br/), com **26 ferramentas/rotas SEO** (+ página de compatibilidade `/campo-util/`), **Hub Ecossistema de 5 categorias**, **Shell Reativo `.split-grid`** (cálculo ao vivo sem clique em enviar + barra `report-core.js`), **27 imagens OG**, **26 tools MCP read-only** (`stdio`, **7 prompts**, **5 resources**), **22 tools WebMCP**, **35 editais PNCP reais em 11 UFs**, **VTN 2026 (RFB)** com **3.077 municípios em 22 UFs**, **SISSER/PSR (MAPA, 2021–2026)** com **4.063 municípios / 15.407 séries** agregadas e **Cultivares SISZARC** com manifesto honesto `aguardando_coleta`.
- **Árvore de Trabalho (WBS):** [docs/WBS.md](docs/WBS.md)
- **Issues & Milestones:** [github.com/vstiago/campo-br/issues](https://github.com/vstiago/campo-br/issues)
- **Licença:** MIT

---

## Tese do Projeto

**Compilar legislação rural complexa e dados públicos oficiais brasileiros uma única vez → executar de forma determinística, gratuita, 100% offline-first no navegador (PWA), Zero-PII e via servidor MCP (`uvx campo-br serve`) + CLI.**

No campo brasileiro, **offline-first** é necessidade operacional (conectividade móvel instável ou ausente). O `campo-br` combina um índice nacional ultraleve dos **5.573 municípios IBGE** com **27 shards estaduais do ZARC** verificados por SHA-256 (`< 350 KB/UF`) e shards **PNCP** institucionais anônimos, permitindo consultar janelas de plantio, crédito rural, risco climático, tributação, previdência, trabalho rural e compras públicas diretamente no celular sem sinal de internet.

---

## Escopo Atual (`v0.7.0`) — 26 Ferramentas & Rotas SEO (+ Compatibilidade `/campo-util/`)

| # | Rota / Slug | Módulo | Dor Real & Principais Normas/Fontes |
|---|---|---|---|
| 1 | `/raio-x/` | **Raio-X v2 do Produtor 60s** | Diagnóstico unificado em 1 tela (Módulos Fiscais, FUNRURAL, LC 214, Plano Safra, ZARC) + **seção expansível opcional v2** (contratos agrários, PF vs. PJ 2027, MCR 2-6-4, lotação ITR, bônus PGPAF e irrigação 8h30/dia). |
| 2 | `/zarc/` | **ZARC 2026/27 + Risco & Seca** | Calendário de 36 decêndios por Município × Cultura × Solo (**AD1–AD6**) × Ciclo (`20/30/40%`) + decretos **S2iD/DOU** de estiagem e projeções **AdaptaBrasil 2030/2050** (reuso `atlas-risco-br`). |
| 3 | `/delta-t-clima/` | **Janela Delta-T 72h (Clima Operacional)** | Cálculo psicrométrico **Delta-T** (`T_seco - T_úmido`, Stull 2011) com entrada manual offline ou previsão 72h via `api.open-meteo.com` no **centróide IBGE** (`redirect: "error"`), sem recomendar defensivo/dose (`Lei 14.785/2023`). |
| 4 | `/terra-itr/` | **Terra, ITR, Módulos Fiscais & CAR** | Módulo Fiscal (5.573 municípios INCRA), % de **Reserva Legal** por bioma (`80%/35%/20%` + art. 67 `Lei 12.651/2012`), imunidade de **Pequena Gleba** (`30/50/100 ha`), calculadora exata de **ITR** (`Lei 9.393/1996`) e integração opcional **VTN (RFB)**. |
| 5 | `/calendario-campo/` | **Calendário Rural Offline (`.ics`)** | Gerador offline de agenda `.ics` com alarmes para 2026/2027 (FUNRURAL, CBS/CNPJ técnico prov., IRPF/LCDPR, Plano Safra, DITR e eSocial), exportado diretamente no aparelho sem cadastro. |
| 6 | `/funrural/` | **FUNRURAL 2027 (Folha × Receita)** | Decisão irretratável de janeiro (até `19/02/2027`) no ano híbrido: jan–fev (`1,63%` PF / `2,23%` PJ) → mar–dez (`1,76%` PF / `2,41%` PJ prov., `LC 239/2026`), sazonalidade de venda e SENAR `0,20%` mantido na folha PF. |
| 7 | `/reforma-rural/` | **Reforma Tributária 2027 no Campo** | Corte de **R$ 3,6M/ano** (`LC 214/2025`, arts. 164–168), status do **CNPJ técnico** / CBS `10,4%` + IBS `0,1%` (`01/03/2027`, acordo STF `21/12/2026`), **crédito presumido** (`CP = VO × C / (1 + C)`) e opção voluntária B2B/cooperativa. |
| 8 | `/irpf-lcdpr/` | **IRPF Rural (Real × 20%) & LCDPR** | Comparador exato Resultado Real (sem trava de 30% na compensação de prejuízo rural, `Lei 8.023/1990`) vs. arbitramento de 20% (`Lei 9.250/1995`), redução anual `Lei 15.270/2025` e obrigatoriedade **LCDPR** (`R$ 4,8M`, `IN RFB 1.848/2018`). |
| 9 | `/pf-vs-pj-rural/` | **PF vs. PJ Rural 2027** | Comparativo integrado entre PF Rural (IRPF + FUNRURAL + CBS/IBS), PJ Lucro Presumido (`LC 224/2025` acima de `R$ 5M`) e PJ Lucro Real Simplificado, com pró-labore/INSS, dividendos (`Lei 15.270/2025`) e ponto de equilíbrio anual. |
| 10 | `/contratos-agrarios/` | **Contratos Agrários** | Tetos legais de cota-parte na parceria (`20%–75%`, `Lei 4.504/1964`), prazos mínimos (`3/5/7` anos, `Dec. 59.566/1966`), alerta `.ics` de retomada (6 meses), detector de falsa parceria e comparativo IRPF (aluguel vs. atividade rural). |
| 11 | `/credito-safra/` | **Plano Safra 26/27 & PROAGRO** | Enquadramento e simulação SAC/Price (**PRONAF**, **PRONAMP** `9%`, **Empresarial** `8%–12,5%`, desconto sustentável CAR até `-1,0 p.p.`), histórico **SISSER/PSR** e checklist **PROAGRO** (`Res. CMN 5.315/2026`). |
| 12 | `/garantia-safra/` | **Garantia-Safra (Gatilho 40%)** | Elegibilidade no Semiárido/SUDENE e Amazonas (`AM`), área plantada (`0,6–5,0 ha`), teto de `1,5 SM` excluindo aposentadoria rural e gatilho de perda reduzido para **40%** (`Lei 15.236/2025`, R$ 24 → R$ 1.200). |
| 13 | `/renegociacao-credito/` | **Renegociação Rural (MCR 2-6-4)** | Validador das 3 hipóteses legais do `MCR 2-6-4` / `Súmula 298 STJ` cruzando offline com histórico **S2iD/DOU**, protocolo pré-vencimento, novo cronograma SAC/Price e comparativo com encargos de inadimplência. |
| 14 | `/pgpm-pgpaf/` | **PGPM & PGPAF (DOU)** | Simulador exato de bônus **PGPAF** no PRONAF (Portaria SAF/MDA nº 380/2026, custeio e investimento em cesta de até 4 produtos) e comparador de preço recebido vs. preço mínimo oficial **PGPM** (Portarias MAPA 934/895). |
| 15 | `/compras-publicas/` | **Compras Públicas (PNAE 45% & PAA)** | Nova cota mínima **PNAE de 45%** (`Lei 15.226/2025`), tetos por CAF e entidade executora, acréscimo de orgânicos/agroecológicos, referência **PAA CDS** (`Lei 14.628/2023`) e radar offline **PNCP** (35 editais reais em 11 UFs). |
| 16 | `/romaneio-graos/` | **Romaneio & Desconto de Grãos** | Conferência rápida na balança pela fórmula física `(Ui - Uf)/(100 - Uf)`, cascata vs. soma linear, padrões MAPA para 5 culturas (`soja`, `milho`, `arroz`, `feijão`, `trigo`, `Lei 9.972/2000`), quebra técnica e divergência em `R$`. |
| 17 | `/energia-irrigacao/` | **Energia Elétrica Rural & Irrigação** | Descontos TUSD+TE em `8h30/dia` (`90%/73%`, `80%/67%`, `70%/60%`, `REN ANEEL 1.000/2021`), ajuste de potência (`cv`/`kW`), payback de automação, checklist regulatório e canal clicável ANEEL `167`. |
| 18 | `/calagem/` | **Calagem de Solo (IAC & 5ª Aprox.)** | Necessidade de calcário (`t/ha` e total) por saturação por bases (`V1 → V2`, Boletim 100 IAC) ou `Al³⁺/Ca+Mg` (5ª Aproximação). |
| 19 | `/semeadura/` | **Taxa de Semeadura & População** | Valor cultural (`VC%`), sementes brutas/viáveis por metro linear, população esperada e gasto total em `kg/ha` pelo PMS. |
| 20 | `/calibracao-pulverizador/` | **Calibração Hidráulica de Pulverizador** | Volume de calda (`L/ha`), autonomia do tanque e viagens — estritamente físico/hidráulico com guarda anti-receituário (`Lei 14.785/2023`). |
| 21 | `/medidas-agrarias/` | **Medidas Agrárias Regionais** | Conversão exata entre hectares, alqueires (SP/MG/BA/Norte), tarefas (BA/SE/CE), quadra RS, arrobas (`15 kg`) e sacas (`60 kg`). |
| 22 | `/pecuaria/` | **Lotação de Pastagem (UA/ha) & ITR** | Lotação zootécnica em `UA/ha` (Embrapa, `450 kg` PV) vs. cabeças ajustadas do ITR (`IN SRF 256/2002`), dispensa regional (`1.000/500/200 ha`) e impacto no GU/alíquota. |
| 23 | `/boi-gordo/` | **Boi Gordo — Arrobas & Margem** | Quebra de transporte, rendimento de carcaça, arrobas líquidas (`1 @ = 15 kg`), receita bruta, margem do lote e `@/ha`. |
| 24 | `/pecuaria-leite/` | **Pecuária Leiteira — Margem & Equilíbrio** | Produção mensal padronizada em 30 dias, receita, margem por litro, resultado líquido mensal e ponto de equilíbrio em `L/dia`. |
| 25 | `/segurado-especial/` | **Segurado Especial & Aposentadoria Rural** | Checagem exata de **4 MF**, teto de **120 pessoas-dia/ano** e **120 dias/ano** urbanos, aposentadoria **60H/55M + 15 anos** (`Lei 8.213/1991`), canal clicável INSS `135` e link para `direitos-br/inss/`. |
| 26 | `/trabalho-rural/` | **Trabalho Rural (Noturno & Safra)** | Adicional noturno de **25%** (hora cheia de 60 min; lavoura `21h–05h` / pecuária `20h–04h`), tetos de moradia (`20%`) e alimentação (`25%`) e estimativa condicional de **contrato de safra** (`Lei 5.889/1973`). |

> **Compatibilidade:** `/campo-util/` permanece publicada como página estática de compatibilidade (`noindex, follow`) com acesso direto às 4 ferramentas agronômicas dedicadas.

### Interfaces Disponíveis
- **PWA Offline-First:** **26 calculadoras/rotas SEO estáticas** (+ `/campo-util/` compat), **27 imagens OG**, Hub categorizado com triagem, barra `report-core.js` (Imprimir/PDF, Copiar resumo, Copiar link `#s=`, QR Code offline) e **22 tools WebMCP**.
- **Servidor MCP v2 (`uvx campo-br serve`):** **26 tools read-only** (`openWorldHint=false`), **7 prompts** e **5 resources** (`campo://parametros/vigentes`, `campo://zarc/manifesto`, `campo://sisser/manifesto`, `campo://vtn/manifesto`, `campo://glossario`).
- **CLI (`campo-br`):** comandos com saída `--json` para todos os módulos e inspeção de dados (`status_dados_campo`, incluindo `pncp`, `vtn`, `sisser` e `cultivares`).

### Trilhas Adaptativas de Navegação
- **Trilha Agricultura Familiar** (`≤ 4 MF` e `RBA ≤ R$ 500 mil`): PRONAF, PGPAF, Garantia-Safra, ZARC + PROAGRO Mais, Pequena Gleba ITR, Segurado Especial, PNAE 45%/PAA, Renegociação MCR 2-6-4, Energia Rural, Calagem, Semeadura, Pulverizador e Medidas Agrárias.
- **Trilha Médio / Empresarial** (`> 4 MF` ou `RBA > R$ 500 mil`): FUNRURAL 2027, Reforma Tributária (LC 214), PF vs. PJ Rural, IRPF/LCDPR, Contratos Agrários, Trabalho Rural, PRONAMP / Plano Safra Empresarial, Renegociação MCR 2-6-4, Romaneio de Grãos, Lotação ITR, Boi Gordo, Leite, Energia/Irrigação, Delta-T 72h, PGPM, ZARC e ITR.
- **Modo Técnico (ATER / Contador Rural):** acesso direto às 26 ferramentas, busca `Ctrl+K`, Calendário `.ics`, relatório A4 imprimível, compartilhamento `#s=` + QR Code offline e servidor MCP (`uvx campo-br serve`).

---

## Status dos Dados Públicos & Integridade

| Base / Catálogo | Status Atual | Detalhes |
|---|---|---|
| `municipios-agro.json.gz` | `ok` (embarcado) | **5.573 municípios IBGE** (Módulos Fiscais INCRA, biomas, Amazônia Legal, SUDENE, S2iD/DOU e AdaptaBrasil). |
| `zarc-<UF>.json.gz` (27 UFs) | `ok` (sob demanda) | Shards ZARC 2026/27 (MAPA CC-BY) verificados por **SHA-256** antes da descompressão (`< 350 KB/UF`). |
| `pncp-<UF>.json.gz` | `ok` (snapshot) | **35 editais reais em 11 UFs** (`CE`, `GO`, `MA`, `MG`, `MS`, `PA`, `PR`, `RO`, `RS`, `SC`, `SP`), estritamente institucionais/anônimos e verificados por **SHA-256** antes do cache. |
| `vtn-referencia.json.gz` | `ok` (embarcado) | **3.077 municípios em 22 UFs** (PDF oficial RFB VTN 2026, `123 KB` gzipped, `SHA-256` verificado). 1 linha (`MG PARACATU`) com erro tipográfico no PDF original (`7.046.16`) foi descartada sem inferência. |
| `sisser-resumo.json.gz` | `ok` (embarcado) | **4.063 municípios / 15.407 séries** município × cultura (`660.761` apólices 2021–2026 + indenizações 2006–2025, `454 KB` gzipped, `SHA-256` verificado). Agregação estrita sem identificadores pessoais ou de apólice. |
| `cultivares-resumo.json.gz` | `aguardando_coleta` | ETL limpo SISZARC pronto (evita CSV cartesiano de 1,42 GB do CKAN); manifesto honesto sem dados fictícios. |

---

## Arquitetura & Garantias Inegociáveis

- **Offline-first & Zero-CDN:** PWA em Vanilla JS ES Modules auditado via `ecobr-kit` (`CSP script-src 'self'`, `cachePrefix: "campo-br-"`).
  - **Índice municipal único no precache:** `municipios-agro.json.gz` (`~115 KB`, 5.573 municípios IBGE).
  - **Shards verificados via SHA-256:** 27 arquivos `zarc-<UF>.json.gz` + shards `pncp-<UF>.json.gz` verificados por `SubtleCrypto` e descomprimidos via `DecompressionStream('gzip')` — **sem DuckDB-Wasm**.
  - **Service Worker fail-closed para dados verificados:** shards `ZARC`/`PNCP`/`VTN`/`SISSER`/`Cultivares` só entram no cache após verificação de SHA-256 em `catalogs.js` (`VERIFIED_DATA_BYPASS_PATHS` + `fetchVerifyAndCacheGz`).
- **Matemática exata e determinística:** `Decimal` (`ROUND_HALF_UP`) em Python e `BigInt` em JS (`ecobr-kit/decimal-math.js`), com paridade testada em CI e citações legais explícitas.
- **Zero-PII by design (LGPD):** Pydantic v2 com `extra="forbid"` e `pii-guard.js`; nunca aceita `CPF`, `CNPJ`, código de `CAR`, `CCIR`, `NIRF`/`CIB`, `CAF`/`DAP`, matrícula de imóvel ou coordenadas exatas de propriedade privada. Consultas climáticas ao vivo (opcionais) usam exclusivamente o **centróide IBGE** do município.
- **Dependências runtime enxutas:** apenas `pydantic`, `mcp` e `click` no wheel (ferramentas ETL como `duckdb`, `pypdf`, `openpyxl` e `httpx` ficam isoladas no extra opcional `[etl]`).
- **Reuso sem duplicação no ecossistema:**
  - Consome `national-core.zip` (release `data-v*`) do [`vstiago/atlas-risco-br`](https://github.com/vstiago/atlas-risco-br) no ETL mensal; na web, leitura same-origin opcional de `/atlas-risco-br/data/live_national.json`.
  - Mantém fronteira limpa com [`vstiago/direitos-br`](https://github.com/vstiago/direitos-br), com cross-links diretos em Segurado Especial (`/direitos-br/inss/`) e Compras Públicas (`/direitos-br/`).
- **Identidade visual (`ecobr-kit`):** paleta terra/âmbar quente (`#8a5a12` light / `#f0b857` dark), `navLabel: "Campo"`.

---

## Roadmap

- **`v0.1.0` / `v0.1.1` (MVP Virada 2027 & Safra 2026/27 — concluído):** Fundação, TOML, ETL Municipal/ZARC, 6 módulos determinísticos, CLI (`click`), Servidor MCP v2 (`stdio`, read-only), PWA offline-first, QA/Paridade, GitHub Pages live e integração no ecossistema (`PR #33`).
- **`v0.2.0` (PRs `#34`–`#36`):** IRPF Atividade Rural (Real vs. 20%) & LCDPR (`R$ 4,8M`), Calendário Rural 2026/27 (`.ics`), Segurado Especial INSS & Trabalho Rural (`Lei 5.889/1973`), Compras Públicas (**PNAE 45%** `Lei 15.226/2025` + PAA + radar **35 editais PNCP em 11 UFs**), e ETLs/manifestos **VTN (RFB)** e **SISSER/PSR (MAPA)**.
- **`v0.3.0` (M4):** ETL limpo **SISZARC** + auditor **AGROFIT** (`Lei 14.785/2023`), simulador **PGPM/PGPAF** (Portarias DOU, 12ª rota `/pgpm-pgpaf/` e 18ª tool MCP), dados reais **VTN 2026 (3.077 municípios / 22 UFs)** e **SISSER/PSR 2021–2026 (4.063 municípios / 15.407 séries)**, hardening SW ZARC (`bypassPathPrefixes` + `fetchVerifyAndCacheGz`) e helper compartilhado `catalog/_fs.py`.
- **`v0.4.0` (M5):** **Contratos Agrários** (Arrendamento vs. Parceria Rural, `Lei 4.504/1964`), **PF vs. PJ Rural 2027** (`LC 224/2025`, `CBS/IBS`, dividendos `Lei 15.270/2025`) e **Renegociação & Alongamento de Crédito Rural** (`MCR 2-6-4` / `Súmula 298 STJ` + `S2iD/DOU` offline + `Lei 15.577/2026` / `Res. CMN 5.360/2026`), totalizando 15 rotas SEO / 16 OG cards, 17 tools WebMCP e 21 tools MCP read-only.
- **`v0.5.0` (M6):** **Romaneio & Desconto de Grãos** (`Lei 9.972/2000`, INs MAPA), **Pecuária (Corte & Leite) + Lotação ITR** (`IN SRF 256/2002`, `UA/ha`) e **Canivete Agronômico Offline** (calagem IAC/5ª Aprox., semeadura, calibração hidráulica `Lei 14.785/2023` com guarda estrita anti-receituário e medidas agrárias regionais), totalizando 18 rotas SEO / 19 OG cards, 20 tools WebMCP e 24 tools MCP read-only.
- **`v0.6.0` (M7):** **Energia Elétrica Rural & Irrigação** (`REN ANEEL 1.000/2021`, `Portaria MME 137/2026`), **Janela Delta-T 72h** (Stull 2011 offline + Open-Meteo opcional no centróide IBGE) e **Raio-X v2** (orquestração ampliada opcional com retrocompatibilidade `#s=`), totalizando 20 rotas SEO / 21 OG cards, 22 tools WebMCP e 26 tools MCP read-only.
- **`v0.7.0` (Atual — M8 concluída):** **Modernização UI/UX Ecossistema (`ecobr-kit`)** — Hub com 26 ferramentas focadas em 5 categorias balanceadas (`5/5/5/6/5`) + atalhos de triagem, shell reativo ao vivo (`.split-grid` + `report-core`), split de **Garantia-Safra** (`/garantia-safra/`), **Canivete Agronômico** (`/calagem/`, `/semeadura/`, `/calibracao-pulverizador/`, `/medidas-agrarias/`, mantendo `/campo-util/` como rota compatível `noindex, follow`) e **Pecuária** (`/pecuaria/`, `/boi-gordo/`, `/pecuaria-leite/`), totalizando **26 rotas SEO (+ 1 compat) / 27 OG cards**, **22 tools WebMCP** e **26 tools MCP read-only** com **7 prompts** e **5 resources**.
- **`Normativa 2027-01 / 2027-03`:** Salário Mínimo 2027 (`Decreto nº 13.219/2026`) e grupos oficiais `C` da `Portaria Conjunta MF/CGIBS nº 17/2026` já consolidados; pendentes a IN RFB do FUNRURAL (`LC 239/2026`) e o referendo no plenário do STF (CBS/IBS/CNPJ técnico `01/03/2027`).

---

## English Summary

**`campo-br` `v0.7.0`** is an **MIT-licensed, deterministic, 100% offline-first (PWA), Zero-PII civic-tech engine and read-only MCP server** for Brazilian rural producers (family farmers to mid-sized farms), rural extension agents (ATER), and rural accountants — part of **[Ecossistema Aberto BR (`vstiago`)](https://github.com/vstiago)** and live at [vstiago.github.io/campo-br](https://vstiago.github.io/campo-br/).

- **26 active modules & SEO routes (+ `/campo-util/` compatibility page):** `raio-x` (v2), `zarc`, `funrural`, `reforma-rural`, `credito-safra`, `garantia-safra`, `terra-itr`, `irpf-lcdpr`, `calendario-campo`, `segurado-especial`, `trabalho-rural`, `compras-publicas`, `pgpm-pgpaf`, `contratos-agrarios`, `pf-vs-pj-rural`, `renegociacao-credito`, `romaneio-graos`, `pecuaria`, `boi-gordo`, `pecuaria-leite`, `calagem`, `semeadura`, `calibracao-pulverizador`, `medidas-agrarias`, `energia-irrigacao` (ANEEL REN 1,000/2021 & MME 137/2026 irrigation discounts), and `delta-t-clima` (Stull 2011 offline psychrometric window + optional Open-Meteo 72h on IBGE centroid), all running in a live reactive PWA shell with Zero-PII `#s=` link sharing and 27 OG cards.
- **26 read-only MCP tools (`uvx campo-br serve`):** strictly offline (`openWorldHint=false`), exact decimal string outputs, **7 prompts**, and **5 resources** (`parametros/vigentes`, `zarc/manifesto`, `sisser/manifesto`, `vtn/manifesto`, `glossario`). **22 WebMCP tools**.
- **Public data & honesty:** 5,573 IBGE municipalities embedded, 27 SHA-256 ZARC state shards on demand (bypassing SW pre-verification cache), **35 real PNCP notices across 11 states**, **VTN 2026 (RFB)** covering **3,077 municipalities in 22 states**, **SISSER/PSR (MAPA, 2021–2026)** aggregated across **4,063 municipalities / 15,407 crop series** (zero personal/policy identifiers), and **SISZARC cultivars** ETL ready with an honest `aguardando_coleta` manifest.
- **Architecture:** Python `>=3.12` (`Decimal`, Pydantic v2 `extra="forbid"`, `click`, `mcp>=2.3.0`) paired with Vanilla JS ES Modules (`BigInt`, `SubtleCrypto` SHA-256, `DecompressionStream`), Zero-CDN audited via `ecobr-kit`.
- **Planning & Tracking:** See [docs/WBS.md](docs/WBS.md) and [GitHub Issues](https://github.com/vstiago/campo-br/issues).
