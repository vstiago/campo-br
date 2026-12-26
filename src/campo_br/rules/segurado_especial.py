"""Motor determinístico de enquadramento do Segurado Especial (Lei nº 8.213/1991).

Compara exatamente o limite de módulos fiscais sem arredondamento intermediário
(``area_total_ha <= max_modulos_fiscais * modulo_fiscal_ha``), verifica hipóteses
legais de descaracterização e avalia os requisitos etários e de carência da
aposentadoria por idade rural.
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from campo_br.catalog.municipios import get_municipio
from campo_br.core.citations import AVISO_LEGAL_CAMPO, LegalCitation
from campo_br.models.segurado_especial import (
    CROSS_LINK_DIREITOS_BR_INSS,
    SeguradoEspecialInput,
    SeguradoEspecialResult,
    StatusSeguradoEspecial,
)
from campo_br.params import StatutoryParams, load_params

_URL_LEI_8213 = "https://www.planalto.gov.br/ccivil_03/leis/l8213cons.htm"
_URL_DEC_3048 = "https://www.planalto.gov.br/ccivil_03/decreto/d3048.htm"
_URL_LEI_13846 = "https://www.planalto.gov.br/ccivil_03/_ato2019-2022/2019/lei/l13846.htm"
_MF_DISPLAY_QUANT = Decimal("0.0001")


def _fmt_dec_br(value: Decimal, *, min_decimals: int = 0) -> str:
    text = format(value, "f")
    if "." in text:
        int_part, frac_part = text.split(".", 1)
        frac_part = frac_part.rstrip("0")
        if len(frac_part) < min_decimals:
            frac_part = frac_part.ljust(min_decimals, "0")
        return f"{int_part},{frac_part}" if frac_part else int_part
    if min_decimals > 0:
        return f"{text},{'0' * min_decimals}"
    return text


def _build_checklist_provas() -> list[str]:
    """Lista educativa de documentos/provas materiais para autodeclaração rural (sem upload)."""
    return [
        "Autodeclaração do segurado especial (anexo oficial do INSS, Lei nº 13.846/2019) "
        "ratificada por bases públicas ou entidades conveniadas.",
        "Notas fiscais de entrada/saída ou talão/bloco de produtor rural comprovando "
        "comercialização da produção em regime familiar.",
        "Cadastro Nacional da Agricultura Familiar (CAF) ou DAP histórica dentro do prazo "
        "de validade (nunca informe o número neste aplicativo).",
        "Contratos de parceria, meação, arrendamento ou comodato rural devidamente assinados "
        "e com indicação da área explorada.",
        "Comprovantes cadastrais e tributários rurais (ITR, CCIR, declaração de imposto "
        "rural ou registro sindical rural) — apenas para guardar e apresentar ao INSS.",
        "Documentos contemporâneos que vinculem o grupo familiar ao campo: histórico escolar, "
        "certidões civis, ficha de saúde, título eleitoral ou comprovante de residência rural.",
    ]


def _build_citacoes(params: StatutoryParams) -> list[LegalCitation]:
    return [
        LegalCitation(
            norma="Lei nº 8.213/1991",
            dispositivo="Art. 11, VII, §§ 7º, 8º, 9º e 14; art. 39, I; art. 48, § 1º",
            url_oficial=_URL_LEI_8213,
            resumo=(
                "Define o segurado especial (até 4 MF, auxílio eventual até 120 pessoas-dia/ano, "
                "atividade urbana até 120 dias/ano) e a aposentadoria por idade rural "
                "(60 anos homem, 55 anos mulher, 180 meses de efetivo exercício)."
            ),
            provisional=params.segurado_especial.provisional,
        ),
        LegalCitation(
            norma="Decreto nº 3.048/1999",
            dispositivo="Art. 9º, VII",
            url_oficial=_URL_DEC_3048,
            resumo=(
                "Regulamenta os requisitos e hipóteses de descaracterização da condição "
                "de segurado especial no Regime Geral de Previdência Social (RGPS)."
            ),
            provisional=params.segurado_especial.provisional,
        ),
        LegalCitation(
            norma="Lei nº 13.846/2019",
            dispositivo="Art. 24 (alterou art. 106 da Lei nº 8.213/1991)",
            url_oficial=_URL_LEI_13846,
            resumo=(
                "Estabelece a autodeclaração do segurado especial ratificada por bases "
                "governamentais para comprovação do tempo de atividade rural."
            ),
            provisional=params.segurado_especial.provisional,
        ),
    ]


def avaliar_segurado_especial(
    inp: SeguradoEspecialInput,
    *,
    version_or_date: str | date | None = None,
) -> SeguradoEspecialResult:
    """Avalia enquadramento como Segurado Especial e aposentadoria por idade rural."""
    target_version: str | date = (
        version_or_date if version_or_date is not None else inp.versao_normativa
    )
    params = load_params(target_version)
    sp = params.segurado_especial
    municipio = get_municipio(inp.codigo_ibge)

    # Comparação EXATA sem arredondamento (nunca arredondar area/mf antes de comparar).
    limite_4_mf_ha = municipio.mf_ha * sp.max_modulos_fiscais
    dentro_limite_4_mf = inp.area_total_ha <= limite_4_mf_ha
    modulos_fiscais_exibicao = (inp.area_total_ha / municipio.mf_ha).quantize(
        _MF_DISPLAY_QUANT,
        rounding=ROUND_HALF_UP,
    )

    riscos: list[str] = []
    alertas: list[str] = []

    max_mf_txt = _fmt_dec_br(sp.max_modulos_fiscais)
    limite_ha_txt = _fmt_dec_br(limite_4_mf_ha)
    area_txt = _fmt_dec_br(inp.area_total_ha)

    if not dentro_limite_4_mf:
        riscos.append(
            f"Área explorada ({area_txt} ha) acima do limite exato de {max_mf_txt} módulos "
            f"fiscais em {municipio.name}/{municipio.uf} ({limite_ha_txt} ha)."
        )

    if inp.possui_empregado_permanente:
        riscos.append(
            "Contratação de empregado permanente descaracteriza o regime de economia familiar "
            "(Lei nº 8.213/1991, art. 11, VII)."
        )

    if inp.pessoas_dia_eventual_ano > sp.max_pessoas_dia_ano:
        riscos.append(
            f"Auxílio eventual de terceiros ({inp.pessoas_dia_eventual_ano} pessoas-dia/ano) "
            f"excede o teto legal de {sp.max_pessoas_dia_ano} pessoas-dia por ano civil "
            "(Lei nº 8.213/1991, art. 11, VII c/c § 7º)."
        )

    if inp.dias_atividade_urbana_ano > sp.max_dias_atividade_urbana_ano:
        riscos.append(
            f"Atividade remunerada urbana ({inp.dias_atividade_urbana_ano} dias/ano) excede "
            f"o limite legal de {sp.max_dias_atividade_urbana_ano} dias por ano civil "
            "(Lei nº 8.213/1991, art. 11, § 9º, III)."
        )

    if inp.possui_cnpj_ou_empresa:
        riscos.append(
            "Existência de registro empresarial ou participação societária gera risco real de "
            "descaracterização do regime de economia familiar (Lei nº 8.213/1991, art. 11, § 14). "
            "Exceção educativa: o art. 11, §§ 8º e 9º da Lei nº 8.213/1991 preserva o segurado "
            "especial em hipóteses restritas (como atividade artesanal com matéria-prima própria, "
            "turismo rural até 120 dias/ano ou atividade remunerada até 120 dias/ano), e MEI "
            "rural/sociedade rural deve ser analisado com cautela — confirme no INSS ou com "
            "advogado."
        )

    if inp.outra_fonte_renda_descaracterizante:
        riscos.append(
            "Outra fonte de renda não excetuada pelo art. 11, §§ 8º e 9º da Lei nº 8.213/1991 "
            "afasta o enquadramento como segurado especial."
        )

    enquadrado = len(riscos) == 0
    status_enquadramento: StatusSeguradoEspecial = "enquadrado" if enquadrado else "desenquadrado"

    idade_minima = (
        sp.idade_aposentadoria_homem if inp.sexo == "M" else sp.idade_aposentadoria_mulher
    )
    meses_carencia_exigidos = sp.carencia_meses
    meses_carencia_estimados = inp.anos_atividade_rural * 12
    anos_faltantes_idade = max(0, idade_minima - inp.idade_anos)
    if meses_carencia_estimados < meses_carencia_exigidos:
        anos_faltantes_tempo = ((meses_carencia_exigidos - meses_carencia_estimados) + 11) // 12
    else:
        anos_faltantes_tempo = 0

    elegivel_aposentadoria_rural = (
        enquadrado
        and inp.idade_anos >= idade_minima
        and meses_carencia_estimados >= meses_carencia_exigidos
    )

    funrural_se_pct = _fmt_dec_br(params.funrural.segurado_especial.total, min_decimals=2)
    compatibilidade_politicas = [
        (
            "CAF (Cadastro Nacional da Agricultura Familiar): situação informada como ativa."
            if inp.possui_caf_ativa
            else "CAF (Cadastro Nacional da Agricultura Familiar): recomendada para comprovar "
            "acesso a políticas públicas rurais (emitida via EMATER/ATER ou entidade habilitada)."
        ),
        (
            f"PRONAF: o limite fundiário de até {max_mf_txt} módulos fiscais é compatível com "
            "o critério de área do PRONAF; a concessão também exige critérios de renda e origem."
            if dentro_limite_4_mf
            else f"PRONAF: área acima de {max_mf_txt} módulos fiscais inviabiliza o enquadramento "
            "fundiário geral do PRONAF."
        ),
        (
            "PAA (Programa de Aquisição de Alimentos): produtores enquadrados na agricultura "
            "familiar com CAF ativa podem participar de chamadas públicas e compras institucionais."
        ),
        (
            f"FUNRURAL: alíquota total sobre a comercialização da produção rural de "
            f"{funrural_se_pct}% (previdência, RAT e SENAR somados), sem opção de substituição "
            "pela folha de pagamento."
        ),
    ]

    if not enquadrado:
        alertas.append(
            "Há pelo menos um fator de risco ou descaracterização. Caso perca a condição de "
            "segurado especial, o produtor passa a contribuir como contribuinte individual rural "
            "para manter cobertura previdenciária."
        )
    elif inp.pessoas_dia_eventual_ano == sp.max_pessoas_dia_ano:
        alertas.append(
            f"Auxílio eventual exatamente no teto legal de {sp.max_pessoas_dia_ano} "
            "pessoas-dia/ano: qualquer contratação adicional no mesmo ano civil descaracteriza "
            "o enquadramento."
        )
    if enquadrado and inp.dias_atividade_urbana_ano == sp.max_dias_atividade_urbana_ano:
        alertas.append(
            f"Atividade urbana exatamente no teto legal de {sp.max_dias_atividade_urbana_ano} "
            "dias/ano: dias adicionais no mesmo ano civil afastam a condição de segurado especial."
        )

    if elegivel_aposentadoria_rural:
        alertas.append(
            "Pelos dados informados, há atendimento dos requisitos de idade e tempo mínimo para "
            "aposentadoria por idade rural. A concessão depende da comprovação material no INSS."
        )
    else:
        alertas.append(
            f"Faltam {anos_faltantes_idade} ano(s) de idade e {anos_faltantes_tempo} ano(s) de "
            "atividade rural para a regra específica de aposentadoria por idade rural "
            f"({idade_minima} anos e {meses_carencia_exigidos // 12} anos de exercício rural)."
        )

    alertas.append(
        "Este módulo avalia exclusivamente regras específicas do Segurado Especial rural. "
        "Para aposentadoria híbrida, regras de transição ou demais benefícios do INSS, "
        "utilize o simulador geral do direitos-br."
    )

    if not inp.possui_caf_ativa:
        alertas.append(
            "Manter a CAF ativa na EMATER/ATER facilita a comprovação da atividade familiar e "
            "o acesso ao PRONAF e ao PAA."
        )

    return SeguradoEspecialResult(
        versao_parametros=params.meta.version,
        provisional=sp.provisional,
        codigo_ibge=str(municipio.code_muni),
        municipio_nome=municipio.name,
        uf=municipio.uf,
        modulo_fiscal_ha=municipio.mf_ha,
        limite_4_mf_ha=limite_4_mf_ha,
        modulos_fiscais_exibicao=modulos_fiscais_exibicao,
        dentro_limite_4_mf=dentro_limite_4_mf,
        enquadrado=enquadrado,
        status_enquadramento=status_enquadramento,
        riscos_descaracterizacao=riscos,
        elegivel_aposentadoria_rural=elegivel_aposentadoria_rural,
        idade_minima_aposentadoria=idade_minima,
        meses_carencia_exigidos=meses_carencia_exigidos,
        meses_carencia_estimados=meses_carencia_estimados,
        anos_faltantes_idade=anos_faltantes_idade,
        anos_faltantes_tempo=anos_faltantes_tempo,
        compatibilidade_politicas=compatibilidade_politicas,
        checklist_provas=_build_checklist_provas(),
        alertas=alertas,
        cross_link_direitos_br=CROSS_LINK_DIREITOS_BR_INSS,
        citacoes=_build_citacoes(params),
        aviso_legal=AVISO_LEGAL_CAMPO,
    )


__all__ = ["avaliar_segurado_especial"]
