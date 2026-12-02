"""Aplicação local FinPalmas: navegação, acesso demonstrativo e páginas analíticas."""
from pathlib import Path
import re
import socket
import unicodedata

import dash
from dash import Dash, Input, Output, State, ctx, dcc, html, no_update
import dash_bootstrap_components as dbc
from flask import abort, send_from_directory

from dash_app.components.guia import PASSOS_GUIA, estados_guia, indice_da_pagina, layout_guia


app = Dash(
    __name__,
    use_pages=True,
    external_stylesheets=[dbc.themes.BOOTSTRAP],
    suppress_callback_exceptions=True,
    title="FinPalmas · Inteligência Pública",
    update_title="FinPalmas · carregando",
)

# A mesma marca usada no atalho do navegador também aparece na aba.
app.index_string = app.index_string.replace(
    "<head>",
    '<head>\n    <link rel="icon" type="image/x-icon" href="/assets/favicon.ico">',
)

# Exporta o Flask server para Gunicorn/Railway.
server = app.server


def _servir_chunks_dash_fingerprinted():
    """Aceita os IDs de chunk Webpack usados pelo carregador assíncrono do Dash."""
    for regra in server.url_map.iter_rules():
        if regra.rule != (
            "/_dash-component-suites/<string:package_name>/"
            "<path:fingerprinted_path>"
        ):
            continue

        endpoint = regra.endpoint
        view_original = server.view_functions[endpoint]

        def servir_componente_fingerprinted(
            package_name,
            fingerprinted_path,
            _view=view_original,
        ):
            caminho_componente = re.sub(
                r"(^|/)\d+\.(?=[^/]+$)",
                r"\1",
                fingerprinted_path,
            )
            return _view(
                package_name=package_name,
                fingerprinted_path=caminho_componente,
            )

        server.view_functions[endpoint] = servir_componente_fingerprinted
        return


_servir_chunks_dash_fingerprinted()

_RAIZ_PROJETO = Path(__file__).resolve().parents[1]
_MAPAS_DIR = _RAIZ_PROJETO / "docs" / "mapas"
_MAPAS_PUBLICADOS = {
    "01_renda_territorial_qualificada.png",
    "02_suporte_analitico.png",
    "03_densidade_demografica.png",
}


@app.server.get("/mapas/<string:nome>")
def servir_mapa(nome):
    """Serve apenas os três mapas agregados documentados no app."""
    if nome not in _MAPAS_PUBLICADOS:
        abort(404)
    return send_from_directory(_MAPAS_DIR, nome, conditional=True)


GRUPOS = {
    "ANÁLISE FISCAL": {"Visão Executiva", "Receitas", "Despesas", "Dívida Ativa"},
    "CONTROLE PÚBLICO": {"Contratos e Licitações", "Auditoria do Agente"},
    "INTELIGÊNCIA E GESTÃO": {"Mapa Territorial", "Governança", "Dados e Documentação"},
}


def menu():
    paginas = sorted(dash.page_registry.values(), key=lambda p: p.get("order", 99))
    itens = [
        html.Div(
            html.Img(
                src="/assets/media/finpalmas-logo.png",
                alt="FinPalmas",
                className="marca-logo",
            ),
            className="marca",
        )
    ]
    for grupo, nomes in GRUPOS.items():
        links = [
            dcc.Link(
                pagina["name"],
                href=pagina["path"],
                id=f"nav-{pagina['module'].rsplit('.', 1)[-1]}",
                className="",
            )
            for pagina in paginas
            if pagina["name"] in nomes
        ]
        if links:
            itens.append(html.Div(grupo, className="nav-grupo-titulo"))
            itens.extend(links)
    itens.append(
        html.Button(
            [html.Span("?", className="sidebar-guide-mark", **{"aria-hidden": "true"}), html.Span("Guia")],
            id="guide-all-button",
            n_clicks=0,
            type="button",
            className="sidebar-guide-button",
            title="Percorrer todas as áreas do FinPalmas",
        )
    )
    itens.append(
        html.Div(
            [html.Span(className="status-ponto"), html.Span("Sessão demonstrativa")],
            className="sidebar-rodape",
        )
    )
    return html.Nav(itens, id="sidebar-nav", className="sidebar", **{"aria-label": "Navegação principal"})


def topbar():
    return html.Header(
        [
            html.Button(
                [html.Span(className="mobile-nav-icon"), html.Span("Menu")],
                id="mobile-nav-toggle",
                n_clicks=0,
                type="button",
                className="mobile-nav-toggle",
                **{"aria-label": "Abrir menu de navegação", "aria-expanded": "false", "aria-controls": "sidebar-nav"},
            ),
            html.Div(
                [
                    html.Label("Pesquisar páginas do FinPalmas", htmlFor="global-search", className="visually-hidden"),
                    dcc.Input(
                        id="global-search",
                        type="search",
                        placeholder="Pesquisar seção...",
                        debounce=False,
                        autoComplete="off",
                        className="global-search-input",
                    ),
                    html.Div(id="global-search-results", className="global-search-results"),
                ],
                className="global-search-wrap",
            ),
            html.Details(
                [
                    html.Summary(
                        [html.Span("AD", className="profile-avatar"), html.Span("Administrador", className="profile-label")],
                        title="Perfil demonstrativo",
                    ),
                    html.Div(
                        [
                            html.Strong("Administrador"),
                            html.Small("Acesso demonstrativo"),
                            html.Button("Encerrar sessão", id="access-logout", n_clicks=0, type="button", className="profile-logout"),
                        ],
                        className="profile-dropdown",
                    ),
                ],
                className="profile-menu",
            ),
            html.Button("?", id="guide-page-button", n_clicks=0, type="button", className="guide-page-button", title="Ajuda desta página", **{"aria-label": "Abrir o passo a passo desta página"}),
        ],
        className="topbar",
    )


def layout():
    return html.Div(
        [
            dcc.Location(id="nav-location", refresh=False),
            dcc.Store(id="motion-preference", data=False),
            dcc.Store(id="access-stage", storage_type="session", data="intro"),
            *estados_guia(),
            dcc.Interval(id="motion-preference-check", interval=250, max_intervals=1, n_intervals=0),
            dcc.Interval(id="intro-timeout", interval=5650, max_intervals=1, n_intervals=0),
            dcc.Interval(id="intro-transition-timeout", interval=750, max_intervals=1, n_intervals=0, disabled=True),
            html.Button(
                "VLibras",
                id="vlibras-launcher",
                n_clicks=0,
                type="button",
                className="vlibras-launcher",
                title="Ativar tradução em Libras",
                **{"aria-label": "Ativar tradução em Libras"},
            ),
            html.Div(
                [
                    html.Video(
                        src="/assets/media/finpalmas-abertura-nova.mov",
                        autoPlay=True,
                        muted=True,
                        playsInline=True,
                        preload="auto",
                        className="intro-video",
                        **{"aria-label": "Animação de abertura do FinPalmas"},
                    ),
                ],
                id="access-intro",
                className="access-intro",
            ),
            html.Div(
                [
                    html.Section(
                        [
                            html.Img(src="/assets/media/finpalmas-logo.png", alt="FinPalmas", className="login-logo"),
                            html.Div("INTELIGÊNCIA PÚBLICA · PALMAS/TO", className="login-eyebrow"),
                            html.H1("Acesso ao sistema"),
                            html.P("Entre para visualizar os indicadores e análises de Palmas."),
                            html.P(
                                [
                                    html.Strong("Acesso público de demonstração"),
                                    html.Br(),
                                    html.Code("Usuário: admin · Senha: BIINAR"),
                                    html.Br(),
                                    html.Span("Credencial pública para apresentação; não use como senha pessoal."),
                                ],
                                className="login-demo-hint",
                            ),
                            html.Label("Usuário", htmlFor="login-user"),
                            dcc.Input(id="login-user", type="text", placeholder="Digite seu usuário", autoComplete="username", className="login-input"),
                            html.Label("Senha", htmlFor="login-password"),
                            dcc.Input(id="login-password", type="password", placeholder="Digite sua senha", autoComplete="current-password", className="login-input"),
                            html.Div(id="login-notice", className="login-notice", role="status", **{"aria-live": "polite"}),
                            html.Button("Entrar", id="login-submit", n_clicks=0, type="button", className="login-submit"),
                            html.Div([
                                html.Details([
                                    html.Summary("Criar perfil demonstrativo"),
                                    html.P("Simulação local: nenhum perfil será salvo. Use apenas um apelido fictício."),
                                    dcc.Input(id="demo-profile-name", type="text", maxLength=40, placeholder="Apelido fictício", autoComplete="off", className="login-input"),
                                    html.Button("Simular cadastro", id="demo-register", n_clicks=0, type="button", className="login-secondary-action"),
                                    html.Div(id="demo-register-feedback", className="login-flow-feedback", role="status", **{"aria-live": "polite"}),
                                ], className="login-demo-flow"),
                                html.Details([
                                    html.Summary("Recuperar senha"),
                                    html.P("A recuperação é fictícia: não enviamos mensagens nem alteramos credenciais."),
                                    dcc.Input(id="demo-recovery-email", type="email", maxLength=120, placeholder="E-mail somente para a simulação", autoComplete="off", className="login-input"),
                                    html.Button("Simular recuperação", id="demo-recovery", n_clicks=0, type="button", className="login-secondary-action"),
                                    html.Div(id="demo-recovery-feedback", className="login-flow-feedback", role="status", **{"aria-live": "polite"}),
                                ], className="login-demo-flow"),
                            ], className="login-demo-flows"),
                        ],
                        className="login-card",
                    ),
                ],
                id="access-login",
                className="access-login",
            ),
            html.Div(
                [
                    menu(),
                    html.Button(
                        "Fechar menu",
                        id="mobile-nav-backdrop",
                        n_clicks=0,
                        type="button",
                        className="mobile-nav-backdrop",
                        **{"aria-label": "Fechar menu de navegação", "tabIndex": -1},
                    ),
                    html.Main(
                        [topbar(), dash.page_container],
                        className="conteudo",
                    ),
                    dcc.Link(
                        [
                            html.Span(className="floating-assistant-icon", **{"aria-hidden": "true"}),
                            html.Span("Abrir assistente FinPalmas", className="visually-hidden"),
                        ],
                        href="/assistente",
                        id="floating-assistant-link",
                        className="floating-assistant-link",
                        title="Abrir assistente FinPalmas",
                    ),
                ],
                id="app-shell",
                className="app-shell",
            ),
            layout_guia(),
        ],
        className="access-root",
    )


app.layout = layout


_PAGINAS_NAV = sorted(
    (pagina for pagina in dash.page_registry.values() if pagina["path"] != "/assistente"),
    key=lambda p: p.get("order", 99),
)
app.callback(
    [Output(f"nav-{pagina['module'].rsplit('.', 1)[-1]}", "className") for pagina in _PAGINAS_NAV],
    Input("nav-location", "pathname"),
)(lambda caminho: ["ativo" if pagina["path"] == caminho else "" for pagina in _PAGINAS_NAV])


@app.callback(Output("app-shell", "className"), Input("nav-location", "pathname"))
def alternar_modo_assistente(caminho):
    return "app-shell app-shell-assistente" if caminho == "/assistente" else "app-shell"


@app.callback(Output("floating-assistant-link", "style"), Input("nav-location", "pathname"))
def exibir_atalho_assistente(caminho):
    return {"display": "none"} if caminho == "/assistente" else {}


@app.callback(
    Output("sidebar-nav", "className"),
    Output("mobile-nav-backdrop", "className"),
    Output("mobile-nav-toggle", "aria-expanded"),
    Output("mobile-nav-toggle", "aria-label"),
    Input("mobile-nav-toggle", "n_clicks"),
    Input("mobile-nav-backdrop", "n_clicks"),
    Input("nav-location", "pathname"),
    State("sidebar-nav", "className"),
    prevent_initial_call=True,
)
def alternar_menu_mobile(_abrir, _fechar, _caminho, classe_atual):
    aberto = "sidebar-open" in (classe_atual or "")
    if ctx.triggered_id == "mobile-nav-toggle":
        aberto = not aberto
    else:
        aberto = False
    return (
        "sidebar sidebar-open" if aberto else "sidebar",
        "mobile-nav-backdrop mobile-nav-backdrop-open" if aberto else "mobile-nav-backdrop",
        "true" if aberto else "false",
        "Fechar menu de navegação" if aberto else "Abrir menu de navegação",
    )


def _normalizar(texto):
    texto = unicodedata.normalize("NFKD", texto or "")
    return "".join(char for char in texto if not unicodedata.combining(char)).casefold().strip()


@app.callback(Output("global-search-results", "children"), Input("global-search", "value"))
def buscar_pagina(termo):
    consulta = _normalizar(termo)
    if not consulta:
        return []
    paginas = sorted(dash.page_registry.values(), key=lambda p: p.get("order", 99))
    encontrados = [pagina for pagina in paginas if consulta in _normalizar(pagina["name"])]
    if not encontrados:
        return html.Div("Nenhuma seção encontrada.", className="search-empty")
    return [
        dcc.Link(
            [html.Strong(pagina["name"]), html.Span(pagina.get("description", ""))],
            href=pagina["path"],
            className="search-result-link",
        )
        for pagina in encontrados
    ]


@app.callback(
    Output("access-stage", "data"),
    Output("login-notice", "children"),
    Output("login-notice", "className"),
    Output("login-user", "value"),
    Output("login-password", "value"),
    Output("intro-transition-timeout", "disabled"),
    Output("guide-state", "data", allow_duplicate=True),
    Input("intro-timeout", "n_intervals"),
    Input("intro-transition-timeout", "n_intervals"),
    Input("login-submit", "n_clicks"),
    Input("login-password", "n_submit"),
    Input("access-logout", "n_clicks"),
    State("access-stage", "data"),
    State("login-user", "value"),
    State("login-password", "value"),
    State("guide-completed", "data"),
    prevent_initial_call=True,
)
def controlar_acesso(_timer, _transicao, _entrar, _enter, _sair, stage, usuario, senha, guia_concluido):
    acionado = ctx.triggered_id
    if acionado == "intro-timeout" and stage == "intro":
        return "transition", "", "login-notice", no_update, no_update, False, no_update
    if acionado == "intro-transition-timeout" and stage == "transition":
        return "login", "", "login-notice", no_update, no_update, True, no_update
    if acionado == "access-logout":
        return "login", "", "login-notice", "", "", True, {"active": False, "index": 0, "mode": "all"}
    if acionado in {"login-submit", "login-password"}:
        if usuario == "admin" and senha == "BIINAR":
            # A entrada abre o painel sem sobrepor o conteúdo. O guia permanece
            # disponível sob demanda pelos botões “Guia” e “?” da interface.
            return "app", "", "login-notice", usuario, "", True, no_update
        return "login", "Usuário ou senha incorretos.", "login-notice login-notice-error", no_update, "", True, no_update
    return (no_update,) * 7


@app.callback(
    Output("access-intro", "style"),
    Output("access-login", "style"),
    Output("app-shell", "style"),
    Input("access-stage", "data"),
)
def alternar_tela(stage):
    if stage == "app":
        return {"display": "none"}, {"display": "none"}, {}
    if stage == "transition":
        return {"display": "grid", "zIndex": 1001, "animation": "intro-fade-out 750ms ease forwards"}, {"display": "grid", "animation": "login-surface-in 750ms ease forwards"}, {"display": "none"}
    if stage == "login":
        return {"display": "none"}, {"display": "grid"}, {"display": "none"}
    return {"display": "grid"}, {"display": "none"}, {"display": "none"}


app.clientside_callback(
    """function(n) {
        return !!(window.matchMedia && window.matchMedia(
            '(prefers-reduced-motion: reduce)'
        ).matches);
    }""",
    Output("motion-preference", "data"),
    Input("motion-preference-check", "n_intervals"),
)

app.clientside_callback(
    """function(n, apelido) {
        if (!n) return "";
        if (!apelido || !apelido.trim()) return "Digite um apelido fictício para testar o cadastro.";
        return "Cadastro demonstrativo concluído nesta tela. Nenhum perfil ou dado foi enviado ou salvo.";
    }""",
    Output("demo-register-feedback", "children"),
    Input("demo-register", "n_clicks"),
    State("demo-profile-name", "value"),
    prevent_initial_call=True,
)

app.clientside_callback(
    """function(n, email) {
        if (!n) return "";
        if (!email || !email.trim()) return "Informe um endereço fictício para ver a mensagem de exemplo.";
        return "Solicitação simulada. Nenhum e-mail foi enviado e a senha continua sendo a credencial demonstrativa exibida acima.";
    }""",
    Output("demo-recovery-feedback", "children"),
    Input("demo-recovery", "n_clicks"),
    State("demo-recovery-email", "value"),
    prevent_initial_call=True,
)


@app.callback(
    Output("guide-state", "data"),
    Output("guide-completed", "data"),
    Input("guide-all-button", "n_clicks"),
    Input("guide-page-button", "n_clicks"),
    # O botão do assistente só existe enquanto a página dinâmica /assistente está montada.
    # Sem allow_optional, o Dash aborta também os cliques em Próximo/Fechar nas outras páginas.
    Input("guide-page-button-assistant", "n_clicks", allow_optional=True),
    Input("guide-prev", "n_clicks"),
    Input("guide-next", "n_clicks"),
    Input("guide-close", "n_clicks"),
    State("guide-state", "data"),
    State("guide-completed", "data"),
    State("nav-location", "pathname"),
)
def controlar_guia(_guia_completo, _guia_pagina, _guia_assistente, _anterior, _proximo, _fechar, estado, concluido, caminho):
    estado = dict(estado or {})
    ativo = bool(estado.get("active"))
    indice = max(0, min(int(estado.get("index", 0)), len(PASSOS_GUIA) - 1))
    modo = estado.get("mode", "all")
    acionado = ctx.triggered_id

    # Em páginas multipágina, o botão contextual do Assistente é montado após
    # o carregamento inicial. O Dash pode disparar o callback nesse momento com
    # n_clicks=0; isso não é uma solicitação do usuário para abrir o guia.
    if acionado == "guide-page-button-assistant" and not _guia_assistente:
        return no_update, no_update

    if acionado == "guide-all-button" and not _guia_completo:
        return no_update, no_update

    if acionado == "guide-all-button":
        return {"active": True, "index": 0, "mode": "all", "return_path": caminho or "/"}, no_update

    if acionado == "guide-page-button" and not _guia_pagina:
        return no_update, no_update

    if acionado in {"guide-page-button", "guide-page-button-assistant"}:
        indice = indice_da_pagina(caminho or "/")
        return {"active": True, "index": indice, "mode": "page"}, no_update

    if acionado == "guide-close":
        return {**estado, "active": False}, True

    if not ativo or acionado not in {"guide-prev", "guide-next"}:
        return no_update, no_update

    indices_pagina = [i for i, passo in enumerate(PASSOS_GUIA) if passo["pagina"] == PASSOS_GUIA[indice]["pagina"]]
    if modo == "page":
        posicao = indices_pagina.index(indice)
        if acionado == "guide-prev":
            novo_indice = indices_pagina[max(0, posicao - 1)]
            return {**estado, "index": novo_indice}, no_update
        if posicao + 1 >= len(indices_pagina):
            return {**estado, "active": False}, True
        novo_indice = indices_pagina[posicao + 1]
        return {**estado, "index": novo_indice}, no_update

    if acionado == "guide-prev":
        novo_indice = max(0, indice - 1)
        return {**estado, "index": novo_indice}, no_update
    if indice + 1 >= len(PASSOS_GUIA):
        return {**estado, "active": False}, True
    novo_indice = indice + 1
    return {**estado, "index": novo_indice}, no_update


@app.callback(
    # O router multipágina do Dash escuta `_pages_location`. Atualizar apenas a
    # localização auxiliar mudava a URL, mas mantinha o conteúdo da página anterior.
    Output("_pages_location", "pathname"),
    Input("guide-state", "data"),
    State("_pages_location", "pathname"),
)
def navegar_pelo_guia(estado, caminho):
    if not (estado or {}).get("active"):
        retorno = (estado or {}).get("return_path")
        return retorno if retorno and retorno != caminho else no_update
    indice = max(0, min(int(estado.get("index", 0)), len(PASSOS_GUIA) - 1))
    destino = PASSOS_GUIA[indice]["pagina"]
    return destino if destino != caminho else no_update


@app.callback(
    Output("guide-overlay", "className"),
    Output("guide-overlay", "style"),
    Output("guide-overlay", "aria-hidden"),
    Output("guide-focus-label", "children"),
    Output("guide-progress-bar", "style"),
    Output("guide-step-counter", "children"),
    Output("guide-avatar", "src"),
    Output("guide-avatar", "alt"),
    Output("guide-speaker", "children"),
    Output("guide-title", "children"),
    Output("guide-text", "children"),
    Output("guide-points", "children"),
    Output("guide-prev", "disabled"),
    Output("guide-next", "children"),
    Output("guide-focus-target", "data"),
    Input("guide-state", "data"),
)
def exibir_passo_guia(estado):
    estado = estado or {}
    if not estado.get("active"):
        return "guide-overlay", {"display": "none"}, "true", "", {"width": "0%"}, "", "", "", "", "", "", [], True, "Próximo", ""

    indice = max(0, min(int(estado.get("index", 0)), len(PASSOS_GUIA) - 1))
    passo = PASSOS_GUIA[indice]
    if estado.get("mode") == "page":
        indices = [i for i, item in enumerate(PASSOS_GUIA) if item["pagina"] == passo["pagina"]]
        posicao = indices.index(indice)
        total, atual = len(indices), posicao + 1
        anterior_desativado = posicao == 0
        texto_proximo = "Concluir" if posicao + 1 == total else "Próximo"
    else:
        total, atual = len(PASSOS_GUIA), indice + 1
        anterior_desativado = indice == 0
        texto_proximo = "Concluir" if indice + 1 == len(PASSOS_GUIA) else "Próximo"

    progresso = max(1, round(atual / total * 100))
    return (
        "guide-overlay guide-overlay-open",
        {"display": "block"},
        "true",
        "Área destacada na tela" if passo["alvo"] else "Visão geral",
        {"width": f"{progresso}%"},
        f"PASSO {atual:02d} DE {total:02d}",
        f"/assets/media/avatars/{passo['avatar']}",
        f"Avatar de {passo['pessoa']}, especialista em {passo['area']}",
        f"{passo['pessoa']} · {passo['area']}",
        passo["titulo"],
        passo["texto"],
        [html.Li(ponto) for ponto in passo["pontos"]],
        anterior_desativado,
        texto_proximo,
        passo["alvo"] or "",
    )


app.clientside_callback(
    """function(alvo, estado) {
        const aberto = !!(estado && estado.active);
        const estavaAberto = window._finpalmasGuideWasOpen === true;
        const card = document.getElementById('guide-card');
        const titulo = document.getElementById('guide-title');
        document.querySelectorAll('.guide-spotlight').forEach(
            element => element.classList.remove('guide-spotlight')
        );

        if (aberto && !estavaAberto) {
            window._finpalmasGuideReturnFocus = document.activeElement;
            window.setTimeout(() => titulo && titulo.focus({preventScroll:true}), 80);
        } else if (!aberto && estavaAberto) {
            const trigger = window._finpalmasGuideReturnFocus;
            if (trigger && trigger.isConnected && typeof trigger.focus === 'function') {
                window.setTimeout(() => trigger.focus({preventScroll:true}), 80);
            }
        }
        window._finpalmasGuideWasOpen = aberto;

        if (window._finpalmasGuideEscape) {
            document.removeEventListener('keydown', window._finpalmasGuideEscape);
            window._finpalmasGuideEscape = null;
        }
        if (aberto) {
            window._finpalmasGuideEscape = event => {
                if (event.key === 'Escape') {
                    event.preventDefault();
                    const close = document.getElementById('guide-close');
                    if (close) close.click();
                }
            };
            document.addEventListener('keydown', window._finpalmasGuideEscape);
        }
        if (!aberto || !card) return '';

        const placeCard = target => {
            const margin = 16;
            const gap = 18;
            card.style.width = '';
            let width = card.offsetWidth;
            let height = card.offsetHeight;
            const viewportWidth = document.documentElement.clientWidth;
            const viewportHeight = window.visualViewport ? window.visualViewport.height : window.innerHeight;
            let left = Math.max(margin, viewportWidth - width - margin);
            let top = Math.max(margin, viewportHeight - height - margin);
            if (!target) {
                left = Math.max(margin, (viewportWidth - width) / 2);
                top = Math.max(margin, (viewportHeight - height) / 2);
            } else {
                const box = target.getBoundingClientRect();
                const leftRoom = box.left - gap - margin;
                const rightRoom = viewportWidth - box.right - gap - margin;
                const sideRoom = Math.max(leftRoom, rightRoom);
                if (sideRoom < width && sideRoom >= 340) {
                    card.style.width = sideRoom + 'px';
                    width = card.offsetWidth;
                    height = card.offsetHeight;
                }
                const options = [
                    {left: box.right + gap, top: Math.min(Math.max(margin, box.top), viewportHeight - height - margin), fits: box.right + gap + width <= viewportWidth - margin, space: viewportWidth - box.right - gap},
                    {left: box.left - width - gap, top: Math.min(Math.max(margin, box.top), viewportHeight - height - margin), fits: box.left - width - gap >= margin, space: box.left - gap},
                    {left: Math.min(Math.max(margin, box.left), viewportWidth - width - margin), top: box.bottom + gap, fits: box.bottom + gap + height <= viewportHeight - margin, space: viewportHeight - box.bottom - gap},
                    {left: Math.min(Math.max(margin, box.left), viewportWidth - width - margin), top: box.top - height - gap, fits: box.top - height - gap >= margin, space: box.top - gap}
                ];
                let choice = options.find(option => option.fits);
                if (!choice) choice = options.sort((a,b) => b.space - a.space)[0];
                left = choice.left;
                top = choice.top;
            }
            card.style.left = Math.max(margin, Math.min(left, viewportWidth - width - margin)) + 'px';
            card.style.top = Math.max(margin, Math.min(top, viewportHeight - height - margin)) + 'px';
        };

        card.style.visibility = 'hidden';
        let tentativas = 0;
        const destacar = () => {
            const element = document.getElementById(alvo);
            if (alvo && element) {
                element.classList.add('guide-spotlight');
                const semMovimento = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
                element.scrollIntoView({behavior: semMovimento ? 'auto' : 'smooth', block: 'center', inline: 'nearest'});
                window.setTimeout(() => {
                    placeCard(element);
                    card.style.visibility = 'visible';
                }, semMovimento ? 0 : 180);
            } else if (!alvo) {
                placeCard(null);
                card.style.visibility = 'visible';
            // Aguarda a renderização da rota antes de desistir do destaque.
            } else if (tentativas++ < 100) {
                window.setTimeout(destacar, 100);
            } else {
                placeCard(null);
                card.style.visibility = 'visible';
            }
        };
        window.setTimeout(destacar, 60);
        return alvo;
    }""",
    Output("guide-spotlight-state", "data"),
    Input("guide-focus-target", "data"),
    Input("guide-state", "data"),
)


def _porta_local_disponivel(porta):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as servidor_teste:
        try:
            servidor_teste.bind(("127.0.0.1", porta))
        except OSError:
            return False
    return True


if __name__ == "__main__":
    porta = next(
        (
            candidata
            for candidata in range(8050, 8150)
            if _porta_local_disponivel(candidata)
        ),
        None,
    )
    if porta is None:
        raise RuntimeError("Nenhuma porta local livre entre 8050 e 8149.")
    if porta != 8050:
        print(f"A porta 8050 está ocupada; FinPalmas será aberto em http://127.0.0.1:{porta}/")
    app.run(debug=False, use_reloader=False, host="127.0.0.1", port=porta)
