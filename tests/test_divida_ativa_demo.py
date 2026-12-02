import pytest

from dash_app.services.divida_ativa_ml import (
    DATA_REFERENCIA,
    curvas_sensibilidade,
    simular,
)


def test_simulacao_usa_apenas_entrada_hipotetica_e_explica_idade():
    resultado = simular("25.000,50", "2025-10-01")

    assert resultado["valor_hipotetico"] == 25000.5
    assert resultado["data_hipotetica"].isoformat() == "2025-10-01"
    assert resultado["idade_dias"] == 365
    assert resultado["data_referencia"] == DATA_REFERENCIA
    assert 0 <= resultado["score_inadimplencia_sintetico"] <= 1
    assert 0 <= resultado["score_recuperabilidade_sintetico"] <= 1


@pytest.mark.parametrize("valor,data", [("inválido", "2025-10-01"), ("1000", "2027-01-01")])
def test_simulacao_recusa_entradas_invalidas(valor, data):
    with pytest.raises(ValueError):
        simular(valor, data)


def test_curvas_de_sensibilidade_sao_calculadas_para_o_cenario():
    curvas = curvas_sensibilidade("10000", "2025-10-01")

    assert len(curvas["valor"]["valores"]) == 25
    assert len(curvas["valor"]["modelos"]["formula_sintetica"]) == 25
    assert len(curvas["idade"]["idades"]) == 25
    assert len(curvas["idade"]["recuperabilidade"]["score_sintetico"]) == 25
