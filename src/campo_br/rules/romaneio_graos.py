"""Motor determinístico de Conferência de Romaneio & Desconto de Grãos (WBS 10.1).

Aplica exclusivamente aritmética exata com ``Decimal`` e ``ROUND_HALF_UP`` (zero ``float``),
sem arredondamento intermediário nos fatores de perda:
- Quebra de umidade oficial: ``QU = (Ui - Uf) / (100 - Uf)`` quando ``Ui > Uf`` (0% caso contrário).
- Excesso de impureza e avariados sobre os limites base da IN MAPA (ou contratuais).
- Aplicação sequencial (cascata) na ordem escolhida vs. comparativo educativo linear.
- Quebra técnica mensal composta de armazenagem: ``(1 - qt_mensal)^meses``.
- Conferência de divergência contra o peso líquido do romaneio (kg, sacas de 60 kg e R$).
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from campo_br.core.citations import LegalCitation
from campo_br.core.money import CEM, ONE, ZERO, quantize_brl, quantize_pct
from campo_br.models.romaneio_graos import (
    AVISO_LEGAL_ROMANEIO_GRAOS,
    ComparativoCascataLinear,
    ConferenciaRomaneioResumo,
    EnquadramentoMapaResumo,
    EtapaDescontoRomaneio,
    RomaneioGraosInput,
    RomaneioGraosResult,
    StatusConferenciaRomaneio,
)
from campo_br.params import RomaneioGraosCulturaParams, RomaneioGraosParams, load_params

_URL_LEI_9972 = "https://www.planalto.gov.br/ccivil_03/leis/l9972.htm"
_Q2 = Decimal("0.01")
_Q4 = Decimal("0.0001")
_DEC_ZERO = Decimal("0")


def _q2(value: Decimal) -> Decimal:
    rounded = value.quantize(_Q2, rounding=ROUND_HALF_UP)
    return rounded.copy_abs() if rounded == 0 else rounded


def _q4(value: Decimal) -> Decimal:
    rounded = value.quantize(_Q4, rounding=ROUND_HALF_UP)
    return rounded.copy_abs() if rounded == 0 else rounded


def _fmt_ptbr(value: Decimal) -> str:
    return format(value, "f").replace(".", ",")


def _get_cultura_params(
    rp: RomaneioGraosParams,
    codigo: str,
) -> RomaneioGraosCulturaParams:
    for item in rp.culturas:
        if item.codigo == codigo:
            return item
    raise ValueError(f"Cultura não configurada nos parâmetros de romaneio: {codigo!r}.")


def _build_citations(
    cultura: RomaneioGraosCulturaParams,
    rp: RomaneioGraosParams,
) -> list[LegalCitation]:
    return [
        LegalCitation(
            norma="Lei nº 9.972/2000",
            dispositivo="Classificação obrigatória de produtos vegetais",
            url_oficial=_URL_LEI_9972,
            resumo=(
                "Estabelece a classificação oficial de produtos vegetais, subprodutos e resíduos "
                "de valor econômico por entidade habilitada/credenciada junto ao MAPA."
            ),
            provisional=False,
        ),
        LegalCitation(
            norma=cultura.norma,
            dispositivo=cultura.referencia_tipo,
            url_oficial=cultura.url_oficial,
            resumo=(
                f"Limites referenciais para {cultura.nome}: "
                f"umidade {_fmt_ptbr(cultura.umidade_base_pct)}%, "
                f"impureza {_fmt_ptbr(cultura.impureza_base_pct)}%, "
                f"avariados {_fmt_ptbr(cultura.avariados_base_pct)}%."
            ),
            provisional=cultura.provisional,
        ),
        LegalCitation(
            norma="Fórmula física de quebra de umidade e quebra técnica",
            dispositivo="Padrão técnico de secagem e armazenagem (CONAB/MAPA)",
            url_oficial=cultura.url_oficial,
            resumo=f"{rp.nota_formula_umidade} {rp.nota_quebra_tecnica}",
            provisional=rp.provisional,
        ),
    ]


def _avaliar_enquadramento_mapa(
    inp: RomaneioGraosInput,
    cultura: RomaneioGraosCulturaParams,
) -> tuple[EnquadramentoMapaResumo, list[str]]:
    itens_acima: list[str] = []
    alertas: list[str] = []

    if inp.umidade_pct > cultura.umidade_base_pct:
        itens_acima.append(
            f"Umidade {_fmt_ptbr(inp.umidade_pct)}% acima do padrão base "
            f"({_fmt_ptbr(cultura.umidade_base_pct)}%)."
        )
    if inp.impureza_pct > cultura.impureza_base_pct:
        itens_acima.append(
            f"Impureza {_fmt_ptbr(inp.impureza_pct)}% acima do limite base "
            f"({_fmt_ptbr(cultura.impureza_base_pct)}%)."
        )
    if inp.avariados_pct > cultura.avariados_base_pct:
        itens_acima.append(
            f"Avariados {_fmt_ptbr(inp.avariados_pct)}% acima do limite base "
            f"({_fmt_ptbr(cultura.avariados_base_pct)}%)."
        )

    if cultura.ardidos_max_pct is not None and inp.ardidos_pct > cultura.ardidos_max_pct:
        msg = (
            f"Grãos ardidos/queimados ({_fmt_ptbr(inp.ardidos_pct)}%) acima do sublimite "
            f"referencial ({_fmt_ptbr(cultura.ardidos_max_pct)}%) da {cultura.norma}. "
            "Verificado apenas como alerta de enquadramento (sem dupla contagem com avariados)."
        )
        itens_acima.append(msg)
        alertas.append(msg)

    if (
        cultura.esverdeados_max_pct is not None
        and inp.esverdeados_pct > cultura.esverdeados_max_pct
    ):
        msg = (
            f"Grãos esverdeados ({_fmt_ptbr(inp.esverdeados_pct)}%) acima do sublimite "
            f"referencial ({_fmt_ptbr(cultura.esverdeados_max_pct)}%) da {cultura.norma}. "
            "Pode implicar desclassificação ou deságio comercial."
        )
        itens_acima.append(msg)
        alertas.append(msg)

    if cultura.quebrados_max_pct is not None and inp.quebrados_pct > cultura.quebrados_max_pct:
        msg = (
            f"Grãos quebrados/partidos ({_fmt_ptbr(inp.quebrados_pct)}%) acima do sublimite "
            f"referencial ({_fmt_ptbr(cultura.quebrados_max_pct)}%) da {cultura.norma}."
        )
        itens_acima.append(msg)
        alertas.append(msg)

    if itens_acima:
        alertas.append(
            "Lote com índice(s) acima do padrão base de referência: confira a amostragem "
            "representativa (calador/homogeneizador) e exija laudo assinado por classificador "
            "habilitado (Lei nº 9.972/2000)."
        )

    return (
        EnquadramentoMapaResumo(
            cultura=cultura.codigo,
            cultura_nome=cultura.nome,
            norma=cultura.norma,
            referencia_tipo=cultura.referencia_tipo,
            provisional=cultura.provisional,
            dentro_padrao_base=len(itens_acima) == 0,
            itens_acima_limite=itens_acima,
            observacao=cultura.observacao,
        ),
        alertas,
    )


def conferir_romaneio_graos(
    entrada: RomaneioGraosInput,
    *,
    version_or_date: str | date | None = None,
) -> RomaneioGraosResult:
    """Confere descontos de umidade, impureza, avariados e quebra técnica em romaneio de grãos."""
    ref = version_or_date if version_or_date is not None else entrada.competencia
    params = load_params(ref)
    rp = params.romaneio_graos
    cultura = _get_cultura_params(rp, entrada.cultura)

    saca_kg = rp.saca_kg
    peso_carga_exact = entrada.peso_bruto_kg - entrada.tara_kg

    umidade_base = (
        entrada.umidade_base_pct
        if entrada.umidade_base_pct is not None
        else cultura.umidade_base_pct
    )
    impureza_base = (
        entrada.impureza_base_pct
        if entrada.impureza_base_pct is not None
        else cultura.impureza_base_pct
    )
    avariados_base = (
        entrada.avariados_base_pct
        if entrada.avariados_base_pct is not None
        else cultura.avariados_base_pct
    )
    qt_mensal_pct = (
        entrada.quebra_tecnica_mensal_pct
        if entrada.quebra_tecnica_mensal_pct is not None
        else rp.quebra_tecnica_padrao_mensal_pct
    )

    # Fórmula física oficial de perda de massa por secagem (sem arredondamento intermediário)
    if entrada.umidade_pct > umidade_base:
        taxa_umidade = (entrada.umidade_pct - umidade_base) / (CEM - umidade_base)
    else:
        taxa_umidade = _DEC_ZERO

    excesso_impureza_pct = max(_DEC_ZERO, entrada.impureza_pct - impureza_base)
    excesso_avariados_pct = max(_DEC_ZERO, entrada.avariados_pct - avariados_base)
    taxa_impureza = excesso_impureza_pct / CEM
    taxa_avariados = excesso_avariados_pct / CEM

    if entrada.ordem_aplicacao == "umidade_impureza_avariados":
        ordem_etapas: tuple[tuple[str, Decimal, str], ...] = (
            (
                "umidade",
                taxa_umidade,
                f"QU = ({_fmt_ptbr(entrada.umidade_pct)} - {_fmt_ptbr(umidade_base)}) "
                f"/ (100 - {_fmt_ptbr(umidade_base)})"
                if taxa_umidade > 0
                else "Umidade dentro da base contratual/MAPA (sem desconto).",
            ),
            (
                "impureza",
                taxa_impureza,
                f"Excesso de {_fmt_ptbr(excesso_impureza_pct)} p.p. acima de "
                f"{_fmt_ptbr(impureza_base)}%."
                if taxa_impureza > 0
                else "Impureza dentro da tolerância base (sem desconto).",
            ),
            (
                "avariados",
                taxa_avariados,
                f"Excesso de {_fmt_ptbr(excesso_avariados_pct)} p.p. acima de "
                f"{_fmt_ptbr(avariados_base)}%."
                if taxa_avariados > 0
                else "Avariados dentro da tolerância base (sem desconto).",
            ),
        )
    else:
        ordem_etapas = (
            (
                "impureza",
                taxa_impureza,
                f"Excesso de {_fmt_ptbr(excesso_impureza_pct)} p.p. acima de "
                f"{_fmt_ptbr(impureza_base)}%."
                if taxa_impureza > 0
                else "Impureza dentro da tolerância base (sem desconto).",
            ),
            (
                "umidade",
                taxa_umidade,
                f"QU = ({_fmt_ptbr(entrada.umidade_pct)} - {_fmt_ptbr(umidade_base)}) "
                f"/ (100 - {_fmt_ptbr(umidade_base)})"
                if taxa_umidade > 0
                else "Umidade dentro da base contratual/MAPA (sem desconto).",
            ),
            (
                "avariados",
                taxa_avariados,
                f"Excesso de {_fmt_ptbr(excesso_avariados_pct)} p.p. acima de "
                f"{_fmt_ptbr(avariados_base)}%."
                if taxa_avariados > 0
                else "Avariados dentro da tolerância base (sem desconto).",
            ),
        )

    # Cálculo sequencial (cascata) exato
    peso_cascata_corrente = peso_carga_exact
    etapas_cascata: list[EtapaDescontoRomaneio] = []
    for nome_etapa, taxa, obs in ordem_etapas:
        peso_antes = peso_cascata_corrente
        desconto_etapa = peso_antes * taxa
        peso_depois = peso_antes - desconto_etapa
        etapas_cascata.append(
            EtapaDescontoRomaneio(
                etapa=nome_etapa,
                peso_antes_kg=_q2(peso_antes),
                taxa_pct=quantize_pct(taxa * CEM, 2),
                taxa_pct_precisa=quantize_pct(taxa * CEM, 4),
                desconto_kg=_q2(desconto_etapa),
                peso_depois_kg=_q2(peso_depois),
                observacao=obs,
            )
        )
        peso_cascata_corrente = peso_depois
    peso_pos_cascata = peso_cascata_corrente

    # Cálculo linear (soma simples educativa) exato
    soma_taxas_linear = min(ONE, taxa_umidade + taxa_impureza + taxa_avariados)
    peso_pos_linear = peso_carga_exact * (ONE - soma_taxas_linear)

    # Quebra técnica mensal composta
    if entrada.meses_armazenagem > 0 and qt_mensal_pct > 0:
        fator_qt = (ONE - qt_mensal_pct / CEM) ** entrada.meses_armazenagem
    else:
        fator_qt = ONE
    taxa_qt_acumulada = ONE - fator_qt

    peso_liquido_cascata = peso_pos_cascata * fator_qt
    peso_liquido_linear = peso_pos_linear * fator_qt

    if entrada.modo_desconto == "cascata":
        peso_pos_classificacao = peso_pos_cascata
        peso_liquido_exact = peso_liquido_cascata
        etapas = list(etapas_cascata)
    else:
        peso_pos_classificacao = peso_pos_linear
        peso_liquido_exact = peso_liquido_linear
        etapas = []
        peso_lin_corrente = peso_carga_exact
        for nome_etapa, taxa, obs in ordem_etapas:
            # No modo linear, cada taxa incide sobre o peso inicial da carga (teto em 100%)
            desconto_etapa = min(peso_lin_corrente, peso_carga_exact * taxa)
            peso_depois = peso_lin_corrente - desconto_etapa
            etapas.append(
                EtapaDescontoRomaneio(
                    etapa=f"{nome_etapa} (linear)",
                    peso_antes_kg=_q2(peso_lin_corrente),
                    taxa_pct=quantize_pct(taxa * CEM, 2),
                    taxa_pct_precisa=quantize_pct(taxa * CEM, 4),
                    desconto_kg=_q2(desconto_etapa),
                    peso_depois_kg=_q2(peso_depois),
                    observacao=f"[Comparativo linear sobre peso inicial] {obs}",
                )
            )
            peso_lin_corrente = peso_depois

    if entrada.meses_armazenagem > 0:
        desconto_qt = peso_pos_classificacao - peso_liquido_exact
        etapas.append(
            EtapaDescontoRomaneio(
                etapa="quebra_tecnica",
                peso_antes_kg=_q2(peso_pos_classificacao),
                taxa_pct=quantize_pct(taxa_qt_acumulada * CEM, 2),
                taxa_pct_precisa=quantize_pct(taxa_qt_acumulada * CEM, 4),
                desconto_kg=_q2(desconto_qt),
                peso_depois_kg=_q2(peso_liquido_exact),
                observacao=(
                    f"Taxa composta de {_fmt_ptbr(qt_mensal_pct)}%/mês por "
                    f"{entrada.meses_armazenagem} mês(es): 1 - (1 - q)^m."
                ),
            )
        )

    peso_carga_out = _q2(peso_carga_exact)
    peso_liquido_out = _q2(peso_liquido_exact)
    desconto_total_out = _q2(peso_carga_out - peso_liquido_out)
    desconto_total_pct = (
        quantize_pct((peso_carga_exact - peso_liquido_exact) * CEM / peso_carga_exact, 2)
        if peso_carga_exact > 0
        else ZERO
    )

    sacas_carga = _q4(peso_carga_exact / saca_kg)
    sacas_liquidas = _q4(peso_liquido_exact / saca_kg)
    sacas_descontadas = _q4((peso_carga_exact - peso_liquido_exact) / saca_kg)

    # Valores em R$ (opcionais)
    preco_saca = (
        quantize_brl(entrada.preco_saca_brl) if entrada.preco_saca_brl is not None else None
    )
    valor_bruto_brl: Decimal | None = None
    valor_liquido_brl: Decimal | None = None
    valor_descontado_brl: Decimal | None = None
    if preco_saca is not None:
        valor_bruto_brl = quantize_brl((peso_carga_exact / saca_kg) * preco_saca)
        valor_liquido_brl = quantize_brl((peso_liquido_exact / saca_kg) * preco_saca)
        valor_descontado_brl = quantize_brl(valor_bruto_brl - valor_liquido_brl)

    # Comparativo cascata vs. linear
    diff_cl_exact = peso_liquido_cascata - peso_liquido_linear
    diff_cl_kg = _q2(diff_cl_exact)
    diff_cl_sacas = _q4(diff_cl_exact / saca_kg)
    diff_cl_brl = (
        quantize_brl((diff_cl_exact / saca_kg) * preco_saca) if preco_saca is not None else None
    )

    # Conferência com o romaneio informado
    tolerancia = rp.tolerancia_conferencia_kg
    alertas: list[str] = []
    if entrada.peso_liquido_romaneio_kg is None:
        conferencia = ConferenciaRomaneioResumo(
            peso_liquido_romaneio_kg=None,
            peso_liquido_calculado_kg=peso_liquido_out,
            tolerancia_kg=_q2(tolerancia),
            divergencia_kg=None,
            divergencia_sacas=None,
            divergencia_brl=None,
            status_conferencia="nao_informado",
            resumo=(
                "Informe o peso líquido do romaneio recebido para comparar automaticamente "
                "eventual diferença em kg, sacas de 60 kg e R$."
            ),
        )
    else:
        div_exact = entrada.peso_liquido_romaneio_kg - peso_liquido_exact
        div_kg = _q2(div_exact)
        div_sacas = _q4(div_exact / saca_kg)
        div_brl = (
            quantize_brl((div_exact / saca_kg) * preco_saca) if preco_saca is not None else None
        )
        status: StatusConferenciaRomaneio
        if abs(div_exact) <= tolerancia:
            status = "compativel"
            resumo_conf = (
                f"Peso líquido do romaneio compatível com o cálculo (diferença de "
                f"{_fmt_ptbr(div_kg)} kg, dentro da tolerância de {_fmt_ptbr(_q2(tolerancia))} kg)."
            )
        elif div_exact < 0:
            status = "desconto_maior_no_romaneio"
            resumo_conf = (
                f"Atenção: o romaneio descontou {_fmt_ptbr(abs(div_kg))} kg "
                f"({_fmt_ptbr(abs(div_sacas))} sc) A MAIS que o cálculo físico."
            )
            alertas.append(
                f"{resumo_conf} Verifique se o armazém usou tabela comercial própria, "
                "soma linear em vez de cascata, taxa de secagem em produto ou quebra técnica extra."
            )
        else:
            status = "desconto_menor_no_romaneio"
            resumo_conf = (
                f"O romaneio apresentou {_fmt_ptbr(div_kg)} kg ({_fmt_ptbr(div_sacas)} sc) "
                "A MAIS de peso líquido que o cálculo estimado."
            )

        if entrada.peso_liquido_romaneio_kg > peso_carga_exact:
            alertas.append(
                "Inconsistência de pesagem: o peso líquido informado no romaneio supera "
                "o peso da carga (peso bruto - tara)."
            )

        conferencia = ConferenciaRomaneioResumo(
            peso_liquido_romaneio_kg=_q2(entrada.peso_liquido_romaneio_kg),
            peso_liquido_calculado_kg=peso_liquido_out,
            tolerancia_kg=_q2(tolerancia),
            divergencia_kg=div_kg,
            divergencia_sacas=div_sacas,
            divergencia_brl=div_brl,
            status_conferencia=status,
            resumo=resumo_conf,
        )

    enquadramento, alertas_mapa = _avaliar_enquadramento_mapa(entrada, cultura)
    alertas.extend(alertas_mapa)

    if entrada.modo_desconto == "linear" and (taxa_umidade > 0 or taxa_impureza > 0):
        alertas.append(
            "Modo 'linear' selecionado apenas para comparação educativa: a soma simples tende "
            "a descontar mais peso do que a aplicação física sequencial (cascata)."
        )
    if (
        entrada.umidade_pct > entrada.umidade_base_pct
        if entrada.umidade_base_pct is not None
        else entrada.umidade_pct > cultura.umidade_base_pct
    ):
        alertas.append(
            "Alguns armazéns utilizam tabelas comerciais próprias de umidade que diferem da "
            "fórmula física (Ui - Uf) / (100 - Uf). Confira sempre o contrato de recebimento."
        )
    if cultura.provisional:
        alertas.append(
            f"Parâmetros de referência para {cultura.nome} marcados como provisórios/simplificados "
            f"— confirme os anexos específicos da {cultura.norma} e o contrato da cooperativa."
        )

    return RomaneioGraosResult(
        versao_parametros=params.meta.version,
        provisional=rp.provisional or cultura.provisional,
        cultura=entrada.cultura,
        modo_desconto=entrada.modo_desconto,
        ordem_aplicacao=entrada.ordem_aplicacao,
        saca_kg=_q2(saca_kg),
        peso_bruto_kg=_q2(entrada.peso_bruto_kg),
        tara_kg=_q2(entrada.tara_kg),
        peso_carga_kg=peso_carga_out,
        umidade_apurada_pct=quantize_pct(entrada.umidade_pct, 2),
        umidade_base_pct=quantize_pct(umidade_base, 2),
        impureza_apurada_pct=quantize_pct(entrada.impureza_pct, 2),
        impureza_base_pct=quantize_pct(impureza_base, 2),
        avariados_apurada_pct=quantize_pct(entrada.avariados_pct, 2),
        avariados_base_pct=quantize_pct(avariados_base, 2),
        quebra_umidade_pct=quantize_pct(taxa_umidade * CEM, 2),
        quebra_umidade_pct_precisa=quantize_pct(taxa_umidade * CEM, 4),
        excesso_impureza_pct=quantize_pct(excesso_impureza_pct, 2),
        excesso_avariados_pct=quantize_pct(excesso_avariados_pct, 2),
        quebra_tecnica_mensal_pct=quantize_pct(qt_mensal_pct, 2),
        meses_armazenagem=entrada.meses_armazenagem,
        quebra_tecnica_acumulada_pct=quantize_pct(taxa_qt_acumulada * CEM, 4),
        peso_pos_classificacao_kg=_q2(peso_pos_classificacao),
        peso_liquido_kg=peso_liquido_out,
        desconto_total_kg=desconto_total_out,
        desconto_total_pct=desconto_total_pct,
        sacas_carga=sacas_carga,
        sacas_liquidas=sacas_liquidas,
        sacas_descontadas=sacas_descontadas,
        preco_saca_brl=preco_saca,
        valor_bruto_carga_brl=valor_bruto_brl,
        valor_descontado_brl=valor_descontado_brl,
        valor_liquido_brl=valor_liquido_brl,
        etapas=etapas,
        comparativo_cascata_linear=ComparativoCascataLinear(
            peso_liquido_cascata_kg=_q2(peso_liquido_cascata),
            peso_liquido_linear_kg=_q2(peso_liquido_linear),
            diferenca_cascata_vs_linear_kg=diff_cl_kg,
            diferenca_cascata_vs_linear_sacas=diff_cl_sacas,
            diferenca_cascata_vs_linear_brl=diff_cl_brl,
        ),
        conferencia=conferencia,
        enquadramento_mapa=enquadramento,
        nota_formula_umidade=rp.nota_formula_umidade,
        nota_quebra_tecnica=rp.nota_quebra_tecnica,
        alertas=alertas,
        citacoes=_build_citations(cultura, rp),
        aviso_legal=AVISO_LEGAL_ROMANEIO_GRAOS,
    )


__all__ = ["conferir_romaneio_graos"]
