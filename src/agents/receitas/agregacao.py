from pathlib import Path
import json

import pandas as pd

from .tools import ARQUIVO


VERSAO = "1.0.0"

RAIZ = Path(__file__).resolve().parents[3]

DESTINO = RAIZ / "data" / "processed" / "receitas"

FONTE = "receitas_recentes.csv"

CATEGORIAS = {
    "1": "Receitas correntes",
    "2": "Receitas de capital",
    "7": "Receitas correntes intraorcamentarias",
    "8": "Receitas de capital intraorcamentarias"
}

COLUNAS = [
    "ano",
    "mes",
    "orgao",
    "orgao_nome",
    "codigo",
    "codigo_original",
    "valor_arrecado_mes"
]

CHAVE = [
    "ano",
    "mes",
    "orgao",
    "codigo",
    "codigo_original"
]


def carregar_base_agregacao():

    return pd.read_csv(
        ARQUIVO,
        usecols=COLUNAS,
        dtype={
            "codigo": "string",
            "codigo_original": "string"
        },
        low_memory=False
    )


def agregar_receitas(
    nivel: int = 1,
    df: pd.DataFrame | None = None
) -> pd.DataFrame:

    if type(nivel) is not int or nivel not in (1, 2):

        raise ValueError(
            "Nivel deve ser 1 ou 2."
        )

    if df is None:
        dados = carregar_base_agregacao()
    else:
        colunas_df = COLUNAS + (
            ["descricao"] if "descricao" in df.columns else []
        )
        dados = df[colunas_df].copy()

    # A base agregada publicada não contém a coluna ``descricao``.
    # Preserve rótulos fornecidos por bases antigas/testes; quando ausentes,
    # derive um rótulo seguro da categoria de primeiro nível.
    if "descricao" not in dados.columns:
        dados["descricao"] = (
            dados["codigo_original"]
            .astype("string")
            .str.strip()
            .map(CATEGORIAS)
            .fillna("Classificação de receita")
        )

    dados["codigo_original"] = (
        dados["codigo_original"]
        .astype("string")
        .str.strip()
    )

    # Selecionar o nivel original, evitando
    # sobreposicoes introduzidas na normalizacao.

    padrao = (
        r"^[1278]$"
        if nivel == 1
        else r"^[1278][0-9]$"
    )

    dados = dados.loc[
        dados["codigo_original"].str.fullmatch(
            padrao,
            na=False
        )
    ].copy()

    if dados[CHAVE].isna().any().any():

        raise ValueError(
            "Identificadores incompletos."
        )

    if dados.duplicated(CHAVE).any():

        raise ValueError(
            "Duplicidade na chave completa."
        )

    chave_nivel = [
        "ano",
        "mes",
        "orgao",
        "codigo_original"
    ]

    if dados.duplicated(chave_nivel).any():

        raise ValueError(
            "Ambiguidade no nivel hierarquico."
        )

    dados["valor_arrecado_mes"] = pd.to_numeric(
        dados["valor_arrecado_mes"],
        errors="coerce"
    ).replace(
        [float("inf"), float("-inf")],
        float("nan")
    )

    if dados["valor_arrecado_mes"].isna().any():

        raise ValueError(
            "Valores financeiros invalidos."
        )

    if not dados["mes"].isin(range(1, 13)).all():

        raise ValueError(
            "Mes de referencia invalido."
        )

    dados["categoria_codigo"] = (
        dados["codigo_original"].str[0]
    )

    dados["categoria"] = (
        dados["categoria_codigo"].map(CATEGORIAS)
    )

    dados["intraorcamentaria"] = (
        dados["categoria_codigo"].isin(["7", "8"])
    )

    dados["nivel"] = nivel
    dados["fonte"] = FONTE
    dados["versao_metodologia"] = VERSAO
    
    for coluna in ["descricao", "orgao_nome"]:
        dados[coluna] = (
            dados[coluna]
            .astype("string")
            .str.strip()
            .str.replace(
                r"\s+",
                " ",
                regex=True
            )
        )

    return dados.sort_values(
        [
            "ano",
            "mes",
            "orgao",
            "codigo_original"
        ]
    ).reset_index(drop=True)


def consultar_composicao_receitas(
    ano: int,
    nivel: int = 1,
    codigo_orgao: int | None = None,
    mes_inicial: int = 1,
    mes_final: int = 12,
    incluir_intraorcamentarias: bool = False
) -> dict:
    """
    Consulta categorias ou origens das receitas
    sem somar niveis hierarquicos diferentes.

    Nivel 1: categorias economicas.
    Nivel 2: origens das receitas.
    """

    if type(ano) is not int:

        raise ValueError("Ano invalido.")

    if not (
        type(mes_inicial) is int
        and type(mes_final) is int
        and 1 <= mes_inicial <= mes_final <= 12
    ):

        raise ValueError("Intervalo mensal invalido.")

    dados = agregar_receitas(nivel=nivel)

    dados = dados.loc[
        dados["ano"].eq(ano)
        & dados["mes"].between(
            mes_inicial,
            mes_final
        )
    ].copy()

    if codigo_orgao is not None:

        dados = dados.loc[
            dados["orgao"].eq(codigo_orgao)
        ]

    if not incluir_intraorcamentarias:

        dados = dados.loc[
            ~dados["intraorcamentaria"]
        ]

    meses = sorted(
        dados["mes"].astype(int).unique().tolist()
    )

    agrupado = (
        dados.groupby(
            ["codigo_original", "categoria"],
            as_index=False
        )
        .agg(
            descricao=("descricao", "first"),
            valor=("valor_arrecado_mes", "sum"),
            registros=("valor_arrecado_mes", "size")
        )
    )

    agrupado["valor"] = agrupado["valor"].round(2)

    agrupado = agrupado.sort_values(
        "valor",
        ascending=False
    )

    total = (
        round(float(agrupado["valor"].sum()), 2)
        if not agrupado.empty
        else None
    )

    resultado = {
        "status": (
            "sem_dados"
            if dados.empty
            else "ok"
        ),
        "ano": ano,
        "nivel": nivel,
        "codigo_orgao": codigo_orgao,
        "mes_inicial": mes_inicial,
        "mes_final": mes_final,
        "meses_disponiveis": meses,
        "incluir_intraorcamentarias":
            incluir_intraorcamentarias,
        "total_nivel_selecionado": total,
        "composicao": agrupado.to_dict("records"),
        "fonte": FONTE,
        "versao_metodologia": VERSAO,
        "validacao_contabil": "pendente",
        "observacao": (
            "Valores mensais somados no periodo "
            "consultado. Niveis hierarquicos "
            "nao devem ser somados entre si. "
            "Ausencia de registros nao equivale "
            "a receita zero. A exclusao de "
            "intraorcamentarias nao constitui "
            "homologacao da consolidacao contabil."
        )
    }

    json.dumps(resultado, allow_nan=False)

    return resultado


def exportar_agregados_receitas():

    DESTINO.mkdir(
        parents=True,
        exist_ok=True
    )

    base = carregar_base_agregacao()

    arquivos = {}

    for nivel in (1, 2):

        dados = agregar_receitas(
            nivel=nivel,
            df=base
        )

        arquivo = (
            DESTINO / f"receitas_nivel_{nivel}.csv"
        )

        dados.to_csv(
            arquivo,
            index=False,
            encoding="utf-8-sig"
        )

        arquivos[f"nivel_{nivel}"] = {
            "arquivo": str(arquivo),
            "registros": len(dados)
        }

    return arquivos
