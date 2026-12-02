import pytest

from src.llm.base import (
    ProvedorLLM,
    SolicitacaoLLM,
    RespostaLLM
)

from src.llm.config import ConfiguracaoLLM, ConfiguracaoProvedor

from src.llm.fallback import GerenciadorFallback

from src.llm.exceptions import (
    LimiteRequisicoes,
    TempoLimiteExcedido,
    ProvedorIndisponivel,
    ViolacaoGovernanca,
    ProvedoresEsgotados,
    ErroConfiguracao,
    ErroNaoRecuperavel,
    RespostaInvalida
)


class ProvedorSimulado(ProvedorLLM):

    def __init__(
        self,
        nome,
        comportamento="OK",
        habilitado=True
    ):

        self.nome = nome
        self.modelo = "modelo_teste"
        self.comportamento = comportamento
        self.habilitado = habilitado
        self.chamadas = 0
        self.solicitacoes = []

    def disponivel(self):

        return self.habilitado

    def gerar(self, solicitacao):

        self.chamadas += 1

        self.solicitacoes.append(solicitacao)

        if isinstance(
            self.comportamento,
            Exception
        ):

            raise self.comportamento

        return RespostaLLM(
            provedor=self.nome,
            modelo=self.modelo,
            texto=self.comportamento,
            tokens_entrada=20,
            tokens_saida=10
        )


@pytest.fixture
def config():

    return ConfiguracaoLLM(
        provedores=(),
        max_retries=1,
        espera_inicial=0
    )


@pytest.fixture
def solicitacao():

    return SolicitacaoLLM(
        mensagens=[
            {
                "role": "system",
                "content": "Contexto sintetico."
            },
            {
                "role": "user",
                "content": "Consulta de teste."
            }
        ]
    )


def criar_fallback(config, *provedores):

    return GerenciadorFallback(
        config=config,
        provedores=list(provedores)
    )


def test_prioridade_gemini(config, solicitacao):

    gemini = ProvedorSimulado("gemini")
    groq = ProvedorSimulado("groq")
    deepseek = ProvedorSimulado("deepseek")

    fallback = criar_fallback(
        config, gemini, groq, deepseek
    )

    resposta = fallback.gerar(solicitacao)

    assert resposta.provedor == "gemini"
    assert not resposta.fallback_utilizado
    assert gemini.chamadas == 1
    assert groq.chamadas == 0
    assert deepseek.chamadas == 0


def test_fabrica_modelo_alternativo_groq_com_mesma_credencial():
    config = ConfiguracaoLLM(
        provedores=(
            ConfiguracaoProvedor(
                nome="groq",
                modelo="openai/gpt-oss-120b",
                api_key="token_teste",
                base_url="https://api.groq.com/openai/v1",
            ),
        ),
    )

    provedores = GerenciadorFallback(config)._criar_provedores()

    assert [(p.nome, p.modelo) for p in provedores] == [
        ("groq", "openai/gpt-oss-120b"),
        ("groq_fallback", "openai/gpt-oss-20b"),
    ]


@pytest.mark.parametrize(
    "erro",
    [
        LimiteRequisicoes("HTTP 429"),
        TempoLimiteExcedido("Timeout")
    ]
)
def test_fallback_sem_retry(
    config, solicitacao, erro
):

    gemini = ProvedorSimulado("gemini", erro)
    groq = ProvedorSimulado("groq")

    fallback = criar_fallback(
        config, gemini, groq
    )

    resposta = fallback.gerar(solicitacao)

    assert resposta.provedor == "groq"
    assert resposta.fallback_utilizado
    assert gemini.chamadas == 1
    assert groq.chamadas == 1


@pytest.mark.parametrize(
    "erro",
    [
        ProvedorIndisponivel("HTTP 503"),
        RespostaInvalida("JSON invalido")
    ]
)
def test_retry_limitado(
    config, solicitacao, erro
):

    gemini = ProvedorSimulado("gemini", erro)
    groq = ProvedorSimulado("groq")

    fallback = criar_fallback(
        config, gemini, groq
    )

    resposta = fallback.gerar(solicitacao)

    assert resposta.provedor == "groq"
    assert gemini.chamadas == (1 if isinstance(erro, RespostaInvalida) else 2)


def test_fallback_deepseek(config, solicitacao):

    gemini = ProvedorSimulado(
        "gemini",
        LimiteRequisicoes("HTTP 429")
    )

    groq = ProvedorSimulado(
        "groq",
        ProvedorIndisponivel("HTTP 503")
    )

    deepseek = ProvedorSimulado("deepseek")

    fallback = criar_fallback(
        config, gemini, groq, deepseek
    )

    resposta = fallback.gerar(solicitacao)

    assert resposta.provedor == "deepseek"
    assert resposta.fallback_utilizado
    assert gemini.chamadas == 1
    assert groq.chamadas == 2
    assert deepseek.chamadas == 1


def test_deepseek_sem_retry(config, solicitacao):

    deepseek = ProvedorSimulado(
        "deepseek",
        ProvedorIndisponivel("HTTP 503")
    )

    fallback = criar_fallback(
        config, deepseek
    )

    with pytest.raises(ProvedoresEsgotados):

        fallback.gerar(solicitacao)

    assert deepseek.chamadas == 1


def test_provedor_desabilitado(config, solicitacao):

    gemini = ProvedorSimulado(
        "gemini",
        habilitado=False
    )

    groq = ProvedorSimulado("groq")

    fallback = criar_fallback(
        config, gemini, groq
    )

    resposta = fallback.gerar(solicitacao)

    assert resposta.provedor == "groq"
    assert gemini.chamadas == 0
    assert resposta.tentativas[0]["status"] == "ignorado"


def test_erro_configuracao(config, solicitacao):

    gemini = ProvedorSimulado(
        "gemini",
        ErroConfiguracao("Configuracao invalida")
    )

    groq = ProvedorSimulado("groq")

    fallback = criar_fallback(
        config, gemini, groq
    )

    resposta = fallback.gerar(solicitacao)

    assert resposta.provedor == "groq"
    assert gemini.chamadas == 1


@pytest.mark.parametrize(
    "erro",
    [
        ViolacaoGovernanca("Bloqueado"),
        ErroNaoRecuperavel("Requisicao invalida")
    ]
)
def test_interrupcao_obrigatoria(
    config, solicitacao, erro
):

    gemini = ProvedorSimulado("gemini", erro)
    groq = ProvedorSimulado("groq")
    deepseek = ProvedorSimulado("deepseek")

    fallback = criar_fallback(
        config, gemini, groq, deepseek
    )

    with pytest.raises(type(erro)):

        fallback.gerar(solicitacao)

    assert groq.chamadas == 0
    assert deepseek.chamadas == 0


def test_provedores_esgotados(config, solicitacao):

    gemini = ProvedorSimulado(
        "gemini",
        LimiteRequisicoes("HTTP 429")
    )

    groq = ProvedorSimulado(
        "groq",
        TempoLimiteExcedido("Timeout")
    )

    deepseek = ProvedorSimulado(
        "deepseek",
        ProvedorIndisponivel("HTTP 503")
    )

    fallback = criar_fallback(
        config, gemini, groq, deepseek
    )

    with pytest.raises(ProvedoresEsgotados) as erro:

        fallback.gerar(solicitacao)

    assert len(erro.value.tentativas) == 3


def test_preservacao_contexto(config, solicitacao):

    gemini = ProvedorSimulado(
        "gemini",
        LimiteRequisicoes("HTTP 429")
    )

    groq = ProvedorSimulado("groq")

    fallback = criar_fallback(
        config, gemini, groq
    )

    fallback.gerar(solicitacao)

    assert (
        gemini.solicitacoes[0].mensagens
        == groq.solicitacoes[0].mensagens
        == solicitacao.mensagens
    )

    assert (
        gemini.solicitacoes[0]
        is not groq.solicitacoes[0]
    )


def test_metricas_execucao(config, solicitacao):

    gemini = ProvedorSimulado("gemini")

    fallback = criar_fallback(config, gemini)

    resposta = fallback.gerar(solicitacao)

    assert resposta.tokens_totais == 30
    assert resposta.tempo_execucao_s >= 0

    assert len(resposta.tentativas) == 1

    registro = resposta.tentativas[0]

    assert registro["status"] == "ok"
    assert registro["tokens_entrada"] == 20
    assert registro["tokens_saida"] == 10
    assert registro["institucional"] is False


def test_registro_institucional(config, solicitacao):

    deepseek = ProvedorSimulado("deepseek")

    fallback = criar_fallback(config, deepseek)

    resposta = fallback.gerar(solicitacao)

    assert resposta.tentativas[0]["institucional"] is True


def test_isolamento_registros(config, solicitacao):

    gemini = ProvedorSimulado("gemini")

    fallback = criar_fallback(config, gemini)

    fallback.gerar(solicitacao)

    registros = fallback.obter_ultima_execucao()

    registros[0]["status"] = "alterado"

    assert (
        fallback.obter_ultima_execucao()[0]["status"]
        == "ok"
    )


def test_resposta_vazia(config, solicitacao):

    gemini = ProvedorSimulado("gemini", "")
    groq = ProvedorSimulado("groq")

    fallback = criar_fallback(
        config, gemini, groq
    )

    resposta = fallback.gerar(solicitacao)

    assert resposta.provedor == "groq"
    assert gemini.chamadas == 1


def test_erro_inesperado(config, solicitacao):

    gemini = ProvedorSimulado(
        "gemini",
        RuntimeError("Falha interna")
    )

    groq = ProvedorSimulado("groq")

    fallback = criar_fallback(
        config, gemini, groq
    )

    with pytest.raises(ErroNaoRecuperavel):

        fallback.gerar(solicitacao)

    assert groq.chamadas == 0


def test_limpeza_entre_execucoes(config, solicitacao):

    gemini = ProvedorSimulado("gemini")

    fallback = criar_fallback(config, gemini)

    fallback.gerar(solicitacao)
    resposta = fallback.gerar(solicitacao)

    assert gemini.chamadas == 2
    assert len(resposta.tentativas) == 1


def test_prazo_total_nao_inicia_nova_chamada(config, solicitacao):
    import time

    groq = ProvedorSimulado("groq")
    groq.timeout_execucao = None
    fallback = criar_fallback(config, groq)
    fallback.prazo_limite = time.monotonic() - 1

    with pytest.raises(ProvedoresEsgotados):
        fallback.gerar(solicitacao)

    assert groq.chamadas == 0


def test_prazo_total_limita_timeout_do_provedor(config, solicitacao):
    import time

    class ProvedorComTimeout(ProvedorSimulado):
        def __init__(self):
            super().__init__("groq")
            self.timeout_execucao = None
            self.timeout_observado = None

        def gerar(self, solicitacao):
            self.timeout_observado = self.timeout_execucao
            return super().gerar(solicitacao)

    groq = ProvedorComTimeout()
    fallback = criar_fallback(config, groq)
    fallback.prazo_limite = time.monotonic() + 0.5

    fallback.gerar(solicitacao)

    assert 0 < groq.timeout_observado <= 0.5
    assert groq.timeout_execucao is None


def test_retentativa_429_respeita_retry_after(config, solicitacao):
    class ProvedorCom429(ProvedorSimulado):
        def __init__(self):
            super().__init__("groq")

        def gerar(self, solicitacao):
            self.chamadas += 1
            if self.chamadas == 1:
                erro = LimiteRequisicoes("HTTP 429")
                erro.retry_after = 0.01
                raise erro
            return RespostaLLM(
                provedor=self.nome,
                modelo=self.modelo,
                texto="resposta",
            )

    groq = ProvedorCom429()
    config = ConfiguracaoLLM(provedores=(), max_retries=1, espera_inicial=0)
    resposta = criar_fallback(config, groq).gerar(solicitacao)

    assert resposta.texto == "resposta"
    assert groq.chamadas == 2


def test_modelo_alternativo_groq_responde_depois_de_429(config):
    from types import SimpleNamespace
    from src.llm.base import ChamadaFerramenta

    def consultar_execucao(ano: int) -> dict:
        return {"ano": ano, "empenhado": 100, "liquidado": 80, "pago": 70}

    class GroqLimitado(ProvedorLLM):
        nome = "groq"
        modelo = "openai/gpt-oss-120b"

        def disponivel(self):
            return True

        def gerar(self, solicitacao):
            raise LimiteRequisicoes("HTTP 429")

    class GroqAlternativo(ProvedorLLM):
        nome = "groq_fallback"
        modelo = "openai/gpt-oss-20b"

        def __init__(self):
            self.chamadas = 0

        def disponivel(self):
            return True

        def gerar(self, solicitacao):
            self.chamadas += 1
            if (
                solicitacao.ferramentas
                and solicitacao.mensagens[-1]["role"] == "user"
            ):
                return RespostaLLM(
                    provedor=self.nome,
                    modelo=self.modelo,
                    chamadas_ferramentas=[
                        ChamadaFerramenta(
                            "call-1",
                            "consultar_execucao",
                            {"ano": 2025},
                        )
                    ],
                )
            return RespostaLLM(
                provedor=self.nome,
                modelo=self.modelo,
                texto="Em 2025: empenhado 100, liquidado 80 e pago 70.",
            )

    agente = SimpleNamespace(
        config=SimpleNamespace(
            system_instruction="Use somente os resultados da ferramenta.",
            tools=[consultar_execucao],
        )
    )
    alternativa = GroqAlternativo()
    fallback = criar_fallback(config, GroqLimitado(), alternativa)

    texto, tentativas = fallback.executar_especialista_externo(
        agente,
        "Quais foram os totais de execução em 2025?",
        "despesas",
    )

    assert texto == "Em 2025: empenhado 100, liquidado 80 e pago 70."
    assert alternativa.chamadas == 2
    assert [item["provedor"] for item in tentativas] == [
        "groq",
        "groq_fallback",
    ]
    assert len(tentativas[1]["telemetria"]["evidencias"]) == 1


def test_fallback_externo_repeticao_controlada_apos_429(config, monkeypatch):
    from types import SimpleNamespace
    from src.llm.base import ChamadaFerramenta

    esperas = []
    monkeypatch.setattr("src.llm.fallback.time.sleep", esperas.append)

    def consultar_ano(ano: int) -> dict:
        """Retorna um resumo agregado do exercício."""
        return {"ano": ano, "total": 10}

    class ProvedorFerramenta429(ProvedorLLM):
        nome = "groq"
        modelo = "modelo_teste"

        def __init__(self):
            self.chamadas = 0

        def disponivel(self):
            return True

        def gerar(self, solicitacao):
            self.chamadas += 1
            if self.chamadas == 1:
                erro = LimiteRequisicoes("HTTP 429")
                erro.retry_after = 17.5
                raise erro
            if self.chamadas == 2:
                return RespostaLLM(
                    provedor=self.nome,
                    modelo=self.modelo,
                    chamadas_ferramentas=[
                        ChamadaFerramenta("call-1", "consultar_ano", {"ano": 2023})
                    ],
                )
            return RespostaLLM(
                provedor=self.nome,
                modelo=self.modelo,
                texto="Resumo agregado de 2023.",
            )

    agente = SimpleNamespace(
        client=None,
        config=SimpleNamespace(
            system_instruction="Use somente dados agregados.",
            tools=[consultar_ano],
        ),
    )
    provedor = ProvedorFerramenta429()
    fallback = criar_fallback(config, provedor)

    resposta, tentativas = fallback.executar_especialista_externo(
        agente,
        "Mostre o resumo de 2023.",
        "despesas",
    )

    assert resposta == "Resumo agregado de 2023."
    assert provedor.chamadas == 3
    assert esperas == [17.5]
    assert [item["status"] for item in tentativas] == ["erro", "ok"]
    assert [item["tentativa"] for item in tentativas] == [1, 2]


def test_fallback_pos_ferramenta_sintetiza_evidencia_sem_reexecutar(config):
    from types import SimpleNamespace

    def consultar_contratos(ano: int) -> dict:
        raise AssertionError("a ferramenta não pode ser chamada na síntese")

    class ProvedorSintese(ProvedorLLM):
        nome = "groq"
        modelo = "modelo_teste"

        def disponivel(self):
            return True

        def gerar(self, solicitacao):
            assert solicitacao.ferramentas == []
            assert "\"total_encontrado\": 17" in solicitacao.mensagens[-1]["content"]
            return RespostaLLM(
                provedor=self.nome,
                modelo=self.modelo,
                texto="Foram encontrados 17 contratos em 2026.",
            )

    agente = SimpleNamespace(
        config=SimpleNamespace(
            system_instruction="Responda com dados públicos.",
            tools=[consultar_contratos],
        )
    )
    evidencias = [{
        "dominio": "contratos",
        "ferramenta": "consultar_contratos",
        "resultado": {"status": "ok", "total_encontrado": 17, "registros": []},
    }]
    fallback = criar_fallback(config, ProvedorSintese())

    texto, tentativas = fallback.executar_especialista_externo(
        agente,
        "Quantos contratos tiveram em 2026?",
        "contratos",
        evidencias_preexistentes=evidencias,
    )

    assert texto == "Foram encontrados 17 contratos em 2026."
    assert tentativas[0]["sintese_evidencias_existentes"] is True
    assert tentativas[0]["ferramentas_reexecutadas"] is False
    assert tentativas[0]["telemetria"]["chamadas"] == []


def test_fallback_especialista_aceita_evidencia_completa_e_rejeita_parcial():
    erro = ProvedorIndisponivel("Gemini indisponível")

    def tentativa(chamadas, evidencias):
        return [{
            "status": "erro",
            "historico_restaurado": True,
            "telemetria": {
                "disponivel": True,
                "erro": None,
                "chamadas": chamadas,
                "evidencias": evidencias,
            },
        }]

    chamada = {"ferramenta": "consultar_contratos", "argumentos": {"ano": 2026}}
    evidencia = {"ferramenta": "consultar_contratos", "resultado": {"total": 17}}

    assert GerenciadorFallback.permitir_fallback_especialista(
        erro,
        tentativa([chamada], [evidencia]),
        "contratos",
        "Quantos contratos em 2026?",
    )
    assert not GerenciadorFallback.permitir_fallback_especialista(
        erro,
        tentativa([chamada], []),
        "contratos",
        "Quantos contratos em 2026?",
    )


def test_sintese_compacta_registros_sem_perder_agregados():
    evidencias = [{
        "ferramenta": "consultar_contratos",
        "resultado": {
            "total_encontrado": 17,
            "registros": [{"id": str(indice)} for indice in range(20)],
        },
    }]

    compactadas = GerenciadorFallback._compactar_evidencias(evidencias)

    assert compactadas[0]["resultado"]["total_encontrado"] == 17
    assert len(compactadas[0]["resultado"]["registros"]) == 3
    assert "Amostra de 3 entre 20" in compactadas[0]["resultado"]["registros_amostra_parcial"]


def test_fallback_externo_recupera_falha_depois_da_ferramenta_sem_repetir(config):
    from types import SimpleNamespace
    from src.llm.base import ChamadaFerramenta

    contador_ferramenta = {"chamadas": 0}

    def consultar_contratos(ano: int) -> dict:
        contador_ferramenta["chamadas"] += 1
        return {
            "status": "ok",
            "ano": ano,
            "total_encontrado": 8,
            "registros": [{"numero": indice} for indice in range(8)],
        }

    class ProvedorGroq(ProvedorLLM):
        nome = "groq"
        modelo = "modelo_teste"

        def disponivel(self):
            return True

        def gerar(self, solicitacao):
            if solicitacao.ferramentas:
                if solicitacao.mensagens[-1]["role"] == "user":
                    return RespostaLLM(
                        provedor=self.nome,
                        modelo=self.modelo,
                        chamadas_ferramentas=[
                            ChamadaFerramenta("id-1", "consultar_contratos", {"ano": 2026})
                        ],
                    )
            erro = ErroNaoRecuperavel("Contexto acima do limite")
            erro.status_code = 413
            raise erro

    class ProvedorOpenRouter(ProvedorLLM):
        nome = "openrouter"
        modelo = "modelo_teste"

        def disponivel(self):
            return True

        def gerar(self, solicitacao):
            assert solicitacao.ferramentas == []
            payload = solicitacao.mensagens[-1]["content"]
            assert '"total_encontrado": 8' in payload
            assert payload.count('"numero"') == 3
            assert "Amostra de 3 entre 8" in payload
            return RespostaLLM(
                provedor=self.nome,
                modelo=self.modelo,
                texto="A consulta encontrou 8 contratos originais em 2026.",
            )

    agente = SimpleNamespace(
        config=SimpleNamespace(
            system_instruction="Responda somente com base nas ferramentas.",
            tools=[consultar_contratos],
        )
    )
    fallback = criar_fallback(config, ProvedorGroq(), ProvedorOpenRouter())

    texto, tentativas = fallback.executar_especialista_externo(
        agente,
        "Quantos contratos originais foram registrados em 2026?",
        "contratos",
    )

    assert texto == "A consulta encontrou 8 contratos originais em 2026."
    assert contador_ferramenta["chamadas"] == 1
    assert tentativas[-1]["sintese_evidencias_existentes"] is True
    assert tentativas[-1]["ferramentas_reexecutadas"] is False


def test_sintese_repete_uma_vez_apos_429_com_retry_after_maior_que_10(config, monkeypatch):
    esperas = []
    monkeypatch.setattr("src.llm.fallback.time.sleep", esperas.append)

    class Provedor429(ProvedorLLM):
        nome = "groq"
        modelo = "modelo_teste"

        def __init__(self):
            self.chamadas = 0

        def disponivel(self):
            return True

        def gerar(self, solicitacao):
            assert solicitacao.ferramentas == []
            self.chamadas += 1
            if self.chamadas == 1:
                erro = LimiteRequisicoes("HTTP 429")
                erro.retry_after = 18.0
                raise erro
            return RespostaLLM(
                provedor=self.nome,
                modelo=self.modelo,
                texto="Resposta baseada na evidência existente.",
            )

    fallback = criar_fallback(config, Provedor429())
    evidencias = [{
        "ferramenta": "consultar_total",
        "resultado": {"total": 123},
    }]

    texto, tentativas = fallback._sintetizar_com_evidencias(
        instrucoes="Use somente a evidência.",
        pergunta="Qual é o total?",
        dominio="contratos",
        evidencias=evidencias,
        provedores_permitidos=("groq",),
    )

    assert texto == "Resposta baseada na evidência existente."
    assert esperas == [18.0]
    assert len(tentativas) == 2
    assert [item["retry"] for item in tentativas] == [False, True]
