import pandas as pd

from src.agents.licitacoes.loader import carregar_licitacoes

from collections import Counter
import json

from src.agents.licitacoes.loader import ARQUIVO

def auditar_valores_licitacoes(
    ano: int,
    limite: int = 20,
) -> dict:
    """
    Identifica licitações com valor homologado
    superior ao estimado.

    Os resultados são alertas preliminares,
    não conclusões de irregularidade.
    """
    if limite < 1:
        raise ValueError("limite deve ser positivo")

    df = carregar_licitacoes()
    df = df.loc[df["ano"] == ano].copy()

    if df.empty:
        return {"status": "sem_dados", "ano": ano}

    # Somente registros com os dois valores disponíveis.
    comparaveis = df.dropna(
        subset=["valor_estimado", "valor_homologado"]
    ).copy()

    # Valor estimado zero não permite calcular
    # percentual de diferença.
    comparaveis = comparaveis[
        comparaveis["valor_estimado"] > 0
    ].copy()

    comparaveis["diferenca"] = (
        comparaveis["valor_homologado"]
        - comparaveis["valor_estimado"]
    )

    comparaveis["variacao_percentual"] = (
        comparaveis["diferenca"]
        / comparaveis["valor_estimado"]
        * 100
    )

    alertas = comparaveis[
        comparaveis["diferenca"] > 0.01
    ].sort_values(
        "diferenca",
        ascending=False
    )

    campos = [
        "chave", "numero", "ano", "modalidade",
        "situacao", "orgao", "valor_estimado",
        "valor_homologado", "diferenca",
        "variacao_percentual",
    ]

    ocorrencias = []

    campos_monetarios = {
        "valor_estimado",
        "valor_homologado",
        "diferenca",
        "variacao_percentual",
    }

    campos_inteiros = {
        "chave",
        "numero",
        "ano",
    }

    for registro in alertas[campos].head(limite).to_dict("records"):

        ocorrencia = {}

        for chave, valor in registro.items():

            # Primeiro verifica valores ausentes
            if pd.isna(valor):
                ocorrencia[chave] = None

            elif chave in campos_monetarios:
                ocorrencia[chave] = round(float(valor), 2)

            elif chave in campos_inteiros:
                ocorrencia[chave] = int(valor)

            else:
                ocorrencia[chave] = valor

        ocorrencias.append(ocorrencia)

    return {
        "status": "ok",
        "ano": ano,
        "licitacoes_analisadas": len(df),
        "licitacoes_comparaveis": len(comparaveis),
        "licitacoes_com_alertas": len(alertas),
        "ocorrencias": ocorrencias,
        "resultados_limitados": len(alertas) > limite,
        "fonte": "atual_licitacoes.csv",
        "observacao": (
            "Diferenças entre valores estimados e "
            "homologados exigem análise documental. "
            "Não constituem prova de sobrepreço."
        ),
    }

def analisar_impacto_registro(
    ano: int,
    chave: int,
) -> dict:
    """Calcula a participação de uma licitação no total anual."""

    df = carregar_licitacoes()
    df = df[df["ano"] == int(ano)]

    registro = df[df["chave"] == int(chave)]

    if registro.empty:
        return {
            "status": "sem_dados",
            "ano": ano,
            "chave": chave,
        }

    total = df["valor_homologado"].sum(min_count=1)
    valor = registro.iloc[0]["valor_homologado"]

    if pd.isna(valor) or pd.isna(total):
        return {
            "status": "dados_insuficientes",
            "ano": ano,
            "chave": chave,
        }

    total_sem_registro = total - valor

    participacao = (
        valor / total * 100
        if total != 0 else None
    )

    return {
        "status": "ok",
        "ano": ano,
        "chave": chave,
        "valor_registro": round(float(valor), 2),
        "total_original": round(float(total), 2),
        "total_sem_registro": round(
            float(total_sem_registro), 2
        ),
        "participacao_percentual": (
            round(float(participacao), 2)
            if participacao is not None else None
        ),
        "observacao": (
            "A exclusão é apenas uma simulação "
            "de sensibilidade, sem alteração "
            "da base original."
        ),
    }

VERSAO = "1.0.0"
FONTE = "atual_licitacoes.csv"
TOLERANCIA = 0.01

COLUNAS_DATAS = [
    "data_publicacao",
    "data_abertura",
    "data_homologacao"
]

COLUNAS_FINANCEIRAS = [
    "valor_estimado",
    "valor_homologado"
]

COLUNAS_AUDITORIA = [
    "chave",
    "numero",
    "ano",
    "orgao_id",
    "modalidade",
    "situacao",
    *COLUNAS_DATAS,
    *COLUNAS_FINANCEIRAS
]


def _serializar(valor):

    if pd.isna(valor):
        return None

    if isinstance(valor, pd.Timestamp):
        return valor.strftime("%Y-%m-%d")

    if hasattr(valor, "item"):
        return valor.item()

    return valor


def _valor(valor):

    if pd.isna(valor):
        return None

    return round(float(valor), 2)


def _preparar_auditoria(df=None):

    dados = (
        pd.read_csv(
            ARQUIVO,
            usecols=COLUNAS_AUDITORIA,
            low_memory=False
        )
        if df is None
        else df[COLUNAS_AUDITORIA].copy()
    )

    dados = dados.reset_index(drop=True)

    for coluna in [
        "chave", "numero", "ano", "orgao_id",
        *COLUNAS_FINANCEIRAS
    ]:

        dados[coluna] = pd.to_numeric(
            dados[coluna],
            errors="coerce"
        ).replace(
            [float("inf"), float("-inf")],
            float("nan")
        )

    for coluna in COLUNAS_DATAS:

        dados[coluna] = pd.to_datetime(
            dados[coluna],
            format="ISO8601",
            errors="coerce"
        )

    for coluna in ["modalidade", "situacao"]:

        dados[coluna] = (
            dados[coluna]
            .astype("string")
            .str.strip()
            .replace("", pd.NA)
        )

    return dados


def executar_auditoria_licitacoes(
    ano: int,
    limite: int = 100,
    df: pd.DataFrame | None = None
) -> dict:

    if type(ano) is not int:
        raise ValueError("Ano invalido.")

    if type(limite) is not int or limite < 1:
        raise ValueError("Limite invalido.")

    base = _preparar_auditoria(df)

    dados = base.loc[
        base["ano"].eq(ano)
    ].copy()

    ocorrencias = []
    registros_alertados = set()

    def emitir(
        regra,
        mascara,
        descricao,
        prioridade="media",
        campos_extras=(),
        campo_diferenca=None
    ):

        campos = [
            "chave",
            "numero",
            "ano",
            "orgao_id",
            "modalidade",
            "situacao"
        ]

        for indice, linha in dados.loc[
            mascara.fillna(False)
        ].iterrows():

            registros_alertados.add(indice)

            ocorrencias.append({
                "regra": regra,
                "dominio": "licitacoes",
                "ano": ano,
                "chave": {
                    campo: _serializar(linha[campo])
                    for campo in campos
                },
                "descricao": descricao,
                "prioridade": prioridade,
                "diferenca": (
                    _valor(linha[campo_diferenca])
                    if campo_diferenca is not None
                    else None
                ),
                "evidencia": {
                    campo: _serializar(linha[campo])
                    for campo in campos_extras
                },
                "fonte": FONTE,
                "versao_regra": VERSAO,
                "validacao_contabil": "pendente"
            })

    # ==========================================
    # 1. INTEGRIDADE CADASTRAL
    # ==========================================

    chaves_duplicadas = base.loc[
        base["chave"].notna()
        & base["chave"].duplicated(keep=False),
        "chave"
    ]

    chave_duplicada = dados["chave"].isin(
        chaves_duplicadas
    )

    chave_invalida = (
        dados["chave"].isna()
        | dados["chave"].le(0)
        | dados["chave"].mod(1).ne(0)
    )

    emitir(
        "LIC-C01",
        chave_duplicada,
        "Chave repetida na base.",
        "alta"
    )

    emitir(
        "LIC-C02",
        chave_invalida,
        "Chave ausente ou invalida.",
        "alta"
    )

    # ==========================================
    # 2. CONSISTENCIA FINANCEIRA
    # ==========================================

    estimado = dados["valor_estimado"]
    homologado = dados["valor_homologado"]

    homologadas = (
        dados["situacao"]
        .str.casefold()
        .eq("homologada")
        .fillna(False)
    )

    comparaveis = (
        estimado.gt(0)
        & homologado.ge(0)
        & ~chave_duplicada
        & ~chave_invalida
    )

    dados["diferenca"] = (
        homologado - estimado
    ).round(2)

    dados["variacao_percentual"] = (
        dados["diferenca"]
        / estimado.where(estimado.gt(0))
        * 100
    ).round(2).replace(
        [float("inf"), float("-inf")],
        float("nan")
    )

    divergentes = (
        comparaveis
        & dados["diferenca"].gt(TOLERANCIA)
    )

    emitir(
        "LIC-F01",
        divergentes,
        "Valor homologado superior ao estimado.",
        "media",
        [
            "valor_estimado",
            "valor_homologado",
            "diferenca",
            "variacao_percentual"
        ],
        "diferenca"
    )

    emitir(
        "LIC-F02",
        estimado.lt(0) | homologado.lt(0),
        "Valor financeiro negativo exige verificacao.",
        "media",
        COLUNAS_FINANCEIRAS
    )

    emitir(
        "LIC-F03",
        homologadas & homologado.isna(),
        "Licitacao homologada sem valor homologado valido.",
        "media",
        COLUNAS_FINANCEIRAS
    )

    # ==========================================
    # 3. CONSISTENCIA TEMPORAL
    # ==========================================

    emitir(
        "LIC-T01",
        dados["data_homologacao"].lt(
            dados["data_abertura"]
        ),
        "Homologacao anterior a abertura.",
        "alta",
        ["data_homologacao", "data_abertura"]
    )

    emitir(
        "LIC-T02",
        dados["data_abertura"].lt(
            dados["data_publicacao"]
        ),
        "Abertura anterior a publicacao.",
        "media",
        ["data_abertura", "data_publicacao"]
    )

    emitir(
        "LIC-T03",
        dados["data_homologacao"].dt.year.gt(2100),
        "Data de homologacao atipica.",
        "media",
        ["data_homologacao"]
    )

    emitir(
        "LIC-T04",
        dados["data_homologacao"].lt(
            dados["data_publicacao"]
        ),
        "Homologacao anterior a publicacao.",
        "alta",
        ["data_homologacao", "data_publicacao"]
    )

    # ==========================================
    # 4. INDICADORES ANALITICOS
    # ==========================================

    inferiores = (
        comparaveis
        & dados["diferenca"].lt(-TOLERANCIA)
    )

    equivalentes = (
        comparaveis
        & dados["diferenca"].abs().le(TOLERANCIA)
    )

    total_homologado = homologado.sum(min_count=1)

    maior_homologado = homologado.max()

    maior_chave = None

    if homologado.notna().any():

        maior_chave = _serializar(
            dados.loc[
                homologado.idxmax(), "chave"
            ]
        )

    participacao = (
        maior_homologado / total_homologado * 100
        if pd.notna(total_homologado)
        and total_homologado > 0
        and not homologado.lt(0).any()
        else None
    )

    indicadores = {

        "LIC-I01": {
            "registros_sem_numero": int(
                dados["numero"].isna().sum()
            ),
            "registros_sem_valor_estimado": int(
                estimado.isna().sum()
            ),
            "registros_sem_valor_homologado": int(
                homologado.isna().sum()
            ),
            "registros_estimado_zero": int(
                estimado.eq(0).sum()
            ),
            "registros_homologado_zero": int(
                homologado.eq(0).sum()
            ),
            "homologadas_sem_valor": int(
                (homologadas & homologado.isna()).sum()
            ),
            "homologadas_valor_zero": int(
                (homologadas & homologado.eq(0)).sum()
            ),
            "datas_ausentes_ou_invalidas": {
                coluna: int(dados[coluna].isna().sum())
                for coluna in COLUNAS_DATAS
            },
            "observacao": (
                "Ausencia de informacao nao comprova "
                "ausencia documental."
            )
        },

        "LIC-I02": {
            "registros_comparaveis": int(
                comparaveis.sum()
            ),
            "registros_inconclusivos": int(
                (~comparaveis).sum()
            ),
            "homologado_superior_estimado": int(
                divergentes.sum()
            ),
            "homologado_inferior_estimado": int(
                inferiores.sum()
            ),
            "valores_equivalentes": int(
                equivalentes.sum()
            ),
            "soma_diferencas_positivas": _valor(
                dados.loc[
                    divergentes, "diferenca"
                ].sum()
            ),
            "soma_diferencas_negativas_absolutas": _valor(
                dados.loc[
                    inferiores, "diferenca"
                ].abs().sum()
            ),
            "diferenca_liquida_comparaveis": _valor(
                dados.loc[
                    comparaveis, "diferenca"
                ].sum(min_count=1)
            ),
            "observacao": (
                "Diferencas nominais nao representam "
                "prejuizo ou economia efetivamente realizada."
            )
        },

        "LIC-I03": {
            "valor_estimado_total": _valor(
                estimado.sum(min_count=1)
            ),
            "valor_homologado_total": _valor(
                total_homologado
            ),
            "maior_valor_homologado": _valor(
                maior_homologado
            ),
            "chave_maior_registro": maior_chave,
            "participacao_maior_registro_percentual": _valor(
                participacao
            ),
            "total_sem_maior_registro_simulado": _valor(
                total_homologado - maior_homologado
            ),
            "observacao": (
                "Simulacao de sensibilidade. "
                "Nao representa total oficial corrigido. "
                "Os agregados preservam os registros da fonte."
            )
        },

        "LIC-I04": {
            "distribuicao_por_situacao": {
                str(k): int(v)
                for k, v in dados["situacao"]
                .value_counts(dropna=False).items()
            },
            "distribuicao_por_modalidade": {
                str(k): int(v)
                for k, v in dados["modalidade"]
                .value_counts(dropna=False).items()
            }
        }
    }

    # ==========================================
    # 5. CONSOLIDACAO
    # ==========================================

    prioridades = {
        "alta": 0,
        "media": 1,
        "baixa": 2
    }

    ocorrencias.sort(
        key=lambda item: (
            prioridades[item["prioridade"]],
            -abs(item["diferenca"] or 0),
            item["regra"],
            str(item["chave"]["chave"])
        )
    )

    resultado = {
        "status": (
            "sem_dados" if dados.empty else "ok"
        ),
        "ano": ano,
        "fonte": FONTE,
        "versao": VERSAO,
        "registros_analisados": len(dados),
        "registros_sem_ano_na_base": int(
            base["ano"].isna().sum()
        ),
        "total_registros_com_alerta": len(
            registros_alertados
        ),
        "total_alertas": len(ocorrencias),
        "alertas_por_regra": dict(
            Counter(
                item["regra"]
                for item in ocorrencias
            )
        ),
        "indicadores": indicadores,
        "ocorrencias": ocorrencias[:limite],
        "resultados_limitados": (
            len(ocorrencias) > limite
        ),
        "validacao_contabil": "pendente",
        "observacao": (
            "Auditoria preliminar de licitacoes. "
            "Alertas exigem verificacao documental. "
            "Nao comprovam fraude, sobrepreco ou dano ao erario. "
            "Valores homologados nao representam pagamentos."
        )
    }

    json.dumps(resultado, allow_nan=False)

    return resultado


def auditar_licitacoes(
    ano: int,
    limite: int = 100
) -> dict:
    """
    Audita a integridade cadastral, financeira e
    temporal das licitacoes de determinado exercicio.

    Retorna alertas preliminares e indicadores
    de completude e concentracao financeira.
    """

    return executar_auditoria_licitacoes(
        ano=ano,
        limite=limite
    )

