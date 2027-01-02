"""Motor determinístico de Energia Elétrica Rural & Irrigação (WBS 11.1).

Aritmética 100% exata com ``Fraction``/``Decimal`` (``ROUND_HALF_UP``) — zero ``float`` e
zero truncamento em mais de 28 dígitos:
- Conversão de potência (cv -> kW via fator TOML ``0,7355``) e ajuste por rendimento do motor.
- Alocação de horas no horário especial com teto legal de ``8h30/dia`` (``8,50 h``).
- Economia mensal/anual TUSD+TE por região x grupo tarifário (REN ANEEL nº 1.000/2021, art. 186).
- Payback simples para investimento em timer/automação/medição.
- Checklist regulatório 2025/2026 (MME 137/2026, REN 1.147/2025, art. 207 e REN 1.162/2026).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

from campo_br.catalog.aneel import (
    ANEEL_AVISO_PADRAO,
    AneelContextoMunicipio,
    get_aneel_municipio,
)
from campo_br.core.citations import LegalCitation
from campo_br.core.money import CEM, ZERO
from campo_br.models.energia_irrigacao import (
    AVISO_LEGAL_ENERGIA_IRRIGACAO,
    ChecklistEnquadramentoItem,
    EnergiaIrrigacaoInput,
    EnergiaIrrigacaoResult,
    StatusChecklistItem,
)
from campo_br.params import EnergiaDescontoRegiaoParams, EnergiaIrrigacaoParams, load_params

_DOZE = Decimal("12")


def _to_fraction(value: Decimal) -> Fraction:
    return Fraction(str(value))


def _round_half_up_frac(fr: Fraction, places: int) -> Decimal:
    scale = 10**places
    scaled = fr * scale
    # ROUND_HALF_UP exato para valores não negativos: (2 * n + d) // (2 * d)
    int_val = (2 * scaled.numerator + scaled.denominator) // (2 * scaled.denominator)
    if places == 0:
        return Decimal(int_val)
    digits = str(int_val).rjust(places + 1, "0")
    dec = Decimal(f"{digits[:-places]}.{digits[-places:]}")
    return dec.copy_abs() if dec == 0 else dec


def _fmt_ptbr(value: Decimal) -> str:
    return format(value, "f").replace(".", ",")


def _fmt_horas_exact(value: Decimal) -> str:
    txt = format(value, "f")
    if "." not in txt:
        return f"{txt},00"
    int_p, frac_p = txt.split(".", 1)
    frac_p = frac_p.rstrip("0")
    if len(frac_p) < 2:
        frac_p = frac_p.ljust(2, "0")
    return f"{int_p},{frac_p}"


def _build_citations(ep: EnergiaIrrigacaoParams) -> list[LegalCitation]:
    return [
        LegalCitation(
            norma="REN ANEEL nº 1.000/2021",
            dispositivo="Arts. 186 e 207 (descontos irrigação/aquicultura e revisão trienal)",
            url_oficial=ep.url_ren_1000,
            resumo=(
                "Define descontos regionais sobre TUSD+TE para 8h30/dia em irrigação e "
                "aquicultura (Grupo A/B: 90%/73%, 80%/67%, 70%/60%) e revisão cadastral "
                f"a cada {ep.revisao_cadastral_anos} anos com aviso prévio de "
                f"{ep.aviso_previo_revisao_meses} meses."
            ),
            provisional=False,
        ),
        LegalCitation(
            norma=(
                "Lei nº 15.235/2025, REN ANEEL nº 1.147/2025 e Portaria Normativa MME nº 137/2026"
            ),
            dispositivo="Flexibilização da janela de 8h30/dia (fora do pico 17h00-21h30)",
            url_oficial=ep.url_lei_15235,
            resumo=ep.nota_flexibilizacao_2026,
            provisional=False,
        ),
        LegalCitation(
            norma="Lei nº 10.438/2002",
            dispositivo="Art. 25, § 3º (incidência sobre bandeira tarifária)",
            url_oficial=ep.url_lei_10438,
            resumo=ep.nota_bandeira_lei_10438,
            provisional=False,
        ),
        LegalCitation(
            norma="Decreto nº 7.891/2013",
            dispositivo="Extinção gradual do desconto geral B2 rural",
            url_oficial=ep.url_decreto_7891,
            resumo=ep.nota_extincao_b2_rural,
            provisional=False,
        ),
        LegalCitation(
            norma="REN ANEEL nº 1.162/2026",
            dispositivo="Inelegibilidade de armazenamento em baterias (BESS)",
            url_oficial=ep.url_ren_1000,
            resumo=ep.nota_bess_ren_1162,
            provisional=False,
        ),
    ]


def _build_checklist(
    inp: EnergiaIrrigacaoInput,
    ep: EnergiaIrrigacaoParams,
) -> list[ChecklistEnquadramentoItem]:
    licenca_ok = (
        inp.possui_licenca_ambiental and inp.possui_outorga_agua
    ) or inp.dispensa_licenca_ou_outorga
    if licenca_ok:
        lic_status: StatusChecklistItem = "ok"
        lic_detalhe = (
            "Dispensa legal informada pelo produtor; mantenha o comprovante de dispensa "
            "arquivado para fiscalização e revisão cadastral."
            if inp.dispensa_licenca_ou_outorga
            and not (inp.possui_licenca_ambiental and inp.possui_outorga_agua)
            else "Licença ambiental e outorga de uso da água informadas como vigentes."
        )
    else:
        lic_status = "pendente"
        lic_detalhe = (
            "Pendente confirmar licença ambiental e outorga de água vigentes (ou dispensa "
            "emitida pelo órgão competente) exigidas pela distribuidora."
        )

    visita_grupo = (
        " No Grupo A é obrigatória visita técnica presencial da distribuidora."
        if inp.grupo_tarifario == "grupo_a"
        else ""
    )

    bess_status: StatusChecklistItem = (
        "bloqueante" if inp.inclui_carregamento_bateria_bess else "ok"
    )
    bess_detalhe = (
        ep.nota_bess_ren_1162
        if inp.inclui_carregamento_bateria_bess
        else "Sem carregamento de baterias (BESS) declarado no circuito com benefício."
    )

    return [
        ChecklistEnquadramentoItem(
            codigo="classe_rural",
            titulo="Subclasse rural ativa (B2 / Grupo A Rural)",
            status="ok" if inp.classe_rural_ativa else "pendente",
            detalhe=(
                "Unidade informada como já enquadrada na classe rural."
                if inp.classe_rural_ativa
                else (
                    "Solicite ou confirme o enquadramento na subclasse rural junto à distribuidora."
                )
            ),
            base_legal="REN ANEEL nº 1.000/2021, arts. 180 e 186",
        ),
        ChecklistEnquadramentoItem(
            codigo="licenciamento_agua",
            titulo="Licença ambiental e outorga de água (ou dispensa)",
            status=lic_status,
            detalhe=lic_detalhe,
            base_legal="REN ANEEL nº 1.000/2021, art. 186",
        ),
        ChecklistEnquadramentoItem(
            codigo="medicao_horarios",
            titulo="Medição dedicada e horários registrados em contrato",
            status="ok" if inp.medicao_separada_ou_programada else "pendente",
            detalhe=(
                "Medição separada/programada declarada. Mantenha os horários acordados "
                f"(contínuos ou em até {ep.max_periodos_flexiveis_mme137} períodos, múltiplos "
                f"de 30 min, fora do pico {ep.janela_pico_vedada_label})."
                if inp.medicao_separada_ou_programada
                else (
                    "É necessário circuito com medição separada/programada e registro em contrato "
                    f"dos horários (antes {ep.janela_historica_label}; agora até "
                    f"{ep.max_periodos_flexiveis_mme137} períodos fora de "
                    f"{ep.janela_pico_vedada_label})."
                )
            ),
            base_legal="Lei nº 15.235/2025; REN ANEEL nº 1.147/2025; Portaria MME nº 137/2026",
        ),
        ChecklistEnquadramentoItem(
            codigo="revisao_trienal",
            titulo=f"Revisão cadastral a cada {ep.revisao_cadastral_anos} anos",
            status="atencao",
            detalhe=(
                f"A distribuidora revisa o cadastro a cada {ep.revisao_cadastral_anos} anos, "
                f"com aviso prévio de {ep.aviso_previo_revisao_meses} meses.{visita_grupo}"
            ),
            base_legal="REN ANEEL nº 1.000/2021, art. 207",
        ),
        ChecklistEnquadramentoItem(
            codigo="elegibilidade_carga_bess",
            titulo="Vedação ao carregamento de baterias (BESS)",
            status=bess_status,
            detalhe=bess_detalhe,
            base_legal="REN ANEEL nº 1.162/2026",
        ),
    ]


def calcular_energia_irrigacao(
    entrada: EnergiaIrrigacaoInput,
    *,
    data_referencia: str | date | None = None,
    aneel_local_dir: Path | None = None,
) -> EnergiaIrrigacaoResult:
    """Calcula consumo, economia TUSD+TE, payback simples e checklist regulatório."""
    ref = data_referencia if data_referencia is not None else entrada.competencia
    params = load_params(ref)
    ep = params.energia_irrigacao

    regiao_cfg: EnergiaDescontoRegiaoParams = getattr(ep.descontos, entrada.regiao_tarifaria)
    desconto_pct = (
        regiao_cfg.grupo_a_pct if entrada.grupo_tarifario == "grupo_a" else regiao_cfg.grupo_b_pct
    )

    cv_kw_f = _to_fraction(ep.cv_para_kw)
    pot_val_f = _to_fraction(entrada.potencia_valor)
    pot_mec_f = pot_val_f * cv_kw_f if entrada.unidade_potencia == "cv" else pot_val_f
    rend_f = _to_fraction(entrada.rendimento_motor_pct) / _to_fraction(CEM)
    pot_ele_f = pot_mec_f / rend_f

    horas_totais_f = _to_fraction(entrada.horas_diarias_totais)
    limite_diario_f = _to_fraction(ep.limite_diario_beneficio_horas)
    if entrada.horas_diarias_beneficio is None:
        horas_solicitadas_f = min(horas_totais_f, limite_diario_f)
        teto_excedido = False
    else:
        horas_solicitadas_f = _to_fraction(entrada.horas_diarias_beneficio)
        teto_excedido = horas_solicitadas_f > limite_diario_f

    horas_aplicadas_f = min(horas_solicitadas_f, limite_diario_f, horas_totais_f)
    horas_fora_f = horas_totais_f - horas_aplicadas_f

    dias_f = Fraction(entrada.dias_mes, 1)
    consumo_total_f = pot_ele_f * horas_totais_f * dias_f
    consumo_ben_f = pot_ele_f * horas_aplicadas_f * dias_f
    consumo_fora_f = consumo_total_f - consumo_ben_f

    referencia_aneel: AneelContextoMunicipio | None = None
    if entrada.code_muni is not None:
        try:
            _, referencia_aneel = get_aneel_municipio(
                entrada.code_muni,
                distribuidora=entrada.distribuidora_sigla,
                local_dir=aneel_local_dir,
            )
        except FileNotFoundError:
            referencia_aneel = None

    usou_tarifa_ref = False
    usou_tarifa_aneel = False
    aneel_fallback_a4_para_b2 = False
    if entrada.tarifa_brl_kwh is not None:
        tarifa_dec = entrada.tarifa_brl_kwh
    elif referencia_aneel is not None:
        dist = referencia_aneel.distribuidora_principal
        if entrada.grupo_tarifario == "grupo_a":
            if dist.a4_verde_fp_brl_kwh is not None:
                tarifa_dec = dist.a4_verde_fp_brl_kwh
            else:
                tarifa_dec = dist.b2_brl_kwh
                aneel_fallback_a4_para_b2 = True
        else:
            tarifa_dec = dist.b2_brl_kwh
        usou_tarifa_aneel = True
    else:
        tarifa_dec = ep.tarifa_referencia_default_brl_kwh
        usou_tarifa_ref = True

    tarifa_f = _to_fraction(tarifa_dec)
    desc_frac_f = _to_fraction(desconto_pct) / _to_fraction(CEM)

    custo_sem_mensal = _round_half_up_frac(consumo_total_f * tarifa_f, 2)
    economia_mensal = _round_half_up_frac(consumo_ben_f * tarifa_f * desc_frac_f, 2)
    custo_com_mensal = max(ZERO, custo_sem_mensal - economia_mensal)

    custo_sem_anual = _round_half_up_frac(_to_fraction(custo_sem_mensal * _DOZE), 2)
    economia_anual = _round_half_up_frac(_to_fraction(economia_mensal * _DOZE), 2)
    custo_com_anual = _round_half_up_frac(_to_fraction(custo_com_mensal * _DOZE), 2)

    alertas: list[str] = []
    if usou_tarifa_ref:
        alertas.append(
            f"Foi utilizada a tarifa mediana ilustrativa de R$ {_fmt_ptbr(tarifa_dec)}/kWh "
            "(editável). Informe a tarifa cheia da sua distribuidora para estimativa personalizada."
        )
    if referencia_aneel is not None:
        dist = referencia_aneel.distribuidora_principal
        reh_txt = f" ({dist.reh})" if dist.reh else ""
        if usou_tarifa_aneel:
            mod_lbl = (
                "A4 Verde Fora Ponta"
                if entrada.grupo_tarifario == "grupo_a" and not aneel_fallback_a4_para_b2
                else "B2 Rural Convencional"
            )
            fb_txt = (
                " (sem A4 Verde Fora Ponta homologada; aplicado fallback B2 Rural)"
                if aneel_fallback_a4_para_b2
                else ""
            )
            alertas.append(
                f"Tarifa homologada ANEEL {dist.sigla}{reh_txt} — {mod_lbl}: "
                f"R$ {_fmt_ptbr(tarifa_dec)}/kWh (vigência {dist.vigencia_inicio}){fb_txt}."
            )
        else:
            alertas.append(
                f"Tarifa manual informada prevaleceu sobre a referência ANEEL {dist.sigla}"
                f"{reh_txt} (B2 Rural: R$ {_fmt_ptbr(dist.b2_brl_kwh)}/kWh)."
            )
        alertas.append(ANEEL_AVISO_PADRAO)
    if teto_excedido:
        assert entrada.horas_diarias_beneficio is not None
        sol_txt = _fmt_horas_exact(entrada.horas_diarias_beneficio)
        lim_txt = _fmt_ptbr(_round_half_up_frac(limite_diario_f, 2))
        alertas.append(
            f"As horas solicitadas no horário especial ({sol_txt} h/dia) "
            f"excedem o teto legal de {lim_txt} h/dia (8h30/dia). "
            "O desconto foi aplicado até o limite legal; o excedente foi calculado na tarifa cheia."
        )
    if entrada.horas_diarias_beneficio is not None and horas_solicitadas_f > horas_totais_f:
        alertas.append(
            "As horas com benefício informadas superam o total de horas diárias de operação "
            "e foram limitadas às horas totais."
        )
    if entrada.inclui_carregamento_bateria_bess:
        alertas.append(ep.nota_bess_ren_1162)

    investimento_dec: Decimal | None = None
    payback_meses: Decimal | None = None
    if entrada.investimento_automacao_brl is not None:
        investimento_dec = _round_half_up_frac(_to_fraction(entrada.investimento_automacao_brl), 2)
        if investimento_dec > ZERO:
            if economia_mensal > ZERO:
                payback_meses = _round_half_up_frac(
                    _to_fraction(investimento_dec) / _to_fraction(economia_mensal),
                    2,
                )
            else:
                alertas.append(
                    "Não foi possível calcular o payback simples porque a economia mensal "
                    "estimada é R$ 0,00."
                )
        else:
            alertas.append(
                "Investimento de automação/adequação informado é zero (R$ 0,00); "
                "payback simples não aplicável."
            )

    alertas.append(ep.nota_flexibilizacao_2026)
    alertas.append(ep.nota_bandeira_lei_10438)
    alertas.append(
        "Tarifas finais variam por distribuidora, bandeira tarifária e tributos (ICMS, PIS e "
        "COFINS); no Grupo A há cobrança específica de demanda contratada."
    )

    nota_formula = (
        f"P_mec (kW) = P_cv * {_fmt_ptbr(ep.cv_para_kw)} (quando em cv); "
        "P_el (kW) = P_mec / (rendimento / 100); "
        "Consumo (kWh/mês) = P_el * horas/dia * dias/mês; "
        "Economia = Consumo_benefício * Tarifa * (Desconto% / 100)."
    )

    return EnergiaIrrigacaoResult(
        versao_parametros=params.meta.version,
        provisional=ep.provisional,
        atividade=entrada.atividade,
        regiao_tarifaria=entrada.regiao_tarifaria,
        regiao_nome=regiao_cfg.nome,
        grupo_tarifario=entrada.grupo_tarifario,
        unidade_potencia=entrada.unidade_potencia,
        potencia_informada=_round_half_up_frac(pot_val_f, 4),
        rendimento_motor_pct=_round_half_up_frac(_to_fraction(entrada.rendimento_motor_pct), 2),
        potencia_mecanica_kw=_round_half_up_frac(pot_mec_f, 4),
        potencia_eletrica_kw=_round_half_up_frac(pot_ele_f, 4),
        dias_mes=entrada.dias_mes,
        horas_diarias_totais=_round_half_up_frac(horas_totais_f, 2),
        horas_diarias_beneficio_solicitadas=_round_half_up_frac(horas_solicitadas_f, 2),
        horas_beneficio_limite_legal=_round_half_up_frac(limite_diario_f, 2),
        horas_beneficio_aplicadas=_round_half_up_frac(horas_aplicadas_f, 2),
        horas_fora_beneficio=_round_half_up_frac(horas_fora_f, 2),
        teto_horas_excedido=teto_excedido,
        tarifa_brl_kwh=_round_half_up_frac(tarifa_f, 4),
        usou_tarifa_referencia=usou_tarifa_ref,
        desconto_pct=_round_half_up_frac(_to_fraction(desconto_pct), 2),
        consumo_mensal_total_kwh=_round_half_up_frac(consumo_total_f, 2),
        consumo_mensal_beneficio_kwh=_round_half_up_frac(consumo_ben_f, 2),
        consumo_mensal_fora_kwh=_round_half_up_frac(consumo_fora_f, 2),
        custo_sem_beneficio_mensal_brl=custo_sem_mensal,
        economia_mensal_brl=economia_mensal,
        custo_com_beneficio_mensal_brl=custo_com_mensal,
        economia_anual_brl=economia_anual,
        custo_sem_beneficio_anual_brl=custo_sem_anual,
        custo_com_beneficio_anual_brl=custo_com_anual,
        investimento_automacao_brl=investimento_dec,
        payback_simples_meses=payback_meses,
        revisao_cadastral_anos=ep.revisao_cadastral_anos,
        aviso_previo_revisao_meses=ep.aviso_previo_revisao_meses,
        max_periodos_flexiveis_mme137=ep.max_periodos_flexiveis_mme137,
        nota_formula=nota_formula,
        nota_extincao_b2_rural=ep.nota_extincao_b2_rural,
        checklist_enquadramento=_build_checklist(entrada, ep),
        referencia_aneel=referencia_aneel,
        alertas=alertas,
        citacoes=_build_citations(ep),
        aviso_legal=AVISO_LEGAL_ENERGIA_IRRIGACAO,
    )


__all__ = ["calcular_energia_irrigacao"]
