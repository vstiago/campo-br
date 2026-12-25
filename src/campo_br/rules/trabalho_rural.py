"""Motor determinístico trabalhista rural (Lei nº 5.889/1973 e FGTS).

Implementado exclusivamente com aritmética ``Decimal`` (``ROUND_HALF_UP``) e sem
arredondamento intermediário:

- Adicional noturno rural de 25% com hora cheia de 60 minutos (lavoura 21h-05h,
  pecuária 20h-04h).
- Descontos in natura de moradia (teto 20%) e alimentação (teto 25%) calculados
  sobre o salário mínimo vigente (art. 9º da Lei nº 5.889/1973) — nunca sobre o
  salário contratual.
- Estimativa de contrato por safra (FGTS 8%, 13º proporcional e férias + 1/3
  proporcionais, com aviso sobre ausência de multa de 40% no término normal e
  indenização do art. 479 da CLT na rescisão antecipada sem justa causa).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from campo_br.core.citations import AVISO_LEGAL_CAMPO, LegalCitation
from campo_br.core.money import CEM, format_brl, quantize_brl
from campo_br.models.trabalho_rural import (
    EstimativaSafraResult,
    TrabalhoRuralInput,
    TrabalhoRuralResult,
)
from campo_br.params import StatutoryParams, load_params

_URL_LEI_5889 = "https://www.planalto.gov.br/ccivil_03/leis/l5889.htm"
_URL_DEC_10854 = "https://www.planalto.gov.br/ccivil_03/_ato2019-2022/2021/decreto/d10854.htm"
_URL_LEI_8036 = "https://www.planalto.gov.br/ccivil_03/leis/l8036consol.htm"
_URL_CLT = "https://www.planalto.gov.br/ccivil_03/decreto-lei/del5452.htm"

_MESES_ANO = Decimal("12")
_FATOR_FERIAS_NUM = Decimal("4")
_FATOR_FERIAS_DEN = Decimal("36")  # (meses / 12) * (4 / 3) = meses * 4 / 36


def _fmt_pct_br(value: Decimal) -> str:
    return format(value, "f").replace(".", ",")


def _build_citacoes(params: StatutoryParams) -> list[LegalCitation]:
    tp = params.trabalho_rural
    return [
        LegalCitation(
            norma="Lei nº 5.889/1973",
            dispositivo="Arts. 7º, 9º e 14",
            url_oficial=_URL_LEI_5889,
            resumo=(
                "Define trabalho noturno rural (lavoura 21h-05h, pecuária 20h-04h), hora cheia "
                "de 60 minutos, adicional de 25%, descontos máximos sobre o salário mínimo "
                "(20% moradia e 25% alimentação) e contrato de safra."
            ),
            provisional=tp.provisional,
        ),
        LegalCitation(
            norma="Decreto nº 10.854/2021",
            dispositivo="Disposições sobre trabalho rural",
            url_oficial=_URL_DEC_10854,
            resumo="Consolida normas infralegais trabalhistas aplicáveis ao meio rural.",
            provisional=tp.provisional,
        ),
        LegalCitation(
            norma="Lei nº 8.036/1990",
            dispositivo="Art. 15 (CF/1988, art. 7º, III)",
            url_oficial=_URL_LEI_8036,
            resumo=(
                "Estende o FGTS de 8% ao trabalhador rural, substituindo a indenização de 1/12 "
                "prevista originalmente no art. 14 da Lei nº 5.889/1973."
            ),
            provisional=tp.provisional,
        ),
        LegalCitation(
            norma="CLT (Decreto-Lei nº 5.452/1943)",
            dispositivo="Art. 479 (aplicação subsidiária)",
            url_oficial=_URL_CLT,
            resumo=(
                "Indenização pela metade da remuneração restante em caso de rescisão antecipada "
                "sem justa causa de contrato por prazo determinado/safra."
            ),
            provisional=False,
        ),
    ]


def calcular_trabalho_rural(
    inp: TrabalhoRuralInput,
    *,
    version_or_date: str | date | None = None,
) -> TrabalhoRuralResult:
    """Calcula adicional noturno rural, descontos in natura sobre SM e contrato de safra."""
    target_version: str | date = (
        version_or_date if version_or_date is not None else inp.versao_normativa
    )
    params = load_params(target_version)
    tp = params.trabalho_rural
    sm = params.salario_minimo.valor

    if inp.tipo_atividade == "lavoura":
        janela_label = f"{tp.lavoura_inicio_hora:02d}h00 às {tp.lavoura_fim_hora:02d}h00"
    else:
        janela_label = f"{tp.pecuaria_inicio_hora:02d}h00 às {tp.pecuaria_fim_hora:02d}h00"

    sal = inp.salario_base_mensal
    div = Decimal(inp.divisor_horas_mes)
    ad_pct = tp.adicional_noturno_pct
    horas = inp.horas_noturnas_mes

    # Aritmetica exata multiplicando antes de dividir para zero drift intermediario.
    valor_hora_normal = quantize_brl(sal / div)
    valor_adicional_por_hora = quantize_brl((sal * ad_pct) / (div * CEM))
    valor_hora_noturna_total = quantize_brl((sal * (CEM + ad_pct)) / (div * CEM))
    total_adicional_noturno_mes = quantize_brl((sal * horas * ad_pct) / (div * CEM))
    remuneracao_mensal_estimada = quantize_brl(sal + total_adicional_noturno_mes)

    # Descontos in natura sobre o salario minimo vigente (art. 9o da Lei no 5.889/1973).
    teto_moradia_valor = quantize_brl((sm * tp.desconto_max_moradia_pct) / CEM)
    teto_alimentacao_valor = quantize_brl((sm * tp.desconto_max_alimentacao_pct) / CEM)
    desconto_moradia_valor = quantize_brl((sm * inp.desconto_moradia_pct) / CEM)
    desconto_alimentacao_valor = quantize_brl((sm * inp.desconto_alimentacao_pct) / CEM)
    desconto_moradia_excede_limite = inp.desconto_moradia_pct > tp.desconto_max_moradia_pct
    desconto_alimentacao_excede_limite = (
        inp.desconto_alimentacao_pct > tp.desconto_max_alimentacao_pct
    )

    alertas: list[str] = []

    if params.salario_minimo.provisional:
        alertas.append(
            f"O salário mínimo de referência ({format_brl(sm)}) nesta versão normativa é "
            "provisório; os tetos de moradia e alimentação serão atualizados após decreto oficial."
        )

    if desconto_moradia_excede_limite:
        alertas.append(
            f"Desconto de moradia ({_fmt_pct_br(inp.desconto_moradia_pct)}% do salário mínimo) "
            f"excede o limite legal de {_fmt_pct_br(tp.desconto_max_moradia_pct)}% "
            f"({format_brl(teto_moradia_valor)}) previsto no art. 9º, 'a', da Lei nº 5.889/1973."
        )

    if desconto_alimentacao_excede_limite:
        alertas.append(
            f"Desconto de alimentação ({_fmt_pct_br(inp.desconto_alimentacao_pct)}% do salário "
            f"mínimo) excede o limite legal de {_fmt_pct_br(tp.desconto_max_alimentacao_pct)}% "
            f"({format_brl(teto_alimentacao_valor)}) previsto no art. 9º, 'b', "
            "da Lei nº 5.889/1973."
        )

    alertas.append(
        "Os descontos de moradia e alimentação incidem sempre sobre o salário mínimo vigente "
        f"({format_brl(sm)}), nunca sobre o salário contratual, e exigem autorização prévia "
        "do trabalhador (salvo moradia em caráter coletivo não descontável)."
    )

    if horas > Decimal("0"):
        alertas.append(
            "Quando habitual, o adicional noturno gera reflexos em DSR (descanso semanal "
            "remunerado), 13º salário, férias + 1/3 e FGTS. Este simulador inclui o adicional "
            "na base de 13º, férias e FGTS da safra; o DSR depende do calendário mensal de "
            "dias úteis, domingos e feriados."
        )

    estimativa_safra: EstimativaSafraResult | None = None
    if inp.contrato_safra and inp.meses_safra > 0:
        meses_dec = Decimal(inp.meses_safra)
        fgts_pct = tp.fgts_pct
        remun_exata = sal + total_adicional_noturno_mes
        fgts_mensal = quantize_brl((remun_exata * fgts_pct) / CEM)
        fgts_total_safra = quantize_brl((remun_exata * fgts_pct * meses_dec) / CEM)
        decimo_terceiro_prop = quantize_brl((remun_exata * meses_dec) / _MESES_ANO)
        # (remun * meses / 12) * (4 / 3) = remun * meses * 4 / 36 sem arredondar intermediario
        ferias_mais_terco_prop = quantize_brl(
            (remun_exata * meses_dec * _FATOR_FERIAS_NUM) / _FATOR_FERIAS_DEN
        )
        total_normal = quantize_brl(
            fgts_total_safra + decimo_terceiro_prop + ferias_mais_terco_prop
        )

        estimativa_safra = EstimativaSafraResult(
            meses_safra=inp.meses_safra,
            remuneracao_base_mensal_brl=quantize_brl(remun_exata),
            fgts_pct=fgts_pct,
            fgts_mensal_brl=fgts_mensal,
            fgts_total_safra_brl=fgts_total_safra,
            decimo_terceiro_prop_brl=decimo_terceiro_prop,
            ferias_mais_terco_prop_brl=ferias_mais_terco_prop,
            total_estimado_rescisao_normal_brl=total_normal,
            nota_multa_fgts=(
                "No término normal do contrato de safra não há multa de 40% sobre o FGTS nem "
                "aviso prévio (saque integral liberado). Em rescisão antecipada sem justa causa "
                "por iniciativa do empregador aplica-se a indenização do art. 479 da CLT "
                "(metade da remuneração restante até o fim previsto). O FGTS de "
                f"{_fmt_pct_br(fgts_pct)}% substitui a indenização de 1/12 do art. 14 da "
                "Lei nº 5.889/1973 (CF/1988, art. 7º, III)."
            ),
            nota_avos=(
                "Para 13º salário e férias proporcionais, a fração igual ou superior a 15 dias "
                "trabalhados no mês conta como 1/12 avo integral."
            ),
        )
    elif inp.contrato_safra and inp.meses_safra == 0:
        alertas.append(
            "Contrato de safra marcado, mas duração informada é 0 mês — informe de 1 a 24 meses "
            "para estimar FGTS, 13º e férias proporcionais."
        )

    comparativo_urbano_nota = (
        f"No trabalho rural (Lei nº 5.889/1973, art. 7º), o adicional noturno é de "
        f"{_fmt_pct_br(ad_pct)}% com hora cheia de {tp.hora_noturna_minutos} minutos. "
        "Na CLT urbana o adicional é de 20%, porém a hora noturna é reduzida (52min30s), "
        "e a janela urbana é das 22h00 às 05h00."
    )

    return TrabalhoRuralResult(
        versao_parametros=params.meta.version,
        provisional=tp.provisional or params.salario_minimo.provisional,
        salario_minimo_referencia_brl=sm,
        salario_minimo_provisional=params.salario_minimo.provisional,
        tipo_atividade=inp.tipo_atividade,
        janela_noturna_label=janela_label,
        hora_noturna_minutos=tp.hora_noturna_minutos,
        adicional_noturno_pct=ad_pct,
        divisor_horas_mes=inp.divisor_horas_mes,
        horas_noturnas_mes=horas,
        valor_hora_normal=valor_hora_normal,
        valor_adicional_por_hora=valor_adicional_por_hora,
        total_adicional_noturno_mes=total_adicional_noturno_mes,
        valor_hora_noturna_total=valor_hora_noturna_total,
        remuneracao_mensal_estimada=remuneracao_mensal_estimada,
        desconto_moradia_pct=inp.desconto_moradia_pct,
        desconto_moradia_valor=desconto_moradia_valor,
        desconto_moradia_limite_pct=tp.desconto_max_moradia_pct,
        teto_moradia_valor=teto_moradia_valor,
        desconto_moradia_excede_limite=desconto_moradia_excede_limite,
        desconto_alimentacao_pct=inp.desconto_alimentacao_pct,
        desconto_alimentacao_valor=desconto_alimentacao_valor,
        desconto_alimentacao_limite_pct=tp.desconto_max_alimentacao_pct,
        teto_alimentacao_valor=teto_alimentacao_valor,
        desconto_alimentacao_excede_limite=desconto_alimentacao_excede_limite,
        comparativo_urbano_nota=comparativo_urbano_nota,
        estimativa_safra=estimativa_safra,
        alertas=alertas,
        citacoes=_build_citacoes(params),
        aviso_legal=AVISO_LEGAL_CAMPO,
    )


__all__ = ["calcular_trabalho_rural"]
