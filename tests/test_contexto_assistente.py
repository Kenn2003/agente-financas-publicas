from src.agents.contexto import ContextoOrquestrador


def test_contexto_mantem_pergunta_e_resposta_para_continuacao():
    contexto = ContextoOrquestrador(max_interacoes=2)
    contexto.registrar_interacao(
        "Como foi a execução em 2024?",
        "Em 2024, o total agregado liquidado foi R$ 10 milhões.",
        status="ok",
    )

    mensagens = contexto.construir_mensagens(
        "E para 2023?",
        "Responda com base nos dados públicos.",
    )

    assert mensagens[1] == {
        "role": "user",
        "content": "Como foi a execução em 2024?",
    }
    assert mensagens[2] == {
        "role": "assistant",
        "content": "Em 2024, o total agregado liquidado foi R$ 10 milhões.",
    }
    assert "E para 2023?" in mensagens[-1]["content"]


def test_contexto_inclui_respostas_parciais_na_continuacao():
    contexto = ContextoOrquestrador()
    contexto.registrar_interacao(
        "Compare 2024 e 2023.",
        "Os dados de 2024 mostram execução parcial.",
        status="parcial",
    )

    mensagens = contexto.construir_mensagens(
        "Explique o resultado.",
        "Responda com base nos dados públicos.",
    )

    assert mensagens[2]["content"] == "Os dados de 2024 mostram execução parcial."


def test_pergunta_completa_nao_e_reduzida_a_tarefa_de_contexto():
    from src.agents.orchestrador import Orquestrador

    assert not Orquestrador._pergunta_e_continuacao_eliptica(
        "Compare a arrecadação anual de 2023 com a de 2024 e informe a variação percentual."
    )
    assert Orquestrador._pergunta_e_continuacao_eliptica(
        "E para o exercício de 2023?"
    )


def test_consulta_de_tendencia_nao_e_interceptada_pelo_fallback_local(monkeypatch):
    from src.agents.orchestrador import Orquestrador

    class FallbackVazio:
        pass

    orquestrador = Orquestrador(fallback=FallbackVazio())
    fallback_chamado = []
    roteamento_chamado = []
    monkeypatch.setattr(
        orquestrador,
        "responder_fallback_local",
        lambda pergunta: fallback_chamado.append(pergunta),
    )
    monkeypatch.setattr(
        orquestrador,
        "identificar_agentes",
        lambda pergunta: roteamento_chamado.append(pergunta) or [],
    )

    resultado = orquestrador.executar(
        "Quais tendências aparecem na execução das despesas?"
    )

    assert roteamento_chamado == ["Quais tendências aparecem na execução das despesas?"]
    assert fallback_chamado == []
    assert resultado["status"] == "fora_escopo"


def test_followup_com_contexto_chega_completo_ao_especialista(monkeypatch):
    from types import SimpleNamespace

    from src.agents.orchestrador import Orquestrador

    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("LLM_GEMINI_ENABLED", "false")
    monkeypatch.setenv("SPECIALIST_EXTERNAL_FALLBACK_ENABLED", "true")

    orquestrador = Orquestrador()
    orquestrador.contexto.registrar_interacao(
        "Compare as despesas empenhadas, liquidadas e pagas em 2024.",
        "Em 2024, houve execução agregada nas três etapas.",
        status="ok",
    )
    monkeypatch.setattr(
        orquestrador,
        "identificar_agentes",
        lambda pergunta: [{
            "agente": "despesas",
            "pergunta": "Compare as despesas empenhadas, liquidadas e pagas em 2023, dando continuidade à consulta anterior.",
        }],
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
    recebidas = []

    def executar_especialista(agente, pergunta, dominio):
        recebidas.append(pergunta)
        return "Resposta agregada de 2023.", [{
            "dominio": dominio,
            "provedor": "groq",
            "modelo": "modelo_teste",
            "status": "ok",
            "tentativa": 1,
            "fallback_externo": True,
            "historico_restaurado": True,
            "telemetria": {
                "disponivel": True,
                "chamadas": [],
                "evidencias": [],
                "erro": None,
            },
        }]

    monkeypatch.setattr(
        orquestrador.fallback,
        "executar_especialista_externo",
        executar_especialista,
    )

    resultado = orquestrador.executar("E para o exercício de 2023?")

    assert resultado["status"] == "ok"
    assert "E para o exercício de 2023?" in recebidas[0]
    assert "despesas empenhadas, liquidadas e pagas em 2023" in recebidas[0]


def test_falha_gemini_apos_tool_aciona_sintese_externa_sem_repetir(monkeypatch):
    from types import SimpleNamespace

    from src.agents.orchestrador import Orquestrador
    from src.llm.exceptions import LimiteRequisicoes

    monkeypatch.setenv("GEMINI_API_KEY", "configured-for-test")
    monkeypatch.setenv("LLM_GEMINI_ENABLED", "true")
    monkeypatch.setenv("SPECIALIST_EXTERNAL_FALLBACK_ENABLED", "true")
    orquestrador = Orquestrador()
    monkeypatch.setattr(
        orquestrador,
        "identificar_agentes",
        lambda pergunta: [{"agente": "contratos", "pergunta": pergunta}],
    )
    agente = SimpleNamespace(modelo="gemini-test")
    monkeypatch.setattr(orquestrador, "obter_agente", lambda nome: agente)

    evidencia = {
        "dominio": "contratos",
        "ferramenta": "consultar_contratos",
        "resultado": {"status": "ok", "total_encontrado": 17, "registros": []},
    }
    erro = LimiteRequisicoes("Gemini quota")
    erro.tentativas = [{
        "dominio": "contratos",
        "provedor": "gemini",
        "status": "erro",
        "historico_restaurado": True,
        "telemetria": {
            "disponivel": True,
            "erro": None,
            "chamadas": [{
                "dominio": "contratos",
                "ferramenta": "consultar_contratos",
                "argumentos": {"ano": 2026},
            }],
            "evidencias": [evidencia],
        },
    }]

    def falhar_gemini(**kwargs):
        raise erro

    monkeypatch.setattr(orquestrador, "executar_especialista_com_retry", falhar_gemini)
    chamadas_fallback = []

    def sintetizar(agente, pergunta, dominio, evidencias_preexistentes=None):
        chamadas_fallback.append(evidencias_preexistentes)
        return "Foram encontrados 17 contratos em 2026.", [{
            "dominio": dominio,
            "provedor": "groq",
            "modelo": "modelo-teste",
            "status": "ok",
            "fallback_externo": True,
            "sintese_evidencias_existentes": True,
            "telemetria": {
                "disponivel": True,
                "chamadas": [],
                "evidencias": evidencias_preexistentes,
                "erro": None,
            },
        }]

    monkeypatch.setattr(orquestrador.fallback, "executar_especialista_externo", sintetizar)

    resultado = orquestrador.executar("Quantos contratos foram registrados em 2026?")

    assert resultado["status"] == "ok"
    assert "17 contratos" in resultado["resposta"]
    assert chamadas_fallback == [[evidencia]]
    assert resultado["metricas_especialistas"][0]["evidencias_observadas"] == 1
