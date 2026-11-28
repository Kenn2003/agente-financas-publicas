import time

from copy import deepcopy
from datetime import datetime

from src.llm.base import (
    ProvedorLLM,
    SolicitacaoLLM,
    RespostaLLM
)

from src.llm.config import (
    ConfiguracaoLLM,
    carregar_configuracao
)

from src.llm.exceptions import (
    ErroConfiguracao,
    ErroNaoRecuperavel,
    ErroRecuperavel,
    ViolacaoGovernanca,
    LimiteRequisicoes,
    TempoLimiteExcedido,
    RespostaInvalida,
    ProvedoresEsgotados
)

from src.llm.providers import (
    ProvedorGemini,
    ProvedorOpenAICompatible
)


VERSAO = "1.0.0"


class GerenciadorFallback:

    def __init__(
        self,
        config: ConfiguracaoLLM | None = None,
        provedores: list[ProvedorLLM] | None = None
    ):

        self.config = (
            config
            if config is not None
            else carregar_configuracao()
        )

        self.provedores = (
            provedores
            if provedores is not None
            else self._criar_provedores()
        )

        self.ultima_execucao = []


    def _criar_provedores(self):

        provedores = []

        for config in self.config.provedores:

            if config.nome == "gemini":

                provedor = ProvedorGemini(config)

            else:

                provedor = (
                    ProvedorOpenAICompatible(config)
                )

            provedores.append(provedor)

        return provedores


    def _registrar(
        self,
        provedor,
        status,
        tentativa=0,
        tempo_s=0.0,
        erro=None,
        resposta=None
    ):

        registro = {
            "provedor": provedor.nome,
            "modelo": provedor.modelo,
            "status": status,
            "tentativa": tentativa,
            "tempo_s": round(tempo_s, 4),
            "tipo_erro": (
                type(erro).__name__
                if erro is not None
                else None
            ),
            "tokens_entrada": (
                resposta.tokens_entrada
                if resposta is not None
                else None
            ),
            "tokens_saida": (
                resposta.tokens_saida
                if resposta is not None
                else None
            ),
            "institucional": (
                provedor.nome == "deepseek"
            ),
            "data": (
                datetime.now()
                .astimezone()
                .isoformat()
            )
        }

        self.ultima_execucao.append(registro)


    def _max_tentativas(self, provedor):

        # Preservacao dos creditos institucionais.
        if provedor.nome == "deepseek":
            return 1

        return 1 + self.config.max_retries


    def gerar(
        self,
        solicitacao: SolicitacaoLLM
    ) -> RespostaLLM:

        self.ultima_execucao = []

        inicio_global = time.perf_counter()

        for indice, provedor in enumerate(
            self.provedores
        ):

            if not provedor.disponivel():

                self._registrar(
                    provedor,
                    status="ignorado"
                )

                continue

            max_tentativas = (
                self._max_tentativas(provedor)
            )

            for tentativa in range(
                1, max_tentativas + 1
            ):

                inicio = time.perf_counter()

                try:

                    resposta = provedor.gerar(
                        deepcopy(solicitacao)
                    )

                    if not resposta.valida:

                        raise RespostaInvalida(
                            "Resposta sem conteudo valido."
                        )

                    self._registrar(
                        provedor,
                        status="ok",
                        tentativa=tentativa,
                        tempo_s=(
                            time.perf_counter() - inicio
                        ),
                        resposta=resposta
                    )

                    resposta.fallback_utilizado = (
                        indice > 0
                    )

                    resposta.tentativas = deepcopy(
                        self.ultima_execucao
                    )

                    resposta.tempo_execucao_s = round(
                        time.perf_counter()
                        - inicio_global,
                        4
                    )

                    return resposta

                except ViolacaoGovernanca as erro:

                    self._registrar(
                        provedor,
                        status="bloqueado_governanca",
                        tentativa=tentativa,
                        tempo_s=(
                            time.perf_counter() - inicio
                        ),
                        erro=erro
                    )

                    raise

                except ErroNaoRecuperavel as erro:

                    self._registrar(
                        provedor,
                        status="erro_nao_recuperavel",
                        tentativa=tentativa,
                        tempo_s=(
                            time.perf_counter() - inicio
                        ),
                        erro=erro
                    )

                    raise

                except ErroConfiguracao as erro:

                    self._registrar(
                        provedor,
                        status="erro_configuracao",
                        tentativa=tentativa,
                        tempo_s=(
                            time.perf_counter() - inicio
                        ),
                        erro=erro
                    )

                    break

                except ErroRecuperavel as erro:

                    self._registrar(
                        provedor,
                        status="erro_recuperavel",
                        tentativa=tentativa,
                        tempo_s=(
                            time.perf_counter() - inicio
                        ),
                        erro=erro
                    )

                    # Nao repetir requisicoes que
                    # atingiram a cota ou o timeout.
                    if isinstance(
                        erro,
                        (
                            LimiteRequisicoes,
                            TempoLimiteExcedido
                        )
                    ):

                        break

                    if tentativa < max_tentativas:

                        espera = (
                            self.config.espera_inicial
                            * (2 ** (tentativa - 1))
                        )

                        time.sleep(espera)

                except Exception as erro:

                    self._registrar(
                        provedor,
                        status="erro_inesperado",
                        tentativa=tentativa,
                        tempo_s=(
                            time.perf_counter() - inicio
                        ),
                        erro=erro
                    )

                    raise ErroNaoRecuperavel(
                        "Falha interna no gerenciador."
                    ) from None

        raise ProvedoresEsgotados(
            tentativas=deepcopy(
                self.ultima_execucao
            )
        )


    def obter_ultima_execucao(self):

        return deepcopy(
            self.ultima_execucao
        )
