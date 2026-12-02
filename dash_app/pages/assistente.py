"""Chat por agentes, com validação de privacidade antes do orquestrador."""
import re
import logging
import traceback
import unicodedata
from uuid import uuid4

import dash
from dash import Input, Output, State, callback, ctx, dcc, html, no_update

from dash_app.pages.assistente_sessions import RegistroSessoes


dash.register_page(__name__, path="/assistente", name="Assistente", order=7)

logger = logging.getLogger(__name__)


def _criar_orquestrador():
    from src.agents.orchestrador import Orquestrador

    return Orquestrador()


_SESSOES = RegistroSessoes(_criar_orquestrador)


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

    conteudo = (
        html.Div(content, className="chat-copy chat-copy-plain")
        if user
        else dcc.Markdown(content, className="chat-copy chat-copy-markdown")
    )
    blocos = [html.Div(autor, className="chat-author"), conteudo]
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
    """Resume tempos, tentativas e cobertura sem expor argumentos ou resultados de ferramentas."""
    metricas = resultado.get("metricas_especialistas")
    if not isinstance(metricas, list):
        return None

    nomes = {
        "receitas": "Receitas",
        "despesas": "Despesas",
        "licitacoes": "Licitações",
        "contratos": "Contratos",
        "divida_ativa": "Dívida ativa",
    }
    provedores = {
        "gemini": "Gemini",
        "gemini_fallback": "Gemini alternativo",
        "groq": "Groq",
        "openrouter": "OpenRouter",
        "deepseek": "DeepSeek",
    }
    especialistas = []
    for item in metricas:
        if not isinstance(item, dict):
            continue
        try:
            tempo = max(0.0, float(item.get("tempo_s") or 0))
        except (TypeError, ValueError):
            tempo = 0.0
        tentativas_brutas = item.get("total_tentativas")
        try:
            tentativas = max(0, int(tentativas_brutas)) if tentativas_brutas is not None else None
        except (TypeError, ValueError):
            tentativas = None
        dominio = item.get("dominio")
        if not isinstance(dominio, str):
            dominio = ""
        provedor = str(item.get("provedor") or "").casefold()
        tentativas_detalhadas = []
        for tentativa in item.get("tentativas") or []:
            if not isinstance(tentativa, dict):
                continue
            nome_provedor = str(tentativa.get("provedor") or "").casefold()
            try:
                tempo_tentativa = max(0.0, float(tentativa.get("tempo_s") or 0))
            except (TypeError, ValueError):
                tempo_tentativa = 0.0
            tentativas_detalhadas.append({
                "provedor": provedores.get(nome_provedor, "Provedor"),
                "modelo": str(tentativa.get("modelo") or ""),
                "status": "concluída" if tentativa.get("status") == "ok" else "falhou",
                "tipo_erro": str(tentativa.get("tipo_erro") or ""),
                "status_http": tentativa.get("status_http"),
                "tempo_s": tempo_tentativa,
            })
        if tentativas is None and tentativas_detalhadas:
            tentativas = len(tentativas_detalhadas)
        especialistas.append({
            "nome": nomes.get(dominio, "Especialista"),
            "tempo_s": tempo,
            "status": "ok" if item.get("status") in {"ok", "resposta_recebida"} else "erro",
            "fallback_modelo": bool(item.get("fallback_modelo")),
            "fallback_externo": bool(item.get("fallback_externo")),
            "erro": str(item.get("erro") or ""),
            "provedor": provedores.get(provedor),
            "tentativas": tentativas,
            "tentativas_detalhadas": tentativas_detalhadas,
            "telemetria_completa": bool(item.get("telemetria_interna_disponivel")),
            "chamadas_ferramentas": item.get("chamadas_ferramentas"),
            "evidencias_observadas": item.get("evidencias_observadas"),
        })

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
    etapas_fallback = {"roteamento": "roteamento", "sintese": "síntese"}
    tentativas_provedores = []
    for tentativa in (resultado.get("metricas_llm") or []):
        if not isinstance(tentativa, dict):
            continue
        provedor = str(tentativa.get("provedor") or "desconhecido").casefold()
        status_tentativa = str(tentativa.get("status") or "desconhecido")
        try:
            tempo_tentativa = max(0.0, float(tentativa.get("tempo_s") or 0))
        except (TypeError, ValueError):
            tempo_tentativa = 0.0
        tentativas_provedores.append({
            "etapa": etapas_fallback.get(tentativa.get("etapa"), str(tentativa.get("etapa") or "consulta")),
            "provedor": provedores.get(provedor, provedor.replace("_", " ").title()),
            "provedor_id": provedor,
            "modelo": str(tentativa.get("modelo") or ""),
            "status": status_tentativa,
            "tipo_erro": str(tentativa.get("tipo_erro") or ""),
            "tempo_s": tempo_tentativa,
            "fallback_utilizado": bool(tentativa.get("fallback_utilizado")),
        })

    fallback_no_orquestrador = sorted({
        etapas_fallback[item.get("etapa")]
        for item in (resultado.get("metricas_llm") or [])
        if isinstance(item, dict)
        and item.get("fallback_utilizado")
        and item.get("etapa") in etapas_fallback
    })
    fallback_especialista_tentado = any(
        item.get("fallback_externo")
        or any(
            tentativa.get("fallback_externo")
            for tentativa in item.get("tentativas_detalhadas", [])
        )
        for item in especialistas
    )
    fallback_especialista_concluido = any(
        item.get("fallback_externo") and item.get("status") == "ok"
        for item in especialistas
    )
    fallback_tentado = fallback_especialista_tentado or any(
        tentativa["provedor_id"] == "gemini_fallback"
        or (
            tentativa["provedor_id"] != "gemini"
            and tentativa["status"] not in {"ignorado", "ok"}
        )
        or tentativa["fallback_utilizado"]
        for tentativa in tentativas_provedores
    )
    if fallback_especialista_concluido or any(tentativa["fallback_utilizado"] for tentativa in tentativas_provedores):
        estado_fallback = "fallback concluído"
    elif resultado.get("fallback_local_utilizado"):
        estado_fallback = "fallback determinístico local concluído"
    elif fallback_tentado:
        estado_fallback = "fallback tentado, sem resposta"
    elif any(tentativa["status"] not in {"ok", "ignorado"} for tentativa in tentativas_provedores):
        estado_fallback = "alternativas indisponíveis ou não configuradas"
    else:
        estado_fallback = "fallback não necessário"
    try:
        rastreados = max(0, int(rastreados)) if rastreados is not None else None
    except (TypeError, ValueError):
        rastreados = None
    return {
        "tempo_total_s": tempo_total,
        "fallback_utilizado": bool(resultado.get("fallback_utilizado")),
        "fallback_local_utilizado": bool(resultado.get("fallback_local_utilizado")),
        "fallback_tentado": fallback_tentado,
        "estado_fallback": estado_fallback,
        "fallback_no_orquestrador": fallback_no_orquestrador,
        "tentativas_provedores": tentativas_provedores,
        "especialistas": especialistas,
        "especialistas_rastreados": rastreados,
        "tokens_totais": (metricas_gerais.get("llm") or {}).get("tokens_totais"),
        "tentativas_sem_tokens": (metricas_gerais.get("llm") or {}).get("tentativas_sem_contagem_tokens"),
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
        if item["tentativas"] is not None and item["tentativas"] > 0:
            detalhes.append(f"{item['tentativas']} tentativa(s)")
        elif item["tentativas"] == 0:
            detalhes.append("nenhuma tentativa registrada")
        else:
            detalhes.append("tentativas não informadas")
        if item["telemetria_completa"]:
            chamadas = item["chamadas_ferramentas"]
            evidencias = item["evidencias_observadas"]
            detalhes.append(
                f"{chamadas if chamadas is not None else '—'} ferramenta(s) · "
                f"{evidencias if evidencias is not None else '—'} evidência(s) observada(s)"
            )
        if item.get("erro"):
            detalhes.append(f"erro: {item['erro']}")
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
            *([html.Details([
                html.Summary("Ver tentativas observadas"),
                html.Ol([
                    html.Li(
                        f"{tentativa['provedor']}"
                        + (f" · {tentativa['modelo']}" if tentativa["modelo"] else "")
                        + f" · {tentativa['status']} · {_numero_segundos(tentativa['tempo_s'])} s"
                        + (f" · {tentativa['tipo_erro']}" if tentativa.get("tipo_erro") else "")
                        + (f" · HTTP {tentativa['status_http']}" if tentativa.get("status_http") else "")
                    )
                    for tentativa in item["tentativas_detalhadas"]
                ], className="assistant-attempt-list"),
            ], className="assistant-attempts")] if item["tentativas_detalhadas"] else (
                [html.P(
                    "A contagem existe, mas a cronologia detalhada não foi registrada.",
                    className="assistant-attempts assistant-telemetry-warning",
                )] if item["tentativas"] else [])),
            *([html.P(
                "Nenhuma tentativa foi registrada; não há telemetria de ferramentas ou evidências para esta etapa."
                if item["tentativas"] == 0
                else "Telemetria interna incompleta; chamadas e evidências podem não ter sido registradas.",
                className="assistant-performance-note assistant-telemetry-warning",
            )] if not item["telemetria_completa"] else []),
        ], className="assistant-performance-item"))

    cobertura = dados.get("especialistas_rastreados")
    if not especialistas:
        nota_cobertura = (
            "O fallback local executou a auditoria determinística; nenhum especialista de IA foi iniciado."
            if dados.get("fallback_local_utilizado")
            else "Nenhum especialista executado; a falha ocorreu antes de qualquer tentativa de especialista."
        )
    elif cobertura is None:
        nota_cobertura = "Cobertura da telemetria interna não informada para esta consulta."
    elif not cobertura:
        nota_cobertura = "Nenhum especialista teve telemetria interna registrada nesta consulta."
    elif cobertura < len(especialistas):
        nota_cobertura = f"Telemetria interna incompleta: disponível em {cobertura} de {len(especialistas)} especialistas."
    else:
        nota_cobertura = "Telemetria interna registrada para todos os especialistas; isso não comprova a qualidade da resposta."
    tokens = dados.get("tokens_totais")
    faltam_tokens = dados.get("tentativas_sem_tokens")
    if tokens is not None and not faltam_tokens:
        nota_tokens = f"Tokens contabilizados: {tokens:,}. O sistema não calcula custo nesta tela.".replace(",", ".")
    else:
        nota_tokens = "Contagem de tokens incompleta ou indisponível; não é possível estimar custo desta consulta."
    resumo = (
        f"{_numero_segundos(dados['tempo_total_s'])} s no total · "
        f"{len(especialistas)} especialista(s) · "
        f"{dados.get('estado_fallback', 'estado do fallback indisponível')}"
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
            *([html.Details([
                html.Summary("Ver tentativas e fallback dos provedores"),
                html.Ol([
                    html.Li(
                        f"{tentativa['etapa'].capitalize()} · {tentativa['provedor']}"
                        + (f" · {tentativa['modelo']}" if tentativa["modelo"] else "")
                        + f" · {_status_tentativa_provedor(tentativa)} · {_numero_segundos(tentativa['tempo_s'])} s"
                    )
                    for tentativa in dados["tentativas_provedores"]
                ], className="assistant-attempt-list"),
            ], className="assistant-attempts")] if dados.get("tentativas_provedores") else []),
            *([
                html.P(
                    "Fallback aplicado no " + " e ".join(dados["fallback_no_orquestrador"]) + ".",
                    className="assistant-performance-note",
                ),
            ] if dados.get("fallback_no_orquestrador") else []),
            html.P(nota_cobertura, className="assistant-performance-note"),
            html.P(nota_tokens, className="assistant-performance-note"),
        ], className="assistant-performance-body"),
    ], className="assistant-performance")


def _status_tentativa_provedor(tentativa):
    status = tentativa.get("status")
    tipo_erro = tentativa.get("tipo_erro")
    if status == "ok":
        return "respondeu" if tentativa.get("fallback_utilizado") else "respondeu (provedor principal)"
    if status == "ignorado":
        return "não configurado ou desativado"
    if tipo_erro == "TempoLimiteExcedido":
        return "tempo limite excedido"
    if tipo_erro == "LimiteRequisicoes":
        return "limite de requisições"
    if status in {"erro_configuracao", "erro_nao_recuperavel"}:
        return "falha de configuração ou requisição"
    if status in {"erro_recuperavel", "erro_inesperado"}:
        return "falha recuperável" if status == "erro_recuperavel" else "falha inesperada"
    return "estado não identificado"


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
            dcc.Store(id="assist-session-id", data=str(uuid4()), storage_type="memory"),
            dcc.Loading(html.Div(
                id="assist-transcript",
                children=_boas_vindas(),
                className="assistant-transcript",
                role="log",
                **{"aria-live": "polite", "aria-relevant": "additions text"},
            ), type="circle", color="#B8E90B",
                className="assistant-transcript-loading",
                parent_className="assistant-transcript-shell",
                parent_style={
                    "display": "flex",
                    "minHeight": 0,
                    "minWidth": 0,
                    "overflow": "hidden",
                },
            ),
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
    Output("assist-session-id", "data"),
    Input("assist-enviar", "n_clicks"),
    Input("assist-limpar", "n_clicks"),
    Input("assist-limpar-mobile", "n_clicks"),
    State("assist-pergunta", "value"),
    State("assist-historico", "data"),
    State("assist-session-id", "data"),
    prevent_initial_call=True,
)
def conversar(_enviar, _limpar, _limpar_mobile, pergunta, historico, session_id):
    historico = list(historico or [])
    session_id = _SESSOES.normalizar_id(session_id)
    if ctx.triggered_id in {"assist-limpar", "assist-limpar-mobile"}:
        with _SESSOES.usar(session_id) as orquestrador:
            orquestrador.contexto.limpar()
        return [], _boas_vindas(), "", "Conversa limpa desta sessão.", session_id

    mensagem = validar_pergunta(pergunta or "")
    if mensagem:
        return historico, no_update, pergunta, mensagem, session_id

    historico.append({"role": "user", "content": pergunta.strip()})
    desempenho = None
    try:
        with _SESSOES.usar(session_id) as orquestrador:
            resultado = orquestrador.executar(pergunta.strip())
        if not isinstance(resultado, dict):
            raise TypeError("formato inesperado")
        resposta = str(resultado.get("resposta") or "Não foi possível obter uma resposta.")
        status = str(resultado.get("status", "erro_execucao"))
        tarefas = resultado.get("agentes_acionados", [])
        respostas_por_agente = resultado.get("respostas_por_agente")
        observacoes = resultado.get("observacoes", [])
        metricas_por_agente = {
            item.get("dominio"): item
            for item in (resultado.get("metricas_especialistas") or [])
            if isinstance(item, dict) and item.get("dominio")
        }
        ferramentas_por_agente = {}
        for chamada in resultado.get("metricas_ferramentas", []) or []:
            if not isinstance(chamada, dict) or not chamada.get("dominio"):
                continue
            ferramenta = chamada.get("ferramenta")
            if ferramenta:
                ferramentas_por_agente.setdefault(chamada["dominio"], set()).add(str(ferramenta))
        evidencias_por_agente = {}
        for evidencia in resultado.get("evidencias", []) or []:
            if isinstance(evidencia, dict) and evidencia.get("dominio"):
                dominio = evidencia["dominio"]
                evidencias_por_agente[dominio] = evidencias_por_agente.get(dominio, 0) + 1
        desempenho = _resumir_desempenho(resultado)

        if isinstance(respostas_por_agente, dict) and respostas_por_agente:
            for agente, texto in respostas_por_agente.items():
                dados = AGENTES_UI.get(agente)
                meta = f"Especialista em {dados['foco'].lower()}" if dados else "Resposta de agente especializado"
                if status == "parcial":
                    meta += " · consulta parcial"
                telemetria = metricas_por_agente.get(agente) or {}
                if telemetria.get("telemetria_interna_disponivel"):
                    chamadas = telemetria.get("chamadas_ferramentas")
                    evidencias = telemetria.get("evidencias_observadas")
                    meta += (
                        f" · {chamadas if chamadas is not None else '—'} ferramenta(s) observada(s)"
                        f" · {evidencias if evidencias is not None else '—'} evidência(s) registrada(s)"
                    )
                elif telemetria:
                    meta += " · telemetria incompleta; ferramentas e evidências podem não ter sido registradas"
                ferramentas = sorted(ferramentas_por_agente.get(agente, ()))
                quantidade_evidencias = evidencias_por_agente.get(agente, 0)
                if ferramentas or quantidade_evidencias:
                    origem = "Consultas registradas: " + (
                        ", ".join(ferramentas) if ferramentas else "ferramenta não identificada"
                    )
                    origem += f" · {quantidade_evidencias} evidência(s) registrada(s)"
                elif telemetria.get("telemetria_interna_disponivel"):
                    origem = "Nenhuma ferramenta ou evidência registrada nesta resposta"
                else:
                    origem = "Origem das evidências não registrada nesta resposta"
                meta += f" · {origem} · confirme valores, períodos e filtros nas fontes oficiais"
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
            if resultado.get("modo") == "fallback_deterministico_local":
                meta = "Fallback local: auditoria determinística agregada, sem resposta gerada por IA."
            if status == "parcial":
                meta = (meta + " · Resposta parcial; um ou mais agentes não concluíram.").strip(" ·")
            historico.append({"role": "assistant", "content": resposta, "status": status, "meta": meta})
        if desempenho:
            historico.append({"role": "assistant", "kind": "performance", "metrics": desempenho})
    except Exception as erro:
        logger.error(
            "Falha no callback do Assistente: tipo=%s\n%s",
            type(erro).__name__,
            "".join(traceback.format_tb(erro.__traceback__)),
        )
        status = "erro_execucao"
        resposta = f"Não consegui concluir a consulta agora ({type(erro).__name__}). Tente novamente em instantes."
        historico.append({"role": "assistant", "content": resposta, "status": status, "meta": "A consulta não foi concluída."})

    conteudo = [
        _cartao_desempenho(item["metrics"])
        if item.get("kind") == "performance"
        else _mensagem(item["role"], item["content"], item.get("meta"), item.get("agent"))
        for item in historico
    ]
    feedback = "Consulta concluída." if status not in {"erro_execucao", "erro_roteamento"} else "O serviço não concluiu a consulta."
    return historico, conteudo, "", feedback, session_id
