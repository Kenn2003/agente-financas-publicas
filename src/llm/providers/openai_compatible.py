import json
import logging
import re
import time
import traceback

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
        self.timeout_execucao = None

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

            def erro_com_status(excecao):
                excecao.status_code = status
                return excecao

            if status == 429:

                limite = LimiteRequisicoes(
                    f"Limite atingido em {self.nome}."
                )
                headers = getattr(
                    getattr(erro, "response", None), "headers", {}
                )
                espera = None
                for nome_cabecalho in (
                    "retry-after",
                    "x-ratelimit-reset-tokens",
                    "x-ratelimit-reset-requests",
                ):
                    valor = headers.get(nome_cabecalho) if headers else None
                    if valor:
                        try:
                            espera = float(str(valor).lower().removesuffix("s"))
                            break
                        except ValueError:
                            pass
                if espera is None:
                    corpo = getattr(erro, "body", None)
                    mensagem = ""
                    if isinstance(corpo, dict):
                        detalhe = corpo.get("error", {})
                        if isinstance(detalhe, dict):
                            mensagem = str(detalhe.get("message", ""))
                    encontrado = re.search(
                        r"try again in\s+([0-9]+(?:\.[0-9]+)?)\s*s",
                        mensagem,
                        re.IGNORECASE,
                    )
                    if encontrado:
                        espera = float(encontrado.group(1))
                if espera is not None and espera >= 0:
                    limite.retry_after = espera
                raise erro_com_status(limite) from None

            if status in (401, 402, 403, 404):

                raise erro_com_status(ErroConfiguracao(
                    f"Configuracao indisponivel em "
                    f"{self.nome}: HTTP {status}."
                )) from None

            if status == 408:

                raise erro_com_status(TempoLimiteExcedido(
                    f"Timeout em {self.nome}."
                )) from None

            if status >= 500:

                raise erro_com_status(ProvedorIndisponivel(
                    f"Falha em {self.nome}: HTTP {status}."
                )) from None

            raise erro_com_status(ErroNaoRecuperavel(
                f"Requisicao rejeitada por {self.nome}: "
                f"HTTP {status}."
            )) from None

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
            "temperature": solicitacao.temperatura
        }

        # A API Groq segue a interface OpenAI, mas os modelos GPT-OSS
        # exigem formato de raciocinio parsed/hidden quando usam tools.
        # Tambem adotamos o nome atual do limite de saida nessa API.
        if self.nome == "groq":
            parametros["max_completion_tokens"] = solicitacao.max_tokens
        else:
            parametros["max_tokens"] = solicitacao.max_tokens

        if solicitacao.ferramentas:

            parametros["tools"] = deepcopy(
                solicitacao.ferramentas
            )

            parametros["tool_choice"] = "auto"

        if self.nome == "groq" and "gpt-oss" in self.modelo.lower():
            # GPT-OSS no Groq usa include_reasoning. O argumento
            # nao padrao precisa ir em extra_body no SDK OpenAI.
            parametros["extra_body"] = {"include_reasoning": False}

        if solicitacao.resposta_json:

            if solicitacao.ferramentas:

                raise ErroNaoRecuperavel(
                    "JSON estruturado e ferramentas "
                    "simultaneas ainda nao homologados."
                )

            parametros["response_format"] = {
                "type": "json_object"
            }

        if self.timeout_execucao is not None:
            parametros["timeout"] = self.timeout_execucao
            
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
            pilha = "".join(traceback.format_tb(erro.__traceback__))
            status = getattr(erro, "status_code", None)
            detalhe = str(erro)
            if self.config.api_key:
                detalhe = detalhe.replace(self.config.api_key, "[REDACTED]")
            logging.getLogger(__name__).error(
                "Falha no provedor %s: tipo=%s status_http=%s detalhe=%s\n%s",
                self.nome,
                type(erro).__name__,
                status,
                detalhe[:400],
                pilha,
            )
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
