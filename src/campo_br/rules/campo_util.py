"""Motor determinístico do Canivete Agronômico Offline (WBS 10.3).

Aritmética 100% exata com ``Decimal`` (``ROUND_HALF_UP``) e ``Fraction`` para o teto
exato de viagens de tanque — zero ``float`` e zero arredondamento intermediário:
- Calagem (saturação por bases IAC e Al³⁺ / Ca+Mg 5ª Aproximação).
- Semeadura (valor cultural, sementes/m, sementes/ha, kg/ha e kg total).
- Calibração hidráulica de pulverizador (L/ha, autonomia ha/tanque, viagens inteiras).
- Conversão exata de medidas agrárias regionais (área em ha; massa em kg).
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from typing import Literal

from campo_br.core.citations import LegalCitation
from campo_br.core.money import CEM, ZERO
from campo_br.models.campo_util import (
    AVISO_LEGAL_CAMPO_UTIL,
    UNIDADES_AREA,
    UNIDADES_MASSA,
    CalagemInput,
    CalagemResult,
    CalibracaoCaldaInput,
    CalibracaoCaldaResult,
    CampoUtilInput,
    CampoUtilResult,
    ConversaoAgrariaInput,
    ConversaoAgrariaResult,
    SemeaduraInput,
    SemeaduraResult,
)
from campo_br.params import CampoUtilParams, load_params

_Q2 = Decimal("0.01")
_Q4 = Decimal("0.0001")
_Q6 = Decimal("0.000001")
_GRAMAS_POR_KG = Decimal("1000")
_MIL_SEMENTES = Decimal("1000")
_FATOR_PMS_KG = _GRAMAS_POR_KG * _MIL_SEMENTES  # 1_000_000
_MAX_SAFE_INT = 9_007_199_254_740_991


def _q(value: Decimal, quantum: Decimal) -> Decimal:
    rounded = value.quantize(quantum, rounding=ROUND_HALF_UP)
    return rounded.copy_abs() if rounded == 0 else rounded


def _q2(value: Decimal) -> Decimal:
    return _q(value, _Q2)


def _q4(value: Decimal) -> Decimal:
    return _q(value, _Q4)


def _q6(value: Decimal) -> Decimal:
    return _q(value, _Q6)


def _fmt_ptbr(value: Decimal) -> str:
    return format(value, "f").replace(".", ",")


def _to_fraction(value: Decimal) -> Fraction:
    return Fraction(str(value))


def _ceil_fraction(frac: Fraction) -> int:
    if frac <= 0:
        return 0
    return (frac.numerator + frac.denominator - 1) // frac.denominator


def _build_citations(cp: CampoUtilParams) -> list[LegalCitation]:
    return [
        LegalCitation(
            norma="Lei nº 14.785/2023",
            dispositivo="Receita Agronômica e prescrição de defensivos agrícolas",
            url_oficial=cp.url_lei_14785,
            resumo=(
                "Exige Receita Agronômica emitida por profissional habilitado para aplicação "
                "de defensivos agrícolas. O cálculo de calibração deste módulo é estritamente "
                "físico/hidráulico (L/ha)."
            ),
            provisional=False,
        ),
        LegalCitation(
            norma="Boletim Técnico 100 do IAC",
            dispositivo="Método de saturação por bases para calagem",
            url_oficial=cp.url_iac,
            resumo=(
                "Fórmula clássica (CTC em cmolc/dm³): NC (t/ha) = ((V2 - V1) * CTC) / PRNT; "
                "equivale a ((V2 - V1) * CTC_mmolc) / "
                f"({_fmt_ptbr(cp.calagem_divisor_prnt)} * PRNT) "
                f"com 1 cmolc/dm³ = {_fmt_ptbr(cp.calagem_divisor_prnt)} mmolc/dm³."
            ),
            provisional=cp.provisional,
        ),
        LegalCitation(
            norma="5ª Aproximação (CFSEMG) / Embrapa Solos",
            dispositivo="Método Al³⁺ / Ca+Mg, semeadura e calibração hidráulica",
            url_oficial=cp.url_embrapa,
            resumo=(
                f"Defaults referenciais editáveis Y={_fmt_ptbr(cp.al_mg_fator_default)} e "
                f"X={_fmt_ptbr(cp.ca_mg_minimo_default)}; "
                f"constante de pulverização={_fmt_ptbr(cp.calibracao_fator_constante)}; "
                f"1 ha = {_fmt_ptbr(cp.semeadura_fator_gramas_ha)} m²."
            ),
            provisional=cp.provisional,
        ),
    ]


def _calcular_calagem(inp: CalagemInput, cp: CampoUtilParams) -> tuple[CalagemResult, list[str]]:
    alertas: list[str] = []
    divisor_prnt = cp.calagem_divisor_prnt
    nota_educativa: str | None = None
    y_utilizado: Decimal | None = None
    x_utilizado: Decimal | None = None
    fator_default_provisional = False

    if inp.metodo == "saturacao_bases":
        assert inp.v1_pct is not None
        assert inp.v2_pct is not None
        assert inp.ctc_cmolc_dm3 is not None
        if inp.v2_pct <= inp.v1_pct:
            nc_frac = Fraction(0, 1)
            nota_educativa = (
                "A saturação por bases desejada (V2) é menor ou igual à saturação atual (V1): "
                "necessidade de calagem calculada igual a 0,0000 t/ha."
            )
            alertas.append(nota_educativa)
        else:
            # 1 cmolc/dm³ = calagem_divisor_prnt (10) mmolc/dm³ -> ((V2 - V1) * CTC_cmolc) / PRNT
            ctc_mmolc_f = _to_fraction(inp.ctc_cmolc_dm3) * _to_fraction(divisor_prnt)
            nc_frac = (_to_fraction(inp.v2_pct - inp.v1_pct) * ctc_mmolc_f) / (
                _to_fraction(divisor_prnt) * _to_fraction(inp.prnt_pct)
            )
        nota_formula = (
            "NC = ((V2 - V1) * CTC) / PRNT [Boletim Técnico 100 IAC; CTC em cmolc/dm³, t/ha]."
        )
    else:
        assert inp.al_cmolc_dm3 is not None
        assert inp.ca_mg_cmolc_dm3 is not None
        used_default_y = inp.y_fator is None
        used_default_x = inp.x_meta_ca_mg is None
        y_utilizado = inp.y_fator if inp.y_fator is not None else cp.al_mg_fator_default
        x_utilizado = inp.x_meta_ca_mg if inp.x_meta_ca_mg is not None else cp.ca_mg_minimo_default
        fator_default_provisional = used_default_y or used_default_x
        deficit_ca_mg = max(ZERO, x_utilizado - inp.ca_mg_cmolc_dm3)
        base_expr = _to_fraction(y_utilizado) * _to_fraction(inp.al_cmolc_dm3) + _to_fraction(
            deficit_ca_mg
        )
        nc_frac = base_expr * (_to_fraction(CEM) / _to_fraction(inp.prnt_pct))
        if nc_frac == 0:
            nota_educativa = (
                "Com Al³⁺ = 0 e Ca+Mg acima da meta X, a necessidade de calagem "
                "pelo método Al³⁺ / Ca+Mg é 0,0000 t/ha."
            )
            alertas.append(nota_educativa)
        if fator_default_provisional:
            alertas.append(cp.nota_al_mg_metodo)
        nota_formula = (
            "NC = (Y * Al + max(0, X - (Ca + Mg))) * (100 / PRNT) "
            f"[5ª Aproximação; Y={_fmt_ptbr(_q2(y_utilizado))}, X={_fmt_ptbr(_q2(x_utilizado))}]."
        )

    nc_t_ha = _round_half_up_frac(nc_frac, 4)
    total_t: Decimal | None = None
    if inp.area_ha is not None:
        total_t = _round_half_up_frac(nc_frac * _to_fraction(inp.area_ha), 4)

    alertas.append(
        "Calagem depende de análise laboratorial recente de solo (profundidade 0-20 cm / 20-40 cm) "
        "e recomendação de engenheiro agrônomo."
    )

    return (
        CalagemResult(
            metodo=inp.metodo,
            necessidade_t_ha=nc_t_ha,
            prnt_pct=_q2(inp.prnt_pct),
            area_ha=_q4(inp.area_ha) if inp.area_ha is not None else None,
            necessidade_total_t=total_t,
            y_fator_utilizado=_q2(y_utilizado) if y_utilizado is not None else None,
            x_meta_ca_mg_utilizado=_q2(x_utilizado) if x_utilizado is not None else None,
            fator_default_provisional=fator_default_provisional,
            nota_formula=nota_formula,
            nota_educativa=nota_educativa,
        ),
        alertas,
    )


def _calcular_semeadura(inp: SemeaduraInput, cp: CampoUtilParams) -> SemeaduraResult:
    area_m2_ha = _to_fraction(cp.semeadura_fator_gramas_ha)  # 10_000 m² / ha
    esp_f = _to_fraction(inp.espacamento_linhas_m)
    germ_f = _to_fraction(inp.germinacao_pct)
    pur_f = _to_fraction(inp.pureza_pct)
    pms_f = _to_fraction(inp.pms_gramas)
    cem_f = Fraction(100, 1)

    metros_ha_f = area_m2_ha / esp_f
    vc_pct_f = (germ_f * pur_f) / cem_f
    vc_frac_f = vc_pct_f / cem_f  # (G * P) / 10_000

    modo: Literal["populacao_ha", "sementes_metro"]
    if inp.populacao_desejada_plantas_ha is not None:
        modo = "populacao_ha"
        pop_f = _to_fraction(inp.populacao_desejada_plantas_ha)
        sem_viaveis_m_f = pop_f / metros_ha_f
        sem_brutas_m_f = sem_viaveis_m_f / vc_frac_f
        sem_brutas_ha_f = sem_brutas_m_f * metros_ha_f
        plantas_esp_ha_f = pop_f
    else:
        assert inp.sementes_por_metro_linear is not None
        modo = "sementes_metro"
        sem_brutas_m_f = _to_fraction(inp.sementes_por_metro_linear)
        sem_brutas_ha_f = sem_brutas_m_f * metros_ha_f
        sem_viaveis_m_f = sem_brutas_m_f * vc_frac_f
        plantas_esp_ha_f = sem_brutas_ha_f * vc_frac_f

    kg_ha_f = (sem_brutas_ha_f * pms_f) / _to_fraction(_FATOR_PMS_KG)

    kg_total: Decimal | None = None
    if inp.area_ha is not None:
        kg_total_f = kg_ha_f * _to_fraction(inp.area_ha)
        kg_total = _round_half_up_frac(kg_total_f, 4)

    nota_formula = (
        f"VC% = (G * P) / 100; metros/ha = {_fmt_ptbr(cp.semeadura_fator_gramas_ha)} / e; "
        "kg/ha = (sementes brutas/ha * PMS) / 1.000.000."
    )

    return SemeaduraResult(
        modo=modo,
        valor_cultural_pct=_round_half_up_frac(vc_pct_f, 2),
        metros_lineares_por_ha=_round_half_up_frac(metros_ha_f, 2),
        sementes_viaveis_m=_round_half_up_frac(sem_viaveis_m_f, 4),
        sementes_brutas_m=_round_half_up_frac(sem_brutas_m_f, 4),
        sementes_brutas_ha=_round_half_up_frac(sem_brutas_ha_f, 2),
        plantas_esperadas_ha=_round_half_up_frac(plantas_esp_ha_f, 2),
        kg_por_ha=_round_half_up_frac(kg_ha_f, 4),
        area_ha=_q4(inp.area_ha) if inp.area_ha is not None else None,
        kg_total=kg_total,
        nota_formula=nota_formula,
    )


def _round_half_up_frac(fr: Fraction, places: int) -> Decimal:
    scale = 10**places
    scaled = fr * scale
    # ROUND_HALF_UP for non-negative values: (2 * n + d) // (2 * d)
    int_val = (2 * scaled.numerator + scaled.denominator) // (2 * scaled.denominator)
    if places == 0:
        return Decimal(int_val)
    # Build Decimal from exact string digits so Python's 28-digit context never truncates.
    digits = str(int_val).rjust(places + 1, "0")
    dec = Decimal(f"{digits[:-places]}.{digits[-places:]}")
    return dec.copy_abs() if dec == 0 else dec


def _calcular_calibracao(
    inp: CalibracaoCaldaInput, cp: CampoUtilParams
) -> tuple[CalibracaoCaldaResult, list[str]]:
    fator_f = _to_fraction(cp.calibracao_fator_constante)
    q_f = _to_fraction(inp.vazao_bico_l_min)
    v_f = _to_fraction(inp.velocidade_km_h)
    e_f = _to_fraction(inp.espacamento_bicos_m)

    vol_l_ha_f = (q_f * fator_f) / (v_f * e_f)
    vol_l_ha = _round_half_up_frac(vol_l_ha_f, 4)

    autonomia: Decimal | None = None
    if inp.volume_tanque_l is not None:
        tanque_f = _to_fraction(inp.volume_tanque_l)
        autonomia = _round_half_up_frac(tanque_f / vol_l_ha_f, 4)

    volume_total_l: Decimal | None = None
    tanques_exato: Decimal | None = None
    tanques_inteiro: int | None = None
    if inp.area_ha is not None:
        area_f = _to_fraction(inp.area_ha)
        vol_total_f = vol_l_ha_f * area_f
        volume_total_l = _round_half_up_frac(vol_total_f, 2)
        if inp.volume_tanque_l is not None:
            tanques_f = vol_total_f / _to_fraction(inp.volume_tanque_l)
            tanques_exato = _round_half_up_frac(tanques_f, 4)
            tanques_inteiro = _ceil_fraction(tanques_f)
            if tanques_inteiro > _MAX_SAFE_INT:
                raise ValueError(
                    "Número de viagens de tanque excede o limite inteiro seguro "
                    f"({_MAX_SAFE_INT}); revise vazão, velocidade, espaçamento, tanque ou área."
                )

    nota_formula = (
        f"V (L/ha) = (q * {_fmt_ptbr(cp.calibracao_fator_constante)}) / (v * e), "
        "com q em L/min, v em km/h e e em m."
    )
    alertas = [cp.nota_calibracao_lei_14785]

    return (
        CalibracaoCaldaResult(
            volume_calda_l_ha=vol_l_ha,
            volume_tanque_l=_q2(inp.volume_tanque_l) if inp.volume_tanque_l is not None else None,
            autonomia_ha_tanque=autonomia,
            area_ha=_q4(inp.area_ha) if inp.area_ha is not None else None,
            volume_total_l=volume_total_l,
            tanques_necessarios=tanques_exato,
            tanques_viagens_inteiras=tanques_inteiro,
            nota_formula=nota_formula,
            nota_lei_14785=cp.nota_calibracao_lei_14785,
        ),
        alertas,
    )


def _calcular_conversao(inp: ConversaoAgrariaInput, cp: CampoUtilParams) -> ConversaoAgrariaResult:
    valor_f = _to_fraction(inp.valor)
    unidade_base: Literal["hectare", "quilograma"]
    conversoes: dict[str, Decimal]
    if inp.categoria == "area":
        unidade_base = "hectare"
        fatores_area = cp.area_fatores_ha.model_dump()
        origem_f = _to_fraction(fatores_area[inp.unidade_origem])
        base_f = valor_f * origem_f
        conversoes = {
            u: _round_half_up_frac(base_f / _to_fraction(fatores_area[u]), 6) for u in UNIDADES_AREA
        }
    else:
        unidade_base = "quilograma"
        fatores_massa = cp.massa_fatores_kg.model_dump()
        origem_f = _to_fraction(fatores_massa[inp.unidade_origem])
        base_f = valor_f * origem_f
        conversoes = {
            u: _round_half_up_frac(base_f / _to_fraction(fatores_massa[u]), 6)
            for u in UNIDADES_MASSA
        }

    return ConversaoAgrariaResult(
        categoria=inp.categoria,
        unidade_origem=inp.unidade_origem,
        valor_origem=_q6(inp.valor),
        unidade_base=unidade_base,
        valor_base=_round_half_up_frac(base_f, 6),
        conversoes=conversoes,
        nota_conversao=cp.nota_conversao_regional,
    )


def calcular_campo_util(
    entrada: CampoUtilInput,
    *,
    data_referencia: str | date | None = None,
) -> CampoUtilResult:
    """Executa o Canivete Agronômico Offline (calagem, semeadura, calibração e/ou conversão)."""
    ref = data_referencia if data_referencia is not None else entrada.competencia
    params = load_params(ref)
    cp = params.campo_util

    alertas: list[str] = []
    calagem_res: CalagemResult | None = None
    semeadura_res: SemeaduraResult | None = None
    calibracao_res: CalibracaoCaldaResult | None = None
    conversao_res: ConversaoAgrariaResult | None = None

    if entrada.calagem is not None:
        calagem_res, cal_alertas = _calcular_calagem(entrada.calagem, cp)
        alertas.extend(cal_alertas)
    if entrada.semeadura is not None:
        semeadura_res = _calcular_semeadura(entrada.semeadura, cp)
    if entrada.calibracao is not None:
        calibracao_res, calib_alertas = _calcular_calibracao(entrada.calibracao, cp)
        alertas.extend(calib_alertas)
    if entrada.conversao is not None:
        conversao_res = _calcular_conversao(entrada.conversao, cp)

    return CampoUtilResult(
        versao_parametros=params.meta.version,
        provisional=cp.provisional,
        calagem=calagem_res,
        semeadura=semeadura_res,
        calibracao=calibracao_res,
        conversao=conversao_res,
        alertas=alertas,
        citacoes=_build_citations(cp),
        aviso_legal=AVISO_LEGAL_CAMPO_UTIL,
    )


__all__ = ["calcular_campo_util"]
