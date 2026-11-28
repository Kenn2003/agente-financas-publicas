import json

import pandas as pd
import pytest

from pandas.testing import assert_frame_equal

from src.agents.despesas.auditoria_atual import (
    auditar_despesas_atuais,
    VERSAO,
)


# ==================================================
# DADOS SINTETICOS
# ==================================================

def registro(
    tipo=0,
    valor=1000.0,
    ano=2024,
    **alteracoes
):

    numeros = {
        0: "150",
        1: "150.1",
        2: "150.1.1"
    }

    movimentos = {
        0: "Empenho",
        1: "Liquidacao",
        2: "Pagamento"
    }

    meses = {
        0: "01",
        1: "02",
        2: "03"
    }

    dados = {
        "chave_empenho": "[150-20240001]",
        "tipo": tipo,
        "orgao_empenho": 3500,
        "orgao": 3500,
        "ano": ano,
        "numero": numeros[tipo],
        "data": f"{ano}-{meses[tipo]}-15",
        "desativado": 0,
        "movimento": movimentos[tipo],
        "valor": valor
    }

    dados.update(alteracoes)

    return dados


def executar(*registros, ano=2024, **kwargs):

    return auditar_despesas_atuais(
        ano=ano,
        df=pd.DataFrame(registros),
        **kwargs
    )


def regras(resultado):

    return resultado["alertas_por_regra"]


def base_interanual():

    chave = "[150-20230001]"

    return [
        registro(
            0, 100000, 2023,
            chave_empenho=chave
        ),
        registro(
            1, 70000, 2023,
            chave_empenho=chave
        ),
        registro(
            2, 50000, 2023,
            chave_empenho=chave
        ),
        registro(
            1, 30000, 2024,
            chave_empenho=chave,
            numero="150.2"
        ),
        registro(
            2, 50000, 2024,
            chave_empenho=chave,
            numero="150.2.1"
        )
    ]


# ==================================================
# 1. CONSISTENCIA FINANCEIRA
# ==================================================

def test_versao():

    assert VERSAO == "1.0.0"


def test_execucao_regular():

    r = executar(
        registro(0),
        registro(1),
        registro(2)
    )

    assert r["status"] == "ok"
    assert r["total_alertas"] == 0
    assert r["empenhos_analisados"] == 1


def test_liquidacao_superior_empenho():

    r = executar(
        registro(0, 1000),
        registro(1, 1200)
    )

    assert regras(r)["DES-F01"] == 1


def test_pagamento_superior_liquidacao():

    r = executar(
        registro(0, 1000),
        registro(1, 800),
        registro(2, 900)
    )

    assert regras(r)["DES-F02"] == 1


def test_pagamento_superior_empenho():

    r = executar(
        registro(0, 1000),
        registro(1, 1000),
        registro(2, 1200)
    )

    assert regras(r)["DES-F03"] == 1


# ==================================================
# 2. SALDOS INTERANUAIS
# ==================================================

def test_reconstrucao_interanual():

    r = executar(*base_interanual())

    indicadores = r["indicadores_interanuais"]

    assert r["total_alertas"] == 0

    assert r["registros_exercicio"] == 2
    assert r["registros_analisados"] == 5

    assert indicadores[
        "empenhos_interanuais_comparaveis"
    ] == 1

    assert indicadores["DES-RP01"][
        "movimentacoes_interanuais_aparentes"
    ] == 2

    assert indicadores["DES-RP02"][
        "saldo_inicial_liquidar_estimado"
    ] == 30000

    assert indicadores["DES-RP03"][
        "saldo_inicial_pagar_estimado"
    ] == 20000

    assert indicadores["DES-RP07"][
        "saldo_final_liquidar_estimado"
    ] == 0

    assert indicadores["DES-RP07"][
        "saldo_final_pagar_estimado"
    ] == 0


def test_liquidacao_superior_saldo():

    dados = base_interanual()

    dados[3]["valor"] = 40000

    r = executar(*dados)

    assert regras(r)["DES-RP04"] == 1
    assert regras(r)["DES-F01"] == 1


def test_pagamento_superior_saldo():

    dados = base_interanual()

    dados[4]["valor"] = 60000

    r = executar(*dados)

    assert regras(r)["DES-RP05"] == 1
    assert regras(r)["DES-F02"] == 1


def test_saldo_final_positivo():

    dados = base_interanual()

    dados[3]["valor"] = 20000
    dados[4]["valor"] = 30000

    r = executar(*dados)

    indicadores = r["indicadores_interanuais"]

    assert r["total_alertas"] == 0

    assert indicadores["DES-RP07"][
        "saldo_final_liquidar_estimado"
    ] == 10000

    assert indicadores["DES-RP07"][
        "saldo_final_pagar_estimado"
    ] == 10000


def test_excluir_movimentacoes_futuras():

    dados = base_interanual()

    dados.append(
        registro(
            2, 50000, 2025,
            chave_empenho="[150-20230001]",
            numero="150.3.1"
        )
    )

    r = executar(*dados)

    assert r["registros_analisados"] == 5
    assert r["total_alertas"] == 0


# ==================================================
# 3. QUALIDADE DOS DADOS
# ==================================================

def test_origem_nao_localizada():

    r = executar(
        registro(1, 1000),
        registro(2, 1000)
    )

    assert regras(r)["DES-RP09"] == 1

    assert r[
        "empenhos_financeiramente_inconclusivos"
    ] == 1

    assert "DES-F01" not in regras(r)


def test_exercicio_anomalo():

    r = executar(
        registro(
            1,
            chave_empenho="[150-19240001]"
        )
    )

    assert regras(r)["DES-C03"] == 1
    assert regras(r)["DES-RP09"] == 1


def test_origem_incompativel():

    r = executar(
        registro(
            0,
            chave_empenho="[150-20230001]"
        )
    )

    assert regras(r)["DES-C02"] == 1


def test_chave_incompleta():

    r = executar(
        registro(chave_empenho=None)
    )

    assert regras(r)["DES-C04"] == 1
    assert r["registros_com_chave_invalida"] == 1


def test_identificador_repetido():

    r = executar(
        registro(0),
        registro(1, 500),
        registro(1, 500)
    )

    assert regras(r)["DES-C05"] == 1

    assert r[
        "empenhos_financeiramente_inconclusivos"
    ] == 1


def test_valor_negativo():

    r = executar(
        registro(0),
        registro(1, -100)
    )

    assert regras(r)["DES-C06"] == 1


def test_data_incompativel():

    r = executar(
        registro(
            0,
            data="2023-01-15"
        )
    )

    assert regras(r)["DES-T06"] == 1


# ==================================================
# 4. COINCIDENCIAS DOCUMENTAIS
# ==================================================

def test_liquidacoes_coincidentes():

    r = executar(
        registro(0, 1000),
        registro(1, 500),
        registro(
            1, 500,
            numero="150.2"
        )
    )

    assert regras(r)["DES-D01"] == 1

    assert "DES-F01" not in regras(r)


def test_pagamentos_coincidentes():

    r = executar(
        registro(0),
        registro(1),
        registro(2, 500),
        registro(
            2, 500,
            numero="150.1.2"
        )
    )

    assert regras(r)["DES-D02"] == 1

    assert "DES-F02" not in regras(r)


def test_coincidencias_zero():

    r = executar(
        registro(0),
        registro(1, 0),
        registro(
            1, 0,
            numero="150.2"
        )
    )

    assert "DES-D01" not in regras(r)


# ==================================================
# 5. INTERFACE E INTEGRIDADE
# ==================================================

def test_imutabilidade():

    df = pd.DataFrame(base_interanual())

    original = df.copy(deep=True)

    auditar_despesas_atuais(
        ano=2024,
        df=df
    )

    assert_frame_equal(
        df,
        original,
        check_exact=True,
        check_dtype=True
    )


def test_serializacao():

    r = executar(
        registro(0),
        registro(1, 1500)
    )

    assert isinstance(
        json.dumps(r, allow_nan=False),
        str
    )


def test_limite():

    dados = [
        registro(0, 1000),
        registro(1, 1500),
        registro(2, 2000)
    ]

    completo = executar(
        *dados,
        limite=100
    )

    limitado = executar(
        *dados,
        limite=1
    )

    assert (
        completo["total_alertas"]
        == limitado["total_alertas"]
    )

    assert len(limitado["ocorrencias"]) == 1

    assert limitado["resultados_limitados"] is True


@pytest.mark.parametrize(
    "limite",
    [0, -1, None, True, 1.5]
)
def test_limite_invalido(limite):

    with pytest.raises(ValueError):

        executar(
            registro(),
            limite=limite
        )


def test_ano_nao_suportado():

    r = executar(
        registro(),
        ano=2021
    )

    assert r["status"] == "ano_nao_suportado"


def test_filtro_orgao():

    r = executar(
        registro(),
        registro(
            orgao_empenho=2900,
            orgao=2900
        ),
        orgao=3500
    )

    assert r["empenhos_analisados"] == 1


def test_registro_desativado():

    r = executar(
        registro(0),
        registro(
            1, 2000,
            desativado=1
        )
    )

    assert r["registros_exercicio"] == 1
    assert r["total_alertas"] == 0


def test_base_vazia():

    df = pd.DataFrame(
        columns=registro().keys()
    )

    r = auditar_despesas_atuais(
        ano=2024,
        df=df
    )

    assert r["status"] == "sem_dados"
    assert r["total_alertas"] == 0


def test_coluna_ausente():

    df = pd.DataFrame([
        registro()
    ]).drop(columns=["valor"])

    with pytest.raises(ValueError):

        auditar_despesas_atuais(
            ano=2024,
            df=df
        )
