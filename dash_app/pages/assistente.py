"""Chat por agentes, com validação de privacidade antes do orquestrador."""
import re
import unicodedata

import dash
from dash import Input, Output, State, callback, ctx, dcc, html, no_update


dash.register_page(__name__, path="/assistente", name="Assistente", order=7)


AGENTES_UI = {
    "receitas": {"area": "Receitas", "pessoa": "Karyne", "avatar": "receitas.webp", "foco": "Arrecadação municipal"},
    "despesas": {"area": "Despesas", "pessoa": "Kenneth", "avatar": "despesas.webp", "foco": "Execução orçamentária"},
    "licitacoes": {"area": "Licitações", "pessoa": "Arthur", "avatar": "licitacoes.webp", "foco": "Compras públicas"},
    "contratos": {"area": "Contratos", "pessoa": "Matheus", "avatar": "contratos.webp", "foco": "Contratos e vínculos"},
    "divida_ativa": {"area": "Dívida Ativa", "pessoa": "Rafael", "avatar": "divida-ativa.webp", "foco": "Indicadores agregados"},
}

SUGESTOES = {
    "assist-sugestao-receitas": "Como evoluíram as receitas registradas nos exercícios disponíveis?",
    "assist-sugestao-despesas": "Quais tendências aparecem na execução das despesas?",
    "assist-sugestao-compras": "Quais padrões aparecem nas licitações e nos contratos disponíveis?",
}


def _normalizar(texto):
    decom = unicodedata.normalize("NFKD", texto.casefold())
    return "".join(c for c in decom if not unicodedata.combining(c))


def validar_pergunta(pergunta):
    if not pergunta or not pergunta.strip():
        return "Digite uma pergunta para continuar."
    if len(pergunta) > 600:
        return "A pergunta deve ter no máximo 600 caracteres."
    termos = re.compile(r"\b(cpf|cnpj|matricula\w*|fornecedor\w*|contribuinte\w*|servidor\w*|nomes?|identifique|dados pessoais|linha a linha|individualizado)\b")
    identificadores = re.compile(r"(?<!\d)(?:\d{11,14}|\d{3}\.\d{3}\.\d{3}-\d{2}|\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2})(?!\d)")
    if termos.search(_normalizar(pergunta)) or identificadores.search(pergunta):
        return "Por privacidade, o Assistente só atende consultas agregadas. Remova nomes, fornecedores, identificadores e pedidos sobre registros individuais."
    return None


def _avatar_agente(agente):
    dados = AGENTES_UI.get(agente)
    if not dados:
        return html.Div("FP", className="chat-avatar chat-avatar-brand", **{"aria-hidden": "true"})
    return html.Img(
        src=f"/assets/media/avatars/{dados['avatar']}",
        alt=f"Avatar de {dados['pessoa']}, agente de {dados['area']}",
        className="chat-avatar chat-avatar-agent",
    )


def _mensagem(role, content, meta=None, agente=None):
    user = role == "user"
    if user:
        avatar = html.Div("VOCÊ", className="chat-avatar chat-avatar-user", **{"aria-hidden": "true"})
        autor = "Você"
    elif agente in AGENTES_UI:
        dados = AGENTES_UI[agente]
        avatar = _avatar_agente(agente)
        autor = f"{dados['area']} · {dados['pessoa']}"
    else:
        avatar = _avatar_agente(None)
        autor = "FinPalmas IA"

    blocos = [html.Div(autor, className="chat-author"), html.Div(content, className="chat-copy")]
    if meta:
        blocos.append(html.Div(meta, className="chat-meta"))
    return html.Article(
        [avatar, html.Div(blocos, className="chat-bubble")],
        className="chat-turn chat-turn-user" if user else "chat-turn chat-turn-assistant",
    )


def _numero_segundos(valor):
    try:
        segundos = max(0.0, float(valor or 0))
    except (TypeError, ValueError):
        segundos = 0.0
    return f"{segundos:.2f}".replace(".", ",")


def _resumir_desempenho(resultado):
    """Seleciona apenas tempos e estado de fallback para a interface."""
    metricas = resultado.get("metricas_especialistas")
    if not isinstance(metricas, list) or not metricas:
        return None

    nomes = {
        "receitas": "Receitas",
        "despesas": "Despesas",
        "licitacoes": "Licitações",
        "contratos": "Contratos",
        "divida_ativa": "Dívida ativa",
    }
    provedores = {"gemini": "Gemini", "groq": "Groq", "openrouter": "OpenRouter"}
    especialistas = []
    for item in metricas:
        if not isinstance(item, dict):
            continue
        try:
            tempo = max(0.0, float(item.get("tempo_s") or 0))
        except (TypeError, ValueError):
            tempo = 0.0
        try:
            tentativas = max(0, int(item.get("total_tentativas") or 0))
        except (TypeError, ValueError):
            tentativas = 0
        dominio = item.get("dominio")
        if not isinstance(dominio, str):
            dominio = ""
        provedor = str(item.get("provedor") or "").casefold()
        especialistas.append({
            "nome": nomes.get(dominio, "Especialista"),
            "tempo_s": tempo,
            "status": "ok" if item.get("status") in {"ok", "resposta_recebida"} else "erro",
            "fallback_modelo": bool(item.get("fallback_modelo")),
            "fallback_externo": bool(item.get("fallback_externo")),
            "provedor": provedores.get(provedor),
            "tentativas": tentativas,
        })

    if not especialistas:
        return None

    metricas_gerais = resultado.get("metricas") or {}
    if not isinstance(metricas_gerais, dict):
        metricas_gerais = {}
    tempo_total = resultado.get("tempo_execucao_s") or metricas_gerais.get("tempo_execucao_s") or 0
    try:
        tempo_total = max(0.0, float(tempo_total))
    except (TypeError, ValueError):
        tempo_total = sum(item["tempo_s"] for item in especialistas)

    cobertura = resultado.get("cobertura_telemetria") or {}
    if not isinstance(cobertura, dict):
        cobertura = {}
    rastreados = cobertura.get("especialistas_rastreados")
    etapas_fallback = {
        "roteamento": "roteamento",
        "sintese": "síntese",
    }
    fallback_no_orquestrador = sorted({
        etapas_fallback[item.get("etapa")]
        for item in (resultado.get("metricas_llm") or [])
        if isinstance(item, dict)
        and item.get("fallback_utilizado")
        and item.get("etapa") in etapas_fallback
    })
    try:
        rastreados = max(0, int(rastreados)) if rastreados is not None else None
    except (TypeError, ValueError):
        rastreados = None
    return {
        "tempo_total_s": tempo_total,
        "fallback_utilizado": bool(resultado.get("fallback_utilizado")),
        "fallback_no_orquestrador": fallback_no_orquestrador,
        "especialistas": especialistas,
        "especialistas_rastreados": rastreados,
    }


def _cartao_desempenho(dados):
    especialistas = dados["especialistas"]
    maior_tempo = max((item["tempo_s"] for item in especialistas), default=0) or 1
    usou_fallback = dados["fallback_utilizado"]

    linhas = []
    for item in especialistas:
        largura = min(100, item["tempo_s"] / maior_tempo * 100)
        detalhes = ["Fallback externo" if item["fallback_externo"] else "Modelo alternativo" if item["fallback_modelo"] else "Gemini principal"]
        if item["provedor"] and item["fallback_externo"]:
            detalhes.append(item["provedor"])
        if item["tentativas"]:
            detalhes.append(f"{item['tentativas']} tentativa(s)")
        linhas.append(html.Div([
            html.Div([
                html.Span(item["nome"], className="assistant-performance-domain"),
                html.Span(f"{_numero_segundos(item['tempo_s'])} s", className="assistant-performance-time"),
            ], className="assistant-performance-row"),
            html.Div(
                html.Div(className="assistant-performance-bar", style={"width": f"{largura:.1f}%"}),
                className="assistant-performance-track",
                role="img",
                **{"aria-label": f"{_numero_segundos(item['tempo_s'])} segundos para {item['nome']}"},
            ),
            html.Div([
                html.Span("Resposta concluída" if item["status"] == "ok" else "Falha"),
                html.Span(" · ".join(detalhes)),
            ], className="assistant-performance-detail"),
        ], className="assistant-performance-item"))

    cobertura = dados.get("especialistas_rastreados")
    nota_cobertura = (
        f"Telemetria interna disponível em {cobertura} de {len(especialistas)} especialistas."
        if cobertura is not None and cobertura < len(especialistas)
        else "Tempos indicativos desta consulta; não medem a qualidade da resposta."
    )
    resumo = (
        f"{_numero_segundos(dados['tempo_total_s'])} s no total · "
        f"{len(especialistas)} especialista(s) · "
        f"{'fallback utilizado' if usou_fallback else 'sem fallback'}"
    )
    if dados.get("fallback_no_orquestrador"):
        resumo += " no " + " e ".join(dados["fallback_no_orquestrador"])
    return html.Details([
        html.Summary([
            html.Span("Desempenho consolidado", className="assistant-performance-title"),
            html.Span(resumo, className="assistant-performance-summary"),
        ], className="assistant-performance-heading"),
        html.Div([
            *linhas,
            *([
                html.P(
                    "Fallback aplicado no " + " e ".join(dados["fallback_no_orquestrador"]) + ".",
                    className="assistant-performance-note",
                ),
            ] if dados.get("fallback_no_orquestrador") else []),
            html.P(nota_cobertura, className="assistant-performance-note"),
        ], className="assistant-performance-body"),
    ], className="assistant-performance")


def _boas_vindas():
    return html.Div([
        html.Div("FP", className="chat-avatar chat-avatar-brand chat-welcome-mark", **{"aria-hidden": "true"}),
        html.Div([
            html.Div("FINPALMAS IA", className="chat-author"),
            html.H2("Olá! O que você quer entender?"),
            html.P("Faça uma pergunta sobre as informações públicas disponíveis. O sistema seleciona os especialistas necessários e mostra quem respondeu."),
            html.Div([
                html.Button([html.Strong("Receitas"), html.Span("Evolução por exercício")], id="assist-sugestao-receitas", n_clicks=0, type="button", className="chat-suggestion"),
                html.Button([html.Strong("Despesas"), html.Span("Execução registrada")], id="assist-sugestao-despesas", n_clicks=0, type="button", className="chat-suggestion"),
                html.Button([html.Strong("Compras públicas"), html.Span("Licitações e contratos")], id="assist-sugestao-compras", n_clicks=0, type="button", className="chat-suggestion"),
            ], className="chat-suggestions"),
        ], className="chat-welcome-copy"),
    ], className="chat-welcome")


def _agente_disponivel(agente):
    dados = AGENTES_UI[agente]
    return html.Div([
        _avatar_agente(agente),
        html.Span([html.Strong(dados["area"]), html.Small(dados["foco"])], className="assistant-agent-copy"),
        html.Span(className="assistant-agent-dot", **{"aria-label": "Disponível sob demanda"}),
    ], className="assistant-agent-card")


def layout():
    return html.Div([
        html.Aside([
            dcc.Link([
                html.Img(src="/assets/media/finpalmas-logo.png", alt="FinPalmas", className="assistant-logo"),
                html.Span("INTELIGÊNCIA PÚBLICA", className="assistant-brand-caption"),
            ], href="/", className="assistant-brand"),
            dcc.Link([html.Span("←", **{"aria-hidden": "true"}), html.Span("Voltar ao painel")], href="/", className="assistant-back-link"),
            html.Button([
                html.Span("＋", className="assistant-new-icon", **{"aria-hidden": "true"}),
                html.Span("Nova conversa"),
            ], id="assist-limpar", n_clicks=0, type="button", className="assistant-new-chat"),
            html.Div([
                html.Span("SEUS ESPECIALISTAS", className="assistant-side-label"),
                *[_agente_disponivel(agente) for agente in AGENTES_UI],
            ], className="assistant-agents-list"),
            html.Div([
                html.Span(className="assistant-privacy-icon", **{"aria-hidden": "true"}),
                html.Div([
                    html.Strong("Consulta agregada"),
                    html.P("Perguntas com dados pessoais ou registros individuais são bloqueadas antes do envio."),
                ], className="assistant-privacy-copy"),
            ], className="assistant-privacy-card"),
            html.Div([html.Span(className="assistant-local-dot"), html.Span("Sessão temporária")], className="assistant-session-status"),
        ], className="assistant-sidebar", **{"aria-label": "Recursos do assistente"}),
        html.Main([
            html.Header([
                html.Div([
                    html.Div([html.Span("FINPALMAS"), html.Span("/"), html.Span("ASSISTENTE")], className="assistant-breadcrumb"),
                    html.H1("Assistente FinPalmas"),
                    html.P("Converse com agentes especializados em dados fiscais públicos."),
                ], className="assistant-heading-copy"),
                html.Div([html.Span(className="assistant-live-dot"), html.Span("Agentes sob demanda")], className="assistant-live-pill"),
                html.Button(
                    "?",
                    id="guide-page-button-assistant",
                    n_clicks=0,
                    type="button",
                    className="assistant-guide-button",
                    title="Ajuda desta página",
                    **{"aria-label": "Abrir o passo a passo do Assistente FinPalmas"},
                ),
                html.Div([
                    dcc.Link("← Painel", href="/", className="assistant-mobile-back"),
                    html.Button("Nova conversa", id="assist-limpar-mobile", n_clicks=0, type="button", className="assistant-mobile-clear"),
                ], className="assistant-mobile-actions"),
            ], className="assistant-topbar"),
            dcc.Store(id="assist-historico", data=[], storage_type="memory"),
            dcc.Loading(html.Div(
                id="assist-transcript",
                children=_boas_vindas(),
                className="assistant-transcript",
                role="log",
                **{"aria-live": "polite", "aria-relevant": "additions text"},
            ), type="circle", color="#B8E90B"),
            html.Footer([
                html.Div([
                    html.Label("Sua pergunta", htmlFor="assist-pergunta", className="visually-hidden"),
                    dcc.Textarea(
                        id="assist-pergunta",
                        placeholder="Pergunte sobre receitas, despesas, licitações, contratos ou dívida ativa...",
                        maxLength=600,
                        className="assistant-composer-input",
                    ),
                    html.Div([
                        html.Span("Não inclua dados pessoais ou solicitações individualizadas.", className="assistant-composer-hint"),
                        html.Div([
                            html.Span("0/600", id="assist-contagem", className="assistant-char-count"),
                            html.Button([
                                html.Span("Enviar pergunta"),
                                html.Span(className="assistant-send-icon", **{"aria-hidden": "true"}),
                            ], id="assist-enviar", n_clicks=0, type="button", className="assistant-send-button"),
                        ], className="assistant-composer-actions"),
                    ], className="assistant-composer-bottom"),
                ], className="assistant-composer"),
                html.Div([
                    html.Span("Resposta exploratória: confirme valores nas fontes oficiais."),
                    html.Div(id="assist-feedback", className="assistant-feedback", role="status", **{"aria-live": "polite"}),
                ], className="assistant-disclaimer"),
            ], className="assistant-compose-area"),
        ], className="assistant-main"),
    ], className="assistant-fullscreen page-assistant")


@callback(Output("assist-pergunta", "value"), [Input(id, "n_clicks") for id in SUGESTOES], prevent_initial_call=True)
def preencher_sugestao(*_cliques):
    return SUGESTOES.get(ctx.triggered_id, no_update)


@callback(Output("assist-contagem", "children"), Input("assist-pergunta", "value"))
def contar_caracteres(pergunta):
    return f"{len(pergunta or '')}/600"


@callback(
    Output("assist-historico", "data"),
    Output("assist-transcript", "children"),
    Output("assist-pergunta", "value"),
    Output("assist-feedback", "children"),
    Input("assist-enviar", "n_clicks"),
    Input("assist-limpar", "n_clicks"),
    Input("assist-limpar-mobile", "n_clicks"),
    State("assist-pergunta", "value"),
    State("assist-historico", "data"),
    prevent_initial_call=True,
)
def conversar(_enviar, _limpar, _limpar_mobile, pergunta, historico):
    historico = list(historico or [])
    if ctx.triggered_id in {"assist-limpar", "assist-limpar-mobile"}:
        return [], _boas_vindas(), "", "Conversa limpa desta sessão."

    mensagem = validar_pergunta(pergunta or "")
    if mensagem:
        return historico, no_update, pergunta, mensagem

    historico.append({"role": "user", "content": pergunta.strip()})
    desempenho = None
    try:
        from src.agents.orchestrador import Orquestrador
        resultado = Orquestrador().executar(pergunta.strip())
        if not isinstance(resultado, dict):
            raise TypeError("formato inesperado")
        resposta = str(resultado.get("resposta") or "Não foi possível obter uma resposta.")
        status = str(resultado.get("status", "erro_execucao"))
        tarefas = resultado.get("agentes_acionados", [])
        respostas_por_agente = resultado.get("respostas_por_agente")
        observacoes = resultado.get("observacoes", [])
        desempenho = _resumir_desempenho(resultado)

        if isinstance(respostas_por_agente, dict) and respostas_por_agente:
            for agente, texto in respostas_por_agente.items():
                dados = AGENTES_UI.get(agente)
                meta = f"Especialista em {dados['foco'].lower()}" if dados else "Resposta de agente especializado"
                if status == "parcial":
                    meta += " · consulta parcial"
                historico.append({
                    "role": "assistant",
                    "agent": agente,
                    "content": str(texto),
                    "status": status,
                    "meta": meta,
                })
            for observacao in observacoes:
                historico.append({
                    "role": "assistant",
                    "content": str(observacao),
                    "status": status,
                    "meta": "Nota da consulta",
                })
        else:
            rotulos = [AGENTES_UI.get(a, {}).get("area", a) for a in tarefas]
            meta = "Agentes consultados: " + ", ".join(rotulos) if rotulos else ""
            if status == "parcial":
                meta = (meta + " · Resposta parcial; um ou mais agentes não concluíram.").strip(" ·")
            historico.append({"role": "assistant", "content": resposta, "status": status, "meta": meta})
        if desempenho:
            historico.append({"role": "assistant", "kind": "performance", "metrics": desempenho})
    except Exception:
        status = "erro_execucao"
        resposta = "Não consegui consultar os agentes agora. Verifique a configuração local do Gemini e tente novamente."
        historico.append({"role": "assistant", "content": resposta, "status": status, "meta": "A consulta não foi concluída."})

    conteudo = [
        _cartao_desempenho(item["metrics"])
        if item.get("kind") == "performance"
        else _mensagem(item["role"], item["content"], item.get("meta"), item.get("agent"))
        for item in historico
    ]
    feedback = "Consulta concluída." if status not in {"erro_execucao", "erro_roteamento"} else "O serviço não concluiu a consulta."
    return historico, conteudo, "", feedback
