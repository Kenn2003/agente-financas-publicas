"""Visão agregada de contratos e licitações."""
import dash
from dash import Input, Output, callback, dcc, html
import plotly.graph_objects as go

from dash_app.components.base import cabecalho, kpi, nota, painel, rodape
from dash_app.components.graficos import ANIMATION_OPTIONS, CORES_GRAFICO as C, aplicar_layout, figura_vazia


dash.register_page(__name__, path="/contratos", name="Contratos e Licitações", order=5)


def _anos():
    anos = set()
    try:
        from src.agents.contratos.loader import carregar_contratos
        anos.update(int(a) for a in carregar_contratos().ano.dropna().unique())
    except Exception:
        pass
    try:
        from src.agents.licitacoes.loader import carregar_licitacoes
        anos.update(int(a) for a in carregar_licitacoes().ano.dropna().unique())
    except Exception:
        pass
    ordenados = sorted(anos)
    return [{"label": str(a), "value": a} for a in ordenados], ordenados


def layout():
    opcoes, anos = _anos()
    ano = anos[-1] if anos else None
    return html.Div([
        cabecalho("Contratos e Licitações", "Leia contratos originais e processos de compra em painéis separados, com valores e critérios explícitos."),
        html.Div([html.Span("LEITURA AGREGADA", className="exec-badge"), html.Span("Alertas são triagem cadastral e não conclusão de irregularidade." )], className="exec-status"),
        html.Div([
            html.Div([html.Label("Exercício", htmlFor="cl-ano"), dcc.Dropdown(id="cl-ano", options=opcoes, value=ano, clearable=False, placeholder="Sem base disponível")], className="exec-filter"),
            html.Span("O exercício selecionado atualiza os dois painéis abaixo.", className="contract-filter-hint"),
        ], className="exec-filters contract-filter-bar"),
        painel("Contratos originais", "Contagem, valor original e situação contratual. Aditivos e distratos não são somados ao valor do instrumento original.", html.Div([
            html.Div(id="cl-contratos-kpis", className="exec-kpi-grid exec-kpi-grid-3 contract-kpi-grid"),
            html.Div([
                dcc.Graph(id="cl-contratos-grafico", figure=figura_vazia("Aguardando base"), animate=True, animation_options=ANIMATION_OPTIONS, config={"displayModeBar": False, "responsive": True}, className="contract-status-chart"),
                html.Div(id="cl-contratos-aviso", className="exec-inline-note contract-panel-note"),
            ], className="contract-visual-block"),
        ], className="contract-analysis-panel"), component_id="cl-contratos-section"),
        painel("Licitações", "Volume de processos e comparação dos valores estimados e homologados por modalidade.", html.Div([
            html.Div(id="cl-licitacoes-kpis", className="exec-kpi-grid exec-kpi-grid-4 contract-kpi-grid"),
            dcc.Graph(id="cl-licitacoes-grafico", figure=figura_vazia("Aguardando base"), animate=True, animation_options=ANIMATION_OPTIONS, config={"displayModeBar": False, "responsive": True}, className="contract-modality-chart"),
            html.Div(id="cl-licitacoes-aviso", className="exec-inline-note contract-panel-note"),
        ], className="contract-analysis-panel"), component_id="cl-licitacoes-section"),
        painel("Critérios de leitura", "Valores registrados não equivalem a execução financeira.", html.Div([
            html.Div([html.Strong("Contratos"), html.P("O total de valor representa os registros originais. Aditivos não foram somados ao contrato e as somas não representam pagamento." )], className="page-explainer"),
            html.Div([html.Strong("Licitações"), html.P("Diferenças entre estimativa e homologação exigem análise documental; não são prova de sobrepreço ou economia." )], className="page-explainer"),
        ], className="page-explainer-grid")),
        nota("A interface omite contratados, descrições, chaves e linhas individuais, mesmo quando as ferramentas internas conseguem consultá-las."),
        rodape("Bases locais atuais esperadas: atual_contratos.csv e atual_licitacoes.csv. Se não estiverem nesta cópia, os painéis informam a indisponibilidade sem estimar valores."),
    ], className="exec-dashboard page-dashboard contratos-dashboard")


def _brl(v):
    if v is None or v != v:
        return "—"
    return f"R$ {float(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _brl_compacto(v):
    if v is None or v != v:
        return "—"
    valor = float(v)
    absoluto = abs(valor)
    if absoluto >= 1_000_000_000:
        return f"R$ {valor / 1_000_000_000:.2f} bi".replace(".", ",")
    if absoluto >= 1_000_000:
        return f"R$ {valor / 1_000_000:.2f} mi".replace(".", ",")
    if absoluto >= 1_000:
        return f"R$ {valor / 1_000:.1f} mil".replace(".", ",")
    return _brl(valor)


def _donut(rotulos, valores):
    fig = go.Figure(go.Pie(labels=rotulos, values=valores, hole=.72, sort=False,
        marker={"colors": [C["acento"], C["secundario"], "#424B42"], "line": {"color": "#171A17", "width": 2}},
        textinfo="none", hovertemplate="%{label}<br>%{value:,}<extra></extra>"))
    aplicar_layout(fig, altura=340, legenda={"orientation": "h", "y": -.12, "x": .08})
    fig.update_layout(showlegend=True)
    return fig


def _barras_modalidades(modalidades):
    fig = go.Figure()
    rotulos = [m.get("modalidade") or "Não informada" for m in modalidades]
    rotulos_visiveis = [
        nome if len(nome) <= 31 else nome[:28].rstrip() + "…"
        for nome in rotulos
    ]
    for chave, nome, cor in [("valor_estimado", "Estimado", C["secundario"]), ("valor_homologado", "Homologado", C["acento"])]:
        fig.add_trace(go.Bar(y=rotulos_visiveis, customdata=rotulos, x=[m.get(chave) for m in modalidades], orientation="h", name=nome, marker_color=cor,
            hovertemplate="%{customdata}<br>R$ %{x:,.2f}<extra>" + nome + "</extra>"))
    altura = max(340, min(760, len(modalidades) * 42 + 115))
    aplicar_layout(fig, altura=altura, legenda={"orientation": "h", "y": 1.08, "x": 0})
    fig.update_layout(
        barmode="group",
        margin={"l": 175, "r": 20, "t": 54, "b": 48},
        xaxis={"tickprefix": "R$ ", "tickformat": "~s", "automargin": True},
        yaxis={"autorange": "reversed", "automargin": True},
    )
    return fig


@callback(Output("cl-contratos-kpis", "children"), Output("cl-contratos-grafico", "figure"), Output("cl-contratos-aviso", "children"), Output("cl-licitacoes-kpis", "children"), Output("cl-licitacoes-grafico", "figure"), Output("cl-licitacoes-aviso", "children"), Input("cl-ano", "value"))
def atualizar(ano):
    cards_c, fig_c, aviso_c = [], figura_vazia("Base de contratos indisponível"), ""
    cards_l, fig_l, aviso_l = [], figura_vazia("Base de licitações indisponível"), ""
    try:
        from src.agents.contratos.tools import resumir_contratos
        from src.agents.contratos.auditoria import analisar_aditivos, auditar_contratos
        resumo = resumir_contratos(int(ano))
        aditivos = analisar_aditivos(int(ano))
        auditoria = auditar_contratos(int(ano), limite=1)
        valor_original = resumo["valor_total_original"]
        cards_c = [
            kpi("Contratos originais", f"{resumo['total_contratos']:,}".replace(",", "."), "Instrumentos originais"),
            kpi("Valor original", _brl_compacto(valor_original), f"Soma integral: {_brl(valor_original)}"),
            kpi("Sem valor", f"{resumo['contratos_sem_valor']:,}".replace(",", "."), "Registros sem valor informado"),
        ]
        fig_c = _donut(["Em vigor", "Encerrados", "Outras situações"], [resumo["contratos_em_vigor"], resumo["contratos_encerrados"], max(0, resumo["total_contratos"]-resumo["contratos_em_vigor"]-resumo["contratos_encerrados"])])
        aviso_c = f"{aditivos['total_aditivos']} aditivos registrados em contratos originais do exercício; {auditoria['total_registros_com_alerta']} registro(s) com alerta cadastral preliminar. {auditoria['observacao']}"
    except Exception as erro:
        aviso_c = f"Base de contratos indisponível ou inválida ({type(erro).__name__}). Confira Dados e Documentação."
        cards_c = [kpi("Contratos originais", "—"), kpi("Valor original", "—"), kpi("Sem valor", "—")]

    try:
        from src.agents.licitacoes.tools import resumir_licitacoes, comparar_modalidades
        from src.agents.licitacoes.auditoria import auditar_valores_licitacoes
        resumo = resumir_licitacoes(int(ano))
        if resumo.get("status") == "sem_dados":
            raise FileNotFoundError("Sem registros para o exercício")
        modalidades = comparar_modalidades(int(ano))["modalidades"]
        auditoria = auditar_valores_licitacoes(int(ano), limite=1)
        cards_l = [
            kpi("Processos", f"{resumo['quantidade']:,}".replace(",", "."), "No exercício selecionado"),
            kpi("Homologados", f"{resumo['homologadas']:,}".replace(",", "."), "Processos com homologação"),
            kpi("Estimado", _brl_compacto(resumo["valor_estimado"]), f"Soma integral: {_brl(resumo['valor_estimado'])}"),
            kpi("Homologado", _brl_compacto(resumo["valor_homologado"]), f"Soma integral: {_brl(resumo['valor_homologado'])}"),
        ]
        fig_l = _barras_modalidades(modalidades) if modalidades else figura_vazia("Sem modalidades para este exercício")
        aviso_l = f"Estimado: {_brl(resumo['valor_estimado'])} · homologado: {_brl(resumo['valor_homologado'])}. {auditoria.get('licitacoes_com_alertas', 0)} diferença(s) estimado/homologado sinalizada(s); não constituem prova de irregularidade."
    except Exception as erro:
        aviso_l = f"Base de licitações indisponível ou sem registros neste exercício ({type(erro).__name__}). Confira Dados e Documentação."
        cards_l = [kpi("Processos", "—"), kpi("Homologados", "—"), kpi("Sem valor homologado", "—")]
    if ano is None:
        aviso_c = aviso_l = "Nenhum exercício disponível nas bases locais."
    return cards_c, fig_c, aviso_c, cards_l, fig_l, aviso_l


@callback(Output("cl-contratos-grafico", "animate"), Input("motion-preference", "data"))
def movimento_contratos(reduzido):
    return not bool(reduzido)


@callback(Output("cl-licitacoes-grafico", "animate"), Input("motion-preference", "data"))
def movimento_licitacoes(reduzido):
    return not bool(reduzido)
