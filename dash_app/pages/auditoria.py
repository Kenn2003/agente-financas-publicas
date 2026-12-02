"""Execução agregada das auditorias determinísticas do projeto."""

import csv
import io
import logging
from datetime import date, datetime
from functools import lru_cache

import dash
from dash import Input, Output, State, callback, dcc, html, no_update

from dash_app.components.base import cabecalho, estado, kpi, nota, painel, rodape


dash.register_page(__name__, path="/auditoria", name="Auditoria do Agente", order=8)
logger = logging.getLogger(__name__)

ANO_PADRAO = 2024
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


@lru_cache(maxsize=1)
def _disponibilidade_anos():
    """Lê metadados das bases uma vez por processo, sem carregar despesas atuais."""
    anos = {dominio: set() for dominio in DOMINIOS}
    suportados = {dominio: set() for dominio in DOMINIOS}
    fontes = {}
    carregadores = {
        "receitas": ("src.agents.receitas.tools", "carregar_receitas", "ano"),
        "contratos": ("src.agents.contratos.loader", "carregar_contratos", "ano"),
        "licitacoes": ("src.agents.licitacoes.loader", "carregar_licitacoes", "ano"),
        "divida_ativa": ("src.agents.divida_ativa.loader", "carregar_divida_ativa", "ano"),
    }
    for dominio, (modulo_nome, funcao_nome, coluna) in carregadores.items():
        try:
            import importlib

            carregador = getattr(importlib.import_module(modulo_nome), funcao_nome)
            valores = carregador()[coluna].dropna().tolist()
            anos[dominio] = {int(valor) for valor in valores if str(valor).strip()}
            fontes[dominio] = "disponível" if anos[dominio] else "sem exercícios identificados"
        except Exception as erro:
            fontes[dominio] = f"indisponível ({type(erro).__name__})"

    try:
        from src.agents.despesas.tools import carregar_despesas

        historicas = carregar_despesas()
        anos["despesas"].update(
            int(valor) for valor in historicas["ano_referencia"].dropna().unique()
        )
        fontes["despesas"] = "disponível"
    except Exception as erro:
        fontes["despesas"] = f"histórico indisponível ({type(erro).__name__})"

    # A auditoria de despesas atuais aceita 2022–2026. Evita ler aqui o CSV de 237 MB.
    from src.agents.despesas.loader_atual import ARQUIVO as ARQUIVO_DESPESAS_ATUAIS

    if ARQUIVO_DESPESAS_ATUAIS.is_file():
        suportados["despesas"].update(range(2022, 2027))
        fontes["despesas"] = "bases histórica e atual disponíveis"

    return {
        "anos": {dominio: tuple(sorted(valores)) for dominio, valores in anos.items()},
        "suportados": {dominio: tuple(sorted(valores)) for dominio, valores in suportados.items()},
        "fontes": fontes,
    }


def _anos_para_dominios(dominios):
    disponibilidade = _disponibilidade_anos()
    selecionados = list(dominios or DOMINIOS)
    valores = set()
    for dominio in selecionados:
        valores.update(disponibilidade["anos"].get(dominio, ()))
        valores.update(disponibilidade["suportados"].get(dominio, ()))
    return sorted(valores), disponibilidade


def _resumo_cobertura(ano, dominios):
    if not dominios:
        return html.P("Marque ao menos um domínio para ver a cobertura de exercícios.", className="audit-coverage-note")
    explicacoes = {
        "despesas": "As bases histórica e atual são conferidas separadamente durante a execução.",
        "receitas": "A série usa registros disponíveis; meses ausentes não são considerados valor zero.",
        "contratos": "Contratos originais são analisados separadamente de aditivos e distratos.",
        "licitacoes": "Modalidades e valores são conferidos; diferenças pedem revisão documental.",
        "divida_ativa": "A base individual não é carregada; somente agregados autorizados podem ser divulgados.",
    }
    linhas = []
    for dominio in dominios:
        linhas.append(html.Div([
            html.Strong(DOMINIOS[dominio]), html.Span(explicacoes.get(dominio, "O recorte é validado somente quando a auditoria é executada.")),
        ], className="audit-coverage-item"))
    return html.Div([
        html.Span("Como os dados são conferidos", className="audit-coverage-title"),
        html.Div(linhas, className="audit-coverage-list"),
    ], className="audit-coverage")


def layout():
    anos, disponibilidade = _anos_para_dominios(list(DOMINIOS))
    if not anos:
        anos = list(range(2022, 2027))
    ano_inicial = ANO_PADRAO if ANO_PADRAO in anos else anos[-1]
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
                            options=[{"label": str(ano), "value": ano} for ano in anos],
                            value=ano_inicial,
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
                            className="audit-domain-checklist",
                            inputStyle={"margin": 0},
                            labelStyle={"display": "flex", "alignItems": "center", "gap": "7px", "margin": 0},
                        ),
                    ], className="exec-filter exec-filter-wide"),
                ], className="exec-filters audit-execution-filters"),
                html.Div(_resumo_cobertura(ano_inicial, list(DOMINIOS)), id="aud-cobertura"),
                html.Div([
                    html.Button(
                        "Executar auditoria",
                        id="aud-executar",
                        n_clicks=0,
                        type="button",
                        className="page-button",
                    ),
                    dcc.Loading(
                        html.Div(
                            id="aud-execution-state",
                            className="audit-execution-state",
                            role="status",
                            **{"aria-live": "polite"},
                        ),
                        type="dot",
                        color="#B8E90B",
                        parent_className="audit-execution-loading",
                    ),
                ], className="audit-run-controls"),
                html.P(
                    "A execução pode levar alguns segundos; o resultado aparece nesta página.",
                    className="audit-execution-hint",
                ),
                dcc.Store(id="aud-result-store", data=None),
                dcc.Store(id="aud-run-history", storage_type="session", data=[]),
                dcc.Download(id="aud-download"),
                html.Div([
                    html.Div([
                        html.Label("Regra", htmlFor="aud-filtro-regra"),
                        dcc.Dropdown(
                            id="aud-filtro-regra",
                            options=[{"label": "Todas as regras", "value": "todas"}],
                            value="todas",
                            clearable=False,
                        ),
                    ], className="exec-filter"),
                    html.Div([
                        html.Label("Buscar código ou rotina", htmlFor="aud-busca-regra"),
                        dcc.Input(
                            id="aud-busca-regra",
                            type="search",
                            placeholder="Ex.: CTR-T04 ou despesas atuais",
                            debounce=0.4,
                            className="audit-search-input",
                        ),
                    ], className="exec-filter"),
                    html.Div([
                        html.Label("Prioridade das referências contratuais", htmlFor="aud-filtro-prioridade"),
                        dcc.Dropdown(
                            id="aud-filtro-prioridade",
                            options=[
                                {"label": "Todas as prioridades", "value": "todas"},
                                {"label": "Alta", "value": "alta"},
                                {"label": "Média", "value": "media"},
                                {"label": "Baixa", "value": "baixa"},
                            ],
                            value="todas",
                            clearable=False,
                        ),
                    ], className="exec-filter"),
                    html.Button(
                        "Baixar resumo CSV",
                        id="aud-baixar",
                        n_clicks=0,
                        type="button",
                        className="page-button page-button-secondary",
                    ),
                ], className="audit-result-tools"),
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
                html.Details([
                    html.Summary("Execuções recentes nesta sessão"),
                    html.Div(id="aud-run-history-list", children=html.P(
                        "O histórico desta sessão fica neste navegador e guarda apenas exercício, estado, totais e duração; não salva as ocorrências.",
                        className="audit-history-note",
                    )),
                ], className="audit-run-history"),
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


def _orientacao_falha(tipo):
    orientacoes = {
        "FileNotFoundError": "Arquivo de dados esperado não encontrado nesta cópia local.",
        "ValueError": "A rotina encontrou uma estrutura incompatível ou validação inconsistente; confira o esquema da base atual.",
        "KeyError": "Uma coluna necessária não está disponível na base carregada.",
        "PermissionError": "O processo não conseguiu ler um arquivo local necessário.",
    }
    return orientacoes.get(tipo, "Consulte os registros técnicos para identificar a causa e preservar os dados da fonte.")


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


def _datahora_br(valor):
    if not valor:
        return "Data não registrada"
    try:
        instante = datetime.fromisoformat(str(valor).replace("Z", "+00:00"))
        return instante.astimezone().strftime("%d/%m/%Y %H:%M:%S %Z")
    except ValueError:
        return str(valor)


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


def _renderizar_regras_contratos(
    regras, ocorrencias, truncado, filtro_regra="todas", busca="", filtro_prioridade="todas"
):
    grupos = []
    termo = (busca or "").strip().casefold()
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
        if filtro_regra not in (None, "todas", chave):
            continue
        if termo and termo not in f"{rotina} {codigo} {regra['titulo']}".casefold():
            continue
        ocorrencias_regra = [
            item for item in alertas
            if item.get("regra") == codigo
            and filtro_prioridade in (None, "todas", str(item.get("prioridade", "media")).casefold())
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
                "Nenhuma referência corresponde à prioridade selecionada"
                if filtro_prioridade not in (None, "todas")
                else "Referências não disponíveis nesta resposta",
                "O total da regra está preservado; esta lista contém apenas referências contratuais da prioridade selecionada."
                if filtro_prioridade not in (None, "todas")
                else "O total da regra está preservado. Consulte a fonte local para localizar os registros.",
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


def _renderizar_resultado(resultado, filtro_regra="todas", busca="", filtro_prioridade="todas"):
    status = resultado.get("status", "erro_execucao")
    resumo = resultado.get("resumo_dominios") or {}
    regras = resultado.get("alertas_por_regra") or {}
    resultados = resultado.get("resultados") or {}
    falhas = resultado.get("falhas") or {}
    ocorrencias = resultado.get("ocorrencias") or []
    termo = (busca or "").strip().casefold()
    regras_visiveis = {
        chave: quantidade
        for chave, quantidade in regras.items()
        if (filtro_regra in (None, "todas", chave))
        and (not termo or termo in f"{chave} {_nome_rotina(chave.partition(':')[0])}".casefold())
    }

    blocos = [
        html.Div([
            html.Span(STATUS.get(status, "Status desconhecido"), className="exec-badge"),
            html.Span(
                f"Exercício {resultado.get('ano', '—')} · "
                f"{resultado.get('tempo_execucao_s', 0):.1f} s · "
                f"{_datahora_br(resultado.get('data_execucao'))} · "
                f"auditoria {resultado.get('versao', 'versão não informada')} · sem dependência de LLM"
            ),
        ], className=f"exec-status audit-status-{status}"),
        html.Div([
            kpi("Alertas encontrados", _numero(resultado.get("total_alertas"))),
            kpi("Rotinas concluídas", _numero(resultado.get("rotinas_executadas"))),
            kpi("Rotinas com falha", _numero(resultado.get("rotinas_com_falha"))),
        ], className="exec-kpi-grid exec-kpi-grid-3"),
    ]
    if filtro_regra != "todas" or termo or filtro_prioridade not in (None, "todas"):
        blocos.append(html.P(
            "Regra e busca filtram as regras exibidas. A prioridade filtra apenas referências contratuais; os totais continuam considerando todas as ocorrências.",
            className="audit-filter-note",
        ))

    for dominio, nome in DOMINIOS.items():
        if dominio not in resumo:
            continue

        item = resumo[dominio]
        ids_rotinas = item.get("rotinas_executadas", [])
        falhas_rotinas = item.get("rotinas_com_falha", [])
        linhas_regras = []
        regras_dominio = {}

        for chave, quantidade in sorted(regras_visiveis.items()):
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
            detalhe_falha = []
            for rotina in falhas_rotinas:
                tipo = (falhas.get(rotina) or {}).get("tipo_erro")
                detalhe_falha.append(
                    _nome_rotina(rotina)
                    + (f" ({tipo})" if tipo else "")
                    + (f" — {_orientacao_falha(tipo).rstrip('.')}" if tipo else "")
                )
            conteudo.append(estado(
                "Parte da auditoria não foi concluída",
                "Falha em: " + ", ".join(detalhe_falha)
                + ". Os outros resultados permanecem disponíveis; consulte o registro técnico para a mensagem completa.",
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
                filtro_regra,
                busca,
                filtro_prioridade,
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
        elif filtro_regra != "todas" or termo:
            conteudo.append(estado(
                "Nenhuma regra corresponde ao filtro",
                "Limpe a busca ou selecione “Todas as regras”. Os totais acima não foram alterados.",
            ))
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
        tipos = sorted({
            falha.get("tipo_erro")
            for falha in falhas.values()
            if falha.get("tipo_erro")
        })
        blocos.append(estado(
            "Não foi possível concluir a auditoria",
            "As fontes podem estar indisponíveis ou os dados podem não corresponder ao esquema esperado. "
            + ("Tipo(s) de falha: " + ", ".join(tipos) + ". " if tipos else "")
            + (" ".join(_orientacao_falha(tipo) for tipo in tipos) + " " if tipos else "")
            + "Consulte os registros técnicos para a mensagem completa.",
            "warning",
        ))

    blocos.append(html.P(resultado.get("observacao", ""), className="exec-method-note"))
    return html.Div(blocos, className="page-audit-grid")


def _resumir_execucao(resultado):
    return {
        "data_execucao": resultado.get("data_execucao"),
        "ano": resultado.get("ano"),
        "status": resultado.get("status", "erro_execucao"),
        "total_alertas": resultado.get("total_alertas", 0),
        "rotinas_executadas": resultado.get("rotinas_executadas", 0),
        "rotinas_com_falha": resultado.get("rotinas_com_falha", 0),
        "tempo_execucao_s": resultado.get("tempo_execucao_s", 0),
    }


def _renderizar_historico(execucao):
    if not execucao:
        return html.P(
            "O histórico desta sessão guarda apenas exercício, estado, totais e duração; não salva as ocorrências.",
            className="audit-history-note",
        )
    return html.Ol([
        html.Li([
            html.Strong(f"{_datahora_br(item.get('data_execucao'))} · exercício {item.get('ano', '—')}"),
            html.Span(
                f"{STATUS.get(item.get('status'), 'Não concluída')} · "
                f"{_numero(item.get('total_alertas'))} alerta(s) · "
                f"{_numero(item.get('rotinas_executadas'))} rotina(s) concluída(s) · "
                f"{_numero(item.get('rotinas_com_falha'))} falha(s) · "
                f"{float(item.get('tempo_execucao_s') or 0):.1f} s"
            ),
        ]) for item in reversed(execucao[-10:])
    ], className="audit-history-list")


@callback(
    Output("aud-result-store", "data"),
    Output("aud-execution-state", "children"),
    Output("aud-run-history", "data"),
    Input("aud-executar", "n_clicks"),
    State("aud-ano", "value"),
    State("aud-dominios", "value"),
    State("aud-run-history", "data"),
    prevent_initial_call=True,
)
def executar_auditoria(n_clicks, ano, dominios, historico):
    if not n_clicks:
        return no_update, "Selecione os domínios e execute a auditoria.", no_update
    if not dominios:
        return no_update, "Marque ao menos um domínio antes de executar.", no_update

    try:
        from src.agents.auditoria_geral import executar_auditoria_geral

        resultado = executar_auditoria_geral(
            ano=int(ano),
            dominios=list(dominios),
            limite=LIMITE_OCORRENCIAS,
        )
        registro = _resumir_execucao(resultado)
        execucoes = (historico or []) + [registro]
        return resultado, f"Auditoria do exercício {ano} concluída com status {STATUS.get(resultado.get('status'), resultado.get('status'))}.", execucoes[-10:]
    except Exception as erro:
        logger.exception("Falha inesperada ao executar a auditoria pela interface")
        resultado = {
            "status": "erro_execucao",
            "ano": ano,
            "data_execucao": datetime.now().astimezone().isoformat(timespec="seconds"),
            "falhas": {"interface": {"tipo_erro": type(erro).__name__}},
            "resumo_dominios": {},
            "total_alertas": 0,
            "rotinas_executadas": 0,
            "rotinas_com_falha": 1,
            "observacao": "A execução não concluiu. Confira se os arquivos locais e as colunas esperadas estão disponíveis.",
        }
        execucoes = (historico or []) + [_resumir_execucao(resultado)]
        return resultado, "A auditoria não foi concluída; os detalhes técnicos foram preservados no registro do servidor.", execucoes[-10:]


@callback(
    Output("aud-ano", "options"),
    Output("aud-ano", "value"),
    Output("aud-cobertura", "children"),
    Input("aud-dominios", "value"),
    State("aud-ano", "value"),
)
def atualizar_cobertura_anos(dominios, ano_atual):
    anos, _ = _anos_para_dominios(dominios)
    if not anos:
        anos = list(range(2022, 2027))
    ano = ano_atual if ano_atual in anos else (ANO_PADRAO if ANO_PADRAO in anos else anos[-1])
    opcoes = [{"label": str(item), "value": item} for item in anos]
    return opcoes, ano, _resumo_cobertura(ano, dominios)


@callback(
    Output("aud-filtro-regra", "options"),
    Output("aud-filtro-regra", "value"),
    Input("aud-result-store", "data"),
)
def carregar_opcoes_filtro(resultado):
    regras = (resultado or {}).get("alertas_por_regra") or {}
    opcoes = [{"label": "Todas as regras", "value": "todas"}]
    for chave in sorted(regras):
        rotina, _, codigo = chave.partition(":")
        opcoes.append({
            "label": f"{_nome_rotina(rotina)} · {codigo}",
            "value": chave,
        })
    return opcoes, "todas"


@callback(
    Output("aud-resultados", "children"),
    Input("aud-result-store", "data"),
    Input("aud-filtro-regra", "value"),
    Input("aud-busca-regra", "value"),
    Input("aud-filtro-prioridade", "value"),
)
def exibir_resultado_auditoria(resultado, filtro_regra, busca, filtro_prioridade):
    if not resultado:
        return no_update
    return _renderizar_resultado(resultado, filtro_regra or "todas", busca or "", filtro_prioridade or "todas")


@callback(Output("aud-run-history-list", "children"), Input("aud-run-history", "data"))
def exibir_historico_auditorias(execucao):
    return _renderizar_historico(execucao or [])


def _csv_seguro(resultado):
    def valor_seguro(valor):
        texto = "" if valor is None else str(valor)
        if texto.lstrip(" \t\r\n")[:1] in {"=", "+", "-", "@"}:
            return "'" + texto
        return texto

    buffer = io.StringIO(newline="")
    escritor = csv.writer(buffer)
    escritor.writerow([
        "tipo_linha", "ano", "dominio", "rotina", "regra", "alertas", "status",
        "id_fonte", "chave_contrato", "orgao_id", "tipo_instrumento",
        "inicio_vigencia", "fim_vigencia", "data_firmatura", "data_publicacao",
    ])
    resultados = resultado.get("resultados") or {}
    for chave, total in sorted((resultado.get("alertas_por_regra") or {}).items()):
        rotina, _, codigo = chave.partition(":")
        item = resultados.get(rotina) or {}
        agregado = item.get("resultado") or {}
        escritor.writerow([valor_seguro(valor) for valor in [
            "agregado", resultado.get("ano"), item.get("dominio", ""), rotina,
            codigo, total, agregado.get("status", ""), "", "", "", "", "", "", "", "",
        ]])

    # Só exporta referências contratuais explicitamente permitidas pela interface.
    contrato = resultados.get("contratos") or {}
    ocorrencias = (contrato.get("resultado") or {}).get("ocorrencias") or []
    for alerta in ocorrencias:
        if alerta.get("dominio") not in (None, "contratos"):
            continue
        chave = alerta.get("chave") or {}
        evidencia = alerta.get("evidencia") or {}
        escritor.writerow([valor_seguro(valor) for valor in [
            "referencia_contrato", resultado.get("ano"), "contratos", "contratos",
            alerta.get("regra", ""), 1,
            (contrato.get("resultado") or {}).get("status", ""),
            chave.get("id", ""), chave.get("chave_contrato", ""),
            chave.get("orgao_id", ""), chave.get("tipo", ""),
            evidencia.get("inicio_vigencia", ""), evidencia.get("fim_vigencia", ""),
            evidencia.get("data_firmatura", ""), evidencia.get("data_publicacao", ""),
        ]])
    return buffer.getvalue()


@callback(
    Output("aud-download", "data"),
    Input("aud-baixar", "n_clicks"),
    State("aud-result-store", "data"),
    prevent_initial_call=True,
)
def baixar_auditoria(n_clicks, resultado):
    if not n_clicks or not resultado:
        return no_update
    ano = resultado.get("ano", "sem-ano")
    return dcc.send_string(_csv_seguro(resultado), f"auditoria-finpalmas-{ano}.csv")
