from types import SimpleNamespace

from src.agents.orchestrador import Orquestrador


def test_base_ausente_e_explicada_sem_expor_caminho(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("LLM_GEMINI_ENABLED", "false")
    monkeypatch.setenv("SPECIALIST_EXTERNAL_FALLBACK_ENABLED", "true")

    orquestrador = Orquestrador()
    monkeypatch.setattr(
        orquestrador,
        "identificar_agentes",
        lambda pergunta: [{"agente": "receitas", "pergunta": pergunta}],
    )
    monkeypatch.setattr(
        orquestrador,
        "obter_agente_somente_fallback_externo",
        lambda nome: SimpleNamespace(
            modelo="modelo_teste",
            config=SimpleNamespace(system_instruction="", tools=[]),
            client=None,
        ),
    )

    def base_ausente(*args, **kwargs):
        raise FileNotFoundError("/app/private/dados.csv")

    monkeypatch.setattr(
        orquestrador.fallback,
        "executar_especialista_externo",
        base_ausente,
    )

    resultado = orquestrador.executar(
        "Mostre a arrecadação agregada de 2024."
    )

    assert resultado["status"] == "parcial"
    assert "base de receitas não está disponível nesta publicação" in resultado["resposta"]
    assert "/app/private/dados.csv" not in resultado["resposta"]
