import json

import pandas as pd
import pytest

from src.agents.receitas.auditoria import (
    auditar_receitas,
    VERSAO
)


def registro(**alteracoes):

    dados = {
        "ano": 2024,
        "mes": 1,
        "orgao": 6100,
        "codigo": "1.0.0.0.00.0.0",
        "codigo_original": "1",
        "descricao": "RECEITAS CORRENTES",
        "valor_arrecado_mes": 1000.0,
        "valor_arrecado_periodo": 1000.0
    }

    dados.update(alteracoes)

    return dados


def filho(valor=1000.0, **alteracoes):

    dados = registro(
        codigo="1.1.0.0.00.0.0",
        codigo_original="11",
        descricao="IMPOSTOS E TAXAS",
        valor_arrecado_mes=valor,
        valor_arrecado_periodo=valor
    )

    dados.update(alteracoes)

    return dados


def executar(*registros, **kwargs):

    parametros = {
        "ano": 2024,
        "df": pd.DataFrame(registros)
    }

    parametros.update(kwargs)

    return auditar_receitas(**parametros)


def regras(resultado):

    return resultado["alertas_por_regra"]


def hierarquia(resultado):

    return resultado[
        "indicadores_conciliacao"
    ]["REC-H03"]


def periodo(resultado):

    return resultado[
        "indicadores_conciliacao"
    ]["REC-F01"]


# ==============================================
# IDENTIFICACAO E INTEGRIDADE
# ==============================================

def test_versao():

    assert VERSAO == "1.1.0"


def test_base_regular():

    r = executar(registro(), filho())

    assert r["status"] == "ok"
    assert r["total_alertas"] == 0
    assert hierarquia(r)["grupos_conciliados"] == 1


def test_duplicidade_chave_completa():

    r = executar(registro(), registro(), filho())

    assert regras(r)["REC-C01"] == 1
    assert r["registros_em_duplicidades"] == 2


def test_colisao_normalizada_legitima():

    r = executar(
        registro(),
        filho(),
        filho(codigo_original="110")
    )

    assert "REC-C01" not in regras(r)
    assert r["registros_em_colisoes_normalizadas"] == 2


def test_identificador_ausente():

    r = executar(
        registro(codigo_original=None)
    )

    assert regras(r)["REC-C02"] == 1


def test_valor_ausente():

    r = executar(
        registro(valor_arrecado_mes=None)
    )

    assert regras(r)["REC-C03"] == 1


def test_valor_infinito():

    r = executar(
        registro(valor_arrecado_mes=float("inf"))
    )

    assert regras(r)["REC-C03"] == 1


@pytest.mark.parametrize("mes", [0, 13, 1.5])
def test_mes_invalido(mes):

    r = executar(registro(mes=mes))

    assert regras(r)["REC-C04"] == 1


# ==============================================
# CONCILIACAO MENSAL
# ==============================================

def test_equivalencia_periodo():

    r = executar(registro(), filho())

    assert periodo(r)["registros_equivalentes"] == 2
    assert "REC-F01" not in regras(r)


def test_divergencia_periodo():

    r = executar(
        registro(valor_arrecado_periodo=1200.0),
        filho()
    )

    assert regras(r)["REC-F01"] == 1
    assert periodo(r)["registros_divergentes"] == 1


def test_tolerancia_periodo():

    r = executar(
        registro(valor_arrecado_periodo=1000.04),
        filho()
    )

    assert "REC-F01" not in regras(r)


def test_periodo_nao_e_acumulado_anual():

    r = executar(
        registro(mes=1),
        registro(mes=2),
        filho(mes=1),
        filho(mes=2)
    )

    assert periodo(r)["registros_equivalentes"] == 4
    assert "REC-F01" not in regras(r)


# ==============================================
# HIERARQUIA
# ==============================================

def test_categoria_nao_configurada():

    r = executar(
        registro(
            codigo="9.0.0.0.00.0.0",
            codigo_original="9"
        )
    )

    assert regras(r)["REC-H01"] == 1


def test_amplificacao_hierarquica():

    r = executar(registro(), filho())

    h = r["indicadores_hierarquicos"]["REC-H02"]

    assert h["soma_todos_niveis"] == 2000.0
    assert h["soma_primeiro_nivel_configurado"] == 1000.0
    assert h["fator_amplificacao"] == 2.0


def test_hierarquia_conciliada():

    r = executar(
        registro(),
        filho(600.0),
        filho(
            400.0,
            codigo_original="12",
            codigo="1.2.0.0.00.0.0"
        )
    )

    assert hierarquia(r)["grupos_conciliados"] == 1
    assert "REC-H03" not in regras(r)


def test_hierarquia_divergente():

    r = executar(registro(), filho(1200.0))

    assert regras(r)["REC-H03"] == 1
    assert hierarquia(r)["diferenca_liquida"] == -200.0


def test_hierarquia_sem_filhos():

    r = executar(registro())

    assert hierarquia(r)["grupos_inconclusivos"] == 1
    assert "REC-H03" not in regras(r)


def test_hierarquia_sem_pai():

    r = executar(filho())

    assert hierarquia(r)["grupos_inconclusivos"] == 1
    assert "REC-H03" not in regras(r)


def test_hierarquia_duplicada_inconclusiva():

    r = executar(registro(), filho(), filho())

    assert hierarquia(r)["grupos_inconclusivos"] == 1
    assert "REC-H03" not in regras(r)


def test_hierarquia_valor_invalido():

    r = executar(
        registro(),
        filho(valor_arrecado_mes=None)
    )

    assert hierarquia(r)["grupos_inconclusivos"] == 1


def test_regressao_caso_real_2024():

    r = executar(
        registro(
            mes=9,
            valor_arrecado_mes=-582801.17,
            valor_arrecado_periodo=-582801.17
        ),
        filho(-283742.10, mes=9)
    )

    alerta = r["ocorrencias"][0]

    assert alerta["regra"] == "REC-H03"
    assert alerta["diferenca"] == -299059.07


def test_regressao_caso_real_2026():

    r = executar(
        registro(
            ano=2026,
            orgao=1500,
            valor_arrecado_mes=12140.42,
            valor_arrecado_periodo=12140.42
        ),
        filho(68419.0, ano=2026, orgao=1500),
        ano=2026
    )

    alerta = r["ocorrencias"][0]

    assert alerta["regra"] == "REC-H03"
    assert alerta["diferenca"] == -56278.58


# ==============================================
# COBERTURA E VALORES NEGATIVOS
# ==============================================

def test_receita_negativa_legitima():

    r = executar(
        registro(
            valor_arrecado_mes=-1000.0,
            valor_arrecado_periodo=-1000.0
        ),
        filho(-1000.0)
    )

    assert r["total_alertas"] == 0

    assert r["indicadores_financeiros"]["REC-F02"][
        "registros_negativos_todos_niveis"
    ] == 2


def test_lacuna_interna():

    r = executar(
        registro(mes=1),
        registro(mes=3)
    )

    assert regras(r)["REC-T01"] == 1
    assert r["meses_internos_ausentes"] == [2]


def test_exercicio_parcial():

    r = executar(
        *[registro(mes=m) for m in range(1, 11)]
    )

    assert "REC-T01" not in regras(r)
    assert r["meses_disponiveis"] == list(range(1, 11))


# ==============================================
# CONTRATO DE SAIDA
# ==============================================

def test_filtro_orgao():

    r = executar(
        registro(orgao=6100),
        registro(orgao=1500),
        codigo_orgao=6100
    )

    assert r["registros_analisados"] == 1


def test_filtro_ano():

    r = executar(
        registro(ano=2024),
        registro(ano=2025)
    )

    assert r["registros_analisados"] == 1


def test_limite_ocorrencias():

    r = executar(
        registro(mes=1),
        filho(1200.0, mes=1),
        registro(mes=2),
        filho(1300.0, mes=2),
        limite=1
    )

    assert r["total_alertas"] == 2
    assert len(r["ocorrencias"]) == 1
    assert r["resultados_limitados"] is True


@pytest.mark.parametrize(
    "limite",
    [0, -1, 1.5, True, "10"]
)
def test_limite_invalido(limite):

    with pytest.raises(ValueError):

        executar(registro(), limite=limite)


def test_sem_dados():

    r = executar(registro(ano=2025))

    assert r["status"] == "sem_dados"
    assert r["total_alertas"] == 0


def test_coluna_ausente():

    df = pd.DataFrame([registro()]).drop(
        columns=["codigo_original"]
    )

    with pytest.raises(ValueError):

        auditar_receitas(2024, df=df)


def test_serializacao_json():

    r = executar(registro(), filho(1200.0))

    json.dumps(r, allow_nan=False)


def test_base_original_preservada():

    df = pd.DataFrame([registro(), filho()])

    original = df.copy(deep=True)

    auditar_receitas(2024, df=df)

    pd.testing.assert_frame_equal(df, original)
