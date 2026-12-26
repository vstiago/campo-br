"""Motor determinístico do Simulador PGPAF & Comparador PGPM.

Regras implementadas exclusivamente com ``Decimal`` (``ROUND_HALF_UP``, zero ``float``)
e parâmetros carregados de ``src/campo_br/data/pgpm-pgpaf-2026-12.toml``:
- Portaria SAF/MDA nº 380, de 8 de dezembro de 2026 (DOU 09/12/2026, seção 1, p. 75;
  vigência 10/12/2026 a 09/01/2027, mês de referência 2026-11).
- Lei nº 11.326/2006, art. 3º, § 3º; Decreto nº 5.996/2006; MCR 10-15;
  Resolução CMN nº 5.312/2026 (DOU 29/06/2026).
- Tetos anuais oficiais por agricultor(a), por instituição financeira, por ano civil
  (gov.br/mda, 11/02/2026): custeio R$ 5.000,00 / investimento R$ 2.000,00.
- Ordem de abatimento oficial: primeiro desconta-se Proagro Mais e bônus de adimplência
  da parcela; depois aplica-se o percentual PGPAF sobre a base remanescente (>= 0).
- Portarias MAPA nº 934/2026 e nº 895/2026 (Decreto-Lei nº 79/1966 — PGPM).
"""

from __future__ import annotations

import unicodedata
from decimal import ROUND_HALF_UP, Decimal

from campo_br.core.citations import AVISO_LEGAL_CAMPO, LegalCitation
from campo_br.core.money import CEM, ZERO, quantize_brl
from campo_br.models.pgpm_pgpaf import (
    CestaComponenteResult,
    CriterioCalculoPgpaF,
    PgpaFCalculoResult,
    PgpmComparativoResult,
    PgpmPgpafInput,
    PgpmPgpafResult,
    SituacaoPgpm,
)
from campo_br.params import PgpaFEntry, PgpmEntry, PgpmPgpafCatalog, load_pgpm_pgpaf_params

_URL_LEI_11326 = "https://www.planalto.gov.br/ccivil_03/_ato2004-2006/2006/lei/l11326.htm"
_URL_DECRETO_5996 = "https://www.planalto.gov.br/ccivil_03/_ato2004-2006/2006/decreto/d5996.htm"
_URL_DL_79 = "https://www.planalto.gov.br/ccivil_03/decreto-lei/del0079.htm"
_URL_MDA_PGPAF = "https://www.gov.br/mda/pt-br/acesso-a-informacao/acoes-e-programas/programas-projetos-acoes-obras-e-atividades/programa-de-garantia-de-precos-para-a-agricultura-familiar-pgpaf"
_URL_GOVBR_SERVICO_PGPAF = "https://www.gov.br/pt-br/servicos/acessar-o-programa-de-garantia-de-precos-para-a-agricultura-familiar-pgpaf"

_CESTA_OFFICIAL_NAME = "cesta de produtos"

_INSTRUMENTOS_CONAB: tuple[str, ...] = (
    "AGF (Aquisição do Governo Federal)",
    "PEP (Prêmio para Escoamento de Produto)",
    "PEPRO (Prêmio Equalizador Pago ao Produtor Rural)",
    "EGF / Contrato de Opção de Venda",
)


def _normalize_text(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(stripped.lower().strip().split())


def _fmt_pct_br(value: Decimal) -> str:
    return format(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), "f").replace(".", ",")


def _match_cesta_component(component_norm: str, entry_norm: str) -> bool:
    """Casa componente da cesta oficial excluindo explicitamente FEIJÃO CAUPI.

    Na Portaria SAF/MDA nº 380/2026 (DOU 09/12/2026), RN possui ``FEIJÃO CAUPI`` (28,70%)
    e ``RAIZ DE MANDIOCA`` (2,67%), e a ``Cesta de produtos`` oficial publicada para RN é
    ``0,67%`` (= 25% x 2,67%), comprovando que FEIJÃO CAUPI não integra a cesta oficial.
    """
    if component_norm == "feijao":
        if "caupi" in entry_norm:
            return False
        return entry_norm in {"feijao", "feijao comum", "feijao cores", "feijao preto"}
    if component_norm == "milho":
        return entry_norm == "milho"
    if component_norm == "leite":
        return entry_norm == "leite"
    if component_norm in {"raiz de mandioca", "mandioca"}:
        return entry_norm in {"raiz de mandioca", "mandioca"}
    return entry_norm == component_norm


def _resolve_cesta_uf(
    catalog: PgpmPgpafCatalog,
    uf: str,
) -> tuple[Decimal, bool, list[CestaComponenteResult], str]:
    regras = catalog.pgpaf_regras
    assert regras is not None
    uf_entries = [e for e in catalog.pgpaf if e.uf == uf]
    official_row = next(
        (e for e in uf_entries if _normalize_text(e.produto) == _CESTA_OFFICIAL_NAME),
        None,
    )
    peso_pct = regras.cesta_peso_produto_pct

    componentes: list[CestaComponenteResult] = []
    soma_contribuicao = ZERO
    tem_variantes = False
    for comp in regras.cesta_produtos:
        comp_norm = _normalize_text(comp)
        matches = [
            e for e in uf_entries if _match_cesta_component(comp_norm, _normalize_text(e.produto))
        ]
        if matches:
            # Regra determinística se houver variantes futuras na mesma UF: maior bonus_pct.
            chosen = max(matches, key=lambda item: item.bonus_pct)
            nota_comp: str | None = None
            if len(matches) > 1:
                tem_variantes = True
                nota_comp = (
                    f"Múltiplas variantes encontradas na UF; selecionado maior bônus "
                    f"({chosen.produto}: {_fmt_pct_br(chosen.bonus_pct)}%)."
                )
            contrib = (chosen.bonus_pct * peso_pct / CEM).quantize(
                Decimal("0.0001"), rounding=ROUND_HALF_UP
            )
            soma_contribuicao += contrib
            componentes.append(
                CestaComponenteResult(
                    componente=comp,
                    produto_portaria=chosen.produto,
                    peso_pct=peso_pct.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
                    bonus_produto_pct=chosen.bonus_pct.quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP
                    ),
                    contribuicao_pct=contrib.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
                    presente_na_uf=True,
                    nota=nota_comp,
                )
            )
        else:
            componentes.append(
                CestaComponenteResult(
                    componente=comp,
                    produto_portaria=None,
                    peso_pct=peso_pct.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
                    bonus_produto_pct=Decimal("0.00"),
                    contribuicao_pct=Decimal("0.00"),
                    presente_na_uf=False,
                    nota=None,
                )
            )

    soma_arred = soma_contribuicao.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if official_row is not None:
        bonus_cesta = official_row.bonus_pct.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        encontrado = True
        nota = regras.cesta_nota
    else:
        bonus_cesta = soma_arred
        encontrado = soma_arred > ZERO
        nota = regras.cesta_nota
        if tem_variantes:
            nota += " Variantes na mesma UF resolvidas pelo maior bônus vigente."

    caupi_entry = next(
        (e for e in uf_entries if "caupi" in _normalize_text(e.produto)),
        None,
    )
    if caupi_entry is not None:
        nota += (
            f" Atenção: {caupi_entry.produto} consta para {uf} com "
            f"{_fmt_pct_br(caupi_entry.bonus_pct)}%, mas não integra a cesta oficial — "
            "só é usado se for produto principal (≥ 35% da renda)."
        )

    return bonus_cesta, encontrado, componentes, nota


def _find_pgpaf_entry(catalog: PgpmPgpafCatalog, uf: str, produto: str) -> PgpaFEntry | None:
    target = _normalize_text(produto)
    for entry in catalog.pgpaf:
        if entry.uf == uf and _normalize_text(entry.produto) == target:
            return entry
    return None


def _find_pgpm_entry(
    catalog: PgpmPgpafCatalog,
    uf: str,
    produto: str,
    *,
    oeste_ba: bool,
) -> PgpmEntry | None:
    target = _normalize_text(produto)
    candidates = [e for e in catalog.pgpm if _normalize_text(e.produto) == target]
    if not candidates:
        return None
    if uf == "BA" and oeste_ba:
        for entry in candidates:
            nota_norm = _normalize_text(entry.nota or "")
            reg_norm = _normalize_text(entry.regiao)
            if (
                "inclui oeste da ba" in nota_norm
                or "oeste ba" in reg_norm
                or "oeste da ba" in reg_norm
            ):
                return entry
    for entry in candidates:
        if uf in entry.ufs:
            return entry
    return None


def _build_citacoes(catalog: PgpmPgpafCatalog) -> list[LegalCitation]:
    meta = catalog.pgpaf_meta
    regras = catalog.pgpaf_regras
    assert regras is not None
    return [
        LegalCitation(
            norma=meta.portaria,
            dispositivo=meta.dou_publicacao,
            url_oficial=_URL_MDA_PGPAF,
            resumo=(
                f"Tabela oficial de preços de garantia, preços de mercado e percentuais de bônus "
                f"PGPAF (mês de referência {meta.mes_referencia_precos}; vigência "
                f"{meta.vigencia_inicio.strftime('%d/%m/%Y')} a "
                f"{meta.vigencia_fim.strftime('%d/%m/%Y')})."
            ),
            provisional=meta.provisional,
        ),
        LegalCitation(
            norma="Lei nº 11.326/2006 e Decreto nº 5.996/2006",
            dispositivo="Art. 3º, § 3º / Regulamento PGPAF",
            url_oficial=_URL_LEI_11326,
            resumo=(
                "Institui a Política Nacional da Agricultura Familiar e o Programa de Garantia "
                "de Preços para a Agricultura Familiar (PGPAF)."
            ),
            provisional=False,
        ),
        LegalCitation(
            norma="Decreto nº 5.996/2006; MCR 10-15; Resolução CMN nº 5.312/2026",
            dispositivo="MCR 10-15-3-c e MCR 10-15-14",
            url_oficial=_URL_DECRETO_5996,
            resumo=(
                "Exige CAF ativo no Pronaf na data de pagamento; operações prorrogadas usam a "
                "nova data de vencimento; veda linhas agroindústria, floresta e cotas-partes."
            ),
            provisional=regras.provisional,
        ),
        LegalCitation(
            norma="gov.br/mda — Limites anuais e ordem de abatimento PGPAF",
            dispositivo="Orientações oficiais (11/02/2026)",
            url_oficial=_URL_GOVBR_SERVICO_PGPAF,
            resumo=(
                "Teto anual de R$ 5.000,00 (custeio) e R$ 2.000,00 (investimento) por "
                "agricultor(a)/instituição financeira/ano civil; abate Proagro Mais e bônus de "
                "adimplência antes de aplicar o PGPAF."
            ),
            provisional=False,
        ),
        LegalCitation(
            norma="Decreto-Lei nº 79/1966; Portarias MAPA nº 934/2026 e nº 895/2026",
            dispositivo="PGPM Safra 2026/2027",
            url_oficial=_URL_DL_79,
            resumo=(
                "Fixa os preços mínimos oficiais de produtos agropecuários por região/UF para "
                "referência dos instrumentos públicos de apoio à comercialização (CONAB)."
            ),
            provisional=False,
        ),
    ]


def listar_produtos_pgpaf(version: str = "pgpm-pgpaf-2026-12") -> dict[str, list[str]]:
    """Lista produtos PGPAF disponíveis mapeados para suas UFs ordenadas."""
    catalog = load_pgpm_pgpaf_params(version)
    grouped: dict[str, set[str]] = {}
    for entry in catalog.pgpaf:
        grouped.setdefault(entry.produto, set()).add(entry.uf)
    return {prod: sorted(ufs) for prod, ufs in sorted(grouped.items())}


def listar_produtos_pgpm(version: str = "pgpm-pgpaf-2026-12") -> dict[str, list[str]]:
    """Lista produtos PGPM disponíveis mapeados para suas UFs ordenadas."""
    catalog = load_pgpm_pgpaf_params(version)
    grouped: dict[str, set[str]] = {}
    for entry in catalog.pgpm:
        grouped.setdefault(entry.produto, set()).update(entry.ufs)
    return {prod: sorted(ufs) for prod, ufs in sorted(grouped.items())}


def simular_pgpm_pgpaf(payload: PgpmPgpafInput) -> PgpmPgpafResult:
    """Executa o simulador oficial PGPAF e o comparador opcional de preço mínimo PGPM."""
    catalog = load_pgpm_pgpaf_params(payload.versao_catalogo)
    meta = catalog.pgpaf_meta
    regras = catalog.pgpaf_regras
    if regras is None:
        raise ValueError(
            f"Catálogo '{payload.versao_catalogo}' não possui a seção obrigatória [pgpaf_regras]."
        )

    alertas: list[str] = []

    # 1. Vedações oficiais PGPAF (avalia todas para transparência completa).
    motivos: list[str] = []
    if not payload.possui_caf_ativo:
        motivos.append(
            "CAF ativo no Pronaf é obrigatório na data do pagamento "
            "(MCR 10-15-14; Resolução CMN nº 5.312/2026)."
        )
    if not payload.pagamento_ate_vencimento:
        motivos.append(
            "Pagamento fora do vencimento ou inadimplente perde o desconto PGPAF "
            "(operações prorrogadas consideram a nova data de vencimento — MCR 10-15-3-c)."
        )
    if not payload.pessoa_fisica:
        motivos.append(
            "Pessoa jurídica não é elegível ao PGPAF (exclusivo para pessoa física Pronaf)."
        )
    if payload.linha_pronaf in regras.linhas_excluidas:
        motivos.append(
            f"Linha Pronaf '{payload.linha_pronaf}' não é elegível ao PGPAF "
            "(vedações: agroindústria, floresta e cotas-partes)."
        )
    if payload.modalidade == "investimento" and payload.atividade_nao_agropecuaria:
        motivos.append(
            "Investimento em atividade não agropecuária não é elegível ao desconto PGPAF."
        )
    elegivel = len(motivos) == 0

    # 2. Critério de cálculo PGPAF (produto principal vs. cesta oficial).
    corte = regras.investimento_corte_produto_principal_pct
    prod_raw = (payload.produto_pgpaf or "").strip()
    usar_cesta = payload.modalidade == "investimento" and (
        payload.usar_cesta_investimento
        or payload.participacao_produto_renda_pct < corte
        or not prod_raw
        or _normalize_text(prod_raw) == _CESTA_OFFICIAL_NAME
    )

    criterio: CriterioCalculoPgpaF
    cesta_componentes: list[CestaComponenteResult] = []
    cesta_regra_nota: str | None = None
    unidade: str | None = None
    preco_garantia: Decimal | None = None
    preco_mercado: Decimal | None = None
    encontrado = False
    produto_considerado: str
    bonus_pct_tabela: Decimal

    if usar_cesta:
        criterio = "cesta_oficial"
        produto_considerado = "Cesta de produtos"
        unidade = "NSA"
        bonus_pct_tabela, encontrado, cesta_componentes, cesta_regra_nota = _resolve_cesta_uf(
            catalog, payload.uf
        )
        if (
            payload.modalidade == "investimento"
            and not payload.usar_cesta_investimento
            and prod_raw
            and payload.participacao_produto_renda_pct < corte
        ):
            alertas.append(
                f"No investimento, participação de "
                f"{_fmt_pct_br(payload.participacao_produto_renda_pct)}% ficou abaixo de "
                f"{_fmt_pct_br(corte)}%: aplicada a cesta oficial de 4 produtos."
            )
        if not encontrado:
            alertas.append(
                f"A cesta oficial não consta para a UF {payload.uf} na {meta.portaria}; "
                "o bônus vigente considerado na tabela é 0,00%."
            )
    else:
        criterio = "produto_principal"
        if not prod_raw:
            raise ValueError("Informe 'produto_pgpaf' para modalidade custeio.")
        entry = _find_pgpaf_entry(catalog, payload.uf, prod_raw)
        if entry is not None:
            produto_considerado = entry.produto
            unidade = entry.unidade
            encontrado = True
            preco_garantia = (
                quantize_brl(entry.preco_garantia) if entry.preco_garantia is not None else None
            )
            preco_mercado = (
                quantize_brl(entry.preco_mercado) if entry.preco_mercado is not None else None
            )
            bonus_pct_tabela = entry.bonus_pct.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if _normalize_text(entry.produto) == _CESTA_OFFICIAL_NAME:
                criterio = "cesta_oficial"
                _, _, cesta_componentes, cesta_regra_nota = _resolve_cesta_uf(catalog, payload.uf)
                if payload.modalidade == "custeio":
                    alertas.append(
                        "A 'Cesta de produtos' destina-se às operações de investimento "
                        "(quando nenhum produto atinge 35% da renda); confirme o enquadramento "
                        "com a instituição financeira."
                    )
        else:
            produto_considerado = prod_raw
            unidade = None
            encontrado = False
            bonus_pct_tabela = Decimal("0.00")
            alertas.append(
                f"O produto '{prod_raw}' não consta na {meta.portaria} para a UF {payload.uf}; "
                "o bônus vigente considerado na tabela é 0,00%."
            )

    if encontrado and bonus_pct_tabela == ZERO:
        alertas.append(
            f"O bônus vigente na tabela para '{produto_considerado}'/{payload.uf} é 0,00%."
        )

    bonus_pct_aplicado = bonus_pct_tabela if elegivel else Decimal("0.00")

    # 3. Comparação opcional de preço recebido vs. garantia/mercado PGPAF.
    preco_recebido_inf = (
        quantize_brl(payload.preco_recebido_pgpaf_brl)
        if payload.preco_recebido_pgpaf_brl is not None
        else None
    )
    dif_garantia = (
        quantize_brl(preco_recebido_inf - preco_garantia)
        if preco_recebido_inf is not None and preco_garantia is not None
        else None
    )
    dif_mercado = (
        quantize_brl(preco_recebido_inf - preco_mercado)
        if preco_recebido_inf is not None and preco_mercado is not None
        else None
    )

    # 4. Ordem oficial de abatimento: Proagro Mais + Adimplência -> PGPAF -> Teto anual.
    parcela = quantize_brl(payload.valor_parcela_brl)
    red_proagro = quantize_brl(payload.reducao_proagro_mais_brl)
    red_adimp = quantize_brl(payload.reducao_bonus_adimplencia_brl)
    base_calculo = max(ZERO, parcela - red_proagro - red_adimp)
    bonus_bruto = quantize_brl((base_calculo * bonus_pct_aplicado) / CEM)

    teto_anual = quantize_brl(
        regras.teto_anual_custeio
        if payload.modalidade == "custeio"
        else regras.teto_anual_investimento
    )
    ja_usado = quantize_brl(payload.bonus_ja_utilizado_ano_brl)
    teto_remanescente = max(ZERO, teto_anual - ja_usado)
    bonus_estimado = min(bonus_bruto, teto_remanescente)
    limitado_teto = elegivel and bonus_bruto > teto_remanescente
    parcela_liquida = max(ZERO, base_calculo - bonus_estimado)

    if red_proagro + red_adimp > parcela:
        alertas.append(
            "As reduções prévias (Proagro Mais + bônus de adimplência) superaram o valor da "
            "parcela; a base de cálculo do PGPAF foi limitada a R$ 0,00."
        )
    if limitado_teto:
        alertas.append(
            f"O desconto bruto calculado excedeu o teto anual remanescente de "
            f"{payload.modalidade} (teto oficial por agricultor/instituição/ano civil)."
        )

    if payload.modalidade == "custeio":
        antecipacao_nota = (
            f"Liquidação antecipada no custeio: permitida até {regras.antecipacao_custeio_dias} "
            "dias antes do vencimento, após o início da colheita "
            "(confirme com a instituição financeira)."
        )
    else:
        antecipacao_nota = (
            f"Liquidação antecipada no investimento: permitida até "
            f"{regras.antecipacao_investimento_dias} dias antes do vencimento "
            "(confirme com a instituição financeira)."
        )

    alertas.append(
        f"Vigência da tabela PGPAF ({meta.portaria}): "
        f"{meta.vigencia_inicio.strftime('%d/%m/%Y')} a {meta.vigencia_fim.strftime('%d/%m/%Y')} "
        f"(mês de referência de preços: {meta.mes_referencia_precos})."
    )

    pgpaf_res = PgpaFCalculoResult(
        elegivel=elegivel,
        motivos_inelegibilidade=motivos,
        modalidade=payload.modalidade,
        uf=payload.uf,
        criterio_calculo=criterio,
        produto_considerado=produto_considerado,
        unidade=unidade,
        produto_encontrado_na_portaria=encontrado,
        preco_garantia_brl=preco_garantia,
        preco_mercado_brl=preco_mercado,
        preco_recebido_informado_brl=preco_recebido_inf,
        diferenca_preco_garantia_brl=dif_garantia,
        diferenca_preco_mercado_brl=dif_mercado,
        bonus_pct_tabela=bonus_pct_tabela,
        bonus_pct_aplicado=bonus_pct_aplicado,
        cesta_componentes=cesta_componentes,
        cesta_regra_nota=cesta_regra_nota,
        valor_parcela_brl=parcela,
        reducao_proagro_mais_brl=red_proagro,
        reducao_bonus_adimplencia_brl=red_adimp,
        base_calculo_apos_abatimentos_brl=base_calculo,
        bonus_bruto_calculado_brl=bonus_bruto,
        teto_anual_brl=teto_anual,
        bonus_ja_utilizado_ano_brl=ja_usado,
        teto_anual_remanescente_brl=teto_remanescente,
        bonus_estimado_brl=bonus_estimado,
        limitado_pelo_teto=limitado_teto,
        parcela_liquida_estimada_brl=parcela_liquida,
        antecipacao_dias_nota=antecipacao_nota,
        portaria=meta.portaria,
        dou_publicacao=meta.dou_publicacao,
        mes_referencia_precos=meta.mes_referencia_precos,
        vigencia_inicio=meta.vigencia_inicio,
        vigencia_fim=meta.vigencia_fim,
    )

    # 5. Comparativo opcional PGPM (Portarias MAPA nº 934/2026 e nº 895/2026).
    pgpm_res: PgpmComparativoResult | None = None
    prod_pgpm_raw = (payload.produto_pgpm or "").strip()
    if prod_pgpm_raw and payload.preco_recebido_pgpm_brl is not None:
        pgpm_entry = _find_pgpm_entry(catalog, payload.uf, prod_pgpm_raw, oeste_ba=payload.oeste_ba)
        if pgpm_entry is None:
            raise ValueError(
                f"Produto PGPM '{prod_pgpm_raw}' não encontrado para a UF {payload.uf} "
                f"no catálogo '{payload.versao_catalogo}'."
            )
        p_ant = quantize_brl(pgpm_entry.preco_anterior)
        p_min = quantize_brl(pgpm_entry.preco_minimo)
        p_rec = quantize_brl(payload.preco_recebido_pgpm_brl)
        dif_unit = quantize_brl(p_rec - p_min)
        dif_pct = ((p_rec - p_min) * CEM / p_min).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        situacao: SituacaoPgpm
        if dif_unit < ZERO:
            situacao = "abaixo"
        elif dif_unit > ZERO:
            situacao = "acima"
        else:
            situacao = "igual"
        abaixo = situacao == "abaixo"

        qtd = payload.quantidade_unidades_pgpm
        val_total_dif = quantize_brl(dif_unit * qtd) if qtd is not None else None
        val_total_rec = quantize_brl(p_rec * qtd) if qtd is not None else None
        val_total_min = quantize_brl(p_min * qtd) if qtd is not None else None

        if abaixo:
            alertas.append(
                f"PGPM: preço recebido abaixo do mínimo oficial para {pgpm_entry.produto} "
                f"({pgpm_entry.regiao}). Verifique avisos e leilões ativos da CONAB "
                "(AGF, PEP, PEPRO, EGF/Contrato de Opção); sujeito a disponibilidade orçamentária."
            )

        pgpm_res = PgpmComparativoResult(
            produto=pgpm_entry.produto,
            regiao=pgpm_entry.regiao,
            especificacao=pgpm_entry.especificacao,
            unidade=pgpm_entry.unidade,
            portaria=pgpm_entry.portaria,
            vigencia_inicio=pgpm_entry.vigencia_inicio,
            vigencia_fim=pgpm_entry.vigencia_fim,
            preco_anterior_brl=p_ant,
            preco_minimo_brl=p_min,
            preco_recebido_brl=p_rec,
            diferenca_unitaria_brl=dif_unit,
            diferenca_pct=dif_pct,
            abaixo_do_minimo=abaixo,
            situacao=situacao,
            quantidade_unidades=qtd,
            valor_total_diferenca_brl=val_total_dif,
            valor_total_recebido_brl=val_total_rec,
            valor_total_minimo_brl=val_total_min,
            instrumentos_conab=list(_INSTRUMENTOS_CONAB) if abaixo else [],
            nota=pgpm_entry.nota,
        )
    elif prod_pgpm_raw or payload.preco_recebido_pgpm_brl is not None:
        alertas.append(
            "Para o comparativo PGPM, informe ambos o produto e o preço recebido por unidade."
        )

    return PgpmPgpafResult(
        versao_catalogo=catalog.meta.version,
        provisional=bool(catalog.meta.provisional or meta.provisional or regras.provisional),
        uf=payload.uf,
        pgpaf=pgpaf_res,
        pgpm=pgpm_res,
        alertas=alertas,
        citacoes=_build_citacoes(catalog),
        aviso_legal=AVISO_LEGAL_CAMPO,
    )


__all__ = [
    "listar_produtos_pgpaf",
    "listar_produtos_pgpm",
    "simular_pgpm_pgpaf",
]
