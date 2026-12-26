"""Motores determinísticos de regras do campo-br."""

from __future__ import annotations

from campo_br.rules.calendario_campo import (
    DTSTAMP_FIXO,
    build_ics_content,
    gerar_calendario_campo,
)
from campo_br.rules.campo_util import calcular_campo_util
from campo_br.rules.contratos_agrarios import analisar_contrato_agrario
from campo_br.rules.credito_safra import (
    calcular_credito_safra,
    simular_cronograma_amortizacao,
)
from campo_br.rules.delta_t_clima import (
    calcular_delta_t_clima,
    classificar_serie_delta_t,
    consultar_previsao_delta_t_online,
)
from campo_br.rules.energia_irrigacao import calcular_energia_irrigacao
from campo_br.rules.funrural import calcular_funrural
from campo_br.rules.irpf_lcdpr import calcular_irpf_anual, calcular_irpf_lcdpr
from campo_br.rules.pecuaria import calcular_pecuaria
from campo_br.rules.pf_vs_pj_rural import comparar_pf_vs_pj_rural
from campo_br.rules.pgpm_pgpaf import (
    listar_produtos_pgpaf,
    listar_produtos_pgpm,
    simular_pgpm_pgpaf,
)
from campo_br.rules.raio_x import SAFE_DEEPLINK_KEYS, calcular_raio_x
from campo_br.rules.reforma_rural import calcular_reforma_rural
from campo_br.rules.renegociacao_credito import avaliar_renegociacao_credito
from campo_br.rules.romaneio_graos import conferir_romaneio_graos
from campo_br.rules.segurado_especial import avaliar_segurado_especial
from campo_br.rules.terra_itr import calcular_terra_itr
from campo_br.rules.trabalho_rural import calcular_trabalho_rural
from campo_br.rules.zarc import (
    consultar_zarc,
    descrever_decendio,
    gerar_deeplink_atlas_risco,
    listar_culturas_municipio,
    obter_guia_solos_ad,
    resumo_manifesto_zarc,
)

__all__ = [
    "DTSTAMP_FIXO",
    "SAFE_DEEPLINK_KEYS",
    "analisar_contrato_agrario",
    "avaliar_renegociacao_credito",
    "avaliar_segurado_especial",
    "build_ics_content",
    "calcular_campo_util",
    "calcular_credito_safra",
    "calcular_delta_t_clima",
    "calcular_energia_irrigacao",
    "calcular_funrural",
    "calcular_irpf_anual",
    "calcular_irpf_lcdpr",
    "calcular_pecuaria",
    "calcular_raio_x",
    "calcular_reforma_rural",
    "calcular_terra_itr",
    "calcular_trabalho_rural",
    "classificar_serie_delta_t",
    "comparar_pf_vs_pj_rural",
    "conferir_romaneio_graos",
    "consultar_previsao_delta_t_online",
    "consultar_zarc",
    "descrever_decendio",
    "gerar_calendario_campo",
    "gerar_deeplink_atlas_risco",
    "listar_culturas_municipio",
    "listar_produtos_pgpaf",
    "listar_produtos_pgpm",
    "obter_guia_solos_ad",
    "resumo_manifesto_zarc",
    "simular_cronograma_amortizacao",
    "simular_pgpm_pgpaf",
]
