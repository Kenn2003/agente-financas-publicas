import json
import time

from copy import deepcopy

from openai import (
    OpenAI,
    APIConnectionError,
    APITimeoutError,
    APIStatusError
)

from src.llm.base import (
    ProvedorLLM,
    SolicitacaoLLM,
    RespostaLLM,
    ChamadaFerramenta
)

from src.llm.config import ConfiguracaoProvedor

from src.llm.exceptions import (
    ErroConfiguracao,
    ErroNaoRecuperavel,
    LimiteRequisicoes,
    ProvedorIndisponivel,
    TempoLimiteExcedido,
    RespostaInvalida
)


class ProvedorOpenAICompatible(ProvedorLLM):

    def __init__(
        self,
        config: ConfiguracaoProvedor
    ):

        self.config = config
        self.nome = config.nome
        self.modelo = config.modelo

        self._cliente = None

    def disponivel(self) -> bool:

        return bool(
            self.config.configurado
            and self.config.base_url
        )

    def _obter_cliente(self):

        if not self.disponivel():

            raise ErroConfiguracao(
                f"Provedor {self.nome} nao configurado."
            )

        if self._cliente is None:

            self._cliente = OpenAI(
                api_key=self.config.api_key,
                base_url=self.config.base_url,
                timeout=self.config.timeout,

                # O fallback central controla tentativas.
                max_retries=0
            )

        return self._cliente

    def _tratar_erro(self, erro):

        if isinstance(erro, APITimeoutError):

            raise TempoLimiteExcedido(
                f"Timeout em {self.nome}."
            ) from None

        if isinstance(erro, APIConnectionError):

            raise ProvedorIndisponivel(
                f"Falha de conexao em {self.nome}."
            ) from None

        if isinstance(erro, APIStatusError):

            status = erro.status_code

            if status == 429:

                raise LimiteRequisicoes(
                    f"Limite atingido em {self.nome}."
                ) from None

            if status in (401, 403, 404):

                raise ErroConfiguracao(
                    f"Configuracao indisponivel em "
                    f"{self.nome}: HTTP {status}."
                ) from None

            if status == 408:

                raise TempoLimiteExcedido(
                    f"Timeout em {self.nome}."
                ) from None

            if status >= 500:

                raise ProvedorIndisponivel(
                    f"Falha em {self.nome}: HTTP {status}."
                ) from None

            raise ErroNaoRecuperavel(
                f"Requisicao rejeitada por {self.nome}: "
                f"HTTP {status}."
            ) from None

        raise ErroNaoRecuperavel(
            f"Erro inesperado em {self.nome}: "
            f"{type(erro).__name__}."
        ) from None

    def gerar(
        self,
        solicitacao: SolicitacaoLLM
    ) -> RespostaLLM:

        cliente = self._obter_cliente()

        inicio = time.perf_counter()

        parametros = {
            "model": self.modelo,
            "messages": deepcopy(
                solicitacao.mensagens
            ),
            "temperature": solicitacao.temperatura,
            "max_tokens": solicitacao.max_tokens
        }

        if solicitacao.ferramentas:

            parametros["tools"] = deepcopy(
                solicitacao.ferramentas
            )

            parametros["tool_choice"] = "auto"

        if solicitacao.resposta_json:

            if solicitacao.ferramentas:

                raise ErroNaoRecuperavel(
                    "JSON estruturado e ferramentas "
                    "simultaneas ainda nao homologados."
                )

            parametros["response_format"] = {
                "type": "json_object"
            }
            
        if self.nome == "deepseek":

            parametros["extra_body"] = {
                "reasoning": {
                    "enabled": True
                }
            }

        try:

            resposta = (
                cliente.chat.completions.create(
                    **parametros
                )
            )
            

        except Exception as erro:

            self._tratar_erro(erro)

        if not resposta.choices:

            raise RespostaInvalida(
                f"Resposta sem alternativas: {self.nome}."
            )

        escolha = resposta.choices[0]

        mensagem = escolha.message

        motivo = escolha.finish_reason

        if motivo == "content_filter":

            raise ErroNaoRecuperavel(
                "Resposta bloqueada pelo provedor."
            )

        if motivo == "length":

            raise RespostaInvalida(
                "Resposta truncada pelo limite de tokens."
            )

        chamadas = []

        for chamada in mensagem.tool_calls or []:

            if chamada.type != "function":

                raise RespostaInvalida(
                    "Tipo de ferramenta nao suportado."
                )

            try:

                argumentos = json.loads(
                    chamada.function.arguments
                )

            except (TypeError, ValueError):

                raise RespostaInvalida(
                    "Argumentos de ferramenta invalidos."
                ) from None

            if not isinstance(argumentos, dict):

                raise RespostaInvalida(
                    "Argumentos devem ser um objeto JSON."
                )

            if not chamada.id or not chamada.function.name:

                raise RespostaInvalida(
                    "Identificacao de ferramenta invalida."
                )

            chamadas.append(
                ChamadaFerramenta(
                    id=chamada.id,
                    nome=chamada.function.name,
                    argumentos=argumentos
                )
            )

        uso = getattr(resposta, "usage", None)

        resultado = RespostaLLM(
            provedor=self.nome,
            modelo=self.modelo,
            texto=mensagem.content or "",
            chamadas_ferramentas=chamadas,
            tokens_entrada=getattr(
                uso, "prompt_tokens", None
            ),
            tokens_saida=getattr(
                uso, "completion_tokens", None
            ),
            tempo_execucao_s=round(
                time.perf_counter() - inicio,
                4
            ),
            motivo_encerramento=motivo
        )

        if not resultado.valida:

            raise RespostaInvalida(
                f"Resposta vazia em {self.nome}."
            )

        if solicitacao.resposta_json:

            try:

                objeto = json.loads(resultado.texto)

                if not isinstance(objeto, dict):
                    raise ValueError

                json.dumps(objeto, allow_nan=False)

            except (TypeError, ValueError):

                raise RespostaInvalida(
                    "Resposta JSON invalida."
                ) from None

        return resultado
