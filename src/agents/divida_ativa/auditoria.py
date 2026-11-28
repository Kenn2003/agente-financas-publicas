import json
from collections import Counter

import pandas as pd

from .loader import carregar_divida_ativa


VERSAO = "1.0.0"
FONTE = "relatorio_dívida_ativa.csv"


def executar_auditoria_divida_ativa(
    ano: int | None = None,
    limite: int = 100,
    df: pd.DataFrame | None = None
) -> dict:

    if ano is not None and type(ano) is not int:
        raise ValueError("Ano invalido.")

    if type(limite) is not int or limite < 1:
        raise ValueError("Limite invalido.")

    dados = (
        carregar_divida_ativa().copy()
        if df is None
        else df.copy()
    )

    dados = dados[
        ["valor_divida", "data_inscricao"]
    ].reset_index(drop=True)

    dados["valor_divida"] = pd.to_numeric(
        dados["valor_divida"],
        errors="coerce"
    ).replace(
        [float("inf"), float("-inf")],
        float("nan")
    )

    dados["data_inscricao"] = pd.to_datetime(
        dados["data_inscricao"],
        errors="coerce"
    )

    dados["ano"] = dados["data_inscricao"].dt.year
    dados["mes"] = dados["data_inscricao"].dt.month

    sem_ano = int(dados["ano"].isna().sum())

    if ano is not None:
        dados = dados.loc[
            dados["ano"].eq(ano)
        ].copy()

    valores = dados["valor_divida"]
    datas = dados["data_inscricao"]

    ocorrencias = []
    registros_alertados = set()

    def emitir(regra, mascara, descricao):

        for indice in dados.index[mascara]:

            registros_alertados.add(indice)

            ocorrencias.append({
                "regra": regra,
                "dominio": "divida_ativa",
                "ano": ano,
                "chave": {
                    "indice_registro": int(indice)
                },
                "descricao": descricao,
                "prioridade": "media",
                "diferenca": None,
                "evidencia": {
                    "campo": (
                        "data_inscricao"
                        if regra == "DIV-T01"
                        else "valor_divida"
                    )
                },
                "fonte": FONTE,
                "versao_regra": VERSAO,
                "validacao_contabil": "pendente"
            })

    # ==========================================
    # REGRAS DE AUDITORIA
    # ==========================================

    emitir(
        "DIV-F01",
        valores.isna(),
        "Valor da divida ausente ou invalido."
    )

    emitir(
        "DIV-F02",
        valores.lt(0),
        "Valor negativo exige verificacao documental."
    )

    emitir(
        "DIV-T01",
        datas.isna(),
        "Data de inscricao ausente ou invalida."
    )

    # ==========================================
    # INDICADORES
    # ==========================================

    completos = dados.dropna(
        subset=["valor_divida", "data_inscricao"]
    )

    coincidencias = completos.duplicated(
        subset=["valor_divida", "data_inscricao"],
        keep=False
    )

    repeticoes = completos.duplicated(
        subset=["valor_divida", "data_inscricao"]
    )

    total = valores.sum(min_count=1)

    indicadores = {

        "DIV-I01": {
            "valores_ausentes": int(
                valores.isna().sum()
            ),
            "valores_negativos": int(
                valores.lt(0).sum()
            ),
            "valores_zerados": int(
                valores.eq(0).sum()
            ),
            "valores_positivos": int(
                valores.gt(0).sum()
            ),
            "valor_total_registrado": (
                None if pd.isna(total)
                else round(float(total), 2)
            )
        },

        "DIV-I02": {
            "registros_com_coincidencias": int(
                coincidencias.sum()
            ),
            "repeticoes_alem_primeiro_registro": int(
                repeticoes.sum()
            ),
            "observacao": (
                "Coincidencias de valor e data nao "
                "comprovam duplicidade de inscricao."
            )
        },

        "DIV-I03": {
            "datas_ausentes": int(
                datas.isna().sum()
            ),
            "primeira_inscricao": (
                None if datas.dropna().empty
                else datas.min().date().isoformat()
            ),
            "ultima_inscricao": (
                None if datas.dropna().empty
                else datas.max().date().isoformat()
            ),
            "distribuicao_anual": {
                str(int(k)): int(v)
                for k, v in dados["ano"]
                .value_counts().sort_index().items()
            },
            "distribuicao_mensal": {
                str(k): int(v)
                for k, v in datas.dropna()
                .dt.strftime("%Y-%m")
                .value_counts().sort_index().items()
            }
        }
    }

    ocorrencias.sort(
        key=lambda item: (
            item["regra"],
            item["chave"]["indice_registro"]
        )
    )

    resultado = {
        "status": (
            "sem_dados" if dados.empty else "ok"
        ),
        "ano": ano,
        "criterio_temporal": "ano_da_inscricao",
        "fonte": FONTE,
        "versao": VERSAO,
        "registros_analisados": len(dados),
        "registros_sem_ano_na_base": sem_ano,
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
        "cobranca_autorizada": False,
        "observacao": (
            "Auditoria preliminar de registros. "
            "O indice identifica apenas a posicao na base. "
            "Nao identifica contribuintes. "
            "Valores registrados nao representam "
            "necessariamente saldo atualizado. "
            "O ano de inscricao nao equivale ao "
            "exercicio tributario de origem. "
            "Registros sem data nao integram filtros anuais. "
            "A auditoria nao autoriza medidas de cobranca."
        )
    }

    json.dumps(resultado, allow_nan=False)

    return resultado
