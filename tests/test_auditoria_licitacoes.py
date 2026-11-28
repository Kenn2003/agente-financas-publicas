import json

import pandas as pd
import pytest

from src.agents.licitacoes import auditoria as al


def registro(**alteracoes):

    dados = {
        "chave": 100,
        "numero": 10,
        "ano": 2024,
        "orgao_id": 3200,
        "modalidade": "Pregao Eletronico",
        "situacao": "Homologada",
        "valor_estimado": 100000.0,
        "valor_homologado": 90000.0,
        "data_publicacao": "2024-01-01",
        "data_abertura": "2024-01-15",
        "data_homologacao": "2024-02-01"
    }

    dados.update(alteracoes)

    return dados


def executar(*registros, **kwargs):

    parametros = {
        "ano": 2024,
        "df": pd.DataFrame(registros)
    }

    parametros.update(kwargs)

    return al.executar_auditoria_licitacoes(
        **parametros
    )


def regras(resultado):

    return resultado["alertas_por_regra"]


def test_versao():

    assert al.VERSAO == "1.0.0"


def test_registro_regular():

    r = executar(registro())

    assert r["status"] == "ok"
    assert r["total_alertas"] == 0


def test_chave_duplicada():

    r = executar(registro(), registro())

    assert regras(r)["LIC-C01"] == 2

    assert r["indicadores"]["LIC-I02"][
        "registros_comparaveis"
    ] == 0


@pytest.mark.parametrize(
    "chave",
    [None, 0, -1, 1.5, float("inf")]
)
def test_chave_invalida(chave):

    r = executar(registro(chave=chave))

    assert regras(r)["LIC-C02"] == 1


@pytest.mark.parametrize(
    "alteracoes,regra",
    [
        (
            {"valor_homologado": 120000.0},
            "LIC-F01"
        ),
        (
            {"valor_estimado": -100.0},
            "LIC-F02"
        ),
        (
            {"valor_homologado": -100.0},
            "LIC-F02"
        ),
        (
            {"valor_homologado": None},
            "LIC-F03"
        ),
        (
            {"valor_homologado": float("inf")},
            "LIC-F03"
        ),
        (
            {"data_homologacao": "2024-01-10"},
            "LIC-T01"
        ),
        (
            {"data_abertura": "2023-12-31"},
            "LIC-T02"
        ),
        (
            {"data_homologacao": "2199-12-31"},
            "LIC-T03"
        ),
        (
            {"data_homologacao": "2023-12-31"},
            "LIC-T04"
        )
    ]
)
def test_regras_auditoria(alteracoes, regra):

    r = executar(registro(**alteracoes))

    assert regras(r)[regra] == 1


@pytest.mark.parametrize(
    "situacao",
    ["Aberta", "Cancelada", "Fracassada", "Anulada"]
)
def test_valor_ausente_nao_homologada(situacao):

    r = executar(
        registro(
            situacao=situacao,
            valor_homologado=None
        )
    )

    assert r["total_alertas"] == 0


def test_numero_ausente():

    r = executar(registro(numero=None))

    assert r["total_alertas"] == 0

    assert r["indicadores"]["LIC-I01"][
        "registros_sem_numero"
    ] == 1


def test_data_abertura_ausente():

    r = executar(registro(data_abertura=None))

    assert r["total_alertas"] == 0

    assert r["indicadores"]["LIC-I01"][
        "datas_ausentes_ou_invalidas"
    ]["data_abertura"] == 1


def test_estimado_zero_inconclusivo():

    r = executar(registro(valor_estimado=0))

    assert r["total_alertas"] == 0

    assert r["indicadores"]["LIC-I02"][
        "registros_inconclusivos"
    ] == 1


def test_homologado_zero_indicador():

    r = executar(registro(valor_homologado=0))

    assert r["total_alertas"] == 0

    assert r["indicadores"]["LIC-I01"][
        "homologadas_valor_zero"
    ] == 1


def test_tolerancia_financeira():

    r = executar(
        registro(
            valor_homologado=100000.01
        )
    )

    assert "LIC-F01" not in regras(r)

    assert r["indicadores"]["LIC-I02"][
        "valores_equivalentes"
    ] == 1


def test_divergencia_acima_tolerancia():

    r = executar(
        registro(
            valor_homologado=100000.02
        )
    )

    assert regras(r)["LIC-F01"] == 1


@pytest.mark.parametrize(
    "chave,ano,estimado,homologado,diferenca",
    [
        (
            36337, 2024,
            79998.60, 855585027.00,
            855505028.40
        ),
        (
            34994, 2023,
            13956.00, 48692484.00,
            48678528.00
        ),
        (
            39640, 2025,
            572752.11, 21362160.73,
            20789408.62
        ),
        (
            34980, 2023,
            8442.50, 12959237.50,
            12950795.00
        )
    ]
)
def test_regressao_casos_reais(
    chave, ano, estimado,
    homologado, diferenca
):

    r = executar(
        registro(
            chave=chave,
            ano=ano,
            valor_estimado=estimado,
            valor_homologado=homologado
        ),
        ano=ano
    )

    assert regras(r)["LIC-F01"] == 1

    alerta = r["ocorrencias"][0]

    assert alerta["chave"]["chave"] == chave

    assert alerta["diferenca"] == diferenca


def test_concentracao_financeira():

    r = executar(
        registro(
            chave=100,
            valor_homologado=60000.0
        ),
        registro(
            chave=101,
            valor_homologado=40000.0
        )
    )

    i = r["indicadores"]["LIC-I03"]

    assert i["valor_homologado_total"] == 100000.0

    assert i["chave_maior_registro"] == 100

    assert i[
        "participacao_maior_registro_percentual"
    ] == 60.0

    assert i[
        "total_sem_maior_registro_simulado"
    ] == 40000.0


def test_concentracao_total_zero():

    r = executar(
        registro(valor_homologado=0)
    )

    assert r["indicadores"]["LIC-I03"][
        "participacao_maior_registro_percentual"
    ] is None


def test_diferencas_nominais():

    r = executar(
        registro(
            chave=100,
            valor_homologado=120000.0
        ),
        registro(
            chave=101,
            valor_homologado=90000.0
        )
    )

    i = r["indicadores"]["LIC-I02"]

    assert i["soma_diferencas_positivas"] == 20000.0

    assert i[
        "soma_diferencas_negativas_absolutas"
    ] == 10000.0

    assert i[
        "diferenca_liquida_comparaveis"
    ] == 10000.0


def test_alertas_sobrepostos():

    r = executar(
        registro(
            valor_homologado=None,
            data_homologacao="2199-12-31"
        )
    )

    assert r["total_alertas"] == 2

    assert r["total_registros_com_alerta"] == 1


def test_limite_ocorrencias():

    r = executar(
        registro(
            valor_homologado=None,
            data_homologacao="2199-12-31"
        ),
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

        executar(
            registro(),
            limite=limite
        )


def test_filtro_ano():

    r = executar(
        registro(),
        registro(chave=101, ano=2025)
    )

    assert r["registros_analisados"] == 1


def test_sem_dados():

    r = executar(registro(ano=2025))

    assert r["status"] == "sem_dados"

    assert r["total_alertas"] == 0

    assert r["indicadores"]["LIC-I03"][
        "valor_homologado_total"
    ] is None


def test_rastreabilidade():

    r = executar(
        registro(valor_homologado=None)
    )

    alerta = r["ocorrencias"][0]

    assert alerta["fonte"] == al.FONTE

    assert alerta["versao_regra"] == al.VERSAO

    assert alerta["validacao_contabil"] == "pendente"


def test_protecao_campos_nao_autorizados():

    r = executar(
        registro(
            valor_homologado=None,
            descricao="DADO_PRIVADO",
            lembretes="TEXTO_PRIVADO"
        )
    )

    texto = json.dumps(r, ensure_ascii=False)

    assert "DADO_PRIVADO" not in texto

    assert "TEXTO_PRIVADO" not in texto


def test_serializacao_json():

    r = executar(
        registro(
            numero=None,
            valor_homologado=None
        )
    )

    json.dumps(r, allow_nan=False)


def test_preservacao_base_original():

    df = pd.DataFrame([
        registro(),
        registro(chave=101)
    ])

    original = df.copy(deep=True)

    al.executar_auditoria_licitacoes(
        ano=2024,
        df=df
    )

    pd.testing.assert_frame_equal(df, original)


def test_wrapper(monkeypatch):

    def simulacao(ano, limite):

        return {
            "ano": ano,
            "limite": limite
        }

    monkeypatch.setattr(
        al,
        "executar_auditoria_licitacoes",
        simulacao
    )

    r = al.auditar_licitacoes(
        ano=2024,
        limite=10
    )

    assert r == {"ano": 2024, "limite": 10}


def test_ferramentas_registradas():

    from src.agents.licitacoes.agent import (
        FERRAMENTAS
    )

    nomes = [
        ferramenta.__name__
        for ferramenta in FERRAMENTAS
    ]

    assert nomes.count("auditar_licitacoes") == 1

    assert nomes.count(
        "auditar_valores_licitacoes"
    ) == 1

    assert nomes.count(
        "analisar_impacto_registro"
    ) == 1


def test_consulta_numero_ausente():

    from src.agents.licitacoes.tools import _registro

    linha = pd.Series(
        registro(
            numero=None,
            orgao="ORGAO TESTE",
            descricao="LICITACAO TESTE"
        )
    )

    r = _registro(linha)

    assert r["numero"] is None

    assert r["chave"] == 100
