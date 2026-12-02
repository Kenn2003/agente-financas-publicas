import pandas as pd

from src.agents.licitacoes import tools


def test_contagem_modalidades_inclui_registros_sem_chave(monkeypatch):
    base = pd.DataFrame([
        {"ano": 2025, "modalidade": "Pregão", "chave": 1,
         "situacao": "Homologada", "valor_estimado": 10.0,
         "valor_homologado": 8.0},
        {"ano": 2025, "modalidade": "Pregão", "chave": None,
         "situacao": "Publicada", "valor_estimado": 20.0,
         "valor_homologado": None},
        {"ano": 2025, "modalidade": "Concorrência", "chave": 3,
         "situacao": "Homologada", "valor_estimado": 30.0,
         "valor_homologado": 25.0},
    ])
    monkeypatch.setattr(tools, "carregar_licitacoes", lambda: base.copy())

    comparacao = tools.comparar_modalidades(2025)
    resumo = tools.resumir_licitacoes(2025)

    total_modalidades = sum(
        item["quantidade"] for item in comparacao["modalidades"]
    )
    assert comparacao["total_licitacoes"] == 3
    assert total_modalidades == 3
    assert comparacao["total_licitacoes"] == resumo["quantidade"]
