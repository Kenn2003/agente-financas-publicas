import pytest

from src.llm.base import (
    ProvedorLLM,
    SolicitacaoLLM,
    RespostaLLM
)

from src.llm.config import ConfiguracaoLLM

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
    assert gemini.chamadas == 2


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
    assert gemini.chamadas == 2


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
