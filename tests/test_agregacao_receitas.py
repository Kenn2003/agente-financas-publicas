import pandas as pd
import pytest

from src.agents.receitas import agregacao as ag


def registro(**alteracoes):

    dados = {
        "ano": 2024,
        "mes": 1,
        "orgao": 6100,
        "orgao_nome": "TESOURO MUNICIPAL",
        "codigo": "1.0.0.0.00.0.0",
        "codigo_original": "1",
        "descricao": "RECEITAS CORRENTES",
        "valor_arrecado_mes": 1000.0
    }

    dados.update(alteracoes)

    return dados


@pytest.fixture
def base():

    return pd.DataFrame([
        registro(),
        registro(
            codigo="1.1.0.0.00.0.0",
            codigo_original="11",
            valor_arrecado_mes=600.0
        ),
        registro(
            codigo="1.7.0.0.00.0.0",
            codigo_original="17",
            valor_arrecado_mes=400.0
        ),
        registro(
            codigo="1.1.0.0.00.0.0",
            codigo_original="110",
            valor_arrecado_mes=600.0
        ),
        registro(
            codigo="7.0.0.0.00.0.0",
            codigo_original="7",
            valor_arrecado_mes=200.0
        ),
        registro(
            codigo="7.2.0.0.00.0.0",
            codigo_original="72",
            valor_arrecado_mes=200.0
        )
    ])


def test_primeiro_nivel(base):

    r = ag.agregar_receitas(1, df=base)

    assert len(r) == 2
    assert r["valor_arrecado_mes"].sum() == 1200.0


def test_segundo_nivel(base):

    r = ag.agregar_receitas(2, df=base)

    assert len(r) == 3
    assert r["valor_arrecado_mes"].sum() == 1200.0


def test_nao_somar_descendentes(base):

    r = ag.agregar_receitas(2, df=base)

    assert "110" not in r["codigo_original"].tolist()


def test_identificacao_intraorcamentaria(base):

    r = ag.agregar_receitas(1, df=base)

    assert r["intraorcamentaria"].sum() == 1


def test_rastreabilidade(base):

    r = ag.agregar_receitas(1, df=base)

    assert r["fonte"].eq(ag.FONTE).all()

    assert r["versao_metodologia"].eq(
        ag.VERSAO
    ).all()


def test_duplicidade_rejeitada(base):

    duplicada = pd.concat(
        [base, base.iloc[[0]]],
        ignore_index=True
    )

    with pytest.raises(ValueError):

        ag.agregar_receitas(1, df=duplicada)


@pytest.mark.parametrize("nivel", [0, 3, True])
def test_nivel_invalido(base, nivel):

    with pytest.raises(ValueError):

        ag.agregar_receitas(nivel, df=base)


def test_normalizacao_rotulos():

    df = pd.DataFrame([
        registro(
            descricao=" RECEITAS   CORRENTES ",
            orgao_nome=" TESOURO   MUNICIPAL "
        )
    ])

    r = ag.agregar_receitas(1, df=df)

    assert r.iloc[0]["descricao"] == "RECEITAS CORRENTES"
    assert r.iloc[0]["orgao_nome"] == "TESOURO MUNICIPAL"


def test_consulta_incluindo_intra(base, monkeypatch):

    monkeypatch.setattr(
        ag,
        "carregar_base_agregacao",
        lambda: base.copy()
    )

    r = ag.consultar_composicao_receitas(
        ano=2024,
        incluir_intraorcamentarias=True
    )

    assert r["total_nivel_selecionado"] == 1200.0


def test_consulta_excluindo_intra(base, monkeypatch):

    monkeypatch.setattr(
        ag,
        "carregar_base_agregacao",
        lambda: base.copy()
    )

    r = ag.consultar_composicao_receitas(
        ano=2024,
        incluir_intraorcamentarias=False
    )

    assert r["total_nivel_selecionado"] == 1000.0


def test_consulta_sem_dados(base, monkeypatch):

    monkeypatch.setattr(
        ag,
        "carregar_base_agregacao",
        lambda: base.copy()
    )

    r = ag.consultar_composicao_receitas(ano=2025)

    assert r["status"] == "sem_dados"
    assert r["total_nivel_selecionado"] is None


def test_consulta_funciona_sem_coluna_descricao(tmp_path, monkeypatch):
    dados = pd.DataFrame([
        registro(
            ano=2025,
            codigo="1.0.0.0.00.0.0",
            codigo_original="1",
            valor_arrecado_mes=100.0,
        ),
        registro(
            ano=2025,
            codigo="2.0.0.0.00.0.0",
            codigo_original="2",
            valor_arrecado_mes=50.0,
        ),
    ]).drop(columns=["descricao"])
    arquivo = tmp_path / "receitas_recentes.csv"
    dados.to_csv(arquivo, index=False)
    monkeypatch.setattr(ag, "ARQUIVO", arquivo)

    resultado = ag.consultar_composicao_receitas(ano=2025)

    assert resultado["status"] == "ok"
    assert resultado["total_nivel_selecionado"] == 150.0
    assert {item["categoria"] for item in resultado["composicao"]} == {
        "Receitas correntes",
        "Receitas de capital",
    }


def test_exportacao(base, monkeypatch, tmp_path):

    monkeypatch.setattr(
        ag,
        "carregar_base_agregacao",
        lambda: base.copy()
    )

    monkeypatch.setattr(
        ag,
        "DESTINO",
        tmp_path
    )

    r = ag.exportar_agregados_receitas()

    assert r["nivel_1"]["registros"] == 2
    assert r["nivel_2"]["registros"] == 3

    assert (tmp_path / "receitas_nivel_1.csv").exists()
    assert (tmp_path / "receitas_nivel_2.csv").exists()


def test_preservacao_base_original(base):

    original = base.copy(deep=True)

    ag.agregar_receitas(1, df=base)

    pd.testing.assert_frame_equal(base, original)
