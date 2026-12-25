"""Orquestrador Raio-X do Produtor Rural em 1 tela (WBS 3.6).

Consolida de forma determinística, offline-first e 100% Zero-PII os 5 motores de
domínio do ``campo-br`` sem duplicar regras legais nem fixar alíquotas, limites
ou datas no código Python:

- ``terra-itr``: módulos fiscais, porte fundiário, pequena gleba, ITR e RL;
- ``funrural``: comparador comercialização vs. folha (ano híbrido 2027 e prazo);
- ``reforma-rural``: enquadramento LC nº 214/2025, dispensa CNPJ e transição 2027;
- ``credito-safra``: Plano Safra 2026/2027 (PRONAF/PRONAMP/Empresarial), PROAGRO
  e Garantia-Safra;
- ``zarc``: janelas ZARC por cultura/solo (quando ``cultura_principal`` é
  informada), culturas disponíveis no município e histórico climático S2iD/DOU +
  AdaptaBrasil (sempre offline por padrão).

Esquema canônico dos fragmentos ``#s=`` (Zero-PII, URL-encoded query string):

- ``m``: código IBGE municipal de 7 dígitos (``code_muni``);
- ``a``: área total em hectares (``area_total_ha``);
- ``r``: receita bruta anual em R$ (``receita_bruta_anual_brl``);
- ``pr``: percentual de renda agropecuária (``percentual_renda_agropecuaria_pct``);
- ``f``: folha salarial anual em R$ (omitido quando ``None``);
- ``pf``: perfil previdenciário aplicado no FUNRURAL;
- ``tp``: tipo de pessoa na Reforma Tributária (``pf`` ou ``pj``);
- ``cfv``: flag booleana ``"1"``/``"0"`` indicando CAF/DAP ativo (nunca o número);
- ``crv``: flag booleana ``"1"``/``"0"`` indicando CAR validado (nunca o código);
- ``c``: cultura principal (omitido quando ``None``);
- ``s``: classe de solo AD1-AD6/Tipo 1-3 (omitido quando ``None``);
- ``yr``: ano de referência do FUNRURAL (``2026`` ou ``2027``);
- ``v``: versão dos parâmetros TOML aplicada (ex.: ``"2027-01"``);
- ``t``: trilha recomendada (``familiar``, ``medio_empresarial`` ou ``tecnico``).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from campo_br.catalog.municipios import MunicipioAgro, get_municipio
from campo_br.core.citations import AVISO_LEGAL_CAMPO, LegalCitation, StatutoryDeadline
from campo_br.core.money import CEM, ZERO, format_brl, quantize_brl
from campo_br.core.zero_pii import assert_no_pii_in_mapping
from campo_br.models.credito_safra import CreditoSafraInput, CreditoSafraResult
from campo_br.models.funrural import (
    AnoReferenciaFunrural,
    FunruralInput,
    FunruralResult,
    PerfilFunrural,
)
from campo_br.models.raio_x import (
    AlertaRaioX,
    ModuloRaioX,
    PerfilProdutorRaioX,
    RaioXProdutorInput,
    RaioXResult,
    SeveridadeAlertaRaioX,
    TerraItrResumo,
    TrilhaRaioX,
)
from campo_br.models.reforma_rural import ReformaRuralInput, ReformaRuralResult, TipoPessoaRural
from campo_br.models.terra_itr import TerraItrInput, TerraItrResult
from campo_br.models.zarc import HistoricoClimaticoMunicipal, ZarcInput, ZarcResult
from campo_br.params import StatutoryParams, load_params
from campo_br.rules.credito_safra import calcular_credito_safra
from campo_br.rules.funrural import calcular_funrural
from campo_br.rules.reforma_rural import calcular_reforma_rural
from campo_br.rules.terra_itr import calcular_terra_itr
from campo_br.rules.zarc import (
    HttpOpener,
    consultar_zarc,
    gerar_deeplink_atlas_risco,
    listar_culturas_municipio,
)

_MF_SOURCE_AREA_OPERACIONAL = "area_operacional_ibge_fallback"
_MF_SOURCE_DISTRITO_ESTADUAL = "distrito_estadual_ref_fallback"
_MF_SOURCE_PARENT_MUNICIPALITY = "incra_parent_municipality_fallback"

_FALLBACK_MF_SOURCES: frozenset[str] = frozenset(
    {
        _MF_SOURCE_AREA_OPERACIONAL,
        _MF_SOURCE_DISTRITO_ESTADUAL,
        _MF_SOURCE_PARENT_MUNICIPALITY,
    }
)

_SEVERIDADE_RANK: dict[SeveridadeAlertaRaioX, int] = {
    "critico": 0,
    "alto": 1,
    "medio": 2,
    "info": 3,
}

# Limiar de triagem de severidade para alertas (não é parâmetro legal/normativo).
_S2ID_SECA_ALTO_MIN = 5
_REFORMA_PROXIMIDADE_PCT = Decimal("80")

_PERFIL_FUNRURAL_MAP: dict[PerfilProdutorRaioX, PerfilFunrural] = {
    "pf_familiar_caf": "segurado_especial",
    "pf_produtor": "pf_contribuinte_individual",
    "pj_rural": "pj_rural",
}

_TIPO_PESSOA_MAP: dict[PerfilProdutorRaioX, TipoPessoaRural] = {
    "pf_familiar_caf": "pf",
    "pf_produtor": "pf",
    "pj_rural": "pj",
}

# Chaves estritamente não pessoais aceitas nos fragmentos #s= (documentadas no módulo).
SAFE_DEEPLINK_KEYS: frozenset[str] = frozenset(
    {"m", "a", "r", "pr", "f", "pf", "tp", "cfv", "crv", "c", "s", "yr", "v", "t"}
)


def _fmt_dec_ascii(value: Decimal) -> str:
    return format(value, "f")


def _fmt_pct_br(value: Decimal) -> str:
    return format(value, "f").replace(".", ",")


def _resolve_params(
    payload: RaioXProdutorInput,
    params: StatutoryParams | None,
    version_or_date: str | date | None,
) -> StatutoryParams:
    if params is not None and version_or_date is not None:
        raise ValueError("Informe apenas 'params' ou 'version_or_date', não ambos.")
    if payload.params_version is not None and (params is not None or version_or_date is not None):
        raise ValueError(
            "Informe a versão normativa apenas em payload.params_version, "
            "'params' ou 'version_or_date' (não combine ambos)."
        )
    if params is not None:
        return params
    target: str | date | None = (
        version_or_date if version_or_date is not None else payload.params_version
    )
    return load_params(target)


def _normalize_base_url(base_url: str) -> str:
    if not base_url:
        return ""
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F or ch.isspace() for ch in base_url):
        raise ValueError(
            f"base_url inválida: {base_url!r} (espaços e caracteres de controle não permitidos)."
        )
    if "\\" in base_url:
        raise ValueError(f"base_url inválida: {base_url!r} (barra invertida não permitida).")
    cleaned = base_url.rstrip("/")
    if not cleaned:
        return ""
    if cleaned.startswith("/"):
        if cleaned.startswith("//") or "?" in cleaned or "#" in cleaned:
            raise ValueError(f"base_url relativa inválida: {base_url!r}.")
        segments = cleaned.split("/")
        if any(seg in {".", ".."} for seg in segments):
            raise ValueError(f"base_url relativa inválida (segmento '.' ou '..'): {base_url!r}.")
        return cleaned
    parsed = urlsplit(cleaned)
    try:
        _ = parsed.port
    except ValueError as exc:
        raise ValueError(f"base_url inválida (porta inválida): {base_url!r}.") from exc
    if (
        parsed.scheme.lower() != "https"
        or not parsed.netloc
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError(
            f"base_url inválida: {base_url!r}. Informe '', caminho relativo '/...' ou URL https://."
        )
    if any(seg in {".", ".."} for seg in parsed.path.split("/")):
        raise ValueError(f"base_url inválida (segmento '.' ou '..'): {base_url!r}.")
    return cleaned


def _build_module_deeplink(
    base_prefix: str,
    modulo: ModuloRaioX,
    state: dict[str, str],
    *,
    numeric_keys: frozenset[str],
) -> str:
    unexpected = set(state) - SAFE_DEEPLINK_KEYS
    if unexpected:
        raise ValueError(f"Chaves não permitidas no deep-link #s=: {sorted(unexpected)}.")
    # Valida chaves contra PROHIBITED_PII_KEYS e valores textuais contra padrões de PII.
    # Campos numéricos puros (ex.: receitas >= R$ 10 bi) não são escaneados como texto livre.
    sanitized_check = {k: ("" if k in numeric_keys else v) for k, v in state.items()}
    assert_no_pii_in_mapping(sanitized_check)
    encoded = urlencode(state)
    return f"{base_prefix}/{modulo}/#s={encoded}"


def _build_deeplinks(
    payload: RaioXProdutorInput,
    base_prefix: str,
    *,
    perfil_funrural: PerfilFunrural,
    tipo_pessoa: TipoPessoaRural,
    possui_caf_ativo: bool,
    ano_referencia: AnoReferenciaFunrural,
    trilha: TrilhaRaioX,
    versao_parametros: str,
) -> dict[str, str]:
    m_val = str(payload.code_muni)
    a_val = _fmt_dec_ascii(payload.area_total_ha)
    r_val = _fmt_dec_ascii(quantize_brl(payload.receita_bruta_anual_brl))
    pr_val = _fmt_dec_ascii(payload.percentual_renda_agropecuaria_pct)
    yr_val = str(ano_referencia)

    terra_state: dict[str, str] = {
        "m": m_val,
        "a": a_val,
        "t": trilha,
        "v": versao_parametros,
    }
    funrural_state: dict[str, str] = {
        "pf": perfil_funrural,
        "r": r_val,
        "yr": yr_val,
        "t": trilha,
        "v": versao_parametros,
    }
    if payload.folha_salarial_anual_brl is not None:
        funrural_state["f"] = _fmt_dec_ascii(quantize_brl(payload.folha_salarial_anual_brl))

    reforma_state: dict[str, str] = {
        "tp": tipo_pessoa,
        "r": r_val,
        "t": trilha,
        "v": versao_parametros,
    }
    credito_state: dict[str, str] = {
        "m": m_val,
        "a": a_val,
        "r": r_val,
        "pr": pr_val,
        "cfv": "1" if possui_caf_ativo else "0",
        "crv": "1" if payload.possui_car_validado else "0",
        "t": trilha,
        "v": versao_parametros,
    }
    zarc_state: dict[str, str] = {
        "m": m_val,
        "t": trilha,
        "v": versao_parametros,
    }
    if payload.cultura_principal is not None:
        credito_state["c"] = payload.cultura_principal
        zarc_state["c"] = payload.cultura_principal
    if payload.solo is not None:
        zarc_state["s"] = payload.solo

    num_keys = frozenset({"m", "a", "r", "pr", "f", "yr"})
    return {
        "terra-itr": _build_module_deeplink(
            base_prefix, "terra-itr", terra_state, numeric_keys=num_keys
        ),
        "funrural": _build_module_deeplink(
            base_prefix, "funrural", funrural_state, numeric_keys=num_keys
        ),
        "reforma-rural": _build_module_deeplink(
            base_prefix, "reforma-rural", reforma_state, numeric_keys=num_keys
        ),
        "credito-safra": _build_module_deeplink(
            base_prefix, "credito-safra", credito_state, numeric_keys=num_keys
        ),
        "zarc": _build_module_deeplink(base_prefix, "zarc", zarc_state, numeric_keys=num_keys),
    }


def _to_terra_itr_resumo(result: TerraItrResult) -> TerraItrResumo:
    return TerraItrResumo(
        versao_parametros=result.versao_parametros,
        provisional=result.provisional,
        mf_ha=result.mf_ha,
        mf_source=result.mf_source,
        modulos_fiscais=result.modulos_fiscais,
        porte_fundiario=result.porte_fundiario,
        rl_percentual_obrigatorio=result.rl_percentual_obrigatorio,
        rl_area_obrigatoria_ha=result.rl_area_obrigatoria_ha,
        rl_art67_elegivel=result.rl_art67_elegivel,
        rl_marco_temporal_consolidacao=result.rl_marco_temporal_consolidacao,
        rl_deficit_ha=result.rl_deficit_ha,
        rl_excedente_ha=result.rl_excedente_ha,
        pequena_gleba_regiao=result.pequena_gleba_regiao,
        pequena_gleba_limite_ha=result.pequena_gleba_limite_ha,
        pequena_gleba_imune=result.pequena_gleba_imune,
        area_tributavel_ha=result.area_tributavel_ha,
        area_aproveitavel_ha=result.area_aproveitavel_ha,
        vtnt_brl=result.vtnt_brl,
        grau_utilizacao_pct=result.grau_utilizacao_pct,
        aliquota_itr_pct=result.aliquota_itr_pct,
        itr_bruto_brl=result.itr_bruto_brl,
        itr_devido_brl=result.itr_devido_brl,
        itr_minimo_aplicado=result.itr_minimo_aplicado,
        alertas=list(result.alertas),
        citacoes=list(result.citacoes),
        aviso_legal=result.aviso_legal,
    )


def _build_historico_offline(muni: MunicipioAgro) -> HistoricoClimaticoMunicipal:
    return HistoricoClimaticoMunicipal(
        s2id_seca_count=muni.s2id_seca_count,
        s2id_excesso_hidrico_count=muni.s2id_excesso_hidrico_count,
        s2id_seca_ultimo_ano=muni.s2id_seca_ultimo_ano,
        adapta_drought_present=muni.adapta_drought_present,
        adapta_drought_2030_pess=muni.adapta_drought_2030_pess,
        adapta_drought_2050_pess=muni.adapta_drought_2050_pess,
        adapta_drought_class=muni.adapta_drought_class,
        alerta_historico_seca=muni.s2id_seca_count > 0,
        alerta_historico_excesso_hidrico=muni.s2id_excesso_hidrico_count > 0,
        atlas_risco_url=gerar_deeplink_atlas_risco(muni.code_muni),
    )


def _selecionar_trilha(
    payload: RaioXProdutorInput,
    credito: CreditoSafraResult,
) -> tuple[TrilhaRaioX, str]:
    if payload.modo_visao != "auto":
        return (
            payload.modo_visao,
            f"Trilha '{payload.modo_visao}' selecionada explicitamente via modo_visao.",
        )
    if payload.perfil_produtor != "pj_rural" and (
        credito.enquadramento_plano_safra == "pronaf" or credito.atende_criterios_area_renda_pronaf
    ):
        return (
            "familiar",
            (
                "Perfil PF dentro dos critérios de área (módulos fiscais), receita bruta anual "
                "e origem agropecuária da agricultura familiar (PRONAF)."
            ),
        )
    return (
        "medio_empresarial",
        (
            "Imóvel, receita bruta anual ou natureza jurídica acima dos critérios "
            "de agricultura familiar."
        ),
    )


def _alert_sort_key(alerta: AlertaRaioX) -> tuple[int, int, date, str, str]:
    return (
        _SEVERIDADE_RANK[alerta.severidade],
        0 if alerta.data_limite is not None else 1,
        alerta.data_limite if alerta.data_limite is not None else date.max,
        alerta.modulo,
        alerta.titulo,
    )


def _build_alerts(
    payload: RaioXProdutorInput,
    muni: MunicipioAgro,
    params: StatutoryParams,
    terra: TerraItrResumo,
    funrural: FunruralResult,
    reforma: ReformaRuralResult,
    credito: CreditoSafraResult,
    zarc: ZarcResult | None,
    historico: HistoricoClimaticoMunicipal,
    culturas_disp: tuple[str, ...],
    deeplinks: dict[str, str],
) -> list[AlertaRaioX]:
    alertas: list[AlertaRaioX] = []

    # 1) Fallbacks da base municipal INCRA/IBGE (mf_source)
    if muni.mf_source in _FALLBACK_MF_SOURCES:
        sev: SeveridadeAlertaRaioX = (
            "critico" if muni.mf_source == _MF_SOURCE_AREA_OPERACIONAL else "alto"
        )
        matching_msg = next(
            (msg for msg in terra.alertas if muni.mf_source in msg),
            (
                f"Município '{muni.name}/{muni.uf}' (IBGE {muni.code_muni}) utiliza fallback "
                f"de módulo fiscal ({muni.mf_source}: {_fmt_pct_br(muni.mf_ha)} ha)."
            ),
        )
        alertas.append(
            AlertaRaioX(
                severidade=sev,
                modulo="terra-itr",
                titulo=f"Módulo fiscal de fallback ({muni.mf_source})",
                detalhe=matching_msg,
                deeplink=deeplinks["terra-itr"],
            )
        )

    # 2) FUNRURAL - prazo irretratável, alíquota provisória mar-dez/2027 e coerência cruzada
    if (
        payload.ano_referencia is not None
        and payload.ano_referencia != params.meta.effective_from.year
    ):
        alertas.append(
            AlertaRaioX(
                severidade="alto",
                modulo="raio-x",
                titulo=(
                    f"Combinação cruzada: ano_referencia={payload.ano_referencia} "
                    f"com parâmetros '{params.meta.version}'"
                ),
                detalhe=(
                    f"O ano de referência informado ({payload.ano_referencia}) diverge do ano da "
                    f"tabela normativa selecionada ('{params.meta.version}', vigente desde "
                    f"{params.meta.effective_from.strftime('%d/%m/%Y')}). Isso pode omitir ou "
                    "misturar projeções da LC nº 239/2026 e do adiamento STF da Reforma 2027."
                ),
                deeplink=deeplinks["funrural"],
            )
        )

    if funrural.prazo_opcao is not None:
        prazo_data = funrural.prazo_opcao.data_limite
        data_txt = prazo_data.strftime("%d/%m/%Y") if prazo_data is not None else "competência jan"
        economia_txt = (
            f" Opção mais econômica estimada: '{funrural.opcao_mais_economica}' "
            f"(economia de {format_brl(funrural.economia_anual_brl)}/ano)."
        )
        alertas.append(
            AlertaRaioX(
                severidade="critico" if prazo_data is not None else "alto",
                modulo="funrural",
                titulo=f"Prazo irretratável FUNRURAL ({data_txt})",
                detalhe=f"{funrural.prazo_opcao.descricao}{economia_txt}",
                data_limite=prazo_data,
                provisional=funrural.prazo_opcao.provisional,
                deeplink=deeplinks["funrural"],
            )
        )

    if funrural.aliquota_mar_dez_provisoria:
        vig_lc239 = params.funrural.data_vigencia_lc239
        alertas.append(
            AlertaRaioX(
                severidade="alto",
                modulo="funrural",
                titulo="FUNRURAL mar-dez/2027 provisório (LC nº 239/2026)",
                detalhe=(
                    f"Alíquota projetada de {_fmt_pct_br(funrural.aliquota_mar_dez_pct)}% "
                    f"(vigência prevista em {vig_lc239.strftime('%d/%m/%Y')}) aguarda ato "
                    "regulamentar da Receita Federal."
                ),
                data_limite=vig_lc239,
                provisional=True,
                deeplink=deeplinks["funrural"],
            )
        )

    if payload.perfil_produtor == "pf_familiar_caf":
        max_mf = params.plano_safra.pronaf_max_modulos_fiscais
        limite_area_mf_ha = max_mf * muni.mf_ha
        prazo_jan = params.funrural.prazo_opcao_janeiro_2027.strftime("%d/%m/%Y")
        if payload.area_total_ha > limite_area_mf_ha:
            alertas.append(
                AlertaRaioX(
                    severidade="alto",
                    modulo="funrural",
                    titulo="Revisar enquadramento de Segurado Especial (> limite MF)",
                    detalhe=(
                        f"A área informada ({_fmt_pct_br(payload.area_total_ha)} ha) excede o "
                        f"limite exato de {_fmt_pct_br(max_mf)} módulos fiscais "
                        f"({_fmt_pct_br(limite_area_mf_ha)} ha em {muni.name}/{muni.uf}, "
                        "Lei nº 11.326/2006 e Lei nº 8.212/1991, art. 12, VII). Confirme com "
                        "contador rural ou EMATER se é necessário migrar para 'pf_produtor' "
                        f"(prazo irretratável de opção FUNRURAL 2027: {prazo_jan})."
                    ),
                    deeplink=deeplinks["funrural"],
                )
            )
        rba_val = payload.receita_bruta_anual_brl
        limite_pronaf = params.plano_safra.pronaf_limite_renda_bruta_anual
        limite_reforma = params.reforma_rural.limite_nao_contribuinte_anual
        if rba_val > limite_pronaf or rba_val >= limite_reforma:
            alertas.append(
                AlertaRaioX(
                    severidade="alto",
                    modulo="funrural",
                    titulo="Revisar perfil pf_familiar_caf / CAF (RBA acima do limite PRONAF)",
                    detalhe=(
                        f"A RBA informada ({format_brl(rba_val)}) ultrapassa o teto do PRONAF "
                        f"({format_brl(limite_pronaf)}, Lei nº 11.326/2006 / MCR)"
                        + (
                            f" e atinge/excede o corte da Reforma ({format_brl(limite_reforma)})"
                            if rba_val >= limite_reforma
                            else ""
                        )
                        + ". Observação legal: esses tetos monetários regem CAF/PRONAF e IBS/CBS; "
                        "a Lei nº 8.212/1991, art. 12, VII, não fixa teto monetário idêntico "
                        "para Segurado Especial. Confirme com contador rural ou EMATER eventual "
                        f"migração para 'pf_produtor' (prazo FUNRURAL 2027: {prazo_jan})."
                    ),
                    deeplink=deeplinks["funrural"],
                )
            )
        min_pct_rural = params.plano_safra.pronaf_min_pct_renda_rural
        if payload.percentual_renda_agropecuaria_pct < min_pct_rural:
            alertas.append(
                AlertaRaioX(
                    severidade="alto",
                    modulo="funrural",
                    titulo="Revisar perfil pf_familiar_caf / CAF (renda rural < mínimo PRONAF)",
                    detalhe=(
                        "O percentual de renda agropecuária "
                        f"({_fmt_pct_br(payload.percentual_renda_agropecuaria_pct)}%) está abaixo "
                        f"do mínimo de {_fmt_pct_br(min_pct_rural)}% do PRONAF/CAF "
                        "(Lei nº 11.326/2006 / MCR). A Lei nº 8.212/1991, art. 12, VII, não "
                        "impõe percentual idêntico para Segurado Especial; confirme com contador "
                        f"rural ou EMATER se cabe migração para 'pf_produtor' "
                        f"(prazo FUNRURAL 2027: {prazo_jan})."
                    ),
                    deeplink=deeplinks["funrural"],
                )
            )
        if payload.folha_salarial_anual_brl is not None and payload.folha_salarial_anual_brl > ZERO:
            alertas.append(
                AlertaRaioX(
                    severidade="alto",
                    modulo="funrural",
                    titulo="Folha salarial informada para perfil Segurado Especial",
                    detalhe=(
                        "Empregados permanentes descaracterizam o Segurado Especial "
                        "(Lei nº 8.212/1991, art. 12, § 8º, III; tolerada apenas mão de obra "
                        "eventual até 120 pessoas-dia/ano)."
                    ),
                    deeplink=deeplinks["funrural"],
                )
            )

    if payload.folha_salarial_anual_brl is None and funrural.folha_elegivel_opcao:
        alertas.append(
            AlertaRaioX(
                severidade="info",
                modulo="funrural",
                titulo="Folha salarial não informada (simulação com R$ 0,00)",
                detalhe=(
                    "Informe folha_salarial_anual_brl para comparar comercialização vs. folha "
                    "e apurar eventual economia antes da opção irretratável."
                ),
                deeplink=deeplinks["funrural"],
            )
        )

    # 3) Reforma Tributária (LC 214/2025) - prazos diretamente de reforma.prazos
    for prazo in reforma.prazos:
        if prazo.data_limite == reforma.inicio_cobranca_efetiva:
            if reforma.exige_cnpj_tecnico or reforma.enquadramento == "contribuinte_obrigatorio":
                sev_ref: SeveridadeAlertaRaioX = "critico"
                titulo_ref = (
                    "Início provisório CBS/IBS e CNPJ técnico (Reforma 2027)"
                    if prazo.provisional
                    else "Início efetivo CBS/IBS e CNPJ técnico (LC nº 214/2025)"
                )
            elif not reforma.exige_cnpj_tecnico and reforma.enquadramento == "nao_contribuinte":
                sev_ref = "info"
                titulo_ref = (
                    "Cronograma provisório CBS/IBS (Reforma 2027)"
                    if prazo.provisional
                    else "Início efetivo CBS/IBS (LC nº 214/2025)"
                )
            else:
                sev_ref = "alto" if prazo.provisional else "medio"
                titulo_ref = (
                    "Início provisório CBS/IBS (Reforma 2027)"
                    if prazo.provisional
                    else "Início efetivo CBS/IBS (LC nº 214/2025)"
                )
            alertas.append(
                AlertaRaioX(
                    severidade=sev_ref,
                    modulo="reforma-rural",
                    titulo=titulo_ref,
                    detalhe=prazo.descricao,
                    data_limite=prazo.data_limite,
                    provisional=prazo.provisional,
                    deeplink=deeplinks["reforma-rural"],
                )
            )
        elif reforma.dispensa_cnpj_aplicavel and prazo.data_limite == reforma.dispensa_cnpj_ate:
            alertas.append(
                AlertaRaioX(
                    severidade="info",
                    modulo="reforma-rural",
                    titulo="Dispensa de CNPJ técnico para PF não contribuinte",
                    detalhe=prazo.descricao,
                    data_limite=prazo.data_limite,
                    provisional=prazo.provisional,
                    deeplink=deeplinks["reforma-rural"],
                )
            )

    if reforma.enquadramento == "contribuinte_obrigatorio":
        alertas.append(
            AlertaRaioX(
                severidade="alto",
                modulo="reforma-rural",
                titulo="Contribuinte obrigatório do IBS/CBS",
                detalhe=(
                    f"Receita anual ({format_brl(reforma.receita_bruta_anual_brl)}) atingiu ou "
                    f"excedeu o limite de {format_brl(reforma.limite_nao_contribuinte_brl)} "
                    "(LC nº 214/2025, art. 164)."
                ),
                data_limite=reforma.inicio_cobranca_efetiva,
                provisional=reforma.provisional,
                deeplink=deeplinks["reforma-rural"],
            )
        )
    elif (reforma.receita_bruta_anual_brl * CEM) >= (
        reforma.limite_nao_contribuinte_brl * _REFORMA_PROXIMIDADE_PCT
    ):
        alertas.append(
            AlertaRaioX(
                severidade="medio",
                modulo="reforma-rural",
                titulo="Receita próxima ao corte de contribuinte IBS/CBS",
                detalhe=(
                    f"Utilizou {_fmt_pct_br(reforma.percentual_limite_utilizado_pct)}% do limite "
                    f"de {format_brl(reforma.limite_nao_contribuinte_brl)} "
                    f"(margem de {format_brl(reforma.margem_ate_limite_brl)})."
                ),
                deeplink=deeplinks["reforma-rural"],
            )
        )

    # 4) Crédito Safra / PRONAF / PRONAMP / Garantia-Safra
    if credito.atende_criterios_area_renda_pronaf and not credito.possui_caf_ativo:
        alertas.append(
            AlertaRaioX(
                severidade="alto",
                modulo="credito-safra",
                titulo="CAF/DAP pendente para acessar PRONAF",
                detalhe=(
                    "Área, renda e origem agropecuária atendem ao PRONAF, mas a contratação "
                    "exige CAF/DAP ativo junto à EMATER/ATER ou sindicato rural."
                ),
                deeplink=deeplinks["credito-safra"],
            )
        )
    else:
        linha_sim = credito.simulacao
        enq_label = credito.enquadramento_plano_safra.upper()
        grupo_b = " (elegível ao Grupo B)" if credito.elegivel_pronaf_grupo_b else ""
        alertas.append(
            AlertaRaioX(
                severidade="info",
                modulo="credito-safra",
                titulo=f"Enquadramento Plano Safra {credito.safra}: {enq_label}",
                detalhe=(
                    f"Linha de referência '{linha_sim.linha_nome}'{grupo_b} com taxa nominal "
                    f"de {_fmt_pct_br(linha_sim.taxa_nominal_anual_pct)}% a.a."
                ),
                deeplink=deeplinks["credito-safra"],
            )
        )

    gs = credito.garantia_safra
    if gs.municipio_elegivel:
        sev_gs: SeveridadeAlertaRaioX = (
            "medio" if gs.status_elegibilidade == "pendente_confirmacao" else "info"
        )
        partes_gs: list[str] = []
        if gs.motivos_inelegibilidade:
            mot = "; ".join(item.rstrip(".") for item in gs.motivos_inelegibilidade)
            partes_gs.append(f"Restrições: {mot}.")
        if gs.criterios_pendentes:
            pend = "; ".join(item.rstrip(".") for item in gs.criterios_pendentes)
            partes_gs.append(f"Pendências: {pend}.")
        complemento = f" {' '.join(partes_gs)}" if partes_gs else ""
        alertas.append(
            AlertaRaioX(
                severidade=sev_gs,
                modulo="credito-safra",
                titulo=f"Garantia-Safra {gs.safra} ({gs.status_elegibilidade})",
                detalhe=(
                    f"Município habilitado (gatilho de perda de "
                    f"{_fmt_pct_br(gs.gatilho_perda_pct)}%, cota "
                    f"{format_brl(gs.contribuicao_agricultor_brl)} → benefício "
                    f"{format_brl(gs.beneficio_valor_brl)}).{complemento}"
                ),
                provisional=gs.provisional,
                deeplink=deeplinks["credito-safra"],
            )
        )

    # 5) Terra / Reserva Legal / Pequena Gleba
    if terra.rl_art67_elegivel:
        marco_str = terra.rl_marco_temporal_consolidacao.strftime("%d/%m/%Y")
        alertas.append(
            AlertaRaioX(
                severidade="info",
                modulo="terra-itr",
                titulo="Elegível à consolidação de Reserva Legal (art. 67)",
                detalhe=(
                    f"Imóvel com {_fmt_pct_br(terra.modulos_fiscais)} MF: regra geral de "
                    f"{_fmt_pct_br(terra.rl_percentual_obrigatorio)}% "
                    f"({_fmt_pct_br(terra.rl_area_obrigatoria_ha)} ha), com possível "
                    f"consolidação até o marco de {marco_str} (confirme no CAR/PRA)."
                ),
                deeplink=deeplinks["terra-itr"],
            )
        )
    else:
        alertas.append(
            AlertaRaioX(
                severidade="medio",
                modulo="terra-itr",
                titulo=(
                    f"Reserva Legal obrigatória estimada em "
                    f"{_fmt_pct_br(terra.rl_percentual_obrigatorio)}%"
                ),
                detalhe=(
                    f"Área estimada de {_fmt_pct_br(terra.rl_area_obrigatoria_ha)} ha "
                    f"(imóvel com {_fmt_pct_br(terra.modulos_fiscais)} MF, porte "
                    f"'{terra.porte_fundiario}'). Confirme a fitofisionomia no CAR/ZEE."
                ),
                deeplink=deeplinks["terra-itr"],
            )
        )

    if terra.pequena_gleba_imune:
        alertas.append(
            AlertaRaioX(
                severidade="info",
                modulo="terra-itr",
                titulo="Imunidade de Pequena Gleba Rural (ITR)",
                detalhe=(
                    f"Área dentro do limite regional de "
                    f"{_fmt_pct_br(terra.pequena_gleba_limite_ha)} ha "
                    "(art. 153, § 4º, II, CF e art. 2º da Lei nº 9.393/1996, "
                    "condicionada a imóvel único explorado pelo proprietário ou família)."
                ),
                deeplink=deeplinks["terra-itr"],
            )
        )

    # 6) ZARC & Risco Climático Municipal
    if zarc is not None:
        if zarc.atlas_live.status == "ok" and zarc.atlas_live.alertas:
            alertas.append(
                AlertaRaioX(
                    severidade="critico",
                    modulo="zarc",
                    titulo=f"{len(zarc.atlas_live.alertas)} alerta(s) meteorológico(s) ao vivo",
                    detalhe=zarc.atlas_live.mensagem,
                    deeplink=deeplinks["zarc"],
                )
            )
        if zarc.contem_safra_fallback:
            safras_str = ", ".join(zarc.safras_encontradas)
            alertas.append(
                AlertaRaioX(
                    severidade="alto",
                    modulo="zarc",
                    titulo="ZARC utilizando fallback de safra anterior",
                    detalhe=(
                        f"Janelas retornadas incluem safra anterior ({safras_str}) por ausência "
                        "de portaria atualizada para o par município/cultura. Confirme no MAPA "
                        "antes do plantio para preservar cobertura PROAGRO/PSR."
                    ),
                    deeplink=deeplinks["zarc"],
                )
            )
        elif zarc.status == "sem_registros":
            alertas.append(
                AlertaRaioX(
                    severidade="alto",
                    modulo="zarc",
                    titulo="Sem janela ZARC para a cultura/filtros informados",
                    detalhe=(
                        f"Nenhum registro ZARC encontrado para '{payload.cultura_principal}' em "
                        f"{muni.name}/{muni.uf}. Sem janela válida (quando exigida), o plantio "
                        "pode perder cobertura do PROAGRO/PSR."
                    ),
                    deeplink=deeplinks["zarc"],
                )
            )
        elif zarc.status == "shard_indisponivel":
            alertas.append(
                AlertaRaioX(
                    severidade="medio",
                    modulo="zarc",
                    titulo=f"Shard ZARC {muni.uf} indisponível offline",
                    detalhe=(
                        f"O arquivo local zarc-{muni.uf}.json.gz não está em cache; apenas o "
                        "histórico climático S2iD/DOU e projeções AdaptaBrasil foram exibidos."
                    ),
                    deeplink=deeplinks["zarc"],
                )
            )
    elif not culturas_disp:
        alertas.append(
            AlertaRaioX(
                severidade="info",
                modulo="zarc",
                titulo="Consulta ZARC resumida (cultura não informada / shard ausente)",
                detalhe=(
                    "Informe cultura_principal com o shard estadual disponível localmente para "
                    "consultar os 36 decêndios de plantio e o guia AD1-AD6."
                ),
                deeplink=deeplinks["zarc"],
            )
        )
    else:
        alertas.append(
            AlertaRaioX(
                severidade="info",
                modulo="zarc",
                titulo=f"{len(culturas_disp)} cultura(s) ZARC disponíveis em {muni.name}/{muni.uf}",
                detalhe=(
                    "Informe cultura_principal (e opcionalmente solo AD1-AD6) para consultar "
                    "as janelas decendiais de plantio e risco climático."
                ),
                deeplink=deeplinks["zarc"],
            )
        )

    if zarc is None and (payload.incluir_clima_online or payload.incluir_atlas_live):
        flags_omitidas = []
        if payload.incluir_clima_online:
            flags_omitidas.append("incluir_clima_online=True")
        if payload.incluir_atlas_live:
            flags_omitidas.append("incluir_atlas_live=True")
        alertas.append(
            AlertaRaioX(
                severidade="medio",
                modulo="zarc",
                titulo="Enriquecimento climático/Atlas ao vivo ignorado (cultura não informada)",
                detalhe=(
                    f"As flags {', '.join(flags_omitidas)} não foram executadas porque "
                    "cultura_principal não foi informada. Informe cultura_principal para "
                    "acionar a consulta ZARC com enriquecimento opcional."
                ),
                deeplink=deeplinks["zarc"],
            )
        )

    if historico.alerta_historico_seca:
        ultimo_txt = (
            f" (último registro em {historico.s2id_seca_ultimo_ano})"
            if historico.s2id_seca_ultimo_ano is not None
            else ""
        )
        sev_seca: SeveridadeAlertaRaioX = (
            "alto" if historico.s2id_seca_count >= _S2ID_SECA_ALTO_MIN else "medio"
        )
        alertas.append(
            AlertaRaioX(
                severidade=sev_seca,
                modulo="zarc",
                titulo=f"Histórico S2iD/DOU: {historico.s2id_seca_count} decreto(s) de seca",
                detalhe=(
                    f"{muni.name}/{muni.uf} registra {historico.s2id_seca_count} decreto(s) de "
                    f"estiagem/seca{ultimo_txt}. Priorize janelas de menor risco e seguro rural."
                ),
                deeplink=deeplinks["zarc"],
            )
        )

    if historico.alerta_historico_excesso_hidrico:
        alertas.append(
            AlertaRaioX(
                severidade="medio",
                modulo="zarc",
                titulo=(
                    f"Histórico S2iD/DOU: {historico.s2id_excesso_hidrico_count} "
                    "decreto(s) de excesso hídrico"
                ),
                detalhe=(
                    f"{muni.name}/{muni.uf} registra {historico.s2id_excesso_hidrico_count} "
                    "decreto(s) de excesso hídrico ou inundação."
                ),
                deeplink=deeplinks["zarc"],
            )
        )

    alertas.sort(key=_alert_sort_key)
    return alertas


def _consolidate_deadlines(
    funrural: FunruralResult,
    reforma: ReformaRuralResult,
) -> list[StatutoryDeadline]:
    raw: list[StatutoryDeadline] = []
    if funrural.prazo_opcao is not None:
        raw.append(funrural.prazo_opcao)
    raw.extend(reforma.prazos)

    dedup: dict[tuple[date | None, str, str], StatutoryDeadline] = {}
    for item in raw:
        key = (item.data_limite, item.base_legal, item.descricao)
        if key not in dedup:
            dedup[key] = item

    prazos = list(dedup.values())
    prazos.sort(
        key=lambda d: (
            0 if d.data_limite is not None else 1,
            d.data_limite if d.data_limite is not None else date.max,
            d.descricao,
        )
    )
    return prazos


def _consolidate_citations(
    terra: TerraItrResumo,
    funrural: FunruralResult,
    reforma: ReformaRuralResult,
    credito: CreditoSafraResult,
    zarc: ZarcResult | None,
) -> list[LegalCitation]:
    seen: set[tuple[str, str, str | None, bool]] = set()
    output: list[LegalCitation] = []
    sources: list[LegalCitation] = [
        *terra.citacoes,
        *funrural.citacoes,
        *reforma.citacoes,
        *credito.citacoes,
    ]
    if zarc is not None:
        sources.extend(zarc.citacoes)
    for cit in sources:
        key = (cit.norma, cit.dispositivo, cit.url_oficial, cit.provisional)
        if key not in seen:
            seen.add(key)
            output.append(cit)
    return output


def calcular_raio_x(
    payload: RaioXProdutorInput,
    *,
    params: StatutoryParams | None = None,
    version_or_date: str | date | None = None,
    base_url: str = "",
    zarc_cache_dir: Path | None = None,
    zarc_local_dir: Path | None = None,
    zarc_fetcher: Callable[[str], bytes] | None = None,
    atlas_live_path: Path | None = None,
    http_opener: HttpOpener | None = None,
) -> RaioXResult:
    """Executa o diagnóstico unificado Raio-X orquestrando os 5 motores de domínio.

    100% determinístico, offline-first por padrão e livre de ``float`` em todo o
    resultado retornado. O parâmetro ``offline=True`` passado ao ``consultar_zarc``
    restringe apenas downloads de shards ZARC (não bloqueia chamadas explícitas de
    ``incluir_clima_online=True``, salvo quando ``CAMPO_BR_OFFLINE=1``).
    """
    resolved_params = _resolve_params(payload, params, version_or_date)
    base_prefix = _normalize_base_url(base_url)
    muni = get_municipio(payload.code_muni)

    perfil_funrural = _PERFIL_FUNRURAL_MAP[payload.perfil_produtor]
    tipo_pessoa = _TIPO_PESSOA_MAP[payload.perfil_produtor]
    possui_caf_ativo = payload.perfil_produtor == "pf_familiar_caf"
    folha_efetiva = (
        ZERO if payload.folha_salarial_anual_brl is None else payload.folha_salarial_anual_brl
    )

    # 1) Terra, ITR, MF & Código Florestal
    terra_raw = calcular_terra_itr(
        TerraItrInput(
            code_muni=payload.code_muni,
            area_total_ha=payload.area_total_ha,
            exploracao_proprietario_ou_familia=(payload.perfil_produtor != "pj_rural"),
        ),
        params=resolved_params,
    )
    terra_resumo = _to_terra_itr_resumo(terra_raw)

    # 2) FUNRURAL (comercialização vs. folha)
    funrural_res = calcular_funrural(
        FunruralInput(
            perfil=perfil_funrural,
            receita_bruta_anual_brl=payload.receita_bruta_anual_brl,
            folha_salarial_anual_brl=folha_efetiva,
            ano_referencia=payload.ano_referencia,
        ),
        params=resolved_params,
    )

    # 3) Reforma Tributária 2027 (LC 214/2025)
    reforma_res = calcular_reforma_rural(
        ReformaRuralInput(
            tipo_pessoa=tipo_pessoa,
            receita_bruta_anual_brl=payload.receita_bruta_anual_brl,
        ),
        params=resolved_params,
    )

    # 4) Crédito Rural, Plano Safra, PROAGRO & Garantia-Safra
    credito_res = calcular_credito_safra(
        CreditoSafraInput(
            code_muni=payload.code_muni,
            area_total_ha=payload.area_total_ha,
            renda_bruta_anual_brl=payload.receita_bruta_anual_brl,
            pct_renda_agropecuaria=payload.percentual_renda_agropecuaria_pct,
            possui_caf_ativo=possui_caf_ativo,
            possui_car_validado=payload.possui_car_validado,
            cultura_garantia_safra=payload.cultura_principal,
        ),
        params=resolved_params,
    )

    # 5) ZARC & Risco Climático Municipal (offline=True restringe download de shards ZARC)
    # Nota: consultar_zarc não aceita params= diretamente; propaga-se effective_from.
    zarc_res: ZarcResult | None
    culturas_disp: tuple[str, ...]
    historico: HistoricoClimaticoMunicipal
    if payload.cultura_principal is not None:
        zarc_res = consultar_zarc(
            ZarcInput(
                code_muni=payload.code_muni,
                cultura=payload.cultura_principal,
                solo=payload.solo,
                incluir_clima_online=payload.incluir_clima_online,
                incluir_atlas_live=payload.incluir_atlas_live,
                data_referencia=resolved_params.meta.effective_from,
            ),
            cache_dir=zarc_cache_dir,
            local_dir=zarc_local_dir,
            offline=True,
            fetcher=zarc_fetcher,
            atlas_live_path=atlas_live_path,
            http_opener=http_opener,
        )
        culturas_disp = zarc_res.culturas_disponiveis_municipio
        historico = zarc_res.historico_climatico
    else:
        zarc_res = None
        try:
            culturas_disp = tuple(
                listar_culturas_municipio(
                    muni.code_muni,
                    cache_dir=zarc_cache_dir,
                    local_dir=zarc_local_dir,
                    offline=True,
                    fetcher=zarc_fetcher,
                )
            )
        except FileNotFoundError:
            culturas_disp = ()
        historico = _build_historico_offline(muni)

    trilha, justificativa_trilha = _selecionar_trilha(payload, credito_res)
    deeplinks = _build_deeplinks(
        payload,
        base_prefix,
        perfil_funrural=perfil_funrural,
        tipo_pessoa=tipo_pessoa,
        possui_caf_ativo=possui_caf_ativo,
        ano_referencia=funrural_res.ano_referencia,
        trilha=trilha,
        versao_parametros=resolved_params.meta.version,
    )
    atlas_risco_deeplink = gerar_deeplink_atlas_risco(muni.code_muni)

    alertas_priorizados = _build_alerts(
        payload=payload,
        muni=muni,
        params=resolved_params,
        terra=terra_resumo,
        funrural=funrural_res,
        reforma=reforma_res,
        credito=credito_res,
        zarc=zarc_res,
        historico=historico,
        culturas_disp=culturas_disp,
        deeplinks=deeplinks,
    )
    prazos_consolidados = _consolidate_deadlines(funrural_res, reforma_res)
    citacoes = _consolidate_citations(
        terra_resumo, funrural_res, reforma_res, credito_res, zarc_res
    )

    overall_provisional = (
        terra_resumo.provisional
        or funrural_res.provisional
        or reforma_res.provisional
        or credito_res.provisional
        or any(alerta.provisional for alerta in alertas_priorizados)
    )

    return RaioXResult(
        versao_parametros=resolved_params.meta.version,
        provisional=overall_provisional,
        ano_referencia=funrural_res.ano_referencia,
        perfil_produtor=payload.perfil_produtor,
        modo_visao_solicitado=payload.modo_visao,
        trilha_recomendada=trilha,
        justificativa_trilha=justificativa_trilha,
        code_muni=muni.code_muni,
        municipio_nome=muni.name,
        municipio_uf=muni.uf,
        bioma=muni.bioma,
        mf_ha=muni.mf_ha,
        mf_source=muni.mf_source,
        amazonia_legal=muni.amazonia_legal,
        sudene=muni.sudene,
        semiarido=muni.semiarido,
        centroide_ibge_lat=Decimal(str(muni.centroid_lat)),
        centroide_ibge_lon=Decimal(str(muni.centroid_lon)),
        terra_itr=terra_resumo,
        funrural=funrural_res,
        reforma_rural=reforma_res,
        credito_safra=credito_res,
        zarc=zarc_res,
        culturas_disponiveis_municipio=culturas_disp,
        historico_climatico=historico,
        alertas_priorizados=alertas_priorizados,
        prazos_consolidados=prazos_consolidados,
        deeplinks=deeplinks,
        atlas_risco_deeplink=atlas_risco_deeplink,
        citacoes=citacoes,
        aviso_legal=AVISO_LEGAL_CAMPO,
    )


__all__ = [
    "SAFE_DEEPLINK_KEYS",
    "calcular_raio_x",
]
