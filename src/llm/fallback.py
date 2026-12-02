import inspect
import json
import time
from copy import deepcopy
from datetime import datetime

from google.genai import types
from jsonschema import Draft202012Validator

from src.llm.base import ProvedorLLM, RespostaLLM, SolicitacaoLLM
from src.llm.config import ConfiguracaoLLM, carregar_configuracao
from src.llm.exceptions import (
    ErroConfiguracao,
    ErroNaoRecuperavel,
    ErroRecuperavel,
    LimiteRequisicoes,
    ProvedoresEsgotados,
    RespostaInvalida,
    TempoLimiteExcedido,
    ViolacaoGovernanca,
)
from src.llm.providers import ProvedorGemini, ProvedorOpenAICompatible

from .exceptions import ProvedorIndisponivel

VERSAO = "1.0.0"

def converter_ferramentas_especialista(agente):
    """
    Converte as ferramentas Python nativas do especialista
    para o formato OpenAI-compatible.

    Retorna as declaracoes e o registro das funcoes
    autorizadas para execucao.
    """

    declaracoes = []
    funcoes = {}

    for funcao in agente.config.tools:

        if not callable(funcao):
            raise ErroConfiguracao(
                "Ferramenta do especialista nao suportada."
            )

        declaracao = types.FunctionDeclaration.from_callable(
            client=agente.client,
            callable=funcao,
            use_json_schema=True
        )

        nome = declaracao.name

        if not nome or nome in funcoes:
            raise ErroConfiguracao(
                "Identificacao de ferramenta invalida."
            )

        parametros = declaracao.parameters_json_schema

        if parametros is None:

            if declaracao.parameters is not None:

                parametros = (
                    declaracao.parameters.model_dump(
                        mode="json",
                        by_alias=True,
                        exclude_none=True
                    )
                )

            else:

                parametros = {
                    "type": "object",
                    "properties": {}
                }

        declaracoes.append({
            "type": "function",
            "function": {
                "name": nome,
                "description": declaracao.description or "",
                "parameters": parametros
            }
        })

        funcoes[nome] = funcao

    if not funcoes:
        raise ErroConfiguracao(
            "Especialista sem ferramentas disponiveis."
        )

    return declaracoes, funcoes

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

                    # Valida respostas estruturadas antes
                    # de encerrar a cadeia de fallback.
                    if (
                        solicitacao.resposta_json
                        and solicitacao.esquema_resposta
                    ):

                        try:

                            conteudo = json.loads(
                                resposta.texto
                            )

                        except (
                            json.JSONDecodeError,
                            TypeError
                        ):

                            raise RespostaInvalida(
                                "JSON de resposta invalido."
                            ) from None

                        validador = Draft202012Validator(
                            solicitacao.esquema_resposta
                        )

                        if not validador.is_valid(conteudo):

                            raise RespostaInvalida(
                                "Resposta incompativel "
                                "com o esquema solicitado."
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
                            TempoLimiteExcedido,
                            RespostaInvalida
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
        
    @staticmethod
    def permitir_fallback_especialista(
        erro,
        tentativas,
        dominio,
        pergunta
    ) -> bool:

        dominios_autorizados = {
            "receitas",
            "despesas",
            "licitacoes",
            "contratos",
            "divida_ativa"
        }

        if dominio not in dominios_autorizados:
            return False

        if not isinstance(pergunta, str) or not pergunta.strip():
            return False

        if not isinstance(
            erro,
            (
                ProvedorIndisponivel,
                LimiteRequisicoes,
                TempoLimiteExcedido,
                RespostaInvalida
            )
        ):
            return False

        if not tentativas:
            return False

        for registro in tentativas:

            telemetria = registro.get("telemetria") or {}

            if (
                registro.get("status") == "ok"
                or registro.get("erro_restauracao")
                or not registro.get("historico_restaurado")
                or not telemetria.get("disponivel")
                or telemetria.get("erro")
            ):
                return False

        return True
        
    def executar_especialista_externo(
        self,
        agente,
        pergunta: str,
        dominio: str,
        max_rodadas: int = 4,
        provedores_permitidos: tuple[str, ...] = (
            "groq",
            "openrouter",
            "deepseek"
        )
    ) -> tuple[str, list[dict]]:
        """
        Recuperacao externa de um especialista Gemini.

        Preserva o prompt e as ferramentas autorizadas.
        Utiliza exclusivamente Groq e DeepSeek habilitados.
        Nao modifica o chat nativo do especialista.
        """

        if not isinstance(pergunta, str) or not pergunta.strip():
            raise ValueError("Pergunta invalida.")

        if not 2 <= max_rodadas <= 6:
            raise ValueError("Limite de rodadas invalido.")

        declaracoes, funcoes = (
            converter_ferramentas_especialista(agente)
        )
        
        # Restricao operacional do escopo piloto.
        dominios_autorizados = {
            "receitas",
            "despesas",
            "licitacoes",
            "contratos",
            "divida_ativa"
        }

        if dominio not in dominios_autorizados:
            raise ErroConfiguracao(
                "Dominio nao autorizado para fallback externo."
            )

        if not declaracoes or not funcoes:
            raise ErroConfiguracao(
                "Especialista sem ferramentas disponiveis."
            )
        
        schemas = {
            item["function"]["name"]:
            item["function"]["parameters"]
            for item in declaracoes
        }

        validadores = {
            nome: Draft202012Validator(schema)
            for nome, schema in schemas.items()
        }
        

        instrucoes = agente.config.system_instruction

        if not isinstance(instrucoes, str):
            raise ErroConfiguracao(
                "System prompt nao suportado."
            )


        mensagens_iniciais = [
            {
                "role": "system",
                "content": instrucoes + (
                    "\n\nUtilize obrigatoriamente as ferramentas "
                    "disponiveis para fundamentar a consulta. "
                    "Nao invente valores, registros ou evidencias. "
                    "Preserve as restricoes de governanca. "
                    "Nao declare autorizacoes administrativas "
                    "ou tributarias."
                )
            },
            {
                "role": "user",
                "content": pergunta
            }
        ]

        tentativas = []

        for provedor in self.provedores:

            if provedor.nome not in provedores_permitidos:
                continue

            if not provedor.disponivel():
                continue

            inicio = time.perf_counter()

            mensagens = deepcopy(mensagens_iniciais)

            telemetria = {
                "disponivel": True,
                "chamadas": [],
                "evidencias": [],
                "erro": None
            }

            registro = {
                "dominio": dominio,
                "provedor": provedor.nome,
                "modelo": provedor.modelo,
                "tentativa": len(tentativas) + 1,
                "status": "pendente",
                "retry": False,
                "fallback_externo": True,
                "historico_restaurado": False,
                "tipo_erro": None,
                "tempo_s": None,
                "rodadas": 0,
                "telemetria": telemetria
            }

            tentativas.append(registro)

            chamadas_executadas = set()

            try:

                for rodada in range(1, max_rodadas + 1):

                    registro["rodadas"] = rodada

                    solicitacao = SolicitacaoLLM(
                        mensagens=deepcopy(mensagens),
                        ferramentas=deepcopy(declaracoes),
                        temperatura=0,
                        max_tokens=4096,
                        resposta_json=False
                    )

                    resposta = provedor.gerar(solicitacao)

                    if not resposta.valida:
                        raise RespostaInvalida(
                            "Resposta externa invalida."
                        )

                    if not resposta.possui_ferramentas:

                        if not telemetria["evidencias"]:
                            raise RespostaInvalida(
                                "Resposta sem evidencias."
                            )

                        if not resposta.texto.strip():
                            raise RespostaInvalida(
                                "Resposta textual vazia."
                            )

                        registro["status"] = "ok"

                        return resposta.texto, tentativas

                    if rodada == max_rodadas:
                        raise RespostaInvalida(
                            "Limite de rodadas atingido."
                        )

                    chamadas = []

                    # Valida todas as chamadas antes de executar.
                    for chamada in resposta.chamadas_ferramentas:

                        nome = chamada.nome
                        argumentos = chamada.argumentos

                        if nome not in funcoes:
                            raise ErroNaoRecuperavel(
                                "Ferramenta nao autorizada."
                            )

                        if not isinstance(argumentos, dict):
                            raise RespostaInvalida(
                                "Argumentos invalidos."
                            )

                        if not validadores[nome].is_valid(
                            argumentos
                        ):
                            raise RespostaInvalida(
                                "Argumentos fora do schema."
                            )

                        try:
                            inspect.signature(
                                funcoes[nome]
                            ).bind(**argumentos)

                        except TypeError:
                            raise RespostaInvalida(
                                "Assinatura incompativel."
                            ) from None

                        chave = (
                            nome,
                            json.dumps(
                                argumentos,
                                sort_keys=True,
                                allow_nan=False
                            )
                        )

                        if chave in chamadas_executadas:
                            raise RespostaInvalida(
                                "Chamada repetida."
                            )

                        chamadas_executadas.add(chave)

                        chamadas.append({
                            "id": chamada.id,
                            "type": "function",
                            "function": {
                                "name": nome,
                                "arguments": json.dumps(
                                    argumentos,
                                    ensure_ascii=False,
                                    allow_nan=False
                                )
                            }
                        })

                    mensagens.append({
                        "role": "assistant",
                        "content": resposta.texto or None,
                        "tool_calls": chamadas
                    })

                    for chamada in resposta.chamadas_ferramentas:

                        nome = chamada.nome
                        argumentos = chamada.argumentos

                        evento = {
                            "dominio": dominio,
                            "ferramenta": nome,
                            "argumentos": deepcopy(argumentos),
                            "status": "pendente"
                        }

                        telemetria["chamadas"].append(evento)

                        inicio_tool = time.perf_counter()

                        try:

                            resultado = funcoes[nome](
                                **argumentos
                            )

                            resultado_json = json.dumps(
                                resultado,
                                ensure_ascii=False,
                                allow_nan=False
                            )

                            evento["status"] = "ok"

                        except Exception:

                            evento["status"] = "erro"
                            raise

                        finally:

                            evento["tempo_s"] = round(
                                time.perf_counter()
                                - inicio_tool,
                                4
                            )

                        telemetria["evidencias"].append({
                            "dominio": dominio,
                            "ferramenta": nome,
                            "resultado": deepcopy(resultado)
                        })

                        mensagens.append({
                            "role": "tool",
                            "tool_call_id": chamada.id,
                            "content": resultado_json
                        })

            except Exception as erro:

                registro["status"] = "erro"
                registro["tipo_erro"] = type(erro).__name__

                # Preserva bloqueios de governanca.
                if isinstance(erro, ViolacaoGovernanca):
                    erro.tentativas = tentativas
                    raise

                # Nao contorna falhas nao recuperaveis.
                if not isinstance(
                    erro,
                    (ErroRecuperavel, ErroConfiguracao)
                ):
                    erro.tentativas = tentativas
                    raise

                # Nao repete ferramentas cuja execucao falhou.
                if any(
                    chamada.get("status") != "ok"
                    for chamada in telemetria["chamadas"]
                ):
                    erro.tentativas = tentativas
                    raise

                # Permite recuperar consultas de leitura
                # mesmo apos ferramentas bem-sucedidas.
                continue

            finally:

                registro["tempo_s"] = round(
                    time.perf_counter() - inicio,
                    4
                )

        raise ProvedoresEsgotados(
            tentativas=tentativas
        )


    def obter_ultima_execucao(self):

        return deepcopy(
            self.ultima_execucao
        )
