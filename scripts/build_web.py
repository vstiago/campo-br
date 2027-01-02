"""Constrói páginas SEO estáticas, cartões OG (1200x630), sitemap, 404, robots e llms.txt."""

from __future__ import annotations

import argparse
import html as html_lib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from ecobr_kit.audit import WebAuditConfig, audit_web_dir
from ecobr_kit.og_cards import OgCardSpec, inspect_png_dimensions, render_og_card_png
from ecobr_kit.site_builder import (
    DataStageMapping,
    RouteSeoMeta,
    render_robots_txt,
    rewrite_seo_head,
    stage_data_files,
)
from ecobr_kit.web_builder import (
    NotFoundLink,
    NotFoundPageConfig,
    SitemapEntry,
    check_balanced_tags,
    render_404_html,
    render_sitemap_xml,
    replace_element_inner_html,
    rewrite_relative_asset_urls,
)

from campo_br import __version__

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"
PKG_DATA_DIR = ROOT / "src" / "campo_br" / "data"
OG_DIR = WEB_DIR / "og"

STAGED_WEB_DATA_MAPPINGS: tuple[DataStageMapping, ...] = (
    DataStageMapping(
        PKG_DATA_DIR / "municipios-agro.json.gz",
        WEB_DIR / "data" / "municipios-agro.json.gz",
    ),
    DataStageMapping(
        PKG_DATA_DIR / "municipios-manifest.json",
        WEB_DIR / "data" / "municipios-manifest.json",
    ),
    DataStageMapping(
        PKG_DATA_DIR / "cultivares-resumo.json.gz",
        WEB_DIR / "data" / "cultivares" / "cultivares-resumo.json.gz",
    ),
    DataStageMapping(
        PKG_DATA_DIR / "cultivares-manifest.json",
        WEB_DIR / "data" / "cultivares" / "cultivares-manifest.json",
    ),
    DataStageMapping(
        PKG_DATA_DIR / "sisser-resumo.json.gz",
        WEB_DIR / "data" / "sisser" / "sisser-resumo.json.gz",
    ),
    DataStageMapping(
        PKG_DATA_DIR / "sisser-manifest.json",
        WEB_DIR / "data" / "sisser" / "sisser-manifest.json",
    ),
    DataStageMapping(
        PKG_DATA_DIR / "sicor-resumo.json.gz",
        WEB_DIR / "data" / "sicor" / "sicor-resumo.json.gz",
    ),
    DataStageMapping(
        PKG_DATA_DIR / "sicor-manifest.json",
        WEB_DIR / "data" / "sicor" / "sicor-manifest.json",
    ),
    DataStageMapping(
        PKG_DATA_DIR / "vtn-referencia.json.gz",
        WEB_DIR / "data" / "vtn" / "vtn-referencia.json.gz",
    ),
    DataStageMapping(
        PKG_DATA_DIR / "vtn-manifest.json",
        WEB_DIR / "data" / "vtn" / "vtn-manifest.json",
    ),
    DataStageMapping(
        PKG_DATA_DIR / "pncp-manifest.json",
        WEB_DIR / "data" / "pncp" / "pncp-manifest.json",
    ),
    DataStageMapping(
        PKG_DATA_DIR / "zarc-manifest.json",
        WEB_DIR / "data" / "zarc" / "zarc-manifest.json",
    ),
)


def stage_web_data(*, check: bool = False) -> list[Path]:
    """Copia (ou valida) as 12 cópias canônicas de ``src/campo_br/data/`` em ``web/data/``."""
    return stage_data_files(STAGED_WEB_DATA_MAPPINGS, check=check)


BASE_URL: Final[str] = "https://vstiago.github.io/campo-br"
SITEMAP_LASTMOD: Final[str] = "2026-12-28"
CSP_CONTENT: Final[str] = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "font-src 'self'; img-src 'self' data:; connect-src 'self' https://api.open-meteo.com; "
    "base-uri 'self'; form-action 'self'"
)

ACCENT_HEX: Final[str] = "#8a5a12"
ACCENT_SOFT_HEX: Final[str] = "#fbf3e4"
ACCENT_INK_HEX: Final[str] = "#5c3b09"


@dataclass(frozen=True, slots=True)
class RouteSpec:
    slug: str
    short_title: str
    category: str
    title: str
    description: str
    hero_title: str
    hero_description: str
    pills: tuple[str, ...]
    legal_summary: str
    faqs: tuple[tuple[str, str], ...]


ROUTES: Final[tuple[RouteSpec, ...]] = (
    RouteSpec(
        slug="raio-x",
        short_title="Raio-X do Produtor Rural 60s",
        category="Diagnóstico Integrado",
        title="Raio-X do Produtor Rural em 60s — campo-br",
        description=(
            "Diagnóstico gratuito, offline e sem cadastro integrando módulos fiscais, "
            "FUNRURAL 2027, Reforma Tributária (LC 214), Plano Safra 2026/27 e risco climático."
        ),
        hero_title="Raio-X completo da propriedade rural em 60 segundos",
        hero_description=(
            "Consolida os 5 motores do campo-br com alertas priorizados por prazo e severidade, "
            "trilha adaptativa (Familiar, Médio/Empresarial ou Técnico) e link seguro #s=."
        ),
        pills=("5 Módulos Integrados", "Trilha Adaptativa", "Link Seguro #s="),
        legal_summary=(
            "Lei nº 9.393/1996, Lei nº 12.651/2012, LC nº 214/2025, LC nº 224/2025, "
            "LC nº 239/2026 e Resoluções CMN nº 5.314/5.315/5.324/2026."
        ),
        faqs=(
            (
                "Como funciona a trilha adaptativa no Raio-X?",
                "O motor analisa área em módulos fiscais, receita bruta anual e perfil jurídico "
                "para sugerir a trilha Familiar (PRONAF) ou Médio/Empresarial.",
            ),
            (
                "O link de compartilhamento #s= expõe meus dados pessoais?",
                "Não. Ele armazena apenas o código IBGE do município e parâmetros numéricos "
                "anônimos no fragmento local da URL, nunca enviados ao servidor.",
            ),
        ),
    ),
    RouteSpec(
        slug="zarc",
        short_title="ZARC 2026/27 & Risco Climático",
        category="Agronomia & Clima",
        title="ZARC 2026/2027, Solos AD1-AD6 e Risco Climático — campo-br",
        description=(
            "Consulte offline os 36 decêndios do ZARC 2026/27 por município, cultura e solo "
            "(AD1-AD6), histórico S2iD/DOU de estiagem e projeções AdaptaBrasil 2030/2050."
        ),
        hero_title="ZARC 2026/2027 e histórico climático municipal",
        hero_description=(
            "Janelas de plantio de 36 decêndios (riscos 20%, 30% e 40%), guia educativo "
            "de solos AD1-AD6 e decretos S2iD/DOU de estiagem e excesso hídrico."
        ),
        pills=("27 Shards SHA-256", "36 Decêndios", "Solos AD1-AD6"),
        legal_summary=(
            "Dados Abertos MAPA (Tábua de Risco ZARC, CC-BY), IN SPA/MAPA nº 1/2022 "
            "e histórico S2iD/DOU + AdaptaBrasil (via atlas-risco-br)."
        ),
        faqs=(
            (
                "O guia de solos AD1-AD6 substitui análise de laboratório?",
                "Não. O enquadramento técnico oficial no ZARC exige análise granulométrica "
                "laboratorial e orientação de engenheiro agrônomo.",
            ),
            (
                "Por que o shard do meu estado só baixa na primeira consulta?",
                "Para manter o primeiro acesso ultraleve, cada shard estadual (zarc-UF.json.gz) "
                "é baixado sob demanda, conferido via SHA-256 e salvo em cache offline.",
            ),
        ),
    ),
    RouteSpec(
        slug="funrural",
        short_title="FUNRURAL 2027 (Comercialização x Folha)",
        category="Tributação Rural",
        title="FUNRURAL 2027: Comercialização vs. Folha — campo-br",
        description=(
            "Compare comercialização e folha no ano híbrido 2027 (LC 224 jan-fev e LC 239 "
            "mar-dez provisório), manutenção do SENAR e prazo irretratável até 19/02/2027."
        ),
        hero_title="FUNRURAL 2027 — Comparador anual irretratável",
        hero_description=(
            "Avalie PF contribuinte individual, PJ rural e Segurado Especial com ponderação "
            "sazonal, SENAR mantido sobre a comercialização e ponto de equilíbrio da folha."
        ),
        pills=("Ano Híbrido 2027", "Prazo 19/02/2027", "SENAR Mantido"),
        legal_summary=(
            "Lei nº 8.212/1991, Lei nº 8.870/1994, Lei nº 9.528/1997, Lei nº 13.606/2018, "
            "LC nº 224/2025, IN RFB nº 2.321/2026 e LC nº 239/2026 (provisória)."
        ),
        faqs=(
            (
                "O Segurado Especial pode optar pela folha de pagamento?",
                "Não. O Segurado Especial recolhe exclusivamente sobre a comercialização "
                "(1,50% fixo) e não possui opção pela folha.",
            ),
            (
                "Na opção pela folha, deixo de pagar o SENAR?",
                "Não. Tanto na PF quanto na PJ rural, a opção anual irretratável substitui "
                "apenas Previdência + RAT; o SENAR permanece sobre a comercialização.",
            ),
        ),
    ),
    RouteSpec(
        slug="reforma-rural",
        short_title="Reforma Tributária Rural (LC 214/2025)",
        category="Reforma 2027",
        title="Reforma Tributária no Campo (LC nº 214/2025) — campo-br",
        description=(
            "Simule o corte de R$ 3,6 milhões/ano, dispensa de CNPJ técnico PF até 2028, "
            "adiamento STF 2027 e crédito presumido CP = VO x C / (1 + C)."
        ),
        hero_title="Reforma Tributária 2027 no Campo (IBS / CBS)",
        hero_description=(
            "Verifique enquadramento no art. 164 da LC nº 214/2025, crédito presumido "
            "do comprador PJ (art. 168) e simulador de opção voluntária pelo regime regular."
        ),
        pills=("Corte R$ 3,6M/ano", "Crédito Presumido", "Acordo STF Prov."),
        legal_summary=(
            "EC nº 132/2023, LC nº 214/2025 (arts. 164-168), Decreto nº 12.955/2026, "
            "Res. Senado nº 61/2026 e Acordo STF de 21/12/2026 (provisório)."
        ),
        faqs=(
            (
                "Qual é a fórmula exata do crédito presumido do comprador PJ?",
                "Pelo art. 168 da LC nº 214/2025, CP = VO x C / (1 + C), calculado sem "
                "arredondamento intermediário e arredondado apenas no resultado em reais.",
            ),
            (
                "PF abaixo de R$ 3,6 milhões precisa de CNPJ técnico em 2027?",
                "Não, caso permaneça fora do regime regular. A dispensa do CNPJ técnico "
                "para PF não contribuinte vai até 31/12/2028.",
            ),
        ),
    ),
    RouteSpec(
        slug="credito-safra",
        short_title="Plano Safra 2026/27 & PROAGRO",
        category="Crédito & Seguro",
        title="Plano Safra 2026/27, SAC/Price e PROAGRO — campo-br",
        description=(
            "Enquadramento PRONAF/PRONAMP/Empresarial, descontos sustentáveis, simulador "
            "SAC e Price com carência, histórico SISSER/PSR e checklist PROAGRO."
        ),
        hero_title="Plano Safra 2026/2027, SAC/Price e PROAGRO",
        hero_description=(
            "Simulação exata com juros compostos equivalentes em BigInt, carência (pagar ou "
            "capitalizar), descontos de CAR validado e práticas sustentáveis."
        ),
        pills=("PRONAF / PRONAMP", "SAC & Price Exato", "PROAGRO & SISSER"),
        legal_summary=(
            "Lei nº 11.326/2006, Res. CMN nº 5.314/5.315/5.324/2026 e Decreto nº 12.889/2026."
        ),
        faqs=(
            (
                "Qual a diferença entre pagar ou capitalizar juros na carência?",
                "Ao pagar juros na carência, o saldo devedor permanece constante até o início "
                "da amortização. Ao capitalizar, os juros são incorporados ao saldo devedor.",
            ),
            (
                "O CAR validado reduz a taxa de juros do Plano Safra?",
                "Sim, linhas elegíveis preveem redutor adicional de 0,5 ponto percentual para "
                "imóveis com CAR analisado e práticas sustentáveis comprovadas.",
            ),
        ),
    ),
    RouteSpec(
        slug="garantia-safra",
        short_title="Garantia-Safra (Gatilho 40%)",
        category="Crédito & Seguro",
        title="Garantia-Safra 2026/27: Semiárido e Gatilho 40% — campo-br",
        description=(
            "Verifique elegibilidade no Semiárido/SUDENE e Amazonas (AM), área plantada "
            "(0,6 a 5,0 ha), teto de 1,5 salário mínimo sem aposentadoria rural e gatilho de 40%."
        ),
        hero_title="Garantia-Safra 2026/2027 (Gatilho de Perda 40%)",
        hero_description=(
            "Confira todos os critérios individuais do Garantia-Safra offline, incluindo "
            "exclusão da aposentadoria rural e gatilho reduzido pela Lei nº 15.236/2025."
        ),
        pills=("Lei nº 15.236/2025", "Gatilho 40%", "SUDENE & Amazonas"),
        legal_summary=(
            "Lei nº 10.420/2002, Lei nº 15.236/2025 (gatilho de perda de 40%) e "
            "Decreto nº 12.889/2026."
        ),
        faqs=(
            (
                "Qual é o gatilho de perda do Garantia-Safra 2026/27?",
                "A Lei nº 15.236/2025 reduziu o gatilho municipal de perda de 50% para 40%, "
                "mantendo área plantada de 0,6 a 5,0 ha e imóvel até 4 módulos fiscais.",
            ),
            (
                "A aposentadoria rural entra no limite de renda do Garantia-Safra?",
                "Não. O teto de 1,5 salário mínimo mensal exclui a aposentadoria rural "
                "da renda familiar considerada.",
            ),
        ),
    ),
    RouteSpec(
        slug="terra-itr",
        short_title="Terra, ITR, Módulos Fiscais & Reserva Legal",
        category="Fundiário & Ambiental",
        title="ITR, Módulos Fiscais e Reserva Legal (CAR) — campo-br",
        description=(
            "Converta hectares em módulos fiscais nos 5.573 municípios IBGE, verifique "
            "imunidade de pequena gleba (30/50/100 ha), Reserva Legal e matriz 6x5 do ITR."
        ),
        hero_title="Terra, ITR, Módulos Fiscais e Código Florestal",
        hero_description=(
            "Cálculo exato de porte fundiário, VTNt, Grau de Utilização, imposto mínimo "
            "de R$ 10,00 e elegibilidade ao art. 67 do Código Florestal (≤ 4 MF)."
        ),
        pills=("5.573 Municípios", "Matriz ITR 6x5", "Art. 67 RL"),
        legal_summary=(
            "CF/1988 art. 153 § 4º II, Lei nº 9.393/1996, Lei nº 4.504/1964, "
            "Lei nº 8.629/1993 e Lei nº 12.651/2012 (arts. 12 e 67)."
        ),
        faqs=(
            (
                "Quando a pequena gleba rural é imune ao ITR?",
                "Quando o imóvel respeita o limite regional (30, 50 ou 100 ha), é explorado "
                "pelo proprietário ou família e o titular não possui outro imóvel rural.",
            ),
            (
                "Como funciona a consolidação do art. 67 do Código Florestal?",
                "Imóveis com até 4 módulos fiscais em 22/07/2008 podem constituir a Reserva "
                "Legal com a vegetação nativa existente naquela data.",
            ),
        ),
    ),
    RouteSpec(
        slug="irpf-lcdpr",
        short_title="IRPF Rural (Real x 20%) & LCDPR",
        category="Imposto de Renda Rural",
        title="IRPF Rural (Real vs. 20%) e Limite LCDPR — campo-br",
        description=(
            "Compare Resultado Real (sem trava de 30% no prejuízo) e Arbitramento de 20%, "
            "simule a redução da Lei nº 15.270/2025 e cheque o limite de R$ 4,8M do LCDPR."
        ),
        hero_title="IRPF Atividade Rural: Resultado Real vs. Arbitramento 20%",
        hero_description=(
            "Apuração exata em parceria/condomínio sem arredondamento intermediário, "
            "checklist do livro-caixa rural (IN SRF nº 83/2001) e checagem do LCDPR."
        ),
        pills=("Real x 20%", "Lei 15.270/2025", "Limite LCDPR R$ 4,8M"),
        legal_summary=(
            "Lei nº 8.023/1990 (arts. 4º, 5º e 14), Lei nº 9.250/1995 (arts. 11-A e 18), "
            "Lei nº 15.270/2025, IN SRF nº 83/2001 e IN RFB nº 1.848/2018 e nº 1.903/2019."
        ),
        faqs=(
            (
                "Existe trava de 30% para compensar prejuízo rural na pessoa física?",
                "Não. Na atividade rural PF (Lei nº 8.023/1990), o prejuízo fiscal acumulado "
                "pode ser compensado até 100% do resultado positivo no regime do resultado real.",
            ),
            (
                "No arbitramento de 20%, posso compensar prejuízos anteriores?",
                "Não. Quem opta pelo arbitramento de 20% (Lei nº 9.250/1995, art. 18) não "
                "pode compensar prejuízos de anos anteriores nem apura prejuízo para o futuro.",
            ),
        ),
    ),
    RouteSpec(
        slug="calendario-campo",
        short_title="Calendário Rural Offline (.ics)",
        category="Prazos & Agenda",
        title="Calendário Rural 2026/2027 (.ics RFC 5545) — campo-br",
        description=(
            "Gere offline seu arquivo .ics compatível com Google/Apple/Outlook contendo "
            "FUNRURAL, CBS/CNPJ técnico (provisório), IRPF/LCDPR, Plano Safra, DITR e eSocial."
        ),
        hero_title="Calendário Rural Offline com Exportação .ics",
        hero_description=(
            "Monte sua agenda fiscal e agrícola personalizada por perfil e UF, com alarmes "
            "de antecedência e download direto no aparelho, sem cadastro."
        ),
        pills=("RFC 5545 .ics", "Alarmes VALARM", "100% Offline"),
        legal_summary=(
            "Lei nº 13.606/2018, IN RFB nº 2.110/2022, LC nº 214/2025 (acordo STF provisório), "
            "IN RFB DITR anual, IN RFB nº 1.848/2018 (LCDPR) e Lei nº 15.236/2025."
        ),
        faqs=(
            (
                "O arquivo .ics contém dados pessoais ou da minha propriedade?",
                "Não. Ele é gerado inteiramente no seu navegador usando apenas ano, perfil "
                "genérico, UF e flags booleanas, sem CPF, CNPJ, CAR, CCIR ou nome.",
            ),
            (
                "Como importar o calendário no celular ou computador?",
                "Baixe o arquivo .ics gerado e abra-o no Google Agenda, Apple Calendário "
                "ou Outlook; todos os eventos e alarmes serão adicionados automaticamente.",
            ),
        ),
    ),
    RouteSpec(
        slug="segurado-especial",
        short_title="Segurado Especial & Aposentadoria Rural",
        category="Previdência Rural",
        title="Segurado Especial e Aposentadoria por Idade Rural — campo-br",
        description=(
            "Verifique enquadramento exato até 4 módulos fiscais, limite de 120 pessoas-dia "
            "eventuais e 120 dias urbanos, riscos de descaracterização e aposentadoria rural."
        ),
        hero_title="Segurado Especial e aposentadoria por idade rural",
        hero_description=(
            "Conferência exata sem arredondamento do limite de 4 módulos fiscais nos 5.573 "
            "municípios IBGE, requisitos 60H/55M + 15 anos e lista educativa de provas."
        ),
        pills=("Limite Exato 4 MF", "60H / 55M · 15 Anos", "120 Dias / Ano"),
        legal_summary=(
            "Lei nº 8.213/1991 (art. 11, VII, §§ 7º, 8º, 9º e 14; art. 39, I; art. 48, § 1º), "
            "Decreto nº 3.048/1999 (art. 9º, VII) e Lei nº 13.846/2019."
        ),
        faqs=(
            (
                "Qual é o limite de auxílio eventual e atividade urbana para Segurado Especial?",
                "Até 120 pessoas-dia por ano civil de auxílio eventual de terceiros e até "
                "120 dias por ano civil de atividade urbana remunerada.",
            ),
            (
                "O simulador avalia aposentadoria híbrida ou regras gerais do INSS?",
                "Não. Ele avalia apenas as regras específicas do Segurado Especial rural; "
                "para simulações gerais do INSS, acesse o direitos-br.",
            ),
        ),
    ),
    RouteSpec(
        slug="trabalho-rural",
        short_title="Trabalho Rural (Noturno & Safra)",
        category="Trabalhista Rural",
        title="Trabalho Rural: Adicional Noturno e Safra — campo-br",
        description=(
            "Calcule adicional noturno rural de 25% (hora cheia 60 min), tetos de moradia "
            "(20%) e alimentação (25%) sobre o salário mínimo e verbas de contrato de safra."
        ),
        hero_title="Trabalho Rural: adicional noturno, descontos e contrato de safra",
        hero_description=(
            "Janelas da lavoura (21h-05h) e pecuária (20h-04h), descontos in natura sobre "
            "o salário mínimo vigente e estimativa exata de FGTS 8%, 13º e férias + 1/3."
        ),
        pills=("Adicional 25% · 60 min", "Teto SM 20% / 25%", "FGTS 8% Safra"),
        legal_summary=(
            "Lei nº 5.889/1973 (arts. 7º, 9º e 14), Decreto nº 10.854/2021, "
            "CF/1988 (art. 7º, III), Lei nº 8.036/1990 e CLT (art. 479)."
        ),
        faqs=(
            (
                "Os descontos de moradia e alimentação incidem sobre o salário contratual?",
                "Não. Conforme o art. 9º da Lei nº 5.889/1973, os limites de 20% (moradia) "
                "e 25% (alimentação) incidem sempre sobre o salário mínimo vigente.",
            ),
            (
                "No término normal do contrato de safra há multa de 40% do FGTS?",
                "Não. A multa de 40% e o aviso prévio não se aplicam ao término normal da "
                "safra; rescisão antecipada sem justa causa segue o art. 479 da CLT.",
            ),
        ),
    ),
    RouteSpec(
        slug="compras-publicas",
        short_title="Compras Públicas (PNAE 45% & PAA)",
        category="Mercado Rural",
        title="PNAE 45% (Lei 15.226/25), PAA & Radar PNCP Rural — campo-br",
        description=(
            "Simule a nova cota mínima de 45% do PNAE, tetos por CAF e entidade executora, "
            "acréscimo de até 30% para orgânicos, referência PAA CDS e editais abertos no PNCP."
        ),
        hero_title="Compras Públicas da Agricultura Familiar: PNAE 45%, PAA e PNCP",
        hero_description=(
            "Calcule a evolução legal da cota do PNAE de 30% para 45% (Lei nº 15.226/2025), "
            "tetos de venda por perfil e consulte chamadas públicas anônimas do PNCP."
        ),
        pills=("Cota PNAE 45%", "Orgânicos +30%", "Radar PNCP Rural"),
        legal_summary=(
            "Lei nº 11.947/2009 (alterada pela Lei nº 15.226/2025), "
            "Resoluções CD/FNDE nº 4/2026 e nº 17/2026 e Lei nº 14.628/2023 (PAA)."
        ),
        faqs=(
            (
                "A cota mínima do PNAE ainda é de 30%?",
                "Não. A partir de 01/01/2026, a Lei nº 15.226/2025 elevou a cota mínima "
                "obrigatória de compras da agricultura familiar de 30% para 45%.",
            ),
            (
                "Frutas e hortaliças in natura precisam de registro sanitário?",
                "Conforme a Lei nº 15.226/2025, frutas, hortaliças, raízes e tubérculos "
                "in natura têm dispensa de registro sanitário, mantidas as boas práticas.",
            ),
        ),
    ),
    RouteSpec(
        slug="pgpm-pgpaf",
        short_title="PGPAF & PGPM (Desconto Pronaf e Preço Mínimo)",
        category="Preços & Crédito Rural",
        title="PGPAF (Portaria 380/2026) e Preço Mínimo PGPM — campo-br",
        description=(
            "Simule o desconto PGPAF no Pronaf (tetos R$ 5.000,00 custeio e R$ 2.000,00 "
            "investimento, cesta de 4 produtos) e compare seu preço com o mínimo oficial da PGPM."
        ),
        hero_title="Simulador PGPAF e Comparador de Preço Mínimo PGPM",
        hero_description=(
            "Consulte os percentuais oficiais da Portaria SAF/MDA nº 380/2026 (vigência "
            "10/12/2026 a 09/01/2027) e os preços mínimos das Portarias MAPA nº 934/2026 e "
            "nº 895/2026 diretamente no aparelho, sem cadastro."
        ),
        pills=("Portaria 380/2026", "Teto R$ 5k / R$ 2k", "PGPM MAPA 934/895"),
        legal_summary=(
            "Lei nº 11.326/2006 (art. 3º, § 3º), Decreto nº 5.996/2006, MCR 10-15, "
            "Resolução CMN nº 5.312/2026, Portaria SAF/MDA nº 380/2026, Decreto-Lei nº 79/1966 "
            "e Portarias MAPA nº 934/2026 e nº 895/2026."
        ),
        faqs=(
            (
                "Qual é o limite anual de desconto do PGPAF?",
                "Por agricultor(a), por instituição financeira e por ano civil: até R$ 5.000,00 "
                "no custeio e até R$ 2.000,00 no investimento (orientação oficial do MDA).",
            ),
            (
                "Em que ordem os descontos são abatidos da parcela?",
                "Primeiro descontam-se o Proagro Mais e eventual bônus de adimplência da parcela; "
                "depois aplica-se o percentual do PGPAF sobre o saldo remanescente.",
            ),
        ),
    ),
    RouteSpec(
        slug="contratos-agrarios",
        short_title="Contratos Agrários (Arrendamento vs. Parceria)",
        category="Direito Agrário & IRPF",
        title="Arrendamento vs. Parceria Rural: Tetos e IRPF — campo-br",
        description=(
            "Valide tetos da parceria (20% a 75%) e arrendamento (15%/30%), prazos mínimos "
            "(3/5/7 anos), aviso de 6 meses (.ics), falsa parceria e IRPF rural anual."
        ),
        hero_title="Contratos Agrários: Arrendamento vs. Parceria Rural",
        hero_description=(
            "Confira tetos do Estatuto da Terra, lembrete de notificação com 6 meses de "
            "antecedência (.ics), alertas de falsa parceria e impacto no IRPF do proprietário."
        ),
        pills=("Tetos 20% a 75%", "Prazos 3/5/7 Anos", "Aviso 6 Meses .ics"),
        legal_summary=(
            "Lei nº 4.504/1964 (arts. 95 e 96, redação Lei nº 11.443/2007), "
            "Decreto nº 59.566/1966 (arts. 13, 17, 18 e 22), Lei nº 8.023/1990, "
            "IN SRF nº 83/2001 e Lei nº 5.889/1973."
        ),
        faqs=(
            (
                "O arrendamento rural pode ser fixado em sacas ou arrobas?",
                "Não. Pelo art. 18 do Decreto nº 59.566/1966, o preço do arrendamento deve "
                "ser fixado em dinheiro; cláusula em quantidade fixa de frutos é nula/vedada "
                "pelo STJ.",
            ),
            (
                "O que acontece se não houver notificação 6 meses antes do vencimento?",
                "O contrato de arrendamento ou parceria pode sofrer renovação compulsória "
                "automática por prazo igual, salvo notificação tempestiva de retomada ou "
                "preferência (Decreto nº 59.566/1966, art. 22).",
            ),
        ),
    ),
    RouteSpec(
        slug="pf-vs-pj-rural",
        short_title="PF vs. PJ Rural 2027",
        category="Tributação & Planejamento Rural",
        title="PF vs. PJ Rural 2027: Presumido e Real — campo-br",
        description=(
            "Compare carga tributária anual entre PF Rural (IRPF, FUNRURAL, IBS/CBS), PJ Lucro "
            "Presumido (LC 224/2025 > R$ 5M) e Lucro Real, com pró-labore e dividendos."
        ),
        hero_title="Comparador Integrado: PF Rural vs. PJ Rural 2027",
        hero_description=(
            "Simule lado a lado PF (melhor regime), PJ Lucro Presumido com majoração da "
            "LC nº 224/2025 e PJ Lucro Real Simplificado, com retenção de 10% sobre "
            "dividendos acima de R$ 50 mil/mês por sócio e projeção da PJ no regime regular "
            "de CBS/IBS (dispensa de CNPJ técnico da PF abaixo de R$ 3,6M, LC 214/2025, art. 164)."
        ),
        pills=("LC 224 (> R$ 5M)", "CBS/IBS 2027", "Dividendos 10%"),
        legal_summary=(
            "Lei nº 9.249/1995 (arts. 15 e 20), Lei nº 9.430/1996, LC nº 224/2025, "
            "LC nº 214/2025 (arts. 164-168), Lei nº 15.270/2025 (art. 6º-A da Lei nº "
            "9.250/1995), Lei nº 8.212/1991 e Lei nº 8.870/1994."
        ),
        faqs=(
            (
                "Quando incide o imposto de 10% sobre dividendos na PJ rural?",
                "Pela Lei nº 15.270/2025 (vigente desde 01/01/2026), se a distribuição mensal "
                "ao mesmo sócio superar R$ 50.000,00, o IRRF de 10% incide sobre o TOTAL "
                "distribuído naquele mês por sócio, e não apenas sobre o excedente.",
            ),
            (
                "A majoração da LC nº 224/2025 atinge toda a receita do Lucro Presumido?",
                "Não. O acréscimo de +10% no percentual de presunção (8,8% IRPJ e 13,2% CSLL) "
                "aplica-se apenas à parcela da receita bruta anual excedente a R$ 5.000.000,00. "
                "A medida também é objeto de judicialização em curso (TRF3/STF).",
            ),
        ),
    ),
    RouteSpec(
        slug="renegociacao-credito",
        short_title="Renegociação Rural (MCR 2-6-4)",
        category="Crédito & Defesa do Produtor",
        title="Renegociação de Crédito Rural (MCR 2-6-4 / STJ) — campo-br",
        description=(
            "Valide requisitos do MCR 2-6-4 e Súmula 298 STJ com histórico offline S2iD/DOU, "
            "simule cronograma SAC/Price alongado e confira o checklist pré-vencimento."
        ),
        hero_title="Renegociação & Alongamento de Crédito Rural (MCR 2-6-4)",
        hero_description=(
            "Confira as 3 hipóteses legais da Lei nº 4.829/1965, protocolo antes do "
            "vencimento, histórico climático municipal S2iD/DOU e novo cronograma "
            "SAC/Price exato — sem parecer jurídico nem garantia de deferimento automático."
        ),
        pills=("MCR 2-6-4", "Súmula 298 STJ", "S2iD/DOU Offline"),
        legal_summary=(
            "Lei nº 4.829/1965, MCR 2-6-4, Súmula 298 do STJ, Resolução CMN nº 5.315/2026, "
            "Lei nº 15.577/2026 (MP 1.376/2026) e Resolução CMN nº 5.360/2026."
        ),
        faqs=(
            (
                "Por que o protocolo deve ser feito antes do vencimento da parcela?",
                "O pedido formal escrito com número de protocolo ou AR antes do vencimento "
                "comprova tempestividade administrativa no MCR 2-6-4 e evita que a operação "
                "entre em mora antes da análise técnica pela instituição financeira.",
            ),
            (
                "O histórico municipal S2iD/DOU dispensa o laudo agronômico?",
                "Não. Decretos municipais de estiagem/seca ou excesso hídrico reforçam o "
                "contexto documental, mas o laudo agronômico individualizado da lavoura "
                "com ART continua indispensável para comprovar a perda na propriedade.",
            ),
        ),
    ),
    RouteSpec(
        slug="romaneio-graos",
        short_title="Conferência de Romaneio & Desconto de Grãos",
        category="Comercialização & Armazenagem",
        title="Romaneio e Desconto de Grãos (Umidade e Impureza) — campo-br",
        description=(
            "Confira na balança descontos de umidade, impureza, avariados e quebra técnica "
            "em soja, milho, arroz, feijão e trigo, comparando cascata vs. soma linear."
        ),
        hero_title="Conferência de Romaneio & Desconto de Grãos",
        hero_description=(
            "Aplique a fórmula física oficial de umidade (Ui - Uf) / (100 - Uf), compare "
            "o método sequencial (cascata) contra a soma linear e aponte divergências "
            "direto no celular, 100% offline e sem cadastro."
        ),
        pills=("Lei nº 9.972/2000", "Cascata vs. Linear", "5 Grãos MAPA"),
        legal_summary=(
            "Lei nº 9.972/2000, IN MAPA nº 11/2007 (alt. IN nº 37/2007 — Soja), "
            "IN MAPA nº 60/2011 (Milho), IN MAPA nº 6/2009 (Arroz), "
            "IN MAPA nº 12/2008 (Feijão) e IN MAPA nº 38/2010 (Trigo)."
        ),
        faqs=(
            (
                "Por que o desconto em cascata é diferente da soma linear?",
                "No desconto em cascata, cada etapa incide sobre o peso já descontado pela "
                "etapa anterior, refletindo a perda física real de massa. A soma linear aplica "
                "todas as taxas sobre o peso bruto da carga, tendendo a descontar mais peso.",
            ),
            (
                "Este cálculo substitui o laudo de classificação do armazém?",
                "Não. Trata-se de conferência educativa e rápida. A classificação oficial "
                "depende de amostragem representativa e laudo emitido por entidade credenciada "
                "no MAPA (Lei nº 9.972/2000), com pesagem aferida pelo INMETRO.",
            ),
        ),
    ),
    RouteSpec(
        slug="pecuaria",
        short_title="Lotação de Pastagem (UA/ha) & ITR",
        category="Pecuária & Fundiário",
        title="Lotação de Pastagem (UA/ha) e ITR (IN SRF 256) — campo-br",
        description=(
            "Calcule lotação em UA/ha (Embrapa, 450 kg) vs. cabeças ajustadas do ITR "
            "(IN SRF 256/2002), dispensa regional (1.000/500/200 ha) e impacto no GU e alíquota."
        ),
        hero_title="Lotação de Pastagem (UA/ha) e Índice do ITR",
        hero_description=(
            "Compare manejo de pastagem (UA Embrapa) e cálculo fiscal da DITR (cabeças "
            "ajustadas 1,00 / 0,25) e simule eventual queda de faixa do Grau de Utilização (GU)."
        ),
        pills=("IN SRF nº 256/2002", "UA vs. Cab. Ajust.", "Dispensa Regional"),
        legal_summary=(
            "Lei nº 9.393/1996 (art. 10, § 1º, V, b e Anexo), IN SRF nº 256/2002 (Anexo I), "
            "Manual DITR 2026 da Receita Federal e referenciais Embrapa."
        ),
        faqs=(
            (
                "Qual é a diferença entre UA e cabeças ajustadas no ITR?",
                "No manejo zootécnico (Embrapa), 1 UA equivale a 450 kg de peso vivo e varia "
                "por categoria (bezerro, novilho, vaca, touro). Na DITR/ITR (IN SRF nº 256/2002), "
                "o cálculo usa cabeças ajustadas: grande porte = 1,00 e médio porte = 0,25 (4:1).",
            ),
            (
                "Quando o imóvel é dispensado do índice de lotação mínima no ITR?",
                "Imóveis com área total inferior a 1.000 ha (Amazônia Ocidental/Pantanal), "
                "500 ha (Amazônia Oriental/Polígono das Secas) ou 200 ha (demais municípios) "
                "têm a pastagem declarada aceita integralmente sem corte pelo índice.",
            ),
        ),
    ),
    RouteSpec(
        slug="boi-gordo",
        short_title="Boi Gordo — Arrobas & Margem",
        category="Pecuária & Corte",
        title="Boi Gordo: Arrobas, Carcaça e Margem do Lote — campo-br",
        description=(
            "Calcule arrobas líquidas por cabeça e por lote (1 @ = 15 kg de carcaça), "
            "quebra de transporte, receita bruta, margem do lote e produtividade por hectare."
        ),
        hero_title="Boi Gordo — Arrobas, Carcaça & Margem do Lote",
        hero_description=(
            "Simulação rápida e exata direto no celular: peso vivo pós-quebra, rendimento "
            "de carcaça, arrobas líquidas, receita bruta e margem por arroba e por hectare."
        ),
        pills=("1 @ = 15 kg Carcaça", "Quebra de Transporte", "Margem do Lote"),
        legal_summary=(
            "Referenciais técnicos zootécnicos Embrapa Gado de Corte e conversão padrão "
            "de arroba comercial brasileira (15 kg de carcaça)."
        ),
        faqs=(
            (
                "Como a quebra de transporte entra no cálculo das arrobas?",
                "O percentual de quebra reduz primeiro o peso vivo médio antes da aplicação "
                "do rendimento de carcaça e da divisão por 15 kg por arroba.",
            ),
            (
                "Este cálculo considera tributação de FUNRURAL ou ICMS?",
                "Não. Ele apura a receita bruta e a margem operacional do lote; para tributos "
                "sobre a comercialização, utilize a calculadora de FUNRURAL 2027.",
            ),
        ),
    ),
    RouteSpec(
        slug="pecuaria-leite",
        short_title="Pecuária Leiteira — Margem & Equilíbrio",
        category="Pecuária & Leite",
        title="Pecuária Leiteira: Margem Mensal e Equilíbrio — campo-br",
        description=(
            "Simule produção mensal (base 30 dias), receita bruta, margem por litro, "
            "resultado líquido mensal e volume mínimo diário (L/dia) para cobrir custos fixos."
        ),
        hero_title="Pecuária Leiteira — Margem Mensal & Equilíbrio",
        hero_description=(
            "Acompanhe sua margem de contribuição por litro e descubra quantos litros por "
            "dia são necessários para empatar os custos fixos da atividade leiteira."
        ),
        pills=("Base 30 Dias/Mês", "Margem por Litro", "Ponto de Equilíbrio"),
        legal_summary=(
            "Referenciais zootécnicos e econômicos Embrapa Gado de Leite (padronização "
            "mensal de 30 dias)."
        ),
        faqs=(
            (
                "Como é calculado o ponto de equilíbrio em litros por dia?",
                "Divide-se o custo fixo mensal pela margem unitária (preço recebido menos "
                "custo variável por litro) multiplicada por 30 dias.",
            ),
            (
                "Por que o ponto de equilíbrio fica indisponível se o preço for menor que o custo?",
                "Quando o preço recebido não supera o custo variável por litro, cada litro "
                "vendido gera margem nula ou negativa e não amortiza o custo fixo.",
            ),
        ),
    ),
    RouteSpec(
        slug="calagem",
        short_title="Calagem de Solo (IAC & 5ª Aproximação)",
        category="Manejo & Campo",
        title="Calagem de Solo (V% IAC e Al³⁺ / Ca+Mg) — campo-br",
        description=(
            "Calcule a necessidade de calcário em t/ha e total no talhão pelo método de "
            "saturação por bases (Boletim Técnico 100 IAC) ou Al³⁺ / Ca+Mg (5ª Aproximação)."
        ),
        hero_title="Calagem de Solo — Saturação por Bases & 5ª Aproximação",
        hero_description=(
            "Cálculo exato com PRNT, V1 → V2, CTC em cmolc/dm³ ou Al³⁺ / Ca+Mg direto no "
            "aparelho, 100% offline e sem cadastro."
        ),
        pills=("Boletim 100 IAC", "5ª Aproximação", "PRNT & Total (t)"),
        legal_summary=("Boletim Técnico 100 do IAC, 5ª Aproximação (CFSEMG) e Embrapa Solos."),
        faqs=(
            (
                "A calculadora substitui a análise laboratorial de solo?",
                "Não. Os valores de V1, CTC, Al³⁺ e Ca+Mg devem vir de análise laboratorial "
                "atualizada e interpretação de engenheiro agrônomo.",
            ),
            (
                "Qual a diferença entre os métodos IAC e 5ª Aproximação?",
                "O método IAC usa elevação da saturação por bases (V1 para V2) sobre a CTC; "
                "a 5ª Aproximação estima a neutralização de Al³⁺ e elevação de Ca²⁺+Mg²⁺.",
            ),
        ),
    ),
    RouteSpec(
        slug="semeadura",
        short_title="Taxa de Semeadura & População",
        category="Manejo & Campo",
        title="Taxa de Semeadura: VC%, Sementes/m e kg/ha — campo-br",
        description=(
            "Calcule valor cultural (VC%), sementes brutas e viáveis por metro linear, "
            "população por hectare e gasto em kg/ha pela massa de mil sementes (PMS)."
        ),
        hero_title="Taxa de Semeadura — Valor Cultural, Sementes/m & kg/ha",
        hero_description=(
            "Regule a plantadeira a partir da população desejada (plantas/ha) ou de "
            "sementes por metro linear com germinação, pureza e PMS."
        ),
        pills=("Valor Cultural (VC%)", "Sementes/m Linear", "PMS & kg/ha"),
        legal_summary=(
            "Fórmulas agronômicas clássicas da Embrapa para regulagem de semeadoras e "
            "cálculo de Valor Cultural (Germinação x Pureza / 100)."
        ),
        faqs=(
            (
                "Como é calculado o Valor Cultural (VC%) da semente?",
                "VC% = (Germinação % x Pureza %) / 100, indicando o percentual real de "
                "sementes puras e viáveis no lote.",
            ),
            (
                "Posso calcular informando sementes por metro em vez de população/ha?",
                "Sim. Basta alternar o modo de entrada para informar sementes brutas por "
                "metro linear e obter a população esperada e o gasto em kg/ha.",
            ),
        ),
    ),
    RouteSpec(
        slug="calibracao-pulverizador",
        short_title="Calibração Hidráulica de Pulverizador",
        category="Manejo & Campo",
        title="Calibração de Pulverizador (L/ha e Tanque) — campo-br",
        description=(
            "Calcule volume de calda (L/ha), autonomia do tanque e número de viagens "
            "de forma estritamente física/hidráulica, conforme a Lei nº 14.785/2023."
        ),
        hero_title="Calibração Hidráulica de Pulverizador (Volume de Calda)",
        hero_description=(
            "Fórmula física Q x 600 / (V x E) com autonomia do tanque e viagens inteiras, "
            "sem prescrição de defensivos ou doses (Lei nº 14.785/2023)."
        ),
        pills=("Lei nº 14.785/2023", "Físico/Hidráulico", "Autonomia Tanque"),
        legal_summary=(
            "Lei nº 14.785/2023 (Receita Agronômica obrigatória para defensivos) e "
            "calibração hidráulica padrão Embrapa (L/ha)."
        ),
        faqs=(
            (
                "A calculadora indica defensivos, princípios ativos ou doses comerciais?",
                "Não. O cálculo é exclusivamente físico e hidráulico (volume de calda em L/ha, "
                "autonomia do tanque e viagens). Toda aplicação de defensivos exige Receita "
                "Agronômica emitida por profissional habilitado (Lei nº 14.785/2023).",
            ),
            (
                "Qual é a fórmula usada para o volume de calda em L/ha?",
                "Volume de calda (L/ha) = (vazão por bico em L/min x 600) / (velocidade em "
                "km/h x espaçamento entre bicos em metros).",
            ),
        ),
    ),
    RouteSpec(
        slug="medidas-agrarias",
        short_title="Medidas Agrárias Regionais",
        category="Manejo & Campo",
        title="Medidas Agrárias Regionais (Alqueires e Sacas) — campo-br",
        description=(
            "Converta hectares, alqueire paulista, mineiro/goiano, baiano, do norte, "
            "tarefas (BA/SE/CE), quadra gaúcha, arrobas e sacas de 60 kg com precisão exata."
        ),
        hero_title="Conversor de Medidas Agrárias Regionais",
        hero_description=(
            "Tabela completa de equivalências exatas de área e massa usadas no campo "
            "brasileiro, sem arredondamento em ponto flutuante e 100% offline."
        ),
        pills=("Alqueires Regionais", "Tarefas & Quadra RS", "Arroba & Saca 60 kg"),
        legal_summary=(
            "Conversões agrárias tradicionais brasileiras e sistema métrico decimal "
            "(1 ha = 10.000 m²; 1 arroba = 15 kg; 1 saca = 60 kg)."
        ),
        faqs=(
            (
                "Qual é a diferença entre alqueire paulista, mineiro/goiano, baiano e do norte?",
                "Alqueire paulista = 2,42 ha; mineiro/goiano = 4,84 ha; baiano = 9,68 ha; "
                "do norte = 2,7225 ha. Também convertemos tarefas (BA/SE/CE) e quadra gaúcha "
                "(87,12 ha).",
            ),
            (
                "Também converte unidades de massa como arroba e saca de 60 kg?",
                "Sim. Alterne a categoria para Massa/peso para converter entre quilograma, "
                "arroba (15 kg), saca (60 kg) e tonelada (1.000 kg).",
            ),
        ),
    ),
    RouteSpec(
        slug="energia-irrigacao",
        short_title="Energia Elétrica Rural & Irrigação",
        category="Custos & Infraestrutura",
        title="Energia Rural e Irrigação (REN ANEEL 1.000/2021) — campo-br",
        description=(
            "Simule descontos TUSD+TE de 60% a 90% em 8h30/dia para irrigação (REN ANEEL "
            "1.000/2021, Portaria MME 137/2026), payback de automação e checklist regulatório."
        ),
        hero_title="Energia Elétrica Rural & Irrigação: Desconto de 60% a 90% (REN 1.000)",
        hero_description=(
            "Calcule sua economia mensal e anual em kWh e reais com conversão cv → kW, "
            "rendimento do motor, payback de timer/automação e regras 2025/2026 sem cadastro."
        ),
        pills=("Desconto 60%-90%", "8h30/dia · MME 137/2026", "Payback & Checklist"),
        legal_summary=(
            "REN ANEEL nº 1.000/2021 (arts. 186 e 207), Lei nº 10.438/2002 (art. 25, § 3º), "
            "Decreto nº 7.891/2013, Lei nº 15.235/2025, REN ANEEL nº 1.147/2025, "
            "Portaria Normativa MME nº 137/2026 e REN ANEEL nº 1.162/2026."
        ),
        faqs=(
            (
                "O horário com desconto ainda precisa ser apenas entre 21h30 e 06h00?",
                "Não. Com a Lei nº 15.235/2025, a REN ANEEL nº 1.147/2025 e a Portaria Normativa "
                "MME nº 137/2026 (08/06/2026), as 8h30/dia podem ser usadas de forma contínua ou "
                "em até 3 períodos (múltiplos de 30 min), fora do pico 17h00-21h30, mediante "
                "registro em contrato com a distribuidora.",
            ),
            (
                "Carregamento de baterias (BESS) pode receber o desconto de irrigação?",
                "Não. Conforme a REN ANEEL nº 1.162/2026, o carregamento de sistemas de "
                "armazenamento de energia em baterias (BESS) não é carga elegível ao benefício.",
            ),
        ),
    ),
    RouteSpec(
        slug="delta-t-clima",
        short_title="Janela de Pulverização 72h (Delta-T)",
        category="Manejo & Clima",
        title="Janela de Pulverização 72h (Delta-T / Stull 2011) — campo-br",
        description=(
            "Calcule Delta-T (Stull 2011) offline ou consulte previsão 72h no centróide "
            "IBGE (Open-Meteo) com limiares educativos Embrapa/FAO e alertas de vento e chuva."
        ),
        hero_title="Janela Meteorológica de Pulverização 72h: Delta-T (Stull 2011)",
        hero_description=(
            "Avalie Delta-T, vento e chuva com faixas educativas Embrapa/FAO 100% offline "
            "ou consulte sob demanda a previsão 72h no centróide IBGE — sem GPS privado e "
            "sem recomendação de defensivos."
        ),
        pills=("Delta-T (Stull 2011)", "Previsão 72h IBGE", "Offline-first"),
        legal_summary=(
            "Lei nº 14.785/2023 (Receita Agronômica obrigatória); referenciais educativos "
            "Embrapa / FAO; aproximação psicrométrica de Stull (2011), "
            "J. Appl. Meteor. Climatol., 50(11), 2267-2269."
        ),
        faqs=(
            (
                "A previsão 72h substitui estação meteorológica na lavoura?",
                "Não. A consulta opcional ao Open-Meteo usa o centróide público municipal do "
                "IBGE, que serve apenas para planejamento preliminar. Antes de aplicar, meça "
                "temperatura, umidade e vento no local da lavoura.",
            ),
            (
                "O campo-br recomenda defensivos, bicos ou doses?",
                "Não. Conforme a Lei nº 14.785/2023, toda recomendação e aplicação de defensivos "
                "exige Receita Agronômica emitida por engenheiro agrônomo habilitado.",
            ),
        ),
    ),
)


COMPAT_ROUTES: Final[tuple[RouteSpec, ...]] = (
    RouteSpec(
        slug="campo-util",
        short_title="Canivete Agronômico — Ferramentas Separadas",
        category="Compatibilidade",
        title="Canivete Agronômico: Calagem, Semeadura e Medidas — campo-br",
        description=(
            "O Canivete Agronômico do campo-br foi dividido em 4 ferramentas dedicadas: "
            "Calagem, Semeadura, Calibração de Pulverizador e Medidas Agrárias."
        ),
        hero_title="Canivete Agronômico — agora em 4 ferramentas dedicadas",
        hero_description=(
            "Acesse diretamente Calagem de Solo, Taxa de Semeadura, Calibração Hidráulica "
            "de Pulverizador ou Conversor de Medidas Agrárias Regionais."
        ),
        pills=("Calagem", "Semeadura", "Pulverizador", "Medidas"),
        legal_summary=(
            "Lei nº 14.785/2023, Boletim Técnico 100 do IAC, 5ª Aproximação (CFSEMG) e Embrapa."
        ),
        faqs=(
            (
                "Por que o Canivete Agronômico foi dividido em 4 ferramentas?",
                "Cada cálculo agora abre instantaneamente em sua própria tela com atualização "
                "automática ao digitar, resumo pronto para copiar e link compartilhável.",
            ),
        ),
    ),
)


def _replace_meta_tag(html_text: str, pattern: str, replacement: str) -> str:
    return re.sub(
        pattern,
        lambda _: replacement,
        html_text,
        count=1,
        flags=re.IGNORECASE | re.DOTALL,
    )


def _render_faq_html(route: RouteSpec) -> str:
    items = [f"<h2>Perguntas frequentes — {html_lib.escape(route.short_title)}</h2>"]
    for q, a in route.faqs:
        items.append(
            f"<details><summary>{html_lib.escape(q)}</summary><p>{html_lib.escape(a)}</p></details>"
        )
    items.append(
        f'<p class="small-muted mt-md"><strong>Base normativa:</strong> '
        f"{html_lib.escape(route.legal_summary)}</p>"
    )
    return "".join(items)


def _render_static_route_summary(route: RouteSpec) -> str:
    pills_html = "".join(f"<li>{html_lib.escape(pill)}</li>" for pill in route.pills)
    return (
        '<article class="static-route-summary">'
        f"<h2>{html_lib.escape(route.category)} — {html_lib.escape(route.short_title)}</h2>"
        f"<p>{html_lib.escape(route.description)}</p>"
        f"<ul>{pills_html}</ul>"
        "</article>"
    )


def _render_route_jsonld(route: RouteSpec, *, url: str, og_url: str, noindex: bool) -> str:
    graph: list[dict[str, object]] = [
        {
            "@type": "WebPage" if noindex else "WebApplication",
            "@id": f"{url}#app",
            "name": route.title,
            "url": url,
            "image": og_url,
            "inLanguage": "pt-BR",
            "description": route.description,
            "isPartOf": {"@id": f"{BASE_URL}/#website"},
            **(
                {}
                if noindex
                else {
                    "applicationCategory": "BusinessApplication",
                    "operatingSystem": "Any",
                    "browserRequirements": "Requires JavaScript",
                    "softwareVersion": __version__,
                    "isAccessibleForFree": True,
                    "license": "https://opensource.org/licenses/MIT",
                    "offers": {
                        "@type": "Offer",
                        "price": "0",
                        "priceCurrency": "BRL",
                    },
                }
            ),
        },
        {
            "@type": "BreadcrumbList",
            "@id": f"{url}#breadcrumb",
            "itemListElement": [
                {
                    "@type": "ListItem",
                    "position": 1,
                    "name": "campo-br",
                    "item": f"{BASE_URL}/",
                },
                {
                    "@type": "ListItem",
                    "position": 2,
                    "name": route.short_title,
                    "item": url,
                },
            ],
        },
    ]
    if not noindex and route.faqs:
        graph.append(
            {
                "@type": "FAQPage",
                "@id": f"{url}#faq",
                "mainEntity": [
                    {
                        "@type": "Question",
                        "name": q,
                        "acceptedAnswer": {"@type": "Answer", "text": a},
                    }
                    for q, a in route.faqs
                ],
            }
        )
    payload = {"@context": "https://schema.org", "@graph": graph}
    compact = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return f'<script id="structured-data" type="application/ld+json">{compact}</script>'


def _build_route_html(base_html: str, route: RouteSpec, *, noindex: bool = False) -> str:
    url = f"{BASE_URL}/{route.slug}/"
    og_url = f"{BASE_URL}/og-image.png" if noindex else f"{BASE_URL}/og/{route.slug}.png"
    esc_title = html_lib.escape(route.title, quote=True)

    out = rewrite_relative_asset_urls(base_html, prefix="../")
    out = out.replace(
        'data-initial-tab="hub"',
        f'data-initial-tab="{route.slug}" class="is-tool-mode"',
        1,
    )
    meta = RouteSeoMeta(
        title=route.title,
        description=route.description,
        canonical_url=url,
        og_image_url=og_url,
        robots="noindex, follow" if noindex else "index,follow,max-image-preview:large",
    )
    out = rewrite_seo_head(
        out,
        meta,
        jsonld_script_html=_render_route_jsonld(route, url=url, og_url=og_url, noindex=noindex),
    )
    out = _replace_meta_tag(
        out,
        r'<meta\s+property="og:image:alt"\s+content="[^"]*"\s*/>',
        f'<meta property="og:image:alt" content="{esc_title}" />',
    )
    out = _replace_meta_tag(
        out,
        r'<meta\s+name="twitter:image:alt"\s+content="[^"]*"\s*/>',
        f'<meta name="twitter:image:alt" content="{esc_title}" />',
    )
    out = replace_element_inner_html(out, "hero-title", html_lib.escape(route.hero_title))
    out = replace_element_inner_html(
        out, "hero-description", html_lib.escape(route.hero_description)
    )
    out = replace_element_inner_html(out, "hub-view", "")
    out = replace_element_inner_html(out, "app-panels", _render_static_route_summary(route))
    out = replace_element_inner_html(out, "seo-faq-block", _render_faq_html(route))
    return out


def _generate_og_images() -> list[Path]:
    OG_DIR.mkdir(parents=True, exist_ok=True)
    active_slugs = {route.slug for route in ROUTES}
    for stale in OG_DIR.glob("*.png"):
        if stale.stem not in active_slugs:
            stale.unlink()

    generated: list[Path] = []
    home_spec = OgCardSpec(
        slug="home",
        title="campo-br — Calculadoras do Produtor Rural",
        subtitle=(
            "26 ferramentas offline: Raio-X, ZARC, FUNRURAL 2027, LC 214, Plano Safra, "
            "Garantia-Safra, ITR, IRPF, Contratos, PF vs. PJ, MCR 2-6-4, Pecuária e Manejo."
        ),
        category="Ecossistema Aberto BR · v0.7.0",
        pills=("26 Ferramentas", "5.573 Municípios", "ZARC & PNCP SHA-256"),
        brand_name="campo-br",
        accent_hex=ACCENT_HEX,
        accent_soft_hex=ACCENT_SOFT_HEX,
        accent_ink_hex=ACCENT_INK_HEX,
        badge_text="100% no aparelho · Sem cadastro",
        emblem_letter="C",
    )
    home_png = render_og_card_png(home_spec)
    home_path = WEB_DIR / "og-image.png"
    home_path.write_bytes(home_png)
    generated.append(home_path)

    for route in ROUTES:
        spec = OgCardSpec(
            slug=route.slug,
            title=route.short_title,
            subtitle=route.description,
            category=route.category,
            pills=route.pills,
            brand_name="campo-br",
            accent_hex=ACCENT_HEX,
            accent_soft_hex=ACCENT_SOFT_HEX,
            accent_ink_hex=ACCENT_INK_HEX,
            badge_text="100% no aparelho · Sem cadastro",
            emblem_letter="C",
        )
        dest = OG_DIR / f"{route.slug}.png"
        dest.write_bytes(render_og_card_png(spec))
        w, h = inspect_png_dimensions(dest)
        if (w, h) != (1200, 630):
            raise RuntimeError(f"Dimensão OG inesperada em {dest}: {w}x{h}")
        generated.append(dest)
    return generated


def _build_llms_txt() -> str:
    lines = [
        "# campo-br",
        "",
        "> Ferramentas determinísticas, 100% offline-first (PWA), sem cadastro e gratuitas "
        "para o produtor rural brasileiro.",
        "",
        f"URL: {BASE_URL}/",
        "Repositório: https://github.com/vstiago/campo-br",
        "Licença: MIT",
        "",
        "## Calculadoras",
    ]
    for route in ROUTES:
        lines.append(f"- [{route.short_title}]({BASE_URL}/{route.slug}/): {route.description}")
    lines.extend(
        [
            "",
            "## Dados públicos e integridade",
            "- Base municipal offline com 5.573 municípios IBGE (Módulos Fiscais INCRA, "
            "Biomas, Amazônia Legal, SUDENE/Semiárido, S2iD/DOU e AdaptaBrasil).",
            "- 27 shards estaduais do ZARC 2026/27 (MAPA CC-BY) verificados via SHA-256 "
            "antes da descompressão.",
            "- Snapshot PNCP rural institucional e anônimo com 35 editais reais em 11 UFs "
            "(verificado via SHA-256 antes do cache).",
            "- Tabela de referência fiscal VTN 2026 (RFB) com 3.077 municípios em 22 UFs "
            "(verificada via SHA-256).",
            "- Histórico agregado SISSER/PSR (MAPA CC-BY, 2021-2026) com 4.063 municípios e "
            "15.407 séries município x cultura, estritamente anônimo e verificado via SHA-256.",
            "- Catálogo de cultivares SISZARC (MAPA CC-BY) com ETL limpo e manifesto honesto "
            "em aguardando_coleta.",
            "- Resumo agregado SICOR/PROAGRO (BCB Dados Abertos, Zero-PII, supressão k=10) "
            "com ETL anual e manifesto SHA-256 honesto em aguardando_coleta.",
            "- Versões normativas: 2026-12 e 2027-01 (provisório onde pendente de ato).",
            "",
            "## Interfaces e agentes (v0.7.0)",
            "- PWA offline-first com **26 módulos / rotas SEO** "
            "(+ compatibilidade `/campo-util/`), **27 imagens OG** e **22 tools WebMCP**.",
            "- Servidor MCP v2 read-only (`uvx campo-br serve`, `openWorldHint=false`): "
            "**26 tools MCP**, **7 prompts** e **6 resources** "
            "(`campo://parametros/vigentes`, `campo://zarc/manifesto`, "
            "`campo://sisser/manifesto`, `campo://sicor/manifesto`, "
            "`campo://vtn/manifesto`, `campo://glossario`).",
        ]
    )
    return "\n".join(lines) + "\n"


def _build_llms_full_txt() -> str:
    sections = [_build_llms_txt().rstrip(), "", "## Detalhamento técnico e legal"]
    for route in ROUTES:
        sections.extend(
            [
                "",
                f"### {route.short_title}",
                f"Rota: {BASE_URL}/{route.slug}/",
                f"Descrição: {route.description}",
                f"Base normativa: {route.legal_summary}",
            ]
        )
        for q, a in route.faqs:
            sections.append(f"- **P:** {q} **R:** {a}")
    sections.extend(
        [
            "",
            "## Política de privacidade e aritmética exata",
            "- Nenhum dado pessoal ou fundiário (CPF, CNPJ, CAR, CCIR, NIRF/CIB, CAF/DAP, "
            "matrícula ou coordenadas privadas) é aceito ou transmitido.",
            "- Cálculos executados com Decimal (Python) e BigInt (JavaScript) sem float.",
            "- Aviso: não substitui engenheiro agrônomo, contador rural, EMATER/ATER ou "
            "instituição financeira.",
        ]
    )
    return "\n".join(sections) + "\n"


def _build_robots_txt() -> str:
    return render_robots_txt(BASE_URL)


def build_all() -> None:
    stage_web_data()
    index_path = WEB_DIR / "index.html"
    base_html = index_path.read_text(encoding="utf-8")

    # 1. Rotas SEO estáticas (26 ativas) + rotas legadas de compatibilidade (noindex)
    for route in ROUTES:
        route_dir = WEB_DIR / route.slug
        route_dir.mkdir(parents=True, exist_ok=True)
        rendered = _build_route_html(base_html, route, noindex=False)
        tag_errors = check_balanced_tags(rendered)
        if tag_errors:
            raise RuntimeError(f"HTML desbalanceado em {route.slug}: {tag_errors}")
        (route_dir / "index.html").write_text(rendered, encoding="utf-8")

    for compat in COMPAT_ROUTES:
        route_dir = WEB_DIR / compat.slug
        route_dir.mkdir(parents=True, exist_ok=True)
        rendered = _build_route_html(base_html, compat, noindex=True)
        tag_errors = check_balanced_tags(rendered)
        if tag_errors:
            raise RuntimeError(f"HTML desbalanceado em {compat.slug}: {tag_errors}")
        (route_dir / "index.html").write_text(rendered, encoding="utf-8")

    # 2. Cartões OG 1200x630
    og_files = _generate_og_images()

    # 3. sitemap.xml
    entries = [
        SitemapEntry(loc=f"{BASE_URL}/", lastmod=SITEMAP_LASTMOD, priority="1.0"),
        *[
            SitemapEntry(
                loc=f"{BASE_URL}/{route.slug}/",
                lastmod=SITEMAP_LASTMOD,
                priority="0.9",
            )
            for route in ROUTES
        ],
    ]
    (WEB_DIR / "sitemap.xml").write_text(
        render_sitemap_xml(entries, default_lastmod=SITEMAP_LASTMOD),
        encoding="utf-8",
    )

    # 4. 404.html
    nf_cfg = NotFoundPageConfig(
        app_name="campo-br",
        home_url="/campo-br/",
        theme_init_src="/campo-br/vendor/ecobr/theme-init.js",
        tokens_css_href="/campo-br/vendor/ecobr/tokens.css",
        csp_content=CSP_CONTENT,
        site_id="campo",
        links=tuple(NotFoundLink(label=r.short_title, href=f"/campo-br/{r.slug}/") for r in ROUTES),
    )
    (WEB_DIR / "404.html").write_text(render_404_html(nf_cfg), encoding="utf-8")

    # 5. robots.txt, llms.txt, llms-full.txt
    (WEB_DIR / "robots.txt").write_text(_build_robots_txt(), encoding="utf-8")
    (WEB_DIR / "llms.txt").write_text(_build_llms_txt(), encoding="utf-8")
    (WEB_DIR / "llms-full.txt").write_text(_build_llms_full_txt(), encoding="utf-8")

    # 6. Auditoria imediata
    issues = audit_web_dir(
        WebAuditConfig(
            web_dir=WEB_DIR,
            cache_prefix="campo-br-",
            allowed_hosts=("api.open-meteo.com",),
            require_all_js_precached=True,
            required_sw_bypass_paths=(
                "./data/zarc/",
                "./data/pncp/",
                "./data/vtn/",
                "./data/sisser/",
                "./data/cultivares/",
                "./data/sicor/",
            ),
        )
    )
    errors = [i for i in issues if i.level == "error"]
    if errors:
        msg = "\n".join(f"[{e.code}] {e.path}: {e.message}" for e in errors)
        raise RuntimeError(f"Auditoria web falhou:\n{msg}")

    print(
        f"Build concluído: {len(ROUTES)} rotas SEO (+ {len(COMPAT_ROUTES)} compat), "
        f"{len(og_files)} imagens OG, sitemap.xml, 404.html, robots.txt, "
        "llms.txt e llms-full.txt gerados."
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build estático PWA/SEO de campo-br.")
    parser.add_argument(
        "--stage-data-only",
        action="store_true",
        help="Apenas copia as 12 cópias canônicas de src/campo_br/data/ para web/data/.",
    )
    args = parser.parse_args(argv)
    if args.stage_data_only:
        staged = stage_web_data()
        print(f"OK: {len(staged)} arquivo(s) staged em web/data/.")
        return 0
    build_all()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
