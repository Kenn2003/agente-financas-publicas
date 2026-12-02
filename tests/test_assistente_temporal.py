import pandas as pd

from src.agents import orchestrador as modulo_orquestrador
from src.agents.orchestrador import Orquestrador


def _preparar_serie(monkeypatch):
    receitas = modulo_orquestrador.importlib.import_module(
        "src.agents.receitas.tools"
    )
    monkeypatch.setattr(
        receitas,
        "carregar_receitas",
        lambda: pd.DataFrame({"ano": [2022, 2023, 2024, 2025]}),
    )
    chamadas = []

    def evolucao(ano, orgao=None):
        chamadas.append(ano)
        return {
            "status": "ok",
            "ano": ano,
            "evolucao": [
                {"mes": 1, "valor": ano * 100.0},
                {"mes": 2, "valor": ano * 200.0},
            ],
        }

    monkeypatch.setattr(receitas, "evolucao_arrecadacao", evolucao)
    return receitas, chamadas


def test_bateria_de_perguntas_mensais_preserva_ano_e_periodicidade(monkeypatch):
    _, chamadas = _preparar_serie(monkeypatch)
    agente = Orquestrador()
    perguntas = [
        ("Consulte a evolução mensal das receitas no ano de 2024", 2024),
        ("Quero ver mês a mês as receitas de 2023", 2023),
        ("Mostre a série mensal da arrecadação de 2022", 2022),
        ("Qual foi a evolução mensal da receita em 2025?", 2025),
    ]

    for pergunta, ano in perguntas:
        resultado = agente.responder_fallback_local(pergunta)
        assert resultado is not None
        resposta = resultado[3]
        assert resultado[1]["tipo"] == "evolucao_mensal_receitas"
        assert resultado[1]["ano"] == ano
        assert f"— {ano}" in resposta
        assert "| Janeiro |" in resposta
        assert "| Fevereiro |" in resposta
        assert "Evolução das receitas" not in resposta.replace(
            "Evolução mensal das receitas", ""
        )

    assert chamadas == [2024, 2023, 2022, 2025]


def test_pergunta_mensal_sem_dominio_usa_receitas_sem_chamar_roteador(monkeypatch):
    receitas, chamadas = _preparar_serie(monkeypatch)
    monkeypatch.setattr(
        receitas,
        "evolucao_arrecadacao",
        lambda ano, orgao=None: {
            "status": "ok",
            "ano": ano,
            "evolucao": [
                {"mes": mes, "valor": mes * 100.0}
                for mes in range(1, 13)
            ],
        },
    )
    agente = Orquestrador()
    monkeypatch.setattr(
        agente,
        "identificar_agentes",
        lambda pergunta: (_ for _ in ()).throw(
            AssertionError("roteador LLM não deveria ser chamado")
        ),
    )

    resultado = agente.executar("qual a evolução mensal de 2024?")

    assert resultado["status"] == "ok"
    assert resultado["agentes_acionados"] == ["receitas"]
    assert resultado["modo"] == "consulta_mensal_deterministica"
    assert resultado["dependencia_llm"] is False
    assert "Interpretei a pergunta como evolução mensal das receitas" in resultado["resposta"]
    assert resultado["resposta"].count("| 2024 |") == 0
    assert resultado["resposta"].count("| Janeiro |") == 1
    assert resultado["resposta"].count("| Dezembro |") == 1
    assert len(chamadas) == 0


def test_tendencia_mensal_generica_nao_seleciona_despesas():
    selecao = Orquestrador.rotear_fallback_local(
        "qual a evolução mensal de 2024?"
    )

    assert selecao == (2024, ["receitas"], "tendencias")


def test_pedido_mensal_de_despesas_nao_reaproveita_totais_anuais():
    resultado = Orquestrador().responder_fallback_local(
        "qual a evolução mensal das despesas de 2024?"
    )

    assert resultado is not None
    assert resultado[0]["status"] == "sem_dados"
    assert resultado[1]["tipo"] == "serie_mensal_indisponivel"
    assert "não oferece uma série mensal" in resultado[3]
    assert "| Exercício |" not in resultado[3]


def test_evolucao_entre_anos_usa_somente_intervalo_solicitado(monkeypatch):
    receitas, _ = _preparar_serie(monkeypatch)
    intervalos = []

    def comparar(ano_inicial, ano_final, orgao=None):
        intervalos.append((ano_inicial, ano_final))
        return {
            "status": "ok",
            "meses_comparados": [1, 2],
            "evolucao_anual": [
                {"ano": 2022, "valor": 100.0, "variacao_percentual": None},
                {"ano": 2023, "valor": 120.0, "variacao_percentual": 20.0},
                {"ano": 2024, "valor": 150.0, "variacao_percentual": 25.0},
            ],
            "variacao_percentual": 50.0,
        }

    monkeypatch.setattr(receitas, "comparar_periodos", comparar)
    resultado = Orquestrador().responder_fallback_local(
        "Compare a evolução das receitas de 2022 a 2024"
    )

    assert resultado is not None
    assert intervalos == [(2022, 2024)]
    assert resultado[1]["anos_consultados"] == [2022, 2023, 2024]
    assert "2021" not in resultado[3]
    assert "2025" not in resultado[3]


def test_tendencia_generica_pode_usar_todos_os_anos_disponiveis(monkeypatch):
    receitas, _ = _preparar_serie(monkeypatch)
    intervalos = []

    def comparar(ano_inicial, ano_final, orgao=None):
        intervalos.append((ano_inicial, ano_final))
        return {
            "status": "ok",
            "meses_comparados": [1],
            "evolucao_anual": [
                {"ano": 2022, "valor": 100.0, "variacao_percentual": None},
                {"ano": 2025, "valor": 200.0, "variacao_percentual": 100.0},
            ],
            "variacao_percentual": 100.0,
        }

    monkeypatch.setattr(receitas, "comparar_periodos", comparar)
    resultado = Orquestrador().responder_fallback_local(
        "Como evoluíram as receitas nos exercícios disponíveis?"
    )

    assert resultado is not None
    assert intervalos == [(2022, 2025)]

from src.llm.fallback import GerenciadorFallback


def test_resposta_estruturada_preserva_agregados_e_sinaliza_amostra():
    resposta = GerenciadorFallback.responder_com_evidencias_estruturadas(
        "Quantas licitações foram homologadas?",
        "licitacoes",
        [{
            "ferramenta": "resumir_licitacoes",
            "resultado": {
                "ano": 2024,
                "homologadas": 17,
                "valor_homologado": 1234.56,
                "licitacoes": [{"chave": n} for n in range(5)],
            },
        }],
    )

    assert "síntese em linguagem natural não ficou disponível" in resposta
    assert '"homologadas": 17' in resposta
    assert '"valor_homologado": 1234.56' in resposta
    assert "Amostra de 3 entre 5 registros" in resposta
