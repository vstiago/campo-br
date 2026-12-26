# ADR-002: Avaliação Técnica e Jurídica do Dataset AGROFIT (`Lei nº 14.785/2023`)

- **Status:** Aceito (Decisão de Escopo e Conformidade)
- **Data:** 2026-12-26
- **Milestone:** M4 (`v0.3.0`) — WBS `8.1.3`
- **Referências:**
  - Dataset CKAN MAPA: `sistema-de-agrotoxicos-fitossanitarios-agrofit`
  - Recurso principal: `agrofitprodutosformulados.csv` (**400,56 MB**, delimitador `;`, licença **CC-BY MAPA**)
  - Base legal: `Lei nº 14.785/2023` (Lei dos Agrotóxicos / Produtos Fitossanitários)

---

## 1. Contexto e Amostragem Técnica Real

O arquivo `agrofitprodutosformulados.csv` publicado no portal de Dados Abertos do MAPA possui **400,56 MB** em texto plano delimitado por ponto e vírgula (`;`). A inspeção do cabeçalho via **HTTP Range `0–4095`** (sem download integral do dump) confirmou exatamente **15 colunas**:

1. `NR_REGISTRO`
2. `MARCA_COMERCIAL`
3. `FORMULACAO`
4. `INGREDIENTE_ATIVO`
5. `TITULAR_DE_REGISTRO`
6. `CLASSE`
7. `MODO_DE_ACAO`
8. `CULTURA`
9. `PRAGA_NOME_CIENTIFICO`
10. `PRAGA_NOME_COMUM`
11. `EMPRESA_PAIS_TIPO`
12. `CLASSE_TOXICOLOGICA`
13. `CLASSE_AMBIENTAL`
14. `ORGANICOS`
15. `SITUACAO`

### Prova técnica de escopo do dataset

Nenhuma das 15 colunas contém dados de aplicação agronômica ou receituário:

- **Ausente:** dose / taxa de aplicação por hectare (`DOSE`, `POSOLOGIA`)
- **Ausente:** intervalo de segurança / período de carência (`CARENCIA`, `INTERVALO_SEGURANCA`)
- **Ausente:** texto de bula ou recomendações de uso (`BULA`, `RECOMENDACAO`, `MISTURA`)
- **Ausente:** modelo ou autorização de Receita Agronômica (`RECEITA`)

A validação automatizada dessa invariante é garantida por [`scripts/etl_agrofit_audit.py`](../scripts/etl_agrofit_audit.py), que opera com allowlist estrita das 15 colunas regulatórias acima e **falha fechado** se qualquer coluna proibida aparecer em futuras revisões do dataset.

---

## 2. Análise Jurídica (`Lei nº 14.785/2023`)

A **Lei nº 14.785/2023** mantém a obrigatoriedade estrita de **Receita Agronômica** emitida por profissional legalmente habilitado (ex.: engenheiro agrônomo, engenheiro florestal ou técnico agrícola dentro de suas atribuições legais) para aquisição e uso de produtos fitossanitários.

### Matriz de Decisão Arquitetural

| Categoria | Status | Escopo |
|---|---|---|
| Consulta regulatória passiva | **Permitido (sob disclaimer)** | Situação do registro (`SITUACAO`), número de registro (`NR_REGISTRO`), titular (`TITULAR_DE_REGISTRO`), ingrediente ativo (`INGREDIENTE_ATIVO`), formulação (`FORMULACAO`), classe agronômica (`CLASSE`), modo de ação (`MODO_DE_ACAO`), classe toxicológica (`CLASSE_TOXICOLOGICA`), classe ambiental (`CLASSE_AMBIENTAL`), marcação de uso em orgânicos (`ORGANICOS`), cultura e alvo biológico (`CULTURA`, `PRAGA_NOME_CIENTIFICO`, `PRAGA_NOME_COMUM`). |
| Recomendação prescritiva | **Proibido** | Qualquer sugestão de "melhor produto", ranqueamento de eficácia, indicação de compra ou filtro prescritivo substituindo diagnóstico de campo. |
| Dose, mistura ou carência | **Proibido** | Qualquer cálculo de dose/ha, calda, mistura em tanque, intervalo de reentrada ou período de carência. |
| Receita agronômica | **Proibido** | Geração, preenchimento ou simulação de receituário agronômico. |

Todo eventual módulo futuro que exponha consulta regulatória ao AGROFIT deve exibir disclaimer explícito indicando que a consulta é meramente cadastral/informativa e **não substitui engenheiro agrônomo, receita agronômica obrigatória nem órgão estadual de defesa agropecuária**.

---

## 3. Análise de Empacotamento e Distribuição

- O CSV bruto de **400,56 MB** **não será commitado no Git** nem incluído no **wheel** do `campo-br` (que preserva dependências runtime enxutas: `pydantic`, `mcp`, `click` e tamanho compacto).
- Tampouco deve ser carregado integralmente em cliente PWA no navegador.
- Uma eventual integração futura (ex.: **`v0.4+`**) exigirá:
  1. Pipeline ETL em extra opcional (`[etl]`) com auditoria prévia via `scripts/etl_agrofit_audit.py`.
  2. Agregação ou sharding compactado por `CULTURA` (`.json.gz` com manifesto SHA-256 verificado antes de descompressão).
  3. Reafirmação das travas de não prescrição e ausência de colunas proibidas.

---

## 4. Decisão

1. **Não** embarcar o CSV bruto `agrofitprodutosformulados.csv` no `v0.3.0`.
2. Adotar a **allowlist estrita de 15 colunas regulatórias** e bloquear automaticamente qualquer coluna de dose, posologia, recomendação, carência, receita ou intervalo de segurança através de `scripts/etl_agrofit_audit.py`.
3. Manter qualquer integração de consulta regulatória do AGROFIT para uma fase futura (`v0.4+`) condicionada a sharding enxuto e revisão contínua sob a `Lei nº 14.785/2023`.
