from types import SimpleNamespace

from src.llm.base import SolicitacaoLLM
from src.llm.config import ConfiguracaoProvedor
from src.llm.providers.openai_compatible import ProvedorOpenAICompatible


class CompletionsSimuladas:
    def __init__(self):
        self.parametros = None

    def create(self, **parametros):
        self.parametros = parametros
        return SimpleNamespace(
            choices=[SimpleNamespace(
                finish_reason="stop",
                message=SimpleNamespace(content="resposta", tool_calls=[]),
            )],
            usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1),
        )


def test_groq_gpt_oss_envia_include_reasoning_em_extra_body():
    config = ConfiguracaoProvedor(
        nome="groq",
        modelo="openai/gpt-oss-120b",
        api_key="teste",
        base_url="https://api.groq.com/openai/v1",
    )
    provedor = ProvedorOpenAICompatible(config)
    completions = CompletionsSimuladas()
    provedor._cliente = SimpleNamespace(
        chat=SimpleNamespace(completions=completions)
    )
    solicitacao = SolicitacaoLLM(
        mensagens=[{"role": "user", "content": "teste"}],
        ferramentas=[{"type": "function", "function": {"name": "f"}}],
    )

    provedor.gerar(solicitacao)

    assert completions.parametros["extra_body"] == {"include_reasoning": False}
    assert "reasoning_format" not in completions.parametros
    assert completions.parametros["max_completion_tokens"] == 4096
