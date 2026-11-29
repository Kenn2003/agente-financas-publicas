"""Execução agregada das auditorias determinísticas do projeto."""

from datetime import date, datetime

import dash
from dash import Input, Output, State, callback, dcc, html

from dash_app.components.base import cabecalho, estado, kpi, nota, painel, rodape


dash.register_page(__name__, path="/auditoria", name="Auditoria do Agente", order=8)

ANOS = list(range(2022, 2027))
DOMINIOS = {
    "despesas": "Despesas",
    "receitas": "Receitas",
    "contratos": "Contratos",
    "licitacoes": "Licitações",
    "divida_ativa": "Dívida ativa",
}
ROTINAS = {
    "despesas_atuais": "Despesas atuais",
    "despesas_historicas": "Despesas históricas",
    "receitas": "Receitas",
    "contratos": "Contratos",
    "licitacoes": "Licitações",
    "divida_ativa": "Dívida ativa",
}
STATUS = {
    "ok": "Concluída",
    "parcial": "Parcial",
    "sem_dados": "Sem dados no recorte",
    "erro_execucao": "Não concluída",
}
LIMITE_OCORRENCIAS = 100
PORTAL_CONTRATOS = "https://acessoainformacao.palmas.to.gov.br/cidadao/informacao/sgcontratos"
REGRAS_CONTRATOS = {
    "CTR-C01": {
        "titulo": "Identificador repetido na base",
        "como_conferir": "Pesquise o ID da fonte e verifique se o mesmo identificador aparece em mais de um registro.",
        "evidencias": (),
    },
    "CTR-C02": {
        "titulo": "Evento sem contrato original localizado",
        "como_conferir": "Pesquise a chave do contrato no cadastro de contratos originais e confirme o vínculo do aditivo ou distrato.",
        "evidencias": (),
    },
    "CTR-C03": {
        "titulo": "Chave repetida em contratos originais",
        "como_conferir": "Pesquise a chave e compare os registros classificados como contrato original.",
        "evidencias": (),
    },
    "CTR-C04": {
        "titulo": "Identificador obrigatório ausente",
        "como_conferir": "Confira no cadastro oficial os campos ID, chave do contrato e órgão.",
        "evidencias": (),
    },
    "CTR-C05": {
        "titulo": "Tipo de instrumento não reconhecido",
        "como_conferir": "Confira a classificação do instrumento no registro oficial.",
        "evidencias": (),
    },
    "CTR-T01": {
        "titulo": "Fim da vigência anterior ao início",
        "como_conferir": "Compare as duas datas no registro e confira se houve retificação ou aditivo posterior.",
        "evidencias": (
            ("Início da vigência", "inicio_vigencia"),
            ("Fim da vigência", "fim_vigencia"),
        ),
    },
    "CTR-T02": {
        "titulo": "Data ausente, inválida ou atípica",
        "como_conferir": "Confira as datas do instrumento na publicação oficial. Uma data ausente na base não prova ausência documental.",
        "evidencias": (
            ("Assinatura", "data_firmatura"),
            ("Início da vigência", "inicio_vigencia"),
            ("Fim da vigência", "fim_vigencia"),
            ("Publicação", "data_publicacao"),
        ),
    },
    "CTR-T03": {
        "titulo": "Evento assinado antes do contrato original",
        "como_conferir": "Localize o aditivo ou distrato e compare sua assinatura com a assinatura do contrato original vinculado pela chave.",
        "evidencias": (
            ("Assinatura do evento", "data_firmatura"),
            ("Assinatura do contrato original", "assinatura_original"),
        ),
    },
    "CTR-T04": {
        "titulo": "Publicação anterior à assinatura",
        "como_conferir": "Compare a data de publicação do registro com a data de assinatura do instrumento.",
        "evidencias": (
            ("Publicação", "data_publicacao"),
            ("Assinatura", "data_firmatura"),
        ),
    },
    "CTR-F01": {
        "titulo": "Contrato sem valor válido informado",
        "como_conferir": "Confira o campo de valor no registro oficial e na documentação do contrato.",
        "evidencias": (),
    },
    "CTR-F02": {
        "titulo": "Valor negativo exige conferência",
        "como_conferir": "Confira a natureza do lançamento e o valor diretamente na fonte oficial; a interface não exibe valores financeiros individuais.",
        "evidencias": (),
    },
}
REFERENCIAS_CONTRATO = (
    ("ID na fonte", "id"),
    ("Chave do contrato", "chave_contrato"),
    ("Órgão (ID)", "orgao_id"),
    ("Tipo de instrumento", "tipo"),
    ("Exercício", "ano"),
)


def layout():
    return html.Div([
        cabecalho(
            "Auditoria do Agente",
            "Execute verificações determinísticas e siga a trilha de conferência dos alertas por domínio.",
        ),
        html.Div([
            html.Span("TRIAGEM PRELIMINAR", className="exec-badge"),
            html.Span(
                "Alertas são sinais para revisão documental; não comprovam fraude, sobrepreço ou irregularidade."
            ),
        ], className="exec-status exec-status-warning"),
        painel(
            "Configurar execução",
            "Escolha o exercício e os domínios. A auditoria roda somente quando você clicar no botão.",
            html.Div([
                html.Div([
                    html.Div([
                        html.Label("Exercício", htmlFor="aud-ano"),
                        dcc.Dropdown(
                            id="aud-ano",
                            options=[{"label": str(ano), "value": ano} for ano in ANOS],
                            value=ANOS[-1],
                            clearable=False,
                        ),
                    ], className="exec-filter"),
                    html.Div([
                        html.Label("Domínios", htmlFor="aud-dominios"),
                        dcc.Checklist(
                            id="aud-dominios",
                            options=[
                                {"label": nome, "value": chave}
                                for chave, nome in DOMINIOS.items()
                            ],
                            value=list(DOMINIOS),
                            inline=True,
                            inputStyle={"marginRight": "6px", "marginLeft": "12px"},
                            labelStyle={"display": "inline-block", "marginBottom": "8px"},
                        ),
                    ], className="exec-filter exec-filter-wide"),
                ], className="exec-filters"),
                html.Button(
                    "Executar auditoria",
                    id="aud-executar",
                    n_clicks=0,
                    type="button",
                    className="page-button",
                ),
                dcc.Loading(
                    html.Div(
                        estado(
                            "Auditoria pronta",
                            "Selecione os domínios e clique em “Executar auditoria” para consultar as fontes.",
                        ),
                        id="aud-resultados",
                        className="page-audit-grid",
                    ),
                    type="circle",
                ),
            ]),
        ),
        painel(
            "Escopo e interpretação",
            "As rotinas verificam consistência e qualidade nas bases disponíveis.",
            html.Div([
                html.Div([
                    html.Strong("Despesas"),
                    html.P("Compara registros de empenho, liquidação e pagamento nas bases atuais e históricas."),
                ], className="page-explainer"),
                html.Div([
                    html.Strong("Receitas"),
                    html.P("Verifica agregações e consistência entre níveis e períodos da série disponível."),
                ], className="page-explainer"),
                html.Div([
                    html.Strong("Contratos e licitações"),
                    html.P("Aponta inconsistências cadastrais, temporais e de valores que precisam de confirmação documental."),
                ], className="page-explainer"),
                html.Div([
                    html.Strong("Dívida ativa"),
                    html.P("Apresenta somente contagens agregadas de qualidade; não expõe registros individuais nesta página."),
                ], className="page-explainer"),
            ], className="page-explainer-grid"),
        ),
        nota(
            "A auditoria integrada não usa modelo de linguagem para calcular os indicadores. A ausência de dados no exercício não significa ausência de alertas na base completa. Os resultados exigem validação contábil e documental por uma pessoa responsável."
        ),
        rodape(
            "A auditoria de contratos pode exibir ID, chave, órgão, tipo e datas da ocorrência para localização na fonte. Não mostra nomes, fiscais, descrições nem valores financeiros individuais; os demais domínios permanecem agregados. Os alertas não autorizam cobrança ou medida administrativa."
        ),
    ], className="exec-dashboard page-dashboard")


def _numero(valor):
    return f"{int(valor or 0):,}".replace(",", ".")


def _nome_rotina(rotina):
    return ROTINAS.get(rotina, rotina.replace("_", " ").capitalize())


def _texto_referencia(valor):
    if valor is None or valor == "":
        return "Não informado na base"
    return str(valor)


def _data_br(valor):
    if valor is None or valor == "":
        return "Não informada na base"
    if isinstance(valor, (date, datetime)):
        return valor.strftime("%d/%m/%Y")
    texto = str(valor)
    try:
        return date.fromisoformat(texto[:10]).strftime("%d/%m/%Y")
    except ValueError:
        return texto


def _campo_referencia(rotulo, valor, data=False):
    valor_formatado = _data_br(valor) if data else _texto_referencia(valor)
    return html.Div([
        html.Dt(rotulo),
        html.Dd(valor_formatado),
    ], className="audit-reference-field")


def _renderizar_alerta_contrato(alerta, numero, regra):
    chave = alerta.get("chave") or {}
    evidencia = alerta.get("evidencia") or {}
    metadados = [
        _campo_referencia(rotulo, chave.get(campo))
        for rotulo, campo in REFERENCIAS_CONTRATO
    ]
    metadados.extend(
        _campo_referencia(rotulo, evidencia.get(campo), data=True)
        for rotulo, campo in regra.get("evidencias", ())
    )

    return html.Section([
        html.H4(f"Referência {numero}", className="audit-reference-title"),
        html.Dl(metadados, className="audit-reference-list"),
    ], className="audit-reference-card")


def _renderizar_regras_contratos(regras, ocorrencias, truncado):
    grupos = []
    alertas = [
        item for item in ocorrencias
        if item.get("dominio") == "contratos"
    ]

    for chave, quantidade in sorted(regras.items()):
        rotina, separador, codigo = chave.partition(":")
        if not separador or rotina != "contratos":
            continue

        regra = REGRAS_CONTRATOS.get(codigo, {
            "titulo": "Alerta contratual para conferência",
            "como_conferir": "Pesquise a referência na fonte oficial e confira a regra indicada.",
            "evidencias": (),
        })
        ocorrencias_regra = [
            item for item in alertas
            if item.get("regra") == codigo
        ]
        corpo = [
            html.P(regra["como_conferir"], className="audit-rule-guidance"),
            html.P([
                html.Strong("Fonte local: "),
                html.Code("data/raw/csv/atual_contratos.csv"),
                html.Span(" · consulta oficial: "),
                html.A(
                    "Portal de Contratos de Palmas",
                    href=PORTAL_CONTRATOS,
                    target="_blank",
                    rel="noopener noreferrer",
                ),
                html.Span(". Pesquise pelo ID ou pela chave do contrato."),
            ], className="audit-source-note"),
            html.Div([
                _renderizar_alerta_contrato(item, indice, regra)
                for indice, item in enumerate(ocorrencias_regra, start=1)
            ], className="audit-reference-stack"),
        ]

        if not ocorrencias_regra:
            corpo.append(estado(
                "Referências não disponíveis nesta resposta",
                "O total da regra está preservado. Consulte a fonte local para localizar os registros.",
                "warning",
            ))

        grupos.append(html.Details([
            html.Summary([
                html.Span(codigo, className="audit-rule-code"),
                html.Span(regra["titulo"], className="audit-rule-name"),
                html.Span(
                    f"{_numero(quantidade)} alerta(s) · "
                    f"{_numero(len(ocorrencias_regra))} referência(s)",
                    className="audit-rule-count",
                ),
            ], className="audit-rule-summary"),
            html.Div(corpo, className="audit-rule-body"),
        ], className="audit-rule-disclosure"))

    if truncado:
        grupos.append(estado(
            "Lista de referências limitada",
            f"A resposta traz até {LIMITE_OCORRENCIAS} referências. Os totais de alertas continuam completos.",
            "warning",
        ))

    return html.Div(grupos, className="audit-rule-list")


def _renderizar_resultado(resultado):
    status = resultado.get("status", "erro_execucao")
    resumo = resultado.get("resumo_dominios") or {}
    regras = resultado.get("alertas_por_regra") or {}
    resultados = resultado.get("resultados") or {}
    falhas = resultado.get("falhas") or {}
    ocorrencias = resultado.get("ocorrencias") or []

    blocos = [
        html.Div([
            html.Span(STATUS.get(status, "Status desconhecido"), className="exec-badge"),
            html.Span(
                f"Exercício {resultado.get('ano', '—')} · "
                f"{resultado.get('tempo_execucao_s', 0):.1f} s · "
                "cálculo sem dependência de LLM"
            ),
        ], className="exec-status exec-status-warning"),
        html.Div([
            kpi("Alertas encontrados", _numero(resultado.get("total_alertas"))),
            kpi("Rotinas concluídas", _numero(resultado.get("rotinas_executadas"))),
            kpi("Rotinas com falha", _numero(resultado.get("rotinas_com_falha"))),
        ], className="exec-kpi-grid exec-kpi-grid-3"),
    ]

    for dominio, nome in DOMINIOS.items():
        if dominio not in resumo:
            continue

        item = resumo[dominio]
        ids_rotinas = item.get("rotinas_executadas", [])
        falhas_rotinas = item.get("rotinas_com_falha", [])
        linhas_regras = []
        regras_dominio = {}

        for chave, quantidade in sorted(regras.items()):
            rotina, separador, regra = chave.partition(":")
            info_rotina = resultados.get(rotina, {})
            if separador and info_rotina.get("dominio") == dominio:
                regras_dominio[chave] = quantidade
                if dominio != "contratos":
                    linhas_regras.append(html.Tr([
                        html.Th(_nome_rotina(rotina), scope="row"),
                        html.Td(html.Code(regra)),
                        html.Td(_numero(quantidade)),
                    ]))

        conteudo = [
            html.Div([
                kpi("Alertas", _numero(item.get("total_alertas"))),
                kpi("Estado", STATUS.get(item.get("status"), "Não concluída")),
                kpi("Rotinas", _numero(len(ids_rotinas) + len(falhas_rotinas))),
            ], className="exec-kpi-grid exec-kpi-grid-3"),
        ]

        if ids_rotinas:
            conteudo.append(html.P(
                "Rotinas executadas: " + ", ".join(_nome_rotina(rotina) for rotina in ids_rotinas),
                className="exec-method-note",
            ))
        if falhas_rotinas:
            conteudo.append(estado(
                "Parte da auditoria não foi concluída",
                "Falha em: " + ", ".join(_nome_rotina(rotina) for rotina in falhas_rotinas)
                + ". Consulte os registros técnicos para identificar a causa.",
                "warning",
            ))
        if dominio == "contratos" and regras_dominio:
            resultado_contratos = (
                (resultados.get("contratos") or {}).get("resultado") or {}
            )
            conteudo.append(_renderizar_regras_contratos(
                regras_dominio,
                resultado_contratos.get("ocorrencias") or ocorrencias,
                bool(resultado_contratos.get("resultados_limitados")),
            ))
        elif linhas_regras:
            conteudo.append(html.Div([
                html.Table([
                    html.Thead(html.Tr([
                        html.Th("Rotina", scope="col"),
                        html.Th("Critério", scope="col"),
                        html.Th("Alertas", scope="col"),
                    ])),
                    html.Tbody(linhas_regras),
                ], className="page-source-table"),
            ], className="page-table-wrap"))
        elif item.get("status") == "sem_dados":
            conteudo.append(estado(
                "Sem dados para este exercício",
                "Isso não significa que a base completa não tenha alertas.",
            ))
        elif item.get("status") == "ok":
            conteudo.append(estado(
                "Nenhum alerta encontrado neste recorte",
                "A rotina foi executada, mas não identificou alertas para as regras disponíveis.",
            ))

        blocos.append(painel(
            nome,
            (
                "Resumo agregado, com referências públicas para localizar alertas contratuais."
                if dominio == "contratos"
                else "Resumo agregado; referências individuais não são exibidas neste domínio."
            ),
            html.Div(conteudo, className="page-audit-grid"),
        ))

    if falhas and not resumo:
        blocos.append(estado(
            "Não foi possível concluir a auditoria",
            "As fontes podem estar indisponíveis ou os dados podem não corresponder ao esquema esperado. Consulte os registros técnicos.",
            "warning",
        ))

    blocos.append(html.P(resultado.get("observacao", ""), className="exec-method-note"))
    return html.Div(blocos, className="page-audit-grid")


@callback(
    Output("aud-resultados", "children"),
    Input("aud-executar", "n_clicks"),
    State("aud-ano", "value"),
    State("aud-dominios", "value"),
    prevent_initial_call=True,
)
def executar_auditoria(n_clicks, ano, dominios):
    if not n_clicks:
        return estado("Auditoria pronta", "Selecione os domínios e execute a auditoria.")
    if not dominios:
        return estado(
            "Selecione ao menos um domínio",
            "Marque uma ou mais áreas antes de executar.",
            "warning",
        )

    try:
        from src.agents.auditoria_geral import executar_auditoria_geral

        resultado = executar_auditoria_geral(
            ano=int(ano),
            dominios=list(dominios),
            limite=LIMITE_OCORRENCIAS,
        )
        return _renderizar_resultado(resultado)
    except Exception:
        return estado(
            "Não foi possível executar a auditoria",
            "Confira a disponibilidade das fontes e os registros técnicos do servidor.",
            "warning",
        )
