"""Motor determinístico de Renegociação & Alongamento de Crédito Rural (WBS 9.3).

Avalia os requisitos do MCR 2-6-4 (Lei nº 4.829/1965) e da Súmula 298 do STJ,
cruza offline com o histórico climático municipal S2iD/DOU e AdaptaBrasil
(``municipios-agro.json.gz``), reutiliza o simulador exato SAC/Price de
``credito_safra.py`` (``Decimal`` / ``ROUND_HALF_UP``, zero ``float``), compara
encargos contratuais vs. cenário ilustrativo de inadimplência e separa claramente
a linha extraordinária da Lei nº 15.577/2026 / Res. CMN nº 5.360/2026.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from campo_br.catalog.municipios import MunicipioAgro, get_municipio
from campo_br.core.citations import LegalCitation
from campo_br.core.money import CEM, quantize_brl, quantize_pct
from campo_br.models.renegociacao_credito import (
    AVISO_LEGAL_RENEGOCIACAO_CREDITO,
    ComparativoInadimplencia,
    ContextoClimaticoS2id,
    NotaLinhaExtraordinaria2026,
    RenegociacaoCreditoInput,
    RenegociacaoCreditoResult,
    StatusEnquadramentoMcr,
)
from campo_br.params import RenegociacaoCreditoParams, StatutoryParams, load_params
from campo_br.rules.credito_safra import simular_cronograma_amortizacao

_URL_LEI_4829 = "https://www.planalto.gov.br/ccivil_03/leis/l4829.htm"
_URL_BCB_MCR = "https://www3.bcb.gov.br/mcr"
_URL_STJ_SUMULA_298 = "https://www.stj.jus.br/docs_internet/revista/eletronica/stj-revista-sumulas-2011_23_capSumula298.pdf"
_URL_PLANALTO = "https://www.planalto.gov.br/ccivil_03/"


def _fmt_pct_br(value: Decimal) -> str:
    """Formata um percentual Decimal com vírgula decimal (padrão pt-BR)."""
    return format(value, "f").replace(".", ",")


def _fmt_date_br(value: date) -> str:
    """Formata data ISO em DD/MM/AAAA."""
    return value.strftime("%d/%m/%Y")


def _build_contexto_climatico(muni: MunicipioAgro) -> ContextoClimaticoS2id:
    seca = muni.s2id_seca_count
    excesso = muni.s2id_excesso_hidrico_count
    possui_adverso = seca > 0 or excesso > 0

    partes: list[str] = []
    if seca > 0:
        ano_txt = (
            f" (último registro em {muni.s2id_seca_ultimo_ano})"
            if muni.s2id_seca_ultimo_ano is not None
            else ""
        )
        partes.append(f"{seca} registro(s) S2iD/DOU de estiagem/seca{ano_txt}")
    if excesso > 0:
        partes.append(f"{excesso} registro(s) S2iD/DOU de excesso hídrico")
    if muni.adapta_drought_class is not None:
        partes.append(f"classe de seca AdaptaBrasil: {muni.adapta_drought_class}")

    if possui_adverso:
        resumo = (
            f"Em {muni.name}/{muni.uf} constam "
            + ", ".join(partes)
            + ". O histórico municipal reforça o contexto documental de frustração de safra, "
            "mas NÃO substitui o laudo agronômico individualizado da lavoura."
        )
    elif partes:
        resumo = (
            f"Em {muni.name}/{muni.uf} não constam decretos históricos S2iD/DOU de seca ou "
            f"excesso hídrico na base consolidada ({', '.join(partes)}). "
            "A comprovação individual por laudo agronômico com ART permanece indispensável."
        )
    else:
        resumo = (
            f"Em {muni.name}/{muni.uf} não constam decretos históricos S2iD/DOU de seca ou "
            "excesso hídrico na base consolidada. "
            "A comprovação individual por laudo agronômico com ART permanece indispensável."
        )

    return ContextoClimaticoS2id(
        s2id_seca_count=seca,
        s2id_excesso_hidrico_count=excesso,
        s2id_seca_ultimo_ano=muni.s2id_seca_ultimo_ano,
        adapta_drought_present=muni.adapta_drought_present,
        adapta_drought_class=muni.adapta_drought_class,
        possui_historico_adverso=possui_adverso,
        resumo_contexto=resumo,
    )


def _build_checklist_documental(
    *,
    possui_historico_s2id: bool,
    vinculado_zarc_proagro: bool,
    proagro_resolucao: str,
) -> list[str]:
    itens = [
        (
            "Pedido formal administrativo por escrito, protocolado na agência ou cooperativa "
            "ANTES do vencimento da parcela (guardar via com número de protocolo, data ou AR)."
        ),
        (
            "Laudo agronômico individualizado assinado por profissional habilitado com ART, "
            "descrevendo a causa, o período e o percentual estimado da perda ou dificuldade."
        ),
        (
            "Comprovação de capacidade de pagamento futura (fluxo de caixa projetado da "
            "atividade rural compatível com o novo cronograma alongado)."
        ),
        (
            "Extrato atualizado da operação rural e demonstrativo do saldo devedor "
            "(mantenha esses documentos apenas junto à instituição financeira)."
        ),
    ]
    if possui_historico_s2id:
        itens.append(
            "Cópia de decreto municipal de emergência ou calamidade pública (S2iD/DOU) "
            "relacionado à estiagem/seca ou excesso hídrico, para reforçar o contexto técnico."
        )
    if vinculado_zarc_proagro:
        itens.append(
            f"Comprovação de vínculo ZARC/PROAGRO ({proagro_resolucao}): portaria ZARC "
            "aplicável, comunicação de ocorrência de perdas e documentação de vistoria."
        )
    return itens


def _build_citations(
    rp: RenegociacaoCreditoParams,
) -> list[LegalCitation]:
    prazo_br = _fmt_date_br(rp.nota_extraordinaria_prazo_contratacao)
    return [
        LegalCitation(
            norma="Lei nº 4.829/1965 e MCR 2-6-4",
            dispositivo="Prorrogação / alongamento de dívida rural",
            url_oficial=_URL_LEI_4829,
            resumo=(
                "Assegura a prorrogação do reembolso quando comprovada dificuldade temporária "
                "de comercialização, frustração de safra ou ocorrência prejudicial ao "
                "desenvolvimento da exploração, com capacidade futura de pagamento."
            ),
            provisional=rp.provisional,
        ),
        LegalCitation(
            norma="Súmula 298 do STJ",
            dispositivo="Direito subjetivo ao alongamento",
            url_oficial=_URL_STJ_SUMULA_298,
            resumo=(
                "O alongamento de dívida originada de crédito rural não constitui faculdade "
                "da instituição financeira, mas direito do devedor nos termos da lei."
            ),
            provisional=False,
        ),
        LegalCitation(
            norma=rp.proagro_resolucao,
            dispositivo="Vínculo ZARC / PROAGRO (MCR Cap. 12)",
            url_oficial=_URL_BCB_MCR,
            resumo=(
                "Condicionantes técnicas e documentais aplicáveis à prorrogação ou "
                "renegociação de operações de custeio vinculadas ao PROAGRO."
            ),
            provisional=False,
        ),
        LegalCitation(
            norma=f"{rp.nota_extraordinaria_lei} e {rp.nota_extraordinaria_resolucao}",
            dispositivo="Linha extraordinária de composição de dívidas 2026/2027",
            url_oficial=_URL_PLANALTO,
            resumo=(
                "Medida extraordinária distinta do MCR 2-6-4 permanente, com prazo de "
                f"contratação até {prazo_br} e sujeita às políticas de crédito da IF."
            ),
            provisional=False,
        ),
    ]


def avaliar_renegociacao_credito(
    payload: RenegociacaoCreditoInput,
    *,
    params: StatutoryParams | None = None,
    version_or_date: str | date | None = None,
) -> RenegociacaoCreditoResult:
    """Executa avaliação MCR 2-6-4, S2iD/DOU offline e simulação alongada SAC/Price."""
    if params is not None and version_or_date is not None:
        raise ValueError("Informe apenas 'params' ou 'version_or_date', não ambos.")

    resolved_params = params if params is not None else load_params(version_or_date)
    rp = resolved_params.renegociacao_credito
    muni = get_municipio(payload.code_muni)

    alertas: list[str] = []

    # 1. Hipóteses legais MCR 2-6-4
    hipoteses: list[str] = []
    if payload.dificuldade_comercializacao:
        hipoteses.append("Dificuldade temporária de comercialização dos produtos")
    if payload.frustracao_safra:
        hipoteses.append("Frustração de safra por fatores adversos")
    if payload.ocorrencia_prejudicial:
        hipoteses.append("Ocorrência prejudicial ao desenvolvimento da exploração")
    tem_hipotese = len(hipoteses) >= 1

    # 2. Protocolo antes do vencimento (datas têm precedência determinística)
    protocolo_derivado_de_datas = False
    dias_ate_vencimento: int | None = None
    protocolo_antes: bool | None

    if payload.data_vencimento_parcela is not None and payload.data_protocolo_previsto is not None:
        protocolo_derivado_de_datas = True
        dias_ate_vencimento = (
            payload.data_vencimento_parcela - payload.data_protocolo_previsto
        ).days
        protocolo_antes = dias_ate_vencimento > 0
        if (
            payload.protocolo_antes_vencimento is not None
            and payload.protocolo_antes_vencimento != protocolo_antes
        ):
            alertas.append(
                "Inconsistência corrigida automaticamente: o status de protocolo antes do "
                "vencimento foi derivado das datas informadas "
                f"(protocolo {_fmt_date_br(payload.data_protocolo_previsto)} vs. "
                f"vencimento {_fmt_date_br(payload.data_vencimento_parcela)})."
            )
    else:
        protocolo_antes = payload.protocolo_antes_vencimento

    if protocolo_antes is False:
        if dias_ate_vencimento == 0:
            alertas.append(
                "ALERTA MÁXIMO: protocolo previsto para o próprio dia do vencimento. "
                "A prática administrativa e judicial exige protocolo formal COM NÚMERO "
                "ANTES da data de vencimento da parcela."
            )
        else:
            alertas.append(
                "ALERTA MÁXIMO: pedido após o vencimento fragiliza o enquadramento "
                "administrativo no MCR 2-6-4. O protocolo formal com comprovante deve "
                "ser apresentado ANTES do vencimento da parcela."
            )
    elif protocolo_antes is None:
        alertas.append(
            "ALERTA MÁXIMO: informe as datas ou confirme que o pedido formal com protocolo "
            "será apresentado ANTES do vencimento da parcela."
        )
    else:
        alertas.append(
            "Protocolo prévio sinalizado: guarde a via protocolada (número de protocolo ou AR) "
            "com data anterior ao vencimento da parcela."
        )

    # 3. Classificação de enquadramento MCR 2-6-4 + Súmula 298 STJ
    if not tem_hipotese:
        status: StatusEnquadramentoMcr = "nao_enquadrado"
        enquadrado = False
        direito_subjetivo = False
        alertas.append(
            "Nenhuma das 3 hipóteses legais do MCR 2-6-4 foi marcada. Sem comprovação "
            "de dificuldade de comercialização, frustração de safra ou ocorrência prejudicial, "
            "o pedido não se enquadra na prorrogação obrigatória (mas pode ser negociado "
            "voluntariamente ou avaliado em linha extraordinária)."
        )
        resumo_sumula = (
            "Súmula 298 do STJ: o alongamento somente se configura como direito do devedor "
            "quando demonstrados os requisitos legais do MCR 2-6-4 (hipótese legal, "
            "capacidade futura de pagamento e pedido tempestivo)."
        )
    elif payload.capacidade_pagamento_futura and protocolo_antes is True:
        status = "elegivel_com_requisitos"
        enquadrado = True
        direito_subjetivo = True
        resumo_sumula = (
            "Súmula 298 do STJ: preenchidos os requisitos legais do MCR 2-6-4, o alongamento "
            "é DIREITO DO DEVEDOR (não mera liberalidade da instituição financeira), sujeito "
            "à comprovação técnica e análise documental formal."
        )
    else:
        status = "elegivel_com_ressalvas"
        enquadrado = True
        direito_subjetivo = False
        pendencias: list[str] = []
        if not payload.capacidade_pagamento_futura:
            pendencias.append("comprovação de capacidade de pagamento futura")
        if protocolo_antes is not True:
            pendencias.append("protocolo administrativo formal antes do vencimento")
        alertas.append(
            "Enquadramento com ressalvas: há hipótese legal do MCR 2-6-4 marcada, mas "
            f"falta confirmar: {' e '.join(pendencias)}."
        )
        resumo_sumula = (
            "Súmula 298 do STJ: o alongamento é direito do devedor quando preenchidos todos "
            "os requisitos do MCR 2-6-4. Regularize as pendências apontadas antes do vencimento."
        )

    # 4. Contexto climático S2iD/DOU offline
    contexto_climatico = _build_contexto_climatico(muni)
    if contexto_climatico.possui_historico_adverso and payload.frustracao_safra:
        alertas.append(
            f"Histórico S2iD/DOU em {muni.name}/{muni.uf} reforça o contexto de frustração "
            "de safra, mas o laudo agronômico individual da lavoura continua obrigatório."
        )

    # 5. Simulação de cronograma alongado (reutiliza helper exato SAC/Price de credito_safra)
    prazo_total_meses = payload.prazo_anos * 12
    carencia_meses = payload.carencia_anos * 12
    simulacao_alongada = simular_cronograma_amortizacao(
        principal_brl=payload.saldo_devedor_brl,
        taxa_efetiva_anual_pct=payload.taxa_contratual_anual_pct,
        prazo_total_meses=prazo_total_meses,
        carencia_meses=carencia_meses,
        sistema_amortizacao=payload.sistema_amortizacao,
        juros_na_carencia=payload.juros_na_carencia,
        linha_codigo="mcr_2_6_4_alongamento",
        linha_nome="Alongamento MCR 2-6-4 (simulação contratual)",
        linha_enquadramento="empresarial",
        linha_elegivel=enquadrado,
        motivos_inelegibilidade_linha=(
            []
            if enquadrado
            else ["Nenhuma hipótese legal do MCR 2-6-4 marcada; cronograma ilustrativo."]
        ),
        taxa_nominal_anual_pct=payload.taxa_contratual_anual_pct,
    )

    # 6. Comparativo Juros Contratuais vs. Inadimplência (estimativa educativa)
    taxa_inad_custom = payload.taxa_inadimplencia_anual_pct is not None
    multa_custom = payload.multa_atraso_pct is not None
    taxa_inad = (
        payload.taxa_inadimplencia_anual_pct
        if payload.taxa_inadimplencia_anual_pct is not None
        else rp.taxa_inadimplencia_default_anual_pct
    )
    multa_pct = (
        payload.multa_atraso_pct
        if payload.multa_atraso_pct is not None
        else rp.multa_atraso_default_pct
    )
    saldo_q = quantize_brl(payload.saldo_devedor_brl)
    base_multa = quantize_brl(
        payload.valor_parcela_vencendo_brl
        if payload.valor_parcela_vencendo_brl is not None
        else payload.saldo_devedor_brl
    )
    juros_contratuais_12m = quantize_brl(saldo_q * payload.taxa_contratual_anual_pct / CEM)
    juros_mora_12m = quantize_brl(saldo_q * taxa_inad / CEM)
    multa_atraso_brl = quantize_brl(base_multa * multa_pct / CEM)
    encargos_inad_total = juros_mora_12m + multa_atraso_brl
    economia_12m = encargos_inad_total - juros_contratuais_12m

    taxa_inad_fmt = _fmt_pct_br(quantize_pct(taxa_inad, 2))
    multa_fmt = _fmt_pct_br(quantize_pct(multa_pct, 2))
    if taxa_inad_custom and multa_custom:
        nota_cenario = (
            "Cenário ilustrativo ajustado com os percentuais informados pelo usuário "
            f"(mora {taxa_inad_fmt}% a.a. + multa {multa_fmt}%). "
            "Confirme os encargos efetivos na cédula rural."
        )
    elif taxa_inad_custom:
        nota_cenario = (
            f"Cenário ilustrativo ajustado com mora informada pelo usuário ({taxa_inad_fmt}% a.a.) "
            f"e multa no padrão ilustrativo ({multa_fmt}%). "
            "Confirme os encargos efetivos na cédula rural."
        )
    elif multa_custom:
        nota_cenario = (
            f"Cenário ilustrativo ajustado com mora no padrão ilustrativo ({taxa_inad_fmt}% a.a.) "
            f"e multa informada pelo usuário ({multa_fmt}%). "
            "Confirme os encargos efetivos na cédula rural."
        )
    else:
        nota_cenario = rp.nota_encargos_ilustrativo

    comparativo = ComparativoInadimplencia(
        taxa_contratual_anual_pct=quantize_pct(payload.taxa_contratual_anual_pct, places=2),
        taxa_inadimplencia_anual_pct=quantize_pct(taxa_inad, places=2),
        multa_atraso_pct=quantize_pct(multa_pct, places=2),
        taxa_inadimplencia_customizada=taxa_inad_custom,
        multa_atraso_customizada=multa_custom,
        base_calculo_multa_brl=base_multa,
        juros_contratuais_12m_brl=juros_contratuais_12m,
        juros_mora_inadimplencia_12m_brl=juros_mora_12m,
        multa_atraso_brl=multa_atraso_brl,
        encargos_inadimplencia_12m_total_brl=encargos_inad_total,
        economia_estimada_12m_brl=economia_12m,
        juros_totais_alongamento_brl=simulacao_alongada.total_juros_brl,
        nota_cenario_ilustrativo=nota_cenario,
    )

    # 7. Nota contextual separada: Linha extraordinária 2026/2027
    prazo_extra_br = _fmt_date_br(rp.nota_extraordinaria_prazo_contratacao)
    nota_extraordinaria = NotaLinhaExtraordinaria2026(
        lei=rp.nota_extraordinaria_lei,
        resolucao=rp.nota_extraordinaria_resolucao,
        prazo_contratacao=rp.nota_extraordinaria_prazo_contratacao,
        distinta_mcr_2_6_4=True,
        resumo=(
            f"DISTINTA do MCR 2-6-4 permanente: a {rp.nota_extraordinaria_lei}, "
            f"regulamentada pela {rp.nota_extraordinaria_resolucao}, prevê linha "
            f"extraordinária de composição de dívidas com prazo de contratação até "
            f"{prazo_extra_br}, sujeita às políticas de crédito e análise da instituição "
            "financeira."
        ),
    )

    # 8. Checklist documental estruturado
    checklist = _build_checklist_documental(
        possui_historico_s2id=contexto_climatico.possui_historico_adverso,
        vinculado_zarc_proagro=payload.vinculado_zarc_proagro,
        proagro_resolucao=rp.proagro_resolucao,
    )

    if payload.vinculado_zarc_proagro:
        alertas.append(
            f"Vínculo ZARC/PROAGRO ({rp.proagro_resolucao}): pedidos de prorrogação de "
            "custeio dependem do cumprimento das regras e comprovações de cobertura do PROAGRO."
        )

    return RenegociacaoCreditoResult(
        versao_parametros=resolved_params.meta.version,
        provisional=rp.provisional,
        code_muni=muni.code_muni,
        municipio_nome=muni.name,
        municipio_uf=muni.uf,
        status_enquadramento=status,
        enquadrado_mcr_2_6_4=enquadrado,
        hipoteses_atendidas=hipoteses,
        hipoteses_atendidas_count=len(hipoteses),
        capacidade_pagamento_futura=payload.capacidade_pagamento_futura,
        protocolo_antes_vencimento=protocolo_antes,
        protocolo_derivado_de_datas=protocolo_derivado_de_datas,
        dias_ate_vencimento=dias_ate_vencimento,
        direito_subjetivo_sumula_298=direito_subjetivo,
        resumo_sumula_298=resumo_sumula,
        contexto_climatico=contexto_climatico,
        simulacao_alongada=simulacao_alongada,
        comparativo_inadimplencia=comparativo,
        nota_extraordinaria_2026=nota_extraordinaria,
        checklist_documental=checklist,
        alertas=alertas,
        citacoes=_build_citations(rp),
        aviso_legal=AVISO_LEGAL_RENEGOCIACAO_CREDITO,
    )


__all__ = ["avaliar_renegociacao_credito"]
