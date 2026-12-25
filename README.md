# `campo-br`

<!-- mcp-name: io.github.vstiago/campo-br -->

> **Ferramentas determinísticas, gratuitas, 100% offline-first (PWA), Zero-PII e servidor MCP (`readOnlyHint=True`) para o produtor rural brasileiro — da agricultura familiar ao médio produtor, além de técnicos de extensão rural (ATER) e contadores do campo.**

> **AVISO INFORMATIVO E DE ESCOPO:**
> Ferramenta aberta de caráter **informativo e educacional**, baseada em legislação federal vigente e dados públicos oficiais compilados. Os resultados **não substituem** orientação de engenheiro agrônomo (nem Receita Agronômica ou laudo PROAGRO), contador rural, assistência técnica/extensão rural (EMATER/ATER) ou análise de instituição financeira. Em emergências climáticas ou desastres, acione a **Defesa Civil (199)**, **Bombeiros (193)** ou **SAMU (192)**.

- **Status atual:** `Fase 0` — repositório criado, WBS detalhada e issues abertas no GitHub (`v0.1.0` em planejamento/execução).
- **Árvore de Trabalho (WBS):** [docs/WBS.md](docs/WBS.md)
- **Issues & Milestones:** [github.com/vstiago/campo-br/issues](https://github.com/vstiago/campo-br/issues)
- **Licença:** MIT

---

## Tese do Projeto

**Compilar legislação rural complexa e dados públicos oficiais brasileiros uma única vez → executar de forma determinística, gratuita, 100% offline-first no navegador (PWA), Zero-PII e via servidor MCP (`uvx campo-br serve`) + CLI.**

No campo brasileiro, **offline-first** é necessidade operacional (conectividade móvel instável ou ausente). O `campo-br` combina um índice nacional ultraleve dos **5.573 municípios IBGE** com **27 shards estaduais do ZARC** verificados por SHA-256 (`< 350 KB/UF`), permitindo consultar janelas de plantio, crédito rural, risco climático e decisões tributárias diretamente no celular sem sinal de internet.

---

## Escopo do MVP (`v0.1.0`) — 6 Módulos

| # | Rota / Slug | Módulo | Dor Real & Principais Normas/Fontes |
|---|---|---|---|
| 1 | `/raio-x/` | **Raio-X do Produtor 60s** | Diagnóstico unificado em 1 tela que converte hectares → **Módulos Fiscais**, resolve bioma/SUDENE e adapta a trilha entre **Agricultura Familiar** e **Médio/Empresarial**. |
| 2 | `/zarc/` | **ZARC 2026/27 + Risco & Seca** | Calendário de 36 decêndios por Município × Cultura × Solo (**AD1–AD6**) × Ciclo (`20/30/40%`) + decretos **S2iD/DOU** de estiagem e projeções **AdaptaBrasil 2030/2050** (reuso `atlas-risco-br`). |
| 3 | `/funrural/` | **FUNRURAL 2027 (Folha × Receita)** | Decisão irretratável de janeiro (até `19/02/2027`) no ano híbrido: jan–fev (`1,63%` PF / `2,23%` PJ) → mar–dez (`1,76%` PF / `2,41%` PJ prov., `LC 239/2026`), sazonalidade de venda e SENAR `0,20%` mantido na folha PF. |
| 4 | `/reforma-rural/` | **Reforma Tributária 2027 no Campo** | Corte de **R$ 3,6M/ano** (`LC 214/2025`, arts. 164–168), status do **CNPJ técnico** / CBS `10,4%` + IBS `0,1%` (`01/03/2027`, acordo STF `21/12/2026`), **crédito presumido** (`CP = VO × C / (1 + C)`) e opção voluntária B2B/cooperativa. |
| 5 | `/credito-safra/` | **Plano Safra 26/27 + PROAGRO & Garantia-Safra** | Enquadramento e simulação SAC/Price (**PRONAF**, **PRONAMP** `9%`, **Empresarial** `8%–12,5%`, desconto sustentável CAR até `-1,0 p.p.`), checklist **PROAGRO** (`Res. CMN 5.315/2026`) e **Garantia-Safra** (gatilho de perda **40%**, `Lei 15.236/2025`, R$ 24 → R$ 1.200). |
| 6 | `/terra-itr/` | **Terra, ITR, Módulos Fiscais & CAR** | Módulo Fiscal (5.573 municípios INCRA), % de **Reserva Legal** por bioma (`80%/35%/20%` + art. 67 `Lei 12.651/2012`), imunidade de **Pequena Gleba** (`30/50/100 ha`) e calculadora exata de **ITR** (`Lei 9.393/1996`). |

### Trilhas Adaptativas de Navegação
- **Trilha Agricultura Familiar** (`≤ 4 MF` e `RBA ≤ R$ 500 mil`): PRONAF, Garantia-Safra, ZARC + PROAGRO Mais, Pequena Gleba ITR e Reserva Legal (art. 67).
- **Trilha Médio / Empresarial** (`> 4 MF` ou `RBA > R$ 500 mil`): FUNRURAL 2027, Reforma Tributária (LC 214), PRONAMP / Plano Safra Empresarial, ZARC + PROAGRO e ITR.
- **Modo Técnico (ATER / Contador Rural):** acesso direto aos 6 módulos, relatório A4 imprimível, compartilhamento `#s=` + QR Code offline e servidor MCP (`uvx campo-br serve`).

---

## Arquitetura & Garantias Inegociáveis

- **Offline-first & Zero-CDN:** PWA em Vanilla JS ES Modules auditado via `ecobr-kit` (`CSP script-src 'self'`, `cachePrefix: "campo-br-"`).
  - **Índice municipal único no precache:** `municipios-agro.json.gz` (`~150–180 KB`, 5.573 municípios IBGE).
  - **ZARC particionado por UF sob demanda:** 27 arquivos `zarc-<UF>.json.gz` (`~30–350 KB/UF`) com verificação **SHA-256** (`SubtleCrypto`), `DecompressionStream('gzip')` e persistência na Cache API — **sem DuckDB-Wasm**.
  - **Codificação compacta:** 36 decêndios em string fixa de 36 dígitos (`0/2/3/4`) + dicionários de culturas, solos (AD1–AD6), ciclos e portarias MAPA.
- **Matemática exata e determinística:** `Decimal` (`ROUND_HALF_UP`) em Python e `BigInt` em JS (`ecobr-kit/decimal-math.js`), com paridade testada em CI e citações legais explícitas.
- **Zero-PII by design (LGPD):** Pydantic v2 com `extra="forbid"` e `pii-guard.js`; nunca aceita `CPF`, `CNPJ`, código de `CAR`, `CCIR`, `NIRF`/`CIB`, `CAF`/`DAP`, matrícula de imóvel ou coordenadas exatas de propriedade privada. Consultas climáticas ao vivo (opcionais) usam exclusivamente o **centróide IBGE** do município.
- **Reuso sem duplicação no ecossistema:**
  - Consome `national-core.zip` (release `data-v*`) do [`vstiago/atlas-risco-br`](https://github.com/vstiago/atlas-risco-br) no ETL mensal para projetar apenas centróides, AdaptaBrasil seca 2030/2050 e histórico S2iD/DOU de estiagem/excesso hídrico; na web, leitura same-origin opcional de `/atlas-risco-br/data/live_national.json` (3h).
  - Mantém fronteira limpa com [`vstiago/direitos-br`](https://github.com/vstiago/direitos-br) (que preserva seus 57 tools MCP intactos, com cross-links previstos pós-publicação na `WBS 5.2`).
- **Identidade visual prevista (`ecobr-kit`):** paleta terra/âmbar quente (`#8a5a12` light / `#f0b857` dark), `navLabel: "Campo"`.

---

## Roadmap

- **`v0.1.0` (MVP Virada 2027 & Safra 2026/27):** Fundação, TOML, ETL Municipal/ZARC, 6 módulos determinísticos, CLI (`click`), Servidor MCP v2 (`stdio`, read-only), PWA offline-first, QA/Paridade, Release GitHub Pages + PyPI + MCP Registry e integração pós-publicação com o ecossistema.
- **`Normativa 2027-01 / 2027-03`:** Consolidação de atos definitivos (IN RFB FUNRURAL `LC 239/2026`, referendo STF CBS/IBS/CNPJ técnico `01/03/2027`, Decreto Salário Mínimo 2027).
- **`v0.2.0`:** IRPF Atividade Rural (Real vs. 20%) & LCDPR (`R$ 4,8M`), Calendário Rural 2027 (`.ics`), Segurado Especial INSS & Trabalho Rural (`Lei 5.889/1973`), Radar PNCP/Contrata+Brasil (**PNAE 30% + PAA**), VTN (RFB) e SISSER/PSR agregado (MAPA).
- **`v0.3.0`:** Cultivares limpas via relatórios **SISZARC** (evitando o CSV cartesiano de 1,42 GB do CKAN), **PGPM/PGPAF** via Portarias do DOU (MIT-safe) e avaliação regulatória **AGROFIT**.

---

## English Summary

**`campo-br`** is a planned **MIT-licensed, deterministic, 100% offline-first (PWA), Zero-PII civic-tech engine and read-only MCP server** for Brazilian rural producers (family farmers to mid-sized farms), rural extension agents (ATER), and rural accountants — part of **[Ecossistema Aberto BR (`vstiago`)](https://github.com/vstiago)**.

- **MVP `v0.1.0` (6 modules):** `raio-x` (60s farm diagnostic by IBGE municipality & fiscal modules), `zarc` (2026/27 risk zoning in 27 SHA-256 `.json.gz` state shards + S2iD drought history + AdaptaBrasil 2030/2050), `funrural` (2027 hybrid-rate payroll vs. revenue comparator), `reforma-rural` (LC 214/2025 R$ 3.6M threshold, STF March 2027 schedule, presumed credit), `credito-safra` (Plano Safra 2026/27 PRONAF/PRONAMP/Corporate + PROAGRO + Garantia-Safra 40% trigger), and `terra-itr` (INCRA fiscal modules, Forest Code legal reserve, ITR).
- **Architecture:** Python `>=3.12` (`Decimal`, Pydantic v2 `extra="forbid"`, `click`, `mcp>=2.3.0` `readOnlyHint=True`) paired with Vanilla JS ES Modules (`BigInt`, `SubtleCrypto` SHA-256, `DecompressionStream`), Zero-CDN audited via `ecobr-kit`, and lightweight build-time reuse of `atlas-risco-br`.
- **Planning & Tracking:** See [docs/WBS.md](docs/WBS.md) and [GitHub Issues](https://github.com/vstiago/campo-br/issues).
