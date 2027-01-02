"""Interface de linha de comando (Click) determinística, offline-first e Zero-PII."""

from __future__ import annotations

import json
import os
import re
import sys
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, NoReturn

import click
from pydantic import ValidationError

from campo_br import __version__
from campo_br.catalog.cultivares import consultar_cultivares
from campo_br.catalog.sicor import SICOR_AVISO_PADRAO, get_sicor_municipio
from campo_br.catalog.sisser import get_sisser_municipio
from campo_br.catalog.vtn import VTN_AVISO_PADRAO, get_vtn_manifest, get_vtn_municipio
from campo_br.catalog.zarc import (
    _VALID_UFS,
    download_zarc_ufs,
    get_zarc_manifest,
)
from campo_br.core.citations import AVISO_LEGAL_CAMPO
from campo_br.core.money import format_brl
from campo_br.core.zero_pii import detect_pii_in_string
from campo_br.dados_status import collect_dados_status
from campo_br.mcp_server import run_stdio
from campo_br.models.calendario_campo import CalendarioCampoInput, CalendarioCampoResult
from campo_br.models.campo_util import CampoUtilInput, CampoUtilResult
from campo_br.models.contratos_agrarios import ContratoAgrarioInput, ContratoAgrarioResult
from campo_br.models.credito_safra import CreditoSafraInput, CreditoSafraResult
from campo_br.models.delta_t_clima import (
    DeltaTClimaInput,
    DeltaTClimaResult,
    DeltaTOnlineResponse,
)
from campo_br.models.energia_irrigacao import EnergiaIrrigacaoInput, EnergiaIrrigacaoResult
from campo_br.models.funrural import FunruralInput, FunruralResult
from campo_br.models.irpf_lcdpr import IrpfLcdprInput, IrpfLcdprResult
from campo_br.models.pecuaria import PecuariaInput, PecuariaResult
from campo_br.models.pf_vs_pj_rural import PfVsPjRuralInput, PfVsPjRuralResult
from campo_br.models.pgpm_pgpaf import PgpmPgpafInput, PgpmPgpafResult
from campo_br.models.pnae_paa import PnaePaaInput, PnaePaaResult
from campo_br.models.raio_x import RaioXProdutorInput, RaioXResult
from campo_br.models.reforma_rural import ReformaRuralInput, ReformaRuralResult
from campo_br.models.renegociacao_credito import (
    RenegociacaoCreditoInput,
    RenegociacaoCreditoResult,
)
from campo_br.models.romaneio_graos import RomaneioGraosInput, RomaneioGraosResult
from campo_br.models.segurado_especial import SeguradoEspecialInput, SeguradoEspecialResult
from campo_br.models.terra_itr import TerraItrInput, TerraItrResult
from campo_br.models.trabalho_rural import TrabalhoRuralInput, TrabalhoRuralResult
from campo_br.models.zarc import ZarcInput, ZarcResult
from campo_br.params import load_all_parameter_versions
from campo_br.rules.calendario_campo import gerar_calendario_campo
from campo_br.rules.campo_util import calcular_campo_util
from campo_br.rules.contratos_agrarios import analisar_contrato_agrario
from campo_br.rules.credito_safra import calcular_credito_safra
from campo_br.rules.delta_t_clima import (
    calcular_delta_t_clima,
    consultar_previsao_delta_t_online,
)
from campo_br.rules.energia_irrigacao import calcular_energia_irrigacao
from campo_br.rules.funrural import calcular_funrural
from campo_br.rules.irpf_lcdpr import calcular_irpf_lcdpr
from campo_br.rules.pecuaria import calcular_pecuaria
from campo_br.rules.pf_vs_pj_rural import comparar_pf_vs_pj_rural
from campo_br.rules.pgpm_pgpaf import simular_pgpm_pgpaf
from campo_br.rules.pnae_paa import simular_pnae_paa
from campo_br.rules.raio_x import calcular_raio_x
from campo_br.rules.reforma_rural import calcular_reforma_rural
from campo_br.rules.renegociacao_credito import avaliar_renegociacao_credito
from campo_br.rules.romaneio_graos import conferir_romaneio_graos
from campo_br.rules.segurado_especial import avaliar_segurado_especial
from campo_br.rules.terra_itr import calcular_terra_itr
from campo_br.rules.trabalho_rural import calcular_trabalho_rural
from campo_br.rules.zarc import consultar_zarc

_ABS_PATH_RE = re.compile(
    r"(?:local:|cache:|download:)?(?:/[A-Za-z0-9._-]+){2,}|[A-Za-z]:\\[A-Za-z0-9._\\-]+"
)
_ZARC_UF_RE = re.compile(r"\bZARC\s+([A-Z]{2})\b")
_IBGE_MSG_RE = re.compile(r"Código IBGE inválido", re.IGNORECASE)
_UF_MSG_RE = re.compile(r"UF inválida", re.IGNORECASE)
_VERSION_MSG_RE = re.compile(r"Versão ou data normativa inválida", re.IGNORECASE)
_MUNI_NOT_FOUND_RE = re.compile(r"Município IBGE não encontrado", re.IGNORECASE)
_ZARC_CORRUPT_RE = re.compile(
    r"(?:SHA-256 inválido|Tamanho inválido|local:|cache:)",
    re.IGNORECASE,
)


def _available_versions_text() -> str:
    return ", ".join(item.meta.version for item in load_all_parameter_versions())


def _sanitize_error_text(message: str) -> str:
    """Impede eco de PII, entradas livres inválidas e caminhos absolutos sensíveis."""
    reason = detect_pii_in_string(message)
    if reason is not None:
        return f"Entrada rejeitada pela política Zero-PII: {reason}"
    if _ZARC_CORRUPT_RE.search(message):
        uf_match = _ZARC_UF_RE.search(message)
        uf_label = f" ({uf_match.group(1)})" if uf_match else ""
        return f"Shard ZARC inválido{uf_label} (tamanho ou SHA-256 divergente)."
    if _IBGE_MSG_RE.search(message):
        return "Código IBGE inválido. Informe exatamente 7 dígitos numéricos ASCII."
    if _UF_MSG_RE.search(message):
        return "UF inválida. Use sigla de UF brasileira (ex.: MT, PE, RS)."
    if _VERSION_MSG_RE.search(message):
        return (
            f"Versão ou data normativa inválida. Versões disponíveis: {_available_versions_text()}."
        )
    if _MUNI_NOT_FOUND_RE.search(message):
        return "Município IBGE não encontrado na base municipal."
    return _ABS_PATH_RE.sub("<caminho-omitido>", message)


def _format_validation_error(exc: ValidationError) -> str:
    parts: list[str] = []
    for err in exc.errors(include_input=False, include_url=False):
        loc = ".".join(str(item) for item in err.get("loc", ()))
        if str(err.get("type", "")) == "extra_forbidden":
            parts.append("Campo extra não permitido (política Zero-PII / extra='forbid').")
            continue
        msg = _sanitize_error_text(str(err.get("msg", "Valor inválido.")))
        parts.append(f"{loc}: {msg}" if loc else msg)
    return "; ".join(parts) if parts else "Entrada inválida."


def _format_click_exception(exc: click.exceptions.ClickException) -> str:
    """Formata erros do Click sem jamais ecoar valores brutos ou opções desconhecidas."""
    if isinstance(exc, click.exceptions.NoSuchOption):
        return "Opção desconhecida. Use --help para ver as opções disponíveis."
    if isinstance(exc, click.exceptions.MissingParameter):
        opt = exc.param.opts[0] if exc.param and exc.param.opts else None
        return f"Parâmetro obrigatório ausente: {opt}." if opt else "Parâmetro obrigatório ausente."
    if isinstance(exc, click.exceptions.BadParameter):
        opt = exc.param.opts[0] if exc.param and exc.param.opts else None
        if exc.param is not None and isinstance(exc.param.type, click.Choice):
            choices = ", ".join(exc.param.type.choices)
            return (
                f"Valor inválido para {opt}. Opções: {choices}."
                if opt
                else f"Valor inválido. Opções: {choices}."
            )
        return f"Valor inválido para {opt}." if opt else "Valor inválido informado."
    if isinstance(exc, click.exceptions.BadOptionUsage):
        return "Uso inválido de opção. Use --help para ver a sintaxe correta."
    if isinstance(exc, click.exceptions.UsageError):
        return "Argumentos inválidos. Use --help para ver a sintaxe correta."
    return _sanitize_error_text(exc.format_message())


def _reject_control_chars(value: str | None, field_name: str) -> None:
    if value is not None and any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value):
        raise ValueError(f"Caracteres de controle não são permitidos em '{field_name}'.")


def _fail(message: str, exit_code: int = 2) -> NoReturn:
    click.echo(f"Erro: {_sanitize_error_text(message)}", err=True)
    raise SystemExit(exit_code)


def _run_safe(fn: Callable[[], None]) -> None:
    try:
        fn()
    except ValidationError as exc:
        _fail(_format_validation_error(exc))
    except KeyError:
        _fail("Município ou registro solicitado não encontrado na base local.")
    except (ValueError, FileNotFoundError, RuntimeError, OSError) as exc:
        _fail(str(exc))


def _parse_tri_bool(value: str | None) -> bool | None:
    if value is None:
        return None
    return value == "sim"


def _emit_json(payload: Any) -> None:
    if hasattr(payload, "model_dump_json"):
        click.echo(payload.model_dump_json(indent=2))
    else:
        click.echo(json.dumps(payload, ensure_ascii=False, indent=2, default=str))


def _parse_iso_date(value: str | None) -> date | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    reason = detect_pii_in_string(cleaned)
    if reason is not None:
        raise ValueError(f"Entrada rejeitada pela política Zero-PII: {reason}")
    try:
        return date.fromisoformat(cleaned)
    except ValueError as exc:
        raise ValueError("Data inválida; use o formato YYYY-MM-DD.") from exc


def _format_provisional_tag(is_provisional: bool) -> str:
    return " [PROVISÓRIO]" if is_provisional else ""


def _render_terra_itr(res: TerraItrResult) -> None:
    click.echo(
        f"Terra, ITR & Reserva Legal - {res.municipio.name}/{res.municipio.uf} "
        f"(IBGE {res.municipio.code_muni})"
    )
    click.echo(
        f"Parâmetros: {res.versao_parametros}{_format_provisional_tag(res.provisional)} | "
        f"Bioma: {res.municipio.bioma}"
    )
    click.echo(
        f"Módulo Fiscal: {res.mf_ha} ha ({res.mf_source}) | "
        f"Imóvel: {res.modulos_fiscais} MF | Porte: {res.porte_fundiario}"
    )
    click.echo(
        f"Reserva Legal obrigatória: {res.rl_percentual_obrigatorio}% "
        f"({res.rl_area_obrigatoria_ha} ha) | Art. 67 (<=4 MF): "
        f"{'elegível' if res.rl_art67_elegivel else 'não elegível'}"
    )
    if res.rl_deficit_ha is not None or res.rl_excedente_ha is not None:
        click.echo(
            f"RL déficit: {res.rl_deficit_ha or 0} ha | excedente: {res.rl_excedente_ha or 0} ha"
        )
    click.echo(
        f"Pequena Gleba ({res.pequena_gleba_regiao}, limite {res.pequena_gleba_limite_ha} ha): "
        f"{'IMUNE' if res.pequena_gleba_imune else 'não imune'}"
    )
    click.echo(
        f"Área tributável: {res.area_tributavel_ha} ha | "
        f"Aproveitável: {res.area_aproveitavel_ha} ha | GU: {res.grau_utilizacao_pct}%"
    )
    if res.itr_devido_brl is not None and res.vtnt_brl is not None:
        click.echo(
            f"VTNt: {format_brl(res.vtnt_brl)} | Alíquota ITR: {res.aliquota_itr_pct}% | "
            f"ITR devido: {format_brl(res.itr_devido_brl)}"
            + (" (mínimo legal)" if res.itr_minimo_aplicado else "")
        )
    else:
        click.echo(
            f"Alíquota ITR estimada (por GU/área): {res.aliquota_itr_pct}% "
            "(informe --vtn-total para apurar valor em R$)."
        )
    if res.referencia_vtn_rfb is not None:
        vtn = res.referencia_vtn_rfb
        ano_txt = f" ({vtn.ano_referencia})" if vtn.ano_referencia else ""
        click.echo(f"Referência fiscal VTN/ITR RFB{ano_txt}: {vtn.aviso_legal}")
    for alerta in res.alertas:
        click.echo(f"  ! {alerta}")
    click.echo(f"\nAviso: {res.aviso_legal}")


def _render_funrural(res: FunruralResult) -> None:
    click.echo(f"FUNRURAL {res.ano_referencia} - Perfil: {res.perfil}")
    click.echo(
        f"Parâmetros: {res.versao_parametros}{_format_provisional_tag(res.provisional)}"
        + (" | Alíquota mar-dez provisória" if res.aliquota_mar_dez_provisoria else "")
    )
    click.echo(
        f"Receita jan-fev: {format_brl(res.receita_jan_fev_brl)} ({res.aliquota_jan_fev_pct}%) | "
        f"mar-dez: {format_brl(res.receita_mar_dez_brl)} ({res.aliquota_mar_dez_pct}%)"
    )
    click.echo(
        f"Comercialização total: {format_brl(res.comercializacao_total_brl)} "
        f"(alíquota efetiva {res.aliquota_efetiva_comercializacao_pct}% | "
        f"SENAR {format_brl(res.comercializacao_senar_brl)})"
    )
    if res.folha_elegivel_opcao:
        click.echo(
            f"Folha patronal total: {format_brl(res.folha_total_brl)} "
            f"(alíquota {res.folha_aliquota_patronal_rat_fap_pct}% + "
            f"SENAR {format_brl(res.folha_senar_sobre_comercializacao_brl)})"
        )
        if res.ponto_equilibrio_folha_brl is not None:
            click.echo(
                f"Ponto de equilíbrio da folha: {format_brl(res.ponto_equilibrio_folha_brl)} "
                f"({res.ponto_equilibrio_folha_pct_receita}% da receita)"
            )
    else:
        click.echo("Folha patronal: não aplicável ao Segurado Especial.")
    click.echo(
        f"Opção mais econômica: {res.opcao_mais_economica} | "
        f"Economia anual: {format_brl(res.economia_anual_brl)}"
    )
    if res.prazo_opcao is not None:
        limite = res.prazo_opcao.data_limite.isoformat() if res.prazo_opcao.data_limite else "-"
        click.echo(f"Prazo irretratável: {res.prazo_opcao.descricao} (limite: {limite})")
    for alerta in res.alertas:
        click.echo(f"  ! {alerta}")
    click.echo(f"\nAviso: {res.aviso_legal}")


def _write_ics_no_symlink(target: Path, content: str, *, flag_name: str = "--ics-out") -> None:
    """Grava arquivo .ics UTF-8/CRLF sem seguir links simbolicos (O_NOFOLLOW)."""
    if target.is_symlink():
        raise ValueError(f"Destino {flag_name} nao pode ser um link simbolico.")
    target.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(target, flags, 0o644)
    except OSError as exc:
        raise ValueError("Nao foi possivel gravar o arquivo .ics com seguranca.") from exc
    with os.fdopen(fd, "wb") as handle:
        handle.write(content.encode("utf-8"))


def _render_irpf_lcdpr(res: IrpfLcdprResult) -> None:
    click.echo(
        f"IRPF Atividade Rural vs. Arbitramento 20% & LCDPR - "
        f"Parametros: {res.versao_parametros}{_format_provisional_tag(res.provisional)}"
    )
    if res.exploracao_em_parceria_ou_condominio:
        pct_br = f"{res.percentual_participacao_aplicado_pct}".replace(".", ",")
        click.echo(f"Parceria/condominio: participacao aplicada de {pct_br}%")
    click.echo(
        f"Receita produtor: {format_brl(res.receita_produtor_brl)} | "
        f"Despesas: {format_brl(res.despesas_produtor_brl)}"
    )
    click.echo(
        f"Resultado Real (Lei 8.023/1990): bruto {format_brl(res.resultado_bruto_real_brl)} | "
        f"prejuizo comp. {format_brl(res.prejuizo_compensado_real_brl)} | "
        f"base {format_brl(res.base_tributavel_real_brl)} | "
        f"IRPF est. {format_brl(res.irpf_real.imposto_devido_brl)}"
    )
    arb_br = f"{res.percentual_arbitramento_pct}".replace(".", ",")
    click.echo(
        f"Arbitramento {arb_br}% (Lei 9.250/1995): "
        f"base {format_brl(res.base_tributavel_arbitrada_brl)} | "
        f"IRPF est. {format_brl(res.irpf_arbitrado.imposto_devido_brl)}"
    )
    click.echo(
        f"Opcao mais vantajosa: {res.opcao_mais_vantajosa} | "
        f"Economia estimada IRPF: {format_brl(res.economia_estimada_irpf_brl)} | "
        f"Dif. base: {format_brl(res.diferenca_base_tributavel_brl)}"
    )
    click.echo(
        f"LCDPR (> {format_brl(res.limite_lcdpr_anual_brl)}): "
        f"{'OBRIGATORIO' if res.lcdpr_obrigatorio else 'dispensado pelo limite'}"
    )
    for alerta in res.alertas:
        click.echo(f"  ! {alerta}")
    click.echo(f"\nAviso: {res.aviso_legal}")


def _fmt_br(value: object) -> str:
    return f"{value}".replace(".", ",")


def _render_segurado_especial(res: SeguradoEspecialResult) -> None:
    click.echo(
        f"Segurado Especial (Lei nº 8.213/1991) - {res.municipio_nome}/{res.uf} "
        f"(IBGE {res.codigo_ibge})"
    )
    click.echo(
        f"Parâmetros: {res.versao_parametros}{_format_provisional_tag(res.provisional)} | "
        f"Status: {res.status_enquadramento.upper()}"
    )
    click.echo(
        f"Módulo Fiscal: {_fmt_br(res.modulo_fiscal_ha)} ha | "
        f"Limite 4 MF exato: {_fmt_br(res.limite_4_mf_ha)} ha | "
        f"Área em MF (exibição): {_fmt_br(res.modulos_fiscais_exibicao)} | "
        f"Dentro de 4 MF: {'sim' if res.dentro_limite_4_mf else 'não'}"
    )
    eleg_label = (
        "ELEGÍVEL (sujeito a comprovação no INSS)"
        if res.elegivel_aposentadoria_rural
        else "ainda não elegível"
    )
    click.echo(
        f"Aposentadoria por idade rural: {eleg_label} "
        f"(mín.: {res.idade_minima_aposentadoria} anos / {res.meses_carencia_exigidos} meses; "
        f"faltam {res.anos_faltantes_idade} ano(s) idade e {res.anos_faltantes_tempo} ano(s) tempo)"
    )
    if res.riscos_descaracterizacao:
        click.echo("Riscos / fatores de descaracterização:")
        for risco in res.riscos_descaracterizacao:
            click.echo(f"  - {risco}")
    click.echo("Compatibilidade com políticas públicas:")
    for item in res.compatibilidade_politicas:
        click.echo(f"  * {item}")
    click.echo(f"Simulação geral INSS: {res.cross_link_direitos_br}")
    for alerta in res.alertas:
        click.echo(f"  ! {alerta}")
    click.echo(f"\nAviso: {res.aviso_legal}")


def _render_trabalho_rural(res: TrabalhoRuralResult) -> None:
    click.echo(
        f"Trabalho Rural (Lei nº 5.889/1973) - Atividade: {res.tipo_atividade} | "
        f"Parâmetros: {res.versao_parametros}{_format_provisional_tag(res.provisional)}"
    )
    click.echo(
        f"Janela noturna: {res.janela_noturna_label} | "
        f"Hora cheia: {res.hora_noturna_minutos} min | "
        f"Adicional: {_fmt_br(res.adicional_noturno_pct)}%"
    )
    click.echo(
        f"Hora normal: {format_brl(res.valor_hora_normal)} | "
        f"Adicional/h: {format_brl(res.valor_adicional_por_hora)} | "
        f"Hora noturna total: {format_brl(res.valor_hora_noturna_total)}"
    )
    click.echo(
        f"Adicional noturno mensal ({_fmt_br(res.horas_noturnas_mes)} h): "
        f"{format_brl(res.total_adicional_noturno_mes)} | "
        f"Remuneração estimada: {format_brl(res.remuneracao_mensal_estimada)}"
    )
    click.echo(
        f"Desconto moradia ({_fmt_br(res.desconto_moradia_pct)}% do SM "
        f"{format_brl(res.salario_minimo_referencia_brl)}): "
        f"{format_brl(res.desconto_moradia_valor)} "
        f"(teto {_fmt_br(res.desconto_moradia_limite_pct)}% = "
        f"{format_brl(res.teto_moradia_valor)})"
        f"{' [EXCEDE]' if res.desconto_moradia_excede_limite else ''}"
    )
    click.echo(
        f"Desconto alimentação ({_fmt_br(res.desconto_alimentacao_pct)}% do SM "
        f"{format_brl(res.salario_minimo_referencia_brl)}): "
        f"{format_brl(res.desconto_alimentacao_valor)} "
        f"(teto {_fmt_br(res.desconto_alimentacao_limite_pct)}% = "
        f"{format_brl(res.teto_alimentacao_valor)})"
        f"{' [EXCEDE]' if res.desconto_alimentacao_excede_limite else ''}"
    )
    if res.estimativa_safra is not None:
        s = res.estimativa_safra
        click.echo(
            f"Contrato de safra ({s.meses_safra} mês/es): "
            f"FGTS {_fmt_br(s.fgts_pct)}% mensal {format_brl(s.fgts_mensal_brl)} / "
            f"total {format_brl(s.fgts_total_safra_brl)} | "
            f"13º prop. {format_brl(s.decimo_terceiro_prop_brl)} | "
            f"Férias + 1/3 prop. {format_brl(s.ferias_mais_terco_prop_brl)}"
        )
    click.echo(f"Comparativo urbano: {res.comparativo_urbano_nota}")
    for alerta in res.alertas:
        click.echo(f"  ! {alerta}")
    click.echo(f"\nAviso: {res.aviso_legal}")


def _render_calendario_campo(res: CalendarioCampoResult, ics_out: Path | None = None) -> None:
    click.echo(
        f"Calendario Rural {res.ano_calendario} - Perfil: {res.perfil_produtor} | UF: {res.uf}"
    )
    click.echo(
        f"Parametros: {res.versao_parametros}{_format_provisional_tag(res.provisional)} | "
        f"Eventos: {res.total_eventos} ({res.eventos_criticos} criticos)"
    )
    for ev in res.eventos:
        flag = " [PROVISORIO]" if ev.provisional else ""
        click.echo(f"  - {ev.data_limite.isoformat()} [{ev.criticidade.upper()}] {ev.titulo}{flag}")
    if ics_out is not None:
        click.echo(f"Arquivo .ics RFC 5545 salvo em: {ics_out}")
    for alerta in res.alertas:
        click.echo(f"  ! {alerta}")
    click.echo(f"\nAviso: {res.aviso_legal}")


def _render_reforma_rural(res: ReformaRuralResult) -> None:
    click.echo(f"Reforma Tributária no Campo (LC 214/2025) - Pessoa: {res.tipo_pessoa.upper()}")
    click.echo(
        f"Parâmetros: {res.versao_parametros}{_format_provisional_tag(res.provisional)} | "
        f"Início cobrança efetiva: {res.inicio_cobranca_efetiva.isoformat()}"
    )
    click.echo(
        f"Enquadramento: {res.enquadramento} | Recomendação: {res.recomendacao_regime} | "
        f"Receita: {format_brl(res.receita_bruta_anual_brl)} "
        f"({res.percentual_limite_utilizado_pct}% do corte de "
        f"{format_brl(res.limite_nao_contribuinte_brl)})"
    )
    if res.dispensa_cnpj_aplicavel and res.dispensa_cnpj_ate is not None:
        click.echo(f"Dispensa de CNPJ aplicável até {res.dispensa_cnpj_ate.isoformat()}.")
    elif res.exige_cnpj_tecnico:
        click.echo("Exige CNPJ técnico no regime regular (conforme cronograma de transição).")
    click.echo(
        f"Alíquota saída efetiva ({res.regime_produto}): {res.aliquota_efetiva_saida_pct}% | "
        f"Crédito presumido C: {res.credito_presumido_c_pct}%"
        + (" (provisório)" if res.credito_presumido_c_provisorio else "")
    )
    if (
        res.valor_operacao_credito_presumido_brl is not None
        and res.credito_presumido_operacao_brl is not None
    ):
        click.echo(
            f"Crédito presumido sobre VO {format_brl(res.valor_operacao_credito_presumido_brl)}: "
            f"{format_brl(res.credito_presumido_operacao_brl)}"
        )
    click.echo(
        f"Regime regular estimado - débitos: {format_brl(res.debito_saida_total_brl)} | "
        f"créditos insumos: {format_brl(res.credito_insumos_estimado_brl)} | "
        f"a recolher: {format_brl(res.imposto_liquido_a_recolher_regular_brl)}"
    )
    click.echo(
        f"Impacto líquido estimado da opção regular: {format_brl(res.impacto_liquido_opcao_brl)}"
    )
    for alerta in res.alertas:
        click.echo(f"  ! {alerta}")
    click.echo(f"\nAviso: {res.aviso_legal}")


def _render_credito_safra(res: CreditoSafraResult) -> None:
    click.echo(
        f"Plano Safra {res.safra} - {res.municipio_nome}/{res.municipio_uf} "
        f"({res.modulos_fiscais} MF)"
    )
    click.echo(
        f"Parâmetros: {res.versao_parametros}{_format_provisional_tag(res.provisional)} | "
        f"Enquadramento: {res.enquadramento_plano_safra.upper()}"
        + (" (PRONAF Grupo B)" if res.elegivel_pronaf_grupo_b else "")
    )
    sim = res.simulacao
    click.echo(
        f"Linha: {sim.linha_codigo} ({sim.linha_nome}) | "
        f"Taxa efetiva: {sim.taxa_efetiva_anual_pct}% a.a. "
        f"(desconto -{sim.desconto_total_aplicado_pp} p.p.)"
    )
    click.echo(
        f"Simulação {sim.sistema_amortizacao.upper()} ({sim.prazo_total_meses}m, "
        f"carência {sim.carencia_meses}m): principal {format_brl(sim.valor_financiado_brl)} | "
        f"1ª amort.: {format_brl(sim.primeira_prestacao_amortizacao_brl)} | "
        f"juros: {format_brl(sim.total_juros_brl)} | total: {format_brl(sim.total_pago_brl)}"
    )
    pa = res.proagro
    click.echo(
        f"PROAGRO ({pa.resolucao}): exige ZARC={pa.exige_zarc} | "
        f"faixa referencial {pa.aliquota_ref_min_pct}%-{pa.aliquota_ref_max_pct}% "
        f"({format_brl(pa.adicional_estimado_min_brl)} a "
        f"{format_brl(pa.adicional_estimado_max_brl)})"
    )
    gs = res.garantia_safra
    click.echo(
        f"Garantia-Safra {gs.safra}: {gs.status_elegibilidade} | "
        f"benefício {format_brl(gs.beneficio_valor_brl)} | "
        f"cota agricultor {format_brl(gs.contribuicao_agricultor_brl)} | "
        f"gatilho perda {gs.gatilho_perda_pct}%"
    )
    for alerta in res.alertas:
        click.echo(f"  ! {alerta}")
    click.echo(f"\nAviso: {res.aviso_legal}")


def _render_zarc(res: ZarcResult) -> None:
    click.echo(
        f"ZARC - {res.municipio_nome}/{res.uf} (IBGE {res.code_muni}) | "
        f"Status: {res.status} | Bioma: {res.bioma}"
    )
    click.echo(
        f"Janelas encontradas: {res.total_janelas} | "
        f"Safras: {', '.join(res.safras_encontradas) or '-'}"
    )
    for janela in res.janelas[:10]:
        click.echo(
            f"  - {janela.cultura} ({janela.safra}) | Solo: {janela.solo_label} | "
            f"Ciclo: {janela.ciclo} | Manejo: {janela.manejo_label} | "
            f"Decêndios indicados: {janela.total_decendios_indicados} "
            f"(melhor risco: {janela.melhor_risco_pct}%)"
        )
    if res.total_janelas > 10:
        click.echo(
            f"  ... (+{res.total_janelas - 10} janelas; use --json para ver todas as linhas)."
        )
    hist = res.historico_climatico
    click.echo(
        f"Histórico S2iD/DOU: seca={hist.s2id_seca_count}, "
        f"excesso hídrico={hist.s2id_excesso_hidrico_count} | "
        f"AdaptaBrasil seca: {hist.adapta_drought_class or 'n/d'}"
    )
    click.echo(f"Clima online: {res.clima_online.status} | Atlas live: {res.atlas_live.status}")
    for alerta in res.alertas:
        click.echo(f"  ! {alerta}")
    click.echo(f"\nAviso: {res.aviso_legal}")


def _render_raio_x(res: RaioXResult) -> None:
    click.echo(
        f"Raio-X do Produtor Rural - {res.municipio_nome}/{res.municipio_uf} (IBGE {res.code_muni})"
    )
    click.echo(
        f"Parâmetros: {res.versao_parametros}{_format_provisional_tag(res.provisional)} | "
        f"Ano ref.: {res.ano_referencia} | Trilha: {res.trilha_recomendada.upper()}"
    )
    click.echo(
        f"Imóvel: {res.terra_itr.modulos_fiscais} MF ({res.terra_itr.porte_fundiario}) | "
        f"RL: {res.terra_itr.rl_percentual_obrigatorio}% | "
        f"Pequena Gleba imune: {'sim' if res.terra_itr.pequena_gleba_imune else 'não'}"
    )
    click.echo(
        f"FUNRURAL: melhor={res.funrural.opcao_mais_economica} "
        f"(comercialização {format_brl(res.funrural.comercializacao_total_brl)} | "
        f"economia {format_brl(res.funrural.economia_anual_brl)})"
    )
    click.echo(
        f"LC 214/2025: {res.reforma_rural.enquadramento} | "
        f"recomendação={res.reforma_rural.recomendacao_regime}"
    )
    click.echo(
        f"Plano Safra: {res.credito_safra.enquadramento_plano_safra.upper()} | "
        f"Garantia-Safra: {res.credito_safra.garantia_safra.status_elegibilidade}"
    )
    if res.zarc is not None:
        click.echo(f"ZARC: {res.zarc.status} ({res.zarc.total_janelas} janelas)")
    if res.modulos_complementares_v2:
        click.echo("Oportunidades complementares (Raio-X v2):")
        for op in res.modulos_complementares_v2:
            prazo = f" [até {op.data_limite.isoformat()}]" if op.data_limite else ""
            click.echo(f"  [{op.severidade.upper()}] {op.modulo}: {op.titulo}{prazo}")
    if res.alertas_priorizados:
        click.echo("Alertas priorizados:")
        for alerta in res.alertas_priorizados[:8]:
            prazo = f" [até {alerta.data_limite.isoformat()}]" if alerta.data_limite else ""
            click.echo(f"  [{alerta.severidade.upper()}] {alerta.modulo}: {alerta.titulo}{prazo}")
    click.echo(f"\nAviso: {res.aviso_legal}")


def _fmt_pct_br_cli(value: object) -> str:
    return str(value).replace(".", ",")


def _render_pnae_paa(res: PnaePaaResult) -> None:
    click.echo(
        f"Compras Públicas PNAE & PAA - Perfil: {res.perfil_fornecedor} | UF: {res.uf}"
        + (f" (IBGE {res.codigo_ibge})" if res.codigo_ibge else "")
    )
    click.echo(
        f"Parâmetros: {res.versao_parametros}{_format_provisional_tag(res.provisional)} | "
        f"Cota mínima PNAE: {_fmt_pct_br_cli(res.pnae_cota_minima_pct)}% "
        f"(histórica {_fmt_pct_br_cli(res.pnae_cota_historica_pct)}%, "
        f"+{_fmt_pct_br_cli(res.pnae_evolucao_pp)} p.p.)"
    )
    if res.pnae_cota_minima_brl > 0:
        click.echo(
            f"Cota mínima da entidade: {format_brl(res.pnae_cota_minima_brl)} "
            f"(antes: {format_brl(res.pnae_cota_historica_brl)} | "
            f"expansão: +{format_brl(res.pnae_diferenca_evolucao_brl)})"
        )
    click.echo(
        f"Teto venda PNAE ({res.numero_agricultores_considerado} CAF x "
        f"{res.num_entidades_executoras} entidade(s)): {format_brl(res.pnae_teto_venda_total_brl)} "
        f"(unitário {format_brl(res.pnae_teto_individual_por_entidade_brl)}/CAF/entidade)"
    )
    if res.preco_convencional_kg_brl > 0:
        click.echo(
            f"Preço máximo referencial kg: {format_brl(res.preco_max_referencial_kg_brl)} "
            f"(convencional {format_brl(res.preco_convencional_kg_brl)}"
            + (
                f", até +{_fmt_pct_br_cli(res.pnae_acrescimo_organicos_max_pct)}% orgânico)"
                if res.producao_organica_agroecologica
                else ")"
            )
        )
    click.echo(
        f"PAA CDS individual anual (ref.): {format_brl(res.paa_teto_cds_individual_anual_brl)} "
        f"| Mais detalhes: {res.cross_link_direitos_br}"
    )
    click.echo(f"Radar PNCP ({res.pncp_status}): {res.pncp_status_mensagem}")
    for edital in res.editais_pncp[:10]:
        val_txt = format_brl(edital.val) if edital.val else "não informado"
        click.echo(
            f"  - [{edital.uf}/{edital.mun}] {edital.mod_label} | {val_txt} | "
            f"encerra {edital.fim[:10]} | {edital.obj}"
        )
    for alerta in res.alertas:
        click.echo(f"  ! {alerta}")
    click.echo(f"\nAviso: {res.aviso_legal}")


def _render_pgpm_pgpaf(res: PgpmPgpafResult) -> None:
    p = res.pgpaf
    status_txt = "ELEGÍVEL" if p.elegivel else "INELEGÍVEL"
    click.echo(
        f"PGPAF ({p.modalidade.upper()}) - {p.produto_considerado}/{p.uf} | "
        f"Status: {status_txt} | Critério: {p.criterio_calculo}"
    )
    click.echo(
        f"Tabela: {p.portaria} ({p.vigencia_inicio.strftime('%d/%m/%Y')} a "
        f"{p.vigencia_fim.strftime('%d/%m/%Y')}, ref. {p.mes_referencia_precos})"
    )
    if p.motivos_inelegibilidade:
        click.echo("Motivos de inelegibilidade:")
        for m in p.motivos_inelegibilidade:
            click.echo(f"  - {m}")
    click.echo(
        f"Bônus tabela: {_fmt_br(p.bonus_pct_tabela)}% | "
        f"Bônus aplicado: {_fmt_br(p.bonus_pct_aplicado)}%"
    )
    if p.preco_garantia_brl is not None and p.preco_mercado_brl is not None:
        click.echo(
            f"Preço garantia: {format_brl(p.preco_garantia_brl)} | "
            f"Preço mercado: {format_brl(p.preco_mercado_brl)}"
            + (f" (unidade: {p.unidade})" if p.unidade else "")
        )
    if p.preco_recebido_informado_brl is not None:
        extra = ""
        if p.diferenca_preco_garantia_brl is not None:
            extra += f" | dif. garantia: {format_brl(p.diferenca_preco_garantia_brl)}"
        if p.diferenca_preco_mercado_brl is not None:
            extra += f" | dif. mercado: {format_brl(p.diferenca_preco_mercado_brl)}"
        click.echo(f"Preço recebido PGPAF: {format_brl(p.preco_recebido_informado_brl)}{extra}")
    click.echo(
        f"Parcela: {format_brl(p.valor_parcela_brl)} | "
        f"Proagro Mais: -{format_brl(p.reducao_proagro_mais_brl)} | "
        f"Adimplência: -{format_brl(p.reducao_bonus_adimplencia_brl)} | "
        f"Base PGPAF: {format_brl(p.base_calculo_apos_abatimentos_brl)}"
    )
    click.echo(
        f"Desconto bruto: {format_brl(p.bonus_bruto_calculado_brl)} | "
        f"Teto anual remanescente ({format_brl(p.teto_anual_brl)} - "
        f"{format_brl(p.bonus_ja_utilizado_ano_brl)}): "
        f"{format_brl(p.teto_anual_remanescente_brl)}"
    )
    click.echo(
        f"Desconto estimado PGPAF: {format_brl(p.bonus_estimado_brl)}"
        + (" [LIMITADO PELO TETO]" if p.limitado_pelo_teto else "")
        + f" | Parcela líquida estimada: {format_brl(p.parcela_liquida_estimada_brl)}"
    )
    if p.cesta_componentes:
        click.echo("Cesta oficial PGPAF (25,00% cada):")
        for c in p.cesta_componentes:
            orig = c.produto_portaria or "ausente na UF"
            click.echo(
                f"  - {c.componente}: {orig} | bônus {_fmt_br(c.bonus_produto_pct)}% "
                f"-> +{_fmt_br(c.contribuicao_pct)}%"
            )
    if res.pgpm is not None:
        g = res.pgpm
        click.echo(
            f"\nPGPM ({g.portaria}) - {g.produto} [{g.regiao}] ({g.unidade}): "
            f"mínimo {format_brl(g.preco_minimo_brl)} | "
            f"recebido {format_brl(g.preco_recebido_brl)} | "
            f"diferença {format_brl(g.diferenca_unitaria_brl)} ({_fmt_br(g.diferenca_pct)}%) "
            f"[{g.situacao.upper()}]"
        )
        if (
            g.valor_total_diferenca_brl is not None
            and g.valor_total_recebido_brl is not None
            and g.valor_total_minimo_brl is not None
            and g.quantidade_unidades is not None
        ):
            click.echo(
                f"Total ({_fmt_br(g.quantidade_unidades)} un.): "
                f"recebido {format_brl(g.valor_total_recebido_brl)} | "
                f"mínimo {format_brl(g.valor_total_minimo_brl)} | "
                f"diferença {format_brl(g.valor_total_diferenca_brl)}"
            )
        if g.instrumentos_conab:
            click.echo("Instrumentos CONAB a verificar: " + "; ".join(g.instrumentos_conab))
    click.echo(f"\nAntecipação: {p.antecipacao_dias_nota}")
    for alerta in res.alertas:
        click.echo(f"  ! {alerta}")
    click.echo(f"\nAviso: {res.aviso_legal}")


class _ZeroPiiGroup(click.Group):
    """Grupo Click que omite valores brutos de usuário em erros de parsing/opções."""

    def main(
        self,
        args: Any = None,
        prog_name: str | None = None,
        complete_var: str | None = None,
        standalone_mode: bool = True,
        **extra: Any,
    ) -> Any:
        try:
            return super().main(
                args=args,
                prog_name=prog_name,
                complete_var=complete_var,
                standalone_mode=False,
                **extra,
            )
        except click.exceptions.Exit as exc:
            if standalone_mode:
                raise SystemExit(exc.exit_code) from None
            return exc.exit_code
        except click.exceptions.Abort:
            if standalone_mode:
                click.echo("Operação abortada.", err=True)
                raise SystemExit(1) from None
            raise
        except click.exceptions.ClickException as exc:
            msg = _format_click_exception(exc)
            if standalone_mode:
                click.echo(f"Erro: {msg}", err=True)
                raise SystemExit(exc.exit_code) from None
            raise click.ClickException(msg) from None


@click.group(
    cls=_ZeroPiiGroup,
    context_settings={"help_option_names": ["-h", "--help"]},
    help="Ferramentas determinísticas, offline-first e Zero-PII para o produtor rural brasileiro.",
)
@click.version_option(version=__version__, prog_name="campo-br")
def main() -> None:
    """Grupo raiz da CLI ``campo-br``."""


@main.command("raio-x", help="Diagnóstico unificado Raio-X v2 (5 motores base + complementos).")
@click.option("--code-muni", required=True, type=str, help="Código IBGE municipal (7 dígitos).")
@click.option("--area-ha", required=True, type=str, help="Área total do imóvel em hectares.")
@click.option("--receita-anual", required=True, type=str, help="Receita bruta anual em R$.")
@click.option(
    "--perfil",
    required=True,
    type=click.Choice(["pf_familiar_caf", "pf_produtor", "pj_rural"]),
    help="Perfil jurídico/previdenciário do produtor.",
)
@click.option(
    "--modo-visao",
    default="auto",
    type=click.Choice(["auto", "familiar", "medio_empresarial", "tecnico"]),
    show_default=True,
)
@click.option("--folha-anual", default=None, type=str, help="Folha salarial anual em R$.")
@click.option("--cultura", default=None, type=str, help="Cultura principal para ZARC/GS/PGPAF.")
@click.option("--solo", default=None, type=str, help="Classe de solo (AD1-AD6 ou Tipo 1-3).")
@click.option("--pct-renda-agro", default="100", type=str, show_default=True)
@click.option("--car-validado", is_flag=True, help="Indica CAR validado (nunca informe o código).")
@click.option("--incluir-clima-online", is_flag=True, help="Consulta chuva 72h no centróide IBGE.")
@click.option("--incluir-atlas-live", is_flag=True, help="Lê live_national.json local.")
@click.option("--ano-referencia", default=None, type=click.Choice(["2026", "2027"]))
@click.option("--params-version", default=None, type=str, help="Versão TOML ou data ISO.")
@click.option("--zarc-dir", default=None, type=click.Path(path_type=Path))
@click.option("--tem-contrato-parceria", is_flag=True, help="Avalia contrato de parceria rural.")
@click.option("--cota-parte-parceria-pct", default=None, type=str, help="Cota-parte (%).")
@click.option(
    "--modalidade-parceria",
    default="terra_nua",
    type=click.Choice(
        [
            "terra_nua",
            "terra_preparada",
            "terra_preparada_moradia",
            "conjunto_benfeitorias",
            "maquinas_insumos_cria",
            "pecuaria_ultra_extensiva",
        ]
    ),
    show_default=True,
)
@click.option("--incluir-pf-vs-pj", is_flag=True, help="Executa comparador PF vs. PJ Rural.")
@click.option("--despesas-dedutiveis", default=None, type=str, help="Despesas dedutíveis (R$/ano).")
@click.option("--saldo-devedor-rural", default=None, type=str, help="Saldo devedor rural (R$).")
@click.option("--taxa-contratual-pct", default=None, type=str, help="Taxa contratual (% a.a.).")
@click.option("--area-pastagem-ha", default=None, type=str, help="Área de pastagem em ha.")
@click.option("--cabecas-bovinas", default=None, type=int, help="Bovinos equivalentes (cabeças).")
@click.option("--vacas-adultas", default=None, type=int, help="Contagem agregada de vacas.")
@click.option("--bois-terminacao", default=None, type=int, help="Contagem agregada de bois.")
@click.option("--potencia-irrigacao-cv", default=None, type=str, help="Potência irrigação (cv).")
@click.option("--horas-irrigacao-dia", default=None, type=str, help="Horas de irrigação por dia.")
@click.option("--json", "as_json", is_flag=True, help="Emite saída JSON exata.")
def cmd_raio_x(
    code_muni: str,
    area_ha: str,
    receita_anual: str,
    perfil: str,
    modo_visao: str,
    folha_anual: str | None,
    cultura: str | None,
    solo: str | None,
    pct_renda_agro: str,
    car_validado: bool,
    incluir_clima_online: bool,
    incluir_atlas_live: bool,
    ano_referencia: str | None,
    params_version: str | None,
    zarc_dir: Path | None,
    tem_contrato_parceria: bool,
    cota_parte_parceria_pct: str | None,
    modalidade_parceria: str,
    incluir_pf_vs_pj: bool,
    despesas_dedutiveis: str | None,
    saldo_devedor_rural: str | None,
    taxa_contratual_pct: str | None,
    area_pastagem_ha: str | None,
    cabecas_bovinas: int | None,
    vacas_adultas: int | None,
    bois_terminacao: int | None,
    potencia_irrigacao_cv: str | None,
    horas_irrigacao_dia: str | None,
    as_json: bool,
) -> None:
    def _exec() -> None:
        payload = RaioXProdutorInput.model_validate(
            {
                "code_muni": code_muni,
                "area_total_ha": area_ha,
                "receita_bruta_anual_brl": receita_anual,
                "perfil_produtor": perfil,
                "modo_visao": modo_visao,
                "folha_salarial_anual_brl": folha_anual,
                "cultura_principal": cultura,
                "solo": solo,
                "percentual_renda_agropecuaria_pct": pct_renda_agro,
                "possui_car_validado": car_validado,
                "incluir_clima_online": incluir_clima_online,
                "incluir_atlas_live": incluir_atlas_live,
                "ano_referencia": int(ano_referencia) if ano_referencia is not None else None,
                "params_version": params_version,
                "tem_contrato_parceria": tem_contrato_parceria,
                "cota_parte_parceria_pct": cota_parte_parceria_pct,
                "modalidade_parceria": modalidade_parceria,
                "incluir_pf_vs_pj": incluir_pf_vs_pj,
                "despesas_dedutiveis_anual_brl": despesas_dedutiveis,
                "saldo_devedor_rural_brl": saldo_devedor_rural,
                "taxa_contratual_anual_pct": taxa_contratual_pct,
                "area_pastagem_ha": area_pastagem_ha,
                "cabecas_bovinas_equivalentes": cabecas_bovinas,
                "vacas_adultas": vacas_adultas,
                "bois_terminacao": bois_terminacao,
                "potencia_irrigacao_cv": potencia_irrigacao_cv,
                "horas_irrigacao_dia": horas_irrigacao_dia,
            }
        )
        res = calcular_raio_x(payload, zarc_local_dir=zarc_dir)
        if as_json:
            _emit_json(res)
        else:
            _render_raio_x(res)

    _run_safe(_exec)


@main.command("zarc", help="Consulta janelas ZARC 2026/2027 e risco climático municipal.")
@click.option("--code-muni", required=True, type=str, help="Código IBGE municipal (7 dígitos).")
@click.option("--cultura", default=None, type=str)
@click.option("--solo", default=None, type=str, help="AD1-AD6 ou Tipo 1-3.")
@click.option("--ciclo", default=None, type=str)
@click.option("--manejo", default=None, type=str)
@click.option("--safra", default=None, type=str)
@click.option("--nivel-manejo", default=None, type=str)
@click.option("--incluir-clima-online", is_flag=True)
@click.option("--incluir-atlas-live", is_flag=True)
@click.option("--data-referencia", default=None, type=str, help="Data ISO (YYYY-MM-DD).")
@click.option("--zarc-dir", default=None, type=click.Path(path_type=Path))
@click.option("--json", "as_json", is_flag=True, help="Emite saída JSON exata.")
def cmd_zarc(
    code_muni: str,
    cultura: str | None,
    solo: str | None,
    ciclo: str | None,
    manejo: str | None,
    safra: str | None,
    nivel_manejo: str | None,
    incluir_clima_online: bool,
    incluir_atlas_live: bool,
    data_referencia: str | None,
    zarc_dir: Path | None,
    as_json: bool,
) -> None:
    def _exec() -> None:
        for field_name, field_value in (
            ("cultura", cultura),
            ("solo", solo),
            ("ciclo", ciclo),
            ("manejo", manejo),
            ("safra", safra),
            ("nivel_manejo", nivel_manejo),
        ):
            _reject_control_chars(field_value, field_name)
        payload = ZarcInput.model_validate(
            {
                "code_muni": code_muni,
                "cultura": cultura,
                "solo": solo,
                "ciclo": ciclo,
                "manejo": manejo,
                "safra": safra,
                "nivel_manejo": nivel_manejo,
                "incluir_clima_online": incluir_clima_online,
                "incluir_atlas_live": incluir_atlas_live,
                "data_referencia": _parse_iso_date(data_referencia),
            }
        )
        res = consultar_zarc(payload, local_dir=zarc_dir, offline=True)
        if as_json:
            _emit_json(res)
        else:
            _render_zarc(res)

    _run_safe(_exec)


@main.command("funrural", help="Comparador FUNRURAL 2026/2027 (comercialização vs. folha).")
@click.option(
    "--perfil",
    required=True,
    type=click.Choice(["pf_contribuinte_individual", "pj_rural", "segurado_especial"]),
)
@click.option("--receita-anual", required=True, type=str, help="Receita bruta anual em R$.")
@click.option("--pct-jan-fev", default=None, type=str, help="% da receita em jan-fev (0 a 100).")
@click.option("--folha-anual", default="0", type=str, show_default=True)
@click.option("--rat-folha", default=None, type=str, help="Alíquota RAT/GILRAT (0 a 3%).")
@click.option("--fap", default=None, type=str, help="FAP entre 0.5 e 2.0.")
@click.option("--ano-referencia", default=None, type=click.Choice(["2026", "2027"]))
@click.option("--params-version", default=None, type=str, help="Versão TOML ou data ISO.")
@click.option("--json", "as_json", is_flag=True, help="Emite saída JSON exata.")
def cmd_funrural(
    perfil: str,
    receita_anual: str,
    pct_jan_fev: str | None,
    folha_anual: str,
    rat_folha: str | None,
    fap: str | None,
    ano_referencia: str | None,
    params_version: str | None,
    as_json: bool,
) -> None:
    def _exec() -> None:
        payload = FunruralInput.model_validate(
            {
                "perfil": perfil,
                "receita_bruta_anual_brl": receita_anual,
                "percentual_receita_jan_fev_pct": pct_jan_fev,
                "folha_salarial_anual_brl": folha_anual,
                "rat_folha_pct": rat_folha,
                "fap": fap,
                "ano_referencia": int(ano_referencia) if ano_referencia is not None else None,
            }
        )
        res = calcular_funrural(payload, version_or_date=params_version)
        if as_json:
            _emit_json(res)
        else:
            _render_funrural(res)

    _run_safe(_exec)


@main.command("reforma-rural", help="Simulador da Reforma Tributária no campo (LC 214/2025).")
@click.option("--receita-anual", required=True, type=str, help="Receita bruta anual em R$.")
@click.option(
    "--tipo-pessoa",
    default="pf",
    type=click.Choice(["pf", "pj"]),
    show_default=True,
)
@click.option("--produtor-integrado", is_flag=True)
@click.option("--optar-regime-regular", is_flag=True)
@click.option(
    "--regime-produto",
    default="redutor_60",
    type=click.Choice(["redutor_60", "cesta_basica_zero", "aliquota_padrao"]),
    show_default=True,
)
@click.option("--pct-b2b", default="100", type=str, show_default=True)
@click.option("--insumos-anual", default="0", type=str, show_default=True)
@click.option("--aliquota-insumos", default=None, type=str)
@click.option("--custo-conformidade", default="0", type=str, show_default=True)
@click.option("--credito-presumido-c", default=None, type=str)
@click.option("--valor-operacao-cp", default=None, type=str)
@click.option("--params-version", default=None, type=str, help="Versão TOML ou data ISO.")
@click.option("--json", "as_json", is_flag=True, help="Emite saída JSON exata.")
def cmd_reforma_rural(
    receita_anual: str,
    tipo_pessoa: str,
    produtor_integrado: bool,
    optar_regime_regular: bool,
    regime_produto: str,
    pct_b2b: str,
    insumos_anual: str,
    aliquota_insumos: str | None,
    custo_conformidade: str,
    credito_presumido_c: str | None,
    valor_operacao_cp: str | None,
    params_version: str | None,
    as_json: bool,
) -> None:
    def _exec() -> None:
        payload = ReformaRuralInput.model_validate(
            {
                "tipo_pessoa": tipo_pessoa,
                "receita_bruta_anual_brl": receita_anual,
                "produtor_integrado": produtor_integrado,
                "optar_regime_regular": optar_regime_regular,
                "regime_produto": regime_produto,
                "percentual_vendas_b2b_coop_pct": pct_b2b,
                "insumos_tributados_anual_brl": insumos_anual,
                "aliquota_media_insumos_pct": aliquota_insumos,
                "custo_conformidade_anual_brl": custo_conformidade,
                "credito_presumido_c_pct": credito_presumido_c,
                "valor_operacao_credito_presumido_brl": valor_operacao_cp,
            }
        )
        res = calcular_reforma_rural(payload, version_or_date=params_version)
        if as_json:
            _emit_json(res)
        else:
            _render_reforma_rural(res)

    _run_safe(_exec)


@main.command("credito-safra", help="Plano Safra 2026/27, SAC/Price, PROAGRO e Garantia-Safra.")
@click.option("--code-muni", required=True, type=str, help="Código IBGE municipal (7 dígitos).")
@click.option("--area-ha", required=True, type=str, help="Área total do imóvel em hectares.")
@click.option("--renda-bruta-anual", required=True, type=str, help="RBA total em R$.")
@click.option("--pct-renda-agro", required=True, type=str, help="% da renda agropecuária.")
@click.option("--caf-ativo", is_flag=True, help="Possui CAF/DAP ativo (nunca informe o número).")
@click.option("--car-validado", is_flag=True, help="CAR validado (nunca informe o código).")
@click.option("--praticas-sustentaveis", is_flag=True)
@click.option("--linha", default=None, type=str, help="Código da linha Plano Safra.")
@click.option("--valor-financiado", default="0", type=str, show_default=True)
@click.option("--sistema", default="sac", type=click.Choice(["sac", "price"]), show_default=True)
@click.option("--prazo-meses", default=12, type=int, show_default=True)
@click.option("--carencia-meses", default=0, type=int, show_default=True)
@click.option(
    "--juros-carencia",
    default="pagar",
    type=click.Choice(["pagar", "capitalizar"]),
    show_default=True,
)
@click.option("--sem-descontos-sustentaveis", is_flag=True)
@click.option("--taxa-anual-override", default=None, type=str)
@click.option(
    "--proagro-regime",
    default="sequeiro",
    type=click.Choice(["sequeiro", "irrigado"]),
    show_default=True,
)
@click.option("--proagro-valor-custeio", default=None, type=str)
@click.option("--proagro-aliquota", default=None, type=str)
@click.option("--proagro-zarc", default=None, type=click.Choice(["sim", "nao"]))
@click.option("--proagro-foto-geo", is_flag=True)
@click.option("--proagro-prorrogacao", is_flag=True)
@click.option("--gs-area-plantada-ha", default=None, type=str)
@click.option("--gs-renda-mensal", default=None, type=str)
@click.option("--gs-aposentadoria-rural", default="0", type=str, show_default=True)
@click.option("--gs-cultura", default=None, type=str)
@click.option("--gs-perda-pct", default=None, type=str)
@click.option("--params-version", default=None, type=str, help="Versão TOML ou data ISO.")
@click.option("--json", "as_json", is_flag=True, help="Emite saída JSON exata.")
def cmd_credito_safra(
    code_muni: str,
    area_ha: str,
    renda_bruta_anual: str,
    pct_renda_agro: str,
    caf_ativo: bool,
    car_validado: bool,
    praticas_sustentaveis: bool,
    linha: str | None,
    valor_financiado: str,
    sistema: str,
    prazo_meses: int,
    carencia_meses: int,
    juros_carencia: str,
    sem_descontos_sustentaveis: bool,
    taxa_anual_override: str | None,
    proagro_regime: str,
    proagro_valor_custeio: str | None,
    proagro_aliquota: str | None,
    proagro_zarc: str | None,
    proagro_foto_geo: bool,
    proagro_prorrogacao: bool,
    gs_area_plantada_ha: str | None,
    gs_renda_mensal: str | None,
    gs_aposentadoria_rural: str,
    gs_cultura: str | None,
    gs_perda_pct: str | None,
    params_version: str | None,
    as_json: bool,
) -> None:
    def _exec() -> None:
        payload = CreditoSafraInput.model_validate(
            {
                "code_muni": code_muni,
                "area_total_ha": area_ha,
                "renda_bruta_anual_brl": renda_bruta_anual,
                "pct_renda_agropecuaria": pct_renda_agro,
                "possui_caf_ativo": caf_ativo,
                "possui_car_validado": car_validado,
                "adota_praticas_sustentaveis": praticas_sustentaveis,
                "linha_codigo": linha,
                "valor_financiado_brl": valor_financiado,
                "sistema_amortizacao": sistema,
                "prazo_total_meses": prazo_meses,
                "carencia_meses": carencia_meses,
                "juros_na_carencia": juros_carencia,
                "aplicar_descontos_sustentaveis": not sem_descontos_sustentaveis,
                "taxa_anual_override_pct": taxa_anual_override,
                "proagro_regime_hidrico": proagro_regime,
                "proagro_valor_custeio_brl": proagro_valor_custeio,
                "proagro_aliquota_pct": proagro_aliquota,
                "proagro_enquadrado_zarc": _parse_tri_bool(proagro_zarc),
                "proagro_foto_geoespacial_disponivel": proagro_foto_geo,
                "proagro_solicitacao_prorrogacao": proagro_prorrogacao,
                "area_plantada_garantia_safra_ha": gs_area_plantada_ha,
                "renda_familiar_mensal_brl": gs_renda_mensal,
                "aposentadoria_rural_mensal_brl": gs_aposentadoria_rural,
                "cultura_garantia_safra": gs_cultura,
                "perda_municipal_estimada_pct": gs_perda_pct,
            }
        )
        res = calcular_credito_safra(payload, version_or_date=params_version)
        if as_json:
            _emit_json(res)
        else:
            _render_credito_safra(res)

    _run_safe(_exec)


@main.command("terra-itr", help="Módulos Fiscais, Reserva Legal, pequena gleba e ITR exato.")
@click.option("--code-muni", required=True, type=str, help="Código IBGE municipal (7 dígitos).")
@click.option("--area-ha", required=True, type=str, help="Área total do imóvel em hectares.")
@click.option("--vtn-total", default=None, type=str, help="Valor da Terra Nua total em R$.")
@click.option("--area-app-rl", default="0", type=str, show_default=True)
@click.option("--area-outras-nao-trib", default="0", type=str, show_default=True)
@click.option("--area-utilizada", default="0", type=str, show_default=True)
@click.option("--possui-outro-imovel", is_flag=True)
@click.option("--nao-familiar", is_flag=True, help="Define exploração não exclusiva pela família.")
@click.option("--poligono-secas", default=None, type=click.Choice(["sim", "nao"]))
@click.option("--pantanal", default=None, type=click.Choice(["sim", "nao"]))
@click.option("--floresta-amazonia", default=None, type=click.Choice(["sim", "nao"]))
@click.option("--area-rl-existente", default=None, type=str)
@click.option("--params-version", default=None, type=str, help="Versão TOML ou data ISO.")
@click.option("--json", "as_json", is_flag=True, help="Emite saída JSON exata.")
def cmd_terra_itr(
    code_muni: str,
    area_ha: str,
    vtn_total: str | None,
    area_app_rl: str,
    area_outras_nao_trib: str,
    area_utilizada: str,
    possui_outro_imovel: bool,
    nao_familiar: bool,
    poligono_secas: str | None,
    pantanal: str | None,
    floresta_amazonia: str | None,
    area_rl_existente: str | None,
    params_version: str | None,
    as_json: bool,
) -> None:
    def _exec() -> None:
        payload = TerraItrInput.model_validate(
            {
                "code_muni": code_muni,
                "area_total_ha": area_ha,
                "vtn_total_brl": vtn_total,
                "area_app_rl_protegida_ha": area_app_rl,
                "area_outras_nao_tributaveis_ha": area_outras_nao_trib,
                "area_utilizada_ha": area_utilizada,
                "possui_outro_imovel": possui_outro_imovel,
                "exploracao_proprietario_ou_familia": not nao_familiar,
                "imovel_em_poligono_secas": _parse_tri_bool(poligono_secas),
                "imovel_no_pantanal": _parse_tri_bool(pantanal),
                "vegetacao_floresta_amazonia": _parse_tri_bool(floresta_amazonia),
                "area_rl_existente_ha": area_rl_existente,
            }
        )
        res = calcular_terra_itr(payload, version_or_date=params_version)
        if as_json:
            _emit_json(res)
        else:
            _render_terra_itr(res)

    _run_safe(_exec)


@main.command("irpf-lcdpr", help="IRPF Atividade Rural (Real vs. 20%), Lei 15.270 e LCDPR.")
@click.option("--receita-anual", required=True, type=str, help="Receita bruta anual em R$.")
@click.option("--despesas", required=True, type=str, help="Despesas custeio/investimento em R$.")
@click.option("--prejuizo-anterior", default="0", type=str, show_default=True)
@click.option("--outras-rendas", default="0", type=str, show_default=True)
@click.option("--parceria-condominio", is_flag=True, help="Aplica rateio por participacao.")
@click.option("--participacao-pct", default="100.00", type=str, show_default=True)
@click.option(
    "--versao-normativa",
    default="2027-01",
    type=click.Choice(["2026-12", "2027-01"]),
    show_default=True,
)
@click.option("--json", "as_json", is_flag=True, help="Emite saida JSON exata.")
def cmd_irpf_lcdpr(
    receita_anual: str,
    despesas: str,
    prejuizo_anterior: str,
    outras_rendas: str,
    parceria_condominio: bool,
    participacao_pct: str,
    versao_normativa: str,
    as_json: bool,
) -> None:
    def _exec() -> None:
        payload = IrpfLcdprInput.model_validate(
            {
                "receita_bruta_anual": receita_anual,
                "despesas_custeio_investimento": despesas,
                "prejuizo_acumulado_anterior": prejuizo_anterior,
                "outras_rendas_tributaveis_anuais": outras_rendas,
                "exploracao_em_parceria_ou_condominio": parceria_condominio,
                "percentual_participacao_pct": participacao_pct,
                "versao_normativa": versao_normativa,
            }
        )
        res = calcular_irpf_lcdpr(payload)
        if as_json:
            _emit_json(res)
        else:
            _render_irpf_lcdpr(res)

    _run_safe(_exec)


@main.command("calendario-campo", help="Calendario rural offline com exportacao .ics RFC 5545.")
@click.option(
    "--ano",
    default="2027",
    type=click.Choice(["2026", "2027"]),
    show_default=True,
)
@click.option(
    "--perfil",
    default="pf_contribuinte",
    type=click.Choice(["segurado_especial", "pf_contribuinte", "pj_rural"]),
    show_default=True,
)
@click.option("--receita-anual", default="0", type=str, show_default=True)
@click.option("--possui-empregados", is_flag=True)
@click.option("--garantia-safra", is_flag=True)
@click.option("--uf", default="MG", type=str, show_default=True)
@click.option("--dias-antecedencia", default=7, type=int, show_default=True)
@click.option("--sem-vespera", is_flag=True)
@click.option(
    "--versao-normativa",
    default="2027-01",
    type=click.Choice(["2026-12", "2027-01"]),
    show_default=True,
)
@click.option(
    "--ics-out",
    default=None,
    type=click.Path(path_type=Path),
    help="Caminho para salvar o arquivo .ics RFC 5545 (nao segue symlinks).",
)
@click.option("--json", "as_json", is_flag=True, help="Emite saida JSON exata.")
def cmd_calendario_campo(
    ano: str,
    perfil: str,
    receita_anual: str,
    possui_empregados: bool,
    garantia_safra: bool,
    uf: str,
    dias_antecedencia: int,
    sem_vespera: bool,
    versao_normativa: str,
    ics_out: Path | None,
    as_json: bool,
) -> None:
    def _exec() -> None:
        normalized_uf = uf.strip().upper()
        reason = detect_pii_in_string(normalized_uf)
        if reason is not None:
            raise ValueError(f"Entrada rejeitada pela politica Zero-PII: {reason}")
        if normalized_uf not in _VALID_UFS:
            raise ValueError("UF invalida. Use sigla de UF brasileira (ex.: MT, PE, RS).")
        payload = CalendarioCampoInput.model_validate(
            {
                "ano_calendario": int(ano),
                "perfil_produtor": perfil,
                "receita_bruta_anual": receita_anual,
                "possui_empregados": possui_empregados,
                "participa_garantia_safra": garantia_safra,
                "uf": normalized_uf,
                "dias_antecedencia": dias_antecedencia,
                "incluir_vespera": not sem_vespera,
                "versao_normativa": versao_normativa,
            }
        )
        res = gerar_calendario_campo(payload)
        if ics_out is not None:
            _write_ics_no_symlink(ics_out, res.ics_content)
        if as_json:
            _emit_json(res)
        else:
            _render_calendario_campo(res, ics_out=ics_out)

    _run_safe(_exec)


def _fmt_dec_br(value: object) -> str:
    return f"{value}".replace(".", ",")


def _render_contratos_agrarios(
    res: ContratoAgrarioResult,
    output_ics: Path | None = None,
) -> None:
    tp = res.teto_parceria
    ta = res.teto_arrendamento
    pr = res.prazo
    rs = res.risco_falsa_parceria
    cp = res.comparativo_irpf

    tipo_label = "Parceria Rural" if res.tipo_contrato == "parceria" else "Arrendamento Rural"
    click.echo(f"Contratos Agrários ({tipo_label})")
    click.echo(f"Parâmetros: {res.versao_parametros}{_format_provisional_tag(res.provisional)}")
    click.echo(
        f"Teto Parceria ({tp.modalidade}, {tp.alinea_legal}): "
        f"cota {_fmt_dec_br(tp.cota_informada_pct)}% vs. teto {_fmt_dec_br(tp.teto_legal_pct)}% | "
        f"{'EXCEDE (+' + _fmt_dec_br(tp.excesso_pp) + ' p.p.)' if tp.excede_teto else 'regular'}"
    )
    if ta.teto_anual_brl is not None and ta.valor_imovel_cadastral_brl is not None:
        status_arr = (
            f"EXCEDE (+{format_brl(ta.excesso_brl or 0)})" if ta.excede_teto else "dentro do teto"
        )
        click.echo(
            f"Teto Arrendamento ({_fmt_dec_br(ta.percentual_teto_pct)}% de "
            f"{format_brl(ta.valor_imovel_cadastral_brl)}): "
            f"{format_brl(ta.teto_anual_brl)}/ano | "
            f"valor informado: {format_brl(ta.valor_arrendamento_anual_brl)} | {status_arr}"
        )
    else:
        click.echo(
            f"Teto Arrendamento: {_fmt_dec_br(ta.percentual_teto_pct)}% do valor cadastral "
            "(informe --valor-imovel-cadastral para validar valor em R$)."
        )
    click.echo(
        f"Prazo mínimo ({pr.atividade_contrato}): {pr.prazo_minimo_anos} anos | "
        f"início {pr.data_inicio.strftime('%d/%m/%Y')} | "
        f"término mínimo {pr.data_fim_minima_legal.strftime('%d/%m/%Y')}"
    )
    if pr.data_fim_prevista is not None:
        cumpre_txt = "cumpre prazo mínimo" if pr.cumpre_prazo_minimo else "ABAIXO DO MÍNIMO LEGAL"
        click.echo(f"Término previsto: {pr.data_fim_prevista.strftime('%d/%m/%Y')} ({cumpre_txt})")
    click.echo(
        f"Notificação de retomada/preferência (-{pr.antecedencia_notificacao_meses} meses): "
        f"até {pr.data_limite_notificacao.strftime('%d/%m/%Y')} | "
        f"lembrete -{pr.lembrete_antecipado_dias} dias: "
        f"{pr.data_lembrete_antecipado.strftime('%d/%m/%Y')}"
    )
    click.echo(
        f"Risco de falsa parceria: {rs.nivel_risco.upper()} ({rs.pontuacao_fatores} fator(es))"
    )
    for motivo in rs.motivos:
        click.echo(f"  - {motivo}")
    click.echo(
        f"IRPF Arrendamento (aluguel PF): "
        f"{format_brl(cp.arrendamento_irpf_combinado.imposto_devido_brl)} "
        f"(isolado {format_brl(cp.arrendamento_irpf_isolado_brl)} | "
        f"alíq. efetiva {_fmt_dec_br(cp.arrendamento_aliquota_efetiva_isolada_pct)}%)"
    )
    click.echo(
        f"IRPF Parceria legítima ({cp.parceria_legitima.opcao_mais_vantajosa}): "
        f"{format_brl(cp.parceria_melhor_imposto_combinado_brl)} "
        f"(isolado {format_brl(cp.parceria_melhor_imposto_isolado_brl)} | "
        f"alíq. efetiva {_fmt_dec_br(cp.parceria_aliquota_efetiva_isolada_pct)}%)"
    )
    click.echo(
        f"Diferença estimada (arrendamento - parceria legítima): "
        f"{format_brl(cp.economia_parceria_legitima_brl)} ({cp.regime_mais_economico})"
    )
    click.echo(f"  * {cp.aviso_condicional_parceria}")
    if output_ics is not None and res.ics_filename is not None:
        click.echo(f"Arquivo .ics salvo em: {output_ics} ({res.ics_filename})")
    for alerta in res.alertas:
        click.echo(f"  ! {alerta}")
    click.echo(f"\nAviso: {res.aviso_legal}")


@main.command(
    "contratos-agrarios",
    help="Análise de Arrendamento vs. Parceria Rural (Estatuto da Terra e Dec. 59.566/1966).",
)
@click.option(
    "--tipo-contrato",
    default="parceria",
    type=click.Choice(["arrendamento", "parceria"]),
    show_default=True,
)
@click.option(
    "--modalidade-parceria",
    default="terra_nua",
    type=click.Choice(
        [
            "terra_nua",
            "terra_preparada",
            "terra_preparada_moradia",
            "conjunto_benfeitorias",
            "maquinas_insumos_cria",
            "pecuaria_ultra_extensiva",
        ]
    ),
    show_default=True,
)
@click.option("--cota-parte-pct", default="20.00", type=str, show_default=True)
@click.option(
    "--atividade",
    default="lavoura_temporaria",
    type=click.Choice(
        [
            "lavoura_temporaria",
            "pecuaria_pequeno_medio_porte",
            "parceria",
            "lavoura_permanente",
            "pecuaria_grande_porte",
            "exploracao_florestal",
        ]
    ),
    show_default=True,
)
@click.option("--data-inicio", required=True, type=str, help="Data inicial (YYYY-MM-DD).")
@click.option(
    "--data-fim-prevista", default=None, type=str, help="Data final prevista (YYYY-MM-DD)."
)
@click.option("--valor-imovel-cadastral", default=None, type=str, help="Valor cadastral em R$.")
@click.option("--arrendamento-parcial-intensivo", is_flag=True)
@click.option(
    "--valor-arrendamento-anual", default=None, type=str, help="Preço anual do arrendamento."
)
@click.option("--receita-anual", default="0", type=str, show_default=True)
@click.option("--despesas-anuais", default="0", type=str, show_default=True)
@click.option("--prejuizo-anterior", default="0", type=str, show_default=True)
@click.option("--outras-rendas", default="0", type=str, show_default=True)
@click.option("--pagamento-fixo-sem-risco", is_flag=True)
@click.option("--sem-partilha-prejuizo", is_flag=True)
@click.option("--subordinacao-trabalhista", is_flag=True)
@click.option(
    "--versao-normativa",
    default="2027-01",
    type=click.Choice(["2026-12", "2027-01"]),
    show_default=True,
)
@click.option(
    "--output-ics",
    default=None,
    type=click.Path(path_type=Path),
    help="Salva lembrete .ics RFC 5545 da notificação de 6 meses (não segue symlinks).",
)
@click.option("--json", "as_json", is_flag=True, help="Emite saída JSON exata.")
def cmd_contratos_agrarios(
    tipo_contrato: str,
    modalidade_parceria: str,
    cota_parte_pct: str,
    atividade: str,
    data_inicio: str,
    data_fim_prevista: str | None,
    valor_imovel_cadastral: str | None,
    arrendamento_parcial_intensivo: bool,
    valor_arrendamento_anual: str | None,
    receita_anual: str,
    despesas_anuais: str,
    prejuizo_anterior: str,
    outras_rendas: str,
    pagamento_fixo_sem_risco: bool,
    sem_partilha_prejuizo: bool,
    subordinacao_trabalhista: bool,
    versao_normativa: str,
    output_ics: Path | None,
    as_json: bool,
) -> None:
    def _exec() -> None:
        raw: dict[str, Any] = {
            "tipo_contrato": tipo_contrato,
            "modalidade_parceria": modalidade_parceria,
            "cota_parte_pct": cota_parte_pct,
            "atividade_contrato": atividade,
            "data_inicio": data_inicio,
            "data_fim_prevista": data_fim_prevista,
            "valor_imovel_cadastral_brl": valor_imovel_cadastral,
            "arrendamento_parcial_intensivo": arrendamento_parcial_intensivo,
            "valor_arrendamento_anual_brl": valor_arrendamento_anual,
            "receita_anual_brl": receita_anual,
            "despesas_anuais_brl": despesas_anuais,
            "prejuizo_acumulado_anterior_brl": prejuizo_anterior,
            "outras_rendas_tributaveis_anuais_brl": outras_rendas,
            "pagamento_fixo_sem_risco": pagamento_fixo_sem_risco,
            "partilha_prejuizo_caso_fortuito": not sem_partilha_prejuizo,
            "subordinacao_trabalhista": subordinacao_trabalhista,
            "incluir_ics": True,
            "versao_normativa": versao_normativa,
        }
        payload = ContratoAgrarioInput.model_validate(raw)
        res = analisar_contrato_agrario(payload)
        if output_ics is not None and res.ics_content is not None:
            _write_ics_no_symlink(output_ics, res.ics_content, flag_name="--output-ics")
        if as_json:
            _emit_json(res)
        else:
            _render_contratos_agrarios(res, output_ics=output_ics)

    _run_safe(_exec)


def _render_pf_vs_pj_rural(res: PfVsPjRuralResult) -> None:
    pf = res.cenario_pf
    lp = res.cenario_pj_lucro_presumido
    lr = res.cenario_pj_lucro_real
    pl = res.pro_labore_inss
    pe = res.ponto_equilibrio_lp_lr

    click.echo("Comparador PF vs. PJ Rural")
    click.echo(f"Parâmetros: {res.versao_parametros}{_format_provisional_tag(res.provisional)}")
    if res.perda_isencao_pf_3_6m:
        click.echo(
            "Atenção: o comparativo projeta a PJ no regime regular contribuinte de CBS/IBS em "
            "2027, sem a faixa não contribuinte da PF "
            f"(< {format_brl(res.limite_nao_contribuinte_pf_brl)}/ano, "
            "LC nº 214/2025, art. 164)."
        )
    click.echo("")
    click.echo("Ranking lado a lado (menor carga total anual):")
    for item in res.ranking:
        click.echo(
            f"  {item.posicao}º {item.nome}: {format_brl(item.carga_total_brl)} "
            f"({_fmt_dec_br(item.aliquota_efetiva_pct)}% da receita) | "
            f"lucro líquido {format_brl(item.lucro_liquido_estimado_brl)} | "
            f"dif. vs. vencedor {format_brl(item.diferenca_vs_vencedor_brl)}"
        )
    click.echo(
        f"Economia do vencedor: {format_brl(res.economia_vs_segundo_brl)} vs. 2º colocado | "
        f"{format_brl(res.economia_vs_pf_brl)} vs. PF."
    )
    click.echo("")
    click.echo(
        f"PF Rural: IRPF ({pf.opcao_irpf}) {format_brl(pf.irpf_rural_melhor_brl)} + "
        f"FUNRURAL ({pf.opcao_funrural}) {format_brl(pf.funrural_melhor_brl)} + "
        f"IBS/CBS {format_brl(pf.ibs_cbs_pf_brl)} = {format_brl(pf.carga_total_brl)}"
    )
    click.echo(
        f"PJ Lucro Presumido: IRPJ {format_brl(lp.irpj_total_brl)} "
        f"(adic. {format_brl(lp.irpj_adicional_brl)}) + CSLL {format_brl(lp.csll_brl)} + "
        f"FUNRURAL ({lp.opcao_funrural}) {format_brl(lp.funrural_melhor_brl)} + "
        f"Consumo {format_brl(lp.consumo_brl)} + "
        f"INSS pró-labore (patr.+ind.) "
        f"{format_brl(lp.inss_patronal_pro_labore_brl + lp.inss_socios_individual_brl)} + "
        f"IRRF div. {format_brl(lp.dividendos.irrf_anual_total_brl)} = "
        f"{format_brl(lp.carga_total_brl)}"
    )
    click.echo(
        f"PJ Lucro Real: IRPJ {format_brl(lr.irpj_total_brl)} "
        f"(adic. {format_brl(lr.irpj_adicional_brl)}) + CSLL {format_brl(lr.csll_brl)} + "
        f"FUNRURAL ({lr.opcao_funrural}) {format_brl(lr.funrural_melhor_brl)} + "
        f"Consumo {format_brl(lr.consumo_brl)} + "
        f"INSS pró-labore (patr.+ind.) "
        f"{format_brl(lr.inss_patronal_pro_labore_brl + lr.inss_socios_individual_brl)} + "
        f"IRRF div. {format_brl(lr.dividendos.irrf_anual_total_brl)} = "
        f"{format_brl(lr.carga_total_brl)}"
    )
    click.echo(
        f"Pró-labore ({pl.num_socios} sócio(s)): "
        f"{format_brl(pl.pro_labore_mensal_por_socio_brl)}/mês/sócio | "
        f"INSS individual {format_brl(pl.inss_individual_anual_total_brl)}/ano | "
        f"INSS patronal {format_brl(pl.inss_patronal_pro_labore_anual_brl)}/ano"
    )
    click.echo(f"Ponto de equilíbrio LP vs. LR: {pe.nota}")
    if res.custos_omitidos:
        click.echo("")
        click.echo("Custos e tributos fora da simulação:")
        for custo in res.custos_omitidos:
            click.echo(f"  - {custo}")
    if res.alertas:
        click.echo("")
        click.echo("Alertas:")
        for alerta in res.alertas:
            click.echo(f"  - {alerta}")
    click.echo("")
    click.echo(f"Aviso: {res.aviso_legal}")


@main.command(
    "pf-vs-pj-rural",
    help=(
        "Comparador integrado PF vs. PJ Rural (Lucro Presumido LC 224 vs. Lucro Real, "
        "FUNRURAL, CBS/IBS 2027 e dividendos Lei 15.270/2025)."
    ),
)
@click.option("--receita", required=True, type=str, help="Receita bruta anual em R$.")
@click.option(
    "--despesas",
    default="0.00",
    show_default=True,
    type=str,
    help=(
        "Despesas dedutíveis anuais em R$ (exclua folha, pró-labore, FUNRURAL/SENAR, "
        "INSS patronal e tributos sobre consumo apurados pelo motor)."
    ),
)
@click.option(
    "--folha",
    default="0.00",
    show_default=True,
    type=str,
    help="Folha salarial anual de empregados em R$ (sem pró-labore).",
)
@click.option(
    "--insumos",
    default="0.00",
    show_default=True,
    type=str,
    help="Insumos anuais creditáveis (CBS/IBS 2027 / PIS-COFINS 2026) em R$.",
)
@click.option("--socios", default=1, show_default=True, type=int, help="Quantidade de sócios.")
@click.option(
    "--pro-labore-mensal",
    default="0.00",
    show_default=True,
    type=str,
    help="Pró-labore mensal bruto por sócio em R$.",
)
@click.option(
    "--outras-rendas",
    default="0.00",
    show_default=True,
    type=str,
    help="Outras rendas tributáveis anuais PF em R$.",
)
@click.option(
    "--prejuizo-anterior",
    default="0.00",
    show_default=True,
    type=str,
    help="Prejuízo rural acumulado de anos anteriores em R$.",
)
@click.option(
    "--regime-produto",
    default="redutor_60",
    show_default=True,
    type=click.Choice(["redutor_60", "cesta_basica_zero", "aliquota_padrao"]),
    help="Regime predominante da produção no IBS/CBS (2027).",
)
@click.option(
    "--aliquota-insumos-pct",
    default=None,
    type=str,
    help="Alíquota média efetiva de IBS/CBS sobre insumos (%).",
)
@click.option(
    "--aliquota-zero-pis-cofins",
    is_flag=True,
    help="Em 2026-12, aplica alíquota zero de PIS/COFINS.",
)
@click.option(
    "--nao-distribuir-lucros",
    is_flag=True,
    help="Não simula distribuição mensal de lucros aos sócios.",
)
@click.option("--rat-folha-pct", default=None, type=str, help="Alíquota RAT/GILRAT (0 a 3%).")
@click.option("--fap", default=None, type=str, help="FAP (0,5 a 2,0).")
@click.option(
    "--pct-receita-jan-fev",
    default=None,
    type=str,
    help="Percentual da receita em jan-fev (None = linear 2/12).",
)
@click.option(
    "--versao",
    "versao_normativa",
    default="2027-01",
    show_default=True,
    type=click.Choice(["2026-12", "2027-01"]),
    help="Versão normativa TOML.",
)
@click.option("--json", "as_json", is_flag=True, help="Emite saída JSON exata.")
def cmd_pf_vs_pj_rural(
    receita: str,
    despesas: str,
    folha: str,
    insumos: str,
    socios: int,
    pro_labore_mensal: str,
    outras_rendas: str,
    prejuizo_anterior: str,
    regime_produto: str,
    aliquota_insumos_pct: str | None,
    aliquota_zero_pis_cofins: bool,
    nao_distribuir_lucros: bool,
    rat_folha_pct: str | None,
    fap: str | None,
    pct_receita_jan_fev: str | None,
    versao_normativa: str,
    as_json: bool,
) -> None:
    def _exec() -> None:
        raw: dict[str, Any] = {
            "receita_bruta_anual_brl": receita,
            "despesas_dedutiveis_anual_brl": despesas,
            "folha_salarial_anual_brl": folha,
            "insumos_creditaveis_anual_brl": insumos,
            "num_socios": socios,
            "pro_labore_mensal_por_socio_brl": pro_labore_mensal,
            "outras_rendas_pf_anuais_brl": outras_rendas,
            "prejuizo_acumulado_anterior_brl": prejuizo_anterior,
            "regime_produto_reforma": regime_produto,
            "aliquota_media_insumos_pct": aliquota_insumos_pct,
            "aliquota_zero_pis_cofins": aliquota_zero_pis_cofins,
            "distribuir_lucros_mensalmente": not nao_distribuir_lucros,
            "rat_folha_pct": rat_folha_pct,
            "fap": fap,
            "percentual_receita_jan_fev_pct": pct_receita_jan_fev,
            "versao_normativa": versao_normativa,
        }
        payload = PfVsPjRuralInput.model_validate(raw)
        res = comparar_pf_vs_pj_rural(payload)
        if as_json:
            _emit_json(res)
        else:
            _render_pf_vs_pj_rural(res)

    _run_safe(_exec)


def _render_renegociacao_credito(res: RenegociacaoCreditoResult) -> None:
    status_map = {
        "elegivel_com_requisitos": "ELEGÍVEL COM REQUISITOS PREENCHIDOS",
        "elegivel_com_ressalvas": "ELEGÍVEL COM RESSALVAS / PENDÊNCIAS",
        "nao_enquadrado": "NÃO ENQUADRADO NO MCR 2-6-4",
    }
    click.echo(
        f"Renegociação & Alongamento Rural (MCR 2-6-4 / Súmula 298 STJ) - "
        f"{res.municipio_nome}/{res.municipio_uf} (IBGE {res.code_muni})"
    )
    click.echo(f"Parâmetros: {res.versao_parametros}{_format_provisional_tag(res.provisional)}")
    click.echo(f"Enquadramento MCR 2-6-4: {status_map[res.status_enquadramento]}")
    if res.hipoteses_atendidas:
        click.echo(f"Hipóteses legais ({res.hipoteses_atendidas_count}):")
        for item in res.hipoteses_atendidas:
            click.echo(f"  - {item}")
    else:
        click.echo("Hipóteses legais (0): nenhuma selecionada.")
    cap_txt = "Sim" if res.capacidade_pagamento_futura else "Não / Pendente"
    if res.protocolo_antes_vencimento is True:
        prot_txt = "Sim (antes do vencimento)"
    elif res.protocolo_antes_vencimento is False:
        prot_txt = "NÃO (vencimento no mesmo dia ou ultrapassado)"
    else:
        prot_txt = "Pendente de confirmação"
    click.echo(f"Capacidade de pagamento futura: {cap_txt} | Protocolo prévio: {prot_txt}")
    if res.dias_ate_vencimento is not None:
        click.echo(f"Diferença até o vencimento: {res.dias_ate_vencimento} dia(s)")
    click.echo(f"\n{res.resumo_sumula_298}")

    ctx = res.contexto_climatico
    click.echo(f"\nContexto climático municipal (S2iD/DOU): {ctx.resumo_contexto}")

    sim = res.simulacao_alongada
    click.echo(
        f"\nNovo cronograma alongado ({sim.sistema_amortizacao.upper()}, "
        f"{sim.prazo_total_meses} meses, carência {sim.carencia_meses}m "
        f"[{sim.juros_na_carencia}]):"
    )
    click.echo(
        f"  Saldo alongado: {format_brl(sim.valor_financiado_brl)} | "
        f"Taxa efetiva: {format(sim.taxa_efetiva_anual_pct, 'f').replace('.', ',')}% a.a. "
        f"({format(sim.taxa_efetiva_mensal_pct, 'f').replace('.', ',')}% a.m.)"
    )
    click.echo(
        f"  1ª prestação (amort.): {format_brl(sim.primeira_prestacao_amortizacao_brl)} | "
        f"Última: {format_brl(sim.ultima_prestacao_brl)}"
    )
    click.echo(
        f"  Juros totais no alongamento: {format_brl(sim.total_juros_brl)} | "
        f"Total pago: {format_brl(sim.total_pago_brl)}"
    )

    comp = res.comparativo_inadimplencia
    click.echo(
        "\nComparativo 12 meses — Juros Contratuais vs. Inadimplência (estimativa educativa):"
    )
    taxa_contr_br = format(comp.taxa_contratual_anual_pct, "f").replace(".", ",")
    taxa_mora_br = format(comp.taxa_inadimplencia_anual_pct, "f").replace(".", ",")
    multa_br = format(comp.multa_atraso_pct, "f").replace(".", ",")
    click.echo(
        f"  Juros contratuais ({taxa_contr_br}% a.a.): {format_brl(comp.juros_contratuais_12m_brl)}"
    )
    click.echo(
        f"  Juros de mora ({taxa_mora_br}% a.a.): "
        f"{format_brl(comp.juros_mora_inadimplencia_12m_brl)} + "
        f"Multa ({multa_br}% sobre "
        f"{format_brl(comp.base_calculo_multa_brl)}): {format_brl(comp.multa_atraso_brl)}"
    )
    click.echo(
        f"  Total inadimplência 12m: {format_brl(comp.encargos_inadimplencia_12m_total_brl)} | "
        f"Diferença estimada: {format_brl(comp.economia_estimada_12m_brl)}"
    )
    click.echo(f"  Nota: {comp.nota_cenario_ilustrativo}")

    click.echo(f"\nNota extraordinária 2026/2027: {res.nota_extraordinaria_2026.resumo}")

    click.echo("\nChecklist documental (protocolar ANTES do vencimento):")
    for idx, step in enumerate(res.checklist_documental, start=1):
        click.echo(f"  {idx}. {step}")

    if res.alertas:
        click.echo("\nAlertas:")
        for alerta in res.alertas:
            click.echo(f"  ! {alerta}")

    click.echo(f"\nAviso legal: {res.aviso_legal}")


@main.command(
    "renegociacao-credito",
    help="Avalia alongamento de crédito rural (MCR 2-6-4 / Súmula 298 STJ) e simula SAC/Price.",
)
@click.option("--codigo-ibge", required=True, type=str, help="Código IBGE municipal (7 dígitos).")
@click.option("--saldo-devedor", required=True, type=str, help="Saldo devedor em R$.")
@click.option(
    "--valor-parcela",
    default=None,
    type=str,
    help="Valor opcional da parcela vencendo em R$ (base da multa de atraso).",
)
@click.option("--taxa-anual", required=True, type=str, help="Taxa contratual efetiva (% a.a.).")
@click.option("--prazo-anos", default=5, show_default=True, type=int, help="Novo prazo em anos.")
@click.option("--carencia-anos", default=1, show_default=True, type=int, help="Carência em anos.")
@click.option(
    "--sistema",
    default="sac",
    show_default=True,
    type=click.Choice(["sac", "price"]),
    help="Sistema de amortização.",
)
@click.option(
    "--juros-carencia",
    default="pagar",
    show_default=True,
    type=click.Choice(["pagar", "capitalizar"]),
    help="Tratamento dos juros durante a carência.",
)
@click.option(
    "--dificuldade-comercializacao",
    is_flag=True,
    help="Marca hipótese legal de dificuldade temporária de comercialização.",
)
@click.option(
    "--frustracao-safra",
    is_flag=True,
    help="Marca hipótese legal de frustração de safra por fatores adversos.",
)
@click.option(
    "--ocorrencia-prejudicial",
    is_flag=True,
    help="Marca hipótese legal de ocorrência prejudicial à exploração.",
)
@click.option(
    "--capacidade-futura",
    is_flag=True,
    help="Confirma existência de capacidade de pagamento futura (fluxo de caixa).",
)
@click.option(
    "--data-vencimento",
    default=None,
    type=str,
    help="Data de vencimento da parcela (YYYY-MM-DD).",
)
@click.option(
    "--data-protocolo",
    default=None,
    type=str,
    help="Data prevista do protocolo formal (YYYY-MM-DD).",
)
@click.option(
    "--protocolo-antes",
    default=None,
    type=click.Choice(["sim", "nao"]),
    help=(
        "Informa se o protocolo ocorrerá antes do vencimento "
        "(ignorado se ambas as datas forem dadas)."
    ),
)
@click.option(
    "--taxa-inadimplencia",
    default=None,
    type=str,
    help="Taxa anual ilustrativa de mora/inadimplência (% a.a.).",
)
@click.option(
    "--multa-atraso",
    default=None,
    type=str,
    help="Percentual ilustrativo de multa de atraso (%).",
)
@click.option(
    "--vinculado-zarc-proagro",
    is_flag=True,
    help="Operação de custeio vinculada a ZARC/PROAGRO (Res. CMN nº 5.315/2026).",
)
@click.option("--versao", default=None, type=str, help="Versão normativa (ex.: 2026-12, 2027-01).")
@click.option("--json", "as_json", is_flag=True, help="Emite saída JSON exata.")
def cmd_renegociacao_credito(
    codigo_ibge: str,
    saldo_devedor: str,
    valor_parcela: str | None,
    taxa_anual: str,
    prazo_anos: int,
    carencia_anos: int,
    sistema: str,
    juros_carencia: str,
    dificuldade_comercializacao: bool,
    frustracao_safra: bool,
    ocorrencia_prejudicial: bool,
    capacidade_futura: bool,
    data_vencimento: str | None,
    data_protocolo: str | None,
    protocolo_antes: str | None,
    taxa_inadimplencia: str | None,
    multa_atraso: str | None,
    vinculado_zarc_proagro: bool,
    versao: str | None,
    as_json: bool,
) -> None:
    def _exec() -> None:
        raw: dict[str, Any] = {
            "code_muni": codigo_ibge,
            "saldo_devedor_brl": saldo_devedor,
            "valor_parcela_vencendo_brl": valor_parcela,
            "taxa_contratual_anual_pct": taxa_anual,
            "prazo_anos": prazo_anos,
            "carencia_anos": carencia_anos,
            "sistema_amortizacao": sistema,
            "juros_na_carencia": juros_carencia,
            "dificuldade_comercializacao": dificuldade_comercializacao,
            "frustracao_safra": frustracao_safra,
            "ocorrencia_prejudicial": ocorrencia_prejudicial,
            "capacidade_pagamento_futura": capacidade_futura,
            "data_vencimento_parcela": _parse_iso_date(data_vencimento),
            "data_protocolo_previsto": _parse_iso_date(data_protocolo),
            "protocolo_antes_vencimento": _parse_tri_bool(protocolo_antes),
            "taxa_inadimplencia_anual_pct": taxa_inadimplencia,
            "multa_atraso_pct": multa_atraso,
            "vinculado_zarc_proagro": vinculado_zarc_proagro,
        }
        payload = RenegociacaoCreditoInput.model_validate(raw)
        res = avaliar_renegociacao_credito(payload, version_or_date=versao)
        if as_json:
            _emit_json(res)
        else:
            _render_renegociacao_credito(res)

    _run_safe(_exec)


def _render_romaneio_graos(res: RomaneioGraosResult) -> None:
    click.echo(
        f"Conferência de Romaneio & Desconto de Grãos — {res.enquadramento_mapa.cultura_nome}"
    )
    click.echo(
        f"Parâmetros: {res.versao_parametros}{_format_provisional_tag(res.provisional)} | "
        f"Norma: {res.enquadramento_mapa.norma}"
    )
    click.echo(
        f"Modo: {res.modo_desconto} | Ordem: {res.ordem_aplicacao} | "
        f"Saca: {_fmt_dec_br(res.saca_kg)} kg"
    )
    click.echo("\nResumo de Pesos e Sacas:")
    click.echo(
        f"  Peso bruto: {_fmt_dec_br(res.peso_bruto_kg)} kg | "
        f"Tara: {_fmt_dec_br(res.tara_kg)} kg | "
        f"Peso da carga: {_fmt_dec_br(res.peso_carga_kg)} kg "
        f"({_fmt_dec_br(res.sacas_carga)} sc)"
    )
    click.echo(
        f"  Desconto total: {_fmt_dec_br(res.desconto_total_kg)} kg "
        f"({_fmt_dec_br(res.desconto_total_pct)}% | {_fmt_dec_br(res.sacas_descontadas)} sc)"
    )
    click.echo(
        f"  PESO LÍQUIDO: {_fmt_dec_br(res.peso_liquido_kg)} kg "
        f"({_fmt_dec_br(res.sacas_liquidas)} sc)"
    )
    if (
        res.preco_saca_brl is not None
        and res.valor_bruto_carga_brl is not None
        and res.valor_descontado_brl is not None
        and res.valor_liquido_brl is not None
    ):
        click.echo(
            f"  Financeiro (saca {format_brl(res.preco_saca_brl)}): "
            f"Bruto {format_brl(res.valor_bruto_carga_brl)} | "
            f"Desconto {format_brl(res.valor_descontado_brl)} | "
            f"Líquido {format_brl(res.valor_liquido_brl)}"
        )

    click.echo("\nÍndices Apurados vs. Base:")
    click.echo(
        f"  Umidade: {_fmt_dec_br(res.umidade_apurada_pct)}% "
        f"(base {_fmt_dec_br(res.umidade_base_pct)}%) -> "
        f"QU {_fmt_dec_br(res.quebra_umidade_pct_precisa)}%"
    )
    click.echo(
        f"  Impureza: {_fmt_dec_br(res.impureza_apurada_pct)}% "
        f"(base {_fmt_dec_br(res.impureza_base_pct)}%) -> "
        f"excesso {_fmt_dec_br(res.excesso_impureza_pct)}%"
    )
    click.echo(
        f"  Avariados: {_fmt_dec_br(res.avariados_apurada_pct)}% "
        f"(base {_fmt_dec_br(res.avariados_base_pct)}%) -> "
        f"excesso {_fmt_dec_br(res.excesso_avariados_pct)}%"
    )
    if res.meses_armazenagem > 0:
        click.echo(
            f"  Quebra técnica: {_fmt_dec_br(res.quebra_tecnica_mensal_pct)}%/mês x "
            f"{res.meses_armazenagem} mês(es) -> "
            f"acumulada {_fmt_dec_br(res.quebra_tecnica_acumulada_pct)}%"
        )

    click.echo("\nEtapas de Desconto:")
    for etapa in res.etapas:
        click.echo(
            f"  - {etapa.etapa}: {_fmt_dec_br(etapa.peso_antes_kg)} kg -> "
            f"-{_fmt_dec_br(etapa.desconto_kg)} kg ({_fmt_dec_br(etapa.taxa_pct_precisa)}%) -> "
            f"{_fmt_dec_br(etapa.peso_depois_kg)} kg"
        )

    comp = res.comparativo_cascata_linear
    diff_brl = (
        f" | {format_brl(comp.diferenca_cascata_vs_linear_brl)}"
        if comp.diferenca_cascata_vs_linear_brl is not None
        else ""
    )
    click.echo(
        f"\nComparativo Cascata vs. Linear: cascata {_fmt_dec_br(comp.peso_liquido_cascata_kg)} kg "
        f"vs. linear {_fmt_dec_br(comp.peso_liquido_linear_kg)} kg "
        f"(diferença +{_fmt_dec_br(comp.diferenca_cascata_vs_linear_kg)} kg | "
        f"{_fmt_dec_br(comp.diferenca_cascata_vs_linear_sacas)} sc{diff_brl})"
    )

    click.echo(f"\nConferência com romaneio ({res.conferencia.status_conferencia}):")
    click.echo(f"  {res.conferencia.resumo}")
    if res.conferencia.divergencia_brl is not None:
        click.echo(f"  Divergência financeira: {format_brl(res.conferencia.divergencia_brl)}")

    if res.alertas:
        click.echo("\nAlertas:")
        for alerta in res.alertas:
            click.echo(f"  ! {alerta}")

    click.echo(f"\nAviso legal: {res.aviso_legal}")


@main.command(
    "romaneio-graos",
    help="Confere descontos de umidade, impureza, avariados e quebra técnica em romaneio.",
)
@click.option(
    "--cultura",
    required=True,
    type=click.Choice(["soja", "milho", "arroz", "feijao", "trigo"]),
    help="Cultura do lote.",
)
@click.option("--peso-bruto", required=True, type=str, help="Peso bruto da carga (kg).")
@click.option("--tara", default="0.00", show_default=True, type=str, help="Tara do veículo (kg).")
@click.option("--umidade", required=True, type=str, help="Umidade apurada (%).")
@click.option("--impureza", default="0.00", show_default=True, type=str, help="Impureza (%).")
@click.option("--avariados", default="0.00", show_default=True, type=str, help="Avariados (%).")
@click.option(
    "--ardidos",
    default="0.00",
    show_default=True,
    type=str,
    help="Ardidos/queimados (%) — apenas alerta, sem dupla contagem.",
)
@click.option(
    "--esverdeados",
    default="0.00",
    show_default=True,
    type=str,
    help="Esverdeados (%) — apenas alerta.",
)
@click.option(
    "--quebrados",
    default="0.00",
    show_default=True,
    type=str,
    help="Quebrados/partidos (%) — apenas alerta.",
)
@click.option(
    "--modo",
    default="cascata",
    show_default=True,
    type=click.Choice(["cascata", "linear"]),
    help="Modo de desconto.",
)
@click.option(
    "--ordem",
    default="umidade_impureza_avariados",
    show_default=True,
    type=click.Choice(["umidade_impureza_avariados", "impureza_umidade_avariados"]),
    help="Ordem de aplicação das etapas na cascata.",
)
@click.option("--umidade-base", default=None, type=str, help="Umidade base contratual (%).")
@click.option("--impureza-base", default=None, type=str, help="Impureza base contratual (%).")
@click.option("--avariados-base", default=None, type=str, help="Avariados base contratual (%).")
@click.option(
    "--quebra-tecnica-mensal",
    default=None,
    type=str,
    help="Quebra técnica mensal composta (% a.m., padrão TOML 0,30).",
)
@click.option(
    "--meses-armazenagem",
    default=0,
    show_default=True,
    type=int,
    help="Meses de armazenagem (0 a 60).",
)
@click.option("--preco-saca", default=None, type=str, help="Preço da saca de 60 kg (R$).")
@click.option(
    "--peso-romaneio",
    default=None,
    type=str,
    help="Peso líquido informado no romaneio (kg) para conferência.",
)
@click.option(
    "--competencia",
    default=None,
    type=click.Choice(["2026-12", "2027-01"]),
    help="Versão normativa opcional.",
)
@click.option("--json", "as_json", is_flag=True, help="Emite saída JSON exata.")
def cmd_romaneio_graos(
    cultura: str,
    peso_bruto: str,
    tara: str,
    umidade: str,
    impureza: str,
    avariados: str,
    ardidos: str,
    esverdeados: str,
    quebrados: str,
    modo: str,
    ordem: str,
    umidade_base: str | None,
    impureza_base: str | None,
    avariados_base: str | None,
    quebra_tecnica_mensal: str | None,
    meses_armazenagem: int,
    preco_saca: str | None,
    peso_romaneio: str | None,
    competencia: str | None,
    as_json: bool,
) -> None:
    def _exec() -> None:
        raw: dict[str, Any] = {
            "cultura": cultura,
            "peso_bruto_kg": peso_bruto,
            "tara_kg": tara,
            "umidade_pct": umidade,
            "impureza_pct": impureza,
            "avariados_pct": avariados,
            "ardidos_pct": ardidos,
            "esverdeados_pct": esverdeados,
            "quebrados_pct": quebrados,
            "modo_desconto": modo,
            "ordem_aplicacao": ordem,
            "umidade_base_pct": umidade_base,
            "impureza_base_pct": impureza_base,
            "avariados_base_pct": avariados_base,
            "quebra_tecnica_mensal_pct": quebra_tecnica_mensal,
            "meses_armazenagem": meses_armazenagem,
            "preco_saca_brl": preco_saca,
            "peso_liquido_romaneio_kg": peso_romaneio,
            "competencia": competencia,
        }
        payload = RomaneioGraosInput.model_validate(raw)
        res = conferir_romaneio_graos(payload, version_or_date=competencia)
        if as_json:
            _emit_json(res)
        else:
            _render_romaneio_graos(res)

    _run_safe(_exec)


def _render_pecuaria(res: PecuariaResult) -> None:
    muni_lbl = (
        f" — {res.municipio_nome}/{res.municipio_uf} (IBGE {res.code_muni})"
        if res.municipio_nome is not None
        else ""
    )
    click.echo(
        f"Pecuária (Corte & Leite) + Lotação ITR{muni_lbl} "
        f"[v{res.versao_parametros}{' - provisório' if res.provisional else ''}]"
    )
    click.echo("-" * 72)
    click.echo(
        f"Rebanho total: {res.cabecas_totais} cabeças "
        f"(grande porte: {res.cabecas_grande_porte} | médio porte: {res.cabecas_medio_porte})"
    )
    click.echo(
        f"Manejo (Embrapa, 1 UA = {format(res.ua_referencia_kg, 'f').replace('.', ',')} kg PV): "
        f"{format(res.ua_total, 'f').replace('.', ',')} UA | "
        f"{format(res.ua_por_ha, 'f').replace('.', ',')} UA/ha"
    )
    click.echo(
        f"ITR (IN SRF 256/2002): "
        f"{format(res.cabecas_ajustadas_itr, 'f').replace('.', ',')} cab. ajustadas | "
        f"{format(res.lotacao_itr_cab_ha, 'f').replace('.', ',')} cab. ajust./ha"
    )
    lot = res.lotacao_itr
    click.echo(f"\nRegra de lotação mínima do ITR ({lot.regiao_itr}):")
    click.echo(f"  - {lot.motivo_enquadramento}")
    click.echo(
        f"  - Índice mínimo ({lot.indice_origem}): "
        f"{format(lot.indice_lotacao_minimo_cab_ha, 'f').replace('.', ',')} cab. ajust./ha"
    )
    click.echo(
        f"  - Pastagem declarada: "
        f"{format(lot.area_pastagem_declarada_ha, 'f').replace('.', ',')} ha | "
        f"Calculada: {format(lot.area_pastagem_calculada_ha, 'f').replace('.', ',')} ha | "
        f"Aceita no ITR: {format(lot.area_pastagem_aceita_itr_ha, 'f').replace('.', ',')} ha"
    )
    if lot.excedente_pastagem_nao_aceita_ha > Decimal("0"):
        click.echo(
            "  - Pastagem não aceita: "
            f"{format(lot.excedente_pastagem_nao_aceita_ha, 'f').replace('.', ',')} ha"
        )
    if res.impacto_gu_itr is not None:
        imp = res.impacto_gu_itr
        click.echo("\nImpacto no Grau de Utilização (GU) / ITR:")
        click.echo(
            f"  - GU declarado: {format(imp.gu_declarado_pct, 'f').replace('.', ',')}% "
            f"(faixa {imp.faixa_gu_declarada}) -> GU aceito: "
            f"{format(imp.gu_aceito_itr_pct, 'f').replace('.', ',')}% "
            f"(faixa {imp.faixa_gu_aceita_itr})"
        )
        if (
            imp.aliquota_itr_declarada_pct is not None
            and imp.aliquota_itr_aceita_itr_pct is not None
        ):
            click.echo(
                f"  - Alíquota ITR: "
                f"{format(imp.aliquota_itr_declarada_pct, 'f').replace('.', ',')}% -> "
                f"{format(imp.aliquota_itr_aceita_itr_pct, 'f').replace('.', ',')}%"
            )
        if imp.impacto_itr_brl is not None and imp.itr_declarado_estimado_brl is not None:
            click.echo(
                f"  - ITR estimado: {format_brl(imp.itr_declarado_estimado_brl)} -> "
                f"{format_brl(imp.itr_aceito_estimado_brl or Decimal('0'))} "
                f"(impacto: {format_brl(imp.impacto_itr_brl)})"
            )
    if res.boi_gordo is not None:
        bg = res.boi_gordo
        click.echo("\nBoi Gordo (@ = 15 kg de carcaça):")
        click.echo(
            f"  - Lote: {bg.quantidade_cabecas_venda} cab. | "
            f"Peso pós-quebra: {format(bg.peso_vivo_pos_quebra_kg, 'f').replace('.', ',')} kg | "
            f"Carcaça: {format(bg.peso_carcaca_kg, 'f').replace('.', ',')} kg"
        )
        click.echo(
            f"  - Arrobas líquidas: {format(bg.arrobas_liquidas_cab, 'f').replace('.', ',')} @/cab "
            f"| Total: {format(bg.arrobas_liquidas_lote, 'f').replace('.', ',')} @"
        )
        click.echo(f"  - Receita bruta do lote: {format_brl(bg.receita_bruta_lote_brl)}")
        if bg.margem_lote_brl is not None:
            click.echo(f"  - Margem do lote: {format_brl(bg.margem_lote_brl)}")
        if bg.arrobas_por_ha is not None:
            click.echo(
                f"  - Produtividade: {format(bg.arrobas_por_ha, 'f').replace('.', ',')} @/ha | "
                f"Receita/ha: {format_brl(bg.receita_por_ha_brl or Decimal('0'))}"
            )
    if res.leite is not None:
        lt = res.leite
        click.echo(f"\nPecuária Leiteira (base {lt.dias_mes_base} dias/mês):")
        click.echo(
            f"  - Produção mensal: {format(lt.producao_mensal_litros, 'f').replace('.', ',')} L | "
            f"Margem unitária: {format_brl(lt.margem_unitaria_litro_brl)}/L"
        )
        click.echo(
            f"  - Receita mensal: {format_brl(lt.receita_mensal_brl)} | "
            f"Margem mensal: {format_brl(lt.margem_mensal_brl)}"
        )
        if lt.ponto_equilibrio_litros_dia is not None:
            click.echo(
                "  - Ponto de equilíbrio: "
                f"{format(lt.ponto_equilibrio_litros_dia, 'f').replace('.', ',')} L/dia"
            )
    if res.alertas:
        click.echo("\nAlertas:")
        for a in res.alertas:
            click.echo(f"  * {a}")
    click.echo(f"\nAviso: {res.aviso_legal}")


@main.command(
    "pecuaria",
    help="Calcula UA/ha, lotação mínima do ITR (IN SRF 256/2002), boi gordo e leite.",
)
@click.option("--codigo-ibge", default=None, type=str, help="Código IBGE municipal (7 dígitos).")
@click.option(
    "--regiao-itr",
    default=None,
    type=click.Choice(["amazonia_ocidental_pantanal", "amazonia_oriental_semiarido", "demais"]),
    help="Região de dispensa do ITR caso omita --codigo-ibge.",
)
@click.option("--area-total", default=None, type=str, help="Área total do imóvel (ha).")
@click.option("--area-pastagem", required=True, type=str, help="Área de pastagem (ha).")
@click.option("--area-outras", default="0.00", type=str, show_default=True)
@click.option("--area-aproveitavel", default=None, type=str, help="Área aproveitável total (ha).")
@click.option("--area-tributavel", default=None, type=str, help="Área tributável total (ha).")
@click.option("--vtn-total", default=None, type=str, help="VTN total do imóvel (R$).")
@click.option(
    "--zona-pecuaria",
    default="zp3",
    type=click.Choice(["zp1", "zp2", "zp3", "zp4", "zp5"]),
    show_default=True,
)
@click.option("--indice-override", default=None, type=str, help="Índice oficial Anexo I (cab/ha).")
@click.option("--touros", default=0, type=int, show_default=True)
@click.option("--vacas", default=0, type=int, show_default=True)
@click.option("--bois-terminacao", default=0, type=int, show_default=True)
@click.option("--novilhos-recria", default=0, type=int, show_default=True)
@click.option("--bezerros", default=0, type=int, show_default=True)
@click.option("--equinos", default=0, type=int, show_default=True)
@click.option("--bubalinos", default=0, type=int, show_default=True)
@click.option("--ovinos-caprinos", default=0, type=int, show_default=True)
@click.option("--boi-qtd", default=None, type=int, help="Qtd. cabeças no lote de boi gordo.")
@click.option("--boi-peso-vivo", default=None, type=str, help="Peso vivo médio (kg).")
@click.option("--boi-quebra-pct", default="0.00", type=str, show_default=True)
@click.option("--boi-rendimento-pct", default=None, type=str, help="Rendimento de carcaça (%).")
@click.option("--boi-preco-arroba", default=None, type=str, help="Preço da arroba (R$).")
@click.option("--boi-custo-lote", default=None, type=str, help="Custo total do lote (R$).")
@click.option("--leite-litros-dia", default=None, type=str, help="Produção diária (L/dia).")
@click.option("--leite-custo-litro", default=None, type=str, help="Custo por litro (R$).")
@click.option("--leite-preco-litro", default=None, type=str, help="Preço recebido/litro (R$).")
@click.option("--leite-custo-fixo", default=None, type=str, help="Custo fixo mensal (R$).")
@click.option(
    "--competencia",
    default=None,
    type=click.Choice(["2026-12", "2027-01"]),
    help="Competência normativa opcional.",
)
@click.option("--json", "as_json", is_flag=True, help="Emite saída JSON exata.")
def cmd_pecuaria(
    codigo_ibge: str | None,
    regiao_itr: str | None,
    area_total: str | None,
    area_pastagem: str,
    area_outras: str,
    area_aproveitavel: str | None,
    area_tributavel: str | None,
    vtn_total: str | None,
    zona_pecuaria: str,
    indice_override: str | None,
    touros: int,
    vacas: int,
    bois_terminacao: int,
    novilhos_recria: int,
    bezerros: int,
    equinos: int,
    bubalinos: int,
    ovinos_caprinos: int,
    boi_qtd: int | None,
    boi_peso_vivo: str | None,
    boi_quebra_pct: str,
    boi_rendimento_pct: str | None,
    boi_preco_arroba: str | None,
    boi_custo_lote: str | None,
    leite_litros_dia: str | None,
    leite_custo_litro: str | None,
    leite_preco_litro: str | None,
    leite_custo_fixo: str | None,
    competencia: str | None,
    as_json: bool,
) -> None:
    def _exec() -> None:
        raw: dict[str, Any] = {
            "code_muni": int(codigo_ibge) if codigo_ibge is not None else None,
            "regiao_itr": regiao_itr,
            "area_total_imovel_ha": area_total,
            "area_pastagem_ha": area_pastagem,
            "area_outras_utilizadas_ha": area_outras,
            "area_aproveitavel_total_ha": area_aproveitavel,
            "area_tributavel_ha": area_tributavel,
            "vtn_total_brl": vtn_total,
            "zona_pecuaria": zona_pecuaria,
            "indice_lotacao_override_cab_ha": indice_override,
            "touros": touros,
            "vacas": vacas,
            "bois_terminacao": bois_terminacao,
            "novilhos_recria": novilhos_recria,
            "bezerros": bezerros,
            "equinos": equinos,
            "bubalinos": bubalinos,
            "ovinos_caprinos": ovinos_caprinos,
            "competencia": competencia,
        }
        if any(
            v is not None for v in (boi_qtd, boi_peso_vivo, boi_rendimento_pct, boi_preco_arroba)
        ):
            raw["boi_gordo"] = {
                "quantidade_cabecas_venda": boi_qtd if boi_qtd is not None else 0,
                "peso_vivo_medio_kg": boi_peso_vivo,
                "quebra_transporte_pct": boi_quebra_pct,
                "rendimento_carcaca_pct": boi_rendimento_pct,
                "preco_arroba_brl": boi_preco_arroba,
                "custo_total_lote_brl": boi_custo_lote,
            }
        if any(v is not None for v in (leite_litros_dia, leite_custo_litro, leite_preco_litro)):
            raw["leite"] = {
                "producao_diaria_litros": leite_litros_dia,
                "custo_por_litro_brl": leite_custo_litro,
                "preco_recebido_litro_brl": leite_preco_litro,
                "custo_fixo_mensal_brl": leite_custo_fixo,
            }
        payload = PecuariaInput.model_validate(raw)
        res = calcular_pecuaria(payload, version_or_date=competencia)
        if as_json:
            _emit_json(res)
        else:
            _render_pecuaria(res)

    _run_safe(_exec)


def _render_campo_util(res: CampoUtilResult) -> None:
    click.echo("Canivete Agronômico Offline (Calagem, Semeadura, Calibração & Medidas)")
    click.echo(f"Parâmetros: {res.versao_parametros}{_format_provisional_tag(res.provisional)}")
    if res.calagem is not None:
        c = res.calagem
        click.echo("\nCalagem:")
        click.echo(f"  Método: {c.metodo} | PRNT: {_fmt_dec_br(c.prnt_pct)}%")
        click.echo(f"  Necessidade: {_fmt_dec_br(c.necessidade_t_ha)} t/ha")
        if c.necessidade_total_t is not None and c.area_ha is not None:
            click.echo(
                f"  Total ({_fmt_dec_br(c.area_ha)} ha): {_fmt_dec_br(c.necessidade_total_t)} t"
            )
        click.echo(f"  Fórmula: {c.nota_formula}")
    if res.semeadura is not None:
        s = res.semeadura
        click.echo("\nSemeadura:")
        click.echo(
            f"  Modo: {s.modo} | Valor Cultural: {_fmt_dec_br(s.valor_cultural_pct)}% | "
            f"Metros lineares/ha: {_fmt_dec_br(s.metros_lineares_por_ha)}"
        )
        click.echo(
            f"  Sementes viáveis/m: {_fmt_dec_br(s.sementes_viaveis_m)} | "
            f"Sementes brutas/m: {_fmt_dec_br(s.sementes_brutas_m)}"
        )
        click.echo(
            f"  Sementes brutas/ha: {_fmt_dec_br(s.sementes_brutas_ha)} | "
            f"Plantas esperadas/ha: {_fmt_dec_br(s.plantas_esperadas_ha)}"
        )
        click.echo(f"  Gasto: {_fmt_dec_br(s.kg_por_ha)} kg/ha")
        if s.kg_total is not None and s.area_ha is not None:
            click.echo(f"  Total ({_fmt_dec_br(s.area_ha)} ha): {_fmt_dec_br(s.kg_total)} kg")
    if res.calibracao is not None:
        cal = res.calibracao
        click.echo("\nCalibração hidráulica de pulverizador (exclusivamente física):")
        click.echo(f"  Volume de calda: {_fmt_dec_br(cal.volume_calda_l_ha)} L/ha")
        if cal.autonomia_ha_tanque is not None and cal.volume_tanque_l is not None:
            click.echo(
                f"  Autonomia ({_fmt_dec_br(cal.volume_tanque_l)} L): "
                f"{_fmt_dec_br(cal.autonomia_ha_tanque)} ha/tanque"
            )
        if cal.volume_total_l is not None and cal.area_ha is not None:
            click.echo(
                f"  Volume total ({_fmt_dec_br(cal.area_ha)} ha): "
                f"{_fmt_dec_br(cal.volume_total_l)} L"
            )
        if cal.tanques_necessarios is not None and cal.tanques_viagens_inteiras is not None:
            click.echo(
                f"  Tanques: {_fmt_dec_br(cal.tanques_necessarios)} "
                f"({cal.tanques_viagens_inteiras} viagem(ns) inteira(s))"
            )
        click.echo(f"  Aviso legal: {cal.nota_lei_14785}")
    if res.conversao is not None:
        conv = res.conversao
        click.echo(f"\nConversão ({conv.categoria}):")
        click.echo(
            f"  Origem: {_fmt_dec_br(conv.valor_origem)} {conv.unidade_origem} -> "
            f"Base: {_fmt_dec_br(conv.valor_base)} {conv.unidade_base}"
        )
        for u, v in conv.conversoes.items():
            click.echo(f"  - {u}: {_fmt_dec_br(v)}")
    if res.alertas:
        click.echo("\nAlertas:")
        for alerta in res.alertas:
            click.echo(f"  - {alerta}")
    click.echo(f"\nAviso: {res.aviso_legal}")


@main.command(
    "campo-util",
    help=(
        "Canivete agronômico offline: calagem (IAC/5ª Aprox.), semeadura, calibração "
        "hidráulica (Lei 14.785/2023) e medidas agrárias regionais."
    ),
)
# Calagem
@click.option(
    "--calagem-metodo",
    default=None,
    type=click.Choice(["saturacao_bases", "aluminio_ca_mg"]),
    help="Método de calagem.",
)
@click.option("--v1-pct", default=None, type=str, help="Saturação por bases atual V1 (%).")
@click.option("--v2-pct", default=None, type=str, help="Saturação por bases desejada V2 (%).")
@click.option("--ctc", default=None, type=str, help="CTC a pH 7,0 (cmolc/dm³).")
@click.option("--al", default=None, type=str, help="Alumínio trocável Al³⁺ (cmolc/dm³).")
@click.option("--ca-mg", default=None, type=str, help="Ca²⁺ + Mg²⁺ (cmolc/dm³).")
@click.option("--y-fator", default=None, type=str, help="Fator tampão Y (default TOML 2,00).")
@click.option("--x-meta-ca-mg", default=None, type=str, help="Meta X Ca+Mg (default TOML 2,00).")
@click.option("--prnt-pct", default=None, type=str, help="PRNT do calcário (%).")
@click.option("--calagem-area-ha", default=None, type=str, help="Área de calagem (ha).")
# Semeadura
@click.option("--populacao-ha", default=None, type=str, help="População desejada (plantas/ha).")
@click.option("--sementes-metro", default=None, type=str, help="Sementes brutas por metro linear.")
@click.option("--espacamento-linhas-m", default=None, type=str, help="Espaçamento linhas (m).")
@click.option("--germinacao-pct", default=None, type=str, help="Germinação (%).")
@click.option("--pureza-pct", default=None, type=str, help="Pureza (%).")
@click.option("--pms-gramas", default=None, type=str, help="Peso de mil sementes (g).")
@click.option("--semeadura-area-ha", default=None, type=str, help="Área de semeadura (ha).")
# Calibração (exclusivamente física/hidráulica)
@click.option("--vazao-bico-l-min", default=None, type=str, help="Vazão do bico (L/min).")
@click.option("--velocidade-km-h", default=None, type=str, help="Velocidade (km/h).")
@click.option("--espacamento-bicos-m", default=None, type=str, help="Espaçamento bicos (m).")
@click.option("--volume-tanque-l", default=None, type=str, help="Volume útil do tanque (L).")
@click.option("--calibracao-area-ha", default=None, type=str, help="Área a pulverizar (ha).")
# Conversão
@click.option(
    "--conv-categoria",
    default=None,
    type=click.Choice(["area", "massa"]),
    help="Categoria de conversão regional.",
)
@click.option("--conv-valor", default=None, type=str, help="Valor a converter.")
@click.option("--conv-origem", default=None, type=str, help="Unidade de origem exata.")
@click.option(
    "--competencia",
    default=None,
    type=click.Choice(["2026-12", "2027-01"]),
    help="Competência normativa opcional.",
)
@click.option("--json", "as_json", is_flag=True, help="Emite saída JSON exata.")
def cmd_campo_util(
    calagem_metodo: str | None,
    v1_pct: str | None,
    v2_pct: str | None,
    ctc: str | None,
    al: str | None,
    ca_mg: str | None,
    y_fator: str | None,
    x_meta_ca_mg: str | None,
    prnt_pct: str | None,
    calagem_area_ha: str | None,
    populacao_ha: str | None,
    sementes_metro: str | None,
    espacamento_linhas_m: str | None,
    germinacao_pct: str | None,
    pureza_pct: str | None,
    pms_gramas: str | None,
    semeadura_area_ha: str | None,
    vazao_bico_l_min: str | None,
    velocidade_km_h: str | None,
    espacamento_bicos_m: str | None,
    volume_tanque_l: str | None,
    calibracao_area_ha: str | None,
    conv_categoria: str | None,
    conv_valor: str | None,
    conv_origem: str | None,
    competencia: str | None,
    as_json: bool,
) -> None:
    def _exec() -> None:
        raw: dict[str, Any] = {"competencia": competencia}
        if any(
            v is not None
            for v in (
                calagem_metodo,
                v1_pct,
                v2_pct,
                ctc,
                al,
                ca_mg,
                y_fator,
                x_meta_ca_mg,
                prnt_pct,
                calagem_area_ha,
            )
        ):
            raw["calagem"] = {
                "metodo": calagem_metodo or "saturacao_bases",
                "v1_pct": v1_pct,
                "v2_pct": v2_pct,
                "ctc_cmolc_dm3": ctc,
                "al_cmolc_dm3": al,
                "ca_mg_cmolc_dm3": ca_mg,
                "y_fator": y_fator,
                "x_meta_ca_mg": x_meta_ca_mg,
                "prnt_pct": prnt_pct,
                "area_ha": calagem_area_ha,
            }
        if any(
            v is not None
            for v in (
                populacao_ha,
                sementes_metro,
                espacamento_linhas_m,
                germinacao_pct,
                pureza_pct,
                pms_gramas,
                semeadura_area_ha,
            )
        ):
            raw["semeadura"] = {
                "populacao_desejada_plantas_ha": populacao_ha,
                "sementes_por_metro_linear": sementes_metro,
                "espacamento_linhas_m": espacamento_linhas_m,
                "germinacao_pct": germinacao_pct,
                "pureza_pct": pureza_pct,
                "pms_gramas": pms_gramas,
                "area_ha": semeadura_area_ha,
            }
        if any(
            v is not None
            for v in (
                vazao_bico_l_min,
                velocidade_km_h,
                espacamento_bicos_m,
                volume_tanque_l,
                calibracao_area_ha,
            )
        ):
            raw["calibracao"] = {
                "vazao_bico_l_min": vazao_bico_l_min,
                "velocidade_km_h": velocidade_km_h,
                "espacamento_bicos_m": espacamento_bicos_m,
                "volume_tanque_l": volume_tanque_l,
                "area_ha": calibracao_area_ha,
            }
        if any(v is not None for v in (conv_categoria, conv_valor, conv_origem)):
            raw["conversao"] = {
                "categoria": conv_categoria,
                "valor": conv_valor,
                "unidade_origem": conv_origem,
            }
        payload = CampoUtilInput.model_validate(raw)
        res = calcular_campo_util(payload, data_referencia=competencia)
        if as_json:
            _emit_json(res)
        else:
            _render_campo_util(res)

    _run_safe(_exec)


def _render_energia_irrigacao(res: EnergiaIrrigacaoResult) -> None:
    grupo_lbl = "Grupo A (Alta/Média Tensão)" if res.grupo_tarifario == "grupo_a" else "Grupo B"
    ativ_lbl = "Irrigação" if res.atividade == "irrigacao" else "Aquicultura"
    click.echo("Energia Elétrica Rural & Irrigação (REN ANEEL nº 1.000/2021)")
    click.echo(f"Parâmetros: {res.versao_parametros}{_format_provisional_tag(res.provisional)}")
    click.echo(f"Atividade: {ativ_lbl} | {grupo_lbl} | {res.regiao_nome}")
    click.echo(
        f"Potência: {_fmt_dec_br(res.potencia_informada)} {res.unidade_potencia} "
        f"(mecânica {_fmt_dec_br(res.potencia_mecanica_kw)} kW | "
        f"rendimento {_fmt_dec_br(res.rendimento_motor_pct)}% -> "
        f"elétrica {_fmt_dec_br(res.potencia_eletrica_kw)} kW)"
    )
    click.echo(
        f"Operação: {_fmt_dec_br(res.horas_diarias_totais)} h/dia x {res.dias_mes} dias/mês | "
        f"com benefício: {_fmt_dec_br(res.horas_beneficio_aplicadas)} h/dia "
        f"(teto {_fmt_dec_br(res.horas_beneficio_limite_legal)} h/dia) | "
        f"fora: {_fmt_dec_br(res.horas_fora_beneficio)} h/dia"
    )
    click.echo(
        f"Consumo mensal: {_fmt_dec_br(res.consumo_mensal_total_kwh)} kWh "
        f"(benefício: {_fmt_dec_br(res.consumo_mensal_beneficio_kwh)} kWh | "
        f"fora: {_fmt_dec_br(res.consumo_mensal_fora_kwh)} kWh)"
    )
    tarifa_tag = " (mediana ilustrativa)" if res.usou_tarifa_referencia else ""
    click.echo(
        f"Tarifa cheia: {format_brl(res.tarifa_brl_kwh)}/kWh{tarifa_tag} | "
        f"Desconto TUSD+TE: {_fmt_dec_br(res.desconto_pct)}%"
    )
    click.echo(f"Custo mensal sem benefício: {format_brl(res.custo_sem_beneficio_mensal_brl)}")
    click.echo(f"Economia mensal estimada:   {format_brl(res.economia_mensal_brl)}")
    click.echo(f"Custo mensal com benefício: {format_brl(res.custo_com_beneficio_mensal_brl)}")
    click.echo(f"Economia anual estimada:    {format_brl(res.economia_anual_brl)}")
    if res.investimento_automacao_brl is not None:
        pb_txt = (
            f"{_fmt_dec_br(res.payback_simples_meses)} meses"
            if res.payback_simples_meses is not None
            else "não aplicável"
        )
        click.echo(
            f"Automação/timer ({format_brl(res.investimento_automacao_brl)}): "
            f"payback simples = {pb_txt}"
        )
    click.echo("\nChecklist regulatório:")
    for item in res.checklist_enquadramento:
        click.echo(f"  [{item.status.upper()}] {item.titulo}: {item.detalhe}")
    if res.alertas:
        click.echo("\nAlertas:")
        for alerta in res.alertas:
            click.echo(f"  - {alerta}")
    click.echo(f"\nNota: {res.nota_extincao_b2_rural}")
    click.echo(f"Aviso: {res.aviso_legal}")


@main.command(
    "energia-irrigacao",
    help="Desconto tarifário de irrigação/aquicultura (REN ANEEL nº 1.000/2021).",
)
@click.option("--potencia", required=True, type=str, help="Potência do conjunto (> 0).")
@click.option(
    "--unidade-potencia",
    default="cv",
    type=click.Choice(["cv", "kw"]),
    show_default=True,
)
@click.option(
    "--rendimento-pct",
    default="100.00",
    type=str,
    show_default=True,
    help="Rendimento do motor elétrico (1 a 100%).",
)
@click.option("--horas-dia", required=True, type=str, help="Horas totais diárias (> 0 a 24).")
@click.option(
    "--horas-beneficio",
    default=None,
    type=str,
    help="Horas diárias no horário especial (omissão usa min(horas-dia, 8.50)).",
)
@click.option("--dias-mes", default=30, type=int, show_default=True)
@click.option(
    "--tarifa",
    default=None,
    type=str,
    help="Tarifa cheia R$/kWh sem desconto (omissão usa mediana ilustrativa TOML).",
)
@click.option(
    "--atividade",
    default="irrigacao",
    type=click.Choice(["irrigacao", "aquicultura"]),
    show_default=True,
)
@click.option(
    "--regiao",
    default="demais_regioes",
    type=click.Choice(["nordeste_mg_poligono", "norte_centro_oeste_mg_demais", "demais_regioes"]),
    show_default=True,
)
@click.option(
    "--grupo",
    default="grupo_b",
    type=click.Choice(["grupo_a", "grupo_b"]),
    show_default=True,
)
@click.option(
    "--investimento-automacao",
    default=None,
    type=str,
    help="Investimento em timer/automação/medição (R$) para payback simples.",
)
@click.option("--classe-rural-ativa", is_flag=True)
@click.option("--possui-licenca-ambiental", is_flag=True)
@click.option("--possui-outorga-agua", is_flag=True)
@click.option("--dispensa-licenca-ou-outorga", is_flag=True)
@click.option("--medicao-separada-ou-programada", is_flag=True)
@click.option("--inclui-bess", is_flag=True, help="Inclui carregamento de baterias (BESS).")
@click.option(
    "--competencia",
    default=None,
    type=click.Choice(["2026-12", "2027-01"]),
)
@click.option("--json", "as_json", is_flag=True, help="Emite saída JSON exata.")
def cmd_energia_irrigacao(
    potencia: str,
    unidade_potencia: str,
    rendimento_pct: str,
    horas_dia: str,
    horas_beneficio: str | None,
    dias_mes: int,
    tarifa: str | None,
    atividade: str,
    regiao: str,
    grupo: str,
    investimento_automacao: str | None,
    classe_rural_ativa: bool,
    possui_licenca_ambiental: bool,
    possui_outorga_agua: bool,
    dispensa_licenca_ou_outorga: bool,
    medicao_separada_ou_programada: bool,
    inclui_bess: bool,
    competencia: str | None,
    as_json: bool,
) -> None:
    def _exec() -> None:
        raw: dict[str, Any] = {
            "potencia_valor": potencia,
            "unidade_potencia": unidade_potencia,
            "rendimento_motor_pct": rendimento_pct,
            "horas_diarias_totais": horas_dia,
            "horas_diarias_beneficio": horas_beneficio,
            "dias_mes": dias_mes,
            "tarifa_brl_kwh": tarifa,
            "atividade": atividade,
            "regiao_tarifaria": regiao,
            "grupo_tarifario": grupo,
            "investimento_automacao_brl": investimento_automacao,
            "classe_rural_ativa": classe_rural_ativa,
            "possui_licenca_ambiental": possui_licenca_ambiental,
            "possui_outorga_agua": possui_outorga_agua,
            "dispensa_licenca_ou_outorga": dispensa_licenca_ou_outorga,
            "medicao_separada_ou_programada": medicao_separada_ou_programada,
            "inclui_carregamento_bateria_bess": inclui_bess,
            "competencia": competencia,
        }
        payload = EnergiaIrrigacaoInput.model_validate(raw)
        res = calcular_energia_irrigacao(payload, data_referencia=competencia)
        if as_json:
            _emit_json(res)
        else:
            _render_energia_irrigacao(res)

    _run_safe(_exec)


def _render_delta_t_clima(res: DeltaTClimaResult) -> None:
    click.echo("=== Janela Meteorológica de Pulverização — Delta-T (Stull 2011) ===")
    prov_label = "sim" if res.provisional else "não"
    click.echo(f"Versão normativa: {res.versao_parametros} (provisório: {prov_label})")
    if res.municipio_nome and res.municipio_uf and res.code_muni is not None:
        click.echo(
            f"Município (contexto IBGE): {res.municipio_nome}/{res.municipio_uf} ({res.code_muni})"
        )
    click.echo(f"Temperatura do ar (T): {_fmt_dec_br(res.temperatura_c)} °C")
    click.echo(f"Umidade relativa (RH): {_fmt_dec_br(res.umidade_relativa_pct)} %")
    click.echo(f"Bulbo úmido (Tw, Stull 2011): {_fmt_dec_br(res.temperatura_bulbo_umido_c)} °C")
    click.echo(f"Delta-T (T - Tw): {_fmt_dec_br(res.delta_t_c)} °C")
    click.echo(f"Vento: {_fmt_dec_br(res.vento_kmh)} km/h")
    click.echo(f"Precipitação: {_fmt_dec_br(res.precipitacao_mm_h)} mm/h")
    click.echo(
        f"Classificação educativa: [{res.rotulo_classificacao.upper()}] ({res.classificacao})"
    )
    click.echo("Motivos:")
    for motivo in res.motivos:
        click.echo(f"  - {motivo}")
    if res.alertas:
        click.echo("Alertas:")
        for alerta in res.alertas:
            click.echo(f"  ! {alerta}")
    click.echo(f"Referência psicrométrica: {res.referencia_stull}")
    click.echo(f"Aviso legal: {res.aviso_legal}")


def _render_delta_t_online(resp: DeltaTOnlineResponse) -> None:
    click.echo("=== Janela Meteorológica de Pulverização 72h — Centróide Municipal IBGE ===")
    click.echo(f"Município IBGE: {resp.municipio_nome}/{resp.municipio_uf} ({resp.code_muni})")
    click.echo(f"Fonte: {resp.fonte}")
    click.echo(f"Status: {resp.status}")
    click.echo(f"Resumo: {resp.mensagem}")
    if resp.serie is not None:
        serie = resp.serie
        click.echo(f"Melhor janela consecutiva Ideal: {serie.melhor_janela_resumo}")
        click.echo(
            f"Totais: {serie.horas_ideais}h Ideal | {serie.horas_atencao}h Atenção | "
            f"{serie.horas_evitar}h Evitar (total {serie.total_horas}h)"
        )
        click.echo("Primeiras horas da série:")
        for h in serie.horas[:12]:
            click.echo(
                f"  {h.time} | [{h.rotulo_classificacao}] "
                f"Delta-T {_fmt_dec_br(h.delta_t_c)} °C | "
                f"T {_fmt_dec_br(h.temperatura_c)} °C | "
                f"RH {_fmt_dec_br(h.umidade_relativa_pct)}% | "
                f"Vento {_fmt_dec_br(h.vento_kmh)} km/h | "
                f"Chuva {_fmt_dec_br(h.precipitacao_mm_h)} mm/h"
            )
        if len(serie.horas) > 12:
            click.echo(f"  ... ({len(serie.horas) - 12} horas adicionais disponíveis via --json)")
        for alerta in serie.alertas:
            click.echo(f"  ! {alerta}")
    click.echo(f"Aviso legal: {resp.aviso_legal}")


@main.command(
    "delta-t-clima",
    help=(
        "Janela meteorológica de pulverização (Delta-T de Stull 2011; Embrapa/FAO). "
        "Offline manual por padrão; opcionalmente consulta previsão 72h "
        "no centróide IBGE (--online)."
    ),
)
@click.option(
    "--temperatura",
    default=None,
    type=str,
    help="Temperatura do ar em °C (-20 a 60). Obrigatória no modo manual offline.",
)
@click.option(
    "--umidade",
    default=None,
    type=str,
    help="Umidade relativa do ar em % (1 a 100). Obrigatória no modo manual offline.",
)
@click.option(
    "--vento",
    default=None,
    type=str,
    help="Velocidade do vento em km/h (0 a 150). Obrigatória no modo manual offline.",
)
@click.option(
    "--chuva",
    default="0",
    type=str,
    show_default=True,
    help="Precipitação prevista ou observada em mm/h (0 a 500).",
)
@click.option(
    "--codigo-ibge",
    default=None,
    type=str,
    help="Código IBGE municipal de 7 dígitos (obrigatório com --online).",
)
@click.option(
    "--online",
    is_flag=True,
    help="Consulta previsão 72h no Open-Meteo usando apenas o centróide público IBGE.",
)
@click.option(
    "--competencia",
    default=None,
    type=click.Choice(["2026-12", "2027-01"]),
)
@click.option("--json", "as_json", is_flag=True, help="Emite saída JSON exata.")
def cmd_delta_t_clima(
    temperatura: str | None,
    umidade: str | None,
    vento: str | None,
    chuva: str,
    codigo_ibge: str | None,
    online: bool,
    competencia: str | None,
    as_json: bool,
) -> None:
    def _exec() -> None:
        if online:
            if not codigo_ibge:
                raise click.UsageError(
                    "No modo --online, informe --codigo-ibge com 7 dígitos (centróide municipal)."
                )
            if detect_pii_in_string(codigo_ibge):
                raise ValueError("Entrada rejeitada pela política Zero-PII.")
            resp = consultar_previsao_delta_t_online(codigo_ibge, competencia=competencia)
            if as_json:
                _emit_json(resp)
            else:
                _render_delta_t_online(resp)
            return

        if temperatura is None or umidade is None or vento is None:
            raise click.UsageError(
                "No modo manual offline, informe --temperatura, --umidade e --vento "
                "(ou use --online --codigo-ibge <7 dígitos>)."
            )
        raw: dict[str, Any] = {
            "temperatura_c": temperatura,
            "umidade_relativa_pct": umidade,
            "vento_kmh": vento,
            "precipitacao_mm_h": chuva,
            "code_muni": codigo_ibge,
            "competencia": competencia,
        }
        payload = DeltaTClimaInput.model_validate(raw)
        res = calcular_delta_t_clima(payload, data_referencia=competencia)
        if as_json:
            _emit_json(res)
        else:
            _render_delta_t_clima(res)

    _run_safe(_exec)


@main.command(
    "segurado-especial",
    help="Enquadramento como Segurado Especial e aposentadoria rural (Lei nº 8.213/1991).",
)
@click.option("--codigo-ibge", required=True, type=str, help="Código IBGE municipal (7 dígitos).")
@click.option("--area-ha", required=True, type=str, help="Área total explorada em hectares.")
@click.option(
    "--pessoas-dia-eventual",
    default=0,
    type=int,
    show_default=True,
    help="Total anual de pessoas-dia de auxílio eventual.",
)
@click.option("--empregado-permanente", is_flag=True, help="Possui empregado permanente.")
@click.option(
    "--dias-urbanos",
    default=0,
    type=int,
    show_default=True,
    help="Dias de atividade remunerada urbana no ano.",
)
@click.option(
    "--possui-cnpj",
    is_flag=True,
    help="Flag booleana de registro empresarial (nunca informe o número).",
)
@click.option(
    "--outra-renda-descaracterizante",
    is_flag=True,
    help="Possui outra fonte de renda descaracterizante.",
)
@click.option(
    "--sexo",
    required=True,
    type=click.Choice(["M", "F"]),
    help="Sexo para regra etária de aposentadoria rural (M=60, F=55).",
)
@click.option("--idade", required=True, type=int, help="Idade atual em anos completos.")
@click.option(
    "--anos-rural",
    required=True,
    type=int,
    help="Anos estimados de efetivo exercício em atividade rural.",
)
@click.option(
    "--caf-ativa",
    is_flag=True,
    help="Flag booleana de CAF ativa (nunca informe o número).",
)
@click.option(
    "--versao-normativa",
    default="2027-01",
    type=click.Choice(["2026-12", "2027-01"]),
    show_default=True,
)
@click.option("--json", "as_json", is_flag=True, help="Emite saída JSON exata.")
def cmd_segurado_especial(
    codigo_ibge: str,
    area_ha: str,
    pessoas_dia_eventual: int,
    empregado_permanente: bool,
    dias_urbanos: int,
    possui_cnpj: bool,
    outra_renda_descaracterizante: bool,
    sexo: str,
    idade: int,
    anos_rural: int,
    caf_ativa: bool,
    versao_normativa: str,
    as_json: bool,
) -> None:
    def _exec() -> None:
        payload = SeguradoEspecialInput.model_validate(
            {
                "codigo_ibge": codigo_ibge,
                "area_total_ha": area_ha,
                "pessoas_dia_eventual_ano": pessoas_dia_eventual,
                "possui_empregado_permanente": empregado_permanente,
                "dias_atividade_urbana_ano": dias_urbanos,
                "possui_cnpj_ou_empresa": possui_cnpj,
                "outra_fonte_renda_descaracterizante": outra_renda_descaracterizante,
                "sexo": sexo,
                "idade_anos": idade,
                "anos_atividade_rural": anos_rural,
                "possui_caf_ativa": caf_ativa,
                "versao_normativa": versao_normativa,
            }
        )
        res = avaliar_segurado_especial(payload)
        if as_json:
            _emit_json(res)
        else:
            _render_segurado_especial(res)

    _run_safe(_exec)


@main.command(
    "trabalho-rural",
    help="Adicional noturno rural, descontos sobre SM e safra (Lei nº 5.889/1973).",
)
@click.option(
    "--atividade",
    required=True,
    type=click.Choice(["lavoura", "pecuaria"]),
    help="Ramo rural para janela noturna (lavoura 21h-05h / pecuaria 20h-04h).",
)
@click.option("--salario-base", required=True, type=str, help="Salário-base mensal em R$.")
@click.option(
    "--horas-noturnas",
    default="0",
    type=str,
    show_default=True,
    help="Horas cheias (60 min) noturnas trabalhadas no mês.",
)
@click.option("--divisor", default=220, type=int, show_default=True, help="Divisor mensal.")
@click.option("--contrato-safra", is_flag=True, help="Estima verbas de contrato de safra.")
@click.option("--meses-safra", default=0, type=int, show_default=True, help="Meses da safra.")
@click.option(
    "--desconto-moradia-pct",
    default="0.00",
    type=str,
    show_default=True,
    help="Percentual de moradia sobre o salário mínimo.",
)
@click.option(
    "--desconto-alimentacao-pct",
    default="0.00",
    type=str,
    show_default=True,
    help="Percentual de alimentação sobre o salário mínimo.",
)
@click.option(
    "--versao-normativa",
    default="2027-01",
    type=click.Choice(["2026-12", "2027-01"]),
    show_default=True,
)
@click.option("--json", "as_json", is_flag=True, help="Emite saída JSON exata.")
def cmd_trabalho_rural(
    atividade: str,
    salario_base: str,
    horas_noturnas: str,
    divisor: int,
    contrato_safra: bool,
    meses_safra: int,
    desconto_moradia_pct: str,
    desconto_alimentacao_pct: str,
    versao_normativa: str,
    as_json: bool,
) -> None:
    def _exec() -> None:
        payload = TrabalhoRuralInput.model_validate(
            {
                "tipo_atividade": atividade,
                "salario_base_mensal": salario_base,
                "horas_noturnas_mes": horas_noturnas,
                "divisor_horas_mes": divisor,
                "contrato_safra": contrato_safra,
                "meses_safra": meses_safra,
                "desconto_moradia_pct": desconto_moradia_pct,
                "desconto_alimentacao_pct": desconto_alimentacao_pct,
                "versao_normativa": versao_normativa,
            }
        )
        res = calcular_trabalho_rural(payload)
        if as_json:
            _emit_json(res)
        else:
            _render_trabalho_rural(res)

    _run_safe(_exec)


@main.command(
    "pnae-paa",
    help="Compras públicas PNAE (45% Lei nº 15.226/2025), PAA CDS e radar PNCP rural.",
)
@click.option(
    "--perfil",
    default="individual",
    type=click.Choice(["individual", "grupo_informal", "grupo_formal"]),
    show_default=True,
)
@click.option("--agricultores-caf", default=1, type=int, show_default=True)
@click.option("--entidades-executoras", default=1, type=int, show_default=True)
@click.option("--recurso-federal", default="0.00", type=str, show_default=True)
@click.option("--preco-convencional-kg", default="0.00", type=str, show_default=True)
@click.option("--organico", is_flag=True, help="Aplica teto de +30% para orgânicos/agroecológicos.")
@click.option("--uf", default="MG", type=str, show_default=True)
@click.option("--codigo-ibge", default=None, type=str, help="Filtro opcional IBGE (7 dígitos).")
@click.option("--pncp-dir", default=None, type=click.Path(path_type=Path))
@click.option(
    "--versao-normativa",
    default="2027-01",
    type=click.Choice(["2026-12", "2027-01"]),
    show_default=True,
)
@click.option("--json", "as_json", is_flag=True, help="Emite saída JSON exata.")
def cmd_pnae_paa(
    perfil: str,
    agricultores_caf: int,
    entidades_executoras: int,
    recurso_federal: str,
    preco_convencional_kg: str,
    organico: bool,
    uf: str,
    codigo_ibge: str | None,
    pncp_dir: Path | None,
    versao_normativa: str,
    as_json: bool,
) -> None:
    def _exec() -> None:
        payload = PnaePaaInput.model_validate(
            {
                "perfil_fornecedor": perfil,
                "numero_agricultores_caf": agricultores_caf,
                "num_entidades_executoras": entidades_executoras,
                "recurso_federal_entidade_anual": recurso_federal,
                "preco_convencional_kg": preco_convencional_kg,
                "producao_organica_agroecologica": organico,
                "uf": uf.strip().upper(),
                "codigo_ibge": codigo_ibge,
                "versao_normativa": versao_normativa,
            }
        )
        res = simular_pnae_paa(payload, pncp_local_dir=pncp_dir)
        if as_json:
            _emit_json(res)
        else:
            _render_pnae_paa(res)

    _run_safe(_exec)


@main.command(
    "pgpm-pgpaf",
    help="Simulador PGPAF (Portaria SAF/MDA nº 380/2026) e comparador PGPM (MAPA 934/895).",
)
@click.option("--uf", required=True, type=str, help="Sigla da UF brasileira.")
@click.option(
    "--modalidade",
    default="custeio",
    type=click.Choice(["custeio", "investimento"]),
    show_default=True,
)
@click.option("--produto-pgpaf", default=None, type=str, help="Produto da Portaria PGPAF.")
@click.option("--valor-parcela", default="0.00", type=str, show_default=True)
@click.option("--proagro-mais", default="0.00", type=str, show_default=True)
@click.option("--bonus-adimplencia", default="0.00", type=str, show_default=True)
@click.option("--bonus-ja-utilizado", default="0.00", type=str, show_default=True)
@click.option("--participacao-renda", default="100.00", type=str, show_default=True)
@click.option("--cesta", is_flag=True, help="Usa a cesta oficial de 4 produtos no investimento.")
@click.option("--caf-ativo/--caf-inativo", default=True, show_default=True)
@click.option("--em-dia/--em-atraso", default=True, show_default=True)
@click.option("--pf/--pj", default=True, show_default=True)
@click.option(
    "--linha-pronaf",
    default="tradicional",
    type=click.Choice(
        [
            "tradicional",
            "a",
            "a_c",
            "b",
            "mulher",
            "jovem",
            "mais_alimentos",
            "agroecologia",
            "eco",
            "agroindustria",
            "floresta",
            "cotas_partes",
        ]
    ),
    show_default=True,
)
@click.option(
    "--nao-agropecuaria", is_flag=True, help="Investimento em atividade não agropecuária."
)
@click.option("--preco-recebido-pgpaf", default=None, type=str)
@click.option("--produto-pgpm", default=None, type=str, help="Produto da tabela PGPM.")
@click.option("--preco-recebido-pgpm", default=None, type=str)
@click.option("--quantidade-pgpm", default=None, type=str)
@click.option("--oeste-ba", is_flag=True, help="Aplica faixa Oeste da Bahia na tabela PGPM.")
@click.option("--versao-catalogo", default="pgpm-pgpaf-2026-12", type=str, show_default=True)
@click.option("--json", "as_json", is_flag=True, help="Emite saída JSON exata.")
def cmd_pgpm_pgpaf(
    uf: str,
    modalidade: str,
    produto_pgpaf: str | None,
    valor_parcela: str,
    proagro_mais: str,
    bonus_adimplencia: str,
    bonus_ja_utilizado: str,
    participacao_renda: str,
    cesta: bool,
    caf_ativo: bool,
    em_dia: bool,
    pf: bool,
    linha_pronaf: str,
    nao_agropecuaria: bool,
    preco_recebido_pgpaf: str | None,
    produto_pgpm: str | None,
    preco_recebido_pgpm: str | None,
    quantidade_pgpm: str | None,
    oeste_ba: bool,
    versao_catalogo: str,
    as_json: bool,
) -> None:
    def _exec() -> None:
        for field_name, field_val in (
            ("produto_pgpaf", produto_pgpaf),
            ("produto_pgpm", produto_pgpm),
            ("versao_catalogo", versao_catalogo),
        ):
            _reject_control_chars(field_val, field_name)
        payload = PgpmPgpafInput.model_validate(
            {
                "uf": uf.strip().upper(),
                "modalidade": modalidade,
                "produto_pgpaf": produto_pgpaf,
                "valor_parcela_brl": valor_parcela,
                "reducao_proagro_mais_brl": proagro_mais,
                "reducao_bonus_adimplencia_brl": bonus_adimplencia,
                "bonus_ja_utilizado_ano_brl": bonus_ja_utilizado,
                "participacao_produto_renda_pct": participacao_renda,
                "usar_cesta_investimento": cesta,
                "possui_caf_ativo": caf_ativo,
                "pagamento_ate_vencimento": em_dia,
                "pessoa_fisica": pf,
                "linha_pronaf": linha_pronaf,
                "atividade_nao_agropecuaria": nao_agropecuaria,
                "preco_recebido_pgpaf_brl": preco_recebido_pgpaf,
                "produto_pgpm": produto_pgpm,
                "preco_recebido_pgpm_brl": preco_recebido_pgpm,
                "quantidade_unidades_pgpm": quantidade_pgpm,
                "oeste_ba": oeste_ba,
                "versao_catalogo": versao_catalogo,
            }
        )
        res = simular_pgpm_pgpaf(payload)
        if as_json:
            _emit_json(res)
        else:
            _render_pgpm_pgpaf(res)

    _run_safe(_exec)


@main.command("vtn", help="Consulta referência fiscal municipal VTN/ITR (Receita Federal).")
@click.option("--codigo-ibge", required=True, type=str, help="Código IBGE municipal (7 dígitos).")
@click.option("--vtn-dir", default=None, type=click.Path(path_type=Path))
@click.option("--json", "as_json", is_flag=True, help="Emite saída JSON exata.")
def cmd_vtn(codigo_ibge: str, vtn_dir: Path | None, as_json: bool) -> None:
    def _exec() -> None:
        manifest = get_vtn_manifest(local_dir=vtn_dir)
        ref = get_vtn_municipio(codigo_ibge, local_dir=vtn_dir)
        payload: dict[str, Any] = {
            "status": "ok" if ref is not None else manifest.status,
            "gerado_em": manifest.gerado_em,
            "fonte": manifest.fonte,
            "aviso_legal": VTN_AVISO_PADRAO,
            "referencia": ref.model_dump(mode="json") if ref is not None else None,
            "aviso_geral": AVISO_LEGAL_CAMPO,
        }
        if as_json:
            _emit_json(payload)
            return
        if ref is None:
            if manifest.status != "ok":
                click.echo(
                    "Base VTN/ITR aguardando coleta de tabela oficial da Receita Federal "
                    f"(status={manifest.status})."
                )
            else:
                click.echo(f"Sem referência VTN cadastrada para o município IBGE {codigo_ibge}.")
            click.echo(f"\nAviso: {VTN_AVISO_PADRAO}")
            return
        click.echo(
            f"Referência Fiscal VTN/ITR - {ref.municipio}/{ref.uf} "
            f"(IBGE {ref.codigo_ibge}, ano {ref.ano_referencia or 'n/d'})"
        )
        apt = ref.aptidoes_brl_ha
        for label, val in (
            ("Lavoura aptidão boa", apt.lavoura_aptidao_boa),
            ("Lavoura aptidão regular", apt.lavoura_aptidao_regular),
            ("Lavoura aptidão restrita", apt.lavoura_aptidao_restrita),
            ("Pastagem plantada", apt.pastagem_plantada),
            ("Silvicultura/pastagem natural", apt.silvicultura_pastagem_natural),
            ("Preservação fauna/flora", apt.preservacao_fauna_flora),
        ):
            val_txt = f"{format_brl(val)}/ha" if val is not None else "não informado"
            click.echo(f"  - {label}: {val_txt}")
        click.echo(f"\nAviso: {ref.aviso_legal}")

    _run_safe(_exec)


@main.command("sisser", help="Consulta resumo agregado SISSER/PSR (MAPA, Zero-PII).")
@click.option("--codigo-ibge", required=True, type=str, help="Código IBGE municipal (7 dígitos).")
@click.option("--cultura", default=None, type=str, help="Filtro opcional por cultura.")
@click.option("--sisser-dir", default=None, type=click.Path(path_type=Path))
@click.option("--json", "as_json", is_flag=True, help="Emite saída JSON exata.")
def cmd_sisser(
    codigo_ibge: str,
    cultura: str | None,
    sisser_dir: Path | None,
    as_json: bool,
) -> None:
    def _exec() -> None:
        _reject_control_chars(cultura, "cultura")
        manifest, series = get_sisser_municipio(codigo_ibge, cultura=cultura, local_dir=sisser_dir)
        payload: dict[str, Any] = {
            "status": manifest.status,
            "gerado_em": manifest.gerado_em,
            "fonte": manifest.fonte,
            "total": len(series),
            "series": [item.model_dump(mode="json") for item in series],
            "aviso_legal": AVISO_LEGAL_CAMPO,
        }
        if as_json:
            _emit_json(payload)
            return
        if manifest.status != "ok":
            click.echo(
                "Resumo agregado SISSER/PSR aguardando coleta da API CKAN do MAPA "
                f"(status={manifest.status})."
            )
            click.echo(f"\nAviso: {AVISO_LEGAL_CAMPO}")
            return
        if not series:
            click.echo(f"Sem registros agregados SISSER/PSR para o município IBGE {codigo_ibge}.")
            return
        click.echo(f"SISSER/PSR Agregado - IBGE {codigo_ibge} ({manifest.fonte})")
        for item in series:
            premio_ha = (
                f"{format_brl(item.premio_medio_ha_brl)}/ha"
                if item.premio_medio_ha_brl is not None
                else "n/d"
            )
            subv_pct = (
                f"{_fmt_pct_br_cli(item.subvencao_media_pct)}%"
                if item.subvencao_media_pct is not None
                else "n/d"
            )
            sin_pct = (
                f"{_fmt_pct_br_cli(item.sinistralidade_pct)}%"
                if item.sinistralidade_pct is not None
                else "n/d"
            )
            click.echo(
                f"  - {item.cultura}: {item.apolices_count} apólices | "
                f"prêmio médio {premio_ha} | subvenção {subv_pct} | sinistralidade {sin_pct}"
            )
        click.echo(f"\nAviso: {AVISO_LEGAL_CAMPO}")

    _run_safe(_exec)


@main.command("cultivares", help="Consulta índice limpo de cultivares ZARC/SISZARC (MAPA).")
@click.option("--cultura", required=True, type=str, help="Nome da cultura (ex.: soja, milho).")
@click.option("--uf", required=True, type=str, help="Sigla da UF brasileira (ex.: MT, PR, RS).")
@click.option("--grupo", default=None, type=str, help="Filtro opcional por grupo ou ciclo.")
@click.option("--cultivares-dir", default=None, type=click.Path(path_type=Path))
@click.option("--json", "as_json", is_flag=True, help="Emite saída JSON exata.")
def cmd_cultivares(
    cultura: str,
    uf: str,
    grupo: str | None,
    cultivares_dir: Path | None,
    as_json: bool,
) -> None:
    def _exec() -> None:
        _reject_control_chars(cultura, "cultura")
        _reject_control_chars(uf, "uf")
        _reject_control_chars(grupo, "grupo")
        for field_name, val in (("cultura", cultura), ("uf", uf), ("grupo", grupo)):
            if val is not None:
                reason = detect_pii_in_string(val)
                if reason is not None:
                    raise ValueError(
                        f"Parâmetro '{field_name}' rejeitado pela política Zero-PII: {reason}"
                    )
        manifest, items = consultar_cultivares(
            cultura,
            uf,
            grupo=grupo,
            local_dir=cultivares_dir,
        )
        payload: dict[str, Any] = {
            "status": manifest.status,
            "gerado_em": manifest.gerado_em,
            "fonte": manifest.fonte,
            "total": len(items),
            "cultivares": [item.model_dump(mode="json") for item in items],
            "aviso_legal": AVISO_LEGAL_CAMPO,
        }
        if as_json:
            _emit_json(payload)
            return
        if manifest.status != "ok":
            click.echo(
                "Índice de cultivares ZARC/SISZARC aguardando coleta de relatório limpo "
                f"(status={manifest.status})."
            )
            click.echo(f"\nAviso: {AVISO_LEGAL_CAMPO}")
            return
        if not items:
            click.echo(f"Nenhuma cultivar encontrada para '{cultura}' em {uf.upper()}.")
            return
        click.echo(f"Cultivares ZARC/SISZARC - {cultura}/{uf.upper()} ({manifest.fonte})")
        for item in items[:50]:
            grp = f" | Grupo: {item.grupo_ciclo}" if item.grupo_ciclo else ""
            obt = f" | {item.obtentor_mantenedor}" if item.obtentor_mantenedor else ""
            saf = f" | Safra: {item.safra}" if item.safra else ""
            click.echo(f"  - {item.cultivar}{grp}{obt}{saf}")
        if len(items) > 50:
            click.echo(f"  ... (+{len(items) - 50} registros; use --json para ver todos).")
        click.echo(f"\nAviso: {AVISO_LEGAL_CAMPO}")

    _run_safe(_exec)


@main.group("dados", help="Gestão e verificação SHA-256 dos dados locais e shards ZARC.")
def grp_dados() -> None:
    """Subcomandos para status e download dos shards estaduais do ZARC."""


@grp_dados.command("status", help="Exibe status offline da base municipal, TOMLs e shards ZARC.")
@click.option("--cache-dir", default=None, type=click.Path(path_type=Path))
@click.option("--local-dir", default=None, type=click.Path(path_type=Path))
@click.option("--json", "as_json", is_flag=True, help="Emite saída JSON exata.")
def cmd_dados_status(
    cache_dir: Path | None,
    local_dir: Path | None,
    as_json: bool,
) -> None:
    def _exec() -> None:
        status = collect_dados_status(
            cache_dir=cache_dir,
            local_dir=local_dir,
            include_paths=True,
        )
        if as_json:
            _emit_json(status)
            return
        muni = status["municipios_agro"]
        zarc = status["zarc"]
        click.echo(
            f"Base municipal ({muni['filename']}): {muni['row_count']} municípios | "
            f"{muni['size_bytes']} bytes | SHA-256: {'OK' if muni['sha256_ok'] else 'INVÁLIDO'}"
        )
        click.echo("Parâmetros normativos TOML:")
        for item in status["parametros_toml"]:
            flag = " [PROVISÓRIO]" if item["provisional"] else ""
            click.echo(f"  - {item['version']} (vigência {item['effective_from']}){flag}")
        click.echo(
            f"ZARC ({zarc['release_tag']}, {zarc['license']}): "
            f"{zarc['total_rows']} linhas em {zarc['total_ufs']} UFs | "
            f"cache local: {zarc['cached_ufs']}/{zarc['total_ufs']} "
            f"({zarc['valid_ufs']} com SHA-256 OK)"
        )
        click.echo(f"Diretório cache: {zarc['cache_dir']}")
        if zarc["local_dir"]:
            click.echo(f"Diretório local: {zarc['local_dir']}")
        for uf_info in zarc["ufs"]:
            if uf_info["cached"]:
                sha_label = "SHA-256 OK" if uf_info["sha256_ok"] else "SHA-256 INVÁLIDO"
                click.echo(
                    f"  - {uf_info['uf']}: {uf_info['actual_size_bytes']} bytes "
                    f"({uf_info['origin']}, {sha_label})"
                )
        pncp = status["pncp"]
        vtn = status["vtn"]
        sisser = status["sisser"]
        click.echo(
            f"PNCP Rural: status={pncp['status']} | editais={pncp['total_editais']} "
            f"em {pncp['ufs_count']} UFs"
        )
        click.echo(
            f"VTN/ITR (RFB): status={vtn['status']} | municípios={vtn['municipios_count']} "
            f"| {vtn['size_bytes']} bytes"
        )
        click.echo(
            f"SISSER/PSR (MAPA): status={sisser['status']} | "
            f"municípios={sisser['municipios_count']} | "
            f"séries={sisser['series_count']} | {sisser['size_bytes']} bytes"
        )
        sicor = status["sicor"]
        click.echo(
            f"SICOR/PROAGRO (BCB): status={sicor['status']} | "
            f"safra={sicor['safra_credito']} | UFs={sicor['ufs_count']} | "
            f"municípios={sicor['municipios_count']} | "
            f"PROAGRO={sicor['proagro_series_count']} | {sicor['size_bytes']} bytes"
        )
        cult = status["cultivares"]
        click.echo(
            f"Cultivares SISZARC (MAPA): status={cult['status']} | "
            f"UFs={cult['ufs_count']} | culturas={cult['culturas_count']} | "
            f"cultivares={cult['cultivares_count']} | {cult['size_bytes']} bytes"
        )
        click.echo(f"\nAviso: {status['aviso_legal']}")

    _run_safe(_exec)


@grp_dados.command("sicor", help="Consulta resumo agregado SICOR/PROAGRO (BCB, Zero-PII).")
@click.option("--municipio", required=True, type=str, help="Código IBGE municipal (7 dígitos).")
@click.option(
    "--programa",
    default=None,
    type=click.Choice(["pronaf", "pronamp", "empresarial"], case_sensitive=False),
    help="Linha opcional do Plano Safra.",
)
@click.option(
    "--finalidade",
    default="custeio",
    type=click.Choice(["custeio", "investimento", "comercializacao"], case_sensitive=False),
    help="Finalidade da operação de crédito.",
)
@click.option("--cultura", default=None, type=str, help="Filtro opcional por cultura PROAGRO.")
@click.option("--json", "as_json", is_flag=True, help="Emite saída JSON exata.")
def cmd_dados_sicor(
    municipio: str,
    programa: str | None,
    finalidade: str,
    cultura: str | None,
    as_json: bool,
) -> None:
    def _exec() -> None:
        _reject_control_chars(municipio, "municipio")
        _reject_control_chars(cultura, "cultura")
        if cultura is not None:
            pii_reason = detect_pii_in_string(cultura)
            if pii_reason is not None:
                raise ValueError(f"Entrada rejeitada pela política Zero-PII: {pii_reason}")
        manifest, ctx = get_sicor_municipio(
            municipio,
            programa=programa,
            finalidade=finalidade,
            cultura=cultura,
        )
        payload: dict[str, Any] = {
            "status": manifest.status,
            "gerado_em": manifest.gerado_em,
            "fonte": manifest.fonte,
            "safra_credito": manifest.safra_credito,
            "safras_proagro": list(manifest.safras_proagro),
            "contexto": ctx.model_dump(mode="json") if ctx is not None else None,
            "aviso_sicor": SICOR_AVISO_PADRAO,
            "aviso_legal": AVISO_LEGAL_CAMPO,
        }
        if as_json:
            _emit_json(payload)
            return
        if manifest.status != "ok":
            click.echo(
                "Resumo agregado SICOR/PROAGRO aguardando coleta anual dos microdados do BCB "
                f"(status={manifest.status})."
            )
            click.echo(f"\nAviso SICOR: {SICOR_AVISO_PADRAO}")
            click.echo(f"Aviso: {AVISO_LEGAL_CAMPO}")
            return
        if ctx is None:
            click.echo(f"Sem registros agregados SICOR/PROAGRO para o município IBGE {municipio}.")
            click.echo(f"\nAviso SICOR: {SICOR_AVISO_PADRAO}")
            click.echo(f"Aviso: {AVISO_LEGAL_CAMPO}")
            return
        click.echo(
            f"SICOR/PROAGRO - {ctx.municipio}/{ctx.uf} (IBGE {ctx.codigo_ibge}) | "
            f"safra {ctx.safra_credito} | {ctx.programa}/{ctx.finalidade}"
        )
        if ctx.taxa_praticada is not None:
            t = ctx.taxa_praticada
            p50 = f"{_fmt_pct_br_cli(t.p50_pct)}% a.a." if t.p50_pct is not None else "n/d"
            extras: list[str] = []
            if t.pct_pos_fixado is not None:
                extras.append(f"pós-fixado={_fmt_pct_br_cli(t.pct_pos_fixado)}%")
            if t.pct_taxa_zero is not None:
                extras.append(f"taxa zero={_fmt_pct_br_cli(t.pct_taxa_zero)}%")
            extra_txt = f" | {' | '.join(extras)}" if extras else ""
            click.echo(f"  Taxa P50 ({ctx.uf}): {p50} ({t.n_operacoes} ops){extra_txt}")
        if ctx.instituicoes_ativas:
            click.echo(f"  Instituições ativas ({ctx.nivel_geografico_ifs}, {ctx.escopo_ifs}):")
            for inst in ctx.instituicoes_ativas[:5]:
                click.echo(
                    f"    - {inst.nome}: {inst.operacoes_count} ops "
                    f"({_fmt_pct_br_cli(inst.participacao_ops_pct)}%)"
                )
        if ctx.proagro_resumo:
            click.echo(f"  PROAGRO ({', '.join(ctx.safras_proagro)}):")
            for pr in ctx.proagro_resumo:
                sin = (
                    f"{_fmt_pct_br_cli(pr.sinistralidade_sobre_adicional_pct)}%"
                    if pr.sinistralidade_sobre_adicional_pct is not None
                    else "n/d"
                )
                cust_txt = (
                    f" | sinistro s/ custeio={_fmt_pct_br_cli(pr.taxa_sinistro_custeio_pct)}%"
                    if pr.taxa_sinistro_custeio_pct is not None
                    else ""
                )
                click.echo(
                    f"    - {pr.cultura} ({pr.modalidade}): {pr.n_operacoes} ops | "
                    f"COPs={pr.cops_count} | sinistralidade s/ adicional={sin}{cust_txt}"
                )
        click.echo(f"\nAviso SICOR: {SICOR_AVISO_PADRAO}")
        click.echo(f"Aviso: {AVISO_LEGAL_CAMPO}")

    _run_safe(_exec)


@grp_dados.command("baixar", help="Baixa/verifica shards ZARC (respeita CAMPO_BR_OFFLINE).")
@click.option("--uf", "ufs", multiple=True, type=str, help="UF para baixar (ex.: --uf SP --uf PR).")
@click.option("--all", "download_all", is_flag=True, help="Baixa todos os 27 shards estaduais.")
@click.option("--cache-dir", default=None, type=click.Path(path_type=Path))
@click.option("--local-dir", default=None, type=click.Path(path_type=Path))
@click.option("--json", "as_json", is_flag=True, help="Emite saída JSON exata.")
def cmd_dados_baixar(
    ufs: tuple[str, ...],
    download_all: bool,
    cache_dir: Path | None,
    local_dir: Path | None,
    as_json: bool,
) -> None:
    def _exec() -> None:
        if not ufs and not download_all:
            raise ValueError("Informe ao menos uma --uf ou use --all.")
        manifest = get_zarc_manifest(cache_dir=cache_dir, local_dir=local_dir)
        if download_all:
            target_ufs = sorted(manifest.ufs)
        else:
            target_ufs = []
            for raw_uf in ufs:
                reason = detect_pii_in_string(raw_uf)
                if reason is not None:
                    raise ValueError(f"Entrada rejeitada pela política Zero-PII: {reason}")
                normalized_uf = raw_uf.strip().upper()
                if normalized_uf not in _VALID_UFS:
                    raise ValueError("UF inválida. Use sigla de UF brasileira (ex.: MT, PE, RS).")
                target_ufs.append(normalized_uf)
        saved = download_zarc_ufs(target_ufs, cache_dir=cache_dir, local_dir=local_dir)
        payload = {
            "release_tag": manifest.release_tag,
            "total": len(saved),
            "shards": {uf_code: str(path) for uf_code, path in sorted(saved.items())},
        }
        if as_json:
            _emit_json(payload)
            return
        click.echo(f"Shards ZARC garantidos ({manifest.release_tag}): {len(saved)}")
        for uf_code, path in sorted(saved.items()):
            click.echo(f"  - {uf_code}: {path}")

    _run_safe(_exec)


@main.command("serve", help="Inicia o servidor MCP v2 (stdio, read-only, Zero-PII).")
def cmd_serve() -> None:
    """Inicia o transporte ``stdio`` do servidor MCP v2."""
    run_stdio()


if __name__ == "__main__":
    sys.exit(main())


__all__ = ["main"]
