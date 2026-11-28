from collections import Counter
import json

import pandas as pd

from .loader_atual import carregar_despesas_atuais


VERSAO = "1.0.0"
FONTE = "atual_despesas.csv"
TOLERANCIA = 0.01

ANO_MINIMO = 2022
ANO_MAXIMO = 2026

CHAVE = [
    "orgao_empenho",
    "chave_empenho"
]

COLUNAS = [
    "chave_empenho",
    "tipo",
    "orgao_empenho",
    "orgao",
    "ano",
    "numero",
    "data",
    "desativado",
    "movimento",
    "valor"
]


def _serializar(valor):

    if pd.isna(valor):
        return None

    if isinstance(valor, pd.Timestamp):
        return valor.isoformat()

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


def _preparar_base(df):

    ausentes = set(COLUNAS) - set(df.columns)

    if ausentes:
        raise ValueError(
            f"Colunas ausentes: {sorted(ausentes)}"
        )

    dados = df[COLUNAS].copy()

    dados["data"] = pd.to_datetime(
        dados["data"],
        format="ISO8601",
        errors="coerce"
    )

    dados["valor"] = pd.to_numeric(
        dados["valor"],
        errors="coerce"
    ).replace(
        [float("inf"), float("-inf")],
        float("nan")
    )

    for coluna in [
        "ano",
        "tipo",
        "orgao",
        "orgao_empenho",
        "desativado"
    ]:

        dados[coluna] = pd.to_numeric(
            dados[coluna],
            errors="coerce"
        )

    for coluna in ["chave_empenho", "numero"]:

        dados[coluna] = (
            dados[coluna]
            .astype("string")
            .str.strip()
            .replace("", pd.NA)
        )

    dados["ano_movimentacao"] = (
        dados["data"].dt.year.astype("Int64")
    )

    dados["ano_origem_estimado"] = pd.to_numeric(
        dados["chave_empenho"].str.extract(
            r"^\[\d+-((?:19|20)\d{2})\d+\]$"
        )[0],
        errors="coerce"
    ).astype("Int64")

    return dados


def auditar_despesas_atuais(
    ano: int,
    orgao: int | None = None,
    limite: int = 100,
    df: pd.DataFrame | None = None
) -> dict:

    if type(ano) is not int:
        raise ValueError("Ano deve ser inteiro.")

    if not ANO_MINIMO <= ano <= ANO_MAXIMO:
        return {
            "status": "ano_nao_suportado",
            "ano": ano,
            "fonte": FONTE,
            "versao": VERSAO
        }

    if type(limite) is not int or limite < 1:
        raise ValueError(
            "Limite deve ser um inteiro positivo."
        )

    origem = (
        carregar_despesas_atuais()
        if df is None
        else df
    )

    dados = _preparar_base(origem)

    dados = dados.loc[
        dados["desativado"].eq(0)
        & dados["tipo"].isin([0, 1, 2])
        & dados["ano"].between(ANO_MINIMO, ano)
    ].copy()

    if orgao is not None:

        dados = dados.loc[
            dados["orgao_empenho"].eq(orgao)
        ].copy()

    atual = dados.loc[
        dados["ano"].eq(ano)
    ].copy()

    alertas = []
    contagem = Counter()

    chaves_com_alertas = set()
    inconclusivos = set()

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
            "base": "atual",
            "ano": ano,
            "chave": dict(zip(CHAVE, chave)),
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

    invalidos = atual.loc[
        atual[CHAVE].isna().any(axis=1)
    ]

    if not invalidos.empty:

        emitir(
            "DES-C04",
            (None, None),
            "Registros com identificadores incompletos.",
            {
                "quantidade": len(invalidos),
                "amostra": _registros(
                    invalidos.head(20),
                    CHAVE + ["numero", "data", "valor"]
                )
            },
            prioridade="alta"
        )

    validos = dados.loc[
        ~dados[CHAVE].isna().any(axis=1)
    ].copy()

    # Seleciona empenhos movimentados no exercicio,
    # preservando suas movimentacoes anteriores.

    chaves_alvo = validos.loc[
        validos["ano"].eq(ano),
        CHAVE
    ].drop_duplicates()

    historico = validos.merge(
        chaves_alvo,
        on=CHAVE,
        how="inner",
        validate="many_to_one"
    )

    atual_valido = historico.loc[
        historico["ano"].eq(ano)
    ].copy()

    anteriores = historico.loc[
        historico["ano"].lt(ano)
    ].copy()

    # ==============================================
    # 2. CONSISTENCIA TEMPORAL E ORIGEM
    # ==============================================

    origem_invalida = (
        historico["ano_origem_estimado"].isna()
        | historico["ano_origem_estimado"].lt(
            ANO_MINIMO
        )
        | historico["ano_origem_estimado"].gt(
            historico["ano"]
        )
    )

    datas_inconsistentes = (
        historico["data"].isna()
        | historico["ano_movimentacao"].ne(
            historico["ano"]
        ).fillna(True)
    )

    empenhos_origem_incompativel = (
        historico["tipo"].eq(0)
        & historico["ano_origem_estimado"].ne(
            historico["ano"]
        ).fillna(True)
    )

    regras_qualidade = [
        (
            "DES-C03",
            origem_invalida,
            "Exercicio estimado de origem "
            "invalido ou fora da cobertura."
        ),
        (
            "DES-C02",
            empenhos_origem_incompativel,
            "Exercicio estimado incompativel "
            "com o registro de empenho."
        ),
        (
            "DES-T06",
            datas_inconsistentes,
            "Data ausente ou incompativel "
            "com o exercicio da movimentacao."
        )
    ]

    for regra, mascara, descricao in regras_qualidade:

        ocorrencias = historico.loc[mascara]

        for chave, grupo in ocorrencias.groupby(CHAVE):

            inconclusivos.add(chave)

            emitir(
                regra,
                chave,
                descricao,
                {
                    "quantidade_registros": len(grupo),
                    "registros": _registros(
                        grupo.head(20),
                        [
                            "ano",
                            "ano_origem_estimado",
                            "tipo",
                            "numero",
                            "data",
                            "valor"
                        ]
                    )
                },
                prioridade="alta"
            )

    # ==============================================
    # 3. IDENTIFICADORES DOCUMENTAIS
    # ==============================================

    chave_evento = CHAVE + [
        "orgao",
        "tipo",
        "numero"
    ]

    eventos_identificados = historico.loc[
        historico["numero"].notna()
        & historico["orgao"].notna()
    ]

    repetidos = eventos_identificados.loc[
        eventos_identificados.duplicated(
            subset=chave_evento,
            keep=False
        )
    ]

    for indice, grupo in repetidos.groupby(
        chave_evento,
        dropna=False
    ):

        chave = indice[:2]

        inconclusivos.add(chave)

        emitir(
            "DES-C05",
            chave,
            "Identificador documental repetido "
            "ou ambiguo na base atual.",
            {
                "quantidade_registros": len(grupo),
                "datas_distintas": int(
                    grupo["data"].nunique()
                ),
                "valores_distintos": int(
                    grupo["valor"].nunique()
                ),
                "registros": _registros(
                    grupo.head(20),
                    [
                        "orgao",
                        "tipo",
                        "numero",
                        "data",
                        "valor"
                    ]
                )
            },
            prioridade="alta"
        )

    # Nenhum registro e excluido automaticamente.

    # ==============================================
    # 4. COBERTURA FINANCEIRA
    # ==============================================

    cobertura_insuficiente = (
        historico["valor"].isna()
        | historico["valor"].lt(0).fillna(False)
        | historico["numero"].isna()
        | historico["orgao"].isna()
    )

    for chave, grupo in historico.loc[
        cobertura_insuficiente
    ].groupby(CHAVE):

        inconclusivos.add(chave)

        emitir(
            "DES-C06",
            chave,
            "Valores ou identificadores limitam "
            "a conciliacao financeira.",
            {
                "quantidade_registros": len(grupo)
            }
        )

    # ==============================================
    # 5. COINCIDENCIAS ENTRE EVENTOS DISTINTOS
    # ==============================================

    def verificar_coincidencias(tipo, regra):

        eventos = atual_valido.loc[
            atual_valido["tipo"].eq(tipo)
            & atual_valido["valor"].gt(0)
            & atual_valido["data"].notna()
            & atual_valido["numero"].notna()
            & atual_valido["orgao"].notna()
        ]

        colunas = CHAVE + [
            "orgao",
            "data",
            "valor"
        ]

        candidatos = eventos.loc[
            eventos.duplicated(
                subset=colunas,
                keep=False
            )
        ]

        for indice, grupo in candidatos.groupby(
            colunas
        ):

            quantidade = grupo["numero"].nunique()

            if quantidade < 2:
                continue

            chave = indice[:2]

            valor = float(indice[-1])

            excedente = round(
                (quantidade - 1) * valor,
                2
            )

            emitir(
                regra,
                chave,
                "Eventos documentais distintos "
                "com data e valor coincidentes.",
                {
                    "quantidade_eventos_distintos": int(
                        quantidade
                    ),
                    "valor_unitario": valor,
                    "valor_excedente_hipotetico": excedente,
                    "registros": _registros(
                        grupo,
                        [
                            "orgao",
                            "numero",
                            "data",
                            "valor"
                        ]
                    )
                },
                diferenca=excedente
            )

    verificar_coincidencias(1, "DES-D01")
    verificar_coincidencias(2, "DES-D02")

    # ==============================================
    # 6. RECONSTRUCAO DOS SALDOS
    # ==============================================

    indice_chaves = pd.MultiIndex.from_frame(
        chaves_alvo[CHAVE]
    )

    def consolidar(base):

        tabela = (
            base.groupby(CHAVE + ["tipo"])["valor"]
            .sum(min_count=1)
            .unstack("tipo", fill_value=0)
            .reindex(
                index=indice_chaves,
                columns=[0, 1, 2],
                fill_value=0
            )
            .rename(columns={
                0: "empenhado",
                1: "liquidado",
                2: "pago"
            })
        )

        return tabela.astype("float64")

    abertura = consolidar(anteriores)
    movimento = consolidar(atual_valido)

    acumulado = abertura + movimento

    financeiro = pd.DataFrame(
        index=indice_chaves
    )

    financeiro["saldo_inicial_liquidar"] = (
        abertura["empenhado"]
        - abertura["liquidado"]
    )

    financeiro["saldo_inicial_pagar"] = (
        abertura["liquidado"]
        - abertura["pago"]
    )

    financeiro["empenhado_exercicio"] = (
        movimento["empenhado"]
    )

    financeiro["liquidado_exercicio"] = (
        movimento["liquidado"]
    )

    financeiro["pago_exercicio"] = (
        movimento["pago"]
    )

    financeiro["empenhado_acumulado"] = (
        acumulado["empenhado"]
    )

    financeiro["liquidado_acumulado"] = (
        acumulado["liquidado"]
    )

    financeiro["pago_acumulado"] = (
        acumulado["pago"]
    )

    financeiro["saldo_final_liquidar"] = (
        acumulado["empenhado"]
        - acumulado["liquidado"]
    )

    financeiro["saldo_final_pagar"] = (
        acumulado["liquidado"]
        - acumulado["pago"]
    )

    financeiro = financeiro.round(2)

    # ==============================================
    # 7. COBERTURA DO EMPENHO DE ORIGEM
    # ==============================================

    origens = (
        historico.groupby(CHAVE)[
            "ano_origem_estimado"
        ].first()
    )

    financeiro["ano_origem_estimado"] = (
        origens.reindex(financeiro.index)
    )

    empenhos_registrados = historico.loc[
        historico["tipo"].eq(0)
        & historico["valor"].gt(0)
        & historico["ano"].eq(
            historico["ano_origem_estimado"]
        ).fillna(False),
        CHAVE
    ].drop_duplicates()

    indice_empenhos = pd.MultiIndex.from_frame(
        empenhos_registrados
    )

    sem_origem = financeiro.loc[
        ~financeiro.index.isin(indice_empenhos)
    ]

    for chave, linha in sem_origem.iterrows():

        inconclusivos.add(chave)

        emitir(
            "DES-RP09",
            chave,
            "Empenho de origem nao localizado "
            "na cobertura disponivel.",
            {
                "ano_origem_estimado": _serializar(
                    linha["ano_origem_estimado"]
                ),
                "liquidado_acumulado": _serializar(
                    linha["liquidado_acumulado"]
                ),
                "pago_acumulado": _serializar(
                    linha["pago_acumulado"]
                )
            }
        )

    comparaveis = financeiro.loc[
        ~financeiro.index.isin(inconclusivos)
    ].dropna()

    # ==============================================
    # 8. CONSISTENCIA FINANCEIRA ACUMULADA
    # ==============================================

    regras_financeiras = [
        (
            "DES-F01",
            "liquidado_acumulado",
            "empenhado_acumulado",
            "Liquidacao superior ao empenhado acumulado."
        ),
        (
            "DES-F02",
            "pago_acumulado",
            "liquidado_acumulado",
            "Pagamento superior ao liquidado acumulado."
        ),
        (
            "DES-F03",
            "pago_acumulado",
            "empenhado_acumulado",
            "Pagamento superior ao empenhado acumulado."
        )
    ]

    def emitir_divergencias(
        regra,
        diferencas,
        descricao
    ):

        diferencas = diferencas.round(2)

        ocorrencias = comparaveis.loc[
            diferencas.gt(TOLERANCIA)
        ]

        for chave, linha in ocorrencias.iterrows():

            emitir(
                regra,
                chave,
                descricao,
                {
                    campo: _serializar(valor)
                    for campo, valor in linha.items()
                },
                prioridade="alta",
                diferenca=float(
                    diferencas.loc[chave]
                )
            )

    for regra, campo_a, campo_b, descricao in regras_financeiras:

        emitir_divergencias(
            regra,
            comparaveis[campo_a]
            - comparaveis[campo_b],
            descricao
        )

    # ==============================================
    # 9. MOVIMENTACOES INTERANUAIS
    # ==============================================

    interanuais = atual_valido.loc[
        atual_valido["ano_origem_estimado"].lt(
            ano
        ).fillna(False)
        & atual_valido["tipo"].isin([1, 2])
    ]

    saldos_anteriores = comparaveis.loc[
        comparaveis["ano_origem_estimado"].lt(ano)
    ]

    # RP04 e RP05 representam a perspectiva
    # dos saldos disponiveis no exercicio.
    # Podem coincidir com F01 e F02.

    for regra, campo, descricao in [
        (
            "DES-RP04",
            "saldo_final_liquidar",
            "Liquidacao superior ao saldo disponivel."
        ),
        (
            "DES-RP05",
            "saldo_final_pagar",
            "Pagamento superior ao saldo disponivel."
        )
    ]:

        diferencas = -saldos_anteriores[campo]

        emitir_divergencias(
            regra,
            diferencas.reindex(comparaveis.index),
            descricao
        )

    def soma_positiva(base, coluna):

        return round(
            float(base[coluna].clip(lower=0).sum()),
            2
        )

    saldo_inicial_liquidar = soma_positiva(
        saldos_anteriores,
        "saldo_inicial_liquidar"
    )

    saldo_inicial_pagar = soma_positiva(
        saldos_anteriores,
        "saldo_inicial_pagar"
    )

    saldos_antigos = saldos_anteriores.loc[
        saldos_anteriores["ano_origem_estimado"].le(
            ano - 2
        )
        & (
            saldos_anteriores["saldo_final_liquidar"].gt(
                TOLERANCIA
            )
            | saldos_anteriores["saldo_final_pagar"].gt(
                TOLERANCIA
            )
        )
    ]

    indicadores_interanuais = {
        "DES-RP01": {
            "movimentacoes_interanuais_aparentes": len(
                interanuais
            ),
            "liquidacoes": int(
                interanuais["tipo"].eq(1).sum()
            ),
            "pagamentos": int(
                interanuais["tipo"].eq(2).sum()
            ),
            "valor_liquidacoes": round(
                float(
                    interanuais.loc[
                        interanuais["tipo"].eq(1),
                        "valor"
                    ].sum()
                ),
                2
            ),
            "valor_pagamentos": round(
                float(
                    interanuais.loc[
                        interanuais["tipo"].eq(2),
                        "valor"
                    ].sum()
                ),
                2
            )
        },
        "DES-RP02": {
            "saldo_inicial_liquidar_estimado":
                saldo_inicial_liquidar
        },
        "DES-RP03": {
            "saldo_inicial_pagar_estimado":
                saldo_inicial_pagar
        },
        "DES-RP06": {
            "empenhos_antigos_com_saldo": len(
                saldos_antigos
            ),
            "saldo_liquidar_estimado": soma_positiva(
                saldos_antigos,
                "saldo_final_liquidar"
            ),
            "saldo_pagar_estimado": soma_positiva(
                saldos_antigos,
                "saldo_final_pagar"
            )
        },
        "DES-RP07": {
            "liquidado_exercicio_origens_anteriores": round(
                float(
                    saldos_anteriores[
                        "liquidado_exercicio"
                    ].sum()
                ),
                2
            ),
            "pago_exercicio_origens_anteriores": round(
                float(
                    saldos_anteriores[
                        "pago_exercicio"
                    ].sum()
                ),
                2
            ),
            "saldo_final_liquidar_estimado": soma_positiva(
                saldos_anteriores,
                "saldo_final_liquidar"
            ),
            "saldo_final_pagar_estimado": soma_positiva(
                saldos_anteriores,
                "saldo_final_pagar"
            )
        },
        "empenhos_interanuais_comparaveis": len(
            saldos_anteriores
        ),
        "escopo": (
            "Empenhos movimentados no exercicio "
            "com origem anterior e cobertura comparavel."
        ),
        "natureza": (
            "Saldos analiticos estimados; nao "
            "equivalem a restos a pagar oficiais."
        )
    }

    # ==============================================
    # 10. CONSOLIDACAO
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

    chaves_validas_com_alertas = {
        chave
        for chave in chaves_com_alertas
        if all(v is not None for v in chave)
    }

    resultado = {
        "status": (
            "sem_dados"
            if atual.empty
            else "ok"
        ),
        "ano": ano,
        "orgao": orgao,
        "fonte": FONTE,
        "versao": VERSAO,
        "registros_exercicio": len(atual),
        "registros_analisados": len(historico),
        "registros_com_chave_invalida": len(invalidos),
        "empenhos_analisados": len(financeiro),
        "empenhos_com_alertas": len(
            chaves_validas_com_alertas
        ),
        "empenhos_financeiramente_comparaveis": len(
            comparaveis
        ),
        "empenhos_financeiramente_inconclusivos": (
            len(financeiro) - len(comparaveis)
        ),
        "total_alertas": len(alertas),
        "alertas_por_regra": dict(
            sorted(contagem.items())
        ),
        "indicadores_interanuais": indicadores_interanuais,
        "ocorrencias": alertas[:limite],
        "resultados_limitados": len(alertas) > limite,
        "validacao_contabil": "pendente",
        "observacao": (
            "Auditoria exploratoria baseada nas "
            "movimentacoes disponiveis desde 2022. "
            "Nao comprova irregularidades nem substitui "
            "a conciliacao contabil oficial. "
            "Diferencas de regras relacionadas nao "
            "devem ser somadas como prejuizo."
        )
    }

    json.dumps(resultado, allow_nan=False)

    return resultado
