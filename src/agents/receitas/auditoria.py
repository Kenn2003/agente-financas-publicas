from collections import Counter
import json

import pandas as pd

from .tools import ARQUIVO, CODIGOS_TOTAL


VERSAO = "1.1.0"
FONTE = "receitas_recentes.csv"
TOLERANCIA = 0.05

CHAVE = [
    "ano",
    "mes",
    "orgao",
    "codigo",
    "codigo_original"
]

CHAVE_SIMPLIFICADA = [
    "ano",
    "mes",
    "orgao",
    "codigo"
]

CHAVE_SERIE = [
    "ano",
    "orgao",
    "codigo",
    "codigo_original"
]

COLUNAS = CHAVE + [
    "descricao",
    "valor_arrecado_mes",
    "valor_arrecado_periodo"
]


def _serializar(valor):

    if pd.isna(valor):
        return None

    if hasattr(valor, "item"):
        return valor.item()

    return valor


def _registros(df, colunas):

    return [
        {
            campo: _serializar(valor)
            for campo, valor in linha.items()
        }
        for linha in df[colunas].to_dict("records")
    ]


def _soma(serie):

    valor = serie.sum(min_count=1)

    if pd.isna(valor):
        return None

    return round(float(valor), 2)


def _preparar_base(df):

    ausentes = set(COLUNAS) - set(df.columns)

    if ausentes:
        raise ValueError(
            f"Colunas ausentes: {sorted(ausentes)}"
        )

    dados = df[COLUNAS].copy()

    for coluna in ["codigo", "codigo_original"]:

        dados[coluna] = (
            dados[coluna]
            .astype("string")
            .str.strip()
            .replace("", pd.NA)
        )

    for coluna in ["ano", "mes", "orgao"]:

        dados[coluna] = pd.to_numeric(
            dados[coluna],
            errors="coerce"
        ).replace(
            [float("inf"), float("-inf")],
            float("nan")
        )

    for coluna in [
        "valor_arrecado_mes",
        "valor_arrecado_periodo"
    ]:

        dados[coluna] = pd.to_numeric(
            dados[coluna],
            errors="coerce"
        ).replace(
            [float("inf"), float("-inf")],
            float("nan")
        )

    return dados


def auditar_receitas(
    ano: int,
    codigo_orgao: int | None = None,
    limite: int = 100,
    df: pd.DataFrame | None = None
) -> dict:

    if type(ano) is not int:
        raise ValueError("Ano deve ser inteiro.")

    if type(limite) is not int or limite < 1:
        raise ValueError(
            "Limite deve ser inteiro positivo."
        )

    if df is None:

        origem = pd.read_csv(
            ARQUIVO,
            usecols=COLUNAS,
            dtype={
                "codigo": "string",
                "codigo_original": "string"
            },
            low_memory=False
        )

    else:
        origem = df

    dados = _preparar_base(origem)

    registros_sem_ano = int(
        dados["ano"].isna().sum()
    )

    dados = dados.loc[
        dados["ano"].eq(ano)
    ].copy()

    if codigo_orgao is not None:

        dados = dados.loc[
            dados["orgao"].eq(codigo_orgao)
        ].copy()

    alertas = []
    contagem = Counter()

    def emitir(
        regra,
        descricao,
        evidencia,
        chave=None,
        prioridade="media",
        diferenca=None
    ):

        contagem[regra] += 1

        alertas.append({
            "regra": regra,
            "dominio": "receitas",
            "ano": ano,
            "chave": chave or {},
            "descricao": descricao,
            "prioridade": prioridade,
            "diferenca": diferenca,
            "evidencia": evidencia,
            "fonte": FONTE,
            "versao_regra": VERSAO,
            "validacao_contabil": "pendente"
        })

    # ==============================================
    # 1. QUALIDADE DOS IDENTIFICADORES
    # ==============================================

    chave_invalida = dados[CHAVE].isna().any(
        axis=1
    )

    invalidos = dados.loc[chave_invalida]

    if not invalidos.empty:

        emitir(
            "REC-C02",
            "Identificadores incompletos.",
            {
                "quantidade": len(invalidos),
                "registros": _registros(
                    invalidos.head(20),
                    CHAVE
                )
            },
            prioridade="alta"
        )

    # ==============================================
    # 2. MESES INVALIDOS
    # ==============================================

    mes_invalido = (
        ~dados["mes"].between(1, 12)
        | dados["mes"].mod(1).ne(0)
    ).fillna(True)

    meses_invalidos = dados.loc[mes_invalido]

    if not meses_invalidos.empty:

        emitir(
            "REC-C04",
            "Mes de referencia invalido.",
            {
                "quantidade": len(meses_invalidos),
                "registros": _registros(
                    meses_invalidos.head(20),
                    CHAVE
                )
            },
            prioridade="alta"
        )

    # ==============================================
    # 3. VALORES AUSENTES OU INVALIDOS
    # ==============================================

    campos_financeiros = [
        "valor_arrecado_mes",
        "valor_arrecado_periodo"
    ]

    valor_invalido = dados[
        campos_financeiros
    ].isna().any(axis=1)

    valores_invalidos = dados.loc[valor_invalido]

    if not valores_invalidos.empty:

        emitir(
            "REC-C03",
            "Valores financeiros ausentes ou invalidos.",
            {
                "quantidade": len(valores_invalidos),
                "registros": _registros(
                    valores_invalidos.head(20),
                    CHAVE + campos_financeiros
                )
            },
            prioridade="alta"
        )

    # ==============================================
    # 4. DUPLICIDADES NA CHAVE COMPLETA
    # ==============================================

    identificados = dados.loc[
        ~chave_invalida & ~mes_invalido
    ].copy()

    duplicados = identificados.loc[
        identificados.duplicated(
            subset=CHAVE,
            keep=False
        )
    ]

    for indice, grupo in duplicados.groupby(
        CHAVE,
        dropna=False
    ):

        emitir(
            "REC-C01",
            "Repeticao da chave logica completa.",
            {
                "quantidade_registros": len(grupo),
                "registros": _registros(
                    grupo.head(20),
                    campos_financeiros
                )
            },
            chave=dict(zip(
                CHAVE,
                [_serializar(v) for v in indice]
            )),
            prioridade="alta"
        )

    # Coincidencias da chave simplificada
    # sao indicadores, nao duplicidades comprovadas.

    colisoes = identificados.loc[
        identificados.duplicated(
            subset=CHAVE_SIMPLIFICADA,
            keep=False
        )
    ]

    # ==============================================
    # 5. HIERARQUIA ORCAMENTARIA
    # ==============================================

    superiores = identificados.loc[
        identificados["codigo"].str.match(
            r"^[0-9]\.0\.0\.0\.00\.0\.0$",
            na=False
        )
    ]

    encontrados = set(
        superiores["codigo"].dropna()
    )

    nao_configurados = encontrados - CODIGOS_TOTAL

    for codigo in sorted(nao_configurados):

        grupo = superiores.loc[
            superiores["codigo"].eq(codigo)
        ]

        emitir(
            "REC-H01",
            "Categoria superior nao configurada "
            "no criterio de agregacao.",
            {
                "codigo": codigo,
                "quantidade_registros": len(grupo),
                "valor_mensal_informado": _soma(
                    grupo["valor_arrecado_mes"]
                )
            },
            prioridade="alta"
        )

    selecionados = identificados.loc[
        identificados["codigo"].isin(
            CODIGOS_TOTAL
        )
    ].copy()

    soma_bruta = _soma(
        identificados["valor_arrecado_mes"]
    )

    soma_configurada = _soma(
        selecionados["valor_arrecado_mes"]
    )

    diferenca_hierarquica = None
    fator = None

    if (
        soma_bruta is not None
        and soma_configurada is not None
    ):

        diferenca_hierarquica = round(
            soma_bruta - soma_configurada,
            2
        )

        if soma_configurada != 0:

            fator = round(
                soma_bruta / soma_configurada,
                4
            )

    # ==============================================
    # 6. COBERTURA TEMPORAL
    # ==============================================

    meses_disponiveis = sorted(
        identificados["mes"]
        .astype(int)
        .unique()
        .tolist()
    )

    meses_internos_ausentes = []

    if meses_disponiveis:

        meses_internos_ausentes = sorted(
            set(range(
                meses_disponiveis[0],
                meses_disponiveis[-1] + 1
            ))
            - set(meses_disponiveis)
        )

    if meses_internos_ausentes:

        emitir(
            "REC-T01",
            "Lacunas internas na cobertura mensal.",
            {
                "meses_ausentes":
                    meses_internos_ausentes,
                "meses_disponiveis":
                    meses_disponiveis
            }
        )


    # ==============================================
    # 7. EQUIVALENCIA ENTRE MENSAL E PERIODO
    # ==============================================

    comparaveis_periodo = dados.loc[
        ~chave_invalida
        & ~mes_invalido
        & ~valor_invalido
    ].copy()

    comparaveis_periodo["_diferenca"] = (
        comparaveis_periodo["valor_arrecado_periodo"]
        - comparaveis_periodo["valor_arrecado_mes"]
    ).round(2)

    divergencias_periodo = comparaveis_periodo.loc[
        comparaveis_periodo["_diferenca"]
        .abs()
        .gt(TOLERANCIA)
    ]

    for indice, grupo in divergencias_periodo.groupby(
        CHAVE_SERIE
    ):

        emitir(
            "REC-F01",
            "Divergencia entre valor mensal e "
            "valor do periodo da consulta mensal.",
            {
                "quantidade_registros": len(grupo),
                "registros": _registros(
                    grupo.head(20),
                    [
                        "mes",
                        "valor_arrecado_mes",
                        "valor_arrecado_periodo",
                        "_diferenca"
                    ]
                )
            },
            chave=dict(zip(
                CHAVE_SERIE,
                [_serializar(v) for v in indice]
            )),
            prioridade="media",
            diferenca=float(
                grupo["_diferenca"].abs().max()
            )
        )

    # ==============================================
    # 7.1 CONCILIACAO HIERARQUICA
    # ==============================================

    chave_hierarquia = [
        "ano",
        "mes",
        "orgao",
        "categoria_codigo"
    ]

    hierarquia = identificados.loc[
        identificados["codigo_original"].str.fullmatch(
            r"[1278][0-9]?",
            na=False
        )
    ].copy()

    hierarquia["categoria_codigo"] = (
        hierarquia["codigo_original"].str[0]
    )

    hierarquia["nivel"] = (
        hierarquia["codigo_original"].str.len()
    )

    chave_nivel = [
        "ano",
        "mes",
        "orgao",
        "codigo_original"
    ]

    hierarquia["_invalido"] = (
        hierarquia.duplicated(
            chave_nivel,
            keep=False
        )
        | hierarquia["valor_arrecado_mes"].isna()
    )

    grupos_invalidos = (
        hierarquia.groupby(chave_hierarquia)[
            "_invalido"
        ].any()
    )

    pais = (
        hierarquia.loc[hierarquia["nivel"].eq(1)]
        .groupby(chave_hierarquia)[
            "valor_arrecado_mes"
        ]
        .sum(min_count=1)
        .rename("valor_pai")
    )

    filhos = (
        hierarquia.loc[hierarquia["nivel"].eq(2)]
        .groupby(chave_hierarquia)[
            "valor_arrecado_mes"
        ]
        .sum(min_count=1)
        .rename("valor_filhos")
    )

    conciliacao = pd.concat(
        [pais, filhos, grupos_invalidos],
        axis=1
    ).reset_index()

    conciliacao["comparavel"] = (
        conciliacao["valor_pai"].notna()
        & conciliacao["valor_filhos"].notna()
        & ~conciliacao["_invalido"].fillna(True)
    )

    conciliacao["diferenca"] = (
        conciliacao["valor_pai"]
        - conciliacao["valor_filhos"]
    ).round(2)

    divergencias_hierarquia = conciliacao.loc[
        conciliacao["comparavel"]
        & conciliacao["diferenca"].abs().gt(
            TOLERANCIA
        )
    ]

    inconclusivos_hierarquia = conciliacao.loc[
        ~conciliacao["comparavel"]
    ]

    for _, linha in divergencias_hierarquia.iterrows():

        chave = {
            campo: _serializar(linha[campo])
            for campo in chave_hierarquia
        }

        emitir(
            "REC-H03",
            "Divergencia entre categoria economica "
            "e soma das origens correspondentes.",
            {
                "valor_primeiro_nivel": float(
                    linha["valor_pai"]
                ),
                "valor_segundo_nivel": float(
                    linha["valor_filhos"]
                ),
                "criterio": (
                    "Primeiro nivel menos segundo nivel."
                ),
                "observacao": (
                    "Divergencia aritmetica. "
                    "A cobertura e a classificacao "
                    "dos componentes exigem "
                    "validacao contabil."
                )
            },
            chave=chave,
            prioridade="alta",
            diferenca=float(linha["diferenca"])
        )

    # ==============================================
    # 8. VALORES NEGATIVOS
    # ==============================================

    negativos = dados.loc[
        dados["valor_arrecado_mes"].lt(0)
    ]

    negativos_superiores = selecionados.loc[
        selecionados["valor_arrecado_mes"].lt(0)
    ]

    # ==============================================
    # 9. RESULTADO ESTRUTURADO
    # ==============================================

    ordem_prioridade = {
        "alta": 0,
        "media": 1,
        "baixa": 2
    }

    alertas.sort(
        key=lambda item: (
            ordem_prioridade[item["prioridade"]],
            -abs(item["diferenca"] or 0)
        )
    )

    resultado = {
        "status": (
            "sem_dados"
            if dados.empty
            else "ok"
        ),
        "ano": ano,
        "codigo_orgao": codigo_orgao,
        "fonte": FONTE,
        "versao": VERSAO,
        "registros_analisados": len(dados),
        "registros_sem_ano_na_base": registros_sem_ano,
        "registros_com_chave_invalida": len(invalidos),
        "registros_com_valor_invalido": len(
            valores_invalidos
        ),
        "registros_com_mes_invalido": len(
            meses_invalidos
        ),
        "registros_em_duplicidades": len(duplicados),
        "registros_em_colisoes_normalizadas": len(
            colisoes
        ),
        "meses_disponiveis": meses_disponiveis,
        "meses_internos_ausentes":
            meses_internos_ausentes,
        
        "indicadores_conciliacao": {
            "REC-F01": {
                "registros_comparaveis": len(
                    comparaveis_periodo
                ),
                "registros_inconclusivos": (
                    len(dados)
                    - len(comparaveis_periodo)
                ),
                "registros_divergentes": len(
                    divergencias_periodo
                ),
                "registros_equivalentes": (
                    len(comparaveis_periodo)
                    - len(divergencias_periodo)
                ),
                "criterio": (
                    "Equivalencia entre valor mensal "
                    "e periodo em consultas mensais."
                )
            },
            "REC-H03": {
                "grupos_analisados": len(
                    conciliacao
                ),
                "grupos_comparaveis": int(
                    conciliacao["comparavel"].sum()
                ),
                "grupos_inconclusivos": len(
                    inconclusivos_hierarquia
                ),
                "grupos_divergentes": len(
                    divergencias_hierarquia
                ),
                "grupos_conciliados": (
                    int(
                        conciliacao["comparavel"].sum()
                    )
                    - len(divergencias_hierarquia)
                ),
                "diferenca_liquida": round(
                    float(
                        divergencias_hierarquia[
                            "diferenca"
                        ].sum()
                    ),
                    2
                ),
                "soma_diferencas_absolutas": round(
                    float(
                        divergencias_hierarquia[
                            "diferenca"
                        ].abs().sum()
                    ),
                    2
                )
            }
        },

        "indicadores_hierarquicos": {
            "REC-H02": {
                "soma_todos_niveis": soma_bruta,
                "soma_primeiro_nivel_configurado":
                    soma_configurada,
                "diferenca_entre_criterios":
                    diferenca_hierarquica,
                "fator_amplificacao": fator,
                "codigos_superiores_encontrados":
                    sorted(encontrados),
                "codigos_configurados":
                    sorted(CODIGOS_TOTAL),
                "codigos_configurados_nao_encontrados":
                    sorted(CODIGOS_TOTAL - encontrados),
                "agregacao_validada_oficialmente":
                    False
            }
        },
        "indicadores_financeiros": {
            "REC-F02": {
                "registros_negativos_todos_niveis":
                    len(negativos),
                "soma_negativa_todos_niveis":
                    _soma(
                        negativos["valor_arrecado_mes"]
                    ),
                "registros_negativos_primeiro_nivel":
                    len(negativos_superiores),
                "soma_negativa_primeiro_nivel":
                    _soma(
                        negativos_superiores[
                            "valor_arrecado_mes"
                        ]
                    ),
                "observacao": (
                    "Valores negativos podem "
                    "representar ajustes legitimos. "
                    "A soma de todos os niveis "
                    "contem sobreposicao hierarquica."
                )
            }
        },
        "total_alertas": len(alertas),
        "alertas_por_regra": dict(
            sorted(contagem.items())
        ),
        "ocorrencias": alertas[:limite],
        "resultados_limitados": len(alertas) > limite,
        "validacao_contabil": "pendente",
        "observacao": (
            "Auditoria exploratoria. "
            "O campo valor_arrecado_periodo apresentou "
            "equivalencia com o valor mensal na base "
            "observada entre 2021 e outubro de 2026. "
            "Acumulados anuais devem ser calculados "
            "pela soma dos valores mensais. "
            "Divergencias hierarquicas nao representam "
            "automaticamente prejuizo financeiro. "
            "Validacao contabil oficial pendente."
        )
    }

    json.dumps(resultado, allow_nan=False)

    return resultado

def consultar_auditoria_receitas(
    ano: int,
    codigo_orgao: int | None = None,
    limite: int = 100
) -> dict:
    """
    Audita a integridade, a classificacao
    hierarquica e os valores das receitas.

    Args:
        ano: Exercicio financeiro.
        codigo_orgao: Codigo opcional do orgao.
        limite: Limite de ocorrencias retornadas.

    Returns:
        Indicadores de auditoria e alertas
        com evidencias e rastreabilidade.
    """

    return auditar_receitas(
        ano=ano,
        codigo_orgao=codigo_orgao,
        limite=limite
    )
