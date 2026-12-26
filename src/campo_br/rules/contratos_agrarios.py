"""Motor determinístico para Contratos Agrários (Arrendamento vs. Parceria Rural).

Implementado com aritmética exata (``Decimal`` / ``ROUND_HALF_UP``), parâmetros
normativos carregados exclusivamente de ``src/campo_br/data/*.toml`` e reuso
direto de ``irpf_lcdpr`` e ``calendario_campo``:

- Tetos legais de cota-parte na parceria rural: Lei nº 4.504/1964, art. 96, VI
  (redação Lei nº 11.443/2007).
- Teto opcional do arrendamento e exigência de preço em dinheiro: Lei nº 4.504/1964,
  art. 95, XII e Decreto nº 59.566/1966, arts. 17 e 18.
- Prazos mínimos e notificação de 6 meses: Decreto nº 59.566/1966, arts. 13, II e 22;
  Lei nº 4.504/1964, arts. 95, IV/V e 96, I.
- Comparativo tributário anual (Arrendamento vs. Parceria legítima): Lei nº 8.023/1990,
  Lei nº 9.250/1995, Lei nº 15.270/2025 e IN SRF nº 83/2001.
- Risco trabalhista em subordinação direta: Lei nº 5.889/1973.
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta
from decimal import Decimal

from campo_br.core.citations import LegalCitation
from campo_br.core.money import CEM, ZERO, format_brl, quantize_brl, quantize_pct
from campo_br.models.calendario_campo import EventoCalendarioRural
from campo_br.models.contratos_agrarios import (
    AVISO_LEGAL_CONTRATOS_AGRARIOS,
    AtividadeContratoAgrario,
    ComparativoIrpfContrato,
    ContratoAgrarioInput,
    ContratoAgrarioResult,
    ModalidadeParceria,
    NivelRiscoFalsaParceria,
    PrazoContratoAvaliacao,
    RegimeMaisEconomicoContrato,
    RiscoFalsaParceriaAvaliacao,
    TetoArrendamentoAvaliacao,
    TetoParceriaAvaliacao,
)
from campo_br.models.irpf_lcdpr import IrpfLcdprInput
from campo_br.params import ContratosAgrariosParams, StatutoryParams, load_params
from campo_br.rules.calendario_campo import build_ics_content
from campo_br.rules.irpf_lcdpr import calcular_irpf_anual, calcular_irpf_lcdpr

_URL_LEI_4504 = "https://www.planalto.gov.br/ccivil_03/leis/l4504.htm"
_URL_LEI_11443 = "https://www.planalto.gov.br/ccivil_03/_ato2007-2010/2007/lei/l11443.htm"
_URL_DEC_59566 = "https://www.planalto.gov.br/ccivil_03/decreto/antigos/d59566.htm"
_URL_LEI_8023 = "https://www.planalto.gov.br/ccivil_03/leis/l8023.htm"
_URL_LEI_5889 = "https://www.planalto.gov.br/ccivil_03/leis/l5889.htm"
_URL_RECEITA = "https://www.gov.br/receitafederal/pt-br"


def _fmt_pct_br(value: Decimal) -> str:
    return f"{quantize_pct(value, places=2)}".replace(".", ",")


def _add_years_exact(dt: date, years: int) -> date:
    """Soma anos calendáricos ajustando o dia ao último dia do mês alvo (ex.: 29/02 -> 28/02)."""
    target_year = dt.year + years
    last_day = calendar.monthrange(target_year, dt.month)[1]
    return date(target_year, dt.month, min(dt.day, last_day))


def _sub_months_exact(dt: date, months: int) -> date:
    """Subtrai meses calendáricos ajustando ao último dia do mês alvo (ex.: 31/08 -> 28/02)."""
    total_months = (dt.year * 12 + (dt.month - 1)) - months
    target_year, zero_based_month = divmod(total_months, 12)
    target_month = zero_based_month + 1
    last_day = calendar.monthrange(target_year, target_month)[1]
    return date(target_year, target_month, min(dt.day, last_day))


def _resolver_teto_parceria(
    modalidade: ModalidadeParceria,
    cp: ContratosAgrariosParams,
) -> tuple[str, str, Decimal]:
    if modalidade == "terra_nua":
        return ('alínea "a"', "Apenas terra nua", cp.teto_parceria_terra_nua_pct)
    if modalidade == "terra_preparada":
        return ('alínea "b"', "Terra preparada", cp.teto_parceria_terra_preparada_pct)
    if modalidade == "terra_preparada_moradia":
        return (
            'alínea "c"',
            "Terra preparada + moradia",
            cp.teto_parceria_terra_preparada_moradia_pct,
        )
    if modalidade == "conjunto_benfeitorias":
        return (
            'alínea "d"',
            "Conjunto básico de benfeitorias",
            cp.teto_parceria_conjunto_benfeitorias_pct,
        )
    if modalidade == "maquinas_insumos_cria":
        return (
            'alínea "e"',
            "Terra preparada + moradia + benfeitorias + máquinas/sementes/tração ou >50% cria",
            cp.teto_parceria_maquinas_insumos_cria_pct,
        )
    return (
        'alínea "f"',
        "Zonas de pecuária ultra-extensiva (>25% cria + meação leite + comissão ≥5%)",
        cp.teto_parceria_pecuaria_ultra_extensiva_pct,
    )


def _resolver_prazo_minimo_anos(
    atividade: AtividadeContratoAgrario,
    cp: ContratosAgrariosParams,
) -> int:
    if atividade == "lavoura_temporaria":
        return cp.prazo_min_lavoura_temporaria_anos
    if atividade == "pecuaria_pequeno_medio_porte":
        return cp.prazo_min_pecuaria_pequeno_medio_anos
    if atividade == "parceria":
        return cp.prazo_min_parceria_anos
    if atividade == "lavoura_permanente":
        return cp.prazo_min_lavoura_permanente_anos
    if atividade == "pecuaria_grande_porte":
        return cp.prazo_min_pecuaria_grande_anos
    return cp.prazo_min_exploracao_florestal_anos


def _build_contract_ics(
    prazo: PrazoContratoAvaliacao,
    tipo_contrato: str,
) -> tuple[str, str]:
    tipo_label = "Parceria Rural" if tipo_contrato == "parceria" else "Arrendamento Rural"
    fim_iso = prazo.data_fim_referencia.isoformat()
    fim_br = prazo.data_fim_referencia.strftime("%d/%m/%Y")
    lim_br = prazo.data_limite_notificacao.strftime("%d/%m/%Y")

    eventos = [
        EventoCalendarioRural(
            codigo=f"contrato-agrario-lembrete-{tipo_contrato}-{fim_iso}",
            data_limite=prazo.data_lembrete_antecipado,
            competencia=f"Vencimento {fim_br}",
            titulo=(
                f"{tipo_label}: Lembrete antecipado ({prazo.lembrete_antecipado_dias} dias "
                "antes do limite de notificação)"
            ),
            categoria="contrato_agrario",
            criticidade="alta",
            descricao=(
                f"Preparar notificação extrajudicial de retomada ou preferência ({tipo_label}) "
                f"com vencimento em {fim_br}. Prazo final de notificação: {lim_br}."
            ),
            base_legal="Lei nº 4.504/1964, art. 95, IV/V; Decreto nº 59.566/1966, art. 22",
            url_oficial=_URL_DEC_59566,
            provisional=False,
        ),
        EventoCalendarioRural(
            codigo=f"contrato-agrario-notificacao-{tipo_contrato}-{fim_iso}",
            data_limite=prazo.data_limite_notificacao,
            competencia=f"Vencimento {fim_br}",
            titulo=(
                f"{tipo_label}: Data-limite da notificação de retomada/preferência "
                f"({prazo.antecedencia_notificacao_meses} meses)"
            ),
            categoria="contrato_agrario",
            criticidade="critica",
            descricao=(
                f"Último dia da antecedência legal de {prazo.antecedencia_notificacao_meses} "
                f"meses para notificar retomada ou não renovação do contrato com término em "
                f"{fim_br}, evitando renovação compulsória automática por igual prazo."
            ),
            base_legal="Lei nº 4.504/1964, art. 95, IV/V; Decreto nº 59.566/1966, art. 22",
            url_oficial=_URL_DEC_59566,
            provisional=False,
        ),
    ]
    eventos.sort(key=lambda e: (e.data_limite.isoformat(), e.codigo))

    filename = f"notificacao-{tipo_contrato}-{fim_iso}.ics"
    # Alarmes específicos já materializados no evento de -30 dias; mantém alarme na véspera (1 dia).
    ics_content = build_ics_content(
        perfil_label=tipo_label,
        ano=prazo.data_fim_referencia.year,
        eventos=eventos,
        dias_antecedencia=0,
        incluir_vespera=True,
    )
    return filename, ics_content


def _build_citations(provisional_irpf: bool) -> list[LegalCitation]:
    return [
        LegalCitation(
            norma="Lei nº 4.504/1964 (Estatuto da Terra)",
            dispositivo="Arts. 95 e 96 (redação Lei nº 11.443/2007)",
            url_oficial=_URL_LEI_4504,
            resumo=(
                "Define tetos de cota-parte na parceria rural (20% a 75%), teto do arrendamento "
                "(15%/30% do valor cadastral), prazos mínimos e notificação de 6 meses."
            ),
        ),
        LegalCitation(
            norma="Lei nº 11.443/2007",
            dispositivo="Alteração do art. 96, VI do Estatuto da Terra",
            url_oficial=_URL_LEI_11443,
            resumo=(
                "Atualizou as faixas e requisitos materiais para os limites percentuais "
                "de participação do proprietário na parceria rural."
            ),
        ),
        LegalCitation(
            norma="Decreto nº 59.566/1966",
            dispositivo="Arts. 13, II; 17; 18 e 22",
            url_oficial=_URL_DEC_59566,
            resumo=(
                "Regulamenta prazos mínimos (3/5/7 anos), teto do preço do arrendamento, "
                "exigência de fixação em dinheiro (art. 18) e notificação prévia de 6 meses."
            ),
        ),
        LegalCitation(
            norma="Lei nº 8.023/1990 e IN SRF nº 83/2001",
            dispositivo="Atividade Rural PF vs. Aluguel/Arrendamento",
            url_oficial=_URL_LEI_8023,
            resumo=(
                "Parceria legítima (com partilha efetiva de risco) é tributada como atividade "
                "rural (Real vs. 20%); arrendamento é tributado como rendimento de aluguel PF."
            ),
            provisional=provisional_irpf,
        ),
        LegalCitation(
            norma="Lei nº 5.889/1973",
            dispositivo="Vínculo empregatício rural",
            url_oficial=_URL_LEI_5889,
            resumo=(
                "Subordinação direta, pessoalidade e controle de horário em falsa parceria "
                "geram risco de reconhecimento de relação de emprego rural."
            ),
        ),
        LegalCitation(
            norma="Receita Federal do Brasil",
            dispositivo="Tabela anual IRPF e Lei nº 15.270/2025",
            url_oficial=_URL_RECEITA,
            resumo="Referência para simulação do imposto anual estimado do proprietário.",
            provisional=provisional_irpf,
        ),
    ]


def analisar_contrato_agrario(
    payload: ContratoAgrarioInput,
    *,
    params: StatutoryParams | None = None,
    version_or_date: str | date | None = None,
) -> ContratoAgrarioResult:
    """Analisa contratos agrários (arrendamento vs. parceria rural) com aritmética exata."""
    if params is not None and version_or_date is not None:
        raise ValueError("Informe apenas 'params' ou 'version_or_date', não ambos.")

    target_version = version_or_date if version_or_date is not None else payload.versao_normativa
    resolved_params = params if params is not None else load_params(target_version)
    cp = resolved_params.contratos_agrarios
    ip = resolved_params.irpf_rural

    alertas: list[str] = []

    # 1. Teto legal de cota-parte do proprietário na Parceria Rural (art. 96, VI)
    alinea, desc_modalidade, teto_parceria_pct = _resolver_teto_parceria(
        payload.modalidade_parceria, cp
    )
    cota_pct = quantize_pct(payload.cota_parte_pct, places=2)
    teto_parceria_q = quantize_pct(teto_parceria_pct, places=2)
    excede_teto_parceria = cota_pct > teto_parceria_q
    excesso_parceria_pp = (
        quantize_pct(cota_pct - teto_parceria_q, places=2)
        if excede_teto_parceria
        else Decimal("0.00")
    )
    teto_parceria = TetoParceriaAvaliacao(
        modalidade=payload.modalidade_parceria,
        alinea_legal=alinea,
        descricao_modalidade=desc_modalidade,
        teto_legal_pct=teto_parceria_q,
        cota_informada_pct=cota_pct,
        excede_teto=excede_teto_parceria,
        excesso_pp=excesso_parceria_pp,
        base_legal=f"Lei nº 4.504/1964, art. 96, VI, {alinea} (redação Lei nº 11.443/2007)",
    )
    if excede_teto_parceria:
        alertas.append(
            f"RISCO DE NULIDADE PARCIAL: a cota-parte informada ({_fmt_pct_br(cota_pct)}%) "
            f"supera o teto legal de {_fmt_pct_br(teto_parceria_q)}% ({alinea}) em "
            f"{_fmt_pct_br(excesso_parceria_pp)} p.p. (Lei nº 4.504/1964, art. 96, VI)."
        )

    # 2. Teto opcional do preço anual do Arrendamento (art. 95, XII + Dec. 59.566/1966, art. 17)
    valor_arrendamento_exato = (
        payload.valor_arrendamento_anual_brl
        if payload.valor_arrendamento_anual_brl is not None
        else payload.receita_anual_brl
    )
    valor_arrendamento_brl = quantize_brl(valor_arrendamento_exato)
    pct_teto_arr = (
        cp.teto_arrendamento_parcial_intensivo_pct
        if payload.arrendamento_parcial_intensivo
        else cp.teto_arrendamento_geral_pct
    )
    pct_teto_arr_q = quantize_pct(pct_teto_arr, places=2)

    teto_arr_brl: Decimal | None = None
    excede_teto_arr: bool | None = None
    excesso_arr_brl: Decimal | None = None
    valor_cadastral_brl: Decimal | None = None
    if payload.valor_imovel_cadastral_brl is not None:
        valor_cadastral_brl = quantize_brl(payload.valor_imovel_cadastral_brl)
        teto_arr_exato = payload.valor_imovel_cadastral_brl * (pct_teto_arr / CEM)
        teto_arr_brl = quantize_brl(teto_arr_exato)
        excede_teto_arr = valor_arrendamento_brl > teto_arr_brl
        excesso_arr_brl = (
            quantize_brl(valor_arrendamento_brl - teto_arr_brl) if excede_teto_arr else ZERO
        )
        if excede_teto_arr:
            alertas.append(
                f"Preço anual do arrendamento ({format_brl(valor_arrendamento_brl)}) excede o "
                f"teto legal de {_fmt_pct_br(pct_teto_arr_q)}% do valor cadastral "
                f"({format_brl(teto_arr_brl)}) em {format_brl(excesso_arr_brl)} "
                "(Decreto nº 59.566/1966, art. 17)."
            )

    nota_dinheiro = (
        "O preço do arrendamento rural deve ser obrigatoriamente fixado em DINHEIRO "
        "(Decreto nº 59.566/1966, art. 18). Cláusula que fixa pagamento em quantidade fixa "
        "de frutos, sacas ou arrobas é nula/vedada pela jurisprudência do STJ."
    )
    teto_arrendamento = TetoArrendamentoAvaliacao(
        valor_imovel_cadastral_brl=valor_cadastral_brl,
        arrendamento_parcial_intensivo=payload.arrendamento_parcial_intensivo,
        percentual_teto_pct=pct_teto_arr_q,
        teto_anual_brl=teto_arr_brl,
        valor_arrendamento_anual_brl=valor_arrendamento_brl,
        excede_teto=excede_teto_arr,
        excesso_brl=excesso_arr_brl,
        nota_pagamento_em_dinheiro=nota_dinheiro,
        base_legal="Lei nº 4.504/1964, art. 95, XII; Decreto nº 59.566/1966, arts. 17 e 18",
    )
    alertas.append(nota_dinheiro)

    # 3. Prazos mínimos e janela de notificação de 6 meses
    prazo_min_anos = _resolver_prazo_minimo_anos(payload.atividade_contrato, cp)
    data_fim_minima = _add_years_exact(payload.data_inicio, prazo_min_anos)
    cumpre_prazo: bool | None = None
    if payload.data_fim_prevista is not None:
        cumpre_prazo = payload.data_fim_prevista >= data_fim_minima
        data_fim_ref = payload.data_fim_prevista
        if not cumpre_prazo:
            alertas.append(
                f"Prazo previsto ({payload.data_fim_prevista.strftime('%d/%m/%Y')}) é inferior "
                f"ao prazo mínimo legal de {prazo_min_anos} anos "
                f"(término mínimo em {data_fim_minima.strftime('%d/%m/%Y')}). "
                "Pelo Estatuto da Terra, o prazo mínimo legal é irrenunciável."
            )
    else:
        data_fim_ref = data_fim_minima

    data_limite_notif = _sub_months_exact(data_fim_ref, cp.antecedencia_notificacao_meses)
    data_lembrete = data_limite_notif - timedelta(days=cp.lembrete_antecipado_notificacao_dias)
    prazo = PrazoContratoAvaliacao(
        atividade_contrato=payload.atividade_contrato,
        prazo_minimo_anos=prazo_min_anos,
        data_inicio=payload.data_inicio,
        data_fim_minima_legal=data_fim_minima,
        data_fim_prevista=payload.data_fim_prevista,
        data_fim_referencia=data_fim_ref,
        cumpre_prazo_minimo=cumpre_prazo,
        antecedencia_notificacao_meses=cp.antecedencia_notificacao_meses,
        lembrete_antecipado_dias=cp.lembrete_antecipado_notificacao_dias,
        data_limite_notificacao=data_limite_notif,
        data_lembrete_antecipado=data_lembrete,
        base_legal=(
            "Lei nº 4.504/1964, arts. 95, IV/V e 96, I; Decreto nº 59.566/1966, arts. 13, II e 22"
        ),
    )
    alertas.append(
        f"Janela de notificação de retomada/preferência: até "
        f"{data_limite_notif.strftime('%d/%m/%Y')} ({cp.antecedencia_notificacao_meses} meses "
        f"antes de {data_fim_ref.strftime('%d/%m/%Y')}). Sem notificação tempestiva, ocorre "
        "renovação compulsória automática por prazo igual."
    )

    # 4. Detector de risco de "Falsa Parceria"
    motivos: list[str] = []
    if payload.pagamento_fixo_sem_risco:
        motivos.append(
            "Pagamento fixo sem risco produtivo (valor fixo em R$ ou quantidade fixa de "
            "sacas/arrobas independente da safra) descaracteriza a parceria rural."
        )
    if not payload.partilha_prejuizo_caso_fortuito:
        motivos.append(
            "Ausência de partilha de prejuízos em caso fortuito/força maior (seca, geada, "
            "praga) afasta o risco compartilhado exigido pelo art. 96 do Estatuto da Terra."
        )
    if payload.subordinacao_trabalhista:
        motivos.append(
            "Subordinação direta, ordens contínuas, horário ou pessoalidade geram risco de "
            "vínculo empregatício rural (Lei nº 5.889/1973)."
        )
    if excede_teto_parceria:
        motivos.append(
            f"Cota-parte do proprietário ({_fmt_pct_br(cota_pct)}%) ultrapassa o teto legal "
            f"de {_fmt_pct_br(teto_parceria_q)}% ({alinea}) do art. 96, VI do Estatuto da Terra."
        )

    pontuacao = len(motivos)
    nivel_risco: NivelRiscoFalsaParceria
    if pontuacao == 0:
        nivel_risco = "baixo"
    elif payload.pagamento_fixo_sem_risco or payload.subordinacao_trabalhista or pontuacao >= 2:
        nivel_risco = "alto"
    else:
        nivel_risco = "medio"

    alerta_rfb = (
        "Parceria descaracterizada pode ser tributada como ARRENDAMENTO pela Receita Federal "
        "(glosa das deduções de despesas rurais e perda da opção de arbitramento de 20%, com "
        "cobrança da diferença + multa e juros) e gerar passivo trabalhista (Lei nº 5.889/1973) "
        "quando houver subordinação direta."
    )
    if nivel_risco != "baixo":
        alertas.append(f"ALERTA DE FALSA PARCERIA (risco {nivel_risco.upper()}): {alerta_rfb}")

    risco_falsa_parceria = RiscoFalsaParceriaAvaliacao(
        nivel_risco=nivel_risco,
        pontuacao_fatores=pontuacao,
        motivos=motivos,
        alerta_rfb_trabalhista=alerta_rfb,
    )

    # 5. Comparativo IRPF Anual do Proprietário (reuso exato de irpf_lcdpr)
    outras_exato = payload.outras_rendas_tributaveis_anuais_brl
    arrend_combinado = calcular_irpf_anual(valor_arrendamento_exato + outras_exato, ip)
    if outras_exato > Decimal("0"):
        arrend_isolado = calcular_irpf_anual(valor_arrendamento_exato, ip)
    else:
        arrend_isolado = arrend_combinado

    # Reutiliza calcular_irpf_lcdpr passando diretamente a cota anual do proprietário (100% dela)
    parceria_res = calcular_irpf_lcdpr(
        IrpfLcdprInput(
            receita_bruta_anual=payload.receita_anual_brl,
            despesas_custeio_investimento=payload.despesas_anuais_brl,
            prejuizo_acumulado_anterior=payload.prejuizo_acumulado_anterior_brl,
            outras_rendas_tributaveis_anuais=outras_exato,
            exploracao_em_parceria_ou_condominio=False,
            percentual_participacao_pct=Decimal("100.00"),
            versao_normativa=payload.versao_normativa,
        ),
        params=resolved_params,
    )

    if parceria_res.opcao_mais_vantajosa == "resultado_real":
        parceria_melhor_comb = parceria_res.irpf_real.imposto_devido_brl
        parceria_melhor_iso = parceria_res.irpf_rural_isolado_real_brl
    elif parceria_res.opcao_mais_vantajosa == "arbitramento_20":
        parceria_melhor_comb = parceria_res.irpf_arbitrado.imposto_devido_brl
        parceria_melhor_iso = parceria_res.irpf_rural_isolado_arbitrado_brl
    else:
        parceria_melhor_comb = min(
            parceria_res.irpf_real.imposto_devido_brl,
            parceria_res.irpf_arbitrado.imposto_devido_brl,
        )
        parceria_melhor_iso = min(
            parceria_res.irpf_rural_isolado_real_brl,
            parceria_res.irpf_rural_isolado_arbitrado_brl,
        )

    receita_prop_brl = quantize_brl(payload.receita_anual_brl)
    parceria_aliq_efetiva_iso = (
        quantize_pct((parceria_melhor_iso * CEM) / receita_prop_brl, places=2)
        if receita_prop_brl > ZERO
        else Decimal("0.00")
    )

    economia_brl = quantize_brl(arrend_combinado.imposto_devido_brl - parceria_melhor_comb)
    regime_mais_economico: RegimeMaisEconomicoContrato
    if economia_brl > ZERO:
        regime_mais_economico = "parceria_legitima"
    elif economia_brl < ZERO:
        regime_mais_economico = "arrendamento"
    else:
        regime_mais_economico = "empate"

    aviso_condicional = (
        "A tributação como atividade rural (Resultado Real ou arbitramento de 20%) só é válida "
        "se a parceria for REAL e efetivamente executada com partilha de riscos e resultados "
        "(Lei nº 8.023/1990; IN SRF nº 83/2001). Na locação/arrendamento, o rendimento é "
        "tributado integralmente pela tabela progressiva PF, sem dedução de despesas rurais."
    )
    comparativo_irpf = ComparativoIrpfContrato(
        valor_arrendamento_anual_brl=valor_arrendamento_brl,
        arrendamento_irpf_combinado=arrend_combinado,
        arrendamento_irpf_isolado_brl=arrend_isolado.imposto_devido_brl,
        arrendamento_aliquota_efetiva_isolada_pct=arrend_isolado.aliquota_efetiva_pct,
        parceria_legitima=parceria_res,
        parceria_melhor_imposto_combinado_brl=parceria_melhor_comb,
        parceria_melhor_imposto_isolado_brl=parceria_melhor_iso,
        parceria_aliquota_efetiva_isolada_pct=parceria_aliq_efetiva_iso,
        economia_parceria_legitima_brl=economia_brl,
        regime_mais_economico=regime_mais_economico,
        aviso_condicional_parceria=aviso_condicional,
    )

    if ip.provisional:
        alertas.append(
            f"Parâmetros '{resolved_params.meta.version}' [PROVISÓRIO]: a tabela progressiva "
            "anual do IRPF e a redução da Lei nº 15.270/2025 aguardam confirmação para o "
            "ano-calendário 2027."
        )

    # 6. .ics opcional via reutilização direta de calendario_campo.build_ics_content
    ics_filename: str | None = None
    ics_content: str | None = None
    if payload.incluir_ics:
        ics_filename, ics_content = _build_contract_ics(prazo, payload.tipo_contrato)

    return ContratoAgrarioResult(
        versao_parametros=resolved_params.meta.version,
        provisional=cp.provisional or ip.provisional,
        tipo_contrato=payload.tipo_contrato,
        teto_parceria=teto_parceria,
        teto_arrendamento=teto_arrendamento,
        prazo=prazo,
        risco_falsa_parceria=risco_falsa_parceria,
        comparativo_irpf=comparativo_irpf,
        ics_filename=ics_filename,
        ics_content=ics_content,
        alertas=alertas,
        citacoes=_build_citations(ip.provisional),
        aviso_legal=AVISO_LEGAL_CONTRATOS_AGRARIOS,
    )


__all__ = ["analisar_contrato_agrario"]
