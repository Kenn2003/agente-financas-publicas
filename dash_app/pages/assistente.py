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
    except Exception:
        status = "erro_execucao"
        resposta = "Não consegui consultar os agentes agora. Verifique a configuração local do Gemini e tente novamente."
        historico.append({"role": "assistant", "content": resposta, "status": status, "meta": "A consulta não foi concluída."})

    conteudo = [_mensagem(item["role"], item["content"], item.get("meta"), item.get("agent")) for item in historico]
    feedback = "Consulta concluída." if status not in {"erro_execucao", "erro_roteamento"} else "O serviço não concluiu a consulta."
    return historico, conteudo, "", feedback
