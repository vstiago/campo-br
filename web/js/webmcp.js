/**
 * Integração WebMCP (`navigator.modelContext`) expondo ferramentas somente-leitura
 * e livres de dados pessoais/fundiários no navegador.
 */

import { registerWebMcpToolsBatchAsync } from "../vendor/ecobr/webmcp-core.js";
import {
  loadPncpShardForUf,
  loadSisserResumo,
  loadVtnReferencia,
  loadZarcShardForUf,
} from "./catalogs.js";
import { gerarCalendarioCampo } from "./calendario-campo.js";
import { UNIDADES_AREA, UNIDADES_MASSA, calcularCampoUtil } from "./campo-util.js";
import { analisarContratoAgrario } from "./contratos-agrarios.js";
import { calcularCreditoSafra } from "./credito-safra.js";
import { calcularDeltaTClima } from "./delta-t-clima.js";
import { calcularEnergiaIrrigacao } from "./energia-irrigacao.js";
import { calcularFunrural } from "./funrural.js";
import { calcularIrpfLcdpr } from "./irpf-lcdpr.js";
import { normalizeText } from "./money.js";
import { calcularPecuaria } from "./pecuaria.js";
import { compararPfVsPjRural } from "./pf-vs-pj-rural.js";
import { assertNoRuralPii } from "./pii.js";
import { simularPgpmPgpaf } from "./pgpm-pgpaf.js";
import { simularPnaePaa } from "./pnae-paa.js";
import { calcularRaioX } from "./raio-x.js";
import { calcularReformaRural } from "./reforma-rural.js";
import { avaliarRenegociacaoCredito } from "./renegociacao-credito.js";
import { conferirRomaneioGraos } from "./romaneio-graos.js";
import { avaliarSeguradoEspecial } from "./segurado-especial.js";
import { calcularTerraItr } from "./terra-itr.js";
import { calcularTrabalhoRural } from "./trabalho-rural.js";
import { consultarZarcOffline } from "./zarc.js";

function guardRuralPii(args) {
  assertNoRuralPii(args, "Solicitação bloqueada pela política de privacidade");
}

function getMuniOrThrow(byCode, rawCode) {
  const code = Math.trunc(Number(rawCode));
  const muni = byCode.get(code);
  if (!muni) {
    throw new Error(`Município IBGE não encontrado: ${rawCode}.`);
  }
  return muni;
}

export async function registerCampoWebMcpTools(paramsPayload, muniCatalog) {
  const byCode = muniCatalog.byCode;
  const tools = [
    {
      name: "calcular_terra_itr",
      description: "Calcula módulos fiscais, porte fundiário, Reserva Legal, pequena gleba e ITR (sem cadastro).",
      inputSchema: {
        type: "object",
        properties: {
          code_muni: { type: "integer" },
          area_total_ha: { type: "string" },
          area_app_rl_protegida_ha: { type: "string" },
          area_utilizada_ha: { type: "string" },
          vtn_total_brl: { type: "string" },
          possui_outro_imovel: { type: "boolean" },
          versao_parametros: { type: "string" },
        },
        required: ["code_muni", "area_total_ha"],
        additionalProperties: false,
      },
      execute: async (args) => {
        guardRuralPii(args);
        const muni = getMuniOrThrow(byCode, args.code_muni);
        return calcularTerraItr(args, muni, paramsPayload, args.versao_parametros || null);
      },
    },
    {
      name: "calcular_funrural",
      description: "Compara FUNRURAL comercialização vs. folha (ano híbrido 2027, SENAR e prazo irretratável).",
      inputSchema: {
        type: "object",
        properties: {
          perfil: { type: "string", enum: ["pf_contribuinte_individual", "pj_rural", "segurado_especial"] },
          ano_referencia: { type: "integer", enum: [2026, 2027] },
          receita_bruta_anual_brl: { type: "string" },
          folha_salarial_anual_brl: { type: "string" },
          percentual_receita_jan_fev_pct: { type: "string" },
          versao_parametros: { type: "string" },
        },
        required: ["receita_bruta_anual_brl"],
        additionalProperties: false,
      },
      execute: async (args) => {
        guardRuralPii(args);
        return calcularFunrural(args, paramsPayload, args.versao_parametros || null);
      },
    },
    {
      name: "calcular_reforma_rural",
      description: "Enquadramento LC 214/2025 (corte R$ 3,6M), dispensa CNPJ PF e crédito presumido art. 168.",
      inputSchema: {
        type: "object",
        properties: {
          tipo_pessoa: { type: "string", enum: ["pf", "pj"] },
          receita_bruta_anual_brl: { type: "string" },
          produtor_integrado: { type: "boolean" },
          optar_regime_regular: { type: "boolean" },
          regime_produto: { type: "string", enum: ["padrao", "redutor_60", "cesta_basica_zero"] },
          percentual_vendas_b2b_coop_pct: { type: "string" },
          insumos_tributados_anual_brl: { type: "string" },
          credito_presumido_c_pct: { type: "string" },
          valor_operacao_credito_presumido_brl: { type: "string" },
          versao_parametros: { type: "string" },
        },
        required: ["receita_bruta_anual_brl"],
        additionalProperties: false,
      },
      execute: async (args) => {
        guardRuralPii(args);
        return calcularReformaRural(args, paramsPayload, args.versao_parametros || null);
      },
    },
    {
      name: "calcular_credito_safra",
      description: "Enquadramento Plano Safra 2026/27 (PRONAF/PRONAMP/Empresarial), SAC/Price, PROAGRO e Garantia-Safra.",
      inputSchema: {
        type: "object",
        properties: {
          code_muni: { type: "integer" },
          area_total_ha: { type: "string" },
          renda_bruta_anual_brl: { type: "string" },
          pct_renda_agropecuaria: { type: "string" },
          possui_caf_ativo: { type: "boolean" },
          possui_car_validado: { type: "boolean" },
          adota_praticas_sustentaveis: { type: "boolean" },
          valor_financiado_brl: { type: "string" },
          prazo_total_meses: { type: "integer" },
          carencia_meses: { type: "integer" },
          sistema_amortizacao: { type: "string", enum: ["sac", "price"] },
          juros_na_carencia: { type: "string", enum: ["pagar", "capitalizar"] },
          versao_parametros: { type: "string" },
        },
        required: ["code_muni", "area_total_ha", "renda_bruta_anual_brl", "valor_financiado_brl"],
        additionalProperties: false,
      },
      execute: async (args) => {
        guardRuralPii(args);
        const muni = getMuniOrThrow(byCode, args.code_muni);
        return calcularCreditoSafra(args, muni, paramsPayload, args.versao_parametros || null);
      },
    },
    {
      name: "consultar_zarc_offline",
      description: "Consulta janelas ZARC 2026/27 (36 decêndios e solos AD1-AD6) e histórico climático S2iD/DOU.",
      inputSchema: {
        type: "object",
        properties: {
          code_muni: { type: "integer" },
          cultura: { type: "string" },
          solo: { type: "string" },
          safra: { type: "string" },
        },
        required: ["code_muni"],
        additionalProperties: false,
      },
      execute: async (args) => {
        guardRuralPii(args);
        const muni = getMuniOrThrow(byCode, args.code_muni);
        const shard = await loadZarcShardForUf(muni.uf);
        return consultarZarcOffline(muni, shard, args);
      },
    },
    {
      name: "raio_x_produtor_rural",
      description: "Orquestrador Raio-X do Produtor Rural: consolida os 5 módulos, trilha recomendada e alertas.",
      inputSchema: {
        type: "object",
        properties: {
          code_muni: { type: "integer" },
          area_total_ha: { type: "string" },
          receita_bruta_anual_brl: { type: "string" },
          perfil_produtor: { type: "string", enum: ["pf_familiar_caf", "pf_produtor", "pj_rural"] },
          folha_salarial_anual_brl: { type: "string" },
          cultura_principal: { type: "string" },
          solo: { type: "string" },
          versao_parametros: { type: "string" },
        },
        required: ["code_muni", "area_total_ha", "receita_bruta_anual_brl"],
        additionalProperties: false,
      },
      execute: async (args) => {
        guardRuralPii(args);
        const muni = getMuniOrThrow(byCode, args.code_muni);
        let shard = null;
        if (args.cultura_principal) {
          try {
            shard = await loadZarcShardForUf(muni.uf);
          } catch {
            shard = null;
          }
        }
        return calcularRaioX(args, muni, paramsPayload, shard, {
          versionOrDate: args.versao_parametros || null,
        });
      },
    },
    {
      name: "simular_irpf_lcdpr",
      description: "Compara IRPF Rural (Resultado Real vs. Arbitramento 20%), redução Lei 15.270/2025 e obrigatoriedade de LCDPR (sem cadastro).",
      inputSchema: {
        type: "object",
        properties: {
          receita_bruta_anual: { type: "string" },
          despesas_custeio_investimento: { type: "string" },
          prejuizo_acumulado_anterior: { type: "string" },
          outras_rendas_tributaveis_anuais: { type: "string" },
          exploracao_em_parceria_ou_condominio: { type: "boolean" },
          percentual_participacao_pct: { type: "string" },
          versao_normativa: { type: "string", enum: ["2026-12", "2027-01"] },
        },
        required: ["receita_bruta_anual", "despesas_custeio_investimento"],
        additionalProperties: false,
      },
      execute: async (args) => {
        guardRuralPii(args);
        return calcularIrpfLcdpr(args, paramsPayload, args.versao_normativa || null);
      },
    },
    {
      name: "gerar_calendario_campo",
      description: "Gera calendário rural offline com arquivo .ics RFC 5545 (FUNRURAL, CBS, IRPF/LCDPR, Plano Safra, DITR, CCIR, Garantia-Safra e eSocial).",
      inputSchema: {
        type: "object",
        properties: {
          ano_calendario: { type: "integer", enum: [2026, 2027] },
          perfil_produtor: { type: "string", enum: ["segurado_especial", "pf_contribuinte", "pj_rural"] },
          receita_bruta_anual: { type: "string" },
          possui_empregados: { type: "boolean" },
          participa_garantia_safra: { type: "boolean" },
          uf: { type: "string" },
          dias_antecedencia: { type: "integer", minimum: 0, maximum: 60 },
          incluir_vespera: { type: "boolean" },
          versao_normativa: { type: "string", enum: ["2026-12", "2027-01"] },
        },
        additionalProperties: false,
      },
      execute: async (args) => {
        guardRuralPii(args);
        return gerarCalendarioCampo(args, paramsPayload, args.versao_normativa || null);
      },
    },
    {
      name: "avaliar_segurado_especial",
      description:
        "Avalia enquadramento como Segurado Especial (até 4 MF exatos, 120 pessoas-dia, 120 dias urbanos) e aposentadoria por idade rural (sem cadastro).",
      inputSchema: {
        type: "object",
        properties: {
          codigo_ibge: { type: "string", pattern: "^\\d{7}$" },
          area_total_ha: { type: "string" },
          pessoas_dia_eventual_ano: { type: "integer", minimum: 0, maximum: 3650 },
          possui_empregado_permanente: { type: "boolean" },
          dias_atividade_urbana_ano: { type: "integer", minimum: 0, maximum: 365 },
          possui_cnpj_ou_empresa: { type: "boolean" },
          outra_fonte_renda_descaracterizante: { type: "boolean" },
          sexo: { type: "string", enum: ["M", "F"] },
          idade_anos: { type: "integer", minimum: 16, maximum: 120 },
          anos_atividade_rural: { type: "integer", minimum: 0, maximum: 100 },
          possui_caf_ativa: { type: "boolean" },
          versao_normativa: { type: "string", enum: ["2026-12", "2027-01"] },
        },
        required: [
          "codigo_ibge",
          "area_total_ha",
          "pessoas_dia_eventual_ano",
          "dias_atividade_urbana_ano",
          "sexo",
          "idade_anos",
          "anos_atividade_rural",
        ],
        additionalProperties: false,
      },
      execute: async (args) => {
        guardRuralPii(args);
        if (typeof args.codigo_ibge !== "string" || !/^\d{7}$/.test(args.codigo_ibge)) {
          throw new Error("Código IBGE inválido. Informe exatamente 7 dígitos numéricos.");
        }
        const muni = getMuniOrThrow(byCode, args.codigo_ibge);
        return avaliarSeguradoEspecial(args, muni, paramsPayload, args.versao_normativa || null);
      },
    },
    {
      name: "calcular_trabalho_rural",
      description:
        "Calcula adicional noturno rural de 25% (hora cheia 60 min), descontos in natura sobre o salário mínimo e estimativa de contrato de safra (sem cadastro).",
      inputSchema: {
        type: "object",
        properties: {
          tipo_atividade: { type: "string", enum: ["lavoura", "pecuaria"] },
          salario_base_mensal: { type: "string" },
          horas_noturnas_mes: { type: "string" },
          divisor_horas_mes: { type: "integer", minimum: 100, maximum: 300 },
          contrato_safra: { type: "boolean" },
          meses_safra: { type: "integer", minimum: 0, maximum: 24 },
          desconto_moradia_pct: { type: "string" },
          desconto_alimentacao_pct: { type: "string" },
          versao_normativa: { type: "string", enum: ["2026-12", "2027-01"] },
        },
        required: ["tipo_atividade", "salario_base_mensal"],
        additionalProperties: false,
      },
      execute: async (args) => {
        guardRuralPii(args);
        return calcularTrabalhoRural(args, paramsPayload, args.versao_normativa || null);
      },
    },
    {
      name: "simular_pnae_paa",
      description:
        "Simula cota mínima PNAE (45% pela Lei nº 15.226/2025), teto de venda por CAF/entidades executoras, acréscimo de +30% para orgânicos, referência PAA CDS e radar PNCP rural offline.",
      inputSchema: {
        type: "object",
        properties: {
          perfil_fornecedor: { type: "string", enum: ["individual", "grupo_informal", "grupo_formal"] },
          numero_agricultores_caf: { type: "integer", minimum: 1, maximum: 10000 },
          num_entidades_executoras: { type: "integer", minimum: 1, maximum: 100 },
          recurso_federal_entidade_anual: { type: "string" },
          preco_convencional_kg: { type: "string" },
          producao_organica_agroecologica: { type: "boolean" },
          uf: { type: "string" },
          codigo_ibge: { type: "string" },
          versao_normativa: { type: "string", enum: ["2026-12", "2027-01"] },
        },
        required: [],
        additionalProperties: false,
      },
      execute: async (args) => {
        guardRuralPii(args);
        const uf = String(args.uf || "MG").trim().toUpperCase();
        let pncpCtx = null;
        try {
          const loaded = await loadPncpShardForUf(uf);
          pncpCtx = {
            status: loaded.manifest.status,
            gerado_em: loaded.manifest.gerado_em,
            editais: args.codigo_ibge
              ? loaded.editais.filter((e) => e.codigo_ibge === String(args.codigo_ibge))
              : loaded.editais,
            total_uf: loaded.total_uf,
          };
        } catch {
          pncpCtx = null;
        }
        return simularPnaePaa(args, paramsPayload, args.versao_normativa || null, pncpCtx);
      },
    },
    {
      name: "consultar_vtn_municipio",
      description:
        "Consulta offline a referência fiscal de VTN/ITR (R$/ha nas 6 aptidões da Receita Federal) para um município IBGE. Não representa laudo de mercado.",
      inputSchema: {
        type: "object",
        properties: {
          code_muni: { type: "integer", minimum: 1000000, maximum: 9999999 },
        },
        required: ["code_muni"],
        additionalProperties: false,
      },
      execute: async (args) => {
        guardRuralPii(args);
        const muni = getMuniOrThrow(byCode, args.code_muni);
        const { manifest, data } = await loadVtnReferencia();
        const ref = data[String(muni.code_muni)] || null;
        return {
          status: ref ? "ok" : manifest.status,
          gerado_em: manifest.gerado_em,
          fonte: manifest.fonte,
          referencia: ref,
          aviso_vtn:
            "Referência fiscal de VTN informada à Receita Federal para o ITR — não representa avaliação de mercado ou laudo agronômico.",
        };
      },
    },
    {
      name: "consultar_sisser_municipio",
      description:
        "Consulta offline séries agregadas anônimas do Seguro Rural (SISSER/PSR, CC-BY) por município IBGE e cultura opcional.",
      inputSchema: {
        type: "object",
        properties: {
          code_muni: { type: "integer", minimum: 1000000, maximum: 9999999 },
          cultura: { type: "string" },
        },
        required: ["code_muni"],
        additionalProperties: false,
      },
      execute: async (args) => {
        guardRuralPii(args);
        const muni = getMuniOrThrow(byCode, args.code_muni);
        const { manifest, data } = await loadSisserResumo();
        const rawRows = Array.isArray(data[String(muni.code_muni)]) ? data[String(muni.code_muni)] : [];
        const allRows = rawRows.map((r) => ({
          codigo_ibge: String(muni.code_muni),
          uf: muni.uf,
          municipio: muni.name,
          cultura: r.cultura,
          apolices_count: r.apolices_count,
          area_total_ha: r.area_total_ha,
          premio_total_brl: r.premio_total_brl,
          premio_medio_ha_brl: r.premio_medio_ha_brl ?? null,
          subvencao_total_brl: r.subvencao_total_brl,
          subvencao_media_pct: r.subvencao_media_pct ?? null,
          indenizacao_total_brl: r.indenizacao_total_brl ?? "0.00",
          sinistralidade_pct: r.sinistralidade_pct ?? null,
          anos_referencia: Array.isArray(r.anos_referencia) ? r.anos_referencia : [],
          fonte: r.fonte ?? manifest.fonte,
        }));
        const cultFilter = args.cultura ? normalizeText(String(args.cultura)) : "";
        const rows = cultFilter
          ? allRows.filter((r) => normalizeText(String(r.cultura || "")).includes(cultFilter))
          : allRows;
        return {
          status: manifest.status,
          gerado_em: manifest.gerado_em,
          fonte: manifest.fonte,
          total: rows.length,
          series: rows,
        };
      },
    },
    {
      name: "simular_pgpm_pgpaf",
      description:
        "Simula desconto PGPAF (Portaria SAF/MDA nº 380/2026, tetos R$ 5.000 custeio / R$ 2.000 investimento, ordem Proagro Mais -> adimplência -> PGPAF, cesta de 4 produtos) e compara preço recebido vs. mínimo PGPM (Portarias MAPA nº 934/2026 e nº 895/2026).",
      inputSchema: {
        type: "object",
        properties: {
          uf: { type: "string" },
          modalidade: { type: "string", enum: ["custeio", "investimento"] },
          produto_pgpaf: { type: "string" },
          valor_parcela_brl: { type: "string" },
          reducao_proagro_mais_brl: { type: "string" },
          reducao_bonus_adimplencia_brl: { type: "string" },
          bonus_ja_utilizado_ano_brl: { type: "string" },
          participacao_produto_renda_pct: { type: "string" },
          usar_cesta_investimento: { type: "boolean" },
          possui_caf_ativo: { type: "boolean" },
          pagamento_ate_vencimento: { type: "boolean" },
          pessoa_fisica: { type: "boolean" },
          linha_pronaf: {
            type: "string",
            enum: [
              "tradicional", "a", "a_c", "b", "mulher", "jovem", "mais_alimentos",
              "agroecologia", "eco", "agroindustria", "floresta", "cotas_partes",
            ],
          },
          atividade_nao_agropecuaria: { type: "boolean" },
          preco_recebido_pgpaf_brl: { type: "string" },
          produto_pgpm: { type: "string" },
          preco_recebido_pgpm_brl: { type: "string" },
          quantidade_unidades_pgpm: { type: "string" },
          oeste_ba: { type: "boolean" },
        },
        required: ["uf"],
        additionalProperties: false,
      },
      execute: async (args) => {
        guardRuralPii(args);
        return simularPgpmPgpaf(args, paramsPayload);
      },
    },
    {
      name: "analisar_contrato_agrario",
      description:
        "Analisa arrendamento vs. parceria rural (Estatuto da Terra e Dec. 59.566/1966): tetos 20/25/30/40/50/75%, teto arrendamento 15%/30%, prazos mínimos 3/5/7 anos, notificação 6 meses (.ics), risco de falsa parceria e comparativo IRPF (sem cadastro).",
      inputSchema: {
        type: "object",
        properties: {
          tipo_contrato: { type: "string", enum: ["arrendamento", "parceria"] },
          modalidade_parceria: {
            type: "string",
            enum: [
              "terra_nua",
              "terra_preparada",
              "terra_preparada_moradia",
              "conjunto_benfeitorias",
              "maquinas_insumos_cria",
              "pecuaria_ultra_extensiva",
            ],
          },
          cota_parte_pct: { type: "string" },
          atividade_contrato: {
            type: "string",
            enum: [
              "lavoura_temporaria",
              "pecuaria_pequeno_medio_porte",
              "parceria",
              "lavoura_permanente",
              "pecuaria_grande_porte",
              "exploracao_florestal",
            ],
          },
          data_inicio: { type: "string", pattern: "^\\d{4}-\\d{2}-\\d{2}$" },
          data_fim_prevista: { type: "string", pattern: "^\\d{4}-\\d{2}-\\d{2}$" },
          valor_imovel_cadastral_brl: { type: "string" },
          arrendamento_parcial_intensivo: { type: "boolean" },
          valor_arrendamento_anual_brl: { type: "string" },
          receita_anual_brl: { type: "string" },
          despesas_anuais_brl: { type: "string" },
          prejuizo_acumulado_anterior_brl: { type: "string" },
          outras_rendas_tributaveis_anuais_brl: { type: "string" },
          pagamento_fixo_sem_risco: { type: "boolean" },
          partilha_prejuizo_caso_fortuito: { type: "boolean" },
          subordinacao_trabalhista: { type: "boolean" },
          incluir_ics: { type: "boolean" },
          versao_normativa: { type: "string", enum: ["2026-12", "2027-01"] },
        },
        required: ["data_inicio"],
        additionalProperties: false,
      },
      execute: async (args) => {
        guardRuralPii(args);
        return analisarContratoAgrario(args, paramsPayload, args.versao_normativa || null);
      },
    },
    {
      name: "comparar_pf_vs_pj_rural",
      description:
        "Compara PF Rural vs. PJ Lucro Presumido (LC 224/2025) vs. PJ Lucro Real Simplificado: IRPF, FUNRURAL, CBS/IBS 2027, PIS/COFINS 2026, pró-labore/INSS sem dupla contagem, dividendos Lei 15.270/2025 e ponto de equilíbrio (sem cadastro).",
      inputSchema: {
        type: "object",
        properties: {
          receita_bruta_anual_brl: { type: "string" },
          despesas_dedutiveis_anual_brl: { type: "string" },
          folha_salarial_anual_brl: { type: "string" },
          insumos_creditaveis_anual_brl: { type: "string" },
          num_socios: { type: "integer", minimum: 1, maximum: 50 },
          pro_labore_mensal_por_socio_brl: { type: "string" },
          outras_rendas_pf_anuais_brl: { type: "string" },
          prejuizo_acumulado_anterior_brl: { type: "string" },
          regime_produto_reforma: {
            type: "string",
            enum: ["redutor_60", "cesta_basica_zero", "aliquota_padrao"],
          },
          aliquota_media_insumos_pct: { type: "string" },
          aliquota_zero_pis_cofins: { type: "boolean" },
          distribuir_lucros_mensalmente: { type: "boolean" },
          rat_folha_pct: { type: "string" },
          fap: { type: "string" },
          percentual_receita_jan_fev_pct: { type: "string" },
          versao_normativa: { type: "string", enum: ["2026-12", "2027-01"] },
        },
        required: ["receita_bruta_anual_brl"],
        additionalProperties: false,
      },
      execute: async (args) => {
        guardRuralPii(args);
        return compararPfVsPjRural(args, paramsPayload, args.versao_normativa || null);
      },
    },
    {
      name: "avaliar_renegociacao_credito",
      description:
        "Avalia alongamento de crédito rural (MCR 2-6-4 / Súmula 298 STJ), cruza S2iD/DOU offline, simula SAC/Price em BigInt, compara juros contratuais vs. inadimplência ilustrativa e gera checklist documental (sem parecer jurídico nem garantia de deferimento).",
      inputSchema: {
        type: "object",
        properties: {
          code_muni: { type: "integer" },
          saldo_devedor_brl: { type: "string" },
          valor_parcela_vencendo_brl: { type: "string" },
          taxa_contratual_anual_pct: { type: "string" },
          prazo_anos: { type: "integer", minimum: 1, maximum: 30 },
          carencia_anos: { type: "integer", minimum: 0, maximum: 10 },
          sistema_amortizacao: { type: "string", enum: ["sac", "price"] },
          juros_na_carencia: { type: "string", enum: ["pagar", "capitalizar"] },
          dificuldade_comercializacao: { type: "boolean" },
          frustracao_safra: { type: "boolean" },
          ocorrencia_prejudicial: { type: "boolean" },
          capacidade_pagamento_futura: { type: "boolean" },
          data_vencimento_parcela: { type: "string", pattern: "^\\d{4}-\\d{2}-\\d{2}$" },
          data_protocolo_previsto: { type: "string", pattern: "^\\d{4}-\\d{2}-\\d{2}$" },
          protocolo_antes_vencimento: { type: "boolean" },
          taxa_inadimplencia_anual_pct: { type: "string" },
          multa_atraso_pct: { type: "string" },
          vinculado_zarc_proagro: { type: "boolean" },
          versao_parametros: { type: "string", enum: ["2026-12", "2027-01"] },
        },
        required: ["code_muni", "saldo_devedor_brl", "taxa_contratual_anual_pct"],
        additionalProperties: false,
      },
      execute: async (args) => {
        guardRuralPii(args);
        const muni = getMuniOrThrow(byCode, args.code_muni);
        return avaliarRenegociacaoCredito(args, muni, paramsPayload, args.versao_parametros || null);
      },
    },
    {
      name: "conferir_romaneio_graos",
      description:
        "Confere romaneio e desconto de grãos (soja, milho, arroz, feijão e trigo) em aritmética exata BigInt: umidade oficial (Ui-Uf)/(100-Uf), impureza, avariados, cascata vs. linear, quebra técnica mensal e divergência em kg, sacas de 60 kg e R$ (sem substituir laudo MAPA nem pesagem INMETRO).",
      inputSchema: {
        type: "object",
        properties: {
          cultura: { type: "string", enum: ["soja", "milho", "arroz", "feijao", "trigo"] },
          peso_bruto_kg: { type: "string" },
          tara_kg: { type: "string" },
          umidade_pct: { type: "string" },
          impureza_pct: { type: "string" },
          avariados_pct: { type: "string" },
          ardidos_pct: { type: "string" },
          esverdeados_pct: { type: "string" },
          quebrados_pct: { type: "string" },
          modo_desconto: { type: "string", enum: ["cascata", "linear"] },
          ordem_aplicacao: {
            type: "string",
            enum: ["umidade_impureza_avariados", "impureza_umidade_avariados"],
          },
          umidade_base_pct: { type: "string" },
          impureza_base_pct: { type: "string" },
          avariados_base_pct: { type: "string" },
          quebra_tecnica_mensal_pct: { type: "string" },
          meses_armazenagem: { type: "integer", minimum: 0, maximum: 60 },
          preco_saca_brl: { type: "string" },
          peso_liquido_romaneio_kg: { type: "string" },
          competencia: { type: "string", enum: ["2026-12", "2027-01"] },
        },
        required: ["cultura", "peso_bruto_kg", "umidade_pct"],
        additionalProperties: false,
      },
      execute: async (args) => {
        guardRuralPii(args);
        return conferirRomaneioGraos(args, paramsPayload, args.competencia || null);
      },
    },
    {
      name: "calcular_pecuaria",
      description:
        "Calcula lotação zootécnica em UA/ha (Embrapa, 450 kg PV), cabeças ajustadas e lotação mínima do ITR (IN SRF nº 256/2002, dispensa 1000/500/200 ha), impacto no GU/alíquota do ITR, boi gordo (@ = 15 kg carcaça) e leite (base 30 dias/mês) em aritmética exata BigInt. Nunca informe SISBOV, brinco, GTA ou inscrição estadual.",
      inputSchema: {
        type: "object",
        properties: {
          code_muni: { type: "integer", minimum: 1000000, maximum: 9999999 },
          regiao_itr: {
            type: "string",
            enum: ["amazonia_ocidental_pantanal", "amazonia_oriental_semiarido", "demais"],
          },
          area_total_imovel_ha: { type: "string" },
          area_pastagem_ha: { type: "string" },
          area_outras_utilizadas_ha: { type: "string" },
          area_aproveitavel_total_ha: { type: "string" },
          area_tributavel_ha: { type: "string" },
          vtn_total_brl: { type: "string" },
          zona_pecuaria: { type: "string", enum: ["zp1", "zp2", "zp3", "zp4", "zp5"] },
          indice_lotacao_override_cab_ha: { type: "string" },
          touros: { type: "integer", minimum: 0, maximum: 5000000 },
          vacas: { type: "integer", minimum: 0, maximum: 5000000 },
          bois_terminacao: { type: "integer", minimum: 0, maximum: 5000000 },
          novilhos_recria: { type: "integer", minimum: 0, maximum: 5000000 },
          bezerros: { type: "integer", minimum: 0, maximum: 5000000 },
          equinos: { type: "integer", minimum: 0, maximum: 5000000 },
          bubalinos: { type: "integer", minimum: 0, maximum: 5000000 },
          ovinos_caprinos: { type: "integer", minimum: 0, maximum: 5000000 },
          boi_gordo: {
            type: "object",
            properties: {
              quantidade_cabecas_venda: { type: "integer", minimum: 0, maximum: 5000000 },
              peso_vivo_medio_kg: { type: "string" },
              quebra_transporte_pct: { type: "string" },
              rendimento_carcaca_pct: { type: "string" },
              preco_arroba_brl: { type: "string" },
              custo_total_lote_brl: { type: "string" },
            },
            required: ["peso_vivo_medio_kg", "rendimento_carcaca_pct", "preco_arroba_brl"],
            additionalProperties: false,
          },
          leite: {
            type: "object",
            properties: {
              producao_diaria_litros: { type: "string" },
              custo_por_litro_brl: { type: "string" },
              preco_recebido_litro_brl: { type: "string" },
              custo_fixo_mensal_brl: { type: "string" },
            },
            required: ["producao_diaria_litros", "custo_por_litro_brl", "preco_recebido_litro_brl"],
            additionalProperties: false,
          },
          competencia: { type: "string", enum: ["2026-12", "2027-01"] },
        },
        required: ["area_pastagem_ha"],
        additionalProperties: false,
      },
      execute: async (args) => {
        guardRuralPii(args);
        const muni =
          args.code_muni !== undefined && args.code_muni !== null
            ? getMuniOrThrow(byCode, args.code_muni)
            : null;
        return calcularPecuaria(args, paramsPayload, muni, args.competencia || null);
      },
    },
    {
      name: "calcular_campo_util",
      description:
        "Canivete agronômico offline: calagem (IAC / 5ª Aprox.), semeadura (VC%, kg/ha), " +
        "calibração estritamente física/hidráulica (L/ha, Lei nº 14.785/2023) e medidas " +
        "agrárias regionais (ha/kg). Zero-PII e anti-receituário.",
      inputSchema: {
        type: "object",
        properties: {
          calagem: {
            type: "object",
            properties: {
              metodo: { type: "string", enum: ["saturacao_bases", "aluminio_ca_mg"] },
              v1_pct: { type: "string" },
              v2_pct: { type: "string" },
              ctc_cmolc_dm3: { type: "string" },
              al_cmolc_dm3: { type: "string" },
              ca_mg_cmolc_dm3: { type: "string" },
              y_fator: { type: "string" },
              x_meta_ca_mg: { type: "string" },
              prnt_pct: { type: "string" },
              area_ha: { type: "string" },
            },
            required: ["prnt_pct"],
            additionalProperties: false,
          },
          semeadura: {
            type: "object",
            properties: {
              populacao_desejada_plantas_ha: { type: "string" },
              sementes_por_metro_linear: { type: "string" },
              espacamento_linhas_m: { type: "string" },
              germinacao_pct: { type: "string" },
              pureza_pct: { type: "string" },
              pms_gramas: { type: "string" },
              area_ha: { type: "string" },
            },
            required: ["espacamento_linhas_m", "germinacao_pct", "pureza_pct", "pms_gramas"],
            additionalProperties: false,
          },
          calibracao: {
            type: "object",
            properties: {
              vazao_bico_l_min: { type: "string" },
              velocidade_km_h: { type: "string" },
              espacamento_bicos_m: { type: "string" },
              volume_tanque_l: { type: "string" },
              area_ha: { type: "string" },
            },
            required: ["vazao_bico_l_min", "velocidade_km_h", "espacamento_bicos_m"],
            additionalProperties: false,
          },
          conversao: {
            type: "object",
            properties: {
              categoria: { type: "string", enum: ["area", "massa"] },
              valor: { type: "string" },
              unidade_origem: { type: "string", enum: [...UNIDADES_AREA, ...UNIDADES_MASSA] },
            },
            required: ["categoria", "valor", "unidade_origem"],
            additionalProperties: false,
          },
          competencia: { type: "string", enum: ["2026-12", "2027-01"] },
        },
        additionalProperties: false,
      },
      execute: async (args) => {
        guardRuralPii(args);
        return calcularCampoUtil(args, paramsPayload, args.competencia || null);
      },
    },
    {
      name: "simular_energia_irrigacao",
      description:
        "Simula desconto tarifário TUSD+TE para irrigação/aquicultura (REN ANEEL nº 1.000/2021, " +
        "art. 186), flexibilização MME nº 137/2026 (até 3 períodos fora de 17h00–21h30), payback " +
        "de automação e vedação BESS (REN nº 1.162/2026). Sem cadastro e sem número da unidade.",
      inputSchema: {
        type: "object",
        properties: {
          potencia_valor: { type: "string" },
          unidade_potencia: { type: "string", enum: ["cv", "kw"] },
          rendimento_motor_pct: { type: "string" },
          horas_diarias_totais: { type: "string" },
          horas_diarias_beneficio: { type: "string" },
          dias_mes: { type: "integer", minimum: 1, maximum: 31 },
          tarifa_brl_kwh: { type: "string" },
          atividade: { type: "string", enum: ["irrigacao", "aquicultura"] },
          regiao_tarifaria: {
            type: "string",
            enum: ["nordeste_mg_poligono", "norte_centro_oeste_mg_demais", "demais_regioes"],
          },
          grupo_tarifario: { type: "string", enum: ["grupo_a", "grupo_b"] },
          investimento_automacao_brl: { type: "string" },
          classe_rural_ativa: { type: "boolean" },
          possui_licenca_ambiental: { type: "boolean" },
          possui_outorga_agua: { type: "boolean" },
          dispensa_licenca_ou_outorga: { type: "boolean" },
          medicao_separada_ou_programada: { type: "boolean" },
          inclui_carregamento_bateria_bess: { type: "boolean" },
          competencia: { type: "string", enum: ["2026-12", "2027-01"] },
        },
        required: ["potencia_valor", "horas_diarias_totais"],
        additionalProperties: false,
      },
      execute: async (args) => {
        guardRuralPii(args);
        return calcularEnergiaIrrigacao(args, paramsPayload, args.competencia || null);
      },
    },
    {
      name: "calcular_delta_t_clima",
      description:
        "Calcula Delta-T pela aproximação psicrométrica de Stull (2011) e classifica a condição " +
        "de pulverização (Ideal / Atenção / Evitar) com limiares educativos Embrapa/FAO em modo " +
        "100% offline. Sem recomendação de defensivo, bico ou dose (Lei nº 14.785/2023) e sem " +
        "coordenadas privadas (lat/lon/GPS).",
      inputSchema: {
        type: "object",
        properties: {
          temperatura_c: { type: "string" },
          umidade_relativa_pct: { type: "string" },
          vento_kmh: { type: "string" },
          precipitacao_mm_h: { type: "string" },
          code_muni: { type: "string", pattern: "^[0-9]{7}$" },
          competencia: { type: "string", enum: ["2026-12", "2027-01"] },
        },
        required: ["temperatura_c", "umidade_relativa_pct", "vento_kmh"],
        additionalProperties: false,
      },
      execute: async (args) => {
        guardRuralPii(args);
        return calcularDeltaTClima(args, paramsPayload, args.competencia || null);
      },
    },
  ];

  return registerWebMcpToolsBatchAsync(tools, {
    returnEnvelope: true,
    throwOnPii: true,
  });
}
