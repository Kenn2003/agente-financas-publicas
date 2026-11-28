import pandas as pd

from .loader import carregar_contratos
from collections import Counter
import json

from .loader import ARQUIVO, COLUNAS_DATAS

def _valor(valor):
    if pd.isna(valor):
        return None
    return round(float(valor), 2)


def analisar_aditivos(ano: int):
    """
    Analisa os aditivos associados aos contratos
    originais do ano informado.

    Não interpreta a soma dos aditivos como
    acréscimo contratual líquido.
    """
    df = carregar_contratos()

    chaves = set(
        df.loc[
            (df["tipo"] == "Contrato")
            & (df["ano"] == int(ano)),
            "chave_contrato",
        ]
    )

    aditivos = df[
        (df["tipo"] == "Aditivo")
        & df["chave_contrato"].isin(chaves)
    ]

    valores = aditivos["valor"]

    return {
        "status": "ok",
        "ano_contrato_original": int(ano),
        "total_aditivos": int(len(aditivos)),
        "contratos_com_aditivos": int(
            aditivos["chave_contrato"].nunique()
        ),
        "aditivos_com_valor": int(
            valores.notna().sum()
        ),
        "aditivos_sem_valor": int(
            valores.isna().sum()
        ),
        "soma_valores_informados": _valor(
            valores.sum(min_count=1)
        ),
        "observacao": (
            "A soma representa os valores informados "
            "nos registros de aditivos. Não corresponde "
            "necessariamente ao acréscimo líquido nem "
            "ao valor atualizado dos contratos."
        ),
    }


def analisar_vigencias(
    ano: int,
    data_referencia: str = None,
):
    """
    Analisa a vigência dos contratos originais
    na data de referência.

    Utiliza a data de término mais recente
    entre os registros vinculados, como
    indicador preliminar.
    """
    df = carregar_contratos()

    referencia = (
        pd.Timestamp(data_referencia)
        if data_referencia
        else pd.Timestamp.today().normalize()
    )

    originais = df[
        (df["tipo"] == "Contrato")
        & (df["ano"] == int(ano))
    ].copy()

    eventos = df[
        df["chave_contrato"].isin(
            originais["chave_contrato"]
        )
    ]

    ultimos_fins = eventos.groupby(
        "chave_contrato"
    )["fim_vigencia"].max()

    originais["fim_considerado"] = (
        originais["chave_contrato"].map(ultimos_fins)
    )

    encerrados_prazo = (
        originais["fim_considerado"] < referencia
    )

    futuros = (
        originais["fim_considerado"] >= referencia
    )

    atipicos = (
        originais["fim_considerado"].dt.year > 2100
    )

    return {
        "status": "ok",
        "ano_contrato_original": int(ano),
        "data_referencia": referencia.strftime(
            "%Y-%m-%d"
        ),
        "total_contratos": int(len(originais)),
        "termino_anterior_referencia": int(
            encerrados_prazo.sum()
        ),
        "termino_na_referencia_ou_posterior": int(
            futuros.sum()
        ),
        "vigencias_atipicas_apos_2100": int(
            atipicos.sum()
        ),
        "observacao": (
            "Indicadores baseados nas datas registradas. "
            "A data máxima entre os eventos não comprova "
            "vigência jurídica atual. Distratos, rescisões "
            "e alterações contratuais exigem análise "
            "documental."
        ),
    }



VERSAO = "1.0.0"
FONTE = "atual_contratos.csv"

COLUNAS_AUDITORIA = [
    "id",
    "chave_contrato",
    "ano",
    "orgao_id",
    "tipo",
    "valor",
    "data_firmatura",
    "inicio_vigencia",
    "fim_vigencia",
    "data_publicacao",
    "fiscal_contrato",
    "licitacao"
]


def _serializar(valor):

    if pd.isna(valor):
        return None

    if isinstance(valor, pd.Timestamp):
        return valor.strftime("%Y-%m-%d")

    if hasattr(valor, "item"):
        return valor.item()

    return valor


def _preparar_auditoria(df=None):

    dados = (
        pd.read_csv(
            ARQUIVO,
            usecols=COLUNAS_AUDITORIA,
            dtype={
                "id": "string",
                "chave_contrato": "string"
            },
            low_memory=False
        )
        if df is None
        else df[COLUNAS_AUDITORIA].copy()
    )

    dados = dados.reset_index(drop=True)

    for coluna in [
        "id",
        "chave_contrato",
        "tipo"
    ]:

        dados[coluna] = (
            dados[coluna]
            .astype("string")
            .str.strip()
            .replace("", pd.NA)
        )

    for coluna in COLUNAS_DATAS:

        dados[coluna] = pd.to_datetime(
            dados[coluna],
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

    dados["ano"] = pd.to_numeric(
        dados["ano"],
        errors="coerce"
    )

    dados["ano_movimentacao"] = (
        dados["data_firmatura"].dt.year
    )

    return dados


def executar_auditoria_contratos(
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
        campos_extras=()
    ):

        campos = [
            "id",
            "chave_contrato",
            "ano",
            "orgao_id",
            "tipo"
        ]

        for indice, linha in dados.loc[
            mascara.fillna(False)
        ].iterrows():

            registros_alertados.add(indice)

            ocorrencias.append({
                "regra": regra,
                "dominio": "contratos",
                "ano": ano,
                "chave": {
                    campo: _serializar(linha[campo])
                    for campo in campos
                },
                "descricao": descricao,
                "prioridade": prioridade,
                "diferenca": None,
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

    ids_duplicados = base.loc[
        base["id"].notna()
        & base["id"].duplicated(keep=False),
        "id"
    ]

    emitir(
        "CTR-C01",
        dados["id"].isin(ids_duplicados),
        "Identificador repetido na base.",
        "alta"
    )

    originais = base.loc[
        base["tipo"].eq("Contrato")
        & base["chave_contrato"].notna()
    ]

    chaves_originais = set(
        originais["chave_contrato"]
    )

    eventos = dados["tipo"].isin(
        ["Aditivo", "Distrato"]
    )

    emitir(
        "CTR-C02",
        eventos
        & dados["chave_contrato"].notna()
        & ~dados["chave_contrato"].isin(
            chaves_originais
        ),
        "Evento sem contrato original localizado.",
        "alta"
    )

    chaves_duplicadas = originais.loc[
        originais.duplicated(
            "chave_contrato",
            keep=False
        ),
        "chave_contrato"
    ]

    emitir(
        "CTR-C03",
        dados["tipo"].eq("Contrato")
        & dados["chave_contrato"].isin(
            chaves_duplicadas
        ),
        "Mais de um contrato original com a mesma chave.",
        "alta"
    )

    emitir(
        "CTR-C04",
        dados[
            ["id", "chave_contrato", "orgao_id"]
        ].isna().any(axis=1),
        "Identificador obrigatorio ausente.",
        "alta"
    )

    emitir(
        "CTR-C05",
        ~dados["tipo"].isin(
            ["Contrato", "Aditivo", "Distrato"]
        ),
        "Tipo de instrumento desconhecido.",
        "alta"
    )

    # ==========================================
    # 2. CONSISTENCIA TEMPORAL
    # ==========================================

    emitir(
        "CTR-T01",
        dados["fim_vigencia"].lt(
            dados["inicio_vigencia"]
        ),
        "Fim da vigencia anterior ao inicio.",
        "alta",
        ["inicio_vigencia", "fim_vigencia"]
    )

    emitir(
        "CTR-T02",
        dados[list(COLUNAS_DATAS)]
        .isna().any(axis=1)
        | dados["fim_vigencia"].dt.year.gt(2100),
        "Data ausente, invalida ou atipica.",
        "media",
        COLUNAS_DATAS
    )

    originais_unicos = originais.loc[
        ~originais.duplicated(
            "chave_contrato",
            keep=False
        )
    ]

    mapa_assinaturas = (
        originais_unicos.set_index(
            "chave_contrato"
        )["data_firmatura"]
    )

    if mapa_assinaturas.empty:

        dados["assinatura_original"] = pd.Series(
            pd.NaT,
            index=dados.index,
            dtype=dados["data_firmatura"].dtype
        )
    
    else:
    
        dados["assinatura_original"] = (
            dados["chave_contrato"].map(
                mapa_assinaturas
            )
        )

    emitir(
        "CTR-T03",
        eventos
        & dados["data_firmatura"].lt(
            dados["assinatura_original"]
        ),
        "Evento assinado antes do contrato original.",
        "alta",
        ["data_firmatura", "assinatura_original"]
    )

    emitir(
        "CTR-T04",
        dados["data_publicacao"].lt(
            dados["data_firmatura"]
        ),
        "Publicacao anterior a assinatura.",
        "media",
        ["data_publicacao", "data_firmatura"]
    )

    # ==========================================
    # 3. CONSISTENCIA FINANCEIRA
    # ==========================================

    contratos = dados["tipo"].eq("Contrato")

    emitir(
        "CTR-F01",
        contratos & dados["valor"].isna(),
        "Contrato original sem valor valido informado.",
        "alta"
    )

    emitir(
        "CTR-F02",
        dados["valor"].lt(0),
        "Valor negativo exige verificacao da natureza.",
        "media",
        ["valor"]
    )

    # ==========================================
    # 4. INDICADORES ANALITICOS
    # ==========================================

    aditivos = dados.loc[
        dados["tipo"].eq("Aditivo")
    ]

    distratos = dados.loc[
        dados["tipo"].eq("Distrato")
    ]

    interanuais = dados.loc[
        dados["ano_movimentacao"].gt(
            dados["ano"]
        )
    ]

    indicadores = {

        "CTR-I01": {
            "registros_interanuais": len(interanuais),
            "distribuicao_por_tipo": (
                interanuais["tipo"]
                .value_counts().to_dict()
            ),
            "assinaturas_anteriores_ano_origem": int(
                dados["ano_movimentacao"]
                .lt(dados["ano"]).sum()
            ),
            "inicio_anterior_assinatura_contratos": int(
                (
                    contratos
                    & dados["inicio_vigencia"].lt(
                        dados["data_firmatura"]
                    )
                ).sum()
            ),
            "inicio_anterior_assinatura_distratos": int(
                distratos["inicio_vigencia"].lt(
                    distratos["data_firmatura"]
                ).sum()
            )
        },

        "CTR-I02": {
            "contratos_originais": int(
                contratos.sum()
            ),
            "total_aditivos": len(aditivos),
            "total_distratos": len(distratos),
            "aditivos_com_valor": int(
                aditivos["valor"].notna().sum()
            ),
            "aditivos_sem_valor": int(
                aditivos["valor"].isna().sum()
            ),
            "soma_valores_informados_aditivos": _valor(
                aditivos["valor"].sum(min_count=1)
            ),
            "valor_total_original": _valor(
                dados.loc[
                    contratos, "valor"
                ].sum(min_count=1)
            ),
            "observacao": (
                "Valores de aditivos nao representam "
                "necessariamente acrescimos liquidos."
            )
        },

        "CTR-I03": {
            "registros_sem_fiscal_informado": int(
                dados["fiscal_contrato"].isna().sum()
            ),
            "contratos_sem_fiscal_informado": int(
                (
                    contratos
                    & dados["fiscal_contrato"].isna()
                ).sum()
            )
        },

        "CTR-I04": {
            "registros_sem_referencia_licitacao": int(
                dados["licitacao"].isna().sum()
            ),
            "contratos_sem_referencia_licitacao": int(
                (
                    contratos
                    & dados["licitacao"].isna()
                ).sum()
            )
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
            item["regra"],
            str(item["chave"]["id"])
        )
    )

    resultado = {
        "status": (
            "sem_dados" if dados.empty else "ok"
        ),
        "ano": ano,
        "criterio_temporal": "ano_original_da_base",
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
            "Auditoria preliminar de registros "
            "contratuais. Os alertas nao comprovam "
            "irregularidade administrativa. "
            "A ausencia de informacao na base "
            "nao comprova ausencia documental. "
            "Nao representa certificacao de vigencia "
            "juridica ou valor contratual atualizado."
        )
    }

    json.dumps(resultado, allow_nan=False)

    return resultado


def auditar_contratos(
    ano: int,
    limite: int = 20
) -> dict:
    """
    Audita contratos, aditivos e distratos pelo
    ano de origem registrado na base.

    Retorna alertas cadastrais, temporais e
    financeiros sem expor dados pessoais.
    """

    return executar_auditoria_contratos(
        ano=ano,
        limite=limite
    )

