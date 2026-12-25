"""Motor deterministico do calendario rural offline com geracao .ics RFC 5545.

Gera marcos anuais (FUNRURAL, CBS/CNPJ tecnico provisorio, IRPF/LCDPR, Plano Safra,
DITR, CCIR, Garantia-Safra e folha/eSocial rural) sem dados pessoais ou fundiarios.
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta

from campo_br.core.citations import AVISO_LEGAL_CAMPO, LegalCitation
from campo_br.core.money import format_brl
from campo_br.models.calendario_campo import (
    CalendarioCampoInput,
    CalendarioCampoResult,
    CriticidadeEventoRural,
    EventoCalendarioRural,
)
from campo_br.params import StatutoryParams, load_params

DTSTAMP_FIXO = "20261225T120000Z"

URL_RECEITA = "https://www.gov.br/receitafederal/pt-br"
URL_ESOCIAL = "https://www.gov.br/esocial/pt-br"
URL_PLANALTO_13606 = "https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2018/lei/l13606.htm"
URL_PLANALTO_9393 = "https://www.planalto.gov.br/ccivil_03/leis/l9393.htm"
URL_PLANALTO_8023 = "https://www.planalto.gov.br/ccivil_03/leis/l8023.htm"
URL_GOV_INCRA = "https://www.gov.br/incra/pt-br"
URL_GOV_MDA = "https://www.gov.br/mda/pt-br"
URL_GOV_MAPA = "https://www.gov.br/agricultura/pt-br"


def _next_business_day_weekend_only(dt: date) -> date:
    if dt.weekday() == 5:  # sabado
        return dt + timedelta(days=2)
    if dt.weekday() == 6:  # domingo
        return dt + timedelta(days=1)
    return dt


def _prev_business_day_weekend_only(dt: date) -> date:
    if dt.weekday() == 5:  # sabado
        return dt - timedelta(days=1)
    if dt.weekday() == 6:  # domingo
        return dt - timedelta(days=2)
    return dt


def _last_business_day_of_month(year: int, month: int) -> date:
    last_day = calendar.monthrange(year, month)[1]
    return _prev_business_day_weekend_only(date(year, month, last_day))


def _first_business_day_of_month(year: int, month: int) -> date:
    return _next_business_day_weekend_only(date(year, month, 1))


def _sanitize_ics_single_line(text: str) -> str:
    return text.replace("\r", " ").replace("\n", " ").strip()


def _escape_ics_text(text: str) -> str:
    sanitized = text.replace("\r\n", "\n").replace("\r", "\n")
    return (
        sanitized.replace("\\", "\\\\").replace("\n", "\\n").replace(",", "\\,").replace(";", "\\;")
    )


def build_ics_content(
    perfil_label: str,
    ano: int,
    eventos: list[EventoCalendarioRural],
    dias_antecedencia: int,
    incluir_vespera: bool,
) -> str:
    """Serializa eventos rurais em formato iCalendar (.ics) RFC 5545 com CRLF."""
    alarm_days: list[int] = []
    if dias_antecedencia > 0:
        alarm_days.append(dias_antecedencia)
    if incluir_vespera and 1 not in alarm_days:
        alarm_days.append(1)

    cal_name = f"campo-br {perfil_label} {ano}"
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//campo-br//Calendario Rural//PT-BR",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_escape_ics_text(cal_name)}",
    ]

    for ev in eventos:
        start_compact = ev.data_limite.strftime("%Y%m%d")
        end_compact = (ev.data_limite + timedelta(days=1)).strftime("%Y%m%d")
        safe_codigo = _sanitize_ics_single_line(ev.codigo)
        safe_url = _sanitize_ics_single_line(ev.url_oficial)
        desc_full = (
            f"{ev.descricao} | Competencia: {ev.competencia} | "
            f"Base legal: {ev.base_legal} | Canal oficial: {safe_url}"
        )
        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:campo-br-{safe_codigo}@vstiago.github.io",
                f"DTSTAMP:{DTSTAMP_FIXO}",
                f"DTSTART;VALUE=DATE:{start_compact}",
                f"DTEND;VALUE=DATE:{end_compact}",
                f"SUMMARY:{_escape_ics_text(ev.titulo)}",
                f"DESCRIPTION:{_escape_ics_text(desc_full)}",
                f"CATEGORIES:{_sanitize_ics_single_line(ev.categoria).upper()}",
                f"URL:{safe_url}",
            ]
        )
        for d in alarm_days:
            lines.extend(
                [
                    "BEGIN:VALARM",
                    f"TRIGGER:-P{d}D",
                    "ACTION:DISPLAY",
                    f"DESCRIPTION:{_escape_ics_text(ev.titulo)}",
                    "END:VALARM",
                ]
            )
        lines.append("END:VEVENT")

    lines.append("END:VCALENDAR")
    lines.append("")
    return "\r\n".join(lines)


def _perfil_labels(perfil: str) -> tuple[str, str]:
    if perfil == "segurado_especial":
        return "Segurado Especial", "segurado-especial"
    if perfil == "pj_rural":
        return "PJ Rural", "pj-rural"
    return "PF Contribuinte", "pf-contribuinte"


def gerar_calendario_campo(
    payload: CalendarioCampoInput,
    *,
    params: StatutoryParams | None = None,
    version_or_date: str | date | None = None,
) -> CalendarioCampoResult:
    """Gera calendario rural deterministico e arquivo .ics RFC 5545 offline."""
    if params is not None and version_or_date is not None:
        raise ValueError("Informe apenas 'params' ou 'version_or_date', nao ambos.")

    target_version = version_or_date if version_or_date is not None else payload.versao_normativa
    resolved_params = params if params is not None else load_params(target_version)

    cal = resolved_params.calendario_rural
    irpf_p = resolved_params.irpf_rural
    ref_p = resolved_params.reforma_rural
    gs_p = resolved_params.garantia_safra
    ano = payload.ano_calendario

    eventos: list[EventoCalendarioRural] = []
    alertas: list[str] = []

    # 1. FUNRURAL opcao anual irretratavel (apenas pf_contribuinte e pj_rural)
    if payload.perfil_produtor in ("pf_contribuinte", "pj_rural"):
        if ano == 2027:
            prazo_funrural = cal.prazo_opcao_funrural
        else:
            prazo_funrural = _prev_business_day_weekend_only(date(2026, 2, 20))
        eventos.append(
            EventoCalendarioRural(
                codigo=f"funrural-opcao-{ano}",
                data_limite=prazo_funrural,
                competencia=f"Janeiro/{ano}",
                titulo=f"FUNRURAL {ano}: Opcao Anual Irretratavel (Comercializacao vs. Folha)",
                categoria="funrural",
                criticidade="critica",
                descricao=(
                    "Definir na competencia janeiro (via eSocial/DCTFWeb) a opcao irretratavel "
                    "para todo o ano-calendario. Mesmo na opcao pela folha, o SENAR permanece "
                    "sobre a comercializacao."
                ),
                base_legal="Lei no 13.606/2018; IN RFB no 2.110/2022",
                url_oficial=URL_ESOCIAL,
                provisional=False,
            )
        )
    else:
        alertas.append(
            "Segurado especial nao possui opcao anual pela folha no FUNRURAL; recolhe "
            "exclusivamente sobre a comercializacao."
        )

    # 2. Inicio cobranca CBS / CNPJ tecnico (2027, provisorio acordo STF)
    if (
        ano == 2027
        and payload.perfil_produtor != "segurado_especial"
        and payload.receita_bruta_anual >= ref_p.limite_nao_contribuinte_anual
    ):
        cbs_provisoria = cal.provisional or ref_p.provisional
        cbs_dt = cal.inicio_cbs_cnpj_tecnico
        cbs_comp = f"{cbs_dt.year:04d}-{cbs_dt.month:02d}"
        cbs_data_br = cbs_dt.strftime("%d/%m/%Y")
        eventos.append(
            EventoCalendarioRural(
                codigo="reforma-cbs-cnpj-tecnico-2027",
                data_limite=cbs_dt,
                competencia=cbs_comp,
                titulo=(
                    "CBS / CNPJ Tecnico Rural (LC 214/2025)"
                    + (" [PROVISORIO]" if cbs_provisoria else "")
                ),
                categoria="reforma_tributaria",
                criticidade="critica",
                descricao=(
                    f"Receita igual ou superior a "
                    f"{format_brl(ref_p.limite_nao_contribuinte_anual)}: verificar "
                    "enquadramento obrigatorio em IBS/CBS e CNPJ tecnico conforme "
                    "regulamentacao federal."
                ),
                base_legal="LC no 214/2025 (arts. 164-168); acordo STF 21/12/2026 (provisorio)",
                url_oficial=URL_RECEITA,
                provisional=cbs_provisoria,
            )
        )
        if cbs_provisoria:
            alertas.append(
                f"A data de inicio da CBS e CNPJ tecnico ({cbs_data_br}) reflete o acordo STF "
                "de 21/12/2026 e permanece PROVISORIA ate referendo e ato regulamentar."
            )

    # 3. IRPF Atividade Rural / LCDPR (ultimo dia util de maio)
    prazo_irpf = _last_business_day_of_month(ano, cal.irpf_lcdpr_mes)
    if payload.perfil_produtor == "pf_contribuinte":
        lcdpr_obrig = payload.receita_bruta_anual > irpf_p.limite_lcdpr_anual
        crit_irpf: CriticidadeEventoRural
        if lcdpr_obrig:
            titulo_irpf = f"Entrega IRPF Atividade Rural e LCDPR Obrigatorio (ano-base {ano - 1})"
            desc_irpf = (
                f"Receita bruta anual acima de {format_brl(irpf_p.limite_lcdpr_anual)}: "
                "transmissao obrigatoria do LCDPR e da DAA atividade rural ate o ultimo dia "
                "util de maio."
            )
            crit_irpf = "critica"
        else:
            titulo_irpf = f"Prazo IRPF Atividade Rural / DAA (ano-base {ano - 1})"
            desc_irpf = (
                "Conferir apuracao pelo resultado real ou arbitramento de 20% e obrigatoriedade "
                f"DAA (referencia {format_brl(irpf_p.limite_obrigatoriedade_irpf_rural)})."
            )
            crit_irpf = "alta"
        eventos.append(
            EventoCalendarioRural(
                codigo=f"irpf-lcdpr-{ano}",
                data_limite=prazo_irpf,
                competencia=f"Ano-base {ano - 1}",
                titulo=titulo_irpf,
                categoria="irpf_lcdpr",
                criticidade=crit_irpf,
                descricao=desc_irpf,
                base_legal="Lei no 8.023/1990; IN RFB no 1.848/2018 e no 1.903/2019",
                url_oficial=URL_RECEITA,
                provisional=False,
            )
        )
    elif (
        payload.perfil_produtor == "segurado_especial"
        and payload.receita_bruta_anual > irpf_p.limite_obrigatoriedade_irpf_rural
    ):
        eventos.append(
            EventoCalendarioRural(
                codigo=f"irpf-rural-ref-{ano}",
                data_limite=prazo_irpf,
                competencia=f"Ano-base {ano - 1}",
                titulo=f"Conferencia DAA Atividade Rural (ano-base {ano - 1})",
                categoria="irpf_lcdpr",
                criticidade="alta",
                descricao=(
                    "Receita bruta informada acima da referencia de "
                    f"{format_brl(irpf_p.limite_obrigatoriedade_irpf_rural)}. Confirmar se ha "
                    "obrigatoriedade de entrega da DAA na IN RFB do exercicio."
                ),
                base_legal="Lei no 8.023/1990; IN RFB DAA anual",
                url_oficial=URL_RECEITA,
                provisional=False,
            )
        )

    # 4. Abertura do Plano Safra
    data_plano_safra = date(ano, cal.inicio_plano_safra_mes, cal.inicio_plano_safra_dia)
    eventos.append(
        EventoCalendarioRural(
            codigo=f"plano-safra-abertura-{ano}",
            data_limite=data_plano_safra,
            competencia=f"Safra {ano}/{ano + 1}",
            titulo=f"Abertura do Plano Safra {ano}/{ano + 1}",
            categoria="plano_safra",
            criticidade="media",
            descricao=(
                "Inicio da vigencia das novas linhas, tetos e taxas de juros de custeio e "
                "investimento rural (PRONAF, PRONAMP e Empresarial)."
            ),
            base_legal="Lei no 11.326/2006; MCR Cap. 10; Resolucoes CMN anuais",
            url_oficial=URL_GOV_MAPA,
            provisional=False,
        )
    )

    # 5. DITR (abertura agosto e encerramento ultimo dia util de setembro)
    eventos.append(
        EventoCalendarioRural(
            codigo=f"ditr-abertura-{ano}",
            data_limite=_first_business_day_of_month(ano, cal.ditr_inicio_mes),
            competencia=f"Exercicio {ano}",
            titulo=f"Abertura do periodo de entrega da DITR {ano}",
            categoria="ditr",
            criticidade="media",
            descricao=(
                "Separar dados de area total, APP/Reserva Legal (ADA/IBAMA quando aplicavel), "
                "area utilizada e VTN municipal antes de transmitir a declaracao do ITR."
            ),
            base_legal="Lei no 9.393/1996; IN RFB DITR anual",
            url_oficial=URL_RECEITA,
            provisional=False,
        )
    )
    eventos.append(
        EventoCalendarioRural(
            codigo=f"ditr-prazo-final-{ano}",
            data_limite=_last_business_day_of_month(ano, cal.ditr_fim_mes),
            competencia=f"Exercicio {ano}",
            titulo=f"Prazo final de entrega da DITR {ano}",
            categoria="ditr",
            criticidade="critica",
            descricao=(
                "Ultimo dia util previsto de setembro para entrega da DITR e pagamento da "
                "quota unica ou 1a quota do ITR (confirmar portaria/IN RFB do exercicio)."
            ),
            base_legal="Lei no 9.393/1996; IN RFB DITR anual",
            url_oficial=URL_RECEITA,
            provisional=False,
        )
    )

    # 6. CCIR (taxa anual INCRA) - marco informativo em outubro
    eventos.append(
        EventoCalendarioRural(
            codigo=f"ccir-incra-info-{ano}",
            data_limite=_first_business_day_of_month(ano, 10),
            competencia=f"Exercicio {ano}",
            titulo=f"Marco informativo: CCIR / Taxa de Servicos Cadastrais INCRA ({ano})",
            categoria="ccir",
            criticidade="info",
            descricao=(
                "Conferir liberacao e quitacao anual do Certificado de Cadastro de Imovel "
                "Rural (CCIR) no portal oficial do INCRA. Nunca informe o numero aqui."
            ),
            base_legal="Lei no 4.947/1966; normas anuais do INCRA",
            url_oficial=URL_GOV_INCRA,
            provisional=False,
        )
    )

    # 7. Garantia-Safra (UF habilitada)
    if payload.participa_garantia_safra:
        if payload.uf in gs_p.estados_habilitados:
            eventos.append(
                EventoCalendarioRural(
                    codigo=f"garantia-safra-adesao-{ano}",
                    data_limite=_prev_business_day_weekend_only(date(ano, 11, 30)),
                    competencia=f"Safra {ano}/{ano + 1}",
                    titulo=f"Garantia-Safra ({payload.uf}): Conferir adesao e boleto municipal",
                    categoria="garantia_safra",
                    criticidade="alta",
                    descricao=(
                        "Confirmar junto a secretaria municipal de agricultura ou EMATER o prazo "
                        "oficial estadual SAF/MDA de inscricao e pagamento do boleto de adesao."
                    ),
                    base_legal="Lei no 10.420/2002; Lei no 15.236/2025; Decreto no 12.889/2026",
                    url_oficial=URL_GOV_MDA,
                    provisional=False,
                )
            )
        else:
            alertas.append(
                f"Garantia-Safra nao adicionado: a UF {payload.uf} nao consta na lista de "
                "estados habilitados nos parametros vigentes."
            )

    # 8. Folha / eSocial rural (12 vencimentos mensais no dia 20, antecipado se fds)
    if payload.possui_empregados:
        for m in range(1, 13):
            due_dt = _prev_business_day_weekend_only(date(ano, m, 20))
            comp_m = 12 if m == 1 else m - 1
            comp_y = ano - 1 if m == 1 else ano
            comp_str = f"{comp_y}-{comp_m:02d}"
            eventos.append(
                EventoCalendarioRural(
                    codigo=f"esocial-folha-rural-{ano}-{m:02d}",
                    data_limite=due_dt,
                    competencia=comp_str,
                    titulo=f"Folha / eSocial Rural e DCTFWeb ({comp_m:02d}/{comp_y})",
                    categoria="folha_esocial",
                    criticidade="alta",
                    descricao=(
                        "Transmitir eventos de folha rural no eSocial e quitar contribuicoes "
                        "previdenciarias via DCTFWeb (recolhimento dia 20 antecipado para o "
                        "dia util anterior quando nao ha expediente bancario)."
                    ),
                    base_legal='Lei no 8.212/1991, art. 30, I, "b"; Manual eSocial',
                    url_oficial=URL_ESOCIAL,
                    provisional=False,
                )
            )

    eventos.sort(key=lambda e: (e.data_limite.isoformat(), e.codigo))

    perfil_label, perfil_slug = _perfil_labels(payload.perfil_produtor)
    ics_filename = f"calendario-rural-{perfil_slug}-{ano}.ics"
    ics_content = build_ics_content(
        perfil_label=perfil_label,
        ano=ano,
        eventos=eventos,
        dias_antecedencia=payload.dias_antecedencia,
        incluir_vespera=payload.incluir_vespera,
    )

    alertas.append(
        "Os ajustes de vencimento consideram apenas sabados e domingos; confirme eventuais "
        "feriados nacionais, estaduais ou municipais no calendario oficial do orgao."
    )

    citacoes = [
        LegalCitation(
            norma="Lei nº 13.606/2018 e IN RFB nº 2.110/2022",
            dispositivo="Opcao anual irretratavel na competencia janeiro",
            url_oficial=URL_PLANALTO_13606,
            resumo="Disciplina o prazo da opcao entre comercializacao e folha no FUNRURAL.",
        ),
        LegalCitation(
            norma="Lei nº 9.393/1996",
            dispositivo="DITR anual",
            url_oficial=URL_PLANALTO_9393,
            resumo="Regulamenta declaracao e pagamento anual do ITR (agosto/setembro).",
        ),
        LegalCitation(
            norma="Lei nº 8.023/1990 e IN RFB nº 1.848/2018",
            dispositivo="DAA atividade rural e LCDPR",
            url_oficial=URL_PLANALTO_8023,
            resumo="Disciplina prazo e obrigacoes da apuracao do IRPF rural e LCDPR.",
        ),
        LegalCitation(
            norma="LC nº 214/2025 e Acordo STF 21/12/2026",
            dispositivo="Transicao CBS / CNPJ tecnico rural",
            url_oficial=URL_RECEITA,
            resumo="Marco de inicio previsto para contribuintes acima de R$ 3,6M/ano.",
            provisional=cal.provisional,
        ),
    ]

    total_eventos = len(eventos)
    eventos_criticos = sum(1 for e in eventos if e.criticidade == "critica")

    return CalendarioCampoResult(
        versao_parametros=resolved_params.meta.version,
        provisional=cal.provisional,
        ano_calendario=ano,
        perfil_produtor=payload.perfil_produtor,
        uf=payload.uf,
        total_eventos=total_eventos,
        eventos_criticos=eventos_criticos,
        ics_filename=ics_filename,
        ics_content=ics_content,
        eventos=eventos,
        alertas=alertas,
        citacoes=citacoes,
        aviso_legal=AVISO_LEGAL_CAMPO,
    )


__all__ = ["DTSTAMP_FIXO", "build_ics_content", "gerar_calendario_campo"]
