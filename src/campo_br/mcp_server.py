"""Servidor MCP v2 (stdio, read-only, Zero-PII e offline) do ``campo-br``."""

from __future__ import annotations

import json
import logging
from datetime import date
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.shared.exceptions import MCPError
from mcp.types import INVALID_PARAMS, ToolAnnotations
from pydantic import Field, ValidationError

from campo_br import __version__
from campo_br.catalog.municipios import get_municipio, search_municipios
from campo_br.catalog.zarc import get_zarc_manifest
from campo_br.core.citations import AVISO_LEGAL_CAMPO
from campo_br.core.zero_pii import detect_pii_in_string
from campo_br.models._base import StrictInputModel, UfBrasil
from campo_br.models.credito_safra import CreditoSafraInput
from campo_br.models.funrural import FunruralInput
from campo_br.models.raio_x import RaioXProdutorInput
from campo_br.models.reforma_rural import ReformaRuralInput
from campo_br.models.terra_itr import CodeMuniInput, TerraItrInput
from campo_br.models.zarc import ZarcInput
from campo_br.params import load_all_parameter_versions, load_params
from campo_br.rules.credito_safra import calcular_credito_safra
from campo_br.rules.funrural import calcular_funrural
from campo_br.rules.raio_x import calcular_raio_x
from campo_br.rules.reforma_rural import calcular_reforma_rural
from campo_br.rules.terra_itr import calcular_terra_itr as _calcular_terra_itr
from campo_br.rules.zarc import (
    consultar_zarc as _consultar_zarc,
)
from campo_br.rules.zarc import (
    listar_culturas_municipio,
    resumo_manifesto_zarc,
)

logger = logging.getLogger(__name__)

READ_ONLY_ANNOTATIONS = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)

MCP_TOOL_NAMES: tuple[str, ...] = (
    "raio_x_produtor",
    "consultar_zarc",
    "comparar_funrural",
    "simular_reforma_rural",
    "simular_credito_safra",
    "calcular_terra_itr",
    "consultar_municipio_agro",
    "listar_culturas_zarc_municipio",
)

MCP_PROMPT_NAMES: tuple[str, ...] = (
    "planejar_safra_familiar",
    "comparar_funrural_2027",
    "avaliar_reforma_tributaria_rural",
    "checar_zarc_e_risco_climatico",
)

MCP_RESOURCE_URIS: tuple[str, ...] = (
    "campo://parametros/vigentes",
    "campo://zarc/manifesto",
)

_INSTRUCTIONS = (
    "Servidor determinístico, 100% offline e Zero-PII para o produtor rural brasileiro. "
    "Use apenas dados anônimos (código IBGE municipal de 7 dígitos, área em ha, valores "
    "monetários em string decimal exata, categorias e flags booleanas). NUNCA envie CPF, CNPJ, "
    "código CAR, CCIR, NIRF/CIB, número de CAF/DAP, matrícula, chave NF-e/NFP-e, dados bancários, "
    "nome ou coordenadas exatas de propriedade privada — entradas com PII são rejeitadas sem ecoar "
    "o dado. Todas as 8 tools operam estritamente offline (`openWorldHint=false`) com saídas "
    "decimais exatas em string e citações legais. Resultados são informativos/educacionais e não "
    "substituem agrônomo, contador rural, EMATER/ATER ou instituição financeira."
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


def _sanitize_text(message: str) -> str:
    """Impede que mensagens de erro ecoem qualquer padrão detectável de PII."""
    reason = detect_pii_in_string(message)
    if reason is not None:
        return f"Entrada rejeitada pela política Zero-PII: {reason}"
    return message


def _format_validation_error(exc: ValidationError) -> str:
    """Formata erros Pydantic sem expor ``input_value`` (garantia Zero-PII)."""
    parts: list[str] = []
    for err in exc.errors(include_input=False, include_url=False):
        loc = ".".join(str(item) for item in err.get("loc", ()))
        msg = _sanitize_text(str(err.get("msg", "Valor inválido.")))
        parts.append(f"{loc}: {msg}" if loc else msg)
    if not parts:
        return "Entrada inválida."
    return "; ".join(parts)


def _safe_tool_error(exc: Exception) -> ToolError:
    if isinstance(exc, ToolError):
        return exc
    if isinstance(exc, ValidationError):
        return ToolError(_format_validation_error(exc))
    if isinstance(exc, KeyError):
        raw = str(exc.args[0]) if exc.args else "Registro não encontrado."
        return ToolError(_sanitize_text(raw))
    return ToolError(_sanitize_text(str(exc)))


def _ensure_zero_pii_arg(name: str, value: str) -> None:
    reason = detect_pii_in_string(value)
    if reason is not None:
        raise ToolError(f"Parâmetro '{name}' rejeitado pela política Zero-PII: {reason}")


def _ensure_zero_pii_prompt_arg(name: str, value: str) -> None:
    reason = detect_pii_in_string(value)
    if reason is not None:
        raise MCPError(
            INVALID_PARAMS,
            f"Parâmetro '{name}' rejeitado pela política Zero-PII: {reason}",
        )


def _validate_version_or_date(data_referencia: str | None) -> str | None:
    if data_referencia is None:
        return None
    cleaned = data_referencia.strip()
    if not cleaned:
        return None
    _ensure_zero_pii_arg("data_referencia", cleaned)
    # Revalida via load_params para falhar cedo e de forma determinística.
    load_params(cleaned)
    return cleaned


def _reject_control_chars(value: str | None, field_name: str) -> None:
    if value is not None and any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value):
        raise ToolError(f"Caracteres de controle não são permitidos em '{field_name}'.")


def create_mcp_server(
    *,
    zarc_cache_dir: Path | None = None,
    zarc_local_dir: Path | None = None,
) -> MCPServer:
    """Constrói e registra 8 tools read-only, 4 prompts e 2 resources no ``MCPServer`` v2."""
    server = MCPServer(
        name="campo-br",
        title="campo-br (Ferramentas Rurais BR — Zero-PII)",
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
            return calcular_raio_x(
                entrada,
                zarc_cache_dir=zarc_cache_dir,
                zarc_local_dir=zarc_local_dir,
            ).model_dump(mode="json")
        except (ToolError, ValidationError, ValueError, KeyError, FileNotFoundError) as exc:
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
        except (ToolError, ValidationError, ValueError, KeyError, FileNotFoundError) as exc:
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
        except (ToolError, ValidationError, ValueError, KeyError) as exc:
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
        except (ToolError, ValidationError, ValueError, KeyError) as exc:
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
        except (ToolError, ValidationError, ValueError, KeyError) as exc:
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
        except (ToolError, ValidationError, ValueError, KeyError) as exc:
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
        except (ToolError, ValidationError, ValueError, KeyError) as exc:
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
        try:
            _reject_control_chars(entrada.safra, "safra")
            municipio = get_municipio(entrada.code_muni)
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
            muni_uf = ""
            try:
                muni_uf = get_municipio(entrada.code_muni).uf
            except (ValueError, KeyError):
                muni_uf = "<UF>"
            raise ToolError(
                f"Shard ZARC de {muni_uf} não encontrado localmente. "
                f"Baixe com: campo-br dados baixar --uf {muni_uf}"
            ) from exc
        except (ToolError, ValidationError, ValueError, KeyError) as exc:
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
            "decimais exatas) para obter trilha recomendada, alertas e deep-links `#s=`.\n"
            "3. Aprofunde crédito/seguro com `simular_credito_safra` (PRONAF, Garantia-Safra "
            "2026/27 — gatilho 40% e teto 1,5 SM sem aposentadoria rural — e checklist PROAGRO).\n"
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

    return server


def run_stdio() -> None:
    """Inicia o servidor MCP no transporte ``stdio``."""
    logging.basicConfig(level=logging.WARNING)
    server = create_mcp_server()
    server.run(transport="stdio")


def run_stdio_cli() -> None:
    """Entrypoint ``console_scripts`` dedicado (``campo-br-mcp``)."""
    run_stdio()


__all__ = [
    "MCP_PROMPT_NAMES",
    "MCP_RESOURCE_URIS",
    "MCP_TOOL_NAMES",
    "READ_ONLY_ANNOTATIONS",
    "CulturasZarcMunicipioInput",
    "MunicipioConsultaInput",
    "create_mcp_server",
    "run_stdio",
    "run_stdio_cli",
]
