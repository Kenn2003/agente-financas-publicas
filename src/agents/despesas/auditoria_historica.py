from collections import Counter
import json

import pandas as pd

from .tools import carregar_despesas


VERSAO = "1.1.0"
TOLERANCIA = 0.01
FONTE = "gastos_diretos.csv"

CHAVE = [
    "ano_referencia",
    "cod_unidade",
    "empenho"
]

CAMPOS_IDENTIDADE = [
    "processo",
    "ficha",
    "cod_fonte",
    "data",
    "valor_empenho"
]

CAMPOS_DATAS = [
    "data",
    "data_liquidacao",
    "data_pagamento"
]

CAMPOS_VALORES = [
    "valor_empenho",
    "valor_liq",
    "valor_pago",
    "valor_anulado"
]

CAMPOS_OBRIGATORIOS = set(
    CHAVE
    + CAMPOS_IDENTIDADE
    + CAMPOS_DATAS
    + CAMPOS_VALORES
    + ["id", "liquidacao", "numero_pagamento"]
)


def _serializar(valor):
    """Converte tipos pandas e numpy em tipos JSON."""

    if pd.isna(valor):
        return None

    if isinstance(valor, pd.Timestamp):
        return valor.isoformat()

    if hasattr(valor, "item"):
        return valor.item()

    return valor


def _registros(df, colunas):
    """Seleciona apenas campos necessários à auditoria."""

    return [
        {
            campo: _serializar(valor)
            for campo, valor in linha.items()
        }
        for linha in df[colunas].to_dict("records")
    ]


def _preparar_base(df):

    ausentes = CAMPOS_OBRIGATORIOS - set(df.columns)

    if ausentes:
        raise ValueError(
            f"Colunas ausentes: {sorted(ausentes)}"
        )

    dados = df[list(CAMPOS_OBRIGATORIOS)].copy()

    for coluna in CAMPOS_DATAS:
        dados[coluna] = pd.to_datetime(
            dados[coluna],
            errors="coerce",
            format="ISO8601"
        )

    for coluna in CAMPOS_VALORES:
        dados[coluna] = pd.to_numeric(
            dados[coluna],
            errors="coerce"
        ).replace(
            [float("inf"), float("-inf")],
            float("nan")
        )

    for coluna in CHAVE + [
        "liquidacao",
        "numero_pagamento"
    ]:
        dados[coluna] = pd.to_numeric(
            dados[coluna],
            errors="coerce"
        )

    return dados


def auditar_historico(
    ano: int | None = None,
    codigo_unidade: int | None = None,
    limite: int = 100,
    df: pd.DataFrame | None = None
) -> dict:
    """
    Audita registros históricos por exercício de
    referência do empenho.

    O limite restringe somente as ocorrências retornadas,
    não a quantidade de registros analisados.
    """

    if type(limite) is not int or limite < 1:
        raise ValueError(
            "O limite deve ser um inteiro positivo."
        )

    origem = (
        carregar_despesas()
        if df is None
        else df
    )

    dados = _preparar_base(origem)

    if ano is not None:
        dados = dados.loc[
            dados["ano_referencia"] == ano
        ]

    if codigo_unidade is not None:
        dados = dados.loc[
            dados["cod_unidade"] == codigo_unidade
        ]

    dados = dados.copy()

    alertas = []
    contagem = Counter()
    chaves_com_alertas = set()
    financeiros_inconclusivos = set()

    def emitir(
        regra,
        chave,
        descricao,
        evidencia,
        prioridade="media",
        diferenca=None
    ):

        chave = tuple(
            _serializar(v) for v in chave
        )

        contagem[regra] += 1
        chaves_com_alertas.add(chave)

        alertas.append({
            "regra": regra,
            "dominio": "despesas",
            "base": "historica",
            "chave": dict(zip(CHAVE, chave)),
            "descricao": descricao,
            "prioridade": prioridade,
            "diferenca": diferenca,
            "evidencia": evidencia,
            "fonte": FONTE,
            "versao_regra": VERSAO,
            "validacao_contabil": "pendente"
        })

    # ==================================================
    # 1. QUALIDADE DOS IDENTIFICADORES
    # ==================================================

    mascara_chave = dados[CHAVE].isna().any(axis=1)

    invalidos = dados.loc[mascara_chave]

    if not invalidos.empty:

        emitir(
            "DES-C04",
            (None, None, None),
            "Registros com identificadores incompletos.",
            {
                "quantidade": len(invalidos),
                "amostra": _registros(
                    invalidos.head(20),
                    ["id"] + CHAVE
                )
            },
            prioridade="alta"
        )

    validos = dados.loc[~mascara_chave].copy()

    grupos = validos.groupby(
        CHAVE,
        dropna=False,
        sort=False
    )

    identidade = grupos[
        CAMPOS_IDENTIDADE
    ].nunique(dropna=True)

    colisoes = identidade.loc[
        identidade.gt(1).any(axis=1)
    ]

    for chave, linha in colisoes.iterrows():

        financeiros_inconclusivos.add(chave)

        emitir(
            "DES-C01",
            chave,
            "Divergencia de identidade do empenho.",
            {
                "campos_divergentes": {
                    campo: int(linha[campo])
                    for campo in CAMPOS_IDENTIDADE
                    if linha[campo] > 1
                }
            },
            prioridade="alta"
        )

    # ==================================================
    # 2. REGRAS TEMPORAIS
    # ==================================================

    tem_liquidacao = (
        validos["liquidacao"].notna()
        & validos["liquidacao"].ne(0)
    )

    tem_pagamento = (
        validos["numero_pagamento"].notna()
        & validos["numero_pagamento"].ne(0)
    )

    regras_temporais = [
        (
            "DES-T01",
            tem_liquidacao
            & (
                validos["data_liquidacao"]
                < validos["data"]
            ),
            "Liquidacao anterior a data do empenho."
        ),
        (
            "DES-T02",
            tem_pagamento
            & tem_liquidacao
            & (
                validos["data_pagamento"]
                < validos["data_liquidacao"]
            ),
            "Pagamento anterior a liquidacao."
        ),
        (
            "DES-T03",
            tem_pagamento
            & (
                validos["data_pagamento"]
                < validos["data"]
            ),
            "Pagamento anterior a data do empenho."
        ),
        (
            "DES-T04",
            tem_liquidacao
            & validos["data_liquidacao"].isna(),
            "Liquidacao sem data valida."
        ),
        (
            "DES-T05",
            tem_pagamento
            & validos["data_pagamento"].isna(),
            "Pagamento sem data valida."
        )
    ]

    for regra, mascara, descricao in regras_temporais:

        ocorrencias = validos.loc[mascara]

        for chave, grupo in ocorrencias.groupby(CHAVE):

            emitir(
                regra,
                chave,
                descricao,
                {
                    "quantidade_registros": len(grupo),
                    "registros": _registros(
                        grupo.head(20),
                        [
                            "id",
                            "liquidacao",
                            "numero_pagamento"
                        ] + CAMPOS_DATAS
                    )
                },
                prioridade="alta"
            )

    # ==================================================
    # 3. IDENTIFICACAO DOS EVENTOS
    # ==================================================

    eventos_liq = validos.loc[
        tem_liquidacao
    ].copy()

    eventos_pag = validos.loc[
        tem_pagamento
    ].copy()

    chave_liq = CHAVE + ["liquidacao"]

    chave_pag = CHAVE + [
        "liquidacao",
        "numero_pagamento"
    ]

    def consolidar_eventos(
        eventos,
        chave_evento,
        campo_data,
        campo_valor
    ):

        agrupados = eventos.groupby(
            chave_evento,
            dropna=False,
            sort=False
        )

        controle = agrupados.agg(
            datas=(campo_data, "nunique"),
            valores=(campo_valor, "nunique"),
            registros=("id", "size"),
            datas_validas=(campo_data, "count"),
            valores_validos=(campo_valor, "count")
        )

        divergentes = controle.loc[
            (controle["datas"] != 1)
            | (controle["valores"] != 1)
            | (
                controle["datas_validas"]
                != controle["registros"]
            )
            | (
                controle["valores_validos"]
                != controle["registros"]
            )
        ]

        for indice, linha in divergentes.iterrows():

            chave = indice[:3]

            financeiros_inconclusivos.add(chave)

            emitir(
                "DES-C05",
                chave,
                "Evento contabil com dados divergentes "
                "ou incompletos.",
                {
                    "tipo_evento": campo_valor,
                    "identificador": [
                        _serializar(v)
                        for v in indice
                    ],
                    "datas_distintas": int(
                        linha["datas"]
                    ),
                    "valores_distintos": int(
                        linha["valores"]
                    )
                },
                prioridade="alta"
            )

        # Uma linha por identificador documental.
        # A base original permanece intacta.

        return eventos.drop_duplicates(
            subset=chave_evento
        ).copy()

    liq = consolidar_eventos(
        eventos_liq,
        chave_liq,
        "data_liquidacao",
        "valor_liq"
    )

    pag = consolidar_eventos(
        eventos_pag,
        chave_pag,
        "data_pagamento",
        "valor_pago"
    )

    # ==================================================
    # 4. COINCIDENCIAS DE EVENTOS DISTINTOS
    # ==================================================

    def verificar_coincidencias(
        eventos,
        campo_data,
        campo_valor,
        regra,
        identificadores
    ):

        positivos = eventos.loc[
            eventos[campo_valor].gt(0)
            & eventos[campo_data].notna()
        ]

        colunas_coincidencia = CHAVE + [
            campo_data,
            campo_valor
        ]

        # Otimizacao vetorizada - V1.1.0
        mascara_coincidencias = positivos.duplicated(
            subset=colunas_coincidencia,
            keep=False
        )

        candidatos = positivos.loc[
            mascara_coincidencias
        ]

        if candidatos.empty:
            return

        agrupados = candidatos.groupby(
            colunas_coincidencia,
            dropna=False
        )

        for indice, grupo in agrupados:

            if len(grupo) < 2:
                continue

            chave = indice[:3]

            if chave in financeiros_inconclusivos:
                continue

            valor = float(indice[-1])

            excedente = round(
                (len(grupo) - 1) * valor,
                2
            )

            emitir(
                regra,
                chave,
                "Eventos distintos com data e "
                "valor coincidentes.",
                {
                    "quantidade_eventos": len(grupo),
                    "valor_unitario": valor,
                    "valor_excedente_hipotetico": excedente,
                    "eventos": _registros(
                        grupo,
                        identificadores
                        + [campo_data, campo_valor]
                    )
                },
                diferenca=excedente
            )
    verificar_coincidencias(
        liq,
        "data_liquidacao",
        "valor_liq",
        "DES-D01",
        ["id", "liquidacao"]
    )

    verificar_coincidencias(
        pag,
        "data_pagamento",
        "valor_pago",
        "DES-D02",
        [
            "id",
            "liquidacao",
            "numero_pagamento"
        ]
    )

    # ==================================================
    # 5. CONTROLE DE COBERTURA FINANCEIRA
    # ==================================================

    cobertura_insuficiente = (
        validos[CAMPOS_VALORES].isna().any(axis=1)
        | validos[CAMPOS_VALORES].lt(0).any(axis=1)
        | validos["valor_anulado"].ne(0)
        | (
            validos["valor_liq"].ne(0)
            & ~tem_liquidacao
        )
        | (
            validos["valor_pago"].ne(0)
            & ~tem_pagamento
        )
        | (tem_pagamento & ~tem_liquidacao)
    )

    for chave, grupo in validos.loc[
        cobertura_insuficiente
    ].groupby(CHAVE):

        financeiros_inconclusivos.add(chave)

        emitir(
            "DES-C06",
            chave,
            "Conciliacao financeira limitada por "
            "anulacoes, valores ausentes, negativos "
            "ou identificadores incompletos.",
            {
                "quantidade_registros": len(grupo)
            }
        )

    # ==================================================
    # 6. CONSISTENCIA FINANCEIRA
    # ==================================================

    empenhado = grupos["valor_empenho"].first()

    liquidado = liq.groupby(
        CHAVE
    )["valor_liq"].sum(min_count=1)

    pago = pag.groupby(
        CHAVE
    )["valor_pago"].sum(min_count=1)

    financeiro = pd.DataFrame({
        "empenhado": empenhado
    })

    financeiro["liquidado"] = (
        liquidado.reindex(
            financeiro.index,
            fill_value=0
        )
    )

    financeiro["pago"] = (
        pago.reindex(
            financeiro.index,
            fill_value=0
        )
    )

    comparaveis = financeiro.loc[
        ~financeiro.index.isin(
            financeiros_inconclusivos
        )
    ].dropna()

    regras_financeiras = [
        (
            "DES-F01",
            "liquidado",
            "empenhado",
            "Liquidacao superior ao empenho registrado."
        ),
        (
            "DES-F02",
            "pago",
            "liquidado",
            "Pagamento superior a liquidacao registrada."
        ),
        (
            "DES-F03",
            "pago",
            "empenhado",
            "Pagamento superior ao empenho registrado."
        )
    ]

    for regra, campo_a, campo_b, descricao in regras_financeiras:

        diferencas = (
            comparaveis[campo_a]
            - comparaveis[campo_b]
        ).round(2)

        ocorrencias = comparaveis.loc[
            diferencas > TOLERANCIA
        ]

        for chave, linha in ocorrencias.iterrows():

            emitir(
                regra,
                chave,
                descricao,
                {
                    campo: round(float(valor), 2)
                    for campo, valor in linha.items()
                },
                prioridade="alta",
                diferenca=float(diferencas.loc[chave])
            )

    # ==================================================
    # 7. CONSOLIDACAO
    # ==================================================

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

    chaves_validas_com_alertas = {
        chave for chave in chaves_com_alertas
        if all(v is not None for v in chave)
    }

    resultado = {
        "status": (
            "sem_dados"
            if dados.empty
            else "ok"
        ),
        "ano": ano,
        "codigo_unidade": codigo_unidade,
        "fonte": FONTE,
        "versao": VERSAO,
        "registros_analisados": len(dados),
        "registros_com_chave_invalida": len(invalidos),
        "empenhos_analisados": len(identidade),
        "empenhos_com_alertas": len(
            chaves_validas_com_alertas
        ),
        "empenhos_financeiramente_comparaveis": len(
            comparaveis
        ),
        "empenhos_financeiramente_inconclusivos": len(
            identidade
        ) - len(comparaveis),
        "total_alertas": len(alertas),
        "alertas_por_regra": dict(
            sorted(contagem.items())
        ),
        "ocorrencias": alertas[:limite],
        "resultados_limitados": len(alertas) > limite,
        "validacao_contabil": "pendente",
        "observacao": (
            "Auditoria exploratoria por exercicio de "
            "referencia. A consolidacao por identificador "
            "documental e a interpretacao das datas "
            "dependem da validacao da fonte. "
            "Alertas nao comprovam irregularidades."
        )
    }

    # Verifica compatibilidade com APIs e interfaces.
    json.dumps(resultado, allow_nan=False)

    return resultado