import json

import pandas as pd
import pytest

from pandas.testing import assert_frame_equal

from src.agents.despesas.auditoria_historica import (
    auditar_historico,
    VERSAO,
)


# ==================================================
# DADOS SINTETICOS
# ==================================================

def registro(**alteracoes):

    dados = {
        "id": 1,
        "ano_referencia": 2020,
        "cod_unidade": 3500,
        "empenho": 150,
        "processo": "20200001",
        "ficha": "202001",
        "cod_fonte": "100",
        "data": "2020-01-15",
        "valor_empenho": 1000.0,
        "liquidacao": 1,
        "data_liquidacao": "2020-02-10",
        "valor_liq": 1000.0,
        "numero_pagamento": 1,
        "data_pagamento": "2020-03-10",
        "valor_pago": 1000.0,
        "valor_anulado": 0.0,
    }

    dados.update(alteracoes)

    return dados


def executar(*registros, **kwargs):

    return auditar_historico(
        df=pd.DataFrame(registros),
        **kwargs
    )


def regras(resultado):

    return resultado["alertas_por_regra"]


# ==================================================
# 1. CONTROLE DA VERSAO
# ==================================================

def test_versao():

    assert VERSAO == "1.1.0"


# ==================================================
# 2. CONSISTENCIA FINANCEIRA
# ==================================================

def test_empenho_regular():

    r = executar(registro())

    assert r["status"] == "ok"
    assert r["empenhos_analisados"] == 1
    assert r["total_alertas"] == 0
    assert r["empenhos_financeiramente_comparaveis"] == 1


def test_liquidacao_superior_empenho():

    r = executar(
        registro(valor_liq=1200.0)
    )

    assert regras(r)["DES-F01"] == 1


def test_pagamento_superior_liquidacao():

    r = executar(
        registro(
            valor_liq=800.0,
            valor_pago=900.0
        )
    )

    assert regras(r)["DES-F02"] == 1


def test_pagamento_superior_empenho():

    r = executar(
        registro(valor_pago=1200.0)
    )

    assert regras(r)["DES-F03"] == 1


# ==================================================
# 3. COINCIDENCIAS E CONSOLIDACAO
# ==================================================

def test_liquidacoes_coincidentes():

    r = executar(
        registro(
            valor_liq=500.0,
            valor_pago=500.0
        ),
        registro(
            id=2,
            liquidacao=2,
            valor_liq=500.0,
            valor_pago=500.0,
            data_pagamento="2020-03-20"
        )
    )

    assert regras(r)["DES-D01"] == 1
    assert "DES-F01" not in regras(r)

    alerta = next(
        item for item in r["ocorrencias"]
        if item["regra"] == "DES-D01"
    )

    assert alerta["diferenca"] == 500.0
    assert alerta["evidencia"]["quantidade_eventos"] == 2


def test_pagamentos_coincidentes():

    r = executar(
        registro(valor_pago=500.0),
        registro(
            id=2,
            numero_pagamento=2,
            valor_pago=500.0
        )
    )

    assert regras(r)["DES-D02"] == 1
    assert "DES-D01" not in regras(r)
    assert "DES-F01" not in regras(r)
    assert "DES-F02" not in regras(r)


def test_repeticao_mesmo_evento():

    r = executar(
        registro(),
        registro(id=2)
    )

    assert r["total_alertas"] == 0


def test_eventos_zero_nao_geram_coincidencia():

    r = executar(
        registro(
            valor_liq=0.0,
            valor_pago=0.0
        ),
        registro(
            id=2,
            liquidacao=2,
            valor_liq=0.0,
            valor_pago=0.0
        )
    )

    assert "DES-D01" not in regras(r)
    assert "DES-D02" not in regras(r)


# ==================================================
# 4. QUALIDADE DOS IDENTIFICADORES
# ==================================================

def test_colisao_identidade():

    r = executar(
        registro(),
        registro(
            id=2,
            processo="20200002",
            ficha="202002"
        )
    )

    assert regras(r)["DES-C01"] == 1
    assert r["empenhos_financeiramente_inconclusivos"] == 1
    assert "DES-F01" not in regras(r)


def test_chave_incompleta():

    r = executar(
        registro(empenho=None)
    )

    assert regras(r)["DES-C04"] == 1
    assert r["registros_com_chave_invalida"] == 1


def test_evento_com_valores_divergentes():

    r = executar(
        registro(),
        registro(
            id=2,
            valor_liq=1200.0
        )
    )

    assert regras(r)["DES-C05"] == 1
    assert r["empenhos_financeiramente_inconclusivos"] == 1
    assert "DES-F01" not in regras(r)


def test_anulacao_limita_conciliacao():

    r = executar(
        registro(valor_anulado=100.0)
    )

    assert regras(r)["DES-C06"] == 1
    assert r["empenhos_financeiramente_inconclusivos"] == 1


# ==================================================
# 5. CONSISTENCIA TEMPORAL
# ==================================================

def test_liquidacao_anterior_empenho():

    r = executar(
        registro(data_liquidacao="2020-01-10")
    )

    assert regras(r)["DES-T01"] == 1


def test_pagamento_anterior_liquidacao():

    r = executar(
        registro(data_pagamento="2020-02-01")
    )

    assert regras(r)["DES-T02"] == 1


def test_pagamento_anterior_empenho():

    r = executar(
        registro(data_pagamento="2020-01-10")
    )

    assert regras(r)["DES-T03"] == 1


def test_liquidacao_sem_data():

    r = executar(
        registro(data_liquidacao=None)
    )

    assert regras(r)["DES-T04"] == 1


def test_pagamento_sem_data():

    r = executar(
        registro(data_pagamento=None)
    )

    assert regras(r)["DES-T05"] == 1


def test_regressao_bug_datas_iso():

    # Datas ambiguas quando interpretadas
    # incorretamente com dayfirst=True.

    r = executar(
        registro(
            data="2020-02-01",
            data_liquidacao="2020-03-01",
            data_pagamento="2020-04-01"
        )
    )

    assert r["total_alertas"] == 0


# ==================================================
# 6. INTEGRIDADE E INTERFACE
# ==================================================

def test_imutabilidade():

    df = pd.DataFrame([
        registro(),
        registro(id=2)
    ])

    original = df.copy(deep=True)

    auditar_historico(df=df)

    assert_frame_equal(
        df,
        original,
        check_dtype=True,
        check_exact=True
    )


def test_serializacao_json():

    r = executar(
        registro(valor_liq=1200.0)
    )

    serializado = json.dumps(
        r,
        allow_nan=False
    )

    assert isinstance(serializado, str)


def test_limite_nao_reduz_analise():

    df = pd.DataFrame([
        registro(
            valor_liq=1500.0,
            valor_pago=2000.0
        )
    ])

    completo = auditar_historico(
        df=df,
        limite=100
    )

    limitado = auditar_historico(
        df=df,
        limite=1
    )

    assert completo["total_alertas"] == limitado["total_alertas"]
    assert completo["alertas_por_regra"] == limitado["alertas_por_regra"]
    assert len(limitado["ocorrencias"]) == 1
    assert limitado["resultados_limitados"] is True


@pytest.mark.parametrize(
    "limite",
    [0, -1, 1.5, None, True]
)
def test_limite_invalido(limite):

    with pytest.raises(ValueError):

        executar(
            registro(),
            limite=limite
        )


def test_filtro_exercicio():

    r = executar(
        registro(),
        registro(
            id=2,
            ano_referencia=2021
        ),
        ano=2020
    )

    assert r["registros_analisados"] == 1


def test_filtro_unidade():

    r = executar(
        registro(),
        registro(
            id=2,
            cod_unidade=2900
        ),
        codigo_unidade=3500
    )

    assert r["registros_analisados"] == 1


def test_base_vazia():

    df = pd.DataFrame(
        columns=registro().keys()
    )

    r = auditar_historico(df=df)

    assert r["status"] == "sem_dados"
    assert r["total_alertas"] == 0


def test_coluna_obrigatoria_ausente():

    df = pd.DataFrame([
        registro()
    ]).drop(columns=["empenho"])

    with pytest.raises(ValueError):

        auditar_historico(df=df)
