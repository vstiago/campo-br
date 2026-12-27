# Árvore WBS (Work Breakdown Structure) — `campo-br`

> **Tese:** *Compilar legislação rural complexa e dados públicos oficiais brasileiros uma única vez → executar de forma determinística, gratuita, 100% offline-first no navegador (PWA), Zero-PII e via servidor MCP (`readOnlyHint=True`) + CLI (`uvx campo-br serve`).*

---

## Decisões Arquiteturais Aprovadas

1. **Nome, Licença & Gestão:** Repositório público [`vstiago/campo-br`](https://github.com/vstiago/campo-br) sob licença **MIT** (nome livre no PyPI, sem colisão com `agrobr`/`agrobr-mcp`), rastreado nesta WBS e mapeado 1:1 às Milestones `M1`–`M9` e Issues `#1`–`#19`, `#38`–`#48` e `#62`–`#71`.
2. **Identidade Visual (`ecobr-kit`):** Paleta terra/âmbar quente (`#8a5a12` light / `#f0b857` dark), `navLabel: "Campo"`, mantendo contraste WCAG AA e distinção visual dos portais irmãos.
3. **Empacotamento Offline do ZARC (Shards `.json.gz` por UF, sem DuckDB-Wasm):**
   - `municipios-agro.json.gz` (`~150–180 KB`) no precache do PWA e no wheel Python cobrindo todos os **5.573 municípios IBGE**.
   - **27 shards `zarc-<UF>.json.gz`** (`~30–350 KB/UF`) baixados sob demanda com verificação **SHA-256** (`SubtleCrypto`), descompressão nativa (`DecompressionStream('gzip')`) e persistência na Cache API (`cachePrefix: "campo-br-"`).
   - 36 decêndios codificados em string fixa de 36 dígitos (`0/2/3/4`) + dicionários de culturas/solos (AD1–AD6)/ciclos/portarias.
4. **Reuso sem Duplicação com `atlas-risco-br`:**
   - **Build-time (ETL mensal):** consome `national-core.zip` da última release `data-v*` do `vstiago/atlas-risco-br` (com verificação SHA-256) e projeta apenas `centroid_lat/lon`, `adapta_drought_*` (2030/2050) e resumo S2iD/DOU de estiagem/seca/excesso hídrico (COBRADE `14110`/`14120`/`12200`). O runtime Python do `campo-br` não depende de `duckdb` nem `geopandas`.
   - **Runtime Web (same-origin, opcional):** leitura de `/atlas-risco-br/data/live_national.json` (3h, sem CORS) + chuva 72h Open-Meteo estritamente no centróide IBGE, com degradação graciosa 100% offline e deep-link para `/atlas-risco-br/`.
5. **Fronteira Limpa com `direitos-br` (Concluída em `WBS 5.2` / `#14`):**
   - `vstiago/direitos-br` permanece intacto (57 tools MCP preservados sem quebra de retrocompatibilidade).
   - `campo-br` assume a profundidade do produtor rural (Módulos Fiscais por município, Plano Safra completo + SAC/Price, ZARC + PROAGRO + Garantia-Safra, tributação/terra rural).
   - A integração no `ecobr-kit` (`v0.2.6`), hub `vstiago.github.io`, `vstiago/README.md` e cross-links discretos em `direitos-br` / `atlas-risco-br` foi concluída após a publicação da `v0.1.0` (`WBS 5.2` / `#14`), com próximos refreshes planejados em `WBS 8.3` (`#39`) e `WBS 11.3` (`#48`).
6. **Zero-PII Estrito (LGPD by design):** Pydantic v2 `extra="forbid"` + `pii-guard.js`; rejeição explícita de `CPF`, `CNPJ`, código `CAR`, `CCIR`, `NIRF`/`CIB`, `CAF`/`DAP`, matrícula e coordenadas exatas de propriedade privada.
7. **Exclusões Conscientes de Dados Frágeis ou com Conflito de Licença:**
   - **Descartado do `v0.1`:** CSV cartesiano de Cultivares `siszarc` (`1,42 GB` comprimido / `207,7M` linhas) → substituído na `v0.3` por relatórios limpos por cultura do SISZARC (`WBS 8.1`).
   - **Descartado:** dumps de cotação CONAB com restrição de uso comercial (incompatível com MIT) → PGPM/PGPAF na `v0.3` apenas via Portarias oficiais do DOU.
   - **Descartado do `v0.1`:** AGROFIT (sem dose agronômica; risco de uso indevido como substituto de Receita Agronômica, Lei nº 14.785/2023) → avaliação regulatória criteriosa na `v0.3`.

---

## Diagrama de Roadmap & Dependências

```mermaid
flowchart TD
    W0["0.0 campo-br"]
    M1["M1: v0.1.0 — MVP Virada 2027 & Safra 2026/27 (Concluído)"]
    M2["M2: Normativa 2027-01 / 2027-03"]
    M3["M3: v0.2.0 — IRPF, Previdência, PNAE/PAA & VTN/SISSER (Concluído)"]
    M4["M4: v0.3.0 — SISZARC, PGPM/PGPAF & Dados Oficiais (Concluído)"]
    M5["M5: v0.4.0 — Direito Agrário, PF vs. PJ 2027 & MCR 2-6-4 (Concluído)"]
    M6["M6: v0.5.0 — Romaneio, Pecuária & Canivete Agronômico (Concluído)"]
    M7["M7: v0.6.0 — Energia/Irrigação, Delta-T 72h & Raio-X v2 (Concluído)"]
    M8["M8: v0.7.0 — Modernização UI/UX Ecossistema (26 Ferramentas)"]
    M9["M9: v0.7.1 — Polimento & Acompanhamento UX"]

    W0 --> M1
    W0 --> M2
    W0 --> M3
    W0 --> M4
    W0 --> M5
    W0 --> M6
    W0 --> M7
    W0 --> M8
    M8 --> M9

    M1 --> F["1.0 Fundação & TOML (#1, #2)"]
    M1 --> E["2.0 ETL Municipal & ZARC (#3, #4)"]
    F --> D["3.0 Motores Determinísticos (#5–#10)"]
    E --> D
    D --> I["4.0 CLI/MCP & PWA Offline (#11, #12)"]
    I --> R["5.1 QA, Paridade, Pages & PyPI (#13)"]
    R --> ECO["5.2 Integração Pós-Publicação (#14)"]

    M2 --> N["6.1 Consolidação Atos 2027 (#15)"]
    M3 --> V2["7.1–7.3 Expansão v0.2 (#16–#18)"]
    M4 --> V3["8.1–8.3 SISZARC, PGPM/PGPAF & VTN/SISSER (#19, #38, #39)"]
    M5 --> V4["9.1–9.3 Contratos, PF vs. PJ & MCR 2-6-4 (#40–#42)"]
    M6 --> V5["10.1–10.3 Romaneio, Pecuária & Campo Util (#43–#45)"]
    M7 --> V6["11.1–11.3 Irrigação, Delta-T 72h & Raio-X v2 (#46–#48)"]
    M8 --> V7["12.1–12.7 Shell Reativo, Splits & Build 26 Rotas (#62–#68)"]
    M9 --> V71["13.1–13.3 Polimento UX & Ecossistema (#69–#71)"]
    V4 --> V6
    V5 --> V6
    V6 --> V7
```

---

## Árvore Hierárquica WBS

> Legenda: `✅` Concluído | `📋` Planejado | `⏳` Janela normativa 2027

```text
campo-br
├── 1. Fundação, Contratos & Parâmetros Normativos [M1: v0.1.0]
│   ├── 1.1 Empacotamento Enxuto (uv), Zero-PII Guardrails & CI Offline ............... [#1 ✅ PR #20]
│   └── 1.2 Parâmetros TOML (2026-12 / 2027-01 prov.) & params.json ................... [#2 ✅ PR #21]
│
├── 2. Pipelines ETL & Integração Ecossistema [M1: v0.1.0]
│   ├── 2.1 Base Municipal Agro (5.573 mun.: INCRA MF, IBGE & atlas-risco-br) ......... [#3 ✅ PR #22]
│   └── 2.2 ZARC 2026/27 + Perenes em 27 Shards Estaduais .json.gz (SHA-256) .......... [#4 ✅ PR #23]
│
├── 3. Motores Determinísticos do MVP (6 Módulos) [M1: v0.1.0]
│   ├── 3.1 Terra, ITR, Módulos Fiscais & Código Florestal (terra-itr) ................ [#5 ✅ PR #24]
│   ├── 3.2 FUNRURAL 2027 — Comparador Folha × Receita (funrural) ..................... [#6 ✅ PR #25]
│   ├── 3.3 Reforma Tributária 2027 no Campo — LC 214/2025 (reforma-rural) ............ [#7 ✅ PR #26]
│   ├── 3.4 Plano Safra 26/27 + PROAGRO & Garantia-Safra (credito-safra) .............. [#8 ✅ PR #27]
│   ├── 3.5 ZARC 2026/27 + Risco Climático, S2iD/DOU & Alertas (zarc) ................. [#9 ✅ PR #28]
│   └── 3.6 Orquestrador Raio-X do Produtor Rural em 60s (raio-x) ..................... [#10 ✅ PR #29]
│
├── 4. Interfaces (CLI, MCP v2 & PWA Offline-First) [M1: v0.1.0]
│   ├── 4.1 CLI (click) & Servidor MCP v2 Read-Only (7+ tools, resources, prompts) .... [#11 ✅ PR #30]
│   └── 4.2 PWA Zero-CDN (ecobr-kit, BigInt JS, Shards SHA-256, WebMCP & SEO) ......... [#12 ✅ PR #31]
│
├── 5. Qualidade, Release & Integração Pós-Publicação [M1: v0.1.0 / v0.1.1]
│   ├── 5.1 Suite QA E2E, Paridade Py↔JS, Zero-PII, Pages, PyPI & MCP Registry ........ [#13 ✅ PR #32]
│   └── 5.2 Integração Ecossistema (ecobr-kit, Portal, README, links direitos-br) ..... [#14 ✅ PR #33]
│
├── 6. Janela Normativa Oficial 2027 [M2: Normativa 2027-01 / 2027-03]
│   └── 6.1 IN RFB FUNRURAL (LC 239), Referendo STF CBS/IBS & SM 2027 Definitivo ...... [#15 ⏳]
│
├── 7. Expansão Produtiva, Fiscal & Mercado Institucional [M3: v0.2.0]
│   ├── 7.1 IRPF Atividade Rural (Real vs. 20%), LCDPR (R$ 4,8M) & Calendário .ics .... [#16 ✅ PR #34]
│   ├── 7.2 Previdência (Segurado Especial INSS) & Trabalho Rural (Lei 5.889/1973) .... [#17 ✅ PR #35]
│   └── 7.3 Radar PNAE 45%/PAA (35 editais PNCP/11 UFs) + VTN (RFB) & SISSER (MAPA) ... [#18 ✅ PR #36]
│
├── 8. Inteligência Agronômica, Preços Mínimos & Dados Oficiais [M4: v0.3.0 — Concluído]
│   ├── 8.1 Cultivares SISZARC, PGPM/PGPAF via DOU & Avaliação AGROFIT ................ [#19 ✅]
│   ├── 8.2 Simulador de Bônus PGPAF no PRONAF & Preços Mínimos PGPM (DOU) ............ [#38 ✅]
│   └── 8.3 Dados Reais VTN/SISSER, Hardening SW ZARC & Sync Ecossistema .............. [#39 ✅]
│
├── 9. Direito Agrário, PF vs. PJ 2027 & Renegociação Rural [M5: v0.4.0 — Concluído]
│   ├── 9.1 Contratos Agrários: Arrendamento vs. Parceria Rural (Estatuto da Terra) ... [#40 ✅]
│   ├── 9.2 Comparador Integrado PF vs. PJ Rural 2027 (IRPF + FUNRURAL + IBS/CBS) ..... [#41 ✅]
│   └── 9.3 Renegociação & Alongamento de Crédito Rural (MCR 2-6-4 / Súmula 298 STJ) .. [#42 ✅]
│
├── 10. Balança, Pecuária & Uso Diário Offline no Campo [M6: v0.5.0 — Concluído]
│   ├── 10.1 Conferência de Romaneio & Desconto de Grãos (INs MAPA) ................... [#43 ✅]
│   ├── 10.2 Pecuária (Corte & Leite) + Taxa de Lotação Mínima do ITR (UA/ha) ......... [#44 ✅]
│   └── 10.3 Canivete Agronômico Offline (Calagem, Semeadura, Calibração & Medidas) ... [#45 ✅]
│
├── 11. Energia Rural, Clima Operacional & Raio-X v2 [M7: v0.6.0 — Concluído]
│   ├── 11.1 Energia Elétrica Rural & Irrigação Noturna (ANEEL REN 1.000/2021) ........ [#46 ✅]
│   ├── 11.2 Janela Meteorológica de Pulverização 72h (Delta-T Centróide IBGE) ........ [#47 ✅]
│   └── 11.3 Raio-X v2 (Orquestração Ampliada) & Sincronização do Ecossistema ......... [#48 ✅]
│
├── 12. Modernização UI/UX do Ecossistema (26 Ferramentas Reativas) [M8: v0.7.0]
│   ├── 12.1 Correções P0, Helpers Puros & Sanitização de Copy ........................ [#62 ✅ PR #72]
│   ├── 12.2 Shell Ecossistema, Hub 26 Ferramentas & Motor Reativo .................... [#63 ✅ PR #73]
│   ├── 12.3 Migração Reativa Cat 1 & Cat 2 (10 módulos) .............................. [#64 ✅ PR #74]
│   ├── 12.4 Split Garantia-Safra & Migração Reativa Cat 3 (5 módulos) ................ [#65 ✅ PR #75]
│   ├── 12.5 Split Canivete Agronômico (4 módulos) & Migração Cat 4 (6 módulos) ....... [#66 ✅ PR #76]
│   ├── 12.6 Split Pecuária (Corte/Leite) & Migração Cat 5 (5 módulos) ................ [#67 ✅ PR #77]
│   └── 12.7 Build Estático 26 Rotas + Compat /campo-util/, OG Cards & Bump v0.7.0 .... [#68 ✅ PR #78]
│
└── 13. Polimento UX Pós-v0.7.0 & Sincronização Ecossistema [M9: v0.7.1]
    ├── 13.1 Tabelas Responsivas, Classes Utilitárias & A11y Fina ..................... [#69 📋]
    ├── 13.2 Paridade Fina de Formatação PT-BR, Validações & WebMCP ................... [#70 📋]
    └── 13.3 Sincronização ecobr-kit (v0.2.11), Hub Central & Cross-links ............. [#71 📋]
```

---

## Detalhamento em 3 Níveis (`X.Y.Z`)

### Release 1 — `M1: v0.1.0 — MVP Virada 2027 & Safra 2026/27`

- `[x]` **1.0 Fundação, Contratos & Parâmetros Normativos** *(pronto p/ revisão/merge)*
  - `[x]` **1.1 Empacotamento Enxuto (`uv`), Zero-PII Guardrails & CI Offline** *(Issue `#1` / PR `#20`)*
    - `[x]` `1.1.1` `pyproject.toml` (Python `>=3.12`, `hatchling`, deps mínimas `pydantic>=2.10,<3`, `mcp>=2.3.0,<3`, `click>=8.1`, extra `[etl]`, dependency-groups `web`/`dev` com `ecobr-kit`, scripts `campo-br` e `campo-br-mcp`).
    - `[x]` `1.1.2` `core/money.py` (`Decimal` `ROUND_HALF_UP`, formatação BRL), `core/zero_pii.py` (`extra="forbid"`, bloqueio de CPF, CNPJ, CAR `UF-XXXXXXX-...`, CCIR, NIRF/CIB, CAF/DAP, matrícula e coordenadas exatas privadas) e `core/citations.py` (disclaimers agronômico/contábil/financeiro).
    - `[x]` `1.1.3` `.github/workflows/ci.yml` (`ruff`, `mypy --strict`, `pytest`, `ecobr-kit audit` e `check-versions`).
  - `[x]` **1.2 Parâmetros Normativos Versionados em TOML & `params.json`** *(Issue `#2` / PR `#21`)*
    - `[x]` `1.2.1` `src/campo_br/data/2026-12.toml` e `2027-01.toml` (`provisional = true` onde pendente de ato regulamentar): FUNRURAL (`LC 224/2025`, `IN RFB 2.321/2026`, `LC 239/2026`), LC 214/2025 (`Dec. 12.955/2026`, `Res. Senado 61/2026`, Acordo STF `21/12/2026`), Plano Safra 26/27 (`Res. CMN 5.314/5.315/5.324/2026`), Garantia-Safra (`Lei 15.236/2025`, `Dec. 12.889/2026`, `Res. CG 2/2026`), ITR (`Lei 9.393/1996`) e Código Florestal (`Lei 12.651/2012`).
    - `[x]` `1.2.2` `src/campo_br/params.py` com carregamento por data de referência e propagação de `provisional`.
    - `[x]` `1.2.3` Script gerador determinístico `web/data/params.json` + teste de consistência para parâmetros comuns do ecossistema (SM 2027 prov. R$ 1.743,00, teto PRONAF R$ 500k, 4 MF).

- `[x]` **2.0 Pipelines ETL & Integração Ecossistema** *(pronto p/ revisão/merge)*
  - `[x]` **2.1 Base Municipal Agro (5.573 Municípios)** *(Issue `#3` / PR `#22`)*
    - `[x]` `2.1.1` Tabela versionada de Módulos Fiscais (ha) e FMP para os 5.573 municípios IBGE (Anexo IV IE INCRA 5/2022 + Índices Básicos 2013 + fallback SICAR/Embrapa, com proveniência por registro).
    - `[x]` `2.1.2` Enriquecimento com Bioma dominante, flag Amazônia Legal e flag SUDENE/Semiárido (IBGE).
    - `[x]` `2.1.3` Consumo com SHA-256 do artefato `national-core.zip` (release `data-v*` do `atlas-risco-br`) extraindo apenas `centroid_lat/lon`, `adapta_drought_*` (2030/2050) e resumo S2iD/DOU (`14110`/`14120`/`12200`).
    - `[x]` `2.1.4` Geração de `municipios-agro.json.gz` (~150–180 KB) + `municipios-manifest.json` (SHA-256) para embarque no wheel e precache PWA.
  - `[x]` **2.2 ZARC 2026/2027 em 27 Shards Estaduais `.json.gz`** *(Issue `#4` / PR `#23`)*
    - `[x]` `2.2.1` Conector CKAN `dados.agricultura.gov.br` (CC-BY) com resolução dinâmica via `package_show` e `User-Agent` compatível.
    - `[x]` `2.2.2` Parser de `Safra 2026/2027` + `Perene, Olerícola e Sem Safra` preservando classes **AD1–AD6** (`IN SPA/MAPA 1/2022`) e Portaria MAPA.
    - `[x]` `2.2.3` Codificação compacta de 36 decêndios em string de 36 dígitos (`0/2/3/4`) + dicionários → 27 arquivos `zarc-<UF>.json.gz` (< 350 KB/UF) + `zarc-manifest.json` (SHA-256).
    - `[x]` `2.2.4` Workflow mensal `.github/workflows/etl-zarc.yml`, GitHub Release `data-zarc-*` e CLI `campo-br dados baixar`.

- `[x]` **3.0 Motores Determinísticos do MVP (6 Módulos)** *(pronto p/ revisão/merge)*
  - `[x]` **3.1 Terra, ITR, Módulos Fiscais & Código Florestal (`terra-itr`)** *(Issue `#5` / PR `#24`)*
    - `[x]` `3.1.1` Conversão `área (ha) + município IBGE → Módulos Fiscais` e porte fundiário.
    - `[x]` `3.1.2` Percentual de Reserva Legal por bioma/Amazônia Legal (`80%/35%/20%`) + consolidação art. 67 (`Lei 12.651/2012`) para imóveis `≤ 4 MF`.
    - `[x]` `3.1.3` Imunidade de Pequena Gleba Rural (`30/50/100 ha`, art. 2º `Lei 9.393/1996`).
    - `[x]` `3.1.4` Calculadora exata de ITR (VTN, exclusão APP/RL/interesse ecológico, VTNt, GU e tabela progressiva `Lei 9.393/1996`).
  - `[x]` **3.2 FUNRURAL 2027 — Comparador Irretratável de Janeiro (`funrural`)** *(Issue `#6` / PR `#25`)*
    - `[x]` `3.2.1` Motor `Decimal` para PF Contribuinte Individual, PJ Rural e Segurado Especial.
    - `[x]` `3.2.2` Ano híbrido 2027: jan–fev (`1,63%` PF / `2,23%` PJ) e mar–dez (`1,76%` PF / `2,41%` PJ `provisional=True`; Segurado Especial `1,50%`).
    - `[x]` `3.2.3` Ponderação sazonal (% jan–fev vs. mar–dez), SENAR `0,20%` mantido na folha PF e ponto de equilíbrio da folha (`20%` + `RAT×FAP`).
    - `[x]` `3.2.4` Alerta de prazo irretratável (competência janeiro / recolhimento até `19/02/2027`).
  - `[x]` **3.3 Reforma Tributária 2027 no Campo (`reforma-rural`)** *(Issue `#7` / PR `#26`)*
    - `[x]` `3.3.1` Corte `R$ 3,6M/ano` (`arts. 164–168 LC 214/2025`): PF não-contribuinte (dispensa CNPJ até `31/12/2028` fora do regime regular) vs. contribuinte obrigatório.
    - `[x]` `3.3.2` Status normativo 2027: CBS `10,4%` + IBS `0,1%` + CNPJ técnico adiados para `01/03/2027` (acordo STF `21/12/2026`, pendente de referendo).
    - `[x]` `3.3.3` Crédito Presumido do comprador PJ: `CP = VO × C / (1 + C)` (art. 168).
    - `[x]` `3.3.4` Simulador de opção voluntária (mix B2B/cooperativa vs. consumidor final, redutor 60%, cesta básica zero, créditos de insumos e checklist mensal).
  - `[x]` **3.4 Plano Safra 2026/2027 + PROAGRO & Garantia-Safra (`credito-safra`)** *(Issue `#8` / PR `#27`)*
    - `[x]` `3.4.1` Enquadramento PRONAF (`0,5%`–`7,5%`), PRONAMP (`9%`, até R$ 3,5M, ≥80% renda rural) e Empresarial (`8%`–`12,5%`).
    - `[x]` `3.4.2` Simulador SAC e Price com carência + descontos sustentáveis (`-0,5 p.p.` CAR + `-0,5 p.p.` práticas).
    - `[x]` `3.4.3` Checklist e parâmetros PROAGRO (`Res. CMN 5.315/2026`: ZARC, vistoria única, foto geoespacial, condicionante para renegociação).
    - `[x]` `3.4.4` Garantia-Safra 2026/27 (`Lei 15.236/2025`, `Dec. 12.889/2026`: gatilho **40%**, R$ 24 → R$ 1.200, renda ≤ 1,5 SM sem aposentadoria rural, `0,6–5 ha`, `≤ 4 MF`, SUDENE/AM).
  - `[x]` **3.5 ZARC 2026/2027 + Risco Climático & Alertas (`zarc`)** *(Issue `#9` / PR `#28`)*
    - `[x]` `3.5.1` Consulta offline no shard `zarc-<UF>.json.gz` (Município × Cultura × Solo AD1–AD6 × Ciclo → 36 decêndios 20/30/40% + portaria MAPA).
    - `[x]` `3.5.2` Cruzamento offline com S2iD/DOU estiagem/seca/excesso hídrico + AdaptaBrasil 2030/2050.
    - `[x]` `3.5.3` Enriquecimento opcional online com fallback offline: `/atlas-risco-br/data/live_national.json` + chuva 72h Open-Meteo (centróide IBGE) + deep-link `/atlas-risco-br/`.
  - `[x]` **3.6 Orquestrador Raio-X do Produtor em 60s (`raio-x`)** *(Issue `#10` / PR `#29`)*
    - `[x]` `3.6.1` Modelo `RaioXProdutorInput` (`extra="forbid"`, Zero-PII).
    - `[x]` `3.6.2` Orquestração dos 5 módulos e segmentação adaptativa de trilha (Familiar / Médio / Técnico).
    - `[x]` `3.6.3` Alertas por severidade/prazo e links `#s=` pré-preenchidos Zero-PII.

- `[x]` **4.0 Interfaces (CLI, MCP v2 & PWA Offline-First)** *(pronto p/ revisão/merge)*
  - `[x]` **4.1 CLI (`click`) & Servidor MCP v2 Read-Only** *(Issue `#11` / PR `#30`)*
    - `[x]` `4.1.1` CLI `campo-br` (`raio-x`, `zarc`, `funrural`, `reforma-rural`, `credito-safra`, `terra-itr`, `dados`, `serve`) com `--json`.
    - `[x]` `4.1.2` Servidor MCP v2 (`stdio`, `mcp>=2.3.0`) com 7+ tools (`readOnlyHint=True`), 4 `@server.prompt` e resources TOML/glossário.
    - `[x]` `4.1.3` Manifestos `server.json` (`io.github.vstiago/campo-br`), `glama.json` e `smithery.yaml`.
  - `[x]` **4.2 PWA 100% Offline-First (`ecobr-kit`, BigInt JS, Shards SHA-256 & SEO)** *(Issue `#12` / PR `#31`)*
    - `[x]` `4.2.1` `ecobr-kit sync-web --profile core`, `sw.js` (`cachePrefix: "campo-br-"`) e paleta terra/âmbar (`#8a5a12` / `#f0b857`).
    - `[x]` `4.2.2` 6 motores Vanilla JS ES Modules (`BigInt` via `decimal-math.js`) + loader `SubtleCrypto` SHA-256 + `DecompressionStream('gzip')`.
    - `[x]` `4.2.3` Hub "Raio-X 60s", seletor de trilha, dossiê A4, compartilhamento `#s=` + QR Code offline e WebMCP.
    - `[x]` `4.2.4` Build estático (`ecobr_kit.web_builder`) com 6 subpáginas SEO, `og_cards` `1200×630`, `sitemap.xml`, `404.html`, `llms.txt` e `llms-full.txt`.

- `[x]` **5.0 Qualidade, Release & Integração Pós-Publicação** *(concluído)*
  - `[x]` **5.1 QA E2E, Paridade Py↔JS, Zero-PII/Zero-CDN, Pages, PyPI & Release `v0.1.0`** *(Issue `#13` / PR `#32`)*
    - `[x]` `5.1.1` Testes de paridade Python (`Decimal`) ↔ JS (`BigInt`) nos 6 módulos (via Node v22).
    - `[x]` `5.1.2` Suite negativa Zero-PII cruzada (CPF, CNPJ, CAR, CCIR, NIRF, CAF, matrícula, WKT/coordenadas, `#s=`, URLs e manifestos).
    - `[x]` `5.1.3` `ecobr-kit audit --web-dir web --cache-prefix campo-br- --allow-host api.open-meteo.com --require-all-js-precached`, `check-versions` (incluindo `--sw-js web/sw.js --sw-cache-prefix campo-br-`) e smoke test DOM/QR SVG via Node v22 (Playwright E2E completo opcional pós-M1).
    - `[x]` `5.1.4` Workflows `.github/workflows/{ci,pages,release}.yml` (`pages.yml` com deploy `./web`, `release.yml` com PyPI OIDC e job `publish-mcp` para o Official MCP Registry).
  - `[x]` **5.2 Integração Pós-Publicação no Ecossistema Aberto BR** *(Issue `#14` / PR `#33`, `v0.1.1`)*
    - `[x]` `5.2.1` Registrar `campo-br` no `ecosystem.json` e `tokens.css` do `ecobr-kit` (`v0.2.6`).
    - `[x]` `5.2.2` Atualizar hub central `vstiago.github.io` (`index.html`, `hub.js`, `llms.txt`, `sitemap.xml`) e `vstiago/README.md`.
    - `[x]` `5.2.3` Adicionar cross-links discretos em `direitos-br` mantendo os 57 tools intactos.
    - `[x]` `5.2.4` Adicionar cross-link opcional em `atlas-risco-br`.

### Release 2 — `M2: Normativa 2027-01 / 2027-03`

- `[ ]` **6.1 Atualização Normativa Jan–Mar/2027** *(Issue `#15`)*
  - `[ ]` `6.1.1` IN RFB FUNRURAL 2027 (`LC 239/2026`, remoção de `provisional`).
  - `[ ]` `6.1.2` Referendo STF CBS/IBS/CNPJ técnico (`01/03/2027`) e percentual oficial `C` de crédito presumido (art. 168 `LC 214/2025`).
  - `[ ]` `6.1.3` Decreto definitivo do Salário Mínimo 2027 (teto 1,5 SM Garantia-Safra) e patch release.

### Release 3 — `M3: v0.2.0 — IRPF/LCDPR, Previdência/Trabalho, PNAE/PAA & SISSER/VTN`

- `[x]` **7.1 IRPF Atividade Rural, LCDPR & Calendário 2027 (`.ics`)** *(Issue `#16` / PR `#34`)*
  - `[x]` `7.1.1` `irpf-lcdpr` (`Lei 8.023/1990`): Resultado Real vs. 20% + limite LCDPR `R$ 4,8M`.
  - `[x]` `7.1.2` `calendario-campo`: gerador `.ics` offline para 2026/2027.
- `[x]` **7.2 Previdência (Segurado Especial INSS) & Trabalho Rural** *(Issue `#17` / PR `#35`)*
  - `[x]` `7.2.1` `segurado-especial` (`Lei 8.213/1991`, art. 11, VII e §§ 7º, 8º, 9º e 14): 4 MF, ajuda eventual 120 pessoas-dia/ano, provas materiais e cross-link para `direitos-br/inss/`.
  - `[x]` `7.2.2` `trabalho-rural` (`Lei 5.889/1973`): adicional noturno 25% (lavoura 21h–5h / pecuária 20h–4h), descontos 20%/25% sobre SM e contrato de safra.
- `[x]` **7.3 Radar PNCP (PNAE 45% + PAA) + VTN (RFB) & SISSER/PSR (MAPA)** *(Issue `#18` / PR `#36`)*
  - `[x]` `7.3.1` Shards PNCP (`35` editais reais em `11` UFs com verificação SHA-256) + cota **PNAE 45%** (`Lei 15.226/2025`, `R$ 40k/ano`) e PAA CDS (`Lei 14.628/2023`).
  - `[x]` `7.3.2` Parser/ETL anual de VTN da Receita Federal (`O_NOFOLLOW`, fail-closed) integrado em `terra-itr`, com manifesto honesto `aguardando_coleta`.
  - `[x]` `7.3.3` ETL agregado SISSER/PSR (MAPA CC-BY) por município × cultura, com manifesto honesto `aguardando_coleta`.

### Release 4 — `M4: v0.3.0 — Cultivares SISZARC, PGPM/PGPAF (DOU) & Dados Oficiais`

- `[x]` **8.1 Cultivares SISZARC, PGPM/PGPAF (DOU) & Avaliação AGROFIT** *(Issue `#19`)*
  - `[x]` `8.1.1` Coletor de relatórios limpos de cultivares SISZARC (sem o CSV cartesiano de 1,42 GB; manifesto honesto `aguardando_coleta`).
  - `[x]` `8.1.2` Compilação em TOML das Portarias oficiais PGPM/PGPAF do DOU (MIT-safe).
  - `[x]` `8.1.3` Avaliação técnica e jurídica de consulta regulatória leve ao AGROFIT com guarda estrita anti-receituário (`Lei 14.785/2023`).
- `[x]` **8.2 Simulador de Bônus PGPAF no PRONAF & Preços Mínimos PGPM (DOU)** *(Issue `#38`)*
  - `[x]` `8.2.1` Compilador/ETL MIT-safe de Portarias mensais SAF/MDA (PGPAF) e Portarias PGPM do DOU em TOML.
  - `[x]` `8.2.2` Motor `Decimal` ↔ `BigInt` (`pgpm-pgpaf`): desconto automático na parcela PRONAF (10%–67%) e comparativo preço recebido vs. garantia PGPM.
  - `[x]` `8.2.3` Exposição em CLI, MCP read-only (`simular_pgpm_pgpaf`), WebMCP, PWA e rota SEO `/pgpm-pgpaf/` (12 rotas / 18 tools MCP).
- `[x]` **8.3 Dados Reais VTN/SISSER, Hardening SW ZARC & Sync Ecossistema** *(Issue `#39`)*
  - `[x]` `8.3.1` Workflows `etl-vtn.yml` / `etl-sisser.yml` (`workflow_dispatch`, SHAs pinados) + dados reais embarcados: `vtn-referencia.json.gz` (RFB 2026: `3.077` municípios / `22` UFs / `126.303` B) e `sisser-resumo.json.gz` (MAPA CC-BY 2021–2026: `4.063` municípios / `15.407` séries / `464.404` B, estritamente agregado sem PII).
  - `[x]` `8.3.2` Migrados shards ZARC em `web/sw.js` para `VERIFIED_DATA_BYPASS_PATHS` (`bypassPathPrefixes`) + `fetchVerifyAndCacheGz` (retry `no-store` pós-SHA-256 + testes Node v22).
  - `[x]` `8.3.3` Helpers compartilhados `O_NOFOLLOW`, allowlist `.gov.br`, `_NoRedirectHandler` e backoff unificados em `src/campo_br/catalog/_fs.py`.
  - `[x]` `8.3.4` `assert checklist_documental` em `test_js_parity.py`, `sync-web --check` no CI/release e bump `v0.3.0` no `campo-br` *(sync nos repos irmãos `ecobr-kit`, `vstiago.github.io` e `vstiago` pendente em PR separado)*.

### Release 5 — `M5: v0.4.0 — Direito Agrário, PF vs. PJ 2027 & Renegociação Rural`

- `[x]` **9.1 Contratos Agrários: Arrendamento vs. Parceria Rural (`Estatuto da Terra`)** *(Issue `#40`)*
  - `[x]` `9.1.1` Tetos legais de cota-parte na parceria (`20%/25%/30%/40%/50%/75%`, `art. 96, VI` `Lei 4.504/1964`) e detector de "falsa parceria".
  - `[x]` `9.1.2` Prazos mínimos (`3/5/7` anos, `Dec. 59.566/1966`) e alerta/exportação `.ics` da notificação de retomada 6 meses antes do vencimento.
  - `[x]` `9.1.3` Comparador tributário IRPF: Arrendamento (aluguel) vs. Parceria legítima (atividade rural Real/20%, reusando `irpf-lcdpr`).
  - `[x]` `9.1.4` Exposição em CLI, MCP read-only (`analisar_contrato_agrario`), WebMCP, PWA e rota SEO `/contratos-agrarios/`.
- `[x]` **9.2 Comparador Integrado PF vs. PJ Rural 2027 (`IRPF + FUNRURAL + IBS/CBS`)** *(Issue `#41`)*
  - `[x]` `9.2.1` Orquestração de `irpf-lcdpr`, `funrural` e `reforma-rural` vs. PJ Rural (Lucro Presumido `8%/12%` e Lucro Real sem isenção PF de `R$ 3,6M`).
  - `[x]` `9.2.2` Pró-labore/INSS, dividendos (`Lei 15.270/2025` acima de `R$ 50 mil/mês`), carga efetiva (%) e ponto de equilíbrio anual.
  - `[x]` `9.2.3` Exposição em CLI, MCP read-only (`comparar_pf_vs_pj_rural`), WebMCP, PWA e rota SEO `/pf-vs-pj-rural/`.
- `[x]` **9.3 Renegociação & Alongamento de Crédito Rural (`MCR 2-6-4` / `Súmula 298 STJ`)** *(Issue `#42`)*
  - `[x]` `9.3.1` Validador dos requisitos do `MCR 2-6-4` cruzando offline com decretos S2iD/DOU de `municipios-agro.json.gz`.
  - `[x]` `9.3.2` Simulador SAC/Price de cronograma alongado (reusando `credito-safra`) vs. encargos de inadimplência.
  - `[x]` `9.3.3` Checklist documental para protocolo antes do vencimento + CLI, MCP read-only (`avaliar_renegociacao_credito`, 21 tools totais), WebMCP (17 tools), PWA e rota SEO `/renegociacao-credito/` (15 rotas SEO / 16 OG cards) + bump `v0.4.0`.

### Release 6 — `M6: v0.5.0 — Balança, Pecuária & Uso Diário Offline no Campo`

- `[x]` **10.1 Conferência de Romaneio & Desconto de Grãos (INs MAPA)** *(Issue `#43`)*
  - `[x]` `10.1.1` TOML com padrões oficiais MAPA: Soja (`IN 11/2007`), Milho (`IN 60/2011`), Arroz (`IN 6/2009`), Feijão (`IN 12/2008`) e Trigo (`IN 38/2010`).
  - `[x]` `10.1.2` Motor `Decimal` ↔ `BigInt`: `QU = ((Ui - Uf)/(100 - Uf)) × 100`, impureza, avariados, quebra técnica mensal (`0,3%/mês`), sacas de `60 kg` e divergência em `R$`.
  - `[x]` `10.1.3` Exposição em CLI, MCP read-only (`conferir_romaneio_graos`, 22 tools), WebMCP (18 tools), PWA offline mobile e rota SEO `/romaneio-graos/`.
- `[x]` **10.2 Pecuária (Corte & Leite) + Taxa de Lotação Mínima do ITR (`UA/ha`)** *(Issue `#44`)*
  - `[x]` `10.2.1` Coeficientes `UA` (`450 kg`) e tabela oficial RFB/INCRA de lotação mínima por zona pecuária integrada ao GU do `terra-itr`.
  - `[x]` `10.2.2` Motor `Decimal` ↔ `BigInt`: `UA/ha`, área aceita no ITR, boi gordo (rendimento de carcaça, `@` líquidas, quebra de transporte) e margem do leite (`R$/L`).
  - `[x]` `10.2.3` Exposição em CLI, MCP read-only (`calcular_pecuaria`, 23 tools), WebMCP (19 tools), PWA e rota SEO `/pecuaria/`.
- `[x]` **10.3 Canivete Agronômico Offline (Calagem, Semeadura, Calibração & Medidas)** *(Issue `#45`)*
  - `[x]` `10.3.1` Necessidade de calagem (`V%`/CTC/PRNT em `cmolc/dm³` — IAC — e `Al³⁺/Ca+Mg` — 5ª Aproximação) em `t/ha` e total.
  - `[x]` `10.3.2` Taxa de semeadura (`G%`, `P%`, `PMS`, sementes/metro e `kg/ha`).
  - `[x]` `10.3.3` Calibração física de volume de calda (`L/ha`) com guarda estrita anti-receituário (`Lei 14.785/2023`).
  - `[x]` `10.3.4` Conversor exato de medidas regionais brasileiras + CLI, MCP read-only (`calcular_campo_util`, 24 tools), WebMCP (20 tools), PWA e rota SEO `/campo-util/` (18 rotas SEO / 19 OG cards) + bump `v0.5.0`.

### Release 7 — `M7: v0.6.0 — Energia Rural, Clima Operacional (Delta-T) & Raio-X v2`

- `[x]` **11.1 Energia Elétrica Rural & Irrigação Noturna (`ANEEL REN 1.000/2021`)** *(Issue `#46`)*
  - `[x]` `11.1.1` Motor `Decimal` ↔ `BigInt`: consumo em `cv`/`kW` × horas × tarifa local comparando diurno vs. horário reservado `21h30–06h00`.
  - `[x]` `11.1.2` Faixas regionais de desconto (`60%–90%`, `Dec. 7.891/2013` / `REN 1.000/2021`) e payback simples de automação/dupla tarifa.
  - `[x]` `11.1.3` Checklist subclasse rural/outorga + CLI, MCP read-only (`simular_energia_irrigacao`), WebMCP, PWA e rota SEO `/energia-irrigacao/`.
- `[x]` **11.2 Janela Meteorológica de Pulverização 72h (`Delta-T` Centróide IBGE)** *(Issue `#47`)*
  - `[x]` `11.2.1` Cálculo psicrométrico de **Delta-T** (`T_seco - T_úmido`, Stull) e faixas educativas verde/amarelo/vermelho (sem recomendar produto/dose).
  - `[x]` `11.2.2` Séries horárias 72h via `api.open-meteo.com` no centróide IBGE (`redirect: "error"`) + entrada manual offline.
  - `[x]` `11.2.3` CLI (`delta-t-clima`), PWA acessível (rótulo textual além de cor) e rota SEO `/delta-t-clima/`.
- `[x]` **11.3 Raio-X v2 (Orquestração Ampliada) & Sincronização do Ecossistema** *(Issue `#48`)*
  - `[x]` `11.3.1` Evoluir `raio-x` com alertas progressivos opcionais (falsa parceria, PF vs. PJ 2027, MCR 2-6-4, lotação ITR, PGPAF, irrigação noturna) mantendo retrocompatibilidade `#s=`.
  - `[x]` `11.3.2` Expandir `prompts`/`resources` MCP preservando `readOnlyHint=True` e `openWorldHint=False` (26 tools, 7 prompts, 5 resources).
  - `[x]` `11.3.3` Bump `v0.6.0`, atualizar `README.md`, `llms*.txt`, OG cards (sincronização `ecobr-kit`, `vstiago.github.io` e `vstiago/README.md` pós-merge/release).

### Release 8 — `M8: v0.7.0 — Modernização UI/UX do Ecossistema (26 Ferramentas Reativas)`

- `[x]` **12.1 Correções P0, Helpers Puros & Sanitização de Copy** *(Issue `#62` / PR `#72`)*
  - `[x]` `12.1.1` Extração de helpers puros de sanitização, deep-links legados e formatação (`web/js/ui-formatters.js`), testes unitários diretos e remoção de rótulos internos/técnicos voltados ao cidadão.
- `[x]` **12.2 Shell Ecossistema, Hub 26 Ferramentas & Motor Reativo** *(Issue `#63` / PR `#73`)*
  - `[x]` `12.2.1` Alinhamento do shell ao padrão `ecobr-kit` (`direitos-br`/`saude-br`): Hub com 5 categorias balanceadas (`5/5/5/6/5`), atalhos de triagem, `panel-enhancer.js`, `.split-grid`, `report-core` toolbar e alvos de toque `≥36px`.
- `[x]` **12.3 Migração Reativa Cat 1 & Cat 2 (10 Módulos)** *(Issue `#64` / PR `#74`)*
  - `[x]` `12.3.1` Migração de `raio-x`, `terra-itr`, `zarc`, `delta-t-clima`, `calendario-campo`, `funrural`, `reforma-rural`, `irpf-lcdpr`, `pf-vs-pj-rural` e `contratos-agrarios` com resultados ao vivo e preservação `#s=`.
- `[x]` **12.4 Split Garantia-Safra & Migração Reativa Cat 3 (5 Módulos)** *(Issue `#65` / PR `#75`)*
  - `[x]` `12.4.1` Extração de `/garantia-safra/` com handoff de `/credito-safra/` e migração de `renegociacao-credito`, `pgpm-pgpaf` e `compras-publicas`.
- `[x]` **12.5 Split Canivete Agronômico (4 Módulos) & Migração Cat 4 (6 Módulos)** *(Issue `#66` / PR `#76`)*
  - `[x]` `12.5.1` Split de `/campo-util/` em 4 ferramentas focadas (`calagem`, `semeadura`, `calibracao-pulverizador`, `medidas-agrarias`) mantendo `/campo-util/` como página de compatibilidade, além de `romaneio-graos` e `energia-irrigacao`.
- `[x]` **12.6 Split Pecuária (Corte/Leite) & Migração Cat 5 (5 Módulos)** *(Issue `#67` / PR `#77`)*
  - `[x]` `12.6.1` Split de `/pecuaria/` em Lotação & ITR + `boi-gordo` + `pecuaria-leite`, além de `segurado-especial` (`tel:135`) e `trabalho-rural`.
- `[x]` **12.7 Build Estático 26 Rotas + Compat `/campo-util/`, OG Cards & Bump `v0.7.0`** *(Issue `#68` / PR `#78`)*
  - `[x]` `12.7.1` Remoção de `fallbackPanel`, ativação das 26 rotas SEO + rota compatível `/campo-util/` (`noindex, follow`), 27 OG cards `1200×630`, `sitemap.xml`, `404.html`, `sw.js`, `llms*.txt`, `README.md` e bump `v0.7.0`.

### Release 9 — `M9: v0.7.1 — Polimento UX Pós-v0.7.0 & Sincronização Ecossistema`

- `[ ]` **13.1 Tabelas Responsivas, Classes Utilitárias & A11y Fina** *(Issue `#69`)*
- `[ ]` **13.2 Paridade Fina de Formatação PT-BR, Validações & WebMCP** *(Issue `#70`)*
- `[ ]` **13.3 Sincronização `ecobr-kit` (`v0.2.11`), Hub Central & Cross-links** *(Issue `#71`)*


