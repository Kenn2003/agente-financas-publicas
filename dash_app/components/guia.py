"""Conteúdo e estrutura do guia contextual do FinPalmas."""
from dash import dcc, html


PASSOS_GUIA = [
    {
        "pagina": "/",
        "alvo": None,
        "pessoa": "Karyne",
        "area": "Guia FinPalmas",
        "avatar": "receitas.webp",
        "titulo": "Bem-vinda ao FinPalmas",
        "texto": "Este roteiro acompanha você pelas áreas do sistema. Você pode avançar, voltar, sair e abrir novamente o guia completo pelo menu lateral.",
        "pontos": [
            "Os painéis usam bases tratadas localmente a partir de APIs e outras fontes públicas documentadas no projeto.",
            "A interface mostra os arquivos já preparados; ela não consulta as APIs em tempo real.",
            "A ajuda contextual em “?” explica somente a página aberta.",
        ],
    },
    {
        "pagina": "/",
        "alvo": "guide-visao-receita",
        "pessoa": "Karyne",
        "area": "Visão Executiva · Receitas",
        "avatar": "receitas.webp",
        "titulo": "Visão Executiva: receitas",
        "texto": "Comece pelos filtros de exercício e meses. Os cartões e o gráfico resumem os registros agregados disponíveis para esse período.",
        "pontos": [
            "Usa os mesmos códigos agregados da Visão Executiva; não projeta valores.",
            "O total é uma soma nominal dos registros disponíveis.",
            "A cobertura mostra em quantos meses existem registros; meses ausentes não são tratados como zero.",
            "A soma não representa conciliação oficial nem projeção.",
        ],
    },
    {
        "pagina": "/",
        "alvo": "guide-visao-despesas",
        "pessoa": "Kenneth",
        "area": "Visão Executiva · Despesas",
        "avatar": "despesas.webp",
        "titulo": "Visão Executiva: despesas",
        "texto": "A segunda seção resume empenho, liquidação e pagamento por exercício. Use o seletor para mudar o ano analisado.",
        "pontos": [
            "Cada cartão representa um estágio diferente da execução.",
            "Os números são somas da base disponível e não formam um saldo fiscal conciliado.",
            "Abra “Critérios de cálculo” quando precisar rever a definição das séries.",
        ],
    },
    {
        "pagina": "/receitas",
        "alvo": "rec-ano",
        "pessoa": "Karyne",
        "area": "Receitas",
        "avatar": "receitas.webp",
        "titulo": "Receitas por exercício",
        "texto": "Escolha o exercício em foco e, se desejar, um exercício de comparação. O gráfico e os indicadores acompanham esses filtros.",
        "pontos": [
            "A comparação usa somente meses presentes nos dois exercícios.",
            "Os valores são nominais e não têm ajuste inflacionário.",
            "A cobertura informa meses com registro; não confirma que a fonte oficial está completa.",
        ],
    },
    {
        "pagina": "/despesas",
        "alvo": "des-ano",
        "pessoa": "Kenneth",
        "area": "Despesas",
        "avatar": "despesas.webp",
        "titulo": "Despesas por exercício",
        "texto": "Selecione o exercício para atualizar os cartões e o gráfico de execução orçamentária.",
        "pontos": [
            "Empenhado, liquidado e pago são movimentos distintos; leia cada série separadamente.",
            "Valores negativos são preservados na soma e precisam ser conferidos na fonte.",
            "A série histórica não é misturada com a fonte independente de movimentações recentes.",
        ],
    },
    {
        "pagina": "/contratos",
        "alvo": "cl-ano",
        "pessoa": "Matheus",
        "area": "Contratos",
        "avatar": "contratos.webp",
        "titulo": "Contratos e Licitações",
        "texto": "O seletor de exercício atualiza os dois painéis: contratos originais e processos licitatórios.",
        "pontos": [
            "Aditivos e distratos não são somados ao valor original do contrato.",
            "Valores licitados não equivalem a despesas pagas.",
            "Diferenças entre estimativa e homologação são sinais para conferir documentos, não prova de irregularidade.",
        ],
    },
    {
        "pagina": "/auditoria",
        "alvo": "aud-ano",
        "pessoa": "Arthur",
        "area": "Licitações · Auditoria",
        "avatar": "licitacoes.webp",
        "titulo": "Auditoria do Agente",
        "texto": "Escolha o exercício para consultar sinais agregados de qualidade em despesas, contratos e licitações.",
        "pontos": [
            "Os alertas indicam o que pode precisar de conferência documental.",
            "Um alerta, por si só, não demonstra fraude, sobrepreço ou irregularidade.",
            "A página não exibe linhas nem identificadores individuais.",
        ],
    },
    {
        "pagina": "/mapa",
        "alvo": "map-theme",
        "pessoa": "Arthur",
        "area": "Inteligência Territorial",
        "avatar": "licitacoes.webp",
        "titulo": "Mapa Territorial",
        "texto": "Use o seletor de tema e clique em um setor censitário para atualizar o painel de detalhes.",
        "pontos": [
            "A malha contém 733 setores do Censo 2022; rendimento está disponível em 660 deles.",
            "Rendimento é mediano e nominal para pessoas responsáveis com rendimento; não é renda per capita nem dado individual.",
            "Áreas sem dado continuam identificadas como “Sem dado”.",
        ],
    },
    {
        "pagina": "/divida-ativa",
        "alvo": "div-kpis",
        "pessoa": "Rafael",
        "area": "Dívida Ativa · Resumo agregado",
        "avatar": "divida-ativa.webp",
        "titulo": "Dívida Ativa: retrato agregado",
        "texto": "Os cartões resumem registros, valor registrado, mediana por registro e período de inscrição. O seletor controla o ano dos gráficos.",
        "pontos": [
            "A unidade é um registro de dívida, não uma pessoa ou um contribuinte distinto.",
            "O valor registrado pode não refletir pagamentos, parcelamentos ou baixas posteriores.",
            "Nenhuma linha individual é apresentada nesta página.",
        ],
    },
    {
        "pagina": "/divida-ativa",
        "alvo": "div-mensal",
        "pessoa": "Rafael",
        "area": "Dívida Ativa · Distribuições",
        "avatar": "divida-ativa.webp",
        "titulo": "Leia os gráficos agregados",
        "texto": "O primeiro gráfico agrupa valores por mês de inscrição. O segundo mostra faixas de valor por registro.",
        "pontos": [
            "A concentração descreve participação no valor registrado da base disponível.",
            "Coincidência de valor e data não comprova duplicidade.",
            "Estes gráficos descrevem registros; não identificam contribuintes.",
        ],
    },
    {
        "pagina": "/divida-ativa",
        "alvo": "div-ml-valor",
        "pessoa": "Rafael",
        "area": "Dívida Ativa · Laboratório",
        "avatar": "divida-ativa.webp",
        "titulo": "Simulador hipotético",
        "texto": "Informe um valor e uma data hipotéticos e clique em “Executar demonstração”. O indicador de carregamento aparece enquanto os cálculos são processados.",
        "pontos": [
            "O simulador recebe somente os valores digitados; não usa uma inscrição da base.",
            "Os modelos reproduzem alvos sintéticos e não medem inadimplência ou recuperação observadas.",
            "Os resultados não devem orientar cobrança, atendimento ou decisão sobre pessoas.",
        ],
    },
    {
        "pagina": "/divida-ativa",
        "alvo": "div-diagnosticos",
        "pessoa": "Rafael",
        "area": "Dívida Ativa · Diagnósticos",
        "avatar": "divida-ativa.webp",
        "titulo": "Diagnósticos e proteção",
        "texto": "Os diagnósticos técnicos ficam recolhidos para reduzir a poluição visual. Abra essa área se precisar consultar métricas e matrizes experimentais.",
        "pontos": [
            "Métricas e curvas se referem aos rótulos sintéticos do experimento.",
            "A proteção ao IPTU Social permanece visível e conservadora quando não há validação administrativa.",
            "A interface não autoriza cobrança individualizada.",
        ],
    },
    {
        "pagina": "/governanca",
        "alvo": "guide-governanca",
        "pessoa": "Rafael",
        "area": "Governança",
        "avatar": "divida-ativa.webp",
        "titulo": "Governança e revisão humana",
        "texto": "Esta página reúne as barreiras e limites que se aplicam ao uso dos modelos e aos fluxos relacionados ao IPTU Social.",
        "pontos": [
            "Informação ausente ou não verificada mantém o estado em revisão humana.",
            "Uma verificação negativa não autoriza cobrança; controles adicionais continuam necessários.",
            "A interface não concede nem revoga benefício.",
        ],
    },
    {
        "pagina": "/dados",
        "alvo": "guide-fontes-dados",
        "pessoa": "Matheus",
        "area": "Fontes e documentação",
        "avatar": "contratos.webp",
        "titulo": "Dados e documentação",
        "texto": "O inventário informa quais caminhos de arquivo estão presentes nesta cópia local e onde consultar metodologia e limites.",
        "pontos": [
            "A presença de um arquivo não confirma atualização, completude, autenticidade ou autorização de uso.",
            "O dashboard não consulta as fontes oficiais ao abrir a página.",
            "Consulte a metodologia antes de interpretar mapas ou resultados experimentais.",
        ],
    },
    {
        "pagina": "/assistente",
        "alvo": "assist-pergunta",
        "pessoa": "Karyne",
        "area": "Assistente FinPalmas",
        "avatar": "receitas.webp",
        "titulo": "Assistente por agentes",
        "texto": "Digite uma pergunta agregada. O orquestrador encaminha a consulta aos especialistas e identifica quais agentes responderam.",
        "pontos": [
            "Os cinco especialistas cobrem receitas, despesas, licitações, contratos e dívida ativa.",
            "Não inclua nomes, CPFs, CNPJs, matrículas ou pedidos individualizados.",
            "Confirme os valores em fontes oficiais; a resposta é exploratória.",
        ],
    },
]


def indice_da_pagina(caminho):
    return next(
        (
            indice
            for indice, passo in enumerate(PASSOS_GUIA)
            if passo["pagina"] == caminho and passo["alvo"] is not None
        ),
        0,
    )


def layout_guia():
    return html.Div(
        [
            html.Div(
                id="guide-overlay",
                className="guide-overlay",
                **{"aria-hidden": "true"},
            ),
            html.Section(
                [
                    html.Div(
                        [
                            html.Div(
                                html.Div(id="guide-progress-bar", className="guide-progress-bar"),
                                className="guide-progress-track",
                                **{"aria-hidden": "true"},
                            ),
                            html.Span(id="guide-step-counter", className="guide-step-counter"),
                        ],
                        className="guide-progress-row",
                    ),
                    html.Div(id="guide-focus-label", className="guide-focus-label"),
                    html.Div(
                        [
                            html.Img(id="guide-avatar", className="guide-avatar", alt=""),
                            html.Div(
                                [
                                    html.Div(id="guide-speaker", className="guide-speaker"),
                            html.H2(id="guide-title", className="guide-title", tabIndex=-1),
                                ],
                                className="guide-heading-copy",
                            ),
                        ],
                        className="guide-heading",
                    ),
                    html.Div(
                        [
                            html.P(id="guide-text", className="guide-text"),
                            html.Ul(id="guide-points", className="guide-points"),
                        ],
                        className="guide-body",
                    ),
                    html.Div(
                        [
                            html.Button("Fechar guia", id="guide-close", n_clicks=0, type="button", className="guide-close"),
                            html.Div(
                                [
                                    html.Button("Anterior", id="guide-prev", n_clicks=0, type="button", className="guide-previous"),
                                    html.Button("Próximo", id="guide-next", n_clicks=0, type="button", className="guide-next"),
                                ],
                                className="guide-controls-right",
                            ),
                        ],
                        className="guide-footer",
                    ),
                ],
                id="guide-card",
                className="guide-card",
                role="dialog",
                **{
                    "aria-modal": "false",
                    "aria-live": "polite",
                    "aria-labelledby": "guide-title",
                    "aria-describedby": "guide-text",
                    "tabIndex": -1,
                },
            )
        ],
        className="guide-layer",
    )


def estados_guia():
    return [
        dcc.Store(id="guide-state", storage_type="session", data={"active": False, "index": 0, "mode": "all"}),
        # O guia reaparece na próxima sessão; não fica escondido por uma conclusão antiga.
        dcc.Store(id="guide-completed", storage_type="session", data=False),
        dcc.Store(id="guide-focus-target", data=""),
        dcc.Store(id="guide-spotlight-state", data=None),
    ]
