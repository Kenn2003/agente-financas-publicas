
import json

import pandas as pd
import pytest

from src.agents.divida_ativa import auditoria as ad


def registro(**alteracoes):

    dados = {
        "valor_divida": 1500.0,
        "data_inscricao": "2026-01-15"
    }

    dados.update(alteracoes)

    return dados


def executar(*registros, **kwargs):

    return ad.executar_auditoria_divida_ativa(
        df=pd.DataFrame(registros),
        **kwargs
    )


def test_registro_regular():

    r = executar(registro())

    assert r["total_alertas"] == 0
    assert r["status"] == "ok"


@pytest.mark.parametrize(
    "valor",
    [None, "invalido", float("inf"), float("-inf")]
)
def test_valor_invalido(valor):

    r = executar(registro(valor_divida=valor))

    assert r["alertas_por_regra"]["DIV-F01"] == 1


def test_valor_negativo():

    r = executar(registro(valor_divida=-100))

    assert r["alertas_por_regra"]["DIV-F02"] == 1


@pytest.mark.parametrize(
    "data",
    [None, "invalida"]
)
def test_data_invalida(data):

    r = executar(registro(data_inscricao=data))

    assert r["alertas_por_regra"]["DIV-T01"] == 1


def test_valor_zero_indicador():

    r = executar(registro(valor_divida=0))

    assert r["total_alertas"] == 0

    assert r["indicadores"]["DIV-I01"][
        "valores_zerados"
    ] == 1


def test_coincidencias_nao_sao_alertas():

    r = executar(
        registro(),
        registro(),
        registro()
    )

    assert r["total_alertas"] == 0

    i = r["indicadores"]["DIV-I02"]

    assert i["registros_com_coincidencias"] == 3

    assert i[
        "repeticoes_alem_primeiro_registro"
    ] == 2


def test_coincidencias_incompletas():

    r = executar(
        registro(valor_divida=None),
        registro(valor_divida=None)
    )

    assert r["indicadores"]["DIV-I02"][
        "registros_com_coincidencias"
    ] == 0


def test_alertas_sobrepostos():

    r = executar(
        registro(
            valor_divida=None,
            data_inscricao=None
        )
    )

    assert r["total_alertas"] == 2
    assert r["total_registros_com_alerta"] == 1


def test_filtro_ano():

    r = executar(
        registro(),
        registro(data_inscricao="2025-01-15"),
        ano=2026
    )

    assert r["registros_analisados"] == 1


def test_registros_sem_ano():

    r = executar(
        registro(),
        registro(data_inscricao=None),
        ano=2026
    )

    assert r["registros_analisados"] == 1
    assert r["registros_sem_ano_na_base"] == 1


def test_sem_dados():

    r = executar(registro(), ano=2025)

    assert r["status"] == "sem_dados"
    assert r["total_alertas"] == 0

    assert r["indicadores"]["DIV-I01"][
        "valor_total_registrado"
    ] is None


def test_limite_ocorrencias():

    r = executar(
        registro(
            valor_divida=None,
            data_inscricao=None
        ),
        limite=1
    )

    assert r["total_alertas"] == 2
    assert len(r["ocorrencias"]) == 1
    assert r["resultados_limitados"] is True


@pytest.mark.parametrize(
    "limite",
    [0, -1, True, 1.5, "10"]
)
def test_limite_invalido(limite):

    with pytest.raises(ValueError):

        executar(registro(), limite=limite)


def test_governanca():

    r = executar(registro())

    assert r["cobranca_autorizada"] is False

    assert r["validacao_contabil"] == "pendente"


def test_rastreabilidade():

    r = executar(registro(valor_divida=None))

    alerta = r["ocorrencias"][0]

    assert alerta["fonte"] == ad.FONTE

    assert alerta["versao_regra"] == ad.VERSAO

    assert alerta["dominio"] == "divida_ativa"


def test_protecao_dados_pessoais():

    r = executar(
        registro(
            valor_divida=None,
            nome="NOME_PRIVADO",
            cpf="CPF_PRIVADO"
        )
    )

    texto = json.dumps(r)

    assert "NOME_PRIVADO" not in texto
    assert "CPF_PRIVADO" not in texto


def test_serializacao_json():

    r = executar(
        registro(
            valor_divida=None,
            data_inscricao=None
        )
    )

    json.dumps(r, allow_nan=False)


def test_preservacao_base_original():

    df = pd.DataFrame([registro()])

    original = df.copy(deep=True)

    ad.executar_auditoria_divida_ativa(df=df)

    pd.testing.assert_frame_equal(df, original)


def test_wrapper(monkeypatch):

    from src.agents.divida_ativa import tools

    r = executar(registro())

    monkeypatch.setattr(
        tools,
        "executar_auditoria_divida_ativa",
        lambda: r
    )

    resultado = tools.auditar_divida_ativa()

    assert resultado["registros"] == 1
    assert resultado["valores_ausentes"] == 0
    assert resultado["datas_ausentes"] == 0


def test_ferramentas_registradas():

    from src.agents.divida_ativa.agent import (
        FERRAMENTAS
    )

    nomes = [
        ferramenta.__name__
        for ferramenta in FERRAMENTAS
    ]

    assert nomes.count("auditar_divida_ativa") == 1

    assert nomes.count(
        "verificar_protecao_iptu_social"
    ) == 1
