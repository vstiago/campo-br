"""Motor determinístico IRPF Atividade Rural (Real vs. 20%) e obrigatoriedade LCDPR.

Implementado com aritmética exata (``Decimal`` / ``ROUND_HALF_UP``) e parâmetros
normativos carregados exclusivamente dos arquivos TOML via ``load_params``:

- Resultado Real: Lei nº 8.023/1990 (arts. 4º, 5º e 14) - compensação de prejuízo
  fiscal da atividade rural até 100% do resultado positivo (sem trava de 30%).
- Arbitramento de 20%: Lei nº 9.250/1995, art. 18 - não permite compensar prejuízo
  de anos anteriores nem apura prejuízo para compensação futura.
- Tabela anual e redução: Lei nº 15.270/2025 (art. 11-A da Lei nº 9.250/1995).
- LCDPR: IN RFB nº 1.848/2018 e nº 1.903/2019 (estritamente acima do limite anual,
  apurado pela cota individual de cada produtor em parceria ou condomínio).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from campo_br.core.citations import AVISO_LEGAL_CAMPO, LegalCitation
from campo_br.core.money import CEM, ONE, ZERO, format_brl, quantize_brl, quantize_pct
from campo_br.models.irpf_lcdpr import (
    ChecklistDespesaItem,
    EstimativaIrpfAnual,
    IrpfLcdprInput,
    IrpfLcdprResult,
    OpcaoIrpfRural,
)
from campo_br.params import IrpfRuralParams, StatutoryParams, load_params

_URL_LEI_8023 = "https://www.planalto.gov.br/ccivil_03/leis/l8023.htm"
_URL_LEI_9250 = "https://www.planalto.gov.br/ccivil_03/leis/l9250.htm"
_URL_IN_83 = "https://www.gov.br/receitafederal/pt-br"
_URL_LCDPR = "https://www.gov.br/receitafederal/pt-br"


def _fmt_pct_br(value: Decimal) -> str:
    return f"{value}".replace(".", ",")


def _build_checklist_despesas() -> list[ChecklistDespesaItem]:
    """Checklist educativo de despesas e investimentos (regime de caixa rural)."""
    return [
        ChecklistDespesaItem(
            categoria="custeio",
            item="Sementes, fertilizantes, corretivos e defensivos",
            dedutivel=True,
            regra_pratica=(
                "Dedutíveis no mês do efetivo pagamento (regime de caixa), comprovados por "
                "nota fiscal emitida em nome do produtor."
            ),
            base_legal="Lei nº 8.023/1990, art. 4º; IN SRF nº 83/2001, art. 7º",
        ),
        ChecklistDespesaItem(
            categoria="custeio",
            item="Mão de obra, encargos trabalhistas e serviços terceirizados rurais",
            dedutivel=True,
            regra_pratica=(
                "Salários, 13º, férias, INSS/FGTS do empregado rural e prestação de serviços "
                "ligados diretamente à exploração entram na data do pagamento."
            ),
            base_legal="IN SRF nº 83/2001, art. 7º",
        ),
        ChecklistDespesaItem(
            categoria="investimento",
            item="Tratores, colheitadeiras, implementos e benfeitorias",
            dedutivel=True,
            regra_pratica=(
                "Considerados investimentos integrais na atividade rural no mês do pagamento "
                "(dispensa depreciação no livro-caixa rural)."
            ),
            base_legal="Lei nº 8.023/1990, art. 4º, § 2º; IN SRF nº 83/2001, art. 8º",
        ),
        ChecklistDespesaItem(
            categoria="financeiro",
            item="Juros e encargos de custeio ou investimento rural",
            dedutivel=True,
            regra_pratica=(
                "Os juros efetivamente pagos em financiamentos rurais são dedutíveis; "
                "o principal financiado segue a regra de aquisição/pagamento do bem."
            ),
            base_legal="IN SRF nº 83/2001, arts. 8º e 11",
        ),
        ChecklistDespesaItem(
            categoria="nao_dedutivel",
            item="Aquisição de terra nua",
            dedutivel=False,
            regra_pratica=(
                "Não é investimento dedutível na apuração da atividade rural; compõe o custo "
                "de aquisição para eventual apuração de ganho de capital."
            ),
            base_legal="IN SRF nº 83/2001, art. 8º, § 2º",
        ),
        ChecklistDespesaItem(
            categoria="nao_dedutivel",
            item="Despesas pessoais ou da família e amortização de empréstimo sem bem vinculado",
            dedutivel=False,
            regra_pratica=(
                "Gastos sem vínculo com a exploração rural e parcelas de dívida fora das "
                "hipóteses de investimento/custeio não entram no livro-caixa rural."
            ),
            base_legal="IN SRF nº 83/2001, art. 9º",
        ),
    ]


def calcular_irpf_anual(base_brl: Decimal, ip: IrpfRuralParams) -> EstimativaIrpfAnual:
    """Aplica a tabela progressiva anual e a redução da Lei nº 15.270/2025."""
    base = quantize_brl(base_brl)
    if base <= ZERO:
        return EstimativaIrpfAnual(
            base_calculo_brl=ZERO,
            faixa_aliquota_pct=Decimal("0.00"),
            parcela_deduzir_brl=ZERO,
            imposto_tabela_brl=ZERO,
            reducao_lei_15270_brl=ZERO,
            imposto_devido_brl=ZERO,
            aliquota_efetiva_pct=Decimal("0.00"),
        )

    faixa_selecionada = ip.tabela_progressiva_anual[-1]
    for faixa in ip.tabela_progressiva_anual:
        if faixa.base_max is None or base <= faixa.base_max:
            faixa_selecionada = faixa
            break

    imposto_tabela_bruto = (base * faixa_selecionada.aliquota_pct) / CEM - (
        faixa_selecionada.parcela_deduzir
    )
    imposto_tabela = max(ZERO, quantize_brl(imposto_tabela_bruto))

    if base <= ip.reducao_anual_teto_isencao:
        reducao_max = quantize_brl(ip.reducao_anual_valor_isencao_max)
    elif base <= ip.reducao_anual_limite_superior:
        reducao_calc = quantize_brl(
            ip.reducao_anual_constante_a - (ip.reducao_anual_coeficiente_b * base)
        )
        reducao_max = max(ZERO, reducao_calc)
    else:
        reducao_max = ZERO

    reducao_aplicada = min(imposto_tabela, reducao_max)
    imposto_devido = max(ZERO, imposto_tabela - reducao_aplicada)
    aliquota_efetiva = quantize_pct((imposto_devido * CEM) / base, places=2)

    return EstimativaIrpfAnual(
        base_calculo_brl=base,
        faixa_aliquota_pct=quantize_pct(faixa_selecionada.aliquota_pct, places=2),
        parcela_deduzir_brl=quantize_brl(faixa_selecionada.parcela_deduzir),
        imposto_tabela_brl=imposto_tabela,
        reducao_lei_15270_brl=reducao_aplicada,
        imposto_devido_brl=imposto_devido,
        aliquota_efetiva_pct=aliquota_efetiva,
    )


_calcular_irpf_anual = calcular_irpf_anual


def _build_citations(ip: IrpfRuralParams) -> list[LegalCitation]:
    return [
        LegalCitation(
            norma="Lei nº 8.023/1990",
            dispositivo="Arts. 4º, 5º e 14",
            url_oficial=_URL_LEI_8023,
            resumo=(
                "Apuração do resultado real da atividade rural e compensação integral de "
                "prejuízos de anos anteriores (sem trava de 30% na pessoa física)."
            ),
        ),
        LegalCitation(
            norma="Lei nº 9.250/1995",
            dispositivo="Art. 18",
            url_oficial=_URL_LEI_9250,
            resumo=(
                "Opção pelo arbitramento de 20% sobre a receita bruta da atividade rural "
                "quando não há opção pelo resultado real ou para maior economia tributária."
            ),
        ),
        LegalCitation(
            norma="Lei nº 15.270/2025",
            dispositivo="Art. 11-A da Lei nº 9.250/1995",
            url_oficial=_URL_LEI_9250,
            resumo=(
                "Redução anual do IRPF até o teto de transição "
                f"({format_brl(ip.reducao_anual_teto_isencao)} a "
                f"{format_brl(ip.reducao_anual_limite_superior)})."
            ),
            provisional=ip.provisional,
        ),
        LegalCitation(
            norma="IN SRF nº 83/2001",
            dispositivo="Arts. 7º a 11",
            url_oficial=_URL_IN_83,
            resumo=(
                "Regime de caixa na atividade rural: critérios de dedutibilidade de custeio, "
                "investimentos e bens não dedutíveis (como terra nua)."
            ),
        ),
        LegalCitation(
            norma="IN RFB nº 1.848/2018 e IN RFB nº 1.903/2019",
            dispositivo="Obrigatoriedade do LCDPR",
            url_oficial=_URL_LCDPR,
            resumo=(
                "Obrigatoriedade do Livro Caixa Digital do Produtor Rural (LCDPR) para "
                "receita bruta anual individual estritamente superior a "
                f"{format_brl(ip.limite_lcdpr_anual)}."
            ),
        ),
    ]


def calcular_irpf_lcdpr(
    payload: IrpfLcdprInput,
    *,
    params: StatutoryParams | None = None,
    version_or_date: str | date | None = None,
) -> IrpfLcdprResult:
    """Compara Resultado Real vs. Arbitramento de 20%, estima IRPF anual e checa LCDPR."""
    if params is not None and version_or_date is not None:
        raise ValueError("Informe apenas 'params' ou 'version_or_date', não ambos.")

    target_version = version_or_date if version_or_date is not None else payload.versao_normativa
    resolved_params = params if params is not None else load_params(target_version)
    ip = resolved_params.irpf_rural

    alertas: list[str] = []

    if payload.exploracao_em_parceria_ou_condominio:
        pct_aplicado = payload.percentual_participacao_pct
        fator = pct_aplicado / CEM
        alertas.append(
            f"Exploração em parceria/condomínio: participação de {_fmt_pct_br(pct_aplicado)}% "
            "aplicada sem arredondamento intermediário sobre receita e despesas. No LCDPR, o "
            f"limite de {format_brl(ip.limite_lcdpr_anual)} é verificado individualmente pela "
            "cota de receita bruta de cada produtor (RFB Perguntas e Respostas LCDPR)."
        )
    else:
        pct_aplicado = Decimal("100.00")
        fator = ONE
        if payload.percentual_participacao_pct != Decimal("100"):
            alertas.append(
                "Como a opção de parceria ou condomínio está desmarcada, foi considerado 100% "
                "da receita e despesas informadas. Ative a opção de parceria/condomínio para "
                "ratear automaticamente pelo percentual de participação."
            )

    # Cálculos exatos sem arredondamento intermediário
    receita_produtor_exata = payload.receita_bruta_anual * fator
    despesas_produtor_exata = payload.despesas_custeio_investimento * fator
    prejuizo_anterior_exato = payload.prejuizo_acumulado_anterior
    outras_rendas_exato = payload.outras_rendas_tributaveis_anuais

    resultado_bruto_real_exato = receita_produtor_exata - despesas_produtor_exata

    # Resultado Real (Lei nº 8.023/1990): compensação integral sem trava de 30%
    if resultado_bruto_real_exato <= Decimal("0"):
        prejuizo_exercicio_exato = -resultado_bruto_real_exato
        prejuizo_compensado_real_exato = Decimal("0")
        base_tributavel_real_exata = Decimal("0")
        novo_prejuizo_acumulado_exato = prejuizo_anterior_exato + prejuizo_exercicio_exato
    else:
        prejuizo_exercicio_exato = Decimal("0")
        prejuizo_compensado_real_exato = min(resultado_bruto_real_exato, prejuizo_anterior_exato)
        base_tributavel_real_exata = resultado_bruto_real_exato - prejuizo_compensado_real_exato
        novo_prejuizo_acumulado_exato = prejuizo_anterior_exato - prejuizo_compensado_real_exato

    # Arbitramento 20% (Lei nº 9.250/1995, art. 18): sem compensação de prejuízos
    base_tributavel_arbitrada_exata = receita_produtor_exata * (
        ip.percentual_arbitramento_pct / CEM
    )

    receita_produtor_brl = quantize_brl(receita_produtor_exata)
    despesas_produtor_brl = quantize_brl(despesas_produtor_exata)
    resultado_bruto_real_brl = quantize_brl(resultado_bruto_real_exato)
    prejuizo_exercicio_brl = quantize_brl(prejuizo_exercicio_exato)
    prejuizo_compensado_real_brl = quantize_brl(prejuizo_compensado_real_exato)
    novo_prejuizo_acumulado_real_brl = quantize_brl(novo_prejuizo_acumulado_exato)
    base_tributavel_real_brl = quantize_brl(base_tributavel_real_exata)
    base_tributavel_arbitrada_brl = quantize_brl(base_tributavel_arbitrada_exata)
    outras_rendas_brl = quantize_brl(outras_rendas_exato)

    # Estimativa combinada (base rural + outras rendas)
    irpf_real = _calcular_irpf_anual(base_tributavel_real_exata + outras_rendas_exato, ip)
    irpf_arbitrado = _calcular_irpf_anual(base_tributavel_arbitrada_exata + outras_rendas_exato, ip)

    # Estimativa isolada da parcela rural (idêntica à combinada quando outras_rendas == 0)
    if outras_rendas_brl > ZERO:
        irpf_rural_isolado_real_brl = _calcular_irpf_anual(
            base_tributavel_real_exata, ip
        ).imposto_devido_brl
        irpf_rural_isolado_arbitrado_brl = _calcular_irpf_anual(
            base_tributavel_arbitrada_exata, ip
        ).imposto_devido_brl
    else:
        irpf_rural_isolado_real_brl = irpf_real.imposto_devido_brl
        irpf_rural_isolado_arbitrado_brl = irpf_arbitrado.imposto_devido_brl

    diferenca_base_tributavel_brl = abs(base_tributavel_real_brl - base_tributavel_arbitrada_brl)

    if irpf_real.imposto_devido_brl < irpf_arbitrado.imposto_devido_brl:
        opcao_mais_vantajosa: OpcaoIrpfRural = "resultado_real"
        economia_estimada_irpf_brl = (
            irpf_arbitrado.imposto_devido_brl - irpf_real.imposto_devido_brl
        )
    elif irpf_arbitrado.imposto_devido_brl < irpf_real.imposto_devido_brl:
        opcao_mais_vantajosa = "arbitramento_20"
        economia_estimada_irpf_brl = (
            irpf_real.imposto_devido_brl - irpf_arbitrado.imposto_devido_brl
        )
    else:
        opcao_mais_vantajosa = "empate"
        economia_estimada_irpf_brl = ZERO

    # Obrigatoriedades (estritamente maior que o limite legal)
    lcdpr_obrigatorio = receita_produtor_exata > ip.limite_lcdpr_anual
    acima_referencia_daa_rural = receita_produtor_exata > ip.limite_obrigatoriedade_irpf_rural

    if prejuizo_anterior_exato > Decimal("0") and opcao_mais_vantajosa == "arbitramento_20":
        alertas.append(
            "ATENÇÃO: Há prejuízo acumulado anterior informado, mas a opção sugerida é o "
            "arbitramento de 20%. Quem opta pelo arbitramento NÃO pode compensar prejuízos "
            "de anos anteriores neste exercício nem acumular prejuízo do ano corrente "
            "(Lei nº 9.250/1995, art. 18)."
        )
    elif prejuizo_compensado_real_brl > ZERO:
        alertas.append(
            f"No resultado real, foi compensado {format_brl(prejuizo_compensado_real_brl)} "
            "de prejuízo acumulado anterior (na atividade rural PF não existe trava de 30%)."
        )

    if prejuizo_exercicio_brl > ZERO:
        alertas.append(
            f"Resultado real negativo apurou prejuízo do exercício de "
            f"{format_brl(prejuizo_exercicio_brl)}, acumulando saldo de "
            f"{format_brl(novo_prejuizo_acumulado_real_brl)} para compensação futura."
        )

    if lcdpr_obrigatorio:
        alertas.append(
            f"LCDPR OBRIGATÓRIO: a receita bruta individual estimada "
            f"({format_brl(receita_produtor_brl)}) supera estritamente "
            f"{format_brl(ip.limite_lcdpr_anual)} (IN RFB nº 1.848/2018 e nº 1.903/2019). "
            "Nunca envie arquivos LCDPR brutos para ferramentas públicas."
        )

    if acima_referencia_daa_rural:
        alertas.append(
            f"Receita bruta individual acima do valor de referência da DAA atividade rural "
            f"({format_brl(ip.limite_obrigatoriedade_irpf_rural)}). Confirme as demais "
            "hipóteses de obrigatoriedade na IN RFB anual do exercício."
        )

    if ip.provisional:
        alertas.append(
            f"Parâmetros '{resolved_params.meta.version}' [PROVISÓRIO]: tabela progressiva "
            "anual e redução da Lei nº 15.270/2025 referem-se à DAA exercício 2027 "
            "(ano-calendário 2026) e aguardam eventual atualização para o ano-calendário 2027."
        )

    alertas.append(
        "No regime de caixa rural, despesas pagas com financiamento rural observam a "
        "data de pagamento ou regra específica da operação (IN SRF nº 83/2001)."
    )
    alertas.append(
        "Premissa conservadora: o teto estatutário de redução da Lei nº 15.270/2025 "
        f"({format_brl(ip.reducao_anual_valor_isencao_max)}) não aplica automaticamente o "
        "desconto simplificado anual (20%, até R$ 17.640,00) nesta simulação."
    )

    return IrpfLcdprResult(
        versao_parametros=resolved_params.meta.version,
        provisional=ip.provisional,
        nota_normativa=ip.nota_normativa,
        exploracao_em_parceria_ou_condominio=payload.exploracao_em_parceria_ou_condominio,
        percentual_participacao_aplicado_pct=quantize_pct(pct_aplicado, places=2),
        receita_produtor_brl=receita_produtor_brl,
        despesas_produtor_brl=despesas_produtor_brl,
        prejuizo_acumulado_anterior_brl=quantize_brl(prejuizo_anterior_exato),
        outras_rendas_tributaveis_anuais_brl=outras_rendas_brl,
        resultado_bruto_real_brl=resultado_bruto_real_brl,
        prejuizo_exercicio_real_brl=prejuizo_exercicio_brl,
        prejuizo_compensado_real_brl=prejuizo_compensado_real_brl,
        novo_prejuizo_acumulado_real_brl=novo_prejuizo_acumulado_real_brl,
        base_tributavel_real_brl=base_tributavel_real_brl,
        percentual_arbitramento_pct=quantize_pct(ip.percentual_arbitramento_pct, places=2),
        base_tributavel_arbitrada_brl=base_tributavel_arbitrada_brl,
        prejuizo_compensado_arbitrado_brl=ZERO,
        irpf_real=irpf_real,
        irpf_arbitrado=irpf_arbitrado,
        irpf_rural_isolado_real_brl=irpf_rural_isolado_real_brl,
        irpf_rural_isolado_arbitrado_brl=irpf_rural_isolado_arbitrado_brl,
        opcao_mais_vantajosa=opcao_mais_vantajosa,
        economia_estimada_irpf_brl=economia_estimada_irpf_brl,
        diferenca_base_tributavel_brl=diferenca_base_tributavel_brl,
        limite_lcdpr_anual_brl=quantize_brl(ip.limite_lcdpr_anual),
        lcdpr_obrigatorio=lcdpr_obrigatorio,
        limite_obrigatoriedade_irpf_rural_brl=quantize_brl(ip.limite_obrigatoriedade_irpf_rural),
        acima_referencia_daa_rural=acima_referencia_daa_rural,
        checklist_despesas=_build_checklist_despesas(),
        alertas=alertas,
        citacoes=_build_citations(ip),
        aviso_legal=AVISO_LEGAL_CAMPO,
    )


__all__ = ["calcular_irpf_anual", "calcular_irpf_lcdpr"]
