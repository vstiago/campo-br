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

import unicodedata
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from campo_br.catalog.municipios import MunicipioAgro, get_municipio
from campo_br.catalog.sisser import SisserResumoCultura, get_sisser_municipio
from campo_br.core.citations import AVISO_LEGAL_CAMPO, LegalCitation, StatutoryDeadline
from campo_br.core.money import CEM, ZERO, format_brl, quantize_brl
from campo_br.core.zero_pii import assert_no_pii_in_mapping
from campo_br.models.contratos_agrarios import ContratoAgrarioInput
from campo_br.models.credito_safra import CreditoSafraInput, CreditoSafraResult
from campo_br.models.energia_irrigacao import EnergiaIrrigacaoInput, RegiaoTarifariaEnergia
from campo_br.models.funrural import (
    AnoReferenciaFunrural,
    FunruralInput,
    FunruralResult,
    PerfilFunrural,
)
from campo_br.models.pecuaria import PecuariaInput
from campo_br.models.pf_vs_pj_rural import PfVsPjRuralInput
from campo_br.models.pgpm_pgpaf import PgpmPgpafInput
from campo_br.models.raio_x import (
    AlertaRaioX,
    ModuloRaioX,
    OportunidadeV2RaioX,
    PerfilProdutorRaioX,
    RaioXProdutorInput,
    RaioXResult,
    SeveridadeAlertaRaioX,
    TerraItrResumo,
    TrilhaRaioX,
)
from campo_br.models.reforma_rural import ReformaRuralInput, ReformaRuralResult, TipoPessoaRural
from campo_br.models.renegociacao_credito import RenegociacaoCreditoInput
from campo_br.models.terra_itr import TerraItrInput, TerraItrResult
from campo_br.models.zarc import HistoricoClimaticoMunicipal, ZarcInput, ZarcResult
from campo_br.params import StatutoryParams, load_params, load_pgpm_pgpaf_params
from campo_br.rules.contratos_agrarios import analisar_contrato_agrario
from campo_br.rules.credito_safra import calcular_credito_safra, select_proagro_resumo
from campo_br.rules.energia_irrigacao import calcular_energia_irrigacao
from campo_br.rules.funrural import calcular_funrural
from campo_br.rules.pecuaria import calcular_pecuaria
from campo_br.rules.pf_vs_pj_rural import comparar_pf_vs_pj_rural
from campo_br.rules.pgpm_pgpaf import simular_pgpm_pgpaf
from campo_br.rules.reforma_rural import calcular_reforma_rural
from campo_br.rules.renegociacao_credito import avaliar_renegociacao_credito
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
_PF_VS_PJ_ALERTA_MIN_RBA_BRL = Decimal("1000000.00")

_UFS_NORTE_CO_MG: frozenset[str] = frozenset(
    {"AC", "AP", "AM", "PA", "RO", "RR", "TO", "DF", "GO", "MT", "MS", "MG"}
)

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
    sisser_resumos: tuple[SisserResumoCultura, ...] = (),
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

    sicor_ref = credito.referencia_sicor
    if sicor_ref is not None:
        partes_sicor: list[str] = []
        taxa_s = sicor_ref.taxa_praticada
        if taxa_s is not None and taxa_s.p50_pct is not None:
            diff_txt = ""
            if credito.diferenca_p50_vs_teto_pp is not None:
                sinal = "+" if credito.diferenca_p50_vs_teto_pp > ZERO else ""
                diff_txt = (
                    f" ({sinal}{_fmt_pct_br(credito.diferenca_p50_vs_teto_pp)} p.p. vs. teto)"
                )
            partes_sicor.append(
                f"Taxa P50 {_fmt_pct_br(taxa_s.p50_pct)}% a.a. ({taxa_s.n_operacoes} ops){diff_txt}"
            )
        if sicor_ref.instituicoes_ativas:
            escopo = "município" if sicor_ref.nivel_geografico_ifs == "municipio" else muni.uf
            top_if_txt = ", ".join(
                f"{inst.nome} ({_fmt_pct_br(inst.participacao_ops_pct)}%)"
                for inst in sicor_ref.instituicoes_ativas[:3]
            )
            partes_sicor.append(f"IFs ativas ({escopo}): {top_if_txt}")
        p0 = select_proagro_resumo(
            sicor_ref.proagro_resumo,
            enquadramento=credito.enquadramento_plano_safra,
            cultura=payload.cultura_principal,
        )
        if p0 is not None:
            sin_adic = p0.sinistralidade_sobre_adicional_pct
            sin_p = (
                f", sinistralidade s/ adicional {_fmt_pct_br(sin_adic)}%"
                if sin_adic is not None
                else ""
            )
            sin_cust = p0.taxa_sinistro_custeio_pct
            cust_p = (
                f", taxa de sinistro s/ custeio {_fmt_pct_br(sin_cust)}%"
                if sin_cust is not None
                else ""
            )
            partes_sicor.append(
                f"PROAGRO {p0.cultura}/{p0.modalidade}: {p0.n_operacoes} ops{sin_p}{cust_p}"
            )
        if partes_sicor:
            alertas.append(
                AlertaRaioX(
                    severidade="info",
                    modulo="credito-safra",
                    titulo=f"SICOR {sicor_ref.safra_credito}: crédito e risco ({muni.uf})",
                    detalhe=". ".join(partes_sicor) + ".",
                    deeplink=deeplinks["credito-safra"],
                )
            )

    if sisser_resumos and payload.cultura_principal is not None:
        s0 = max(sisser_resumos, key=lambda item: item.apolices_count)
        partes_s: list[str] = [f"{s0.apolices_count} apólices ({s0.cultura})"]
        if s0.premio_medio_ha_brl is not None:
            partes_s.append(f"prêmio médio {format_brl(s0.premio_medio_ha_brl)}/ha")
        if s0.subvencao_media_pct is not None:
            partes_s.append(f"subvenção média {_fmt_pct_br(s0.subvencao_media_pct)}%")
        if s0.sinistralidade_pct is not None:
            partes_s.append(f"sinistralidade {_fmt_pct_br(s0.sinistralidade_pct)}%")
        alertas.append(
            AlertaRaioX(
                severidade="info",
                modulo="credito-safra",
                titulo=f"SISSER/PSR: seguro rural empírico ({s0.cultura})",
                detalhe=f"Histórico municipal em {muni.name}/{muni.uf}: {', '.join(partes_s)}.",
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


def _normalize_ascii(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(stripped.lower().strip().split())


def _resolve_regiao_tarifaria(muni: MunicipioAgro) -> RegiaoTarifariaEnergia:
    if muni.sudene or muni.semiarido:
        return "nordeste_mg_poligono"
    if muni.uf in _UFS_NORTE_CO_MG:
        return "norte_centro_oeste_mg_demais"
    return "demais_regioes"


def _find_pgpaf_product_for_uf(cultura: str, uf: str) -> str | None:
    target = _normalize_ascii(cultura)
    if not target:
        return None
    catalog = load_pgpm_pgpaf_params()
    uf_entries = [e for e in catalog.pgpaf if e.uf == uf]
    # 1. Casamento exato (evita confundir 'feijao' com 'feijao caupi')
    for entry in uf_entries:
        if _normalize_ascii(entry.produto) == target:
            return entry.produto
    # 2. Casamento por nome começando com o termo (ex.: 'cafe' -> 'CAFE ARABICA')
    candidates = [
        entry
        for entry in uf_entries
        if _normalize_ascii(entry.produto).startswith(target)
        and _normalize_ascii(entry.produto) != "cesta de produtos"
        and not (target == "feijao" and "caupi" in _normalize_ascii(entry.produto))
    ]
    if candidates:
        return max(candidates, key=lambda item: item.bonus_pct).produto
    return None


def _build_v2_opportunities(
    *,
    payload: RaioXProdutorInput,
    muni: MunicipioAgro,
    params: StatutoryParams,
    credito: CreditoSafraResult,
    historico: HistoricoClimaticoMunicipal,
    possui_caf_ativo: bool,
    base_prefix: str,
    aneel_local_dir: Path | None = None,
) -> tuple[list[OportunidadeV2RaioX], list[AlertaRaioX], dict[str, str]]:
    oportunidades: list[OportunidadeV2RaioX] = []
    alertas_v2: list[AlertaRaioX] = []
    links_v2: dict[str, str] = {}

    ver_normativa = params.meta.version
    ver_literal = ver_normativa if ver_normativa in ("2026-12", "2027-01") else "2027-01"

    def _add(
        *,
        modulo: ModuloRaioX,
        severidade: SeveridadeAlertaRaioX,
        titulo: str,
        resumo: str,
        economia_estimada_brl: Decimal | None = None,
        regime_sugerido: str | None = None,
        data_limite: date | None = None,
        provisional: bool = False,
    ) -> None:
        link = f"{base_prefix}/{modulo}/"
        links_v2[modulo] = link
        oportunidades.append(
            OportunidadeV2RaioX(
                modulo=modulo,
                severidade=severidade,
                titulo=titulo,
                resumo=resumo,
                economia_estimada_brl=economia_estimada_brl,
                regime_sugerido=regime_sugerido,
                data_limite=data_limite,
                provisional=provisional,
                deeplink=link,
            )
        )
        alertas_v2.append(
            AlertaRaioX(
                severidade=severidade,
                modulo=modulo,
                titulo=titulo,
                detalhe=resumo,
                data_limite=data_limite,
                provisional=provisional,
                deeplink=link,
            )
        )

    # 1) Contratos Agrários (opcional)
    if payload.tem_contrato_parceria or payload.cota_parte_parceria_pct is not None:
        cota_pct = (
            payload.cota_parte_parceria_pct
            if payload.cota_parte_parceria_pct is not None
            else Decimal("20.00")
        )
        inicio = (
            payload.data_inicio_contrato
            if payload.data_inicio_contrato is not None
            else params.meta.effective_from
        )
        contrato_res = analisar_contrato_agrario(
            ContratoAgrarioInput(
                tipo_contrato="parceria",
                modalidade_parceria=payload.modalidade_parceria,
                cota_parte_pct=cota_pct,
                data_inicio=inicio,
                receita_anual_brl=payload.receita_bruta_anual_brl,
                versao_normativa=ver_literal,  # type: ignore[arg-type]
            ),
            params=params,
        )
        teto = contrato_res.teto_parceria
        risco = contrato_res.risco_falsa_parceria
        if teto.excede_teto:
            sev_c: SeveridadeAlertaRaioX = "alto"
            tit_c = "Contrato de parceria: cota-parte acima do teto legal"
        elif risco.nivel_risco == "alto":
            sev_c = "alto"
            tit_c = "Contrato de parceria: risco alto de falsa parceria"
        elif risco.nivel_risco == "medio":
            sev_c = "medio"
            tit_c = "Contrato de parceria: atenção a risco de falsa parceria"
        else:
            sev_c = "info"
            tit_c = "Contrato de parceria dentro do teto legal"
        resumo_c = (
            f"Cota-parte pactuada de {_fmt_pct_br(teto.cota_informada_pct)}% frente ao teto de "
            f"{_fmt_pct_br(teto.teto_legal_pct)}% ({teto.alinea_legal}). "
            f"Risco de falsa parceria: {risco.nivel_risco}. "
            f"Prazo mínimo legal: {contrato_res.prazo.prazo_minimo_anos} anos."
        )
        _add(
            modulo="contratos-agrarios",
            severidade=sev_c,
            titulo=tit_c,
            resumo=resumo_c,
            provisional=contrato_res.provisional,
        )

    # 2) PF vs. PJ Rural 2027 (opcional completo ou alerta educativo >= R$ 1M)
    if payload.incluir_pf_vs_pj or payload.despesas_dedutiveis_anual_brl is not None:
        desp = (
            payload.despesas_dedutiveis_anual_brl
            if payload.despesas_dedutiveis_anual_brl is not None
            else ZERO
        )
        folha = (
            payload.folha_salarial_anual_brl
            if payload.folha_salarial_anual_brl is not None
            else ZERO
        )
        pf_pj_res = comparar_pf_vs_pj_rural(
            PfVsPjRuralInput(
                receita_bruta_anual_brl=payload.receita_bruta_anual_brl,
                despesas_dedutiveis_anual_brl=desp,
                folha_salarial_anual_brl=folha,
                versao_normativa=ver_literal,  # type: ignore[arg-type]
            ),
            params=params,
        )
        melhor = pf_pj_res.regime_mais_economico
        econ = pf_pj_res.economia_vs_segundo_brl
        if melhor != "pf" and econ > ZERO:
            sev_pj: SeveridadeAlertaRaioX = "medio"
            tit_pj = "Comparativo PF vs. PJ Rural: avaliar regime tributário"
        else:
            sev_pj = "info"
            tit_pj = "Comparativo PF vs. PJ Rural: PF segue mais econômico"
        resumo_pj = (
            f"Menor carga tributária estimada: '{melhor}' "
            f"(diferença de {format_brl(econ)}/ano frente ao 2º colocado; "
            "não inclui custos contábeis/societários). "
            "Confirme com contador rural."
        )
        _add(
            modulo="pf-vs-pj-rural",
            severidade=sev_pj,
            titulo=tit_pj,
            resumo=resumo_pj,
            economia_estimada_brl=econ,
            regime_sugerido=melhor,
            provisional=pf_pj_res.provisional,
        )
    elif payload.receita_bruta_anual_brl >= _PF_VS_PJ_ALERTA_MIN_RBA_BRL:
        _add(
            modulo="pf-vs-pj-rural",
            severidade="info",
            titulo="Avaliar comparativo PF vs. PJ Rural 2027",
            resumo=(
                f"RBA estimada de {format_brl(payload.receita_bruta_anual_brl)} justifica "
                "comparar PF Rural vs. PJ (Lucro Presumido e Real) considerando a transição "
                "CBS/IBS, LC nº 224/2025 e Lei nº 15.270/2025. Informe despesas dedutíveis "
                "ou acesse o módulo PF vs. PJ Rural."
            ),
            provisional=bool(params.reforma_rural.provisional or params.pj_rural.provisional),
        )

    # 3) Renegociação MCR 2-6-4 / S2iD (opcional ou oportunidade climática municipal)
    rp = params.renegociacao_credito
    tem_historico_clim = (
        historico.alerta_historico_seca or historico.alerta_historico_excesso_hidrico
    )
    if payload.saldo_devedor_rural_brl is not None:
        sev_ren: SeveridadeAlertaRaioX = "alto" if tem_historico_clim else "medio"
        tit_ren = "Possível alongamento MCR 2-6-4 / Súmula 298 STJ"
        if payload.taxa_contratual_anual_pct is not None:
            ren_res = avaliar_renegociacao_credito(
                RenegociacaoCreditoInput(
                    code_muni=payload.code_muni,
                    saldo_devedor_brl=payload.saldo_devedor_rural_brl,
                    taxa_contratual_anual_pct=payload.taxa_contratual_anual_pct,
                    frustracao_safra=tem_historico_clim,
                    dificuldade_comercializacao=not tem_historico_clim,
                ),
                params=params,
            )
            resumo_ren = (
                f"Saldo devedor de {format_brl(payload.saldo_devedor_rural_brl)} "
                f"(status MCR 2-6-4: '{ren_res.status_enquadramento}'). "
                f"Verifique protocolo formal antes do vencimento e a linha extraordinária da "
                f"{rp.nota_extraordinaria_lei} (prazo: "
                f"{rp.nota_extraordinaria_prazo_contratacao.strftime('%d/%m/%Y')})."
            )
        else:
            resumo_ren = (
                f"Saldo devedor informado de {format_brl(payload.saldo_devedor_rural_brl)}. "
                "Avalie requisitos de alongamento (MCR 2-6-4 / Súmula 298 STJ) e a "
                f"{rp.nota_extraordinaria_lei} (prazo de contratação: "
                f"{rp.nota_extraordinaria_prazo_contratacao.strftime('%d/%m/%Y')})."
            )
        _add(
            modulo="renegociacao-credito",
            severidade=sev_ren,
            titulo=tit_ren,
            resumo=resumo_ren,
            data_limite=rp.nota_extraordinaria_prazo_contratacao,
            provisional=rp.provisional,
        )
    elif tem_historico_clim:
        _add(
            modulo="renegociacao-credito",
            severidade="info",
            titulo="Verificar elegibilidade MCR 2-6-4 (histórico S2iD/DOU)",
            resumo=(
                f"{muni.name}/{muni.uf} possui decretos S2iD/DOU registrados. "
                "Em caso de dívida rural, verifique possibilidade de alongamento "
                f"(MCR 2-6-4 / Súmula 298 STJ) e a {rp.nota_extraordinaria_lei} "
                f"(prazo: {rp.nota_extraordinaria_prazo_contratacao.strftime('%d/%m/%Y')})."
            ),
            data_limite=rp.nota_extraordinaria_prazo_contratacao,
            provisional=rp.provisional,
        )

    # 4) Pecuária / Lotação ITR (opcional)
    tem_rebanho = (
        payload.cabecas_bovinas_equivalentes is not None
        or payload.vacas_adultas is not None
        or payload.bois_terminacao is not None
    )
    if payload.area_pastagem_ha is not None and tem_rebanho:
        if payload.vacas_adultas is not None or payload.bois_terminacao is not None:
            vacas_q = payload.vacas_adultas or 0
            bois_q = payload.bois_terminacao or 0
        else:
            vacas_q = payload.cabecas_bovinas_equivalentes or 0
            bois_q = 0
        pec_res = calcular_pecuaria(
            PecuariaInput(
                code_muni=payload.code_muni,
                area_total_imovel_ha=payload.area_total_ha,
                area_pastagem_ha=payload.area_pastagem_ha,
                vacas=vacas_q,
                bois_terminacao=bois_q,
                competencia=ver_literal,  # type: ignore[arg-type]
            ),
            version_or_date=ver_literal,
        )
        lot = pec_res.lotacao_itr
        if not lot.dispensado_indice_lotacao and not lot.atende_lotacao_minima:
            sev_pec: SeveridadeAlertaRaioX = "alto"
            tit_pec = "Pecuária: risco de queda de GU no ITR"
            resumo_pec = (
                f"Lotação estimada de {_fmt_pct_br(pec_res.ua_por_ha)} UA/ha "
                f"({_fmt_pct_br(pec_res.lotacao_itr_cab_ha)} cab. ajust./ha) abaixo do índice "
                f"referencial ({_fmt_pct_br(lot.indice_lotacao_minimo_cab_ha)} cab./ha). "
                f"Excedente não aceito estimado: "
                f"{_fmt_pct_br(lot.excedente_pastagem_nao_aceita_ha)} ha."
            )
        else:
            sev_pec = "info"
            tit_pec = "Pecuária: lotação zootécnica dentro da referência"
            status_disp = (
                "imóvel dispensado do índice pela área"
                if lot.dispensado_indice_lotacao
                else "atende ao índice referencial"
            )
            resumo_pec = (
                f"Lotação estimada de {_fmt_pct_br(pec_res.ua_por_ha)} UA/ha em "
                f"{_fmt_pct_br(payload.area_pastagem_ha)} ha de pastagem ({status_disp})."
            )
        _add(
            modulo="pecuaria",
            severidade=sev_pec,
            titulo=tit_pec,
            resumo=resumo_pec,
            provisional=pec_res.provisional,
        )

    # 5) Bônus PGPAF no PRONAF (quando elegível e cultura está no catálogo da UF)
    elegivel_pronaf = (
        credito.enquadramento_plano_safra == "pronaf" or credito.atende_criterios_area_renda_pronaf
    )
    if elegivel_pronaf and payload.cultura_principal is not None:
        prod_match = _find_pgpaf_product_for_uf(payload.cultura_principal, muni.uf)
        if prod_match is not None:
            pg_res = simular_pgpm_pgpaf(
                PgpmPgpafInput(
                    uf=muni.uf,
                    modalidade="custeio",
                    produto_pgpaf=prod_match,
                    valor_parcela_brl=ZERO,
                    possui_caf_ativo=possui_caf_ativo,
                    pessoa_fisica=(payload.perfil_produtor != "pj_rural"),
                )
            )
            if pg_res.pgpaf.bonus_pct_tabela > ZERO:
                _add(
                    modulo="pgpm-pgpaf",
                    severidade="info",
                    titulo=f"Bônus PGPAF disponível para {prod_match} ({muni.uf})",
                    resumo=(
                        f"A Portaria SAF/MDA vigente indica desconto de "
                        f"{_fmt_pct_br(pg_res.pgpaf.bonus_pct_tabela)}% para {prod_match} em "
                        f"{muni.uf} (teto custeio {format_brl(pg_res.pgpaf.teto_anual_brl)}/ano). "
                        "Simule o abatimento real na parcela."
                    ),
                    provisional=pg_res.provisional,
                )

    # 6) Energia Elétrica / Irrigação (opcional)
    if payload.potencia_irrigacao_cv is not None and payload.horas_irrigacao_dia is not None:
        regiao = _resolve_regiao_tarifaria(muni)
        eng_res = calcular_energia_irrigacao(
            EnergiaIrrigacaoInput(
                potencia_valor=payload.potencia_irrigacao_cv,
                unidade_potencia="cv",
                horas_diarias_totais=payload.horas_irrigacao_dia,
                regiao_tarifaria=regiao,
                competencia=ver_literal,  # type: ignore[arg-type]
                code_muni=muni.code_muni,
            ),
            data_referencia=ver_literal,
            aneel_local_dir=aneel_local_dir,
        )
        if eng_res.referencia_aneel is not None:
            dist = eng_res.referencia_aneel.distribuidora_principal
            tarifa_nota = (
                f"tarifa homologada ANEEL {dist.sigla}: "
                f"R$ {_fmt_pct_br(eng_res.tarifa_brl_kwh)}/kWh"
            )
        else:
            tarifa_nota = "tarifa ilustrativa editável"
        _add(
            modulo="energia-irrigacao",
            severidade="info",
            titulo="Energia rural: economia estimada na irrigação (8h30/dia)",
            resumo=(
                f"Desconto de {_fmt_pct_br(eng_res.desconto_pct)}% ({eng_res.regiao_nome}): "
                f"economia estimada de {format_brl(eng_res.economia_mensal_brl)}/mês "
                f"({format_brl(eng_res.economia_anual_brl)}/ano) pela REN ANEEL nº 1.000/2021 "
                f"e Portaria MME nº 137/2026 ({tarifa_nota})."
            ),
            economia_estimada_brl=eng_res.economia_anual_brl,
            provisional=eng_res.provisional,
        )

    return oportunidades, alertas_v2, links_v2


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
    sicor_local_dir: Path | None = None,
    sisser_local_dir: Path | None = None,
    aneel_local_dir: Path | None = None,
) -> RaioXResult:
    """Executa o diagnóstico unificado Raio-X orquestrando os 5 motores base + v2 opcional.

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
            cultura_credito=payload.cultura_principal,
        ),
        params=resolved_params,
        sicor_local_dir=sicor_local_dir,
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

    sisser_resumos: list[SisserResumoCultura] = []
    if payload.cultura_principal is not None and (
        credito_res.referencia_sicor is not None or sisser_local_dir is not None
    ):
        try:
            _, sisser_resumos = get_sisser_municipio(
                muni.code_muni,
                cultura=payload.cultura_principal,
                local_dir=sisser_local_dir,
            )
        except FileNotFoundError:
            sisser_resumos = []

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
        sisser_resumos=tuple(sisser_resumos),
    )

    oportunidades_v2, alertas_v2, links_v2 = _build_v2_opportunities(
        payload=payload,
        muni=muni,
        params=resolved_params,
        credito=credito_res,
        historico=historico,
        possui_caf_ativo=possui_caf_ativo,
        base_prefix=base_prefix,
        aneel_local_dir=aneel_local_dir,
    )
    if alertas_v2:
        alertas_priorizados.extend(alertas_v2)
        alertas_priorizados.sort(key=_alert_sort_key)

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
        modulos_complementares_v2=oportunidades_v2,
        links_modulos_v2=links_v2,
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
