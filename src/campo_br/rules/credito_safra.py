"""Motor determinístico de Crédito Rural, PROAGRO e Garantia-Safra (WBS 3.4).

Regras implementadas com aritmética exata (``Decimal`` / ``ROUND_HALF_UP``, zero
``float``) e parâmetros normativos carregados exclusivamente dos arquivos TOML
via ``load_params``:

- **Enquadramento Plano Safra 2026/2027** (Lei nº 11.326/2006; MCR Cap. 10;
  Resoluções CMN nº 5.314/2026, nº 5.315/2026 e nº 5.324/2026): reutiliza
  ``catalog/municipios.py`` para converter área em módulos fiscais e checar
  flag SUDENE/Semiárido, classificando em PRONAF (<= 4 MF, >= 50% renda rural,
  <= R$ 500k RBA, CAF ativo; Grupo B <= R$ 60k), PRONAMP (<= R$ 3,5M RBA,
  >= 80% renda rural) ou Empresarial.
- **Amortização SAC e Price com carência**: conversão de taxa anual efetiva
  para mensal efetiva por equivalência composta ``i_m = (1 + i_a)^(1/12) - 1``
  calculada em precisão ``Decimal`` de 50 dígitos (``exp(ln(1 + i_a) / 12) - 1``),
  sem nenhum ``float`` ou ``math.pow``. A última parcela absorve exatamente o
  resíduo de arredondamento de centavos, garantindo
  ``sum(amortizacao) == principal_apos_carencia`` e
  ``total_pago == valor_financiado + total_juros``.
- **PROAGRO** (Res. CMN nº 5.315/2026; MCR 12-10): exigência de ZARC, vistoria
  única, evidência fotográfica geoespacial, vínculo com prorrogação de custeio
  e faixas referenciais de adicional.
- **Garantia-Safra 2026/2027** (Lei nº 10.420/2002; Lei nº 15.236/2025;
  Decreto nº 12.889/2026; Res. CG/GS nº 2/2026): gatilho municipal de perda
  reduzido de 50% para 40%, área plantada 0,6-5,0 ha, imóvel <= 4 MF, renda
  familiar <= 1,5 SM excluindo aposentadoria rural, 11 UFs (SUDENE + AM) e
  propagação da flag ``provisional`` do Salário Mínimo 2027.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Sequence
from datetime import date
from decimal import Decimal, localcontext
from pathlib import Path

from campo_br.catalog.municipios import MunicipioAgro, get_municipio
from campo_br.catalog.sicor import (
    SICOR_AVISO_PADRAO,
    SicorContextoCredito,
    SicorProagroResumo,
    get_sicor_municipio,
)
from campo_br.core.citations import AVISO_LEGAL_CAMPO, ActionStep, LegalCitation
from campo_br.core.money import CEM, ONE, ZERO, format_brl, quantize_brl, quantize_pct
from campo_br.models.credito_safra import (
    CreditoSafraInput,
    CreditoSafraResult,
    EnquadramentoPlanoSafra,
    GarantiaSafraAvaliacao,
    JurosCarencia,
    LinhaPlanoSafraAvaliada,
    ParcelaAmortizacao,
    ProagroAvaliacao,
    SimulacaoFinanciamento,
    SistemaAmortizacao,
    StatusGarantiaSafra,
)
from campo_br.params import (
    GarantiaSafraParams,
    PlanoSafraLinha,
    PlanoSafraParams,
    ProagroParams,
    SalarioMinimoParams,
    StatutoryParams,
    load_params,
)

_DOZE = Decimal("12")
_CALC_PREC = 50
_FORMULA_TAXA_MENSAL = (
    "i_m = (1 + i_a)^(1/12) - 1 = exp(ln(1 + i_a) / 12) - 1 "
    "(juros compostos efetivos, Decimal prec=50, sem float)"
)

_URL_CF88 = "https://www.planalto.gov.br/ccivil_03/constituicao/constituicao.htm"
_URL_LEI_11326 = "https://www.planalto.gov.br/ccivil_03/_ato2004-2006/2006/lei/l11326.htm"
_URL_LEI_8171 = "https://www.planalto.gov.br/ccivil_03/leis/l8171.htm"
_URL_LEI_10420 = "https://www.planalto.gov.br/ccivil_03/leis/2002/l10420.htm"
_URL_BCB_MCR = "https://www3.bcb.gov.br/mcr"
_URL_GOV_GARANTIA_SAFRA = "https://www.gov.br/mda/pt-br"

_MF_SOURCE_AREA_OPERACIONAL = "area_operacional_ibge_fallback"
_MF_SOURCE_DISTRITO_ESTADUAL = "distrito_estadual_ref_fallback"
_MF_SOURCE_PARENT_MUNICIPALITY = "incra_parent_municipality_fallback"

_CODIGO_PRONAF_GRUPO_B = "pronaf_grupo_b"
_CODIGO_PRONAF_JOVEM = "pronaf_jovem"
_DEFAULT_LINE_PRONAF = "pronaf_soja_corte_geral"
_DEFAULT_LINE_PRONAMP = "pronamp_geral"
_DEFAULT_LINE_EMPRESARIAL = "emp_custeio_moderfrota"
_CODE_BOA_ESPERANCA_DO_NORTE = 5101837


def _fmt_dec_br(value: Decimal) -> str:
    """Formata um Decimal sem notação científica com vírgula decimal (padrão pt-BR)."""
    return format(value, "f").replace(".", ",")


def _fmt_pct_br(value: Decimal) -> str:
    """Formata um percentual Decimal com vírgula decimal (padrão pt-BR)."""
    return _fmt_dec_br(value)


def _normalize_text(value: str) -> str:
    """Normaliza texto para comparação sem acentos, minúsculo e sem espaços extras."""
    decomposed = unicodedata.normalize("NFKD", value)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(ascii_only.lower().split())


def _append_mf_source_alerts_and_citations(
    muni: MunicipioAgro,
    alertas: list[str],
    citacoes: list[LegalCitation],
) -> None:
    """Emite alertas explícitos para os fallbacks conhecidos da base municipal INCRA/IBGE."""
    mf_ha_br = _fmt_dec_br(muni.mf_ha)
    if muni.mf_source == _MF_SOURCE_AREA_OPERACIONAL:
        alertas.append(
            f"ATENÇÃO: '{muni.name}/{muni.uf}' (IBGE {muni.code_muni}) é um corpo hídrico "
            "operacional do IBGE sem imóveis rurais cadastrados no INCRA "
            f"(mf_source={muni.mf_source}). O módulo fiscal de {mf_ha_br} ha é apenas "
            "uma referência lindeira de fallback."
        )
    elif muni.mf_source == _MF_SOURCE_DISTRITO_ESTADUAL:
        alertas.append(
            f"ATENÇÃO: '{muni.name}/{muni.uf}' (IBGE {muni.code_muni}) é Distrito Estadual "
            "(art. 15 do ADCT), ausente na tabela municipal rural do INCRA 2013 "
            f"(mf_source={muni.mf_source}). Adotado o módulo fiscal referencial de {mf_ha_br} ha "
            "(capital Recife) apenas para simulação indicativa."
        )
        citacoes.append(
            LegalCitation(
                norma="ADCT (Constituição Federal de 1988)",
                dispositivo="Art. 15",
                url_oficial=f"{_URL_CF88}#adct",
                resumo="Regime constitucional do Distrito Estadual de Fernando de Noronha.",
            )
        )
    elif muni.mf_source == _MF_SOURCE_PARENT_MUNICIPALITY:
        origem_nota = (
            " (Sorriso/MT e Nova Ubiratã/MT)"
            if muni.code_muni == _CODE_BOA_ESPERANCA_DO_NORTE
            else ""
        )
        alertas.append(
            f"ATENÇÃO: '{muni.name}/{muni.uf}' (IBGE {muni.code_muni}) é município recém-instalado "
            "(01/01/2025) sem linha própria na tabela INCRA 2013 "
            f"(mf_source={muni.mf_source}). Adotado o módulo fiscal de {mf_ha_br} ha "
            f"com base nos municípios de origem{origem_nota}."
        )


def _taxa_anual_para_mensal_efetiva(taxa_anual_pct: Decimal) -> Decimal:
    """Converte taxa anual (% a.a.) em mensal efetiva (decimal unitário) sem float."""
    if taxa_anual_pct <= ZERO:
        return Decimal("0")
    with localcontext() as ctx:
        ctx.prec = _CALC_PREC
        i_a = taxa_anual_pct / CEM
        one_plus_ia = ONE + i_a
        return (one_plus_ia.ln() / _DOZE).exp() - ONE


def _avaliar_linha(
    linha: PlanoSafraLinha,
    *,
    atende_area_renda_pronaf: bool,
    possui_caf_ativo: bool,
    renda_bruta_anual_brl: Decimal,
    pct_renda_agropecuaria: Decimal,
    valor_financiado_brl: Decimal,
    ps: PlanoSafraParams,
) -> LinhaPlanoSafraAvaliada:
    motivos: list[str] = []

    if linha.enquadramento == "pronaf":
        if not atende_area_renda_pronaf:
            motivos.append(
                "Não atende cumulativamente aos requisitos de área "
                f"(<= {_fmt_pct_br(ps.pronaf_max_modulos_fiscais)} MF), "
                f"renda bruta anual (<= {format_brl(ps.pronaf_limite_renda_bruta_anual)}) "
                f"e origem rural (>= {_fmt_pct_br(ps.pronaf_min_pct_renda_rural)}%)."
            )
        if not possui_caf_ativo:
            motivos.append("Exige CAF/DAP ativo para contratação no PRONAF.")
        if (
            linha.codigo == _CODIGO_PRONAF_GRUPO_B
            and renda_bruta_anual_brl > ps.pronaf_b_limite_renda_bruta_anual
        ):
            motivos.append(
                f"Renda bruta anual ({format_brl(renda_bruta_anual_brl)}) excede o limite do "
                f"PRONAF Grupo B ({format_brl(ps.pronaf_b_limite_renda_bruta_anual)})."
            )
    elif linha.enquadramento == "pronamp":
        if renda_bruta_anual_brl > ps.pronamp_limite_renda_bruta_anual:
            motivos.append(
                f"Renda bruta anual ({format_brl(renda_bruta_anual_brl)}) excede o limite do "
                f"PRONAMP ({format_brl(ps.pronamp_limite_renda_bruta_anual)})."
            )
        if pct_renda_agropecuaria < ps.pronamp_min_pct_renda_rural:
            motivos.append(
                f"Percentual de renda agropecuária ({_fmt_pct_br(pct_renda_agropecuaria)}%) "
                "inferior ao mínimo exigido no PRONAMP "
                f"({_fmt_pct_br(ps.pronamp_min_pct_renda_rural)}%)."
            )

    if linha.teto_operacao is not None and valor_financiado_brl > linha.teto_operacao:
        motivos.append(
            f"Valor financiado ({format_brl(valor_financiado_brl)}) excede o teto "
            f"operacional da linha ({format_brl(linha.teto_operacao)})."
        )

    return LinhaPlanoSafraAvaliada(
        codigo=linha.codigo,
        enquadramento=linha.enquadramento,
        nome=linha.nome,
        juros_nominal_anual_pct=linha.juros_anual_pct,
        teto_operacao_brl=linha.teto_operacao,
        observacao=linha.observacao,
        elegivel=(len(motivos) == 0),
        motivos_inelegibilidade=motivos,
    )


def _selecionar_linha(
    payload: CreditoSafraInput,
    enquadramento: EnquadramentoPlanoSafra,
    elegivel_grupo_b: bool,
    linhas_por_codigo: dict[str, PlanoSafraLinha],
) -> PlanoSafraLinha:
    if payload.linha_codigo is not None:
        if payload.linha_codigo not in linhas_por_codigo:
            disponiveis = ", ".join(sorted(linhas_por_codigo))
            raise ValueError(
                f"Linha do Plano Safra inválida: {payload.linha_codigo!r}. "
                f"Códigos disponíveis: {disponiveis}."
            )
        return linhas_por_codigo[payload.linha_codigo]

    if enquadramento == "pronaf":
        candidato = _CODIGO_PRONAF_GRUPO_B if elegivel_grupo_b else _DEFAULT_LINE_PRONAF
        if candidato in linhas_por_codigo:
            return linhas_por_codigo[candidato]
    elif enquadramento == "pronamp" and _DEFAULT_LINE_PRONAMP in linhas_por_codigo:
        return linhas_por_codigo[_DEFAULT_LINE_PRONAMP]
    elif _DEFAULT_LINE_EMPRESARIAL in linhas_por_codigo:
        return linhas_por_codigo[_DEFAULT_LINE_EMPRESARIAL]

    # Fallback defensivo para tabelas TOML customizadas em testes
    for linha in linhas_por_codigo.values():
        if linha.enquadramento == enquadramento:
            return linha
    return next(iter(linhas_por_codigo.values()))


def simular_cronograma_amortizacao(
    *,
    principal_brl: Decimal,
    taxa_efetiva_anual_pct: Decimal,
    prazo_total_meses: int,
    carencia_meses: int,
    sistema_amortizacao: SistemaAmortizacao,
    juros_na_carencia: JurosCarencia,
    linha_codigo: str,
    linha_nome: str,
    linha_enquadramento: EnquadramentoPlanoSafra,
    linha_elegivel: bool,
    motivos_inelegibilidade_linha: list[str] | None = None,
    taxa_nominal_anual_pct: Decimal | None = None,
    desconto_car_pp: Decimal = ZERO,
    desconto_praticas_pp: Decimal = ZERO,
    desconto_total_aplicado_pp: Decimal = ZERO,
    taxa_piso_zero_aplicado: bool = False,
) -> SimulacaoFinanciamento:
    """Calcula cronograma exato SAC/Price com carência em Decimal (prec=50, ROUND_HALF_UP)."""
    if carencia_meses < 0 or carencia_meses >= prazo_total_meses:
        raise ValueError(
            f"carencia_meses ({carencia_meses}) deve estar entre 0 e {prazo_total_meses - 1}."
        )
    if prazo_total_meses < 1:
        raise ValueError("prazo_total_meses deve ser >= 1.")

    i_m = _taxa_anual_para_mensal_efetiva(taxa_efetiva_anual_pct)
    taxa_efetiva_mensal_pct = quantize_pct(i_m * CEM, places=6)

    principal_inicial = quantize_brl(principal_brl)
    prazo_total = prazo_total_meses
    carencia = carencia_meses
    meses_amort = prazo_total - carencia
    taxa_nominal = (
        taxa_nominal_anual_pct if taxa_nominal_anual_pct is not None else taxa_efetiva_anual_pct
    )

    parcelas: list[ParcelaAmortizacao] = []
    with localcontext() as ctx:
        ctx.prec = _CALC_PREC
        saldo = principal_inicial
        juros_carencia_total = ZERO
        juros_capitalizados_total = ZERO
        juros_amort_total = ZERO
        amortizado_total = ZERO
        pago_total = ZERO

        # Fase de carência
        for mes in range(1, carencia + 1):
            saldo_ini = saldo
            juros_mes = quantize_brl(saldo_ini * i_m) if i_m > ZERO else ZERO
            juros_carencia_total += juros_mes

            if juros_na_carencia == "capitalizar":
                amort_mes = ZERO
                prest_mes = ZERO
                saldo_fim = saldo_ini + juros_mes
                juros_capitalizados_total += juros_mes
            else:
                amort_mes = ZERO
                prest_mes = juros_mes
                saldo_fim = saldo_ini

            saldo = saldo_fim
            pago_total += prest_mes
            parcelas.append(
                ParcelaAmortizacao(
                    mes=mes,
                    em_carencia=True,
                    saldo_devedor_inicial_brl=saldo_ini,
                    juros_mes_brl=juros_mes,
                    amortizacao_brl=amort_mes,
                    prestacao_brl=prest_mes,
                    saldo_devedor_final_brl=saldo_fim,
                )
            )

        principal_apos_carencia = saldo

        # Cálculo de referência para SAC e Price (Decimal de alta precisão, zero float)
        amort_sac_base = quantize_brl(principal_apos_carencia / Decimal(meses_amort))
        if sistema_amortizacao == "price" and i_m > ZERO and principal_apos_carencia > ZERO:
            fator = (ONE + i_m) ** meses_amort
            pmt_price = quantize_brl(principal_apos_carencia * (i_m * fator) / (fator - ONE))
        else:
            pmt_price = ZERO

        # Fase de amortização
        for j in range(1, meses_amort + 1):
            mes = carencia + j
            saldo_ini = saldo
            ultima = j == meses_amort
            juros_mes = quantize_brl(saldo_ini * i_m) if (i_m > ZERO and saldo_ini > ZERO) else ZERO

            if saldo_ini == ZERO:
                amort_mes = ZERO
                prest_mes = ZERO
                saldo_fim = ZERO
            elif ultima:
                amort_mes = saldo_ini
                prest_mes = amort_mes + juros_mes
                saldo_fim = ZERO
            elif sistema_amortizacao == "sac" or i_m == ZERO:
                amort_mes = min(amort_sac_base, saldo_ini)
                prest_mes = amort_mes + juros_mes
                saldo_fim = saldo_ini - amort_mes
            else:
                amort_calc = pmt_price - juros_mes
                amort_mes = min(max(amort_calc, ZERO), saldo_ini)
                prest_mes = (
                    pmt_price
                    if amort_mes == amort_calc and amort_calc >= ZERO
                    else amort_mes + juros_mes
                )
                saldo_fim = saldo_ini - amort_mes

            saldo = saldo_fim
            juros_amort_total += juros_mes
            amortizado_total += amort_mes
            pago_total += prest_mes

            parcelas.append(
                ParcelaAmortizacao(
                    mes=mes,
                    em_carencia=False,
                    saldo_devedor_inicial_brl=saldo_ini,
                    juros_mes_brl=juros_mes,
                    amortizacao_brl=amort_mes,
                    prestacao_brl=prest_mes,
                    saldo_devedor_final_brl=saldo_fim,
                )
            )

        total_juros = juros_carencia_total + juros_amort_total

    return SimulacaoFinanciamento(
        linha_codigo=linha_codigo,
        linha_nome=linha_nome,
        linha_enquadramento=linha_enquadramento,
        linha_elegivel=linha_elegivel,
        motivos_inelegibilidade_linha=list(motivos_inelegibilidade_linha or []),
        sistema_amortizacao=sistema_amortizacao,
        juros_na_carencia=juros_na_carencia,
        prazo_total_meses=prazo_total,
        carencia_meses=carencia,
        meses_amortizacao=meses_amort,
        valor_financiado_brl=principal_inicial,
        principal_apos_carencia_brl=principal_apos_carencia,
        taxa_nominal_anual_pct=taxa_nominal,
        desconto_car_pp=desconto_car_pp,
        desconto_praticas_pp=desconto_praticas_pp,
        desconto_total_aplicado_pp=desconto_total_aplicado_pp,
        taxa_efetiva_anual_pct=taxa_efetiva_anual_pct,
        taxa_piso_zero_aplicado=taxa_piso_zero_aplicado,
        taxa_efetiva_mensal_pct=taxa_efetiva_mensal_pct,
        formula_taxa_mensal=_FORMULA_TAXA_MENSAL,
        juros_carencia_brl=juros_carencia_total,
        juros_capitalizados_carencia_brl=juros_capitalizados_total,
        juros_amortizacao_brl=juros_amort_total,
        total_juros_brl=total_juros,
        total_amortizado_brl=amortizado_total,
        total_pago_brl=pago_total,
        primeira_prestacao_amortizacao_brl=parcelas[carencia].prestacao_brl,
        ultima_prestacao_brl=parcelas[-1].prestacao_brl,
        parcelas=parcelas,
    )


def _simular_amortizacao(
    payload: CreditoSafraInput,
    linha: PlanoSafraLinha,
    linha_avaliada: LinhaPlanoSafraAvaliada,
    ps: PlanoSafraParams,
    alertas: list[str],
) -> SimulacaoFinanciamento:
    taxa_nominal = (
        payload.taxa_anual_override_pct
        if payload.taxa_anual_override_pct is not None
        else linha.juros_anual_pct
    )

    if payload.aplicar_descontos_sustentaveis:
        desconto_car_pp = ps.desconto_car_regular_pp if payload.possui_car_validado else ZERO
        desconto_praticas_pp = (
            ps.desconto_praticas_sustentaveis_pp if payload.adota_praticas_sustentaveis else ZERO
        )
    else:
        desconto_car_pp = ZERO
        desconto_praticas_pp = ZERO

    desconto_total_pp = desconto_car_pp + desconto_praticas_pp
    taxa_efetiva_bruta = taxa_nominal - desconto_total_pp
    if taxa_efetiva_bruta < ZERO:
        taxa_efetiva_anual_pct = ZERO
        taxa_piso_zero_aplicado = True
        alertas.append(
            f"Piso zero aplicado na taxa efetiva: taxa nominal de {_fmt_pct_br(taxa_nominal)}% "
            f"a.a. menos descontos sustentáveis de {_fmt_pct_br(desconto_total_pp)} p.p. "
            "foi limitada a 0,00% a.a."
        )
    else:
        taxa_efetiva_anual_pct = taxa_efetiva_bruta
        taxa_piso_zero_aplicado = False

    if desconto_total_pp > ZERO:
        alertas.append(
            f"Descontos sustentáveis aplicados (-{_fmt_pct_br(desconto_total_pp)} p.p.): "
            "a elegibilidade e a cumulatividade efetiva dependem da linha (incluindo "
            "eventuais restrições em microcrédito e investimento), do MCR/CMN vigente e "
            "de validação na instituição financeira."
        )

    return simular_cronograma_amortizacao(
        principal_brl=payload.valor_financiado_brl,
        taxa_efetiva_anual_pct=taxa_efetiva_anual_pct,
        prazo_total_meses=payload.prazo_total_meses,
        carencia_meses=payload.carencia_meses,
        sistema_amortizacao=payload.sistema_amortizacao,
        juros_na_carencia=payload.juros_na_carencia,
        linha_codigo=linha.codigo,
        linha_nome=linha.nome,
        linha_enquadramento=linha.enquadramento,
        linha_elegivel=linha_avaliada.elegivel,
        motivos_inelegibilidade_linha=linha_avaliada.motivos_inelegibilidade,
        taxa_nominal_anual_pct=taxa_nominal,
        desconto_car_pp=desconto_car_pp,
        desconto_praticas_pp=desconto_praticas_pp,
        desconto_total_aplicado_pp=desconto_total_pp,
        taxa_piso_zero_aplicado=taxa_piso_zero_aplicado,
    )


def _avaliar_proagro(
    payload: CreditoSafraInput,
    pr: ProagroParams,
    alertas: list[str],
) -> ProagroAvaliacao:
    if payload.proagro_regime_hidrico == "irrigado":
        aliq_min = pr.aliquota_ref_irrigado_min_pct
        aliq_max = pr.aliquota_ref_irrigado_max_pct
    else:
        aliq_min = pr.aliquota_ref_sequeiro_min_pct
        aliq_max = pr.aliquota_ref_sequeiro_max_pct

    base_custeio = quantize_brl(
        payload.proagro_valor_custeio_brl
        if payload.proagro_valor_custeio_brl is not None
        else payload.valor_financiado_brl
    )
    adicional_min = quantize_brl((base_custeio * aliq_min) / CEM)
    adicional_max = quantize_brl((base_custeio * aliq_max) / CEM)
    adicional_estimado: Decimal | None = None
    if payload.proagro_aliquota_pct is not None:
        adicional_estimado = quantize_brl((base_custeio * payload.proagro_aliquota_pct) / CEM)

    if payload.proagro_enquadrado_zarc is False:
        alertas.append(
            f"ALERTA PROAGRO ({pr.resolucao}): plantio fora do ZARC impede o enquadramento "
            "e pode resultar em indeferimento integral da cobertura."
        )
    elif payload.proagro_enquadrado_zarc is None:
        alertas.append(
            f"PROAGRO ({pr.resolucao}): confirme a conformidade integral com o ZARC vigente "
            "antes do plantio."
        )

    if payload.proagro_solicitacao_prorrogacao and pr.vincula_prorrogacao_custeio:
        alertas.append(
            f"PROAGRO ({pr.resolucao}): prorrogação ou renegociação de custeio está "
            "vinculada às regras e condicionantes de comprovação do PROAGRO."
        )

    checklist: list[ActionStep] = [
        ActionStep(
            ordem=1,
            canal="Instituição financeira / ZARC oficial",
            acao=(
                "Validar enquadramento obrigatório no Zoneamento Agrícola de Risco "
                "Climático (ZARC) para município, cultura, solo (AD1-AD6) e decêndio de plantio."
            ),
            documentos_sugeridos=[
                "Registro da Portaria ZARC vigente",
                "Comprovante de data de plantio e tipo de solo",
            ],
            url_oficial=_URL_BCB_MCR,
        ),
        ActionStep(
            ordem=2,
            canal="Perito credenciado / Instituição financeira",
            acao=(
                "Quando aplicável a vistoria única, registrar a comprovação de perda em "
                "campo com laudo técnico único conforme diretrizes da "
                f"{pr.resolucao}."
            ),
            documentos_sugeridos=[
                "Comunicação de Ocorrência de Perdas (COP)",
                "Laudo de vistoria única",
            ],
            url_oficial=_URL_BCB_MCR,
        ),
        ActionStep(
            ordem=3,
            canal="Aplicativo autorizado pelo agente financeiro",
            acao=(
                "Registrar e preservar evidência fotográfica geoespacial da lavoura no "
                "canal seguro do banco (nunca envie fotos ou coordenadas privadas a "
                "ferramentas de terceiros)."
            ),
            documentos_sugeridos=[
                "Registro fotográfico geoespacial da ocorrência",
                "Notas fiscais de insumos aplicados",
            ],
        ),
        ActionStep(
            ordem=4,
            canal="Agência / Cooperativa de crédito",
            acao=(
                "Em caso de frustração climática, verificar tempestivamente o vínculo "
                "entre cobertura PROAGRO e pedidos de prorrogação ou renegociação do custeio."
            ),
            documentos_sugeridos=[
                "Cédula de Crédito Rural (apenas na instituição financeira)",
                "Protocolo de solicitação de cobertura ou prorrogação",
            ],
            url_oficial=_URL_BCB_MCR,
        ),
    ]

    return ProagroAvaliacao(
        resolucao=pr.resolucao,
        provisional=pr.provisional,
        exige_zarc=pr.exige_zarc,
        permite_vistoria_unica=pr.permite_vistoria_unica,
        exige_foto_geoespacial=pr.exige_foto_geoespacial,
        vincula_prorrogacao_custeio=pr.vincula_prorrogacao_custeio,
        regime_hidrico=payload.proagro_regime_hidrico,
        valor_custeio_referencia_brl=base_custeio,
        aliquota_ref_min_pct=aliq_min,
        aliquota_ref_max_pct=aliq_max,
        aliquota_informada_pct=payload.proagro_aliquota_pct,
        adicional_estimado_min_brl=adicional_min,
        adicional_estimado_max_brl=adicional_max,
        adicional_estimado_brl=adicional_estimado,
        enquadrado_zarc=payload.proagro_enquadrado_zarc,
        foto_geoespacial_disponivel=payload.proagro_foto_geoespacial_disponivel,
        solicitacao_prorrogacao=payload.proagro_solicitacao_prorrogacao,
        aliquota_ref_nota=pr.aliquota_ref_nota,
        checklist=checklist,
    )


def _avaliar_garantia_safra(
    payload: CreditoSafraInput,
    muni: MunicipioAgro,
    gs: GarantiaSafraParams,
    sm: SalarioMinimoParams,
    alertas: list[str],
) -> GarantiaSafraAvaliacao:
    provisional = gs.provisional or sm.provisional
    sm_brl = quantize_brl(sm.valor)
    renda_max_mensal = quantize_brl(gs.renda_max_sm * sm.valor)

    uf_elegivel = muni.uf in gs.estados_habilitados
    municipio_elegivel = uf_elegivel and (muni.sudene or muni.uf in gs.estados_fora_sudene)
    area_imovel_elegivel = payload.area_total_ha <= gs.max_modulos_fiscais * muni.mf_ha

    motivos: list[str] = []
    pendentes: list[str] = []

    if not payload.possui_caf_ativo:
        motivos.append(
            "Exige CAF/DAP ativo de agricultor familiar para adesão ao Garantia-Safra "
            "(Lei nº 10.420/2002 e Lei nº 11.326/2006)."
        )

    if not uf_elegivel:
        motivos.append(
            f"UF '{muni.uf}' não integra os estados habilitados ao Garantia-Safra "
            f"({', '.join(gs.estados_habilitados)})."
        )
    elif not municipio_elegivel:
        motivos.append(
            f"Município '{muni.name}/{muni.uf}' não integra a área de atuação da SUDENE "
            "exigida para o Garantia-Safra nesse estado."
        )

    if not area_imovel_elegivel:
        limite_ha = gs.max_modulos_fiscais * muni.mf_ha
        motivos.append(
            f"Área total do imóvel ({_fmt_dec_br(payload.area_total_ha)} ha) excede o limite de "
            f"{_fmt_pct_br(gs.max_modulos_fiscais)} módulos fiscais "
            f"({_fmt_dec_br(limite_ha)} ha em {muni.name}/{muni.uf})."
        )

    # Área plantada (0,6 - 5,0 ha)
    area_plantada = payload.area_plantada_garantia_safra_ha
    area_plantada_elegivel: bool | None
    if area_plantada is None:
        area_plantada_elegivel = None
        pendentes.append(
            "Confirmar área plantada com cultura coberta entre "
            f"{_fmt_dec_br(gs.area_plantada_min_ha)} ha e "
            f"{_fmt_dec_br(gs.area_plantada_max_ha)} ha."
        )
    else:
        area_plantada_elegivel = gs.area_plantada_min_ha <= area_plantada <= gs.area_plantada_max_ha
        if not area_plantada_elegivel:
            motivos.append(
                f"Área plantada ({_fmt_dec_br(area_plantada)} ha) fora da faixa exigida de "
                f"{_fmt_dec_br(gs.area_plantada_min_ha)} ha a "
                f"{_fmt_dec_br(gs.area_plantada_max_ha)} ha."
            )

    # Renda familiar mensal <= 1,5 SM (excluindo aposentadoria rural)
    renda_bruta_mensal: Decimal | None = None
    aposentadoria_excluida = ZERO
    renda_considerada: Decimal | None = None
    renda_elegivel: bool | None = None

    if payload.renda_familiar_mensal_brl is None:
        pendentes.append(
            f"Confirmar renda familiar mensal até {_fmt_pct_br(gs.renda_max_sm)} SM "
            f"({format_brl(renda_max_mensal)}), excluindo aposentadoria rural."
        )
    else:
        renda_bruta_mensal = quantize_brl(payload.renda_familiar_mensal_brl)
        if gs.exclui_aposentadoria_rural:
            aposentadoria_excluida = quantize_brl(payload.aposentadoria_rural_mensal_brl)
        renda_considerada = max(ZERO, renda_bruta_mensal - aposentadoria_excluida)
        renda_elegivel = renda_considerada <= renda_max_mensal
        if not renda_elegivel:
            motivos.append(
                f"Renda familiar mensal considerada ({format_brl(renda_considerada)}) excede "
                f"o limite de {_fmt_pct_br(gs.renda_max_sm)} SM ({format_brl(renda_max_mensal)})."
            )

    # Cultura coberta (opcional)
    cultura_elegivel: bool | None = None
    if payload.cultura_garantia_safra is not None:
        culturas_norm = {_normalize_text(c) for c in gs.culturas_cobertas}
        cultura_elegivel = _normalize_text(payload.cultura_garantia_safra) in culturas_norm
        if not cultura_elegivel:
            motivos.append(
                f"Cultura '{payload.cultura_garantia_safra}' não consta na lista padrão "
                f"coberta pelo Garantia-Safra ({', '.join(gs.culturas_cobertas)})."
            )

    # Gatilho de perda municipal (40% na Lei 15.236/2025)
    gatilho_acionado: bool | None = None
    if payload.perda_municipal_estimada_pct is not None:
        gatilho_acionado = payload.perda_municipal_estimada_pct >= gs.gatilho_perda_pct

    if motivos:
        status: StatusGarantiaSafra = "inelegivel"
        elegivel = False
    elif pendentes:
        status = "pendente_confirmacao"
        elegivel = False
    else:
        status = "elegivel"
        elegivel = True

    retorno: Decimal | None = None
    if gs.contribuicao_agricultor > ZERO:
        retorno = quantize_pct(gs.beneficio_valor / gs.contribuicao_agricultor, places=2)

    if provisional:
        alertas.append(
            f"PROVISÓRIO (Garantia-Safra {gs.safra}): o teto de renda de "
            f"{_fmt_pct_br(gs.renda_max_sm)} SM ({format_brl(renda_max_mensal)}) usa o "
            f"Salário Mínimo provisório de {format_brl(sm_brl)} e aguarda Decreto definitivo."
        )

    if municipio_elegivel:
        alertas.append(
            f"Garantia-Safra {gs.safra}: além dos critérios individuais, a cobertura exige "
            "adesão formal do município e do estado, além da comprovação de perda mínima "
            f"municipal de {_fmt_pct_br(gs.gatilho_perda_pct)}% (Lei nº 15.236/2025)."
        )

    return GarantiaSafraAvaliacao(
        safra=gs.safra,
        provisional=provisional,
        status_elegibilidade=status,
        elegivel=elegivel,
        uf_elegivel=uf_elegivel,
        municipio_area_sudene=muni.sudene,
        municipio_semiarido=muni.semiarido,
        municipio_elegivel=municipio_elegivel,
        area_imovel_elegivel=area_imovel_elegivel,
        area_plantada_min_ha=gs.area_plantada_min_ha,
        area_plantada_max_ha=gs.area_plantada_max_ha,
        area_plantada_informada_ha=area_plantada,
        area_plantada_elegivel=area_plantada_elegivel,
        salario_minimo_referencia_brl=sm_brl,
        renda_max_sm=gs.renda_max_sm,
        renda_max_mensal_brl=renda_max_mensal,
        exclui_aposentadoria_rural=gs.exclui_aposentadoria_rural,
        renda_familiar_mensal_brl=renda_bruta_mensal,
        aposentadoria_rural_excluida_brl=aposentadoria_excluida,
        renda_considerada_mensal_brl=renda_considerada,
        renda_elegivel=renda_elegivel,
        culturas_cobertas=list(gs.culturas_cobertas),
        cultura_informada=payload.cultura_garantia_safra,
        cultura_elegivel=cultura_elegivel,
        gatilho_perda_pct=gs.gatilho_perda_pct,
        perda_municipal_estimada_pct=payload.perda_municipal_estimada_pct,
        gatilho_acionado=gatilho_acionado,
        contribuicao_agricultor_brl=quantize_brl(gs.contribuicao_agricultor),
        contribuicao_municipio_brl=quantize_brl(gs.contribuicao_municipio),
        contribuicao_estado_brl=quantize_brl(gs.contribuicao_estado),
        contribuicao_uniao_min_brl=quantize_brl(gs.contribuicao_uniao_min),
        beneficio_valor_brl=quantize_brl(gs.beneficio_valor),
        retorno_sobre_cota_agricultor=retorno,
        motivos_inelegibilidade=motivos,
        criterios_pendentes=pendentes,
    )


def _build_citations(
    ps: PlanoSafraParams,
    pr: ProagroParams,
    gs: GarantiaSafraParams,
    sm: SalarioMinimoParams,
) -> list[LegalCitation]:
    return [
        LegalCitation(
            norma="Lei nº 11.326/2006",
            dispositivo="Diretrizes da Agricultura Familiar (PRONAF)",
            url_oficial=_URL_LEI_11326,
            resumo=(
                f"Enquadramento familiar até {_fmt_pct_br(ps.pronaf_max_modulos_fiscais)} "
                f"módulos fiscais e renda mínima rural de "
                f"{_fmt_pct_br(ps.pronaf_min_pct_renda_rural)}%."
            ),
            provisional=False,
        ),
        LegalCitation(
            norma="Resoluções CMN nº 5.314/2026, nº 5.315/2026 e nº 5.324/2026",
            dispositivo=f"Plano Safra {ps.safra} (MCR Cap. 10)",
            url_oficial=_URL_BCB_MCR,
            resumo=(
                "Taxas, limites de renda "
                f"(PRONAF {format_brl(ps.pronaf_limite_renda_bruta_anual)}, "
                f"Grupo B {format_brl(ps.pronaf_b_limite_renda_bruta_anual)}, "
                f"PRONAMP {format_brl(ps.pronamp_limite_renda_bruta_anual)}) e descontos "
                "sustentáveis aplicáveis ao crédito rural."
            ),
            provisional=ps.provisional,
        ),
        LegalCitation(
            norma=f"Lei nº 8.171/1991 e {pr.resolucao}",
            dispositivo="PROAGRO (MCR Cap. 12, seção 12-10)",
            url_oficial=_URL_LEI_8171,
            resumo=(
                "Exigência de enquadramento ZARC, regras de vistoria única, fotografia "
                "geoespacial e vínculo com prorrogação/renegociação de custeio."
            ),
            provisional=pr.provisional,
        ),
        LegalCitation(
            norma="Lei nº 10.420/2002 e Lei nº 15.236/2025",
            dispositivo="Garantia-Safra (gatilho de perda municipal)",
            url_oficial=_URL_LEI_10420,
            resumo=(
                f"Institui o Garantia-Safra e reduz o gatilho de perda municipal para "
                f"{_fmt_pct_br(gs.gatilho_perda_pct)}% na safra {gs.safra}."
            ),
            provisional=False,
        ),
        LegalCitation(
            norma="Decreto nº 12.889/2026 e Resolução CG/GS nº 2/2026",
            dispositivo=f"Safra {gs.safra} (cotas, benefício e limite de renda)",
            url_oficial=_URL_GOV_GARANTIA_SAFRA,
            resumo=(
                f"Cota agricultor {format_brl(gs.contribuicao_agricultor)} para benefício "
                f"{format_brl(gs.beneficio_valor)}, área plantada "
                f"{_fmt_pct_br(gs.area_plantada_min_ha)}-{_fmt_pct_br(gs.area_plantada_max_ha)} ha "
                f"e renda até {_fmt_pct_br(gs.renda_max_sm)} SM excluindo aposentadoria rural."
            ),
            provisional=(gs.provisional or sm.provisional),
        ),
    ]


def select_proagro_resumo(
    resumos: Sequence[SicorProagroResumo],
    *,
    enquadramento: EnquadramentoPlanoSafra,
    cultura: str | None,
) -> SicorProagroResumo | None:
    """Seleciona o resumo empírico PROAGRO aderente à cultura e modalidade do produtor.

    Exige cultura informada e prioriza ``proagro_mais`` para PRONAF ou
    ``proagro_tradicional`` para PRONAMP/empresarial, desempatando por maior
    ``n_operacoes`` e ordem alfabética determinística de ``cultura``.
    """
    if not cultura or not cultura.strip() or not resumos:
        return None
    pref_mod = "proagro_mais" if enquadramento == "pronaf" else "proagro_tradicional"
    matching = [item for item in resumos if item.modalidade == pref_mod]
    pool = matching if matching else list(resumos)
    return min(pool, key=lambda item: (-item.n_operacoes, item.cultura))


def calcular_credito_safra(
    payload: CreditoSafraInput,
    *,
    params: StatutoryParams | None = None,
    version_or_date: str | date | None = None,
    sicor_local_dir: Path | None = None,
) -> CreditoSafraResult:
    """Executa enquadramento Plano Safra, SAC/Price, PROAGRO e Garantia-Safra."""
    if params is not None and version_or_date is not None:
        raise ValueError("Informe apenas 'params' ou 'version_or_date', não ambos.")

    resolved_params = params if params is not None else load_params(version_or_date)
    ps = resolved_params.plano_safra
    pr = resolved_params.proagro
    gs = resolved_params.garantia_safra
    sm = resolved_params.salario_minimo

    muni = get_municipio(payload.code_muni)
    alertas: list[str] = []
    citacoes = _build_citations(ps, pr, gs, sm)
    _append_mf_source_alerts_and_citations(muni, alertas, citacoes)

    # Módulos Fiscais (comparação exata sem erro de arredondamento de divisão)
    modulos_fiscais = quantize_pct(payload.area_total_ha / muni.mf_ha, places=4)
    atende_area_pronaf = payload.area_total_ha <= ps.pronaf_max_modulos_fiscais * muni.mf_ha
    rba = quantize_brl(payload.renda_bruta_anual_brl)
    pct_rural = payload.pct_renda_agropecuaria
    valor_financiado = quantize_brl(payload.valor_financiado_brl)

    atende_area_renda_pronaf = (
        atende_area_pronaf
        and rba <= ps.pronaf_limite_renda_bruta_anual
        and pct_rural >= ps.pronaf_min_pct_renda_rural
    )

    if atende_area_renda_pronaf and payload.possui_caf_ativo:
        enquadramento: EnquadramentoPlanoSafra = "pronaf"
    elif rba <= ps.pronamp_limite_renda_bruta_anual and pct_rural >= ps.pronamp_min_pct_renda_rural:
        enquadramento = "pronamp"
    else:
        enquadramento = "empresarial"

    if atende_area_renda_pronaf and not payload.possui_caf_ativo:
        alertas.append(
            "Critérios de área e renda atendem ao PRONAF, mas a contratação exige "
            "CAF/DAP ativo (procure a EMATER/ATER ou sindicato rural para emissão). "
            "Sem CAF ativo, o enquadramento simulado segue para o próximo grupo elegível."
        )

    if enquadramento == "pronaf" and (
        rba <= ps.pronamp_limite_renda_bruta_anual and pct_rural >= ps.pronamp_min_pct_renda_rural
    ):
        alertas.append(
            "Exclusão mútua PRONAF x PRONAMP (MCR 8-1): o produtor enquadrado no PRONAF "
            "com CAF ativo não pode contratar simultaneamente operações de custeio ou "
            "investimento ao amparo do PRONAMP na mesma safra."
        )

    elegivel_grupo_b = enquadramento == "pronaf" and rba <= ps.pronaf_b_limite_renda_bruta_anual

    linhas_por_codigo = {linha.codigo: linha for linha in ps.linhas}
    linhas_avaliadas = [
        _avaliar_linha(
            linha,
            atende_area_renda_pronaf=atende_area_renda_pronaf,
            possui_caf_ativo=payload.possui_caf_ativo,
            renda_bruta_anual_brl=rba,
            pct_renda_agropecuaria=pct_rural,
            valor_financiado_brl=valor_financiado,
            ps=ps,
        )
        for linha in ps.linhas
    ]
    avaliada_por_codigo = {item.codigo: item for item in linhas_avaliadas}

    linha_selecionada = _selecionar_linha(
        payload,
        enquadramento,
        elegivel_grupo_b,
        linhas_por_codigo,
    )
    linha_avaliada = avaliada_por_codigo[linha_selecionada.codigo]

    if linha_selecionada.codigo == _CODIGO_PRONAF_JOVEM:
        alertas.append(
            "PRONAF Jovem (MCR 10-10): exige requisitos adicionais não verificados neste "
            "simulador (idade de 16 a 29 anos, formação/curso técnico ou conclusão de "
            "escola família agrícola/casa familiar rural, projeto técnico e residência no imóvel)."
        )

    if not linha_avaliada.elegivel:
        alertas.append(
            f"A linha selecionada '{linha_selecionada.nome}' não é elegível para o perfil "
            f"informado ({'; '.join(linha_avaliada.motivos_inelegibilidade)}). "
            "O cronograma foi calculado apenas como simulação comparativa."
        )

    simulacao = _simular_amortizacao(payload, linha_selecionada, linha_avaliada, ps, alertas)
    proagro = _avaliar_proagro(payload, pr, alertas)
    garantia_safra = _avaliar_garantia_safra(payload, muni, gs, sm, alertas)

    cultura_ref = payload.cultura_credito or payload.cultura_garantia_safra
    referencia_sicor: SicorContextoCredito | None = None
    diferenca_p50_vs_teto_pp: Decimal | None = None
    try:
        _, referencia_sicor = get_sicor_municipio(
            muni.code_muni,
            programa=enquadramento,
            finalidade=payload.finalidade_credito,
            cultura=cultura_ref,
            local_dir=sicor_local_dir,
        )
    except FileNotFoundError:
        referencia_sicor = None

    if referencia_sicor is not None:
        taxa_ref = referencia_sicor.taxa_praticada
        pode_comparar_spread = (
            linha_avaliada.elegivel and linha_selecionada.enquadramento == enquadramento
        )
        if pode_comparar_spread and taxa_ref is not None and taxa_ref.p50_pct is not None:
            diferenca_p50_vs_teto_pp = quantize_pct(
                taxa_ref.p50_pct - simulacao.taxa_nominal_anual_pct,
                places=2,
            )
            sinal = "+" if diferenca_p50_vs_teto_pp > ZERO else ""
            rotulo_taxa = (
                "taxa simulada (override)"
                if payload.taxa_anual_override_pct is not None
                else "teto nominal da linha"
            )
            alertas.append(
                f"SICOR {referencia_sicor.safra_credito} ({muni.uf}, {enquadramento.upper()}, "
                f"{payload.finalidade_credito}): taxa P50 praticada de "
                f"{_fmt_pct_br(taxa_ref.p50_pct)}% a.a. ({taxa_ref.n_operacoes} ops) vs. "
                f"{rotulo_taxa} de {_fmt_pct_br(simulacao.taxa_nominal_anual_pct)}% a.a. "
                f"(diferença {sinal}{_fmt_pct_br(diferenca_p50_vs_teto_pp)} p.p.)."
            )
        if referencia_sicor.instituicoes_ativas:
            top_ifs = ", ".join(
                f"{inst.nome} ({_fmt_pct_br(inst.participacao_ops_pct)}%)"
                for inst in referencia_sicor.instituicoes_ativas[:3]
            )
            escopo_txt = (
                f"município {muni.name}/{muni.uf} (crédito público/PROAGRO)"
                if referencia_sicor.nivel_geografico_ifs == "municipio"
                else f"UF {muni.uf} (universo completo)"
            )
            alertas.append(f"SICOR — principais instituições ativas em {escopo_txt}: {top_ifs}.")
        p0 = select_proagro_resumo(
            referencia_sicor.proagro_resumo,
            enquadramento=enquadramento,
            cultura=cultura_ref,
        )
        if p0 is not None:
            sin_adic = p0.sinistralidade_sobre_adicional_pct
            sin_txt = (
                f", sinistralidade s/ adicional {_fmt_pct_br(sin_adic)}%"
                if sin_adic is not None
                else ""
            )
            sin_cust = p0.taxa_sinistro_custeio_pct
            cust_txt = (
                f", taxa de sinistro s/ custeio {_fmt_pct_br(sin_cust)}%"
                if sin_cust is not None
                else ""
            )
            fcop_txt = (
                f", frequência COP {_fmt_pct_br(p0.frequencia_cop_pct)}%"
                if p0.frequencia_cop_pct is not None
                else ""
            )
            alertas.append(
                f"PROAGRO empírico ({muni.uf}, {p0.cultura}, {p0.modalidade}, "
                f"safras {', '.join(referencia_sicor.safras_proagro)}): "
                f"{p0.n_operacoes} ops{fcop_txt}{sin_txt}{cust_txt}."
            )
        alertas.append(SICOR_AVISO_PADRAO)

    alertas.append(
        "A disponibilidade das linhas do Plano Safra depende de dotação orçamentária, "
        "equalização de juros, limites por CPF/CNPJ e análise de crédito na instituição financeira."
    )

    overall_provisional = ps.provisional or pr.provisional or gs.provisional or sm.provisional

    return CreditoSafraResult(
        versao_parametros=resolved_params.meta.version,
        provisional=overall_provisional,
        safra=ps.safra,
        vigencia_inicio=ps.vigencia_inicio,
        vigencia_fim=ps.vigencia_fim,
        code_muni=muni.code_muni,
        municipio_nome=muni.name,
        municipio_uf=muni.uf,
        mf_ha=muni.mf_ha,
        mf_source=muni.mf_source,
        area_total_ha=payload.area_total_ha,
        modulos_fiscais=modulos_fiscais,
        amazonia_legal=muni.amazonia_legal,
        sudene=muni.sudene,
        semiarido=muni.semiarido,
        enquadramento_plano_safra=enquadramento,
        atende_criterios_area_renda_pronaf=atende_area_renda_pronaf,
        possui_caf_ativo=payload.possui_caf_ativo,
        elegivel_pronaf_grupo_b=elegivel_grupo_b,
        pronaf_limite_renda_bruta_anual_brl=quantize_brl(ps.pronaf_limite_renda_bruta_anual),
        pronaf_b_limite_renda_bruta_anual_brl=quantize_brl(ps.pronaf_b_limite_renda_bruta_anual),
        pronamp_limite_renda_bruta_anual_brl=quantize_brl(ps.pronamp_limite_renda_bruta_anual),
        linhas_avaliadas=linhas_avaliadas,
        simulacao=simulacao,
        proagro=proagro,
        garantia_safra=garantia_safra,
        referencia_sicor=referencia_sicor,
        diferenca_p50_vs_teto_pp=diferenca_p50_vs_teto_pp,
        alertas=alertas,
        citacoes=citacoes,
        aviso_legal=AVISO_LEGAL_CAMPO,
    )


__all__ = [
    "calcular_credito_safra",
    "select_proagro_resumo",
    "simular_cronograma_amortizacao",
]
