import json

import pytest

from src.agents import auditoria_geral as ag


def resultado(
    total=0,
    regra="TESTE-F01",
    prioridade="media",
    diferenca=100,
    status="ok"
):

    return {
        "status": status,
        "fonte": "base_teste.csv",
        "versao": "1.0.0",
        "total_alertas": total,
        "alertas_por_regra": (
            {regra: total} if total else {}
        ),
        "ocorrencias": [
            {
                "regra": regra,
                "prioridade": prioridade,
                "diferenca": diferenca,
                "fonte": "base_teste.csv"
            }
            for _ in range(total)
        ],
        "resultados_limitados": False,
        "indicadores": {}
    }


@pytest.fixture
def rotinas(monkeypatch):

    configuracoes = {
        nome: {
            "dominio": item["dominio"],
            "funcao": lambda ano, limite: resultado()
        }
        for nome, item in ag.ROTINAS.items()
    }

    monkeypatch.setattr(
        ag,
        "ROTINAS",
        configuracoes
    )

    return configuracoes


def falhar(ano, limite):

    raise RuntimeError("Falha simulada.")


def test_execucao_completa(rotinas):

    r = ag.executar_auditoria_geral(2024)

    assert r["status"] == "ok"
    assert r["rotinas_executadas"] == 6
    assert r["rotinas_com_falha"] == 0
    assert len(r["resumo_dominios"]) == 5


def test_dominio_especifico(rotinas):

    r = ag.executar_auditoria_geral(
        2024,
        dominios=["receitas"]
    )

    assert r["rotinas_executadas"] == 1
    assert list(r["resultados"]) == ["receitas"]


def test_duas_rotinas_despesas(rotinas):

    r = ag.executar_auditoria_geral(
        2024,
        dominios=["despesas"]
    )

    assert r["rotinas_executadas"] == 2


def test_dominios_repetidos(rotinas):

    r = ag.executar_auditoria_geral(
        2024,
        dominios=["receitas", "receitas"]
    )

    assert r["rotinas_executadas"] == 1


@pytest.mark.parametrize(
    "ano",
    [None, True, "2024", 2024.5, 1800]
)
def test_ano_invalido(ano):

    with pytest.raises(ValueError):
        ag.executar_auditoria_geral(ano)


@pytest.mark.parametrize(
    "limite",
    [0, -1, True, 1.5, "10"]
)
def test_limite_invalido(limite):

    with pytest.raises(ValueError):

        ag.executar_auditoria_geral(
            2024,
            limite=limite
        )


@pytest.mark.parametrize(
    "dominios",
    [
        [],
        "receitas",
        ["desconhecido"],
        [None]
    ]
)
def test_dominio_invalido(dominios):

    with pytest.raises(ValueError):

        ag.executar_auditoria_geral(
            2024,
            dominios=dominios
        )


def test_falha_parcial(rotinas):

    rotinas["receitas"]["funcao"] = falhar

    r = ag.executar_auditoria_geral(2024)

    assert r["status"] == "parcial"
    assert r["rotinas_executadas"] == 5
    assert r["rotinas_com_falha"] == 1
    assert "receitas" in r["falhas"]


def test_falha_parcial_despesas(rotinas):

    rotinas["despesas_atuais"]["funcao"] = falhar

    r = ag.executar_auditoria_geral(
        2024,
        dominios=["despesas"]
    )

    assert r["resumo_dominios"]["despesas"][
        "status"
    ] == "parcial"


def test_falha_total(rotinas):

    for item in rotinas.values():
        item["funcao"] = falhar

    r = ag.executar_auditoria_geral(2024)

    assert r["status"] == "erro_execucao"
    assert r["rotinas_executadas"] == 0
    assert r["rotinas_com_falha"] == 6


def test_sem_dados(rotinas):

    for item in rotinas.values():

        item["funcao"] = (
            lambda ano, limite:
            resultado(status="sem_dados")
        )

    r = ag.executar_auditoria_geral(2024)

    assert r["status"] == "sem_dados"


def test_consolidacao_alertas(rotinas):

    rotinas["receitas"]["funcao"] = (
        lambda ano, limite:
        resultado(total=3)
    )

    rotinas["contratos"]["funcao"] = (
        lambda ano, limite:
        resultado(total=2)
    )

    r = ag.executar_auditoria_geral(2024)

    assert r["total_alertas"] == 5

    assert sum(
        r["alertas_por_regra"].values()
    ) == 5

    assert len(r["ocorrencias"]) == 5


def test_prioridade(rotinas):

    rotinas["receitas"]["funcao"] = (
        lambda ano, limite:
        resultado(total=1, prioridade="baixa")
    )

    rotinas["contratos"]["funcao"] = (
        lambda ano, limite:
        resultado(total=1, prioridade="alta")
    )

    r = ag.executar_auditoria_geral(2024)

    assert r["ocorrencias"][0][
        "prioridade"
    ] == "alta"


def test_limite_global(rotinas):

    rotinas["receitas"]["funcao"] = (
        lambda ano, limite:
        resultado(total=5)
    )

    r = ag.executar_auditoria_geral(
        2024,
        limite=2
    )

    assert r["total_alertas"] == 5
    assert len(r["ocorrencias"]) == 2
    assert r["resultados_limitados"] is True


def test_truncamento_origem(rotinas):

    dados = resultado(total=10)
    dados["ocorrencias"] = dados["ocorrencias"][:2]
    dados["resultados_limitados"] = True

    rotinas["receitas"]["funcao"] = (
        lambda ano, limite: dados
    )

    r = ag.executar_auditoria_geral(2024)

    assert r["total_alertas"] == 10
    assert r["resultados_limitados"] is True


def test_resultado_invalido(rotinas):

    rotinas["receitas"]["funcao"] = (
        lambda ano, limite: None
    )

    r = ag.executar_auditoria_geral(2024)

    assert r["status"] == "parcial"
    assert "receitas" in r["falhas"]


def test_contagem_inconsistente(rotinas):

    dados = resultado(total=3)
    dados["total_alertas"] = 10

    rotinas["receitas"]["funcao"] = (
        lambda ano, limite: dados
    )

    r = ag.executar_auditoria_geral(2024)

    assert r["status"] == "parcial"


def test_governanca(rotinas):

    r = ag.executar_auditoria_geral(2026)

    assert r["governanca"][
        "cobranca_autorizada"
    ] is False

    assert r["governanca"][
        "revisao_humana_necessaria"
    ] is True


def test_independencia_llm(rotinas, monkeypatch):

    for chave in (
        "GEMINI_API_KEY",
        "GROQ_API_KEY",
        "OPENROUTER_API_KEY"
    ):
        monkeypatch.delenv(
            chave,
            raising=False
        )

    r = ag.executar_auditoria_geral(2024)

    assert r["status"] == "ok"
    assert r["dependencia_llm"] is False


def test_rastreabilidade(rotinas):

    rotinas["receitas"]["funcao"] = (
        lambda ano, limite:
        resultado(total=1)
    )

    r = ag.executar_auditoria_geral(2024)

    alerta = r["ocorrencias"][0]

    assert alerta["rotina"] == "receitas"
    assert alerta["dominio"] == "receitas"
    assert alerta["fonte"] == "base_teste.csv"


def test_serializacao_json(rotinas):

    r = ag.executar_auditoria_geral(2024)

    json.dumps(r, allow_nan=False)


def test_preservacao_resultado_original(rotinas):

    dados = resultado(total=1)

    rotinas["receitas"]["funcao"] = (
        lambda ano, limite: dados
    )

    ag.executar_auditoria_geral(2024)

    assert "rotina" not in dados["ocorrencias"][0]


def test_protecao_detalhes_erro(rotinas):

    def falha_sensivel(ano, limite):

        raise RuntimeError(
            "CHAVE_PRIVADA_DE_TESTE"
        )

    rotinas["receitas"]["funcao"] = falha_sensivel

    r = ag.executar_auditoria_geral(2024)

    assert "CHAVE_PRIVADA_DE_TESTE" not in json.dumps(r)
