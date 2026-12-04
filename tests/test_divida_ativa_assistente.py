from pathlib import Path

import pandas as pd

from src.agents.divida_ativa import loader, tools


def test_resumo_anual_da_pergunta_do_assistente(monkeypatch):
    agregado = pd.DataFrame([
        {"ano_inscricao": 2026, "registros": 38596, "valor_total": 253618801.68}
    ])
    monkeypatch.setattr(tools, "carregar_resumo_anual_divida_ativa", lambda: agregado)

    resultado = tools.resumo_divida_ativa(2026)

    assert resultado["disponivel"] is True
    assert resultado["ano_inscricao"] == 2026
    assert resultado["registros"] == 38596
    assert resultado["valor_total"] == 253618801.68
    assert "não é necessariamente saldo atualizado" in resultado["observacao"]
    assert "exercício tributário de origem" in resultado["observacao"]


def test_ano_sem_agregado_nao_vira_zero(monkeypatch):
    monkeypatch.setattr(
        tools,
        "carregar_resumo_anual_divida_ativa",
        lambda: pd.DataFrame([
            {"ano_inscricao": 2026, "registros": 38596, "valor_total": 253618801.68}
        ]),
    )

    resultado = tools.resumo_divida_ativa(2025)

    assert resultado["disponivel"] is False
    assert "não significa que o valor seja zero" in resultado["observacao"]


def test_arquivo_publicado_contem_somente_agregados():
    dados = loader.carregar_resumo_anual_divida_ativa.__wrapped__()
    assert list(dados.columns) == ["ano_inscricao", "registros", "valor_total"]
    assert not {"nome", "cpf", "cnpj", "matricula", "data_inscricao"}.intersection(dados.columns)
    assert Path(loader.RESUMO_ANUAL_PATH).is_file()


def test_agente_nao_expoe_ferramentas_de_linha_individual():
    from src.agents.divida_ativa.agent import FERRAMENTAS

    nomes = [ferramenta.__name__ for ferramenta in FERRAMENTAS]
    assert nomes == ["resumo_divida_ativa", "verificar_protecao_iptu_social"]
