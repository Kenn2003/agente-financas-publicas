class LLMError(Exception):
    """Erro base da camada de modelos de linguagem."""


class ErroRecuperavel(LLMError):
    """Permite nova tentativa ou troca de provedor."""


class LimiteRequisicoes(ErroRecuperavel):
    """Limite temporario de requisicoes."""


class ProvedorIndisponivel(ErroRecuperavel):
    """Provedor temporariamente indisponivel."""


class TempoLimiteExcedido(ErroRecuperavel):
    """Tempo limite de requisicao excedido."""


class RespostaInvalida(ErroRecuperavel):
    """Resposta vazia ou estruturalmente invalida."""


class ErroConfiguracao(LLMError):
    """Provedor sem configuracao valida."""


class ErroNaoRecuperavel(LLMError):
    """Erro que nao deve ser repetido automaticamente."""


class ViolacaoGovernanca(ErroNaoRecuperavel):
    """Operacao bloqueada pelas regras de governanca."""


class ProvedoresEsgotados(LLMError):
    """Nenhum provedor conseguiu concluir a solicitacao."""

    def __init__(self, tentativas=None):

        self.tentativas = tentativas or []

        super().__init__(
            "Nenhum provedor disponivel conseguiu "
            "concluir a solicitacao."
        )
