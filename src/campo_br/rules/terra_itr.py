"""Motor determinístico de Terra, ITR, Módulos Fiscais e Código Florestal.

Regras implementadas com aritmética exata (``Decimal`` / ``ROUND_HALF_UP``) e
parâmetros normativos carregados exclusivamente dos arquivos TOML via ``load_params``:

- Módulo fiscal e porte fundiário: Lei nº 4.504/1964 (Estatuto da Terra), art. 4º, IV;
  Lei nº 8.629/1993, art. 4º.
- Pequena gleba rural e imunidade do ITR: CF/1988, art. 153, § 4º, II;
  Lei nº 9.393/1996, art. 2º.
- Área tributável, área aproveitável, VTNt, GU, matriz 6x5 e imposto mínimo:
  Lei nº 9.393/1996, arts. 2º, 10, 11 e Anexo.
- Reserva Legal e consolidação (marco de 22/07/2008): Lei nº 12.651/2012,
  arts. 12 e 67.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

from campo_br.catalog.municipios import MunicipioAgro, get_municipio
from campo_br.catalog.vtn import VTN_AVISO_PADRAO, ReferenciaVtnRfb, get_vtn_municipio
from campo_br.core.citations import AVISO_LEGAL_CAMPO, LegalCitation
from campo_br.core.money import CEM, ZERO, format_brl, quantize_brl, quantize_pct
from campo_br.models.terra_itr import (
    PorteFundiario,
    RegiaoPequenaGleba,
    TerraItrInput,
    TerraItrResult,
)
from campo_br.params import ItrFaixaAliquota, StatutoryParams, load_params

# Amazônia Ocidental (DL nº 291/1967 / LC nº 356/1968) e Amazônia Oriental
AMAZONIA_OCIDENTAL_UFS: frozenset[str] = frozenset({"AC", "AM", "RO", "RR"})
AMAZONIA_ORIENTAL_UFS_INTEGRAL: frozenset[str] = frozenset({"PA", "AP", "TO", "MT"})
PANTANAL_UFS: frozenset[str] = frozenset({"MT", "MS"})

# Classificação fundiária em módulos fiscais (Lei nº 8.629/1993, art. 4º)
PORTE_MINIFUNDIO_MAX_EXCLUSIVO_MF = Decimal("1")
PORTE_PEQUENA_MAX_MF = Decimal("4")
PORTE_MEDIA_MAX_MF = Decimal("15")

# Limites das colunas de Grau de Utilização (GU %) da tabela do Anexo da Lei nº 9.393/1996
_GU_COL_80 = Decimal("80")
_GU_COL_65 = Decimal("65")
_GU_COL_50 = Decimal("50")
_GU_COL_30 = Decimal("30")

_URL_CF88 = "https://www.planalto.gov.br/ccivil_03/constituicao/constituicao.htm"
_URL_LEI_9393 = "https://www.planalto.gov.br/ccivil_03/leis/l9393.htm"
_URL_LEI_4504 = "https://www.planalto.gov.br/ccivil_03/leis/l4504.htm"
_URL_LEI_8629 = "https://www.planalto.gov.br/ccivil_03/leis/l8629.htm"
_URL_LEI_12651 = "https://www.planalto.gov.br/ccivil_03/_ato2011-2014/2012/lei/l12651.htm"

_MF_SOURCE_AREA_OPERACIONAL = "area_operacional_ibge_fallback"
_MF_SOURCE_DISTRITO_ESTADUAL = "distrito_estadual_ref_fallback"
_MF_SOURCE_PARENT_MUNICIPALITY = "incra_parent_municipality_fallback"
_CODE_BOA_ESPERANCA_DO_NORTE = 5101837


def _classificar_porte_fundiario(area_total_ha: Decimal, mf_ha: Decimal) -> PorteFundiario:
    """Classifica o imóvel em módulos fiscais sem erro de arredondamento de divisão."""
    if area_total_ha < PORTE_MINIFUNDIO_MAX_EXCLUSIVO_MF * mf_ha:
        return "minifundio"
    if area_total_ha <= PORTE_PEQUENA_MAX_MF * mf_ha:
        return "pequena"
    if area_total_ha <= PORTE_MEDIA_MAX_MF * mf_ha:
        return "media"
    return "grande"


def _append_mf_source_alerts_and_citations(
    muni: MunicipioAgro,
    alertas: list[str],
    citacoes: list[LegalCitation],
) -> None:
    """Emite alertas explícitos para os fallbacks conhecidos da base municipal INCRA/IBGE."""
    if muni.mf_source == _MF_SOURCE_AREA_OPERACIONAL:
        alertas.append(
            f"ATENÇÃO: '{muni.name}/{muni.uf}' (IBGE {muni.code_muni}) é um corpo hídrico "
            "operacional do IBGE sem imóveis rurais cadastrados no INCRA "
            f"(mf_source={muni.mf_source}). O módulo fiscal de {muni.mf_ha} ha é apenas "
            "uma referência lindeira de fallback e não representa imóvel rural tributável regular."
        )
    elif muni.mf_source == _MF_SOURCE_DISTRITO_ESTADUAL:
        alertas.append(
            f"ATENÇÃO: '{muni.name}/{muni.uf}' (IBGE {muni.code_muni}) é Distrito Estadual "
            "(art. 15 do ADCT), ausente na tabela municipal rural do INCRA 2013 "
            f"(mf_source={muni.mf_source}). Adotado o módulo fiscal referencial de {muni.mf_ha} ha "
            "(capital Recife) apenas para simulação indicativa."
        )
        citacoes.append(
            LegalCitation(
                norma="ADCT (Constituição Federal de 1988)",
                dispositivo="Art. 15",
                url_oficial=f"{_URL_CF88}#adct",
                resumo="Regime constitucional do Distrito Estadual de Fernando de Noronha.",
            )
        )
    elif muni.mf_source == _MF_SOURCE_PARENT_MUNICIPALITY:
        alertas.append(
            f"ATENÇÃO: '{muni.name}/{muni.uf}' (IBGE {muni.code_muni}) é município recém-instalado "
            "(01/01/2025) sem linha própria na tabela INCRA 2013 "
            f"(mf_source={muni.mf_source}). Adotado o módulo fiscal de {muni.mf_ha} ha "
            "com base nos municípios de origem (Sorriso/MT e Nova Ubiratã/MT)."
        )


def _resolve_pequena_gleba(
    muni: MunicipioAgro,
    payload: TerraItrInput,
    params: StatutoryParams,
    alertas: list[str],
) -> tuple[RegiaoPequenaGleba, Decimal]:
    """Determina a região e o limite legal de área da pequena gleba rural (Lei 9.393, art. 2º)."""
    itr = params.itr

    # 1) Amazônia Ocidental (AC, AM, RO, RR)
    if muni.uf in AMAZONIA_OCIDENTAL_UFS:
        if payload.imovel_no_pantanal is True:
            alertas.append(
                f"Override imovel_no_pantanal=True desconsiderado em {muni.uf}: "
                "o município já pertence à Amazônia Ocidental."
            )
        return "amazonia_ocidental_pantanal", itr.pequena_gleba_amazonia_ocidental_pantanal_ha

    # 2) Pantanal Mato-Grossense e Sul-Mato-Grossense (MT/MS)
    if muni.uf in PANTANAL_UFS:
        if payload.imovel_no_pantanal is True:
            return "amazonia_ocidental_pantanal", itr.pequena_gleba_amazonia_ocidental_pantanal_ha
        if payload.imovel_no_pantanal is None and muni.bioma == "Pantanal":
            alertas.append(
                "Limite de pequena gleba do Pantanal "
                f"({itr.pequena_gleba_amazonia_ocidental_pantanal_ha} ha) aplicado pelo bioma "
                f"municipal predominante 'Pantanal' em {muni.name}/{muni.uf}. "
                "Se o imóvel estiver fora da área pantaneira, informe imovel_no_pantanal=False."
            )
            return "amazonia_ocidental_pantanal", itr.pequena_gleba_amazonia_ocidental_pantanal_ha
    elif payload.imovel_no_pantanal is True:
        alertas.append(
            f"Override imovel_no_pantanal=True desconsiderado para {muni.uf}: "
            "a faixa legal do Pantanal (art. 2º, Lei nº 9.393/1996) aplica-se apenas a MT e MS."
        )

    # 3) Amazônia Oriental (PA, AP, TO, MT e MA quando Amazônia Legal)
    is_amazonia_oriental = muni.uf in AMAZONIA_ORIENTAL_UFS_INTEGRAL or (
        muni.uf == "MA" and muni.amazonia_legal
    )
    if is_amazonia_oriental:
        return (
            "amazonia_oriental_poligono_secas",
            itr.pequena_gleba_amazonia_oriental_poligono_secas_ha,
        )

    # 4) Polígono das Secas (override explícito ou proxy conservadora muni.semiarido)
    if payload.imovel_em_poligono_secas is True:
        return (
            "amazonia_oriental_poligono_secas",
            itr.pequena_gleba_amazonia_oriental_poligono_secas_ha,
        )
    if payload.imovel_em_poligono_secas is None and muni.semiarido:
        alertas.append(
            "Limite de pequena gleba do Polígono das Secas "
            f"({itr.pequena_gleba_amazonia_oriental_poligono_secas_ha} ha) aplicado usando o "
            "recorte municipal do Semiárido como proxy conservadora. Confirme o enquadramento "
            "legal no Polígono das Secas ou informe imovel_em_poligono_secas explicitamente."
        )
        return (
            "amazonia_oriental_poligono_secas",
            itr.pequena_gleba_amazonia_oriental_poligono_secas_ha,
        )

    # 5) Demais regiões
    return "demais_regioes", itr.pequena_gleba_demais_regioes_ha


def _resolve_reserva_legal_pct(
    muni: MunicipioAgro,
    payload: TerraItrInput,
    params: StatutoryParams,
    alertas: list[str],
) -> Decimal:
    """Determina o percentual mínimo de Reserva Legal (Lei nº 12.651/2012, art. 12)."""
    cf = params.codigo_florestal
    if not muni.amazonia_legal:
        if payload.vegetacao_floresta_amazonia is not None:
            alertas.append(
                f"Parâmetro vegetacao_floresta_amazonia desconsiderado: {muni.name}/{muni.uf} "
                f"está fora da Amazônia Legal (aplica-se {cf.rl_demais_regioes_pct}%)."
            )
        return cf.rl_demais_regioes_pct

    if payload.vegetacao_floresta_amazonia is True:
        return cf.rl_amazonia_floresta_pct
    if payload.vegetacao_floresta_amazonia is False:
        return cf.rl_amazonia_cerrado_pct

    # Fallback pelo bioma municipal predominante na Amazônia Legal
    if muni.bioma == "Amazônia":
        alertas.append(
            f"Reserva Legal de {cf.rl_amazonia_floresta_pct}% estimada pelo bioma municipal "
            f"'Amazônia' em {muni.name}/{muni.uf} (Amazônia Legal). Confirme no CAR/ZEE se a "
            "fitofisionomia do imóvel é floresta (80%), cerrado (35%) ou campos gerais (20%)."
        )
        return cf.rl_amazonia_floresta_pct

    if muni.bioma == "Cerrado":
        if muni.code_muni == _CODE_BOA_ESPERANCA_DO_NORTE:
            alertas.append(
                "Boa Esperança do Norte/MT está em zona de transição Cerrado/Amazônia "
                "(bioma estimado por vizinhos no IBGE 2024). Confirme a fitofisionomia real "
                "no CAR/ZEE (floresta 80% vs. cerrado 35%) antes de dimensionar a Reserva Legal."
            )
        else:
            alertas.append(
                f"Reserva Legal de {cf.rl_amazonia_cerrado_pct}% estimada pelo bioma municipal "
                f"'Cerrado' em {muni.name}/{muni.uf} (Amazônia Legal). Confirme no CAR/ZEE se há "
                "trecho de floresta (80%) ou campos gerais (20%)."
            )
        return cf.rl_amazonia_cerrado_pct

    # Pantanal em MT dentro da Amazônia Legal: adota percentual conservador de Cerrado (35%)
    alertas.append(
        f"Bioma municipal '{muni.bioma}' dentro da Amazônia Legal ({muni.name}/{muni.uf}): "
        f"aplicado percentual referencial conservador de {cf.rl_amazonia_cerrado_pct}%. "
        "Verifique no CAR/ZEE/órgão estadual a fitofisionomia exata (art. 12, I, a/b/c, "
        "Lei nº 12.651/2012: 80% floresta, 35% cerrado ou 20% campos gerais)."
    )
    return cf.rl_amazonia_cerrado_pct


def resolve_regiao_dispensa_itr(
    muni: MunicipioAgro,
) -> tuple[str, str]:
    """Determina a macrorregião legal de dispensa de índice de lotação do ITR (IN SRF 256/2002)."""
    if muni.uf in AMAZONIA_OCIDENTAL_UFS:
        return (
            "amazonia_ocidental_pantanal",
            f"{muni.name}/{muni.uf} pertence à Amazônia Ocidental.",
        )
    if muni.uf in PANTANAL_UFS and muni.bioma == "Pantanal":
        return (
            "amazonia_ocidental_pantanal",
            (
                f"{muni.name}/{muni.uf} possui bioma municipal predominante 'Pantanal'. "
                "Confirme no imóvel se a área pertence ao Pantanal "
                "Mato-Grossense/Sul-Mato-Grossense."
            ),
        )
    is_amazonia_oriental = muni.uf in AMAZONIA_ORIENTAL_UFS_INTEGRAL or (
        muni.uf == "MA" and muni.amazonia_legal
    )
    if is_amazonia_oriental:
        return (
            "amazonia_oriental_semiarido",
            f"{muni.name}/{muni.uf} pertence à Amazônia Oriental.",
        )
    if muni.semiarido:
        return (
            "amazonia_oriental_semiarido",
            (
                f"{muni.name}/{muni.uf} pertence ao Semiárido (proxy conservadora do Polígono "
                "das Secas para a dispensa do índice de lotação do ITR)."
            ),
        )
    return (
        "demais",
        f"{muni.name}/{muni.uf} enquadra-se na faixa geral ('demais municípios').",
    )


def lookup_itr_faixa(
    area_total_ha: Decimal,
    faixas: list[ItrFaixaAliquota],
) -> ItrFaixaAliquota:
    """Seleciona a linha da matriz progressiva do ITR pela área total do imóvel."""
    for faixa in faixas:
        within_min = area_total_ha > faixa.area_min_exclusiva_ha
        within_max = faixa.area_max_ha is None or area_total_ha <= faixa.area_max_ha
        if within_min and within_max:
            return faixa
    raise ValueError(f"Nenhuma faixa de alíquota do ITR encontrada para {area_total_ha} ha.")


def lookup_itr_aliquota(
    faixa: ItrFaixaAliquota,
    area_utilizada_ha: Decimal,
    area_aproveitavel_ha: Decimal,
) -> Decimal:
    """Seleciona a alíquota (%) na linha da matriz usando comparação inteira/Decimal exata."""
    if area_aproveitavel_ha == ZERO:
        return faixa.gu_acima_80_pct
    util_scaled = area_utilizada_ha * CEM
    if util_scaled > _GU_COL_80 * area_aproveitavel_ha:
        return faixa.gu_acima_80_pct
    if util_scaled > _GU_COL_65 * area_aproveitavel_ha:
        return faixa.gu_acima_65_ate_80_pct
    if util_scaled > _GU_COL_50 * area_aproveitavel_ha:
        return faixa.gu_acima_50_ate_65_pct
    if util_scaled > _GU_COL_30 * area_aproveitavel_ha:
        return faixa.gu_acima_30_ate_50_pct
    return faixa.gu_ate_30_pct


_lookup_itr_faixa = lookup_itr_faixa
_lookup_itr_aliquota = lookup_itr_aliquota


def calcular_terra_itr(
    payload: TerraItrInput,
    *,
    params: StatutoryParams | None = None,
    version_or_date: str | date | None = None,
    vtn_local_dir: Path | None = None,
) -> TerraItrResult:
    """Calcula módulos fiscais, porte, Reserva Legal, pequena gleba e ITR."""
    if params is not None and version_or_date is not None:
        raise ValueError("Informe apenas 'params' ou 'version_or_date', não ambos.")

    resolved_params = params if params is not None else load_params(version_or_date)
    muni = get_municipio(payload.code_muni)
    itr_params = resolved_params.itr
    cf_params = resolved_params.codigo_florestal

    alertas: list[str] = []
    citacoes: list[LegalCitation] = [
        LegalCitation(
            norma="Constituição Federal de 1988",
            dispositivo="Art. 153, § 4º, inciso II",
            url_oficial=_URL_CF88,
            resumo=(
                "Imunidade do ITR sobre pequenas glebas rurais exploradas pelo proprietário "
                "que não possua outro imóvel."
            ),
        ),
        LegalCitation(
            norma="Lei nº 9.393/1996",
            dispositivo="Arts. 2º, 10, 11 e Anexo",
            url_oficial=_URL_LEI_9393,
            resumo=(
                "Limites de pequena gleba rural (100/50/30 ha), áreas tributável e aproveitável, "
                "VTNt, Grau de Utilização, tabela progressiva de alíquotas, regra para ausência "
                "de área aproveitável (art. 11, § 1º) e imposto mínimo de R$ 10,00 (art. 11, § 2º)."
            ),
            provisional=itr_params.provisional,
        ),
        LegalCitation(
            norma="Lei nº 4.504/1964 (Estatuto da Terra)",
            dispositivo="Art. 4º, IV",
            url_oficial=_URL_LEI_4504,
            resumo="Conceito legal de minifúndio (imóvel rural inferior a 1 módulo fiscal).",
        ),
        LegalCitation(
            norma="Lei nº 8.629/1993",
            dispositivo="Art. 4º",
            url_oficial=_URL_LEI_8629,
            resumo=(
                "Classificação fundiária em módulos fiscais: pequena (1 a 4 MF), "
                "média (>4 a 15 MF) e grande propriedade (>15 MF), complementando "
                "o conceito de minifúndio (<1 MF)."
            ),
        ),
        LegalCitation(
            norma="Lei nº 12.651/2012 (Código Florestal)",
            dispositivo="Art. 12",
            url_oficial=_URL_LEI_12651,
            resumo=(
                "Percentuais mínimos de Reserva Legal (Amazônia Legal: 80% floresta / "
                "35% cerrado; demais regiões: 20%)."
            ),
            provisional=cf_params.provisional,
        ),
    ]

    _append_mf_source_alerts_and_citations(muni, alertas, citacoes)

    # Módulos fiscais e porte fundiário (comparações exatas via multiplicação)
    modulos_fiscais = quantize_pct(payload.area_total_ha / muni.mf_ha, places=4)
    porte_fundiario = _classificar_porte_fundiario(payload.area_total_ha, muni.mf_ha)

    # Reserva Legal e art. 67 do Código Florestal
    rl_pct = _resolve_reserva_legal_pct(muni, payload, resolved_params, alertas)
    rl_area_obrigatoria_ha = quantize_pct((payload.area_total_ha * rl_pct) / CEM, places=2)
    rl_art67_elegivel = payload.area_total_ha <= (cf_params.art67_max_modulos_fiscais * muni.mf_ha)

    if rl_art67_elegivel:
        marco_str = cf_params.marco_temporal_consolidacao.strftime("%d/%m/%Y")
        citacoes.append(
            LegalCitation(
                norma="Lei nº 12.651/2012 (Código Florestal)",
                dispositivo="Art. 67",
                url_oficial=_URL_LEI_12651,
                resumo=(
                    f"Imóveis com até {cf_params.art67_max_modulos_fiscais} módulos fiscais "
                    f"em {marco_str} podem constituir Reserva Legal com a área ocupada com "
                    "vegetação nativa existente naquela data."
                ),
                provisional=cf_params.provisional,
            )
        )

    rl_deficit_ha: Decimal | None = None
    rl_excedente_ha: Decimal | None = None
    if payload.area_rl_existente_ha is not None:
        diff_rl = rl_area_obrigatoria_ha - payload.area_rl_existente_ha
        if diff_rl > ZERO:
            rl_deficit_ha = quantize_pct(diff_rl, places=2)
            rl_excedente_ha = ZERO
            if rl_deficit_ha > ZERO and rl_art67_elegivel:
                marco_str = cf_params.marco_temporal_consolidacao.strftime("%d/%m/%Y")
                alertas.append(
                    f"Déficit nominal de Reserva Legal de {rl_deficit_ha} ha em relação à regra "
                    f"geral ({rl_pct}%). Como o imóvel tem até "
                    f"{cf_params.art67_max_modulos_fiscais} MF, pode ser elegível ao art. 67 da "
                    f"Lei nº 12.651/2012 caso a área esteja consolidada desde {marco_str} "
                    "(confirme no CAR/PRA)."
                )
        else:
            rl_deficit_ha = ZERO
            rl_excedente_ha = quantize_pct(-diff_rl, places=2)

    # Pequena Gleba Rural e imunidade do ITR (art. 2º Lei 9.393/1996 + art. 153 § 4º II CF)
    pequena_gleba_regiao, pequena_gleba_limite_ha = _resolve_pequena_gleba(
        muni, payload, resolved_params, alertas
    )
    dentro_limite_gleba = payload.area_total_ha <= pequena_gleba_limite_ha
    pequena_gleba_imune = (
        dentro_limite_gleba
        and not payload.possui_outro_imovel
        and payload.exploracao_proprietario_ou_familia
    )
    if dentro_limite_gleba and not pequena_gleba_imune:
        motivos: list[str] = []
        if payload.possui_outro_imovel:
            motivos.append("o proprietário possui outro imóvel rural")
        if not payload.exploracao_proprietario_ou_familia:
            motivos.append("não há exploração exclusiva pelo proprietário ou família")
        alertas.append(
            f"Área ({payload.area_total_ha} ha) dentro do limite regional da pequena gleba "
            f"({pequena_gleba_limite_ha} ha), porém sem imunidade do ITR porque "
            f"{' e '.join(motivos)} (art. 153, § 4º, II, CF e art. 2º, Lei nº 9.393/1996)."
        )

    # Áreas tributável e aproveitável (art. 10, § 1º, II e IV, Lei nº 9.393/1996)
    area_tributavel_ha = payload.area_total_ha - payload.area_app_rl_protegida_ha
    area_aproveitavel_ha = area_tributavel_ha - payload.area_outras_nao_tributaveis_ha

    if payload.area_outras_nao_tributaveis_ha > ZERO:
        alertas.append(
            "Outras áreas informadas foram deduzidas da área aproveitável, mantendo-as na "
            "base tributável (tratamento conservador de benfeitorias úteis/necessárias, "
            "art. 10, § 1º, IV, Lei nº 9.393/1996). Se corresponderem a RPPN, interesse "
            "ecológico, servidão ambiental ou áreas imprestáveis comprovadas/declaradas "
            "(ex.: ADA), também podem ser excluídas da área tributável na DITR."
        )

    # Grau de Utilização (GU) e alíquota da matriz 6x5
    if area_aproveitavel_ha == ZERO:
        grau_utilizacao_pct = CEM.quantize(Decimal("0.01"))
        if area_tributavel_ha == ZERO:
            alertas.append(
                "100% da área total do imóvel está em APP/RL ou área ambiental protegida "
                "(área tributável e aproveitável iguais a 0 ha). Conforme art. 11, § 1º, da "
                "Lei nº 9.393/1996, na ausência de área aproveitável aplica-se a alíquota da "
                "faixa de GU > 80% (GU adotado como 100,00% sem divisão por zero); VTNt/ITR "
                "resultam em R$ 0,00 (sujeito à declaração e comprovação ambiental/ADA)."
            )
        else:
            alertas.append(
                "Área aproveitável igual a 0 ha (área remanescente integralmente alocada "
                "em benfeitorias/outras áreas não aproveitáveis). Conforme art. 11, § 1º, da "
                "Lei nº 9.393/1996, aplica-se a alíquota da faixa de GU > 80% (GU adotado "
                "como 100,00% sem divisão por zero); confirme o enquadramento com contador "
                "rural na DITR."
            )
    else:
        gu_exact = (payload.area_utilizada_ha * CEM) / area_aproveitavel_ha
        grau_utilizacao_pct = quantize_pct(gu_exact, places=2)

    faixa = _lookup_itr_faixa(payload.area_total_ha, itr_params.faixas_aliquota)
    aliquota_itr_pct = _lookup_itr_aliquota(faixa, payload.area_utilizada_ha, area_aproveitavel_ha)

    # VTNt, ITR bruto e ITR devido (com imunidade e imposto mínimo R$ 10,00 da tabela TOML)
    vtnt_brl: Decimal | None = None
    itr_bruto_brl: Decimal | None = None
    itr_devido_brl: Decimal | None = None
    itr_minimo_aplicado = False

    if payload.vtn_total_brl is not None:
        vtnt_brl = quantize_brl(
            (payload.vtn_total_brl * area_tributavel_ha) / payload.area_total_ha
        )
        itr_bruto_brl = quantize_brl((vtnt_brl * aliquota_itr_pct) / CEM)
        imposto_minimo = quantize_brl(itr_params.imposto_minimo)

        if pequena_gleba_imune:
            itr_devido_brl = ZERO
        elif itr_bruto_brl > ZERO and itr_bruto_brl < imposto_minimo:
            itr_devido_brl = imposto_minimo
            itr_minimo_aplicado = True
            alertas.append(
                f"Aplicado o imposto mínimo legal de {format_brl(imposto_minimo)} (art. 11, § 2º, "
                f"Lei nº 9.393/1996), pois o ITR bruto apurado ({format_brl(itr_bruto_brl)}) é "
                "superior a R$ 0,00 e inferior ao piso normativo."
            )
        else:
            itr_devido_brl = itr_bruto_brl

    referencia_vtn_rfb: ReferenciaVtnRfb | None = None
    try:
        referencia_vtn_rfb = get_vtn_municipio(payload.code_muni, local_dir=vtn_local_dir)
    except FileNotFoundError:
        referencia_vtn_rfb = None
    if referencia_vtn_rfb is not None:
        alertas.append(VTN_AVISO_PADRAO)

    return TerraItrResult(
        versao_parametros=resolved_params.meta.version,
        provisional=itr_params.provisional or cf_params.provisional,
        municipio=muni,
        mf_ha=muni.mf_ha,
        mf_source=muni.mf_source,
        modulos_fiscais=modulos_fiscais,
        porte_fundiario=porte_fundiario,
        rl_percentual_obrigatorio=rl_pct,
        rl_area_obrigatoria_ha=rl_area_obrigatoria_ha,
        rl_art67_elegivel=rl_art67_elegivel,
        rl_marco_temporal_consolidacao=cf_params.marco_temporal_consolidacao,
        rl_deficit_ha=rl_deficit_ha,
        rl_excedente_ha=rl_excedente_ha,
        pequena_gleba_regiao=pequena_gleba_regiao,
        pequena_gleba_limite_ha=pequena_gleba_limite_ha,
        pequena_gleba_imune=pequena_gleba_imune,
        area_tributavel_ha=area_tributavel_ha,
        area_aproveitavel_ha=area_aproveitavel_ha,
        vtnt_brl=vtnt_brl,
        grau_utilizacao_pct=grau_utilizacao_pct,
        aliquota_itr_pct=aliquota_itr_pct,
        itr_bruto_brl=itr_bruto_brl,
        itr_devido_brl=itr_devido_brl,
        itr_minimo_aplicado=itr_minimo_aplicado,
        referencia_vtn_rfb=referencia_vtn_rfb,
        alertas=alertas,
        citacoes=citacoes,
        aviso_legal=AVISO_LEGAL_CAMPO,
    )


__all__ = [
    "AMAZONIA_OCIDENTAL_UFS",
    "AMAZONIA_ORIENTAL_UFS_INTEGRAL",
    "PANTANAL_UFS",
    "PORTE_MEDIA_MAX_MF",
    "PORTE_MINIFUNDIO_MAX_EXCLUSIVO_MF",
    "PORTE_PEQUENA_MAX_MF",
    "calcular_terra_itr",
    "lookup_itr_aliquota",
    "lookup_itr_faixa",
    "resolve_regiao_dispensa_itr",
]
