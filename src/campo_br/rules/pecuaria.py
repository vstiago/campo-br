"""Motor determinístico de Pecuária (Corte & Leite) + Taxa de Lotação do ITR (WBS 10.2).

Aplica exclusivamente aritmética exata com ``Decimal`` e ``ROUND_HALF_UP`` (zero ``float``),
sem arredondamento intermediário:
- UA (manejo Embrapa: 1 UA = 450 kg PV) vs. Cabeças Ajustadas do ITR (IN SRF nº 256/2002:
  grande porte = 1,00; médio porte = 0,25 [4:1]).
- Dispensa legal de índice de lotação (< 1.000 ha Amazônia Ocidental/Pantanal;
  < 500 ha Amazônia Oriental/Polígono das Secas; < 200 ha demais municípios).
- Impacto exato no Grau de Utilização (GU), faixa de alíquota 6x5 do ITR e VTNt.
- Boi gordo (@ = 15 kg de carcaça, quebra de transporte, rendimento, receita e margem/ha).
- Pecuária leiteira (base 30 dias/mês, margem unitária/mensal e ponto de equilíbrio).
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal, cast

from campo_br.catalog.municipios import MunicipioAgro, get_municipio
from campo_br.core.citations import LegalCitation
from campo_br.core.money import CEM, ONE, ZERO, quantize_brl, quantize_pct
from campo_br.models.pecuaria import (
    AVISO_LEGAL_PECUARIA,
    BoiGordoResult,
    CategoriaRebanhoResumo,
    FaixaGuCodigo,
    ImpactoGuItrResumo,
    LotacaoItrResumo,
    PecuariaInput,
    PecuariaLeiteResult,
    PecuariaResult,
    RegiaoItrPecuaria,
)
from campo_br.params import PecuariaParams, PecuariaZonaParams, load_params
from campo_br.rules.terra_itr import (
    lookup_itr_aliquota,
    lookup_itr_faixa,
    resolve_regiao_dispensa_itr,
)

_Q2 = Decimal("0.01")
_Q4 = Decimal("0.0001")
_GU_80 = Decimal("80")
_GU_65 = Decimal("65")
_GU_50 = Decimal("50")
_GU_30 = Decimal("30")


def _q2(value: Decimal) -> Decimal:
    rounded = value.quantize(_Q2, rounding=ROUND_HALF_UP)
    return rounded.copy_abs() if rounded == 0 else rounded


def _q4(value: Decimal) -> Decimal:
    rounded = value.quantize(_Q4, rounding=ROUND_HALF_UP)
    return rounded.copy_abs() if rounded == 0 else rounded


def _fmt_ptbr(value: Decimal) -> str:
    return format(value, "f").replace(".", ",")


def _get_zona(pp: PecuariaParams, codigo: str) -> PecuariaZonaParams:
    for z in pp.zonas_pecuaria:
        if z.codigo == codigo:
            return z
    raise ValueError(f"Zona pecuária não configurada: {codigo!r}.")


def _classificar_faixa_gu(
    area_utilizada_ha: Decimal,
    area_aproveitavel_ha: Decimal,
) -> FaixaGuCodigo:
    util_scaled = area_utilizada_ha * CEM
    if util_scaled > _GU_80 * area_aproveitavel_ha:
        return ">80"
    if util_scaled > _GU_65 * area_aproveitavel_ha:
        return "65-80"
    if util_scaled > _GU_50 * area_aproveitavel_ha:
        return "50-65"
    if util_scaled > _GU_30 * area_aproveitavel_ha:
        return "30-50"
    return "<=30"


def _limiar_dispensa_por_regiao(pp: PecuariaParams, regiao: RegiaoItrPecuaria) -> Decimal:
    if regiao == "amazonia_ocidental_pantanal":
        return pp.limiar_dispensa_amazonia_ocidental_pantanal_ha
    if regiao == "amazonia_oriental_semiarido":
        return pp.limiar_dispensa_amazonia_oriental_semiarido_ha
    return pp.limiar_dispensa_demais_ha


def _build_citations(pp: PecuariaParams) -> list[LegalCitation]:
    return [
        LegalCitation(
            norma="Lei nº 9.393/1996",
            dispositivo="Art. 10, § 1º, V, 'b' e Anexo",
            url_oficial=pp.url_lei_9393,
            resumo=(
                "Define a área de pastagem aceita no cálculo do Grau de Utilização (GU) "
                "do ITR, observados os índices de lotação mínima por zona pecuária, e a "
                "tabela progressiva de alíquotas."
            ),
            provisional=False,
        ),
        LegalCitation(
            norma="IN SRF nº 256/2002 / Manual DITR 2026 (RFB)",
            dispositivo="Anexo I — Índices de lotação mínima e dispensa por área total",
            url_oficial=pp.url_manual_ditr,
            resumo=(
                f"Dispensa de índice abaixo de "
                f"{_fmt_ptbr(pp.limiar_dispensa_amazonia_ocidental_pantanal_ha)} ha "
                "(Amazônia Ocidental/Pantanal), "
                f"{_fmt_ptbr(pp.limiar_dispensa_amazonia_oriental_semiarido_ha)} ha "
                "(Amazônia Oriental/Polígono das Secas) ou "
                f"{_fmt_ptbr(pp.limiar_dispensa_demais_ha)} ha (demais municípios). "
                "Cabeças ajustadas: grande porte = 1,00; médio porte (ovinos/caprinos) = 0,25. "
                "Tabela ZP1-ZP5 simplificada é provisória (use o override municipal exato)."
            ),
            provisional=pp.provisional,
        ),
        LegalCitation(
            norma="Referenciais zootécnicos Embrapa",
            dispositivo=f"Unidade Animal (1 UA = {_fmt_ptbr(pp.ua_referencia_kg)} kg PV)",
            url_oficial=pp.url_embrapa,
            resumo=(
                "Coeficientes médios de conversão de categorias do rebanho em Unidade Animal "
                "(UA) para planejamento de manejo de pastagem — distintos das cabeças ajustadas "
                "fiscais do ITR."
            ),
            provisional=False,
        ),
    ]


def calcular_pecuaria(
    entrada: PecuariaInput,
    *,
    version_or_date: str | date | None = None,
) -> PecuariaResult:
    """Calcula UA/ha, lotação mínima ITR, impacto em GU/alíquota, boi gordo e leite."""
    ref = version_or_date if version_or_date is not None else entrada.competencia
    params = load_params(ref)
    pp = params.pecuaria
    itr_params = params.itr

    alertas: list[str] = []
    citacoes = _build_citations(pp)

    # 1. Resolução municipal / região de dispensa ITR
    muni: MunicipioAgro | None = None
    modulos_fiscais: Decimal | None = None
    regiao_itr: RegiaoItrPecuaria
    regiao_justificativa: str

    if entrada.code_muni is not None:
        muni = get_municipio(entrada.code_muni)
        regiao_muni_str, just_muni = resolve_regiao_dispensa_itr(muni)
        regiao_muni = cast(RegiaoItrPecuaria, regiao_muni_str)
        if entrada.area_total_imovel_ha is not None:
            modulos_fiscais = quantize_pct(entrada.area_total_imovel_ha / muni.mf_ha, places=4)
        if entrada.regiao_itr is not None:
            regiao_itr = entrada.regiao_itr
            if entrada.regiao_itr != regiao_muni:
                regiao_justificativa = (
                    f"Override manual '{entrada.regiao_itr}' aplicado (divergente da "
                    f"classificação municipal de {muni.name}/{muni.uf}: '{regiao_muni}')."
                )
                alertas.append(regiao_justificativa)
            else:
                regiao_justificativa = just_muni
        else:
            regiao_itr = regiao_muni
            regiao_justificativa = just_muni
    elif entrada.regiao_itr is not None:
        regiao_itr = entrada.regiao_itr
        regiao_justificativa = f"Região informada manualmente pelo usuário: '{entrada.regiao_itr}'."
    else:
        regiao_itr = "demais"
        regiao_justificativa = (
            "Município/região não informado: adotada a faixa geral ('demais municípios')."
        )

    limiar_dispensa_ha = _limiar_dispensa_por_regiao(pp, regiao_itr)

    # 2. Rebanho agregado: UA (Embrapa) vs Cabeças Ajustadas (ITR / IN SRF 256/2002)
    categorias_out: list[CategoriaRebanhoResumo] = []
    cabecas_totais = 0
    cabecas_grande = 0
    cabecas_medio = 0
    ua_total_exact = ZERO
    cab_ajust_exact = ZERO

    for cat in pp.categorias:
        qtd = int(getattr(entrada, cat.campo_entrada))
        qtd_dec = Decimal(qtd)
        fator_itr = (
            pp.fator_itr_grande_porte if cat.porte_itr == "grande" else pp.fator_itr_medio_porte
        )
        ua_sub_exact = qtd_dec * cat.coef_ua
        cab_sub_exact = qtd_dec * fator_itr

        cabecas_totais += qtd
        if cat.porte_itr == "grande":
            cabecas_grande += qtd
        else:
            cabecas_medio += qtd
        ua_total_exact += ua_sub_exact
        cab_ajust_exact += cab_sub_exact

        categorias_out.append(
            CategoriaRebanhoResumo(
                codigo=cat.codigo,
                nome=cat.nome,
                quantidade=qtd,
                porte_itr=cat.porte_itr,
                coef_ua=cat.coef_ua,
                ua_subtotal=_q2(ua_sub_exact),
                fator_itr=fator_itr,
                cabecas_ajustadas_itr_subtotal=_q2(cab_sub_exact),
            )
        )

    ua_por_ha_exact = ua_total_exact / entrada.area_pastagem_ha
    lotacao_itr_exact = cab_ajust_exact / entrada.area_pastagem_ha

    if cabecas_medio > 0:
        alertas.append(
            f"Atenção à regra fiscal de médio porte: {cabecas_medio} ovino(s)/caprino(s) "
            f"correspondem a {_fmt_ptbr(_q2(Decimal(cabecas_medio) * pp.fator_itr_medio_porte))} "
            "cabeças ajustadas no ITR (fator 0,25 — 4 para 1, IN SRF nº 256/2002), "
            "valor diferente do peso em UA para manejo zootécnico."
        )

    # 3. Enquadramento de lotação mínima do ITR
    zona = _get_zona(pp, entrada.zona_pecuaria)
    indice_origem: Literal["override_usuario", "zona_referencial_provisoria"]
    if entrada.indice_lotacao_override_cab_ha is not None:
        indice_min = entrada.indice_lotacao_override_cab_ha
        indice_origem = "override_usuario"
        indice_provisional = False
    else:
        indice_min = zona.indice_cab_ha
        indice_origem = "zona_referencial_provisoria"
        indice_provisional = zona.provisional
        alertas.append(
            f"Índice de lotação mínima de {_fmt_ptbr(indice_min)} cab. ajust./ha obtido da "
            f"tabela referencial provisória ({zona.nome}). Confirme o índice oficial do seu "
            "município no Anexo I da IN SRF nº 256/2002 e use o campo de override "
            "para cálculo exato."
        )

    area_calc_exact = cab_ajust_exact / indice_min
    atende_indice_numerico = cab_ajust_exact >= (indice_min * entrada.area_pastagem_ha)

    if entrada.area_total_imovel_ha is None:
        dispensado = False
        motivo_enq = (
            "Área total do imóvel não informada: simulada sujeição ao índice de lotação mínima "
            f"({format(indice_min, 'f')} cab. ajust./ha). Imóveis abaixo de "
            f"{format(limiar_dispensa_ha, 'f')} ha nesta região são dispensados na DITR."
        )
        alertas.append(
            f"Área total não informada: assumida sujeição ao índice de lotação mínima. "
            f"Se o imóvel tiver área total inferior a {_fmt_ptbr(limiar_dispensa_ha)} ha, "
            "a pastagem declarada é aceita integralmente sem corte pelo índice (Manual DITR 2026)."
        )
    elif entrada.area_total_imovel_ha < limiar_dispensa_ha:
        dispensado = True
        motivo_enq = (
            f"Imóvel com área total ({format(entrada.area_total_imovel_ha, 'f')} ha) inferior ao "
            f"limite regional de {format(limiar_dispensa_ha, 'f')} ha: dispensado da aplicação "
            "do índice de lotação mínima na DITR (área de pastagem declarada aceita integralmente)."
        )
    else:
        dispensado = False
        motivo_enq = (
            f"Imóvel com área total ({format(entrada.area_total_imovel_ha, 'f')} ha) igual ou "
            f"superior a {format(limiar_dispensa_ha, 'f')} ha: sujeito ao índice de lotação "
            "mínima (IN SRF nº 256/2002)."
        )

    if dispensado:
        area_aceita_exact = entrada.area_pastagem_ha
        excedente_exact = ZERO
        atende_lotacao_minima = True
    else:
        area_aceita_exact = min(entrada.area_pastagem_ha, area_calc_exact)
        excedente_exact = max(ZERO, entrada.area_pastagem_ha - area_aceita_exact)
        atende_lotacao_minima = atende_indice_numerico
        if not atende_lotacao_minima:
            alertas.append(
                f"Lotação abaixo do índice mínimo do ITR ({_fmt_ptbr(_q2(lotacao_itr_exact))} vs. "
                f"{_fmt_ptbr(indice_min)} cab. ajust./ha): "
                f"{_fmt_ptbr(_q2(excedente_exact))} ha de pastagem excedente não seriam aceitos "
                "no Grau de Utilização (GU) da DITR."
            )

    lotacao_itr = LotacaoItrResumo(
        regiao_itr=regiao_itr,
        regiao_justificativa=regiao_justificativa,
        limiar_dispensa_ha=_q2(limiar_dispensa_ha),
        area_total_imovel_ha=(
            _q2(entrada.area_total_imovel_ha) if entrada.area_total_imovel_ha is not None else None
        ),
        dispensado_indice_lotacao=dispensado,
        motivo_enquadramento=motivo_enq,
        zona_pecuaria=entrada.zona_pecuaria,
        zona_nome=zona.nome,
        indice_origem=indice_origem,
        indice_lotacao_minimo_cab_ha=_q2(indice_min),
        indice_provisional=indice_provisional,
        area_pastagem_declarada_ha=_q2(entrada.area_pastagem_ha),
        area_pastagem_calculada_ha=_q2(area_calc_exact),
        area_pastagem_aceita_itr_ha=_q2(area_aceita_exact),
        excedente_pastagem_nao_aceita_ha=_q2(excedente_exact),
        atende_lotacao_minima=atende_lotacao_minima,
    )

    # 4. Impacto no Grau de Utilização (GU) e na alíquota da matriz 6x5 do ITR
    impacto_gu: ImpactoGuItrResumo | None = None
    if entrada.area_aproveitavel_total_ha is not None:
        area_aprov = entrada.area_aproveitavel_total_ha
        area_util_decl_exact = entrada.area_pastagem_ha + entrada.area_outras_utilizadas_ha
        area_util_aceita_exact = area_aceita_exact + entrada.area_outras_utilizadas_ha

        gu_decl_exact = (area_util_decl_exact * CEM) / area_aprov
        gu_aceito_exact = (area_util_aceita_exact * CEM) / area_aprov
        faixa_decl = _classificar_faixa_gu(area_util_decl_exact, area_aprov)
        faixa_aceita = _classificar_faixa_gu(area_util_aceita_exact, area_aprov)
        queda_faixa_gu = faixa_decl != faixa_aceita

        aliq_decl: Decimal | None = None
        aliq_aceita: Decimal | None = None
        houve_aumento = False
        vtnt_est: Decimal | None = None
        itr_decl_est: Decimal | None = None
        itr_aceito_est: Decimal | None = None
        impacto_itr_brl: Decimal | None = None

        if entrada.area_total_imovel_ha is not None:
            faixa_area = lookup_itr_faixa(entrada.area_total_imovel_ha, itr_params.faixas_aliquota)
            aliq_decl = lookup_itr_aliquota(faixa_area, area_util_decl_exact, area_aprov)
            aliq_aceita = lookup_itr_aliquota(faixa_area, area_util_aceita_exact, area_aprov)
            houve_aumento = aliq_aceita > aliq_decl

            if entrada.vtn_total_brl is not None:
                if entrada.area_tributavel_ha is not None:
                    area_trib = entrada.area_tributavel_ha
                else:
                    area_trib = area_aprov
                    alertas.append(
                        "Área tributável não informada ao estimar o ITR com VTN: adotada a "
                        "área aproveitável total como aproximação conservadora (sem incluir "
                        "eventuais benfeitorias tributáveis)."
                    )
                vtnt_exact = (entrada.vtn_total_brl * area_trib) / entrada.area_total_imovel_ha
                vtnt_est = quantize_brl(vtnt_exact)
                itr_decl_raw = quantize_brl((vtnt_est * aliq_decl) / CEM)
                itr_aceito_raw = quantize_brl((vtnt_est * aliq_aceita) / CEM)
                imp_min = quantize_brl(itr_params.imposto_minimo)
                itr_decl_est = imp_min if ZERO < itr_decl_raw < imp_min else itr_decl_raw
                itr_aceito_est = imp_min if ZERO < itr_aceito_raw < imp_min else itr_aceito_raw
                impacto_itr_brl = quantize_brl(itr_aceito_est - itr_decl_est)

        if queda_faixa_gu:
            msg_gu = (
                f"Alerta ITR: a restrição de lotação reduz o GU de "
                f"{_fmt_ptbr(_q2(gu_decl_exact))}% "
                f"(faixa {faixa_decl}) para {_fmt_ptbr(_q2(gu_aceito_exact))}% "
                f"(faixa {faixa_aceita})"
            )
            if aliq_decl is not None and aliq_aceita is not None and houve_aumento:
                msg_gu += (
                    f", elevando a alíquota do ITR de {_fmt_ptbr(aliq_decl)}% para "
                    f"{_fmt_ptbr(aliq_aceita)}%"
                )
                if impacto_itr_brl is not None:
                    msg_gu += f" (+R$ {_fmt_ptbr(impacto_itr_brl)})"
            msg_gu += "."
            alertas.append(msg_gu)

        impacto_gu = ImpactoGuItrResumo(
            area_aproveitavel_total_ha=_q2(area_aprov),
            area_outras_utilizadas_ha=_q2(entrada.area_outras_utilizadas_ha),
            area_utilizada_declarada_ha=_q2(area_util_decl_exact),
            area_utilizada_aceita_itr_ha=_q2(area_util_aceita_exact),
            gu_declarado_pct=_q2(gu_decl_exact),
            faixa_gu_declarada=faixa_decl,
            gu_aceito_itr_pct=_q2(gu_aceito_exact),
            faixa_gu_aceita_itr=faixa_aceita,
            queda_faixa_gu=queda_faixa_gu,
            aliquota_itr_declarada_pct=aliq_decl,
            aliquota_itr_aceita_itr_pct=aliq_aceita,
            houve_aumento_aliquota_itr=houve_aumento,
            vtn_total_brl=(
                quantize_brl(entrada.vtn_total_brl) if entrada.vtn_total_brl is not None else None
            ),
            vtnt_estimado_brl=vtnt_est,
            itr_declarado_estimado_brl=itr_decl_est,
            itr_aceito_estimado_brl=itr_aceito_est,
            impacto_itr_brl=impacto_itr_brl,
        )

    # 5. Bloco Boi Gordo (@ = 15 kg de carcaça)
    boi_out: BoiGordoResult | None = None
    if entrada.boi_gordo is not None:
        bg = entrada.boi_gordo
        fator_pos_quebra = ONE - (bg.quebra_transporte_pct / CEM)
        peso_pos_quebra_exact = bg.peso_vivo_medio_kg * fator_pos_quebra
        peso_carcaca_exact = peso_pos_quebra_exact * (bg.rendimento_carcaca_pct / CEM)
        arrobas_cab_exact = peso_carcaca_exact / pp.arroba_kg
        arrobas_lote_exact = arrobas_cab_exact * Decimal(bg.quantidade_cabecas_venda)
        receita_lote_exact = arrobas_lote_exact * bg.preco_arroba_brl
        receita_lote_brl = quantize_brl(receita_lote_exact)

        custo_brl: Decimal | None = None
        margem_lote_brl: Decimal | None = None
        margem_arroba_brl: Decimal | None = None
        if bg.custo_total_lote_brl is not None:
            custo_brl = quantize_brl(bg.custo_total_lote_brl)
            margem_lote_exact = receita_lote_exact - bg.custo_total_lote_brl
            margem_lote_brl = quantize_brl(margem_lote_exact)
            if arrobas_lote_exact > ZERO:
                margem_arroba_brl = quantize_brl(margem_lote_exact / arrobas_lote_exact)

        arrobas_ha = _q2(arrobas_lote_exact / entrada.area_pastagem_ha)
        receita_ha = quantize_brl(receita_lote_exact / entrada.area_pastagem_ha)

        boi_out = BoiGordoResult(
            quantidade_cabecas_venda=bg.quantidade_cabecas_venda,
            peso_vivo_medio_kg=_q2(bg.peso_vivo_medio_kg),
            quebra_transporte_pct=_q2(bg.quebra_transporte_pct),
            peso_vivo_pos_quebra_kg=_q2(peso_pos_quebra_exact),
            rendimento_carcaca_pct=_q2(bg.rendimento_carcaca_pct),
            peso_carcaca_kg=_q2(peso_carcaca_exact),
            arrobas_liquidas_cab=_q4(arrobas_cab_exact),
            arrobas_liquidas_lote=_q2(arrobas_lote_exact),
            preco_arroba_brl=quantize_brl(bg.preco_arroba_brl),
            receita_bruta_lote_brl=receita_lote_brl,
            custo_total_lote_brl=custo_brl,
            margem_lote_brl=margem_lote_brl,
            margem_por_arroba_brl=margem_arroba_brl,
            arrobas_por_ha=arrobas_ha,
            receita_por_ha_brl=receita_ha,
        )

    # 6. Bloco Pecuária Leiteira (base 30 dias/mês)
    leite_out: PecuariaLeiteResult | None = None
    if entrada.leite is not None:
        lt = entrada.leite
        dias_dec = Decimal(pp.dias_mes_leite)
        margem_unit_exact = lt.preco_recebido_litro_brl - lt.custo_por_litro_brl
        prod_mensal_exact = lt.producao_diaria_litros * dias_dec
        receita_mensal_exact = prod_mensal_exact * lt.preco_recebido_litro_brl
        custo_var_mensal_exact = prod_mensal_exact * lt.custo_por_litro_brl
        custo_fixo_exact = (
            lt.custo_fixo_mensal_brl if lt.custo_fixo_mensal_brl is not None else ZERO
        )
        margem_mensal_exact = receita_mensal_exact - custo_var_mensal_exact - custo_fixo_exact

        pe_litros_dia: Decimal | None = None
        if lt.custo_fixo_mensal_brl is not None and lt.custo_fixo_mensal_brl > ZERO:
            if margem_unit_exact > ZERO:
                pe_litros_dia = _q2(lt.custo_fixo_mensal_brl / (margem_unit_exact * dias_dec))
            else:
                alertas.append(
                    "Ponto de equilíbrio do leite indeterminado: preço recebido por litro "
                    "não cobre o custo variável por litro (margem unitária <= R$ 0,00)."
                )

        alertas.append(
            f"Cálculo mensal da pecuária leiteira padronizado em {pp.dias_mes_leite} dias/mês."
        )

        leite_out = PecuariaLeiteResult(
            dias_mes_base=pp.dias_mes_leite,
            producao_diaria_litros=_q2(lt.producao_diaria_litros),
            producao_mensal_litros=_q2(prod_mensal_exact),
            custo_por_litro_brl=quantize_brl(lt.custo_por_litro_brl),
            preco_recebido_litro_brl=quantize_brl(lt.preco_recebido_litro_brl),
            margem_unitaria_litro_brl=quantize_brl(margem_unit_exact),
            receita_mensal_brl=quantize_brl(receita_mensal_exact),
            custo_variavel_mensal_brl=quantize_brl(custo_var_mensal_exact),
            custo_fixo_mensal_brl=(
                quantize_brl(lt.custo_fixo_mensal_brl)
                if lt.custo_fixo_mensal_brl is not None
                else None
            ),
            margem_mensal_brl=quantize_brl(margem_mensal_exact),
            ponto_equilibrio_litros_dia=pe_litros_dia,
        )

    return PecuariaResult(
        versao_parametros=params.meta.version,
        provisional=pp.provisional or indice_provisional,
        municipio_nome=muni.name if muni is not None else None,
        municipio_uf=muni.uf if muni is not None else None,
        code_muni=muni.code_muni if muni is not None else None,
        modulos_fiscais=modulos_fiscais,
        ua_referencia_kg=_q2(pp.ua_referencia_kg),
        arroba_kg=_q2(pp.arroba_kg),
        area_pastagem_ha=_q2(entrada.area_pastagem_ha),
        cabecas_totais=cabecas_totais,
        cabecas_grande_porte=cabecas_grande,
        cabecas_medio_porte=cabecas_medio,
        ua_total=_q2(ua_total_exact),
        ua_por_ha=_q4(ua_por_ha_exact),
        cabecas_ajustadas_itr=_q2(cab_ajust_exact),
        lotacao_itr_cab_ha=_q4(lotacao_itr_exact),
        categorias=categorias_out,
        lotacao_itr=lotacao_itr,
        impacto_gu_itr=impacto_gu,
        boi_gordo=boi_out,
        leite=leite_out,
        nota_ua_vs_itr=pp.nota_ua_vs_itr,
        nota_zonas_pecuaria=pp.nota_zonas_pecuaria,
        alertas=alertas,
        citacoes=citacoes,
        aviso_legal=AVISO_LEGAL_PECUARIA,
    )


__all__ = ["calcular_pecuaria"]
