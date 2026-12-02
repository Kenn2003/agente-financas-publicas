"""Página protegida: somente demonstrações hipotéticas e dados sintéticos."""
import dash
from datetime import timedelta
from dash import Input, Output, State, callback, dcc, html
import plotly.graph_objects as go

from dash_app.components.base import cabecalho, painel
from dash_app.components.graficos import (
    ANIMATION_OPTIONS,
    CORES_GRAFICO as C,
    aplicar_layout,
    figura_vazia,
)
from dash_app.services.divida_ativa_ml import (
    curvas_sensibilidade,
    informacoes_modelos,
    simular,
)


dash.register_page(__name__, path="/divida-ativa", name="Dívida Ativa", order=4)


def _figura_sensibilidade(dados, eixo):
    if eixo == "valor":
        x = dados["valores"]
        eixo_x = "Valor hipotético informado (R$)"
    else:
        x = dados["idades"]
        eixo_x = "Idade hipotética (dias)"

    fig = go.Figure()
    fig.add_scatter(
        x=x,
        y=dados["modelos"]["formula_sintetica"],
        name="Fórmula sintética · score A",
        mode="lines+markers",
        line={"color": C["acento"], "width": 2.5},
        hovertemplate="%{x}<br>Score A: %{y:.1%}<extra></extra>",
    )
    fig.add_scatter(
        x=x,
        y=dados["recuperabilidade"]["score_sintetico"],
        name="Fórmula sintética · score B",
        mode="lines+markers",
        line={"color": C["secundario"], "width": 2, "dash": "dash"},
        hovertemplate="%{x}<br>Score B: %{y:.1%}<extra></extra>",
    )
    aplicar_layout(fig, altura=330, legenda={"orientation": "h", "y": 1.16, "x": 0})
    fig.update_layout(
        margin={"l": 52, "r": 16, "t": 30, "b": 48},
        yaxis={"title": "Score sintético", "range": [0, 1], "tickformat": ".0%"},
        xaxis={"title": eixo_x, "type": "log" if eixo == "valor" else "linear"},
    )
    if eixo == "valor":
        indices = sorted({round((len(x) - 1) * fracao / 4) for fracao in range(5)})
        tickvals = [x[indice] for indice in indices]
        ticktext = [
            f"R$ {valor / 1_000:,.0f} mil".replace(",", ".")
            if valor >= 1_000
            else f"R$ {valor:,.0f}".replace(",", ".")
            for valor in tickvals
        ]
        fig.update_xaxes(tickvals=tickvals, ticktext=ticktext)
    return fig


def layout():
    referencia = informacoes_modelos()["data_referencia"]
    data_demo = (referencia - timedelta(days=365)).isoformat()
    return html.Div([
        cabecalho(
            "Dívida Ativa",
            "Simule cenários fictícios com fórmulas transparentes; esta página não consulta inscrições fiscais.",
        ),
        html.Div([
            html.Span("ÚNICA FUNÇÃO DISPONÍVEL", className="exec-badge"),
            html.P(
                "A base de dívida ativa contém registros fiscais individuais e não está conectada ao site. "
                "Use apenas valores e datas fictícios: os resultados são fórmulas sintéticas, não previsões "
                "de inadimplência, recuperação ou elegibilidade.",
            ),
        ], className="page-status page-state-warning", role="status"),
        painel(
            "Simulador hipotético",
            "Informe um valor e uma data fictícios para calcular dois scores sintéticos e ver como variam com cada entrada.",
            html.Div([
                html.Div([
                    html.Div([
                        html.Label("Valor hipotético (R$)", htmlFor="div-ml-valor"),
                        dcc.Input(
                            id="div-ml-valor",
                            type="text",
                            value="10000",
                            debounce=True,
                            className="ml-input",
                        ),
                    ], className="ml-field"),
                    html.Div([
                        html.Label("Data hipotética de inscrição", htmlFor="div-ml-data"),
                        dcc.DatePickerSingle(
                            id="div-ml-data",
                            date=data_demo,
                            min_date_allowed="1900-01-01",
                            max_date_allowed=referencia.isoformat(),
                            display_format="DD/MM/YYYY",
                            className="ml-date-picker",
                            clearable=False,
                        ),
                    ], className="ml-field"),
                    html.Button(
                        "Executar demonstração",
                        id="div-ml-executar",
                        n_clicks=0,
                        className="page-button",
                        type="button",
                    ),
                ], className="ml-simulator-controls"),
                dcc.Loading(
                    html.Div(
                        "Informe um cenário hipotético para ver os scores e as curvas.",
                        id="div-ml-resultado",
                        className="ml-simulator-result",
                        role="status",
                        **{"aria-live": "polite"},
                    ),
                    id="div-ml-loading",
                    type="circle",
                    color="#B8E90B",
                ),
                html.Div([
                    dcc.Graph(
                        id="div-ml-sensibilidade-valor",
                        figure=figura_vazia("Execute a demonstração para ver a sensibilidade ao valor", altura=330),
                        config={"displayModeBar": False, "responsive": True},
                    ),
                    dcc.Graph(
                        id="div-ml-sensibilidade-idade",
                        figure=figura_vazia("Execute a demonstração para ver a sensibilidade à data", altura=330),
                        config={"displayModeBar": False, "responsive": True},
                    ),
                ], className="ml-sensitivity-grid", id="guide-divida-curvas"),
                html.P(
                    "Os dados digitados ficam nesta demonstração local, não são armazenados nem enviados a um serviço de IA.",
                    className="ml-result-footnote",
                ),
            ], className="ml-simulator"),
            component_id="guide-divida-simulador",
        ),
    ], className="exec-dashboard page-dashboard divida-dashboard")


@callback(
    Output("div-ml-resultado", "children"),
    Output("div-ml-sensibilidade-valor", "figure"),
    Output("div-ml-sensibilidade-idade", "figure"),
    Input("div-ml-executar", "n_clicks"),
    State("div-ml-valor", "value"),
    State("div-ml-data", "date"),
    prevent_initial_call=True,
)
def executar_demonstracao_modelos(n_clicks, valor, data_inscricao):
    if not n_clicks:
        return "Informe um cenário hipotético para ver os scores e as curvas.", figura_vazia("Aguardando cenário"), figura_vazia("Aguardando cenário")
    try:
        resultado = simular(valor, data_inscricao)
        curvas = curvas_sensibilidade(valor, data_inscricao)
    except (TypeError, ValueError, OverflowError) as erro:
        mensagem = html.Div(str(erro), className="ml-result-error", role="alert")
        return mensagem, figura_vazia("Entrada inválida"), figura_vazia("Entrada inválida")
    except Exception:
        mensagem = html.Div("Não foi possível calcular este cenário hipotético.", className="ml-result-error", role="alert")
        return mensagem, figura_vazia("Cálculo indisponível"), figura_vazia("Cálculo indisponível")

    cards = html.Div([
        html.Div([
            html.Span("SCORE SINTÉTICO A", className="ml-result-label"),
            html.Strong(f"{resultado['score_inadimplencia_sintetico']:.1%}", className="ml-result-value"),
            html.P("Fórmula ilustrativa; não representa inadimplência observada.", className="ml-result-caption"),
        ], className="ml-result-card"),
        html.Div([
            html.Span("SCORE SINTÉTICO B", className="ml-result-label"),
            html.Strong(f"{resultado['score_recuperabilidade_sintetico']:.1%}", className="ml-result-value"),
            html.P("Fórmula ilustrativa; não representa recuperação observada.", className="ml-result-caption"),
        ], className="ml-result-card"),
        html.Div([
            html.Span("ENTRADA SIMULADA", className="ml-result-label"),
            html.Strong(
                f"R$ {resultado['valor_hipotetico']:,.2f}".replace(",", "X").replace(".", ",").replace("X", "."),
                className="ml-result-value",
            ),
            html.P(
                f"Inscrição hipotética em {resultado['data_hipotetica']:%d/%m/%Y} · "
                f"{resultado['idade_dias']:,} dias até a referência".replace(",", "."),
                className="ml-result-caption",
            ),
        ], className="ml-result-card"),
        html.P(
            "Cenário hipotético · referência fixa "
            f"{resultado['data_referencia']:%d/%m/%Y}. Nenhum registro real foi consultado.",
            className="ml-result-footnote",
        ),
    ], className="ml-results-grid")
    return (
        cards,
        _figura_sensibilidade(curvas["valor"], "valor"),
        _figura_sensibilidade(curvas["idade"], "idade"),
    )
