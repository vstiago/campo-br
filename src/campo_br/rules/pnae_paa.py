"""Motor determinístico de Compras Públicas da Agricultura Familiar (PNAE & PAA).

Regras implementadas exclusivamente com ``Decimal`` (``ROUND_HALF_UP``, zero ``float``)
e parâmetros carregados de ``src/campo_br/data/*.toml``:
- Lei nº 11.947/2009, alterada pela Lei nº 15.226/2025 (cota mínima do PNAE elevada
  de **30% para 45%** a partir de 01/01/2026 e dispensa de registro sanitário para
  frutas/hortaliças/raízes/tubérculos *in natura*).
- Resoluções CD/FNDE nº 4/2026 e nº 17/2026 (tetos e regras operacionais PNAE).
- Lei nº 14.628/2023 (Programa de Aquisição de Alimentos — PAA, modalidade CDS).
- Radar offline PNCP rural via ``catalog/pncp.py`` (com fallback transparente).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

from campo_br.catalog.pncp import query_pncp_rural
from campo_br.core.citations import AVISO_LEGAL_CAMPO, LegalCitation
from campo_br.core.money import CEM, quantize_brl
from campo_br.models.pnae_paa import (
    CROSS_LINK_DIREITOS_BR_PAA,
    PnaePaaInput,
    PnaePaaResult,
)
from campo_br.params import StatutoryParams, load_params

_URL_LEI_11947 = "https://www.planalto.gov.br/ccivil_03/_ato2007-2010/2009/lei/l11947.htm"
_URL_LEI_15226 = "https://www.planalto.gov.br/ccivil_03/_ato2023-2026/2025/lei/l15226.htm"
_URL_LEI_14628 = "https://www.planalto.gov.br/ccivil_03/_ato2023-2026/2023/lei/l14628.htm"
_URL_FNDE = "https://www.gov.br/fnde/pt-br/acesso-a-informacao/acoes-e-programas/programas/pnae"


def _fmt_pct_br(value: Decimal) -> str:
    text = format(value.quantize(Decimal("0.01")), "f")
    return text.replace(".", ",")


def _build_checklist_documental(acrescimo_org_pct: Decimal) -> list[str]:
    acrescimo_txt = _fmt_pct_br(acrescimo_org_pct)
    return [
        "Cadastro Nacional da Agricultura Familiar (CAF) ativa ou DAP válida (emitida via "
        "EMATER/ATER ou entidade habilitada — nunca informe o número neste aplicativo).",
        "Projeto de Venda de Gêneros Alimentícios da Agricultura Familiar para Alimentação "
        "Escolar assinado conforme o modelo oficial da chamada pública.",
        "Dispensa de registro sanitário para frutas, hortaliças, raízes e tubérculos in natura "
        "(Lei nº 15.226/2025), mantendo boas práticas de higiene e rastreabilidade.",
        "Para produtos processados ou de origem animal/bebidas, apresentar o registro sanitário "
        "aplicável (SIM, SIE, SIF ou SISBI) exigido no edital.",
        f"Para produção orgânica ou agroecológica (acréscimo de até +{acrescimo_txt}%), manter "
        "certificação oficial ou controle social em Organização de Controle Social (OCS).",
        "Declaração de que os gêneros alimentícios são produzidos pelo próprio agricultor ou "
        "pelo grupo/organização fornecedora.",
    ]


def _build_citacoes(params: StatutoryParams) -> list[LegalCitation]:
    p = params.pnae_paa
    return [
        LegalCitation(
            norma="Lei nº 11.947/2009 (alterada pela Lei nº 15.226/2025)",
            dispositivo="Art. 14",
            url_oficial=_URL_LEI_15226,
            resumo=(
                f"Eleva a cota mínima obrigatória do PNAE de "
                f"{_fmt_pct_br(p.pnae_cota_historica_pct)}% para "
                f"{_fmt_pct_br(p.pnae_cota_minima_pct)}% a partir de 01/01/2026 e simplifica "
                "requisitos sanitários para vegetais in natura."
            ),
            provisional=p.provisional,
        ),
        LegalCitation(
            norma="Resoluções CD/FNDE nº 4/2026 e nº 17/2026",
            dispositivo="Regulamento operacional PNAE",
            url_oficial=_URL_FNDE,
            resumo=(
                "Define regras de chamada pública, tetos individuais por CAF/entidade executora "
                "e critérios de preço referencial para alimentos orgânicos e agroecológicos."
            ),
            provisional=p.provisional,
        ),
        LegalCitation(
            norma="Lei nº 11.947/2009",
            dispositivo="Texto base do PNAE",
            url_oficial=_URL_LEI_11947,
            resumo=(
                "Institui o atendimento da alimentação escolar com apoio à agricultura familiar."
            ),
            provisional=False,
        ),
        LegalCitation(
            norma="Lei nº 14.628/2023",
            dispositivo="Programa de Aquisição de Alimentos (PAA)",
            url_oficial=_URL_LEI_14628,
            resumo=(
                "Disciplina a modalidade Compra com Doação Simultânea (CDS) e demais "
                "mecanismos de compra pública da agricultura familiar."
            ),
            provisional=p.provisional,
        ),
    ]


def simular_pnae_paa(
    payload: PnaePaaInput,
    *,
    version_or_date: str | date | None = None,
    pncp_local_dir: Path | None = None,
) -> PnaePaaResult:
    """Calcula cota PNAE 45%, teto de venda, preço orgânico, PAA CDS e editais PNCP offline."""
    target_version: str | date = (
        version_or_date if version_or_date is not None else payload.versao_normativa
    )
    params = load_params(target_version)
    p = params.pnae_paa

    alertas: list[str] = []

    if payload.perfil_fornecedor == "individual":
        n_agricultores = 1
        if payload.numero_agricultores_caf > 1:
            alertas.append(
                "Para perfil 'individual', foi considerado apenas 1 agricultor com CAF ativa "
                "no cálculo do teto PNAE."
            )
    else:
        n_agricultores = payload.numero_agricultores_caf

    evolucao_pp = p.pnae_cota_minima_pct - p.pnae_cota_historica_pct
    cota_minima_brl = quantize_brl(
        (payload.recurso_federal_entidade_anual * p.pnae_cota_minima_pct) / CEM
    )
    cota_historica_brl = quantize_brl(
        (payload.recurso_federal_entidade_anual * p.pnae_cota_historica_pct) / CEM
    )
    diferenca_evolucao_brl = cota_minima_brl - cota_historica_brl

    teto_ind = quantize_brl(p.pnae_teto_individual_anual)
    teto_venda_total = quantize_brl(
        teto_ind * Decimal(n_agricultores) * Decimal(payload.num_entidades_executoras)
    )

    preco_conv = quantize_brl(payload.preco_convencional_kg)
    if payload.producao_organica_agroecologica:
        fator_org = CEM + p.pnae_acrescimo_organicos_max_pct
        preco_max_kg = quantize_brl((preco_conv * fator_org) / CEM)
    else:
        preco_max_kg = preco_conv

    paa_teto_cds = quantize_brl(p.paa_teto_cds_individual_anual)

    alertas.append(
        f"Evolução legal PNAE: a Lei nº 15.226/2025 elevou a cota mínima obrigatória de "
        f"{_fmt_pct_br(p.pnae_cota_historica_pct)}% para {_fmt_pct_br(p.pnae_cota_minima_pct)}% "
        f"(+{_fmt_pct_br(evolucao_pp)} p.p.) a partir de 01/01/2026."
    )
    if payload.perfil_fornecedor == "grupo_formal":
        alertas.append(
            "Grupo formal (cooperativa/associação): verifique eventual limite organizacional "
            "específico por DAP/CAF jurídica e entidade executora previsto nas Resoluções "
            "CD/FNDE nº 4/2026 e nº 17/2026."
        )
    if payload.producao_organica_agroecologica:
        alertas.append(
            f"Acréscimo de até +{_fmt_pct_br(p.pnae_acrescimo_organicos_max_pct)}% para orgânicos "
            "e agroecológicos exige comprovação formal (certificação ou OCS) no edital."
        )

    manifest, editais = query_pncp_rural(
        payload.uf,
        codigo_ibge=payload.codigo_ibge,
        local_dir=pncp_local_dir,
    )
    if manifest.status != "ok":
        pncp_msg = (
            "Radar PNCP rural aguardando coleta inicial da API pública oficial. "
            "Consulte diretamente https://pncp.gov.br/ ou a secretaria de educação do município."
        )
    elif not editais:
        filtro_local = f" (IBGE {payload.codigo_ibge})" if payload.codigo_ibge else ""
        pncp_msg = (
            f"Snapshot PNCP atualizado em {manifest.gerado_em}: nenhum edital aberto "
            f"encontrado para {payload.uf}{filtro_local} com filtro PNAE/PAA."
        )
    else:
        pncp_msg = (
            f"{len(editais)} edital(is) aberto(s) encontrado(s) no snapshot PNCP "
            f"de {manifest.gerado_em} para {payload.uf}."
        )

    pncp_total_uf = manifest.shards[payload.uf].count if payload.uf in manifest.shards else 0

    return PnaePaaResult(
        versao_parametros=params.meta.version,
        provisional=p.provisional,
        perfil_fornecedor=payload.perfil_fornecedor,
        numero_agricultores_considerado=n_agricultores,
        num_entidades_executoras=payload.num_entidades_executoras,
        uf=payload.uf,
        codigo_ibge=payload.codigo_ibge,
        pnae_cota_minima_pct=p.pnae_cota_minima_pct,
        pnae_cota_historica_pct=p.pnae_cota_historica_pct,
        pnae_evolucao_pp=evolucao_pp,
        pnae_cota_minima_brl=cota_minima_brl,
        pnae_cota_historica_brl=cota_historica_brl,
        pnae_diferenca_evolucao_brl=diferenca_evolucao_brl,
        pnae_teto_individual_por_entidade_brl=teto_ind,
        pnae_teto_venda_total_brl=teto_venda_total,
        producao_organica_agroecologica=payload.producao_organica_agroecologica,
        pnae_acrescimo_organicos_max_pct=p.pnae_acrescimo_organicos_max_pct,
        preco_convencional_kg_brl=preco_conv,
        preco_max_referencial_kg_brl=preco_max_kg,
        paa_teto_cds_individual_anual_brl=paa_teto_cds,
        cross_link_direitos_br=CROSS_LINK_DIREITOS_BR_PAA,
        checklist_documental=_build_checklist_documental(p.pnae_acrescimo_organicos_max_pct),
        pncp_status=manifest.status,
        pncp_gerado_em=manifest.gerado_em,
        pncp_status_mensagem=pncp_msg,
        pncp_total_uf=pncp_total_uf,
        editais_pncp=editais,
        alertas=alertas,
        citacoes=_build_citacoes(params),
        aviso_legal=AVISO_LEGAL_CAMPO,
    )


__all__ = ["simular_pnae_paa"]
