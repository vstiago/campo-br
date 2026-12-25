"""Motor determinístico do comparador FUNRURAL 2026/2027 (comercialização vs. folha).

Regras implementadas com aritmética exata (``Decimal`` / ``ROUND_HALF_UP``) e
parâmetros normativos carregados exclusivamente dos arquivos TOML via ``load_params``:

- Produtor Rural Pessoa Física (contribuinte individual empregador):
  Lei nº 8.212/1991, arts. 22 e 25, § 13; Lei nº 9.528/1997, art. 6º (SENAR 0,20%
  mantido sobre a comercialização mesmo na opção pela folha).
- Produtor Rural Pessoa Jurídica:
  Lei nº 8.870/1994, art. 25, §§ 1º e 7º; IN RFB nº 2.110/2022 (opção irretratável
  anual na competência janeiro).
- Segurado Especial:
  Lei nº 8.212/1991, arts. 12, VII, e 25, I e II (somente comercialização, sem opção
  pela folha).
- Ano híbrido 2027:
  LC nº 224/2025 e IN RFB nº 2.321/2026 (jan-fev/2027); LC nº 239/2026 (mar-dez/2027,
  provisório até regulamentação da RFB).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from campo_br.core.citations import AVISO_LEGAL_CAMPO, LegalCitation, StatutoryDeadline
from campo_br.core.money import CEM, ZERO, quantize_brl, quantize_pct
from campo_br.models.funrural import (
    AnoReferenciaFunrural,
    FunruralInput,
    FunruralResult,
    OpcaoFunrural,
)
from campo_br.params import FunruralAliquota, FunruralParams, StatutoryParams, load_params

_MESES_JAN_FEV = Decimal("2")
_MESES_ANO = Decimal("12")

_URL_LEI_8212 = "https://www.planalto.gov.br/ccivil_03/leis/l8212cons.htm"
_URL_LEI_8870 = "https://www.planalto.gov.br/ccivil_03/leis/l8870.htm"
_URL_LEI_9528 = "https://www.planalto.gov.br/ccivil_03/leis/l9528.htm"


def _resolve_ano_referencia(
    payload: FunruralInput,
    params: StatutoryParams,
) -> AnoReferenciaFunrural:
    if payload.ano_referencia is not None:
        return payload.ano_referencia
    meta_year = params.meta.effective_from.year
    if meta_year == 2026:
        return 2026
    if meta_year == 2027:
        return 2027
    raise ValueError(
        f"Ano da versão de parâmetros ({meta_year}) não suportado sem "
        "ano_referencia explícito (2026 ou 2027)."
    )


def _select_aliquotas(
    payload: FunruralInput,
    fp: FunruralParams,
    ano_referencia: AnoReferenciaFunrural,
) -> tuple[FunruralAliquota, FunruralAliquota]:
    if payload.perfil == "segurado_especial":
        return fp.segurado_especial, fp.segurado_especial
    if payload.perfil == "pf_contribuinte_individual":
        if ano_referencia == 2026:
            return fp.pf_jan_fev, fp.pf_jan_fev
        return fp.pf_jan_fev, fp.pf_mar_dez
    if ano_referencia == 2026:
        return fp.pj_jan_fev, fp.pj_jan_fev
    return fp.pj_jan_fev, fp.pj_mar_dez


def _build_citations(
    payload: FunruralInput,
    aliq_jan_fev: FunruralAliquota,
    aliq_mar_dez: FunruralAliquota,
    fp: FunruralParams,
    ano_referencia: AnoReferenciaFunrural,
) -> list[LegalCitation]:
    citacoes: list[LegalCitation] = []
    if payload.perfil == "segurado_especial":
        citacoes.append(
            LegalCitation(
                norma="Lei nº 8.212/1991",
                dispositivo="Arts. 12, VII, e 25, I e II",
                url_oficial=_URL_LEI_8212,
                resumo=(
                    "Contribuição do segurado especial incidente exclusivamente sobre a receita "
                    "bruta da comercialização da produção rural, sem opção pela folha."
                ),
            )
        )
        citacoes.append(
            LegalCitation(
                norma="Lei nº 9.528/1997",
                dispositivo="Art. 6º",
                url_oficial=_URL_LEI_9528,
                resumo="Contribuição destinada ao SENAR sobre a comercialização da produção rural.",
            )
        )
        return citacoes

    if payload.perfil == "pf_contribuinte_individual":
        citacoes.append(
            LegalCitation(
                norma="Lei nº 8.212/1991",
                dispositivo="Arts. 22 e 25, § 13",
                url_oficial=_URL_LEI_8212,
                resumo=(
                    "Alíquotas da comercialização e opção anual irretratável pela contribuição "
                    "patronal sobre a folha de pagamento (cota patronal + RAT x FAP)."
                ),
            )
        )
        citacoes.append(
            LegalCitation(
                norma="Lei nº 9.528/1997",
                dispositivo="Art. 6º",
                url_oficial=_URL_LEI_9528,
                resumo=(
                    "Contribuição ao SENAR sobre a comercialização da produção rural do produtor "
                    "pessoa física, mantida mesmo quando há opção pela folha de pagamento."
                ),
            )
        )
    else:
        citacoes.append(
            LegalCitation(
                norma="Lei nº 8.870/1994",
                dispositivo="Art. 25, §§ 1º e 7º",
                url_oficial=_URL_LEI_8870,
                resumo=(
                    "Contribuição da pessoa jurídica rural sobre a comercialização e opção anual "
                    "irretratável pela contribuição patronal sobre a folha de pagamento."
                ),
            )
        )
        citacoes.append(
            LegalCitation(
                norma="IN RFB nº 2.110/2022",
                dispositivo="Regras de opção pela folha na atividade rural",
                resumo=(
                    "Formalização anual irretratável da opção pela folha na competência janeiro "
                    "e disciplina de substituição das contribuições previdenciárias rurais."
                ),
            )
        )

    citacoes.append(
        LegalCitation(
            norma="LC nº 224/2025 e IN RFB nº 2.321/2026",
            dispositivo="Majoração sobre Previdência e RAT (comercialização)",
            resumo=(
                f"Alíquota de comercialização aplicada em 2026 e jan-fev/2027 "
                f"({aliq_jan_fev.total}% no perfil selecionado)."
            ),
            provisional=aliq_jan_fev.provisional,
        )
    )

    if ano_referencia == 2027 and (
        aliq_mar_dez.total != aliq_jan_fev.total or aliq_mar_dez.provisional
    ):
        vigencia_str = fp.data_vigencia_lc239.strftime("%d/%m/%Y")
        citacoes.append(
            LegalCitation(
                norma="LC nº 239/2026",
                dispositivo=f"Vigência prevista a partir de {vigencia_str}",
                resumo=(
                    f"Projeção de alíquota de comercialização para mar-dez/2027 "
                    f"({aliq_mar_dez.total}% no perfil selecionado), pendente de ato "
                    "regulamentar da Receita Federal."
                ),
                provisional=aliq_mar_dez.provisional,
            )
        )

    return citacoes


def calcular_funrural(
    payload: FunruralInput,
    *,
    params: StatutoryParams | None = None,
    version_or_date: str | date | None = None,
) -> FunruralResult:
    """Compara FUNRURAL sobre comercialização vs. folha com aritmética Decimal exata."""
    if params is not None and version_or_date is not None:
        raise ValueError("Informe apenas 'params' ou 'version_or_date', não ambos.")

    resolved_params = params if params is not None else load_params(version_or_date)
    fp = resolved_params.funrural
    ano_referencia = _resolve_ano_referencia(payload, resolved_params)
    aliq_jan_fev, aliq_mar_dez = _select_aliquotas(payload, fp, ano_referencia)

    alertas: list[str] = []
    if (
        ano_referencia == 2027
        and payload.perfil != "segurado_especial"
        and resolved_params.meta.effective_from.year < 2027
    ):
        alertas.append(
            f"Atenção: ano_referencia=2027 avaliado com a versão de parâmetros "
            f"'{resolved_params.meta.version}' (pré-2027). Para projetar o ano híbrido "
            "com mar-dez/2027 sob a LC nº 239/2026, utilize a versão '2027-01'."
        )

    # Divisão da receita anual com soma exata garantida
    receita_total = quantize_brl(payload.receita_bruta_anual_brl)
    if payload.percentual_receita_jan_fev_pct is None:
        receita_jan_fev_brl = quantize_brl((receita_total * _MESES_JAN_FEV) / _MESES_ANO)
        if payload.perfil != "segurado_especial" and ano_referencia == 2027:
            alertas.append(
                "Distribuição linear padrão aplicada (2/12 = 16,6667% em jan-fev e 10/12 em "
                "mar-dez). Em propriedades sazonais, informe percentual_receita_jan_fev_pct "
                "para refinar a alíquota efetiva e o ponto de equilíbrio."
            )
    else:
        receita_jan_fev_brl = quantize_brl(
            (receita_total * payload.percentual_receita_jan_fev_pct) / CEM
        )
    receita_mar_dez_brl = receita_total - receita_jan_fev_brl

    # Comercialização: soma exata prev_rat + senar == total
    prev_rat_pct_jan_fev = aliq_jan_fev.prev + aliq_jan_fev.rat
    prev_rat_pct_mar_dez = aliq_mar_dez.prev + aliq_mar_dez.rat

    comerc_prev_rat_jan_fev = quantize_brl((receita_jan_fev_brl * prev_rat_pct_jan_fev) / CEM)
    comerc_prev_rat_mar_dez = quantize_brl((receita_mar_dez_brl * prev_rat_pct_mar_dez) / CEM)
    comercializacao_prev_rat_brl = comerc_prev_rat_jan_fev + comerc_prev_rat_mar_dez

    comerc_senar_jan_fev = quantize_brl((receita_jan_fev_brl * aliq_jan_fev.senar) / CEM)
    comerc_senar_mar_dez = quantize_brl((receita_mar_dez_brl * aliq_mar_dez.senar) / CEM)
    comercializacao_senar_brl = comerc_senar_jan_fev + comerc_senar_mar_dez

    comercializacao_total_brl = comercializacao_prev_rat_brl + comercializacao_senar_brl

    if receita_total == ZERO:
        aliquota_efetiva_comercializacao_pct = Decimal("0.0000")
    else:
        aliquota_efetiva_comercializacao_pct = quantize_pct(
            (comercializacao_total_brl * CEM) / receita_total,
            places=4,
        )

    aliquota_mar_dez_provisoria = aliq_mar_dez.provisional
    provisional = aliq_jan_fev.provisional or aliq_mar_dez.provisional

    # Segurado especial: não possui opção pela folha de pagamento
    if payload.perfil == "segurado_especial":
        alertas.append(
            f"Segurado especial não é elegível à opção pela folha de pagamento: recolhe "
            f"exclusivamente sobre a comercialização ({aliq_jan_fev.total}% fixo — "
            "LC nº 224/2025 e LC nº 239/2026 não alteraram a alíquota do segurado especial)."
        )
        if payload.folha_salarial_anual_brl > ZERO:
            alertas.append(
                "Foi informada folha salarial anual > R$ 0,00 para segurado especial. "
                "Confirme com contador rural ou EMATER se a contratação de mão de obra "
                "permanente acima do limite legal descaracteriza o enquadramento "
                "(Lei nº 8.212/1991, art. 12, § 8º, III)."
            )
        return FunruralResult(
            versao_parametros=resolved_params.meta.version,
            provisional=provisional,
            ano_referencia=ano_referencia,
            perfil=payload.perfil,
            receita_jan_fev_brl=receita_jan_fev_brl,
            receita_mar_dez_brl=receita_mar_dez_brl,
            aliquota_jan_fev_pct=aliq_jan_fev.total,
            aliquota_mar_dez_pct=aliq_mar_dez.total,
            aliquota_efetiva_comercializacao_pct=aliquota_efetiva_comercializacao_pct,
            comercializacao_prev_rat_brl=comercializacao_prev_rat_brl,
            comercializacao_senar_brl=comercializacao_senar_brl,
            comercializacao_total_brl=comercializacao_total_brl,
            folha_elegivel_opcao=False,
            folha_aliquota_patronal_rat_fap_pct=Decimal("0.0000"),
            folha_prev_rat_brl=ZERO,
            folha_senar_sobre_comercializacao_brl=ZERO,
            folha_total_brl=ZERO,
            ponto_equilibrio_folha_brl=None,
            ponto_equilibrio_folha_pct_receita=None,
            opcao_mais_economica="nao_aplicavel",
            economia_anual_brl=ZERO,
            prazo_opcao=None,
            aliquota_mar_dez_provisoria=aliquota_mar_dez_provisoria,
            alertas=alertas,
            citacoes=_build_citations(payload, aliq_jan_fev, aliq_mar_dez, fp, ano_referencia),
            aviso_legal=AVISO_LEGAL_CAMPO,
        )

    # PF contribuinte individual ou PJ rural
    folha_total_input = quantize_brl(payload.folha_salarial_anual_brl)
    rat_pct = fp.rat_padrao_pct if payload.rat_folha_pct is None else payload.rat_folha_pct
    fap_val = fp.fap_padrao if payload.fap is None else payload.fap

    folha_pct_exact = fp.folha_patronal_pct + (rat_pct * fap_val)
    folha_aliquota_patronal_rat_fap_pct = quantize_pct(folha_pct_exact, places=4)
    taxa_folha_comparada = folha_pct_exact / CEM
    folha_prev_rat_brl = quantize_brl(folha_total_input * taxa_folha_comparada)

    senar_label = (
        f"{aliq_jan_fev.senar}%"
        if aliq_jan_fev.senar == aliq_mar_dez.senar
        else f"{aliq_jan_fev.senar}% em jan-fev e {aliq_mar_dez.senar}% em mar-dez"
    )
    if payload.perfil == "pf_contribuinte_individual":
        # Na PF, o SENAR sobre a comercialização permanece devido mesmo na opção pela folha.
        folha_senar_sobre_comercializacao_brl = comercializacao_senar_brl
        base_comparada_pe = comercializacao_prev_rat_brl
        alertas.append(
            f"Para produtor rural pessoa física (PF), o SENAR ({senar_label} sobre a "
            "receita bruta) permanece devido mesmo na opção pela folha de pagamento "
            "(Lei nº 9.528/1997, art. 6º); por isso, o ponto de equilíbrio compara apenas "
            "Previdência + RAT."
        )
    else:
        # Na PJ rural (Lei nº 8.870/1994, art. 25, § 7º / IN RFB nº 2.110/2022), a opção pela
        # folha substitui a contribuição sobre a comercialização neste comparador.
        folha_senar_sobre_comercializacao_brl = ZERO
        base_comparada_pe = comercializacao_total_brl
        alertas.append(
            "Para PJ rural, este comparador trata a contribuição sobre comercialização "
            f"(incluindo SENAR PJ de {senar_label}) como substituída pela folha na "
            "opção anual (comercializacao_total_brl vs. folha_prev_rat_brl). Contribuições "
            "sobre a folha comuns aos dois regimes, FGTS, descontos de empregados e eventual "
            "SENAR/Outras Entidades (terceiros) sobre folha em atividades autônomas devem ser "
            "conferidos com o contador rural."
        )

    folha_total_brl = folha_prev_rat_brl + folha_senar_sobre_comercializacao_brl

    if taxa_folha_comparada > ZERO:
        pe_brl = quantize_brl(base_comparada_pe / taxa_folha_comparada)
        ponto_equilibrio_folha_brl: Decimal | None = pe_brl
        ponto_equilibrio_folha_pct_receita: Decimal | None = (
            None
            if receita_total == ZERO
            else quantize_pct((pe_brl * CEM) / receita_total, places=4)
        )
    else:
        ponto_equilibrio_folha_brl = None
        ponto_equilibrio_folha_pct_receita = None
        alertas.append(
            "Ponto de equilíbrio não calculado porque a alíquota comparada sobre a folha "
            "(patronal + RAT x FAP) é igual a 0,00%."
        )

    if folha_total_brl < comercializacao_total_brl:
        opcao_mais_economica: OpcaoFunrural = "folha"
        economia_anual_brl = comercializacao_total_brl - folha_total_brl
    elif comercializacao_total_brl < folha_total_brl:
        opcao_mais_economica = "comercializacao"
        economia_anual_brl = folha_total_brl - comercializacao_total_brl
    else:
        opcao_mais_economica = "empate"
        economia_anual_brl = ZERO

    alertas.append(
        "FGTS e descontos previdenciários/fiscais retidos dos empregados ficam fora desta "
        "comparação, pois são custos comuns aos regimes de comercialização e de folha."
    )

    prazo_opcao: StatutoryDeadline | None = None
    if ano_referencia == 2027:
        prazo_str = fp.prazo_opcao_janeiro_2027.strftime("%d/%m/%Y")
        prazo_opcao = StatutoryDeadline(
            descricao=(
                "Opção anual irretratável na competência janeiro/2027 (via eSocial/DCTFWeb) "
                "entre comercialização e folha de pagamento, válida para todo o ano de 2027."
            ),
            prazo_quantidade=0,
            unidade="dias_corridos",
            data_limite=fp.prazo_opcao_janeiro_2027,
            base_legal=(
                "Lei nº 8.212/1991, art. 25, § 13; Lei nº 8.870/1994, art. 25, § 7º; "
                "IN RFB nº 2.110/2022"
            ),
            provisional=False,
        )
        alertas.append(
            f"A opção exercida na competência janeiro/2027 (vencimento em {prazo_str}) é "
            "irretratável para todo o ano-calendário de 2027."
        )
    else:
        alertas.append(
            "Para o ano-calendário de 2026, a opção entre comercialização e folha também é "
            "irretratável e deve ser formalizada na competência janeiro do próprio exercício."
        )

    if aliquota_mar_dez_provisoria:
        vigencia_str = fp.data_vigencia_lc239.strftime("%d/%m/%Y")
        alertas.append(
            f"ATENÇÃO: A alíquota projetada de mar-dez/2027 ({aliq_mar_dez.total}%, vigência "
            f"prevista em {vigencia_str}) é PROVISÓRIA e aguarda regulamentação por IN RFB "
            "da LC nº 239/2026."
        )

    return FunruralResult(
        versao_parametros=resolved_params.meta.version,
        provisional=provisional,
        ano_referencia=ano_referencia,
        perfil=payload.perfil,
        receita_jan_fev_brl=receita_jan_fev_brl,
        receita_mar_dez_brl=receita_mar_dez_brl,
        aliquota_jan_fev_pct=aliq_jan_fev.total,
        aliquota_mar_dez_pct=aliq_mar_dez.total,
        aliquota_efetiva_comercializacao_pct=aliquota_efetiva_comercializacao_pct,
        comercializacao_prev_rat_brl=comercializacao_prev_rat_brl,
        comercializacao_senar_brl=comercializacao_senar_brl,
        comercializacao_total_brl=comercializacao_total_brl,
        folha_elegivel_opcao=True,
        folha_aliquota_patronal_rat_fap_pct=folha_aliquota_patronal_rat_fap_pct,
        folha_prev_rat_brl=folha_prev_rat_brl,
        folha_senar_sobre_comercializacao_brl=folha_senar_sobre_comercializacao_brl,
        folha_total_brl=folha_total_brl,
        ponto_equilibrio_folha_brl=ponto_equilibrio_folha_brl,
        ponto_equilibrio_folha_pct_receita=ponto_equilibrio_folha_pct_receita,
        opcao_mais_economica=opcao_mais_economica,
        economia_anual_brl=economia_anual_brl,
        prazo_opcao=prazo_opcao,
        aliquota_mar_dez_provisoria=aliquota_mar_dez_provisoria,
        alertas=alertas,
        citacoes=_build_citations(payload, aliq_jan_fev, aliq_mar_dez, fp, ano_referencia),
        aviso_legal=AVISO_LEGAL_CAMPO,
    )


__all__ = ["calcular_funrural"]
