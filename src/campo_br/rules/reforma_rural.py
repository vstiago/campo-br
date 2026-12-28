"""Motor determinístico da Reforma Tributária no Campo (LC nº 214/2025, arts. 164-168).

Regras implementadas com aritmética exata (``Decimal`` / ``ROUND_HALF_UP``) e
parâmetros normativos carregados exclusivamente dos arquivos TOML via ``load_params``:

- Enquadramento no corte anual de não contribuinte (LC nº 214/2025, art. 164):
  receita bruta anual inferior ao limite parametrizado (R$ 3.600.000,00) ou
  produtor rural integrado (Lei nº 13.288/2016; art. 164, II).
- Dispensa de CNPJ técnico até 31/12/2028 para PF não contribuinte fora do regime
  regular, conforme parâmetro ``dispensa_cnpj_ate`` do TOML.
- Cronograma de início efetivo (CBS + IBS teste, Res. Senado nº 61/2026) e flag
  provisória do acordo STF de 21/12/2026 (adiamento para 01/03/2027 na versão
  ``2027-01``, pendente de referendo no plenário).
- Crédito presumido do comprador PJ (LC nº 214/2025, art. 168):
  ``CP = VO x C / (1 + C)``, avaliado sem arredondamento intermediário como
  ``(VO x c_pct) / (100 + c_pct)`` com ``ROUND_HALF_UP`` apenas na fronteira BRL.
- Simulador comparativo de opção voluntária pelo regime regular (mix B2B/cooperativa
  vs. consumidor final, redutor agro/alimentos, cesta básica alíquota zero, créditos
  sobre insumos, custo de conformidade e checklist de rotina fiscal mensal).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from campo_br.core.citations import (
    AVISO_LEGAL_CAMPO,
    ActionStep,
    LegalCitation,
    StatutoryDeadline,
)
from campo_br.core.money import CEM, ZERO, format_brl, quantize_brl, quantize_pct
from campo_br.models.reforma_rural import (
    EnquadramentoReforma,
    RecomendacaoRegime,
    ReformaRuralInput,
    ReformaRuralResult,
)
from campo_br.params import ReformaRuralParams, StatutoryParams, load_params

_URL_EC_132 = "https://www.planalto.gov.br/ccivil_03/constituicao/emendas/emc/emc132.htm"
_URL_LC_214 = "https://www.planalto.gov.br/ccivil_03/leis/lcp/lcp214.htm"
_URL_LEI_13288 = "https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2016/lei/l13288.htm"
_URL_RFB = "https://www.gov.br/receitafederal/pt-br"

_PCT_PROXIMIDADE_LIMITE = Decimal("80")


def _fmt_pct_br(value: Decimal) -> str:
    """Formata um percentual Decimal com vírgula decimal (padrão pt-BR)."""
    return f"{value}".replace(".", ",")


def _calcular_credito_presumido(valor_operacao: Decimal, c_pct: Decimal) -> Decimal:
    """Calcula ``CP = VO x C / (1 + C)`` com ``C = c_pct / 100`` em aritmética exata."""
    if valor_operacao == ZERO or c_pct == ZERO:
        return ZERO
    return quantize_brl((valor_operacao * c_pct) / (CEM + c_pct))


def _resolve_aliquota_saida(
    payload: ReformaRuralInput,
    rp: ReformaRuralParams,
) -> tuple[Decimal, Decimal]:
    """Retorna ``(redutor_aplicado_pct, aliquota_efetiva_saida_exata_pct)`` sem truncamento."""
    aliquota_padrao = rp.cbs_efetiva_pct + rp.ibs_teste_pct
    if payload.regime_produto == "cesta_basica_zero":
        return Decimal("100.00"), Decimal("0")
    if payload.regime_produto == "redutor_60":
        fator_remanescente = (CEM - rp.redutor_agro_alimentos_pct) / CEM
        return rp.redutor_agro_alimentos_pct, aliquota_padrao * fator_remanescente
    return Decimal("0.00"), aliquota_padrao


def _build_deadlines(
    dispensa_cnpj_aplicavel: bool,
    rp: ReformaRuralParams,
) -> list[StatutoryDeadline]:
    inicio_str = rp.inicio_cobranca_efetiva.strftime("%d/%m/%Y")
    desc_inicio = (
        f"Início previsto da cobrança efetiva de CBS ({_fmt_pct_br(rp.cbs_efetiva_pct)}%) "
        f"+ IBS teste ({_fmt_pct_br(rp.ibs_teste_pct)}%) e do CNPJ técnico para produtores "
        f"enquadrados como contribuintes ({inicio_str})."
    )
    if rp.provisional:
        desc_inicio += (
            " Prazo decorrente do acordo homologado no STF em 21/12/2026 "
            "(pendente de referendo no plenário)."
        )
    prazos: list[StatutoryDeadline] = [
        StatutoryDeadline(
            descricao=desc_inicio,
            prazo_quantidade=0,
            unidade="dias_corridos",
            data_limite=rp.inicio_cobranca_efetiva,
            base_legal=rp.legal_basis,
            provisional=rp.provisional,
        )
    ]

    if dispensa_cnpj_aplicavel:
        dispensa_str = rp.dispensa_cnpj_ate.strftime("%d/%m/%Y")
        prazos.append(
            StatutoryDeadline(
                descricao=(
                    f"Prazo de dispensa de inscrição no CNPJ técnico até {dispensa_str} "
                    "para o produtor rural pessoa física não contribuinte que não optar "
                    "voluntariamente pelo regime regular."
                ),
                prazo_quantidade=0,
                unidade="dias_corridos",
                data_limite=rp.dispensa_cnpj_ate,
                base_legal="LC nº 214/2025, arts. 164 e 165; regulamentação RFB/CGIBS",
                provisional=False,
            )
        )

    return prazos


def _build_checklist(
    payload: ReformaRuralInput,
    enquadramento: EnquadramentoReforma,
    dispensa_cnpj_aplicavel: bool,
    rp: ReformaRuralParams,
) -> list[ActionStep]:
    inicio_str = rp.inicio_cobranca_efetiva.strftime("%d/%m/%Y")
    dispensa_str = rp.dispensa_cnpj_ate.strftime("%d/%m/%Y")
    limite_str = format_brl(rp.limite_nao_contribuinte_anual)

    if enquadramento == "nao_contribuinte":
        return [
            ActionStep(
                ordem=1,
                canal="Controle interno / Contador rural",
                acao=(
                    f"Monitorar mensalmente a receita bruta acumulada frente ao limite anual "
                    f"de {limite_str} (LC nº 214/2025, art. 164), considerando vendas totais "
                    "fora de contratos de integração."
                ),
                documentos_sugeridos=[
                    "Planilha de faturamento mensal",
                    "Notas fiscais de venda emitidas (NFA-e/NF-e rural)",
                ],
            ),
            ActionStep(
                ordem=2,
                canal="Secretaria da Fazenda Estadual (SEFAZ)",
                acao=(
                    "Continuar emitindo nota fiscal de produtor rural (NFA-e/NF-e) conforme "
                    "regras estaduais vigentes, sem destaque de débito próprio de IBS/CBS."
                ),
                documentos_sugeridos=[
                    "Inscrição estadual de produtor rural",
                    "Comprovantes de comercialização",
                ],
            ),
            ActionStep(
                ordem=3,
                canal="Arquivo fiscal do produtor",
                acao=(
                    "Guardar todas as notas fiscais de aquisição de insumos, energia e serviços "
                    "para reavaliar a opção voluntária ou suportar transição caso ultrapasse o "
                    "limite."
                ),
                documentos_sugeridos=[
                    "XML/DANFE de compra de insumos",
                    "Contratos de parceria ou integração (quando aplicável)",
                ],
            ),
            ActionStep(
                ordem=4,
                canal="Receita Federal / CGIBS",
                acao=(
                    (
                        f"Acompanhar a dispensa do CNPJ técnico até {dispensa_str} (PF não "
                        "contribuinte) e aplicar o percentual C de crédito presumido (art. 168) "
                        "do grupo oficial da Portaria Conjunta MF/CGIBS nº 17/2026 para "
                        "compradores PJ."
                    )
                    if dispensa_cnpj_aplicavel and rp.credito_presumido_grupos
                    else (
                        f"Acompanhar a dispensa do CNPJ técnico até {dispensa_str} (PF não "
                        "contribuinte) e a publicação do percentual anual C de crédito presumido "
                        "(art. 168) para compradores PJ."
                    )
                    if dispensa_cnpj_aplicavel
                    else (
                        "Aplicar o percentual C de crédito presumido (art. 168) do grupo oficial "
                        "da Portaria Conjunta MF/CGIBS nº 17/2026 para compradores PJ e "
                        "confirmar com contador rural o enquadramento da PJ."
                    )
                    if rp.credito_presumido_grupos
                    else (
                        "Acompanhar a publicação do percentual anual C de crédito presumido "
                        "(art. 168) para compradores PJ e confirmar com contador rural o "
                        "enquadramento da PJ."
                    )
                ),
                documentos_sugeridos=["Atos conjuntos MF/CGIBS e INs da RFB"],
                url_oficial=_URL_RFB,
            ),
        ]

    steps: list[ActionStep] = []
    ordem = 1
    if payload.tipo_pessoa == "pf":
        steps.append(
            ActionStep(
                ordem=ordem,
                canal="Receita Federal (REDESIM / e-CAC)",
                acao=(
                    f"Providenciar ou ativar inscrição no CNPJ técnico do produtor rural PF "
                    f"antes do início operacional ({inicio_str}) para habilitação no regime "
                    "regular do IBS/CBS."
                ),
                documentos_sugeridos=[
                    "Documentos de identificação junto à RFB",
                    "Inscrição estadual de produtor rural",
                ],
                url_oficial=_URL_RFB,
            )
        )
        ordem += 1

    steps.extend(
        [
            ActionStep(
                ordem=ordem,
                canal="Sistema emissor / SEFAZ",
                acao=(
                    "Emitir NF-e/NFA-e com destaque de IBS/CBS e correta classificação fiscal "
                    "da produção (NCM e cClassTrib: redutor agro, cesta básica alíquota zero "
                    "ou alíquota padrão)."
                ),
                documentos_sugeridos=[
                    "Cadastro de produtos com NCM/cClassTrib validado pelo contador",
                    "Certificado digital ativo",
                ],
            ),
            ActionStep(
                ordem=ordem + 1,
                canal="Portal da Apuração Assistida (RFB / CGIBS)",
                acao=(
                    "Conferir mensalmente a escrituração e a apuração assistida de débitos de "
                    "saída e créditos sobre insumos tributados, validando pagamentos e "
                    "eventuais retenções/split payment."
                ),
                documentos_sugeridos=[
                    "XMLs de saída e entrada do mês",
                    "Conciliação financeira de liquidações",
                ],
                url_oficial=_URL_RFB,
            ),
            ActionStep(
                ordem=ordem + 2,
                canal="Contabilidade rural / RFB",
                acao=(
                    "Solicitar ressarcimento ou compensação de saldo credor acumulado "
                    "(comum em operações de cesta básica alíquota zero ou exportação) e "
                    "arquivar as obrigações acessórias mensais."
                ),
                documentos_sugeridos=[
                    "Demonstrativo mensal de saldo IBS/CBS",
                    "Comprovantes de aquisição e pagamento de insumos",
                ],
                url_oficial=_URL_RFB,
            ),
        ]
    )
    return steps


def _build_citations(
    payload: ReformaRuralInput,
    rp: ReformaRuralParams,
) -> list[LegalCitation]:
    inicio_str = rp.inicio_cobranca_efetiva.strftime("%d/%m/%Y")
    limite_str = format_brl(rp.limite_nao_contribuinte_anual)
    dispensa_str = rp.dispensa_cnpj_ate.strftime("%d/%m/%Y")

    citacoes: list[LegalCitation] = [
        LegalCitation(
            norma="EC nº 132/2023",
            dispositivo="Sistema Tributário Nacional (IBS/CBS)",
            url_oficial=_URL_EC_132,
            resumo=(
                "Emenda Constitucional da Reforma Tributária que instituiu a CBS (federal) "
                "e o IBS (estadual/municipal) com regime não cumulativo pleno."
            ),
        ),
        LegalCitation(
            norma="LC nº 214/2025",
            dispositivo="Arts. 164 a 168",
            url_oficial=_URL_LC_214,
            resumo=(
                f"Define o limite de receita anual inferior a {limite_str} para produtor rural "
                "não contribuinte (art. 164), o produtor integrado, a opção voluntária pelo "
                "regime regular, a dispensa de CNPJ técnico até "
                f"{dispensa_str} para PF não contribuinte e o crédito presumido do comprador "
                "PJ pela fórmula CP = VO x C / (1 + C) (art. 168)."
            ),
        ),
        LegalCitation(
            norma="LC nº 214/2025",
            dispositivo="Regimes diferenciados (Anexo I e Anexo IX)",
            url_oficial=_URL_LC_214,
            resumo=(
                f"Prevê redução de {_fmt_pct_br(rp.redutor_agro_alimentos_pct)}% nas alíquotas "
                "para insumos agropecuários e alimentos selecionados (Anexo IX) e alíquota zero "
                "para itens da Cesta Básica Nacional de Alimentos (Anexo I). Operações em ato "
                "cooperativo e contratos de integração possuem regramento específico que deve ser "
                "validado com contador rural."
            ),
        ),
        LegalCitation(
            norma="Decreto nº 12.955/2026 e Resolução do Senado Federal nº 61/2026",
            dispositivo="Alíquotas de referência e cobrança efetiva 2027",
            resumo=(
                f"Parâmetros de CBS referência ({_fmt_pct_br(rp.cbs_referencia_pct)}%), "
                f"CBS efetiva ({_fmt_pct_br(rp.cbs_efetiva_pct)}%) e IBS teste "
                f"({_fmt_pct_br(rp.ibs_teste_pct)}%)."
            ),
            provisional=False,
        ),
    ]

    if payload.produtor_integrado:
        citacoes.append(
            LegalCitation(
                norma="Lei nº 13.288/2016",
                dispositivo="Contratos de integração vertical agropecuária",
                url_oficial=_URL_LEI_13288,
                resumo=(
                    "Disciplina a relação entre produtor integrado e integradora referida no "
                    "art. 164, II, da LC nº 214/2025."
                ),
            )
        )

    if rp.credito_presumido_grupos:
        citacoes.append(
            LegalCitation(
                norma="Portaria Conjunta MF/CGIBS nº 17/2026",
                dispositivo="Anexo I (DOU 17/12/2026 - Edição Extra D)",
                resumo=(
                    "Define os percentuais oficiais C de crédito presumido (art. 168 da "
                    "LC nº 214/2025) por grupo de produtos (de 1,595% para integrado até "
                    "4,400% no Grupo 3; 2,615% soja, 4,118% milho e 3,149% geral)."
                ),
                provisional=False,
            )
        )

    if rp.provisional:
        citacoes.append(
            LegalCitation(
                norma="Acordo MF/AGU/CG-IBS homologado no STF (21/12/2026)",
                dispositivo=f"Adiamento proposto para {inicio_str}",
                resumo=rp.nota_transicao,
                provisional=True,
            )
        )

    return citacoes


def calcular_reforma_rural(
    payload: ReformaRuralInput,
    *,
    params: StatutoryParams | None = None,
    version_or_date: str | date | None = None,
) -> ReformaRuralResult:
    """Executa enquadramento, crédito presumido (art. 168) e simulação IBS/CBS no campo."""
    if params is not None and version_or_date is not None:
        raise ValueError("Informe apenas 'params' ou 'version_or_date', não ambos.")

    resolved_params = params if params is not None else load_params(version_or_date)
    rp = resolved_params.reforma_rural

    limite = quantize_brl(rp.limite_nao_contribuinte_anual)
    receita_total = quantize_brl(payload.receita_bruta_anual_brl)
    abaixo_limite = receita_total < limite

    margem_ate_limite_brl = limite - receita_total if abaixo_limite else ZERO
    excedente_limite_brl = receita_total - limite if receita_total > limite else ZERO
    percentual_limite_utilizado_pct = quantize_pct((receita_total * CEM) / limite, places=4)

    elegivel_nao_contribuinte = abaixo_limite or payload.produtor_integrado

    if not elegivel_nao_contribuinte:
        enquadramento: EnquadramentoReforma = "contribuinte_obrigatorio"
    elif payload.optar_regime_regular:
        enquadramento = "contribuinte_optante_voluntario"
    else:
        enquadramento = "nao_contribuinte"

    is_pf = payload.tipo_pessoa == "pf"
    dispensa_cnpj_aplicavel = is_pf and enquadramento == "nao_contribuinte"
    dispensa_cnpj_ate: date | None = rp.dispensa_cnpj_ate if dispensa_cnpj_aplicavel else None
    exige_cnpj_tecnico = is_pf and enquadramento != "nao_contribuinte"

    aliquota_padrao_exact = rp.cbs_efetiva_pct + rp.ibs_teste_pct
    redutor_aplicado_pct, aliquota_saida_exact = _resolve_aliquota_saida(payload, rp)
    aliquota_insumos_exact = (
        aliquota_padrao_exact
        if payload.aliquota_media_insumos_pct is None
        else payload.aliquota_media_insumos_pct
    )

    # Divisão exata do mix de vendas (soma == receita_total)
    receita_b2b_coop_brl = quantize_brl(
        (receita_total * payload.percentual_vendas_b2b_coop_pct) / CEM
    )
    receita_consumidor_final_brl = receita_total - receita_b2b_coop_brl

    # Crédito presumido do comprador PJ (LC 214/2025, art. 168: CP = VO x C / (1 + C))
    # Preserva precisão exata de c_pct; arredonda ROUND_HALF_UP apenas na fronteira BRL.
    credito_presumido_c_provisorio = (
        payload.credito_presumido_c_pct is None and rp.credito_presumido_c_default_pct == ZERO
    )
    c_pct_exact = (
        rp.credito_presumido_c_default_pct
        if payload.credito_presumido_c_pct is None
        else payload.credito_presumido_c_pct
    )
    fator_credito_presumido_efetivo_pct = (
        Decimal("0.0000")
        if c_pct_exact == ZERO
        else quantize_pct(
            (c_pct_exact * CEM) / (CEM + c_pct_exact),
            places=4,
        )
    )

    valor_operacao_ref: Decimal | None = None
    credito_presumido_operacao_brl: Decimal | None = None
    if payload.valor_operacao_credito_presumido_brl is not None:
        valor_operacao_ref = quantize_brl(payload.valor_operacao_credito_presumido_brl)
        credito_presumido_operacao_brl = _calcular_credito_presumido(
            valor_operacao_ref,
            c_pct_exact,
        )

    credito_presumido_b2b_anual_brl = _calcular_credito_presumido(
        receita_b2b_coop_brl,
        c_pct_exact,
    )

    # Débitos e créditos no regime regular (sem arredondamento intermediário de alíquotas)
    debito_saida_b2b_brl = quantize_brl((receita_b2b_coop_brl * aliquota_saida_exact) / CEM)
    debito_saida_consumidor_final_brl = quantize_brl(
        (receita_consumidor_final_brl * aliquota_saida_exact) / CEM
    )
    debito_saida_total_brl = debito_saida_b2b_brl + debito_saida_consumidor_final_brl

    insumos_brl = quantize_brl(payload.insumos_tributados_anual_brl)
    credito_insumos_estimado_brl = quantize_brl((insumos_brl * aliquota_insumos_exact) / CEM)
    custo_conformidade_brl = quantize_brl(payload.custo_conformidade_anual_brl)

    saldo_ibs_cbs_regular_brl = debito_saida_total_brl - credito_insumos_estimado_brl
    if saldo_ibs_cbs_regular_brl > ZERO:
        imposto_liquido_a_recolher_regular_brl = saldo_ibs_cbs_regular_brl
        credito_acumulado_regular_brl = ZERO
    elif saldo_ibs_cbs_regular_brl < ZERO:
        imposto_liquido_a_recolher_regular_brl = ZERO
        credito_acumulado_regular_brl = -saldo_ibs_cbs_regular_brl
    else:
        imposto_liquido_a_recolher_regular_brl = ZERO
        credito_acumulado_regular_brl = ZERO

    # Comparativo econômico líquido: regime regular vs. não contribuinte
    # (+ créditos de insumos recuperados - crédito presumido B2B cedido - imposto não creditável
    #  em vendas a consumidor final - custo adicional de conformidade).
    impacto_liquido_opcao_brl = (
        credito_insumos_estimado_brl
        - credito_presumido_b2b_anual_brl
        - debito_saida_consumidor_final_brl
        - custo_conformidade_brl
    )

    if not elegivel_nao_contribuinte:
        recomendacao_regime: RecomendacaoRegime = "obrigatorio_regime_regular"
    elif impacto_liquido_opcao_brl > ZERO:
        recomendacao_regime = "avaliar_opcao_voluntaria"
    elif impacto_liquido_opcao_brl < ZERO:
        recomendacao_regime = "manter_nao_contribuinte"
    else:
        recomendacao_regime = "neutro"

    alertas: list[str] = []
    inicio_str = rp.inicio_cobranca_efetiva.strftime("%d/%m/%Y")
    dispensa_str = rp.dispensa_cnpj_ate.strftime("%d/%m/%Y")
    limite_str = format_brl(limite)

    if rp.provisional:
        alertas.append(
            f"PROVISÓRIO (acordo STF de 21/12/2026, pendente de referendo no plenário): "
            f"início efetivo da CBS ({_fmt_pct_br(rp.cbs_efetiva_pct)}%), do IBS teste "
            f"({_fmt_pct_br(rp.ibs_teste_pct)}%) e do CNPJ técnico proposto para {inicio_str}."
        )
    elif resolved_params.meta.effective_from.year < 2027:
        alertas.append(
            f"Base normativa '{resolved_params.meta.version}' (pré-acordo STF de 21/12/2026): "
            f"início efetivo previsto em {inicio_str} com CBS "
            f"({_fmt_pct_br(rp.cbs_efetiva_pct)}%) e IBS teste "
            f"({_fmt_pct_br(rp.ibs_teste_pct)}%). Para projetar o adiamento STF para 01/03/2027, "
            "utilize a versão '2027-01'."
        )
    else:
        alertas.append(
            f"Regime confirmado (versão '{resolved_params.meta.version}'): início efetivo da "
            f"CBS ({_fmt_pct_br(rp.cbs_efetiva_pct)}%) e do IBS teste "
            f"({_fmt_pct_br(rp.ibs_teste_pct)}%) em {inicio_str}."
        )

    if receita_total == limite and not payload.produtor_integrado:
        alertas.append(
            f"A receita bruta informada é exatamente igual ao limite de {limite_str}. "
            "Como o art. 164 da LC nº 214/2025 exige receita estritamente inferior ao corte, "
            "o enquadramento resulta em contribuinte obrigatório."
        )
    elif (
        abaixo_limite
        and not payload.produtor_integrado
        and (receita_total * CEM) >= (limite * _PCT_PROXIMIDADE_LIMITE)
    ):
        alertas.append(
            f"Atenção: receita bruta já atingiu "
            f"{_fmt_pct_br(percentual_limite_utilizado_pct)}% do limite anual de {limite_str} "
            f"(margem restante de {format_brl(margem_ate_limite_brl)})."
        )

    if payload.produtor_integrado:
        alertas.append(
            "A condição de produtor rural integrado (art. 164, II, LC nº 214/2025; "
            "Lei nº 13.288/2016) afasta a obrigatoriedade apenas nas operações do contrato de "
            "integração; receitas fora da integração seguem computadas no limite anual."
        )

    if dispensa_cnpj_aplicavel:
        alertas.append(
            f"Produtor rural PF não contribuinte fora do regime regular permanece dispensado "
            f"de inscrição no CNPJ técnico até {dispensa_str}."
        )
    elif not is_pf and enquadramento == "nao_contribuinte":
        alertas.append(
            f"PJ rural com receita inferior a {limite_str} pode enquadrar-se como não "
            "contribuinte (art. 164, LC nº 214/2025), mas a dispensa de CNPJ técnico até "
            f"{dispensa_str} destina-se apenas à pessoa física, pois a PJ já possui CNPJ."
        )

    if enquadramento == "contribuinte_optante_voluntario":
        alertas.append(
            "ATENÇÃO sobre a opção voluntária: ao ingressar no regime regular, o produtor "
            "assume obrigatoriedade de apuração mensal de IBS/CBS, emissão de NF-e/NFA-e com "
            "destaque tributário, escrituração fiscal e (se PF) inscrição no CNPJ técnico. "
            "Confirme o prazo de permanência e a estratégia com contador rural."
        )

    if credito_presumido_c_provisorio:
        c_default_str = f"{_fmt_pct_br(rp.credito_presumido_c_default_pct)}%"
        if rp.credito_presumido_grupos:
            alertas.append(
                f"Percentual C de crédito presumido do comprador PJ (art. 168) mantido no "
                f"padrão {c_default_str} até escolha do grupo oficial da Portaria Conjunta "
                "MF/CGIBS nº 17/2026 (de 1,595% integrado até 4,400% Grupo 3; 2,615% soja, "
                "4,118% milho e 3,149% geral). Informe credito_presumido_c_pct para simular "
                "com a alíquota do seu produto."
            )
        else:
            alertas.append(
                f"Percentual C de crédito presumido do comprador PJ (art. 168) mantido no "
                f"padrão {c_default_str} até a publicação do ato anual conjunto MF/CGIBS. "
                "Informe credito_presumido_c_pct para simular cenários hipotéticos."
            )

    if payload.aliquota_media_insumos_pct is None and insumos_brl > ZERO:
        fator_remanescente = (CEM - rp.redutor_agro_alimentos_pct) / CEM
        aliq_redutor_agro = aliquota_padrao_exact * fator_remanescente
        fator_nota = (
            f" em até {_fmt_pct_br(quantize_pct(CEM / (CEM - rp.redutor_agro_alimentos_pct), 1))}x"
            if fator_remanescente > ZERO
            else ""
        )
        alertas.append(
            "Premissa de insumos: aliquota_media_insumos_pct não foi informada e adotou a "
            f"alíquota padrão cheia ({_fmt_pct_br(aliquota_padrao_exact)}%). Muitos insumos "
            "agropecuários (sementes, fertilizantes, defensivos, rações e calcário - Anexo IX) "
            f"contam com redutor de {_fmt_pct_br(rp.redutor_agro_alimentos_pct)}% "
            f"({_fmt_pct_br(quantize_pct(aliq_redutor_agro, places=2))}% efetivos); manter a "
            f"alíquota cheia pode superestimar os créditos de insumos{fator_nota}."
        )

    alertas.append(
        "Premissa econômica do comparativo (impacto_liquido_opcao_brl): mede a variação de "
        "competitividade/cunha tributária líquida na cadeia assumindo repasse integral por fora "
        "do IBS/CBS ao comprador B2B (que aproveita crédito cheio) e receita_bruta_anual_brl "
        "líquida de IBS/CBS. Caso o preço bruto esteja travado em contrato, o fluxo de caixa "
        "direto do produtor pode ficar negativo."
    )

    if credito_acumulado_regular_brl > ZERO:
        alertas.append(
            f"No regime regular, os créditos de insumos superam os débitos de saída em "
            f"{format_brl(credito_acumulado_regular_brl)}/ano (saldo credor sujeito a pedido "
            "de ressarcimento ou compensação, conforme rito da LC nº 214/2025)."
        )

    return ReformaRuralResult(
        versao_parametros=resolved_params.meta.version,
        provisional=rp.provisional,
        tipo_pessoa=payload.tipo_pessoa,
        enquadramento=enquadramento,
        elegivel_nao_contribuinte=elegivel_nao_contribuinte,
        limite_nao_contribuinte_brl=limite,
        receita_bruta_anual_brl=receita_total,
        margem_ate_limite_brl=margem_ate_limite_brl,
        excedente_limite_brl=excedente_limite_brl,
        percentual_limite_utilizado_pct=percentual_limite_utilizado_pct,
        dispensa_cnpj_aplicavel=dispensa_cnpj_aplicavel,
        dispensa_cnpj_ate=dispensa_cnpj_ate,
        exige_cnpj_tecnico=exige_cnpj_tecnico,
        inicio_cobranca_efetiva=rp.inicio_cobranca_efetiva,
        cbs_referencia_pct=rp.cbs_referencia_pct,
        cbs_efetiva_pct=rp.cbs_efetiva_pct,
        ibs_teste_pct=rp.ibs_teste_pct,
        aliquota_combinada_padrao_pct=aliquota_padrao_exact,
        regime_produto=payload.regime_produto,
        redutor_aplicado_pct=redutor_aplicado_pct,
        aliquota_efetiva_saida_pct=aliquota_saida_exact,
        aliquota_media_insumos_pct=aliquota_insumos_exact,
        receita_b2b_coop_brl=receita_b2b_coop_brl,
        receita_consumidor_final_brl=receita_consumidor_final_brl,
        credito_presumido_c_pct=c_pct_exact,
        credito_presumido_c_provisorio=credito_presumido_c_provisorio,
        fator_credito_presumido_efetivo_pct=fator_credito_presumido_efetivo_pct,
        valor_operacao_credito_presumido_brl=valor_operacao_ref,
        credito_presumido_operacao_brl=credito_presumido_operacao_brl,
        credito_presumido_b2b_anual_brl=credito_presumido_b2b_anual_brl,
        debito_saida_b2b_brl=debito_saida_b2b_brl,
        debito_saida_consumidor_final_brl=debito_saida_consumidor_final_brl,
        debito_saida_total_brl=debito_saida_total_brl,
        credito_insumos_estimado_brl=credito_insumos_estimado_brl,
        custo_conformidade_anual_brl=custo_conformidade_brl,
        saldo_ibs_cbs_regular_brl=saldo_ibs_cbs_regular_brl,
        imposto_liquido_a_recolher_regular_brl=imposto_liquido_a_recolher_regular_brl,
        credito_acumulado_regular_brl=credito_acumulado_regular_brl,
        impacto_liquido_opcao_brl=impacto_liquido_opcao_brl,
        recomendacao_regime=recomendacao_regime,
        nota_transicao=rp.nota_transicao,
        prazos=_build_deadlines(dispensa_cnpj_aplicavel, rp),
        checklist_mensal=_build_checklist(payload, enquadramento, dispensa_cnpj_aplicavel, rp),
        alertas=alertas,
        citacoes=_build_citations(payload, rp),
        aviso_legal=AVISO_LEGAL_CAMPO,
    )


__all__ = ["calcular_reforma_rural"]
