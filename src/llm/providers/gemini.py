import json
import time

from uuid import uuid4

from google import genai
from google.genai import types, errors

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


class ProvedorGemini(ProvedorLLM):

    def __init__(
        self,
        config: ConfiguracaoProvedor
    ):

        self.config = config
        self.nome = config.nome
        self.modelo = config.modelo
        self._cliente = None
        self._cliente_timeout_s = None
        self.timeout_execucao = None

    def disponivel(self) -> bool:

        return self.config.configurado

    def _obter_cliente(self):

        if not self.disponivel():

            raise ErroConfiguracao(
                "Gemini nao configurado."
            )

        timeout_s = min(
            self.config.timeout,
            self.timeout_execucao or self.config.timeout,
        )
        if self._cliente is None or self._cliente_timeout_s != timeout_s:

            self._cliente = genai.Client(
                api_key=self.config.api_key,
                http_options=types.HttpOptions(
                    timeout=int(
                        timeout_s * 1000
                    ),
                    retry_options=types.HttpRetryOptions(
                        attempts=1
                    )
                )
            )
            self._cliente_timeout_s = timeout_s

        return self._cliente

    def _converter_mensagens(self, mensagens):

        instrucoes = []
        conteudos = []
        chamadas_registradas = {}

        for mensagem in mensagens:

            papel = mensagem["role"]
            texto = mensagem.get("content") or ""

            if papel == "system":

                instrucoes.append(texto)
                continue

            partes = []

            if papel == "tool":

                chamada_id = mensagem.get(
                    "tool_call_id"
                )

                nome = chamadas_registradas.get(
                    chamada_id
                )

                if not nome:

                    raise ErroNaoRecuperavel(
                        "Resultado sem chamada "
                        "de ferramenta correspondente."
                    )

                try:

                    resultado = json.loads(texto)

                except (TypeError, ValueError):

                    resultado = texto

                if not isinstance(resultado, dict):

                    resultado = {
                        "resultado": resultado
                    }

                partes.append(
                    types.Part(
                        function_response=types.FunctionResponse(
                            id=chamada_id,
                            name=nome,
                            response=resultado
                        )
                    )
                )

                papel_gemini = "user"

            elif papel in ("user", "assistant"):

                papel_gemini = (
                    "model"
                    if papel == "assistant"
                    else "user"
                )

                if texto:

                    partes.append(
                        types.Part.from_text(
                            text=texto
                        )
                    )

                for chamada in mensagem.get(
                    "tool_calls", []
                ):

                    if papel != "assistant":

                        raise ErroNaoRecuperavel(
                            "Chamada de ferramenta "
                            "fora da mensagem do modelo."
                        )

                    funcao = chamada["function"]

                    argumentos = json.loads(
                        funcao["arguments"]
                    )

                    chamada_id = chamada["id"]

                    chamadas_registradas[
                        chamada_id
                    ] = funcao["name"]

                    partes.append(
                        types.Part(
                            function_call=types.FunctionCall(
                                id=chamada_id,
                                name=funcao["name"],
                                args=argumentos
                            )
                        )
                    )

            else:

                raise ErroNaoRecuperavel(
                    "Papel de mensagem nao suportado."
                )

            if partes:

                if (
                    conteudos
                    and conteudos[-1].role
                    == papel_gemini
                ):

                    conteudos[-1].parts.extend(
                        partes
                    )

                else:

                    conteudos.append(
                        types.Content(
                            role=papel_gemini,
                            parts=partes
                        )
                    )

        return "\n\n".join(instrucoes), conteudos

    def _converter_ferramentas(self, ferramentas):

        declaracoes = []

        for ferramenta in ferramentas:

            if ferramenta.get("type") != "function":

                raise ErroNaoRecuperavel(
                    "Tipo de ferramenta nao suportado."
                )

            funcao = ferramenta["function"]

            declaracoes.append(
                types.FunctionDeclaration(
                    name=funcao["name"],
                    description=funcao.get(
                        "description", ""
                    ),
                    parameters_json_schema=funcao.get(
                        "parameters",
                        {
                            "type": "object",
                            "properties": {}
                        }
                    )
                )
            )

        if not declaracoes:
            return []

        return [
            types.Tool(
                function_declarations=declaracoes
            )
        ]

    def _tratar_erro(self, erro):

        if isinstance(erro, errors.APIError):

            codigo = getattr(erro, "code", None)

            if codigo == 429:

                raise LimiteRequisicoes(
                    "Limite de requisicoes do Gemini."
                ) from None

            if codigo in (401, 403, 404):

                raise ErroConfiguracao(
                    f"Gemini: HTTP {codigo}."
                ) from None

            if codigo in (408, 504):

                raise TempoLimiteExcedido(
                    "Timeout no Gemini."
                ) from None

            if (
                isinstance(codigo, int)
                and codigo >= 500
            ):

                raise ProvedorIndisponivel(
                    f"Gemini: HTTP {codigo}."
                ) from None

            raise ErroNaoRecuperavel(
                f"Requisicao Gemini rejeitada: "
                f"HTTP {codigo}."
            ) from None

        # Compatibilidade com diferentes transportes
        # HTTP utilizados pelo SDK.

        classes = {
            classe.__name__
            for classe in type(erro).__mro__
        }

        if classes.intersection({
            "TimeoutError",
            "TimeoutException",
            "ReadTimeout",
            "ConnectTimeout",
            "WriteTimeout",
            "PoolTimeout"
        }):

            raise TempoLimiteExcedido(
                "Timeout no Gemini."
            ) from None

        if classes.intersection({
            "ConnectionError",
            "ConnectError",
            "NetworkError",
            "TransportError"
        }):

            raise ProvedorIndisponivel(
                "Falha de conexao com Gemini."
            ) from None

        raise ErroNaoRecuperavel(
            f"Erro inesperado no Gemini: "
            f"{type(erro).__name__}."
        ) from None

    def gerar(
        self,
        solicitacao: SolicitacaoLLM
    ) -> RespostaLLM:

        cliente = self._obter_cliente()

        inicio = time.perf_counter()

        system_prompt, conteudos = (
            self._converter_mensagens(
                solicitacao.mensagens
            )
        )

        parametros = {
            "temperature": solicitacao.temperatura,
            "max_output_tokens": solicitacao.max_tokens,
            "automatic_function_calling": (
                types.AutomaticFunctionCallingConfig(
                    disable=True
                )
            )
        }

        if system_prompt:

            parametros["system_instruction"] = (
                system_prompt
            )

        if solicitacao.ferramentas:

            parametros["tools"] = (
                self._converter_ferramentas(
                    solicitacao.ferramentas
                )
            )

        if solicitacao.resposta_json:

            if solicitacao.ferramentas:

                raise ErroNaoRecuperavel(
                    "JSON estruturado e ferramentas "
                    "simultaneas ainda nao homologados."
                )

            parametros["response_mime_type"] = (
                "application/json"
            )

            if solicitacao.esquema_resposta:

                parametros["response_json_schema"] = (
                    solicitacao.esquema_resposta
                )

        try:

            resposta = cliente.models.generate_content(
                model=self.modelo,
                contents=conteudos,
                config=types.GenerateContentConfig(
                    **parametros
                )
            )

        except Exception as erro:

            self._tratar_erro(erro)

        if not resposta.candidates:

            feedback = getattr(
                resposta, "prompt_feedback", None
            )

            bloqueio = getattr(
                feedback, "block_reason", None
            )

            if bloqueio and str(bloqueio).split(".")[-1] != (
                "BLOCK_REASON_UNSPECIFIED"
            ):

                raise ErroNaoRecuperavel(
                    "Solicitacao bloqueada pelo Gemini."
                )

            raise RespostaInvalida(
                "Gemini retornou resposta sem candidatos."
            )

        candidato = resposta.candidates[0]

        motivo = str(
            candidato.finish_reason or ""
        ).split(".")[-1]

        if motivo in (
            "SAFETY",
            "BLOCKLIST",
            "PROHIBITED_CONTENT",
            "SPII",
            "RECITATION"
        ):

            raise ErroNaoRecuperavel(
                "Resposta bloqueada pelo Gemini."
            )

        if motivo in (
            "MAX_TOKENS",
            "MALFORMED_FUNCTION_CALL",
            "UNEXPECTED_TOOL_CALL"
        ):

            raise RespostaInvalida(
                f"Resposta Gemini invalida: {motivo}."
            )

        textos = []
        chamadas = []

        partes = (
            getattr(
                candidato.content,
                "parts",
                None
            ) or []
        )

        for parte in partes:

            if getattr(parte, "thought", False):
                continue

            if parte.text:

                textos.append(parte.text)

            chamada = parte.function_call

            if chamada:

                argumentos = dict(
                    chamada.args or {}
                )

                if not chamada.name:

                    raise RespostaInvalida(
                        "Ferramenta sem identificacao."
                    )

                try:

                    json.dumps(
                        argumentos,
                        allow_nan=False
                    )

                except (TypeError, ValueError):

                    raise RespostaInvalida(
                        "Argumentos invalidos."
                    ) from None

                chamadas.append(
                    ChamadaFerramenta(
                        id=(
                            chamada.id
                            or f"call_{uuid4().hex}"
                        ),
                        nome=chamada.name,
                        argumentos=argumentos
                    )
                )

        uso = resposta.usage_metadata

        resultado = RespostaLLM(
            provedor=self.nome,
            modelo=self.modelo,
            texto="\n".join(textos),
            chamadas_ferramentas=chamadas,
            tokens_entrada=getattr(
                uso, "prompt_token_count", None
            ),
            tokens_saida=getattr(
                uso, "candidates_token_count", None
            ),
            tempo_execucao_s=round(
                time.perf_counter() - inicio,
                4
            ),
            motivo_encerramento=motivo
        )

        if not resultado.valida:

            raise RespostaInvalida(
                "Resposta Gemini vazia."
            )

        if solicitacao.resposta_json:

            try:

                objeto = json.loads(
                    resultado.texto
                )

                if not isinstance(objeto, dict):
                    raise ValueError

                json.dumps(objeto, allow_nan=False)

            except (TypeError, ValueError):

                raise RespostaInvalida(
                    "JSON Gemini invalido."
                ) from None

        return resultado
