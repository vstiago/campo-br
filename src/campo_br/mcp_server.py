"""Servidor MCP v2 (stdio, read-only, Zero-PII e offline) do ``campo-br``."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any

from ecobr_core.mcp import (
    READ_ONLY_ANNOTATIONS,
    run_stdio_server,
    scrub_host_paths,
)
from ecobr_core.mcp import (
    ensure_zero_pii_prompt_arg as _core_ensure_zero_pii_prompt_arg,
)
from ecobr_core.mcp import (
    ensure_zero_pii_tool_arg as _core_ensure_zero_pii_tool_arg,
)
from ecobr_core.mcp import (
    format_validation_error as _core_format_validation_error,
)
from ecobr_core.mcp import (
    to_safe_tool_error as _core_to_safe_tool_error,
)
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.context import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp.shared.exceptions import MCPError
from mcp.types import CallToolResult, InputRequiredResult
from pydantic import ConfigDict, Field, ValidationError, create_model

from campo_br import __version__
from campo_br.catalog.cultivares import consultar_cultivares as _consultar_cultivares
from campo_br.catalog.municipios import get_municipio, search_municipios
from campo_br.catalog.sicor import SICOR_AVISO_PADRAO, get_sicor_manifest
from campo_br.catalog.sisser import get_sisser_manifest, get_sisser_municipio
from campo_br.catalog.vtn import VTN_AVISO_PADRAO, get_vtn_manifest, get_vtn_municipio
from campo_br.catalog.zarc import get_zarc_manifest
from campo_br.core.citations import AVISO_LEGAL_CAMPO
from campo_br.core.zero_pii import (
    CAMPO_ZERO_PII_POLICY,
    assert_no_pii_in_mapping,
    detect_pii_in_string,
)
from campo_br.dados_status import collect_dados_status
from campo_br.models._base import StrictInputModel, UfBrasil
from campo_br.models.calendario_campo import CalendarioCampoInput
from campo_br.models.campo_util import CampoUtilInput
from campo_br.models.contratos_agrarios import ContratoAgrarioInput
from campo_br.models.credito_safra import CreditoSafraInput
from campo_br.models.delta_t_clima import DeltaTClimaInput
from campo_br.models.energia_irrigacao import EnergiaIrrigacaoInput
from campo_br.models.funrural import FunruralInput
from campo_br.models.irpf_lcdpr import IrpfLcdprInput
from campo_br.models.pecuaria import PecuariaInput
from campo_br.models.pf_vs_pj_rural import PfVsPjRuralInput
from campo_br.models.pgpm_pgpaf import PgpmPgpafInput
from campo_br.models.pnae_paa import PnaePaaInput
from campo_br.models.raio_x import RaioXProdutorInput
from campo_br.models.reforma_rural import ReformaRuralInput
from campo_br.models.renegociacao_credito import RenegociacaoCreditoInput
from campo_br.models.romaneio_graos import RomaneioGraosInput
from campo_br.models.segurado_especial import SeguradoEspecialInput
from campo_br.models.terra_itr import CodeMuniInput, TerraItrInput
from campo_br.models.trabalho_rural import TrabalhoRuralInput
from campo_br.models.zarc import ZarcInput
from campo_br.params import load_all_parameter_versions, load_params
from campo_br.rules.calendario_campo import gerar_calendario_campo as _gerar_calendario_campo
from campo_br.rules.campo_util import calcular_campo_util as _calcular_campo_util
from campo_br.rules.contratos_agrarios import (
    analisar_contrato_agrario as _analisar_contrato_agrario,
)
from campo_br.rules.credito_safra import calcular_credito_safra
from campo_br.rules.delta_t_clima import (
    calcular_delta_t_clima as _calcular_delta_t_clima,
)
from campo_br.rules.energia_irrigacao import (
    calcular_energia_irrigacao as _calcular_energia_irrigacao,
)
from campo_br.rules.funrural import calcular_funrural
from campo_br.rules.irpf_lcdpr import calcular_irpf_lcdpr
from campo_br.rules.pecuaria import calcular_pecuaria as _calcular_pecuaria
from campo_br.rules.pf_vs_pj_rural import comparar_pf_vs_pj_rural as _comparar_pf_vs_pj_rural
from campo_br.rules.pgpm_pgpaf import simular_pgpm_pgpaf as _simular_pgpm_pgpaf
from campo_br.rules.pnae_paa import simular_pnae_paa as _simular_pnae_paa
from campo_br.rules.raio_x import calcular_raio_x
from campo_br.rules.reforma_rural import calcular_reforma_rural
from campo_br.rules.renegociacao_credito import (
    avaliar_renegociacao_credito as _avaliar_renegociacao_credito,
)
from campo_br.rules.romaneio_graos import (
    conferir_romaneio_graos as _conferir_romaneio_graos,
)
from campo_br.rules.segurado_especial import (
    avaliar_segurado_especial as _avaliar_segurado_especial,
)
from campo_br.rules.terra_itr import calcular_terra_itr as _calcular_terra_itr
from campo_br.rules.trabalho_rural import (
    calcular_trabalho_rural as _calcular_trabalho_rural,
)
from campo_br.rules.zarc import (
    consultar_zarc as _consultar_zarc,
)
from campo_br.rules.zarc import (
    listar_culturas_municipio,
    resumo_manifesto_zarc,
)

logger = logging.getLogger(__name__)

MCP_TOOL_NAMES: tuple[str, ...] = (
    "raio_x_produtor",
    "consultar_zarc",
    "comparar_funrural",
    "simular_reforma_rural",
    "simular_credito_safra",
    "calcular_terra_itr",
    "simular_irpf_lcdpr",
    "gerar_calendario_campo",
    "avaliar_segurado_especial",
    "calcular_trabalho_rural",
    "simular_pnae_paa",
    "simular_pgpm_pgpaf",
    "analisar_contrato_agrario",
    "comparar_pf_vs_pj_rural",
    "avaliar_renegociacao_credito",
    "conferir_romaneio_graos",
    "calcular_pecuaria",
    "calcular_campo_util",
    "simular_energia_irrigacao",
    "calcular_delta_t_clima",
    "consultar_vtn_municipio",
    "consultar_sisser_municipio",
    "consultar_cultivares_zarc",
    "consultar_municipio_agro",
    "listar_culturas_zarc_municipio",
    "status_dados_campo",
)

MCP_PROMPT_NAMES: tuple[str, ...] = (
    "planejar_safra_familiar",
    "comparar_funrural_2027",
    "avaliar_reforma_tributaria_rural",
    "checar_zarc_e_risco_climatico",
    "auditoria-contrato-agrario",
    "planejamento-pf-vs-pj-2027",
    "conferencia-romaneio-safra",
)

MCP_RESOURCE_URIS: tuple[str, ...] = (
    "campo://parametros/vigentes",
    "campo://zarc/manifesto",
    "campo://sisser/manifesto",
    "campo://sicor/manifesto",
    "campo://vtn/manifesto",
    "campo://glossario",
)

_INSTRUCTIONS = (
    "Servidor determinístico, 100% offline e Zero-PII para o produtor rural brasileiro. "
    "Use apenas dados anônimos (código IBGE municipal de 7 dígitos, área em ha, valores "
    "monetários em string decimal exata, categorias e flags booleanas). NUNCA envie CPF, CNPJ, "
    "código CAR, CCIR, NIRF/CIB, número de CAF/DAP, matrícula, chave NF-e/NFP-e, dados bancários, "
    "nome ou coordenadas exatas de propriedade privada - entradas com PII são rejeitadas sem ecoar "
    "o dado. Todas as 26 tools operam estritamente offline (`openWorldHint=false`) com saídas "
    "decimais exatas em string e citações legais. Resultados são informativos/educacionais e não "
    "substituem agrônomo, contador rural, EMATER/ATER ou instituição financeira."
)

_GLOSSARIO_RURAL: tuple[dict[str, str], ...] = (
    {
        "termo": "Módulo Fiscal (MF)",
        "definicao": (
            "Unidade de medida em hectares fixada pelo INCRA para cada município brasileiro "
            "(Lei nº 6.746/1979 e Anexo IV da IE INCRA nº 5/2022), base para porte fundiário, "
            "enquadramento PRONAF (<= 4 MF) e art. 67 do Código Florestal."
        ),
    },
    {
        "termo": "Pequena Gleba Rural",
        "definicao": (
            "Imóvel rural com imunidade de ITR (CF art. 153, par. 4º, II; Lei nº 9.393/1996, "
            "art. 2º) quando explorado só ou pela família sem outro imóvel: até 30 ha (demais "
            "regiões), 50 ha (Amazônia Oriental/Polígono das Secas) ou 100 ha (Amazônia "
            "Ocidental/Pantanal)."
        ),
    },
    {
        "termo": "Reserva Legal (RL)",
        "definicao": (
            "Percentual mínimo de vegetação nativa preservada no imóvel (Lei nº 12.651/2012): "
            "80% (floresta na Amazônia Legal), 35% (cerrado na Amazônia Legal) e 20% (demais "
            "regiões/biomas), com regra de consolidação do art. 67 para <= 4 MF."
        ),
    },
    {
        "termo": "VTN / VTNt",
        "definicao": (
            "Valor da Terra Nua (VTN) é o valor de mercado da terra sem benfeitorias, culturas "
            "ou construções. O VTN tributável (VTNt) é proporcional à área tributável "
            "(excluídas APP, RL e áreas não tributáveis)."
        ),
    },
    {
        "termo": "Grau de Utilização (GU)",
        "definicao": (
            "Relação percentual entre a área efetivamente utilizada e a área aproveitável "
            "do imóvel rural; determina a faixa progressiva de alíquota do ITR."
        ),
    },
    {
        "termo": "FUNRURAL",
        "definicao": (
            "Contribuição previdenciária rural (comercialização vs. folha patronal) com opção "
            "anual irretratável na competência janeiro. Em 2027 considera ano híbrido "
            "(jan-fev vs. mar-dez provisório conforme LC nº 239/2026)."
        ),
    },
    {
        "termo": "Segurado Especial",
        "definicao": (
            "Produtor rural em regime de economia familiar (Lei nº 8.213/1991, art. 11, VII) "
            "em imóvel <= 4 MF; contribui sobre comercialização (alíquota de referência 1,50%), "
            "sem opção por folha patronal."
        ),
    },
    {
        "termo": "SENAR",
        "definicao": (
            "Serviço Nacional de Aprendizagem Rural. Alíquota incidente sobre a comercialização "
            "da produção rural (0,20% para PF; 0,25% para PJ), mantida mesmo na opção por folha."
        ),
    },
    {
        "termo": "RAT / FAP",
        "definicao": (
            "Risco Ambiental do Trabalho (GILRAT) multiplicado pelo Fator Acidentário de "
            "Prevenção (0,5 a 2,0), somados aos 20% patronais quando o produtor opta pela folha."
        ),
    },
    {
        "termo": "LC nº 214/2025 (Reforma Tributária Rural)",
        "definicao": (
            "Institui IBS e CBS no agro (arts. 164-168): produtor PF com receita anual <= R$ 3,6M "
            "é não contribuinte por padrão, com opção voluntária pelo regime regular, redutor de "
            "60% ou alíquota zero da cesta básica."
        ),
    },
    {
        "termo": "Crédito Presumido (art. 168, LC 214/2025)",
        "definicao": (
            "Crédito aproveitado pelo comprador PJ/cooperativa contribuinte ao adquirir de "
            "produtor não contribuinte: CP = VO x C / (1 + C), sendo C o percentual oficial."
        ),
    },
    {
        "termo": "CNPJ Técnico",
        "definicao": (
            "Inscrição cadastral técnica para produtor rural PF obrigada ou optante pelo regime "
            "regular de IBS/CBS; produtores PF não contribuintes têm dispensa até 31/12/2028 "
            "conforme cronograma de transição."
        ),
    },
    {
        "termo": "PRONAF / CAF",
        "definicao": (
            "Programa Nacional de Fortalecimento da Agricultura Familiar (<= 4 MF e critérios "
            "de renda/origem). A identificação oficial ocorre via Cadastro Nacional da "
            "Agricultura Familiar (CAF, substituto da DAP) - nunca informe o número em tools."
        ),
    },
    {
        "termo": "PRONAMP",
        "definicao": (
            "Programa Nacional de Apoio ao Médio Produtor Rural no Plano Safra, voltado a "
            "produtores acima do teto PRONAF e até o limite de RBA vigente com >= 80% de renda "
            "agropecuária."
        ),
    },
    {
        "termo": "PROAGRO",
        "definicao": (
            "Programa de Garantia da Atividade Agropecuária (MCR 12-10; Res. CMN nº 5.315/2026). "
            "Exige aderência estrita ao ZARC, foto geoespacial na vistoria única e vinculação "
            "à prorrogação/renegociação de custeio."
        ),
    },
    {
        "termo": "SICOR / BCB",
        "definicao": (
            "Sistema de Operações do Crédito Rural e do Proagro (Banco Central do Brasil). "
            "Fornece estatísticas agregadas Zero-PII (supressão k=10) de taxas praticadas, "
            "instituições financeiras ativas e sinistralidade empírica do PROAGRO."
        ),
    },
    {
        "termo": "Garantia-Safra",
        "definicao": (
            "Benefício para agricultores familiares em municípios elegíveis (SUDENE/AM) com "
            "perda municipal comprovada >= 40% (Lei nº 15.236/2025; Dec. nº 12.889/2026), "
            "renda <= 1,5 SM (excluída aposentadoria rural) e área plantada de 0,6 a 5 ha."
        ),
    },
    {
        "termo": "ZARC / Decêndio",
        "definicao": (
            "Zoneamento Agrícola de Risco Climático do MAPA. Divide o ano em 36 decêndios "
            "(blocos de ~10 dias) com risco climático estimado de 20%, 30% ou 40% por município, "
            "cultura, ciclo, manejo e classe de solo."
        ),
    },
    {
        "termo": "Solos AD1-AD6",
        "definicao": (
            "Classes de Água Disponível (IN SPA/MAPA nº 1/2022) que substituem os solos legado "
            "Tipo 1/2/3 no ZARC com base em análise física laboratorial do solo (AD1 menor "
            "retenção até AD6 maior retenção hídrica)."
        ),
    },
    {
        "termo": "S2iD / AdaptaBrasil",
        "definicao": (
            "Histórico municipal oficial de desastres/estiagem/excesso hídrico (S2iD/DOU) e "
            "projeções climáticas de seca para 2030/2050 (AdaptaBrasil/MCTI), integrados a "
            "partir dos dados públicos do projeto irmão atlas-risco-br."
        ),
    },
)

_ZARC_UF_RE = re.compile(r"\bZARC\s+([A-Z]{2})\b")
_IBGE_MSG_RE = re.compile(r"Código IBGE inválido", re.IGNORECASE)
_UF_MSG_RE = re.compile(r"UF inválida", re.IGNORECASE)
_VERSION_MSG_RE = re.compile(r"Versão ou data normativa inválida", re.IGNORECASE)
_ZARC_CORRUPT_RE = re.compile(
    r"(?:SHA-256 inválido|Tamanho inválido|local:|cache:|download:)",
    re.IGNORECASE,
)


class MunicipioConsultaInput(StrictInputModel):
    """Entrada anônima (Zero-PII) para busca na base municipal agropecuária."""

    code_muni: CodeMuniInput | None = Field(
        default=None,
        description="Código IBGE municipal de 7 dígitos para consulta direta.",
    )
    query: str | None = Field(
        default=None,
        min_length=1,
        max_length=120,
        description="Trecho do nome do município (busca sem acentos).",
    )
    uf: UfBrasil | None = Field(
        default=None,
        description="Filtro opcional por UF brasileira (ex.: 'SP', 'MT', 'CE').",
    )
    limit: int = Field(
        default=10,
        ge=1,
        le=50,
        description="Número máximo de municípios retornados na busca (1 a 50).",
    )


class CulturasZarcMunicipioInput(StrictInputModel):
    """Entrada anônima (Zero-PII) para listar culturas ZARC disponíveis em um município."""

    code_muni: CodeMuniInput = Field(
        description="Código IBGE municipal de 7 dígitos.",
    )
    safra: str | None = Field(
        default=None,
        min_length=1,
        max_length=30,
        description="Filtro opcional por safra (ex.: '2026/2027', 'PERENE', 'OLERICOLA').",
    )


class VtnConsultaInput(StrictInputModel):
    """Entrada anônima (Zero-PII) para consulta de referência fiscal VTN/ITR (RFB)."""

    code_muni: CodeMuniInput = Field(
        description="Código IBGE municipal de 7 dígitos.",
    )


class SisserConsultaInput(StrictInputModel):
    """Entrada anônima (Zero-PII) para consulta agregada SISSER/PSR (MAPA)."""

    code_muni: CodeMuniInput = Field(
        description="Código IBGE municipal de 7 dígitos.",
    )
    cultura: str | None = Field(
        default=None,
        min_length=1,
        max_length=60,
        description="Filtro opcional por cultura (ex.: 'soja', 'milho', 'cafe').",
    )


class CultivaresZarcConsultaInput(StrictInputModel):
    """Entrada anônima (Zero-PII) para consulta ao índice limpo de cultivares ZARC/SISZARC."""

    cultura: str = Field(
        min_length=1,
        max_length=60,
        description="Nome da cultura (ex.: 'soja', 'milho', 'arroz').",
    )
    uf: UfBrasil = Field(
        description="Sigla da UF brasileira (ex.: 'MT', 'PR', 'RS').",
    )
    grupo: str | None = Field(
        default=None,
        min_length=1,
        max_length=40,
        description="Filtro opcional por grupo ou ciclo (ex.: 'Grupo I', 'Precoce').",
    )


def _available_versions_text() -> str:
    return ", ".join(item.meta.version for item in load_all_parameter_versions())


def _sanitize_text(message: str) -> str:
    """Impede eco de PII e vazamento de caminhos do host ou entradas livres inválidas."""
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
    return scrub_host_paths(message)


def _format_validation_error(exc: ValidationError) -> str:
    """Formata erros Pydantic via ``ecobr_core.mcp`` aplicando sanitização de domínio."""
    return _core_format_validation_error(
        exc,
        policy=CAMPO_ZERO_PII_POLICY,
        sanitizer=_sanitize_text,
    )


def _safe_tool_error(exc: Exception) -> ToolError:
    if isinstance(exc, ToolError):
        return ToolError(_sanitize_text(str(exc)))
    if isinstance(exc, ValidationError):
        return ToolError(_format_validation_error(exc))
    if isinstance(exc, KeyError):
        return ToolError("Município ou registro solicitado não encontrado na base local.")
    if isinstance(exc, OSError):
        return _core_to_safe_tool_error(exc, policy=CAMPO_ZERO_PII_POLICY)
    sanitized = _sanitize_text(str(exc))
    return _core_to_safe_tool_error(RuntimeError(sanitized), policy=CAMPO_ZERO_PII_POLICY)


def _ensure_zero_pii_arg(name: str, value: str) -> None:
    _core_ensure_zero_pii_tool_arg(name, value, policy=CAMPO_ZERO_PII_POLICY)


def _ensure_zero_pii_prompt_arg(name: str, value: str) -> None:
    _core_ensure_zero_pii_prompt_arg(name, value, policy=CAMPO_ZERO_PII_POLICY)


def _validate_version_or_date(data_referencia: str | None) -> str | None:
    if data_referencia is None:
        return None
    cleaned = data_referencia.strip()
    if not cleaned:
        return None
    _ensure_zero_pii_arg("data_referencia", cleaned)
    try:
        load_params(cleaned)
    except ValueError as exc:
        raise ToolError(
            f"Versão ou data normativa inválida. Versões disponíveis: {_available_versions_text()}."
        ) from exc
    return cleaned


def _reject_control_chars(value: str | None, field_name: str) -> None:
    if value is not None and any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value):
        raise ToolError(f"Caracteres de controle não são permitidos em '{field_name}'.")


def _harden_tool_schemas(server: MCPServer) -> None:
    """Impõe ``extra='forbid'`` e ``additionalProperties: false`` no topo de todas as tools."""
    tools = server._tool_manager._tools
    for tool in tools.values():
        params_schema = dict(tool.parameters)
        params_schema["additionalProperties"] = False
        tool.parameters = params_schema

        orig_model = tool.fn_metadata.arg_model
        strict_model = create_model(
            orig_model.__name__,
            __config__=ConfigDict(
                extra="forbid",
                arbitrary_types_allowed=True,
                hide_input_in_errors=True,
            ),
            __base__=orig_model,
        )
        tool.fn_metadata.arg_model = strict_model


class _StrictMCPServer(MCPServer):
    """Subclasse de ``MCPServer`` com guarda Zero-PII e ``extra='forbid'`` em nível de tool."""

    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any],
        context: Context[Any, Any] | None = None,
    ) -> CallToolResult | InputRequiredResult:
        if not isinstance(arguments, Mapping):
            raise ToolError("Argumentos da ferramenta devem ser um objeto JSON.")
        try:
            assert_no_pii_in_mapping(arguments)
        except ValueError as exc:
            raise ToolError(_sanitize_text(str(exc))) from exc

        tool = self._tool_manager.get_tool(name)
        if tool is not None:
            allowed_keys = set(tool.parameters.get("properties", {}).keys())
            extra_keys = set(arguments.keys()) - allowed_keys
            if extra_keys:
                raise ToolError(
                    "Campos extras não permitidos no topo da chamada (política extra='forbid')."
                )
        try:
            return await super().call_tool(name, arguments, context)
        except MCPError:
            raise
        except ToolError as exc:
            raise ToolError(_sanitize_text(str(exc))) from exc


def create_mcp_server(
    *,
    zarc_cache_dir: Path | None = None,
    zarc_local_dir: Path | None = None,
) -> MCPServer:
    """Constrói e registra 26 tools read-only, 7 prompts e 6 resources no ``MCPServer`` v2."""
    server = _StrictMCPServer(
        name="campo-br",
        title="campo-br (Ferramentas Rurais BR - Zero-PII)",
        description=(
            "Motor determinístico offline e Zero-PII: Raio-X, ZARC, FUNRURAL 2027, "
            "LC 214, Plano Safra, PROAGRO, Garantia-Safra e ITR."
        ),
        instructions=_INSTRUCTIONS,
        version=__version__,
        website_url="https://vstiago.github.io/campo-br/",
    )

    @server.tool(
        name="raio_x_produtor",
        title="Raio-X Completo do Produtor Rural (60s)",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def raio_x_produtor(entrada: RaioXProdutorInput) -> dict[str, Any]:
        """Orquestra Terra/ITR, FUNRURAL, LC 214, Plano Safra/PROAGRO/GS e ZARC offline.

        Retorna trilha recomendada (familiar, médio/empresarial ou técnico), alertas
        priorizados por severidade/prazo, deep-links ``#s=`` Zero-PII e citações legais.
        Consultas online de clima permanecem desabilitadas neste servidor offline.
        """
        try:
            if entrada.incluir_clima_online:
                raise ToolError(
                    "Consulta climática online está desabilitada neste servidor MCP offline "
                    "(openWorldHint=false). Reenvie com `incluir_clima_online=false`."
                )
            _validate_version_or_date(entrada.params_version)
            return calcular_raio_x(
                entrada,
                zarc_cache_dir=zarc_cache_dir,
                zarc_local_dir=zarc_local_dir,
            ).model_dump(mode="json")
        except (ToolError, ValidationError, ValueError, KeyError, OSError, RuntimeError) as exc:
            raise _safe_tool_error(exc) from exc

    @server.tool(
        name="consultar_zarc",
        title="Consultar ZARC 2026/2027 e Risco Climático Municipal",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def consultar_zarc(entrada: ZarcInput) -> dict[str, Any]:
        """Consulta offline as janelas de plantio ZARC (36 decêndios: 20%/30%/40%), solos AD1-AD6,
        portarias MAPA, histórico S2iD/DOU e projeções AdaptaBrasil 2030/2050.

        Operação estritamente offline (`incluir_clima_online=false`). Caso o shard estadual
        não esteja em cache local, o status retornado é ``shard_indisponivel`` com instrução
        para rodar ``campo-br dados baixar --uf <UF>``.
        """
        try:
            for field_name, field_value in (
                ("cultura", entrada.cultura),
                ("solo", entrada.solo),
                ("ciclo", entrada.ciclo),
                ("manejo", entrada.manejo),
                ("safra", entrada.safra),
                ("nivel_manejo", entrada.nivel_manejo),
            ):
                _reject_control_chars(field_value, field_name)
            if entrada.incluir_clima_online:
                raise ToolError(
                    "Consulta climática online está desabilitada neste servidor MCP offline "
                    "(openWorldHint=false). Reenvie com `incluir_clima_online=false`."
                )
            return _consultar_zarc(
                entrada,
                cache_dir=zarc_cache_dir,
                local_dir=zarc_local_dir,
                offline=True,
            ).model_dump(mode="json")
        except (ToolError, ValidationError, ValueError, KeyError, OSError, RuntimeError) as exc:
            raise _safe_tool_error(exc) from exc

    @server.tool(
        name="comparar_funrural",
        title="Comparar FUNRURAL 2026/2027 (Comercialização vs. Folha)",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def comparar_funrural(
        entrada: FunruralInput,
        data_referencia: str | None = None,
    ) -> dict[str, Any]:
        """Compara tributação sobre comercialização vs. folha patronal (20% + RAT x FAP + SENAR).

        Inclui o ano híbrido 2027 (jan-fev vs. mar-dez provisório da LC nº 239/2026), ponto de
        equilíbrio da folha e prazo irretratável da opção de janeiro. Use strings decimais exatas
        para valores monetários e percentuais.
        """
        try:
            version_or_date = _validate_version_or_date(data_referencia)
            return calcular_funrural(entrada, version_or_date=version_or_date).model_dump(
                mode="json"
            )
        except (ToolError, ValidationError, ValueError, KeyError, OSError, RuntimeError) as exc:
            raise _safe_tool_error(exc) from exc

    @server.tool(
        name="simular_reforma_rural",
        title="Simular Reforma Tributária no Campo (LC nº 214/2025)",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def simular_reforma_rural(
        entrada: ReformaRuralInput,
        data_referencia: str | None = None,
    ) -> dict[str, Any]:
        """Avalia o corte anual de R$ 3,6M (arts. 164-168 da LC nº 214/2025), dispensa de CNPJ,
        crédito presumido do comprador PJ (`CP = VO x C / (1 + C)`), redutor de 60% ou cesta
        básica zero e opção voluntária pelo regime regular de IBS/CBS.
        """
        try:
            version_or_date = _validate_version_or_date(data_referencia)
            return calcular_reforma_rural(entrada, version_or_date=version_or_date).model_dump(
                mode="json"
            )
        except (ToolError, ValidationError, ValueError, KeyError, OSError, RuntimeError) as exc:
            raise _safe_tool_error(exc) from exc

    @server.tool(
        name="simular_credito_safra",
        title="Simular Plano Safra 2026/2027, PROAGRO e Garantia-Safra",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def simular_credito_safra(
        entrada: CreditoSafraInput,
        data_referencia: str | None = None,
    ) -> dict[str, Any]:
        """Enquadra PRONAF, PRONAMP ou Empresarial, calcula cronograma exato SAC/Price com
        carência e descontos sustentáveis, avalia checklist PROAGRO (Res. CMN 5.315/2026) e
        elegibilidade ao Garantia-Safra 2026/2027 (Lei 15.236/2025; Dec. 12.889/2026).
        """
        try:
            version_or_date = _validate_version_or_date(data_referencia)
            return calcular_credito_safra(entrada, version_or_date=version_or_date).model_dump(
                mode="json"
            )
        except (ToolError, ValidationError, ValueError, KeyError, OSError, RuntimeError) as exc:
            raise _safe_tool_error(exc) from exc

    @server.tool(
        name="calcular_terra_itr",
        title="Calcular Módulos Fiscais, Reserva Legal e ITR",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def calcular_terra_itr(
        entrada: TerraItrInput,
        data_referencia: str | None = None,
    ) -> dict[str, Any]:
        """Converte área em hectares para Módulos Fiscais do município IBGE, apura porte
        fundiário, percentual de Reserva Legal (e art. 67 da Lei nº 12.651/2012), imunidade
        de pequena gleba e ITR exato (VTNt, GU e alíquota progressiva da Lei nº 9.393/1996).
        """
        try:
            version_or_date = _validate_version_or_date(data_referencia)
            return _calcular_terra_itr(entrada, version_or_date=version_or_date).model_dump(
                mode="json"
            )
        except (ToolError, ValidationError, ValueError, KeyError, OSError, RuntimeError) as exc:
            raise _safe_tool_error(exc) from exc

    @server.tool(
        name="simular_irpf_lcdpr",
        title="Simular IRPF Atividade Rural (Real vs. 20%) e LCDPR",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def simular_irpf_lcdpr(
        entrada: IrpfLcdprInput,
        data_referencia: str | None = None,
    ) -> dict[str, Any]:
        """Compara Resultado Real (Lei no 8.023/1990) vs. Arbitramento de 20% (Lei no 9.250/1995),
        estima IRPF anual com reducao da Lei no 15.270/2025 e checa obrigatoriedade de LCDPR
        (estritamente acima de R$ 4,8M individual) e DAA rural.
        """
        try:
            version_or_date = _validate_version_or_date(data_referencia)
            return calcular_irpf_lcdpr(entrada, version_or_date=version_or_date).model_dump(
                mode="json"
            )
        except (ToolError, ValidationError, ValueError, KeyError, OSError, RuntimeError) as exc:
            raise _safe_tool_error(exc) from exc

    @server.tool(
        name="gerar_calendario_campo",
        title="Gerar Calendario Rural Offline (.ics RFC 5545)",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def gerar_calendario_campo(
        entrada: CalendarioCampoInput,
        data_referencia: str | None = None,
    ) -> dict[str, Any]:
        """Gera calendario rural deterministico offline com arquivo .ics RFC 5545 (FUNRURAL,
        CBS/CNPJ tecnico provisorio, IRPF/LCDPR, Plano Safra, DITR, CCIR, Garantia-Safra e
        folha/eSocial rural). Zero-PII absoluto.
        """
        try:
            version_or_date = _validate_version_or_date(data_referencia)
            return _gerar_calendario_campo(entrada, version_or_date=version_or_date).model_dump(
                mode="json"
            )
        except (ToolError, ValidationError, ValueError, KeyError, OSError, RuntimeError) as exc:
            raise _safe_tool_error(exc) from exc

    @server.tool(
        name="avaliar_segurado_especial",
        title="Avaliar Segurado Especial e Aposentadoria Rural (Lei nº 8.213/1991)",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def avaliar_segurado_especial(
        entrada: SeguradoEspecialInput,
        data_referencia: str | None = None,
    ) -> dict[str, Any]:
        """Verifica enquadramento como Segurado Especial (comparação exata de até 4 MF,
        120 pessoas-dia eventuais, 120 dias urbanos, empregado permanente e CNPJ), requisitos
        de aposentadoria por idade rural (60H/55M e 15 anos) e checklist educativo de provas.
        """
        try:
            version_or_date = _validate_version_or_date(data_referencia)
            return _avaliar_segurado_especial(entrada, version_or_date=version_or_date).model_dump(
                mode="json"
            )
        except (ToolError, ValidationError, ValueError, KeyError, OSError, RuntimeError) as exc:
            raise _safe_tool_error(exc) from exc

    @server.tool(
        name="calcular_trabalho_rural",
        title="Calcular Trabalho Rural (Lei nº 5.889/1973 e Safra)",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def calcular_trabalho_rural(
        entrada: TrabalhoRuralInput,
        data_referencia: str | None = None,
    ) -> dict[str, Any]:
        """Calcula adicional noturno rural de 25% com hora cheia de 60 minutos (lavoura
        21h00-05h00 / pecuária 20h00-04h00), descontos in natura sobre o salário mínimo
        (tetos 20% moradia / 25% alimentação) e estimativa exata de contrato de safra (FGTS 8%,
        13º e férias + 1/3 proporcionais).
        """
        try:
            version_or_date = _validate_version_or_date(data_referencia)
            return _calcular_trabalho_rural(entrada, version_or_date=version_or_date).model_dump(
                mode="json"
            )
        except (ToolError, ValidationError, ValueError, KeyError, OSError, RuntimeError) as exc:
            raise _safe_tool_error(exc) from exc

    @server.tool(
        name="simular_pnae_paa",
        title="Simular Compras Públicas PNAE (45%) e PAA CDS",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def simular_pnae_paa(
        entrada: PnaePaaInput,
        data_referencia: str | None = None,
    ) -> dict[str, Any]:
        """Simula cota mínima PNAE (elevada de 30% para 45% pela Lei nº 15.226/2025),
        tetos de venda por perfil/CAF/entidades executoras, acréscimo de até +30% para
        orgânicos/agroecológicos, referência PAA CDS e consulta offline ao radar PNCP rural.
        """
        try:
            version_or_date = _validate_version_or_date(data_referencia)
            return _simular_pnae_paa(entrada, version_or_date=version_or_date).model_dump(
                mode="json"
            )
        except (ToolError, ValidationError, ValueError, KeyError, OSError, RuntimeError) as exc:
            raise _safe_tool_error(exc) from exc

    @server.tool(
        name="simular_pgpm_pgpaf",
        title="Simular Desconto PGPAF e Comparar Preço Mínimo PGPM",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def simular_pgpm_pgpaf(entrada: PgpmPgpafInput) -> dict[str, Any]:
        """Simula desconto PGPAF (Portaria SAF/MDA nº 380/2026; tetos R$ 5.000 custeio /
        R$ 2.000 investimento; ordem Proagro Mais -> bônus de adimplência -> PGPAF; cesta
        oficial de 4 produtos) e compara preço recebido vs. mínimo PGPM (Portarias MAPA
        nº 934/2026 e nº 895/2026). Operação 100% offline e Zero-PII.
        """
        try:
            _reject_control_chars(entrada.produto_pgpaf, "produto_pgpaf")
            _reject_control_chars(entrada.produto_pgpm, "produto_pgpm")
            _reject_control_chars(entrada.versao_catalogo, "versao_catalogo")
            return _simular_pgpm_pgpaf(entrada).model_dump(mode="json")
        except (ToolError, ValidationError, ValueError, KeyError, OSError, RuntimeError) as exc:
            raise _safe_tool_error(exc) from exc

    @server.tool(
        name="analisar_contrato_agrario",
        title="Analisar Contrato Agrário (Arrendamento vs. Parceria Rural)",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def analisar_contrato_agrario(entrada: ContratoAgrarioInput) -> dict[str, Any]:
        """Analisa arrendamento vs. parceria rural pelo Estatuto da Terra e Decreto nº 59.566/1966:
        tetos de cota-parte (20/25/30/40/50/75%), teto do arrendamento (15%/30%), prazos mínimos
        (3/5/7 anos), notificação de 6 meses com .ics RFC 5545, detector de falsa parceria e
        comparativo IRPF anual (aluguel PF vs. atividade rural Real/20%). Zero-PII e offline.
        """
        try:
            return _analisar_contrato_agrario(entrada).model_dump(mode="json")
        except (ToolError, ValidationError, ValueError, KeyError, OSError, RuntimeError) as exc:
            raise _safe_tool_error(exc) from exc

    @server.tool(
        name="comparar_pf_vs_pj_rural",
        title="Comparador Integrado PF vs. PJ Rural 2027",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def comparar_pf_vs_pj_rural(entrada: PfVsPjRuralInput) -> dict[str, Any]:
        """Compara carga tributária total anual entre PF Rural (IRPF Real/20%, FUNRURAL PF e
        IBS/CBS 2027), PJ Lucro Presumido (LC nº 224/2025 +10% apenas acima de R$ 5M/ano) e
        PJ Lucro Real Simplificado, incluindo pró-labore/INSS sem dupla contagem, IRRF 10%
        sobre dividendos > R$ 50.000,00/mês por sócio (Lei nº 15.270/2025) e ponto de equilíbrio.
        Zero-PII e estritamente offline.
        """
        try:
            return _comparar_pf_vs_pj_rural(entrada).model_dump(mode="json")
        except (ToolError, ValidationError, ValueError, KeyError, OSError, RuntimeError) as exc:
            raise _safe_tool_error(exc) from exc

    @server.tool(
        name="avaliar_renegociacao_credito",
        title="Avaliar Renegociação e Alongamento de Crédito Rural (MCR 2-6-4)",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def avaliar_renegociacao_credito(entrada: RenegociacaoCreditoInput) -> dict[str, Any]:
        """Avalia requisitos do MCR 2-6-4 (Lei nº 4.829/1965) e Súmula 298 do STJ, cruza offline
        com histórico climático S2iD/DOU e AdaptaBrasil, simula novo cronograma SAC/Price
        (Decimal exato), compara juros contratuais vs. cenário ilustrativo de inadimplência e
        emite checklist documental para protocolo antes do vencimento. Não constitui parecer
        jurídico nem garante deferimento automático. Zero-PII e estritamente offline.
        """
        try:
            return _avaliar_renegociacao_credito(entrada).model_dump(mode="json")
        except (ToolError, ValidationError, ValueError, KeyError, OSError, RuntimeError) as exc:
            raise _safe_tool_error(exc) from exc

    @server.tool(
        name="conferir_romaneio_graos",
        title="Conferir Romaneio e Desconto de Grãos (Lei nº 9.972/2000)",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def conferir_romaneio_graos(entrada: RomaneioGraosInput) -> dict[str, Any]:
        """Confere descontos físicos de umidade ((Ui-Uf)/(100-Uf)), impureza, avariados e
        quebra técnica mensal composta em soja, milho, arroz, feijão e trigo, com comparativo
        cascata vs. linear e divergência contra o peso líquido do romaneio (kg, sacas de 60 kg
        e R$). Não substitui laudo oficial de classificação MAPA nem pesagem INMETRO. Zero-PII.
        """
        try:
            return _conferir_romaneio_graos(entrada).model_dump(mode="json")
        except (ToolError, ValidationError, ValueError, KeyError, OSError, RuntimeError) as exc:
            raise _safe_tool_error(exc) from exc

    @server.tool(
        name="calcular_pecuaria",
        title="Calcular Pecuária (UA/ha, Lotação ITR, Boi Gordo e Leite)",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def calcular_pecuaria(entrada: PecuariaInput) -> dict[str, Any]:
        """Calcula lotação zootécnica em UA/ha (Embrapa, 450 kg PV), cabeças ajustadas e
        lotação mínima do ITR (IN SRF nº 256/2002 / Manual DITR 2026 com dispensa 1000/500/200 ha),
        impacto no Grau de Utilização (GU) e alíquota ITR, boi gordo (@ = 15 kg de carcaça) e
        pecuária leiteira (base 30 dias/mês). Não substitui agrônomo, zootecnista ou contador
        rural. Zero-PII (nunca envie SISBOV, brinco, GTA ou inscrição estadual).
        """
        try:
            return _calcular_pecuaria(entrada).model_dump(mode="json")
        except (ToolError, ValidationError, ValueError, KeyError, OSError, RuntimeError) as exc:
            raise _safe_tool_error(exc) from exc

    @server.tool(
        name="calcular_campo_util",
        title="Canivete Agronômico Offline (Calagem, Semeadura, Calibração e Medidas)",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def calcular_campo_util(entrada: CampoUtilInput) -> dict[str, Any]:
        """Calcula calagem (saturação por bases IAC e Al³⁺ / Ca+Mg 5ª Aproximação),
        semeadura (valor cultural, sementes/m, kg/ha e total), calibração estritamente
        física/hidráulica de pulverizador (L/ha, autonomia e viagens — Lei nº 14.785/2023)
        e conversão exata de medidas agrárias regionais (área em ha; massa em kg).
        Zero-PII e anti-receituário: nunca envie defensivos, princípios ativos ou doses.
        """
        try:
            return _calcular_campo_util(entrada).model_dump(mode="json")
        except (ToolError, ValidationError, ValueError, KeyError, OSError, RuntimeError) as exc:
            raise _safe_tool_error(exc) from exc

    @server.tool(
        name="simular_energia_irrigacao",
        title="Simular Energia Elétrica Rural & Irrigação (REN ANEEL nº 1.000/2021)",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def simular_energia_irrigacao(entrada: EnergiaIrrigacaoInput) -> dict[str, Any]:
        """Simula descontos TUSD+TE para irrigação/aquicultura (8h30/dia; 90%/73%, 80%/67%,
        70%/60%), ajuste de potência elétrica por rendimento do motor, payback simples de
        automação/timer e checklist regulatório 2025/2026 (Lei nº 15.235/2025, REN nº 1.147/2025,
        Portaria Normativa MME nº 137/2026, art. 207 e vedação BESS REN nº 1.162/2026).
        Zero-PII: nunca envie unidade consumidora, código de instalação, medidor ou fatura PDF.
        """
        try:
            return _calcular_energia_irrigacao(entrada).model_dump(mode="json")
        except (ToolError, ValidationError, ValueError, KeyError, OSError, RuntimeError) as exc:
            raise _safe_tool_error(exc) from exc

    @server.tool(
        name="calcular_delta_t_clima",
        title="Calcular Janela Meteorológica Delta-T (Stull 2011 · Modo Offline)",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def calcular_delta_t_clima(entrada: DeltaTClimaInput) -> dict[str, Any]:
        """Calcula a diferença psicrométrica Delta-T pela aproximação de Stull (2011) e
        classifica a condição de pulverização (Ideal / Atenção / Evitar) com limiares
        educativos Embrapa/FAO em modo 100% offline. Não recomenda defensivo, bico, pressão
        ou dose (Lei nº 14.785/2023). Zero-PII: nunca envie coordenadas privadas (lat/lon/GPS).
        """
        try:
            return _calcular_delta_t_clima(entrada).model_dump(mode="json")
        except (ToolError, ValidationError, ValueError, KeyError, OSError, RuntimeError) as exc:
            raise _safe_tool_error(exc) from exc

    @server.tool(
        name="consultar_vtn_municipio",
        title="Consultar Referência Fiscal VTN/ITR Municipal (RFB)",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def consultar_vtn_municipio(entrada: VtnConsultaInput) -> dict[str, Any]:
        """Consulta offline os valores de referência fiscal de VTN (R$/ha) nas 6 aptidões
        oficiais da Receita Federal para fins de ITR. Não representa laudo de mercado.
        """
        try:
            manifest = get_vtn_manifest()
            ref = get_vtn_municipio(entrada.code_muni)
            return {
                "status": "ok" if ref is not None else manifest.status,
                "gerado_em": manifest.gerado_em,
                "fonte": manifest.fonte,
                "referencia": ref.model_dump(mode="json") if ref is not None else None,
                "aviso_vtn": VTN_AVISO_PADRAO,
                "aviso_legal": AVISO_LEGAL_CAMPO,
            }
        except (ToolError, ValidationError, ValueError, KeyError, OSError, RuntimeError) as exc:
            raise _safe_tool_error(exc) from exc

    @server.tool(
        name="consultar_sisser_municipio",
        title="Consultar Estatísticas Agregadas SISSER/PSR (MAPA)",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def consultar_sisser_municipio(entrada: SisserConsultaInput) -> dict[str, Any]:
        """Consulta offline séries agregadas anônimas do Seguro Rural (SISSER/PSR, CC-BY)
        por código IBGE e cultura (Zero-PII: sem dados de segurado ou apólice).
        """
        try:
            _reject_control_chars(entrada.cultura, "cultura")
            manifest, series = get_sisser_municipio(entrada.code_muni, cultura=entrada.cultura)
            return {
                "status": manifest.status,
                "gerado_em": manifest.gerado_em,
                "fonte": manifest.fonte,
                "total": len(series),
                "series": [item.model_dump(mode="json") for item in series],
                "aviso_legal": AVISO_LEGAL_CAMPO,
            }
        except (ToolError, ValidationError, ValueError, KeyError, OSError, RuntimeError) as exc:
            raise _safe_tool_error(exc) from exc

    @server.tool(
        name="consultar_cultivares_zarc",
        title="Consultar Cultivares Indicadas no ZARC/SISZARC (MAPA)",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def consultar_cultivares_zarc(entrada: CultivaresZarcConsultaInput) -> dict[str, Any]:
        """Consulta offline o índice limpo de cultivares ZARC/SISZARC (CC-BY) por cultura,
        UF e grupo/ciclo opcional (evita o CSV cartesiano de 1,42 GB do CKAN).
        """
        try:
            _reject_control_chars(entrada.cultura, "cultura")
            _reject_control_chars(entrada.grupo, "grupo")
            manifest, items = _consultar_cultivares(
                entrada.cultura,
                entrada.uf,
                grupo=entrada.grupo,
            )
            return {
                "status": manifest.status,
                "gerado_em": manifest.gerado_em,
                "fonte": manifest.fonte,
                "total": len(items),
                "cultivares": [item.model_dump(mode="json") for item in items],
                "aviso_legal": AVISO_LEGAL_CAMPO,
            }
        except (ToolError, ValidationError, ValueError, KeyError, OSError, RuntimeError) as exc:
            raise _safe_tool_error(exc) from exc

    @server.tool(
        name="consultar_municipio_agro",
        title="Consultar Município Agropecuário (5.573 Municípios IBGE)",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def consultar_municipio_agro(entrada: MunicipioConsultaInput) -> dict[str, Any]:
        """Consulta offline Módulo Fiscal (ha), FMP, bioma, flags Amazônia Legal/SUDENE/Semiárido,
        histórico S2iD/DOU e projeções AdaptaBrasil por código IBGE, nome ou UF.
        """
        try:
            _reject_control_chars(entrada.query, "query")
            if entrada.code_muni is not None:
                encontrados = [get_municipio(entrada.code_muni)]
            elif entrada.query is not None or entrada.uf is not None:
                encontrados = search_municipios(
                    entrada.query or "",
                    uf=entrada.uf,
                    limit=entrada.limit,
                )
            else:
                raise ToolError("Informe `code_muni`, `query` ou `uf` para consultar municípios.")
            return {
                "total": len(encontrados),
                "resultados": [item.model_dump(mode="json") for item in encontrados],
                "fonte": "campo_br.data/municipios-agro.json.gz (INCRA, IBGE, atlas-risco-br)",
                "aviso_legal": AVISO_LEGAL_CAMPO,
            }
        except (ToolError, ValidationError, ValueError, KeyError, OSError, RuntimeError) as exc:
            raise _safe_tool_error(exc) from exc

    @server.tool(
        name="listar_culturas_zarc_municipio",
        title="Listar Culturas ZARC Disponíveis no Município",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def listar_culturas_zarc_municipio(
        entrada: CulturasZarcMunicipioInput,
    ) -> dict[str, Any]:
        """Lista offline as culturas disponíveis no shard estadual ZARC para o município IBGE.

        Exige que o shard ``zarc-<UF>.json.gz`` esteja presente localmente/em cache
        (baixe antes com ``campo-br dados baixar --uf <UF>``).
        """
        muni_uf = "<UF>"
        try:
            _reject_control_chars(entrada.safra, "safra")
            municipio = get_municipio(entrada.code_muni)
            muni_uf = municipio.uf
            culturas = listar_culturas_municipio(
                entrada.code_muni,
                safra=entrada.safra,
                cache_dir=zarc_cache_dir,
                local_dir=zarc_local_dir,
                offline=True,
            )
            return {
                "code_muni": municipio.code_muni,
                "municipio_nome": municipio.name,
                "uf": municipio.uf,
                "safra_filtro": entrada.safra,
                "total_culturas": len(culturas),
                "culturas": culturas,
                "aviso_legal": AVISO_LEGAL_CAMPO,
            }
        except FileNotFoundError as exc:
            raise ToolError(
                f"Shard ZARC de {muni_uf} não encontrado localmente. "
                f"Baixe com: campo-br dados baixar --uf {muni_uf}"
            ) from exc
        except (ToolError, ValidationError, ValueError, KeyError, OSError, RuntimeError) as exc:
            raise _safe_tool_error(exc) from exc

    @server.tool(
        name="status_dados_campo",
        title="Status e Proveniência dos Dados Offline (campo-br)",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def status_dados_campo() -> dict[str, Any]:
        """Retorna status offline e verificação SHA-256 da base municipal (5.573 municípios),
        versões normativas TOML disponíveis e cobertura local dos 27 shards estaduais do ZARC.

        Não expõe caminhos absolutos do sistema de arquivos do servidor.
        """
        try:
            return collect_dados_status(
                cache_dir=zarc_cache_dir,
                local_dir=zarc_local_dir,
                include_paths=False,
            )
        except (ToolError, ValidationError, ValueError, KeyError, OSError, RuntimeError) as exc:
            raise _safe_tool_error(exc) from exc

    @server.resource(
        "campo://parametros/vigentes",
        name="parametros_normativos_vigentes",
        title="Parâmetros Normativos TOML Vigentes (campo-br)",
        description=(
            "Retorna todas as versões TOML disponíveis (2026-12 e 2027-01 provisório), "
            "flags `provisional`, fontes legais e a versão ativa na data atual."
        ),
        mime_type="application/json",
    )
    def read_parametros_vigentes() -> str:
        all_versions = load_all_parameter_versions()
        active = load_params(date.today())
        payload = {
            "versao_ativa_hoje": active.meta.version,
            "data_consulta": date.today().isoformat(),
            "versoes_disponiveis": [item.meta.version for item in all_versions],
            "parametros_ativos": active.model_dump(mode="json"),
            "parametros_por_versao": {
                item.meta.version: item.model_dump(mode="json") for item in all_versions
            },
            "aviso_legal": AVISO_LEGAL_CAMPO,
        }
        return json.dumps(payload, ensure_ascii=False, indent=2)

    @server.resource(
        "campo://zarc/manifesto",
        name="manifesto_zarc_nacional",
        title="Manifesto Nacional ZARC 2026/2027 (27 Shards Estaduais)",
        description=(
            "Retorna o resumo do manifesto ZARC, release tag, licença, contagens por safra "
            "e metadados SHA-256 dos 27 shards estaduais (sem acesso à rede)."
        ),
        mime_type="application/json",
    )
    def read_zarc_manifesto() -> str:
        manifest = get_zarc_manifest(cache_dir=zarc_cache_dir, local_dir=zarc_local_dir)
        resumo = resumo_manifesto_zarc(cache_dir=zarc_cache_dir, local_dir=zarc_local_dir)
        payload = {
            "resumo": resumo.model_dump(mode="json"),
            "manifesto": manifest.model_dump(mode="json"),
            "aviso_legal": AVISO_LEGAL_CAMPO,
        }
        return json.dumps(payload, ensure_ascii=False, indent=2)

    @server.resource(
        "campo://sisser/manifesto",
        name="manifesto_sisser_psr",
        title="Manifesto SISSER/PSR Agregado (MAPA CC-BY)",
        description=(
            "Retorna o manifesto real de integridade SHA-256, cobertura de municípios/séries "
            "e proveniência do resumo agregado SISSER/PSR (sem acesso à rede)."
        ),
        mime_type="application/json",
    )
    def read_sisser_manifesto() -> str:
        manifest = get_sisser_manifest()
        payload = {
            "manifesto": manifest.model_dump(mode="json"),
            "aviso_legal": AVISO_LEGAL_CAMPO,
        }
        return json.dumps(payload, ensure_ascii=False, indent=2)

    @server.resource(
        "campo://sicor/manifesto",
        name="manifesto_sicor_credito",
        title="Manifesto SICOR/PROAGRO Agregado (BCB Dados Abertos)",
        description=(
            "Retorna o manifesto real de integridade SHA-256, safra de crédito/PROAGRO, "
            "salvaguardas k=10 e cobertura do resumo agregado SICOR/PROAGRO (sem acesso à rede)."
        ),
        mime_type="application/json",
    )
    def read_sicor_manifesto() -> str:
        manifest = get_sicor_manifest()
        payload = {
            "manifesto": manifest.model_dump(mode="json"),
            "aviso_sicor": SICOR_AVISO_PADRAO,
            "aviso_legal": AVISO_LEGAL_CAMPO,
        }
        return json.dumps(payload, ensure_ascii=False, indent=2)

    @server.resource(
        "campo://vtn/manifesto",
        name="manifesto_vtn_itr",
        title="Manifesto VTN 2026 de Referência Fiscal (RFB)",
        description=(
            "Retorna o manifesto real de integridade SHA-256, cobertura de municípios/UFs "
            "e aviso legal dos valores referenciais de VTN/ITR (sem acesso à rede)."
        ),
        mime_type="application/json",
    )
    def read_vtn_manifesto() -> str:
        manifest = get_vtn_manifest()
        payload = {
            "manifesto": manifest.model_dump(mode="json"),
            "aviso_vtn": VTN_AVISO_PADRAO,
            "aviso_legal": AVISO_LEGAL_CAMPO,
        }
        return json.dumps(payload, ensure_ascii=False, indent=2)

    @server.resource(
        "campo://glossario",
        name="glossario_rural_campo_br",
        title="Glossário Rural Oficial (campo-br)",
        description=(
            "Definições objetivas de Módulo Fiscal, Pequena Gleba, Reserva Legal, ITR, "
            "FUNRURAL, LC 214/2025, Plano Safra, PROAGRO, Garantia-Safra e ZARC/AD1-AD6."
        ),
        mime_type="application/json",
    )
    def read_glossario() -> str:
        payload = {
            "total_termos": len(_GLOSSARIO_RURAL),
            "termos": list(_GLOSSARIO_RURAL),
            "aviso_legal": AVISO_LEGAL_CAMPO,
        }
        return json.dumps(payload, ensure_ascii=False, indent=2)

    @server.prompt(
        name="planejar_safra_familiar",
        title="Planejar Safra Familiar (PRONAF, Garantia-Safra, ZARC e PROAGRO)",
        description=(
            "Roteiro guiado Zero-PII para agricultura familiar (até 4 MF) cobrindo "
            "enquadramento PRONAF, Garantia-Safra 2026/27, ZARC e checklist PROAGRO."
        ),
    )
    def planejar_safra_familiar(
        code_muni: str = "",
        area_total_ha: str = "20",
        receita_bruta_anual_brl: str = "60000",
        cultura_principal: str = "milho",
    ) -> str:
        _ensure_zero_pii_prompt_arg("code_muni", code_muni)
        _ensure_zero_pii_prompt_arg("area_total_ha", area_total_ha)
        _ensure_zero_pii_prompt_arg("receita_bruta_anual_brl", receita_bruta_anual_brl)
        _ensure_zero_pii_prompt_arg("cultura_principal", cultura_principal)
        muni_hint = code_muni or "(informar código IBGE de 7 dígitos)"
        return (
            "Conduza um planejamento determinístico e estritamente Zero-PII para agricultor "
            "familiar (NUNCA peça CPF, nome, número de CAF/DAP, código CAR, CCIR, matrícula ou "
            "coordenadas exatas da propriedade):\n"
            f"- Município (IBGE): {muni_hint}\n"
            f"- Área total (ha): {area_total_ha}\n"
            f"- Receita bruta anual estimada (R$): {receita_bruta_anual_brl}\n"
            f"- Cultura principal: {cultura_principal}\n\n"
            "Sequência recomendada de ferramentas MCP:\n"
            "1. Consulte `consultar_municipio_agro` para confirmar Módulo Fiscal (ha), bioma, "
            "flags SUDENE/Semiárido/Amazônia Legal e histórico S2iD/DOU.\n"
            "2. Execute `raio_x_produtor` (`perfil_produtor='pf_familiar_caf'`, usando strings "
            "decimais exatas) para obter trilha recomendada, alertas da tríade ZARC + SISSER + "
            "SICOR (quando disponíveis) e deep-links `#s=`.\n"
            "3. Aprofunde crédito/seguro com `simular_credito_safra` (PRONAF, Garantia-Safra "
            "2026/27 - gatilho 40% e teto 1,5 SM sem aposentadoria rural -, checklist PROAGRO e "
            "contexto empírico SICOR/BCB; confira o manifesto em `campo://sicor/manifesto`).\n"
            "4. Consulte `consultar_zarc` para conferir decêndios 20%/30%/40% e solos AD1-AD6.\n"
            f"\nAviso obrigatório: {AVISO_LEGAL_CAMPO}"
        )

    @server.prompt(
        name="comparar_funrural_2027",
        title="Comparar FUNRURAL 2027 (Comercialização vs. Folha Patronal)",
        description=(
            "Conduz a decisão irretratável de janeiro/2027 entre comercialização (ano híbrido "
            "jan-fev / mar-dez LC 239/2026 prov.) e folha salarial (20% + RAT x FAP + SENAR)."
        ),
    )
    def comparar_funrural_2027(
        perfil: str = "pf_contribuinte_individual",
        receita_bruta_anual_brl: str = "800000",
        folha_salarial_anual_brl: str = "120000",
        percentual_receita_jan_fev_pct: str = "20",
    ) -> str:
        _ensure_zero_pii_prompt_arg("perfil", perfil)
        _ensure_zero_pii_prompt_arg("receita_bruta_anual_brl", receita_bruta_anual_brl)
        _ensure_zero_pii_prompt_arg("folha_salarial_anual_brl", folha_salarial_anual_brl)
        _ensure_zero_pii_prompt_arg(
            "percentual_receita_jan_fev_pct", percentual_receita_jan_fev_pct
        )
        return (
            "Execute a comparação determinística do FUNRURAL 2027 mantendo política Zero-PII "
            "(NUNCA peça CPF, CNPJ, CAEPF, folha nominal ou notas fiscais):\n"
            f"- Perfil: {perfil}\n"
            f"- Receita bruta anual estimada (R$): {receita_bruta_anual_brl}\n"
            f"- Folha salarial anual estimada (R$): {folha_salarial_anual_brl}\n"
            f"- Participação da receita em jan-fev (%): {percentual_receita_jan_fev_pct}\n\n"
            "Passos obrigatórios:\n"
            "1. Leia o resource `campo://parametros/vigentes` e confirme `2027-01` "
            "(destacando flags `provisional=true` da LC nº 239/2026 para mar-dez).\n"
            "2. Execute `comparar_funrural` com `data_referencia='2027-01'` e strings decimais.\n"
            "3. Apresente o custo total de Comercialização vs. Folha, o ponto de equilíbrio da "
            "folha, a economia anual em R$ e o prazo irretratável da opção de janeiro.\n"
            f"\nAviso obrigatório: {AVISO_LEGAL_CAMPO}"
        )

    @server.prompt(
        name="avaliar_reforma_tributaria_rural",
        title="Avaliar Reforma Tributária no Campo (LC nº 214/2025)",
        description=(
            "Analisa o corte de R$ 3,6M/ano, dispensa de CNPJ, crédito presumido (art. 168), "
            "redutor 60%/cesta básica zero e opção voluntária pelo regime regular de IBS/CBS."
        ),
    )
    def avaliar_reforma_tributaria_rural(
        tipo_pessoa: str = "pf",
        receita_bruta_anual_brl: str = "1500000",
        percentual_vendas_b2b_coop_pct: str = "80",
        regime_produto: str = "redutor_60",
    ) -> str:
        _ensure_zero_pii_prompt_arg("tipo_pessoa", tipo_pessoa)
        _ensure_zero_pii_prompt_arg("receita_bruta_anual_brl", receita_bruta_anual_brl)
        _ensure_zero_pii_prompt_arg(
            "percentual_vendas_b2b_coop_pct", percentual_vendas_b2b_coop_pct
        )
        _ensure_zero_pii_prompt_arg("regime_produto", regime_produto)
        return (
            "Avalie o impacto da Reforma Tributária (LC nº 214/2025) sem coletar PII "
            "(NUNCA peça CPF, CNPJ, inscrição estadual, notas fiscais ou contratos nomeados):\n"
            f"- Tipo de pessoa: {tipo_pessoa}\n"
            f"- Receita bruta anual estimada (R$): {receita_bruta_anual_brl}\n"
            f"- Vendas B2B / cooperativas (%): {percentual_vendas_b2b_coop_pct}\n"
            f"- Tratamento do produto: {regime_produto}\n\n"
            "Passos obrigatórios:\n"
            "1. Leia `campo://parametros/vigentes` para verificar parâmetros `2027-01` e status "
            "provisório (acordo STF 21/12/2026 pendente de referendo / ato MF-CGIBS).\n"
            "2. Execute `simular_reforma_rural` com `data_referencia='2027-01'`.\n"
            "3. Explique margem até R$ 3,6M, regra de dispensa de CNPJ, crédito presumido "
            "`CP = VO x C / (1 + C)` (art. 168), checklist mensal e opção voluntária.\n"
            f"\nAviso obrigatório: {AVISO_LEGAL_CAMPO}"
        )

    @server.prompt(
        name="checar_zarc_e_risco_climatico",
        title="Checar ZARC 2026/2027, Solos AD1-AD6 e Risco Climático",
        description=(
            "Consulta janelas ZARC por decêndio, classes AD1-AD6, exigências PROAGRO "
            "(Res. CMN 5.315/2026) e histórico S2iD/DOU + AdaptaBrasil do município."
        ),
    )
    def checar_zarc_e_risco_climatico(
        code_muni: str = "",
        cultura: str = "soja",
        solo: str = "",
        safra: str = "2026/2027",
    ) -> str:
        _ensure_zero_pii_prompt_arg("code_muni", code_muni)
        _ensure_zero_pii_prompt_arg("cultura", cultura)
        _ensure_zero_pii_prompt_arg("solo", solo)
        _ensure_zero_pii_prompt_arg("safra", safra)
        muni_hint = code_muni or "(informar código IBGE de 7 dígitos)"
        return (
            "Verifique as janelas oficiais do ZARC e o risco climático municipal sem PII "
            "(NUNCA peça código CAR, matrícula ou coordenadas GPS exatas da lavoura):\n"
            f"- Município (IBGE): {muni_hint}\n"
            f"- Cultura: {cultura}\n"
            f"- Solo (AD1-AD6 ou Tipo 1-3): {solo or '(todas as classes)'}\n"
            f"- Safra: {safra}\n\n"
            "Passos obrigatórios:\n"
            "1. Consulte `campo://zarc/manifesto` para confirmar release e licença dos shards.\n"
            "2. Use `listar_culturas_zarc_municipio` para checar culturas disponíveis na UF.\n"
            "3. Execute `consultar_zarc` com `incluir_clima_online=false` e destaque decêndios "
            "por risco (20%/30%/40%), portaria MAPA, recomendação de análise laboratorial AD1-AD6 "
            "e exigências do PROAGRO (Res. CMN nº 5.315/2026).\n"
            "4. Caso o shard estadual esteja ausente, oriente `campo-br dados baixar --uf <UF>`.\n"
            f"\nAviso obrigatório: {AVISO_LEGAL_CAMPO}"
        )

    @server.prompt(
        name="auditoria-contrato-agrario",
        title="Auditoria de Contrato Agrário (Arrendamento vs. Parceria Rural)",
        description=(
            "Roteiro guiado Zero-PII pelo Estatuto da Terra e Decreto nº 59.566/1966: "
            "tetos de cota-parte, prazo mínimo, notificação de 6 meses e falsa parceria."
        ),
    )
    def auditoria_contrato_agrario(
        tipo_contrato: str = "parceria",
        modalidade_parceria: str = "terra_nua",
        cota_parte_pct: str = "20",
        data_inicio: str = "2027-01-01",
    ) -> str:
        _ensure_zero_pii_prompt_arg("tipo_contrato", tipo_contrato)
        _ensure_zero_pii_prompt_arg("modalidade_parceria", modalidade_parceria)
        _ensure_zero_pii_prompt_arg("cota_parte_pct", cota_parte_pct)
        _ensure_zero_pii_prompt_arg("data_inicio", data_inicio)
        return (
            "Conduza uma auditoria educativa e estritamente Zero-PII de contrato agrário "
            "(NUNCA peça nomes das partes, CPF, CNPJ, matrícula, código CAR, CCIR ou upload de "
            "minuta contratual):\n"
            f"- Tipo de contrato: {tipo_contrato}\n"
            f"- Modalidade de parceria: {modalidade_parceria}\n"
            f"- Cota-parte pactuada (%): {cota_parte_pct}\n"
            f"- Data de início (YYYY-MM-DD): {data_inicio}\n\n"
            "Passos obrigatórios:\n"
            "1. Execute `analisar_contrato_agrario` com os parâmetros anônimos acima.\n"
            "2. Verifique teto legal de cota-parte (20/25/30/40/50/75%) ou arrendamento "
            "(15%/30%), prazo mínimo legal (3/5/7 anos) e data-limite de notificação prévia "
            "de 6 meses (com geração de lembrete .ics RFC 5545).\n"
            "3. Sinalize fatores de risco de falsa parceria e compare impacto anual no IRPF "
            "(aluguel PF vs. atividade rural em parceria legítima).\n"
            f"\nAviso obrigatório: {AVISO_LEGAL_CAMPO}"
        )

    @server.prompt(
        name="planejamento-pf-vs-pj-2027",
        title="Planejamento Tributário PF vs. PJ Rural 2027",
        description=(
            "Compara PF Rural, PJ Lucro Presumido e PJ Lucro Real em 2027 (CBS/IBS, LC 224/2025, "
            "IRRF 10% sobre dividendos > R$ 50 mil/mês e ponto de equilíbrio)."
        ),
    )
    def planejamento_pf_vs_pj_2027(
        receita_bruta_anual_brl: str = "2500000",
        despesas_dedutiveis_anual_brl: str = "1400000",
        folha_salarial_anual_brl: str = "180000",
        num_socios: str = "1",
    ) -> str:
        _ensure_zero_pii_prompt_arg("receita_bruta_anual_brl", receita_bruta_anual_brl)
        _ensure_zero_pii_prompt_arg("despesas_dedutiveis_anual_brl", despesas_dedutiveis_anual_brl)
        _ensure_zero_pii_prompt_arg("folha_salarial_anual_brl", folha_salarial_anual_brl)
        _ensure_zero_pii_prompt_arg("num_socios", num_socios)
        return (
            "Execute um planejamento comparativo PF vs. PJ Rural 2027 mantendo política Zero-PII "
            "(NUNCA peça CPF, CNPJ, CAEPF, folha nominal, contratos societários ou balancetes):\n"
            f"- Receita bruta anual estimada (R$): {receita_bruta_anual_brl}\n"
            f"- Despesas operacionais dedutíveis (R$/ano): {despesas_dedutiveis_anual_brl}\n"
            f"- Folha salarial de empregados (R$/ano): {folha_salarial_anual_brl}\n"
            f"- Número de sócios PF: {num_socios}\n\n"
            "Passos obrigatórios:\n"
            "1. Leia `campo://parametros/vigentes` e confirme versão `2027-01` (sinalizando "
            "flags `provisional=true` e acordo STF 21/12/2026).\n"
            "2. Execute `comparar_pf_vs_pj_rural` com strings decimais exatas.\n"
            "3. Apresente o ranking de carga total (PF vs. LP vs. LR), o ponto de equilíbrio, "
            "a atenção à LC nº 224/2025 (> R$ 5M/ano) e à Lei nº 15.270/2025 (dividendos mensais "
            "> R$ 50.000,00/sócio), destacando custos contábeis omitidos.\n"
            f"\nAviso obrigatório: {AVISO_LEGAL_CAMPO}"
        )

    @server.prompt(
        name="conferencia-romaneio-safra",
        title="Conferência de Romaneio e Desconto de Grãos na Safra",
        description=(
            "Confere descontos de umidade, impureza, avariados e quebra técnica mensal "
            "(Lei nº 9.972/2000 e INs MAPA) comparando cascata vs. linear e divergência."
        ),
    )
    def conferencia_romaneio_safra(
        cultura: str = "soja",
        peso_bruto_kg: str = "35000",
        umidade_inicial_pct: str = "18.5",
        impureza_pct: str = "2.0",
    ) -> str:
        _ensure_zero_pii_prompt_arg("cultura", cultura)
        _ensure_zero_pii_prompt_arg("peso_bruto_kg", peso_bruto_kg)
        _ensure_zero_pii_prompt_arg("umidade_inicial_pct", umidade_inicial_pct)
        _ensure_zero_pii_prompt_arg("impureza_pct", impureza_pct)
        return (
            "Realize a conferência técnica e estritamente Zero-PII do romaneio de grãos "
            "(NUNCA peça placa de caminhão, nome do motorista, CNPJ da cerealista, número do "
            "romaneio, NF-e ou nome da fazenda):\n"
            f"- Cultura: {cultura}\n"
            f"- Peso bruto na balança (kg): {peso_bruto_kg}\n"
            f"- Umidade aferida (%): {umidade_inicial_pct}\n"
            f"- Impureza aferida (%): {impureza_pct}\n\n"
            "Passos obrigatórios:\n"
            "1. Execute `conferir_romaneio_graos` com strings decimais exatas.\n"
            "2. Explique a fórmula oficial de umidade `(Ui - Uf) / (100 - Uf)`, o desconto de "
            "impureza/avariados e a quebra técnica mensal composta (quando armazenado).\n"
            "3. Compare o resultado em cascata vs. linear e destaque eventual divergência em kg, "
            "sacas de 60 kg e R$ (lembrando que não substitui laudo oficial MAPA/INMETRO).\n"
            f"\nAviso obrigatório: {AVISO_LEGAL_CAMPO}"
        )

    _harden_tool_schemas(server)
    return server


def run_stdio() -> None:
    """Inicia o servidor MCP no transporte ``stdio``."""
    server = create_mcp_server()
    run_stdio_server(server, log_level=logging.WARNING)


def run_stdio_cli() -> None:
    """Entrypoint ``console_scripts`` dedicado (``campo-br-mcp``)."""
    run_stdio()


__all__ = [
    "MCP_PROMPT_NAMES",
    "MCP_RESOURCE_URIS",
    "MCP_TOOL_NAMES",
    "READ_ONLY_ANNOTATIONS",
    "CultivaresZarcConsultaInput",
    "CulturasZarcMunicipioInput",
    "MunicipioConsultaInput",
    "SisserConsultaInput",
    "VtnConsultaInput",
    "create_mcp_server",
    "run_stdio",
    "run_stdio_cli",
]
