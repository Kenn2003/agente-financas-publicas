import json
import os
import time
from collections import Counter
from copy import deepcopy
from pathlib import Path

import httpx
from dotenv import load_dotenv
from google.genai import errors as gemini_errors

from src.agents.auditoria_geral import executar_auditoria_geral
from src.agents.contexto import ContextoOrquestrador
from src.agents.contratos.agent import AgenteContratos
from src.agents.despesas.agent import AgenteDespesas
from src.agents.divida_ativa.agent import AgenteDividaAtiva
from src.agents.licitacoes.agent import AgenteLicitacoes
from src.agents.prompts_orchestrador import (
    PROMPT_ROTEAMENTO,
    PROMPT_SINTESE,
)
from src.agents.receitas.agent import AgenteReceitas
from src.governance.controle_cobranca import verificar_protecao_iptu_social
from src.llm.base import SolicitacaoLLM
from src.llm.exceptions import (
    ErroConfiguracao,
    ErroNaoRecuperavel,
    LimiteRequisicoes,
    LLMError,
    ProvedoresEsgotados,
    ProvedorIndisponivel,
    RespostaInvalida,
    TempoLimiteExcedido,
    ViolacaoGovernanca,
)
from src.llm.fallback import GerenciadorFallback

RAIZ = Path(__file__).resolve().parents[2]
load_dotenv(RAIZ / ".env")


class Orquestrador:
    AGENTES_DISPONIVEIS = (
        "receitas",
        "despesas",
        "licitacoes",
        "contratos",
        "divida_ativa",
        )

    def __init__(self, fallback=None, contexto=None):
    
        self.fallback = (
            fallback
            if fallback is not None
            else GerenciadorFallback()
        )
    
        self.contexto = (
            contexto
            if contexto is not None
            else ContextoOrquestrador(
                max_interacoes=10
            )
        )
    
        self.agentes = {}
    
        self.metricas_llm = []
        
    def _consultar_llm(self, solicitacao, etapa):

        resposta = None

        try:

            resposta = self.fallback.gerar(solicitacao)

            return resposta

        finally:

            for tentativa in self.fallback.obter_ultima_execucao():

                utilizou_fallback = bool(
                    resposta is not None
                    and tentativa["status"] == "ok"
                    and resposta.fallback_utilizado
                )

                registro = {
                    **tentativa,
                    "etapa": etapa,
                    "dominio": "orquestrador",
                    "fallback_utilizado": utilizou_fallback
                }

                self.metricas_llm.append(registro)

                self.contexto.registrar_execucao(
                    provedor=registro["provedor"],
                    modelo=registro["modelo"],
                    status=registro["status"],
                    tempo_s=registro["tempo_s"],
                    fallback=utilizou_fallback,
                    tokens_entrada=registro.get("tokens_entrada"),
                    tokens_saida=registro.get("tokens_saida")
                )

    def obter_agente(self, nome):

        classes = {
            "receitas": AgenteReceitas,
            "despesas": AgenteDespesas,
            "contratos": AgenteContratos,
            "licitacoes": AgenteLicitacoes,
            "divida_ativa": AgenteDividaAtiva
        }

        if nome not in classes:
            raise ValueError("Agente desconhecido.")

        if nome not in self.agentes:

            self.agentes[nome] = classes[nome]()

        return self.agentes[nome]


    def identificar_agentes(self, pergunta):
    
        esquema = {
            "type": "object",
            "properties": {
                "tarefas": {
                    "type": "array",
                    "minItems": 1,
                    "items": {
                        "type": "object",
                        "properties": {
                            "agente": {
                                "type": "string",
                                "enum": list(
                                    self.AGENTES_DISPONIVEIS
                                )
                            },
                            "pergunta": {
                                "type": "string",
                                "minLength": 1,
                                "pattern": "\\S"
                            }
                        },
                        "required": [
                            "agente",
                            "pergunta"
                        ]
                    }
                }
            },
            "required": ["tarefas"]
        }
    
        instrucao = (
            PROMPT_ROTEAMENTO
            + "\n\n"
            + "Retorne exclusivamente um objeto JSON "
            + "compativel com o seguinte esquema:\n"
            + json.dumps(
                esquema,
                ensure_ascii=False
            )
        )
    
        mensagens = (
            self.contexto.construir_mensagens(
                pergunta=pergunta,
                system_prompt=instrucao
            )
        )
    
        solicitacao = SolicitacaoLLM(
            mensagens=mensagens,
            temperatura=0,
            max_tokens=2048,
            resposta_json=True,
            esquema_resposta=esquema
        )
    
        resposta = self._consultar_llm(
            solicitacao,
            etapa="roteamento"
        )
    
        decisao = json.loads(resposta.texto)
    
        if not isinstance(decisao, dict):
    
            raise RespostaInvalida(
                "Decisao de roteamento invalida."
            )
    
        tarefas = decisao.get("tarefas")
    
        if not isinstance(tarefas, list):
    
            raise RespostaInvalida(
                "Lista de tarefas invalida."
            )
    
        selecionados = []
        vistos = set()
    
        for tarefa in tarefas:
    
            if not isinstance(tarefa, dict):
    
                raise RespostaInvalida(
                    "Tarefa invalida."
                )
    
            nome = tarefa.get("agente")
    
            pergunta_agente = tarefa.get(
                "pergunta"
            )
    
            if (
                nome not in self.AGENTES_DISPONIVEIS
                or not isinstance(pergunta_agente, str)
                or not pergunta_agente.strip()
            ):
    
                raise RespostaInvalida(
                    "Agente ou pergunta invalida."
                )
    
            if nome in vistos:
                continue
    
            selecionados.append({
                "agente": nome,
                "pergunta": pergunta_agente.strip()
            })
    
            vistos.add(nome)
    
        self.contexto.atualizar_dominios(
            [
                tarefa["agente"]
                for tarefa in selecionados
            ]
        )
    
        return selecionados



    def sintetizar(self, pergunta, respostas):
    
        conteudo = json.dumps(
            {
                "pergunta": pergunta,
                "respostas": respostas,
                "governanca": {
                    "cobranca_autorizada": False,
                    "revisao_humana_necessaria": True,
                    "dados_oficiais_verificados": False
                }
            },
            ensure_ascii=False,
            allow_nan=False
        )
    
        solicitacao = SolicitacaoLLM(
            mensagens=[
                {
                    "role": "system",
                    "content": PROMPT_SINTESE
                },
                {
                    "role": "user",
                    "content": conteudo
                }
            ],
            temperatura=0.1,
            max_tokens=4096
        )
    
        resposta = self._consultar_llm(
            solicitacao,
            etapa="sintese"
        )
    
        return resposta.texto
    
    def auditar(
        self,
        ano,
        dominios=None,
        limite=100
    ):
    
        resultado = executar_auditoria_geral(
            ano=ano,
            dominios=dominios,
            limite=limite
        )
    
        self.contexto.registrar_resultado(
            identificador=f"auditoria_{ano}",
            resultado=resultado
        )
    
        return resultado
    
    @staticmethod
    def consolidar_metricas(
        metricas_llm,
        metricas_ferramentas,
        evidencias,
        tempo_execucao_s
    ):
    
        sucessos = [
            m for m in metricas_llm
            if m.get("status") == "ok"
        ]
    
        tokens_entrada = sum(
            m.get("tokens_entrada") or 0
            for m in metricas_llm
        )
    
        tokens_saida = sum(
            m.get("tokens_saida") or 0
            for m in metricas_llm
        )
    
        fallbacks = sum(
            bool(m.get("fallback_utilizado", False))
            for m in sucessos
        )
    
        return {
            "versao": "1.0.0",
    
            "tempo_execucao_s": round(
                tempo_execucao_s, 4
            ),
    
            "llm": {
                "tentativas": len(metricas_llm),
                "sucessos": len(sucessos),
                "falhas": len(metricas_llm) - len(sucessos),
    
                "tokens_entrada": tokens_entrada,
                "tokens_saida": tokens_saida,
                "tokens_totais": tokens_entrada + tokens_saida,
    
                "tentativas_sem_contagem_tokens": sum(
                    m.get("tokens_entrada") is None
                    or m.get("tokens_saida") is None
                    for m in metricas_llm
                ),
    
                "tempo_acumulado_s": round(
                    sum(
                        m.get("tempo_s") or 0
                        for m in metricas_llm
                    ),
                    4
                ),
    
                "provedores": dict(Counter(
                    m.get("provedor", "desconhecido")
                    for m in sucessos
                )),
    
                "modelos": dict(Counter(
                    m.get("modelo", "desconhecido")
                    for m in sucessos
                )),
    
                "fallbacks": fallbacks,
                "fallback_utilizado": fallbacks > 0
            },
    
            "ferramentas": {

                "execucoes": len(metricas_ferramentas),
            
                "chamadas_observadas": len(
                    metricas_ferramentas
                ),
            
                "sucessos": sum(
                    m.get("status") == "ok"
                    for m in metricas_ferramentas
                ),
            
                "falhas": sum(
                    m.get("status") in (
                        "erro",
                        "falha",
                        "erro_execucao"
                    )
                    for m in metricas_ferramentas
                ),
            
                "status_indeterminado": sum(
                    m.get("status") not in (
                        "ok",
                        "erro",
                        "falha",
                        "erro_execucao"
                    )
                    for m in metricas_ferramentas
                ),
            
                "retornos_observados": len(evidencias),
            
                "tempo_acumulado_s": (
                    round(
                        sum(
                            m["tempo_s"]
                            for m in metricas_ferramentas
                            if m.get("tempo_s") is not None
                        ),
                        4
                    )
                    if any(
                        m.get("tempo_s") is not None
                        for m in metricas_ferramentas
                    )
                    else None
                ),
            
                "frequencias": dict(Counter(
                    m.get("ferramenta", "desconhecida")
                    for m in metricas_ferramentas
                ))
            },
    
            "evidencias": {
                "total": len(evidencias)
            }
        }
    
    @staticmethod
    def extrair_telemetria_nativa(
        agente,
        dominio: str,
        inicio_historico: int = 0
    ) -> dict:

        telemetria = {
            "disponivel": False,
            "chamadas": [],
            "evidencias": [],
            "erro": None
        }

        chat = getattr(agente, "chat", None)

        if chat is None:
            return telemetria

        try:

            historico = chat.get_history()

            if len(historico) < inicio_historico:

                telemetria["erro"] = (
                    "Historico reiniciado durante a consulta."
                )

                return telemetria

            for mensagem in historico[inicio_historico:]:

                for parte in mensagem.parts or []:

                    chamada = parte.function_call

                    if chamada is not None:

                        telemetria["chamadas"].append({
                            "dominio": dominio,
                            "ferramenta": chamada.name,
                            "argumentos": deepcopy(
                                chamada.args
                            )
                        })

                    retorno = parte.function_response

                    if retorno is not None:

                        telemetria["evidencias"].append({
                            "dominio": dominio,
                            "ferramenta": retorno.name,
                            "resultado": deepcopy(
                                retorno.response
                            )
                        })

            telemetria["disponivel"] = True

        except Exception as erro:

            telemetria["erro"] = type(erro).__name__

        return telemetria 
    
    @staticmethod
    def classificar_erro_especialista(
        erro: Exception
    ) -> LLMError:
    
        # Preserva exceções já classificadas,
        # inclusive bloqueios de governança.
        if isinstance(erro, LLMError):
            return erro
    
        # Erros de comunicação com a API Gemini.
        if isinstance(erro, gemini_errors.APIError):
    
            codigo = getattr(erro, "code", None)
    
            if codigo == 429:
                return LimiteRequisicoes(
                    "Limite de requisicoes do modelo atingido."
                )
    
            if codigo in (500, 502, 503, 504):
                return ProvedorIndisponivel(
                    f"Provedor indisponivel: HTTP {codigo}."
                )
    
            if codigo == 408:
                return TempoLimiteExcedido(
                    "Tempo limite da requisicao excedido."
                )
    
            if codigo in (401, 403):
                return ErroConfiguracao(
                    f"Falha de autenticacao ou permissao: HTTP {codigo}."
                )
    
            return ErroNaoRecuperavel(
                f"Erro da API nao recuperavel: HTTP {codigo}."
            )
    
        # Timeout de transporte.
        if isinstance(
            erro,
            (TimeoutError, httpx.TimeoutException)
        ):
            return TempoLimiteExcedido(
                "Tempo limite de comunicacao excedido."
            )
    
        # Falha de conexão.
        if isinstance(
            erro,
            (ConnectionError, httpx.NetworkError)
        ):
            return ProvedorIndisponivel(
                "Falha de comunicacao com o provedor."
            )
    
        # Erros inesperados não devem acionar retry.
        return ErroNaoRecuperavel(
            f"Falha interna: {type(erro).__name__}."
        )
    
    @staticmethod
    def capturar_historico_especialista(agente) -> list:

        return deepcopy(
            agente.chat.get_history(curated=True)
        )

    @staticmethod
    def restaurar_historico_especialista(
        agente,
        historico: list
    ) -> None:

        novo_chat = agente.client.chats.create(
            model=agente.modelo,
            config=agente.config,
            history=deepcopy(historico)
        )

        historico_restaurado = novo_chat.get_history(
            curated=True
        )

        if historico_restaurado != historico:
            raise ErroNaoRecuperavel(
                "Falha na restauracao do historico "
                "do especialista."
            )

        agente.chat = novo_chat   
        
    @staticmethod
    def alternar_modelo_especialista(
        agente,
        modelo: str,
        historico: list
    ) -> None:
        """
        Recria a sessao Gemini com outro modelo,
        preservando configuracao e historico.

        Nao altera o cliente HTTP, as ferramentas
        ou as instrucoes do especialista.
        """

        if not isinstance(modelo, str):
            raise TypeError(
                "O modelo deve ser uma string."
            )

        modelo = modelo.strip()

        if not modelo:
            raise ValueError(
                "O modelo nao pode estar vazio."
            )

        novo_chat = agente.client.chats.create(
            model=modelo,
            config=agente.config,
            history=deepcopy(historico)
        )

        historico_restaurado = novo_chat.get_history(
            curated=True
        )

        if historico_restaurado != historico:

            raise ErroNaoRecuperavel(
                "Falha na preservacao do historico "
                "durante a alternancia de modelo."
            )

        agente.chat = novo_chat
        agente.modelo = modelo
        
    @staticmethod
    def obter_modelo_alternativo_gemini(
        modelo_atual: str
    ) -> str | None:

        habilitado = os.getenv(
            "GEMINI_MODEL_FALLBACK_ENABLED",
            "false"
        ).strip().lower() in {
            "true",
            "1",
            "yes",
            "sim"
        }

        if not habilitado:
            return None

        modelo_alternativo = os.getenv(
            "GEMINI_FALLBACK_MODEL",
            ""
        ).strip()

        if not modelo_alternativo:
            return None

        if modelo_alternativo == modelo_atual:
            return None

        return modelo_alternativo    
    
    def executar_especialista_com_retry(
        self,
        agente,
        pergunta: str,
        dominio: str,
        max_tentativas: int = 2,
        espera_inicial: float = 1.0
    ) -> tuple[str, list[dict]]:
        """
        Executa o especialista com retry controlado
        e fallback entre modelos Gemini.

        Preserva o historico, as ferramentas nativas,
        a configuracao e a telemetria por tentativa.
        """

        if max_tentativas < 1:
            raise ValueError(
                "O numero de tentativas deve ser positivo."
            )

        if espera_inicial < 0:
            raise ValueError(
                "A espera inicial nao pode ser negativa."
            )

        tentativas = []

        modelo_original = agente.modelo

        historico_inicial = (
            self.capturar_historico_especialista(agente)
        )

        modelo_alternativo = (
            self.obter_modelo_alternativo_gemini(
                modelo_original
            )
        )

        for tentativa in range(1, max_tentativas + 1):

            inicio = time.perf_counter()

            inicio_historico = len(
                agente.chat.get_history(curated=False)
            )

            registro = {
                "dominio": dominio,
                "provedor": "gemini",
                "modelo": agente.modelo,
                "tentativa": tentativa,
                "status": "pendente",
                "tipo_erro": None,
                "erro_original": None,
                "tempo_s": None,
                "retry": tentativa > 1,
                "fallback_modelo": (
                    agente.modelo != modelo_original
                ),
                "modelo_original": modelo_original,
                "historico_restaurado": False,
                "motivo_sem_retry": None,
                "telemetria": None
            }

            try:

                resposta = agente.responder(pergunta)

                if (
                    not isinstance(resposta, str)
                    or not resposta.strip()
                ):
                    raise RespostaInvalida(
                        "Resposta textual invalida."
                    )

                texto_normalizado = resposta.strip().casefold()

                indicadores_limite = (
                    "cota temporária da api gemini",
                    "limite temporário de requisições",
                    "resource_exhausted",
                    "quota exceeded",
                    "atingiu o limite de solicitações",
                    "renovação da quota"
                )

                indicadores_indisponibilidade = (
                    "api gemini indisponível",
                    "erro da api gemini"
                )

                if any(
                    indicador in texto_normalizado
                    for indicador in indicadores_limite
                ):
                    raise LimiteRequisicoes(
                        "Limite informado pelo especialista."
                    )

                if any(
                    indicador in texto_normalizado
                    for indicador in indicadores_indisponibilidade
                ):
                    raise ProvedorIndisponivel(
                        "Indisponibilidade informada pelo especialista."
                    )

            except Exception as erro:

                erro_classificado = (
                    self.classificar_erro_especialista(erro)
                )

                registro["status"] = "erro"

                registro["tipo_erro"] = type(
                    erro_classificado
                ).__name__

                registro["erro_original"] = type(
                    erro
                ).__name__

                registro["tempo_s"] = round(
                    time.perf_counter() - inicio,
                    4
                )

                telemetria = self.extrair_telemetria_nativa(
                    agente,
                    dominio,
                    inicio_historico
                )

                registro["telemetria"] = telemetria

                tentativas.append(registro)

                permite_retry = isinstance(
                    erro_classificado,
                    (
                        ProvedorIndisponivel,
                        RespostaInvalida
                    )
                )

                permite_fallback = (
                    modelo_alternativo is not None
                    and agente.modelo != modelo_alternativo
                    and isinstance(
                        erro_classificado,
                        (
                            ProvedorIndisponivel,
                            RespostaInvalida,
                            TempoLimiteExcedido
                        )
                    )
                )

                permite_nova_tentativa = (
                    permite_retry or permite_fallback
                )

                if not permite_nova_tentativa:

                    registro["motivo_sem_retry"] = (
                        "politica_de_excecoes"
                    )

                elif tentativa >= max_tentativas:

                    registro["motivo_sem_retry"] = (
                        "limite_de_tentativas"
                    )

                    permite_nova_tentativa = False

                elif (
                    not telemetria["disponivel"]
                    or telemetria["erro"]
                ):

                    registro["motivo_sem_retry"] = (
                        "telemetria_indisponivel"
                    )

                    permite_nova_tentativa = False

                elif (
                    telemetria["chamadas"]
                    or telemetria["evidencias"]
                ):

                    registro["motivo_sem_retry"] = (
                        "ferramentas_ja_observadas"
                    )

                    permite_nova_tentativa = False

                # Restaurar o estado anterior a consulta.

                try:

                    self.restaurar_historico_especialista(
                        agente,
                        historico_inicial
                    )

                    registro["historico_restaurado"] = True

                except Exception as erro_restauracao:

                    registro["motivo_sem_retry"] = (
                        "falha_restauracao_historico"
                    )

                    registro["erro_restauracao"] = type(
                        erro_restauracao
                    ).__name__

                    if isinstance(
                        erro_classificado,
                        ViolacaoGovernanca
                    ):
                        erro_classificado.tentativas = (
                            tentativas
                        )
                        raise erro_classificado

                    falha = ErroNaoRecuperavel(
                        "Nao foi possivel restaurar "
                        "o historico do especialista."
                    )

                    falha.tentativas = tentativas

                    raise falha from erro_restauracao

                # Executar fallback intraprovedor.

                if permite_nova_tentativa:

                    if permite_fallback:

                        try:

                            self.alternar_modelo_especialista(
                                agente=agente,
                                modelo=modelo_alternativo,
                                historico=historico_inicial
                            )

                            registro["proximo_modelo"] = (
                                modelo_alternativo
                            )

                            registro["estrategia_recuperacao"] = (
                                "fallback_modelo"
                            )

                        except Exception as erro_alternancia:

                            registro["motivo_sem_retry"] = (
                                "falha_alternancia_modelo"
                            )

                            registro["erro_alternancia"] = type(
                                erro_alternancia
                            ).__name__

                            falha = ErroNaoRecuperavel(
                                "Nao foi possivel alternar "
                                "o modelo do especialista."
                            )

                            falha.tentativas = tentativas

                            raise falha from erro_alternancia

                    else:

                        registro["proximo_modelo"] = (
                            agente.modelo
                        )

                        registro["estrategia_recuperacao"] = (
                            "retry_mesmo_modelo"
                        )

                    espera = espera_inicial * (
                        2 ** (tentativa - 1)
                    )

                    time.sleep(espera)

                    continue

                # Se todas as tentativas falharem,
                # retornar ao modelo original.

                if agente.modelo != modelo_original:

                    try:

                        self.alternar_modelo_especialista(
                            agente=agente,
                            modelo=modelo_original,
                            historico=historico_inicial
                        )

                    except Exception as erro_restauracao:

                        registro["erro_restauracao"] = type(
                            erro_restauracao
                        ).__name__

                        registro["motivo_sem_retry"] = (
                            "falha_restauracao_modelo_original"
                        )

                erro_classificado.tentativas = tentativas

                if erro_classificado is erro:
                    raise

                raise erro_classificado from erro

            else:

                registro["status"] = "ok"

                registro["tempo_s"] = round(
                    time.perf_counter() - inicio,
                    4
                )

                registro["telemetria"] = (
                    self.extrair_telemetria_nativa(
                        agente,
                        dominio,
                        inicio_historico
                    )
                )

                tentativas.append(registro)

                return resposta, tentativas

    def executar(self, pergunta):
    
        import re
        import time
        from copy import deepcopy
    
        inicio = time.perf_counter()
    
        self.metricas_llm = []
        metricas_ferramentas = []
        evidencias = []
        metricas_especialistas = []
        erros_telemetria = []
    
        governanca = {
            "cobranca_autorizada": False,
            "revisao_humana_necessaria": True,
            "dados_oficiais_verificados": False
        }
    
        selecionados = []
        respostas = {}
        falhas = []
    
        def finalizar(status, texto, **extras):

            tempo_total = round(
                time.perf_counter() - inicio, 4
            )
        
            metricas = self.consolidar_metricas(
                metricas_llm=self.metricas_llm,
                metricas_ferramentas=metricas_ferramentas,
                evidencias=evidencias,
                tempo_execucao_s=tempo_total
            )
        
            resultado = {
                "status": status,
                "agentes_acionados": selecionados.copy(),
                "resposta": texto,
                "governanca": deepcopy(governanca),
                "falhas": falhas.copy(),
        
                "metricas_llm": deepcopy(
                    self.metricas_llm
                ),
        
                "metricas_ferramentas": deepcopy(
                    metricas_ferramentas
                ),
                
                "evidencias": deepcopy(evidencias),
                
                "erros_telemetria": deepcopy(
                    erros_telemetria
                ),
        
                "metricas": metricas,

                "metricas_especialistas": deepcopy(
                    metricas_especialistas
                ),

                "cobertura_telemetria": {
                
                    "llm_orquestrador": bool(
                        self.metricas_llm
                    ),
                
                    "llm_especialistas": False,
                
                    "ferramentas_especialistas": any(
                        m.get("telemetria_interna_disponivel", False)
                        for m in metricas_especialistas
                    ),
                
                    "evidencias_especialistas": bool(
                        evidencias
                    ),
                
                    "tempo_especialistas": bool(
                        metricas_especialistas
                    ),
                
                    "especialistas_rastreados": sum(
                        m.get("telemetria_interna_disponivel", False)
                        for m in metricas_especialistas
                    ),
                
                    "especialistas_executados": len(
                        metricas_especialistas
                    ),
                
                    "cobertura_integral_especialistas": (
                        bool(metricas_especialistas)
                        and all(
                            m.get(
                                "telemetria_interna_disponivel",
                                False
                            )
                            for m in metricas_especialistas
                        )
                    ),
                
                    "erros_rastreamento": len(
                        erros_telemetria
                    )
                },
        
                "fallback_utilizado": (
                    metricas["llm"]["fallback_utilizado"] 
                    or any(
                        metrica.get("fallback_modelo", False)
                        or metrica.get("fallback_externo", False)
                        for metrica in metricas_especialistas
                        ) 
                ),
        
                "tempo_execucao_s": tempo_total,
        
                **extras
            }
        
            if isinstance(pergunta, str) and pergunta.strip():
        
                self.contexto.registrar_interacao(
                    pergunta=pergunta,
                    resposta=(
                        f"Consulta finalizada: {status}. "
                        f"Dominios: {', '.join(selecionados)}."
                    ),
                    status=status
                )
        
            return resultado
    
        # -------------------------------------------------
        # 1. Validacao da entrada
        # -------------------------------------------------
    
        if not isinstance(pergunta, str):
    
            return finalizar(
                "entrada_invalida",
                "A pergunta deve ser uma string."
            )
    
        pergunta = pergunta.strip()
    
        if not pergunta:
    
            return finalizar(
                "entrada_invalida",
                "Informe uma pergunta."
            )
    
        # -------------------------------------------------
        # 2. Auditoria deterministica
        # -------------------------------------------------
    
        comando = re.fullmatch(
            r"(?:executar\s+)?auditoria\s+geral\s+(\d{4})",
            pergunta.lower()
        )
    
        if comando:
    
            ano = int(comando.group(1))
    
            try:
    
                auditoria = self.auditar(
                    ano=ano,
                    limite=100
                )
    
                selecionados.extend(
                    auditoria["dominios_solicitados"]
                )
    
                self.contexto.atualizar_dominios(
                    selecionados
                )
    
                self.contexto.atualizar_filtros(
                    ano=ano
                )
    
                linhas = [
                    f"## Auditoria integrada — {ano}",
                    "",
                    f"Status: {auditoria['status']}",
                    (
                        "Rotinas executadas: "
                        f"{auditoria['rotinas_executadas']}"
                    ),
                    (
                        "Rotinas com falha: "
                        f"{auditoria['rotinas_com_falha']}"
                    ),
                    (
                        "Total de alertas: "
                        f"{auditoria['total_alertas']}"
                    ),
                    "",
                    "### Resultados por dominio"
                ]
    
                for dominio, dados in (
                    auditoria["resumo_dominios"].items()
                ):
    
                    linhas.append(
                        f"- {dominio}: "
                        f"{dados['total_alertas']} alertas "
                        f"({dados['status']})"
                    )
    
                linhas.extend([
                    "",
                    "**Ressalvas tecnicas:**",
                    (
                        "- Alertas nao comprovam "
                        "irregularidades ou prejuizos."
                    ),
                    (
                        "- Uma mesma ocorrencia pode "
                        "acionar mais de uma regra."
                    ),
                    (
                        "- Validacao contabil e "
                        "documental pendente."
                    ),
                    "- Cobranca nao autorizada.",
                    "- Revisao humana necessaria.",
                    "- Execucao independente de LLM."
                ])
    
                return finalizar(
                    auditoria["status"],
                    "\n".join(linhas),
                    modo="auditoria_deterministica",
                    dependencia_llm=False,
                    auditoria=auditoria
                )
    
            except Exception as erro:
    
                return finalizar(
                    "erro_execucao",
                    "Nao foi possivel executar a auditoria.",
                    modo="auditoria_deterministica",
                    dependencia_llm=False,
                    erro_tecnico=type(erro).__name__
                )
    
        # -------------------------------------------------
        # 3. Roteamento com fallback
        # -------------------------------------------------
    
        try:
    
            tarefas = self.identificar_agentes(
                pergunta
            )
    
            selecionados.extend(
                tarefa["agente"]
                for tarefa in tarefas
            )
    
        except ViolacaoGovernanca:
    
            return finalizar(
                "bloqueado_governanca",
                "Operacao bloqueada pela governanca."
            )
    
        except ProvedoresEsgotados:
    
            return finalizar(
                "erro_roteamento",
                (
                    "Os provedores de inteligencia artificial "
                    "estao temporariamente indisponiveis. "
                    "A auditoria deterministica permanece "
                    "disponivel pelo comando "
                    "'auditoria geral ANO'."
                ),
                provedores_esgotados=True
            )
    
        except Exception as erro:
    
            return finalizar(
                "erro_roteamento",
                (
                    "Nao foi possivel identificar "
                    "o agente responsavel."
                ),
                erro_tecnico=type(erro).__name__
            )
    
        if not selecionados:
    
            return finalizar(
                "fora_escopo",
                (
                    "Nao ha agente disponivel para responder "
                    "a essa pergunta ou a consulta precisa "
                    "ser esclarecida."
                )
            )
    
        # -------------------------------------------------
        # 4. Execucao dos especialistas
        # -------------------------------------------------
    
        mensagens_erro = (
            "não foi possível processar a consulta",
            "não foi possível concluir a consulta",
            "cota temporária da api gemini",
            "limite temporário de requisições",
            "resource_exhausted",
            "quota exceeded",
            "429 ",
            "503 ",
            "api gemini indisponível",
            "erro da api gemini",
            "atingiu o limite de solicitações",
            "renovação da quota",
            "temporariamente indisponível"
        )
    
        for tarefa in tarefas:
    
            nome = tarefa["agente"]
    
            try:
    
                agente = self.obter_agente(nome)
    
                if len(tarefas) == 1:

                    pergunta_isolada = pergunta

                else:

                    pergunta_isolada = (
                        "Responda exclusivamente aos aspectos "
                        "pertinentes ao seu dominio.\n\n"
                        "PERGUNTA ORIGINAL DO USUARIO:\n"
                        f"{pergunta}\n\n"
                        "TAREFA ESPECIFICA DO SEU DOMINIO:\n"
                        f"{tarefa['pergunta']}\n\n"
                        "Preserve todos os requisitos da "
                        "pergunta original pertinentes ao "
                        "seu dominio, incluindo periodos, "
                        "filtros, comparacoes, variacoes, "
                        "indicadores e limitacoes solicitadas."
                    )
                inicio_especialista = time.perf_counter()

                metrica_especialista = {
                    "dominio": nome,
                    "provedor": "gemini",
                    "modelo": getattr(agente, "modelo", None),
                    "status": "pendente",
                    "tokens_entrada": None,
                    "tokens_saida": None,
                    "chamadas_ferramentas": None,
                    "telemetria_interna_disponivel": False,
                    "tentativas": [],
                    "total_tentativas": 0,
                    "retries": 0,
                    "evidencias_observadas": 0,
                    "evidencias_tentativas_falhas": [],
                    "fallback_modelo": False,
                    "modelo_original": getattr(
                        agente, "modelo", None
                    ),
                    "modelo_final": None,
                }
                
                tentativas_especialista = []
                externas = []

                try:

                    try:
                    
                        resultado, tentativas_especialista = (
                            self.executar_especialista_com_retry(
                                agente=agente,
                                pergunta=pergunta_isolada,
                                dominio=nome,
                                max_tentativas=(
                                    1 + min(
                                        1,
                                        max(
                                            0,
                                            int(
                                                os.getenv(
                                                    "GEMINI_MAX_RETRIES",
                                                    "1"
                                                )
                                            )
                                        )
                                    )
                                )
                            )
                        )
                    
                    except Exception as erro_retry:

                        tentativas_especialista = deepcopy(
                            getattr(erro_retry, "tentativas", [])
                        )

                        if any(
                            r.get("erro_restauracao")
                            for r in tentativas_especialista
                        ):
                            self.agentes.pop(nome, None)

                        habilitado = os.getenv(
                            "SPECIALIST_EXTERNAL_FALLBACK_ENABLED",
                            "false"
                        ).strip().lower() in {"true", "1", "yes"}

                        if not habilitado or not (
                            self.fallback.permitir_fallback_especialista(
                                erro_retry, tentativas_especialista,
                                nome, pergunta_isolada
                            )
                        ):
                            raise

                        try:
                            resultado, externas = (
                                self.fallback.executar_especialista_externo(
                                    agente, pergunta_isolada, nome
                                )
                            )
                        except Exception as erro_externo:
                            externas = getattr(
                                erro_externo, "tentativas", []
                            )
                            raise
                        finally:
                            for registro in externas:
                                registro = deepcopy(registro)
                                registro["tentativa"] = (
                                    len(tentativas_especialista) + 1
                                )
                                tentativas_especialista.append(registro)

                    finally:

                        registros = tentativas_especialista

                        metrica_especialista["tentativas"] = deepcopy(
                            registros
                        )

                        metrica_especialista["total_tentativas"] = len(
                            registros
                        )

                        metrica_especialista["retries"] = max(
                            0, len(registros) - 1
                        )

                    metrica_especialista["status"] = (
                        "resposta_recebida"
                    )

                except Exception as erro:

                    metrica_especialista["status"] = "erro"

                    metrica_especialista["erro"] = (
                        type(erro).__name__
                    )

                    raise

                finally:

                    metrica_especialista["tempo_s"] = round(
                        time.perf_counter()
                        - inicio_especialista,
                        4
                    )

                    tentativas = metrica_especialista["tentativas"]
                    
                    metrica_especialista["fallback_modelo"] = any(
                         registro.get("fallback_modelo", False)
                         for registro in tentativas
                     )
                    metrica_especialista["fallback_externo"] = any(
                        r.get("fallback_externo", False)
                        for r in tentativas
                    )
                    
                    if tentativas:
                        
                         metrica_especialista["provedor"] = (
                             tentativas[-1].get("provedor", "gemini")
                         )
                         
                         metrica_especialista["modelo_final"] = (
                             tentativas[-1].get("modelo")
                         )
                    
                         metrica_especialista["modelo"] = (
                             tentativas[-1].get("modelo")
                         ) 

                    total_chamadas = 0
                    total_evidencias = 0
                    cobertura = []

                    for registro in tentativas:

                        telemetria = (
                            registro.get("telemetria") or {}
                        )

                        disponivel = (
                            telemetria.get("disponivel", False)
                            and not telemetria.get("erro")
                        )

                        cobertura.append(disponivel)

                        chamadas = deepcopy(
                            telemetria.get("chamadas", [])
                        )

                        retornos = deepcopy(
                            telemetria.get("evidencias", [])
                        )

                        for chamada in chamadas:

                            chamada["tentativa"] = registro.get(
                                "tentativa"
                            )

                            chamada["status_tentativa"] = (
                                registro.get("status")
                            )

                            chamada["modelo"] = registro.get(
                                "modelo"
                            )

                        metricas_ferramentas.extend(chamadas)

                        total_chamadas += len(chamadas)
                        total_evidencias += len(retornos)

                        if registro.get("status") != "ok":

                            metrica_especialista[
                                "evidencias_tentativas_falhas"
                            ].extend(retornos)

                        if not disponivel:

                            erros_telemetria.append({
                                "dominio": nome,
                                "etapa": "extracao_tentativa",
                                "tentativa": registro.get(
                                    "tentativa"
                                ),
                                "erro": (
                                    telemetria.get("erro")
                                    or "Telemetria indisponivel"
                                )
                            })

                    metrica_especialista[
                        "telemetria_interna_disponivel"
                    ] = bool(cobertura) and all(cobertura)

                    metrica_especialista[
                        "chamadas_ferramentas"
                    ] = (
                        total_chamadas
                        if any(cobertura) or total_chamadas
                        else None
                    )

                    metrica_especialista[
                        "evidencias_observadas"
                    ] = total_evidencias

                    metricas_especialistas.append(
                        metrica_especialista
                    )
    
                if not isinstance(resultado, str):
    
                    raise TypeError(
                        "Resposta do agente nao e texto."
                    )
    
                if not resultado.strip():
    
                    raise ValueError(
                        "Resposta vazia."
                    )
    
                if any(
                    mensagem in resultado.lower()
                    for mensagem in mensagens_erro
                ):
    
                    raise RuntimeError(
                        "Falha na execucao do especialista."
                    )
    
                metrica_especialista["status"] = "ok"

                respostas[nome] = resultado
                
                tentativas = metrica_especialista["tentativas"]

                if tentativas:
                
                    ultima_tentativa = tentativas[-1]
                
                    if ultima_tentativa.get("status") == "ok":
                
                        telemetria_final = (
                            ultima_tentativa.get("telemetria")
                            or {}
                        )
                
                        evidencias.extend(
                            deepcopy(
                                telemetria_final.get(
                                    "evidencias",
                                    []
                                )
                            )
                        )
    
            except ViolacaoGovernanca:
    
                return finalizar(
                    "bloqueado_governanca",
                    "Operacao bloqueada pela governanca."
                )
    
            except Exception as erro:

                if (
                    metricas_especialistas
                    and metricas_especialistas[-1]["dominio"] == nome
                ):

                    metricas_especialistas[-1]["status"] = "erro"

                    metricas_especialistas[-1]["erro"] = (
                        type(erro).__name__
                    )

                falhas.append(nome)
    
        # -------------------------------------------------
        # 5. Degradacao controlada
        # -------------------------------------------------
    
        if not respostas:
    
            return finalizar(
                "erro_execucao",
                (
                    "Os agentes selecionados nao conseguiram "
                    "concluir a consulta. A auditoria "
                    "deterministica permanece disponivel."
                )
            )
    
        # -------------------------------------------------
        # 6. Consolidacao deterministica
        # -------------------------------------------------
    
        if len(respostas) == 1:
    
            resposta_final = next(
                iter(respostas.values())
            )
    
        else:
    
            resposta_final = "\n\n".join(
                f"### {nome.replace('_', ' ').title()}\n{texto}"
                for nome, texto in respostas.items()
            )
    
            resposta_final += (
                "\n\n**Observacao:** Os indicadores podem "
                "utilizar bases e criterios temporais distintos. "
                "Nao representam automaticamente resultado "
                "orcamentario ou fiscal. Valores inscritos "
                "em divida ativa nao equivalem a receitas "
                "arrecadadas ou saldos atualizados."
            )
    
        # -------------------------------------------------
        # 7. Governanca tributaria
        # -------------------------------------------------
    
        if "divida_ativa" in selecionados:
    
            try:
    
                protecao = verificar_protecao_iptu_social(
                    2026
                )
    
                governanca.update(protecao)
    
            except Exception:
    
                governanca["erro_verificacao"] = True
    
            # Restricoes obrigatorias do MVP.
            governanca.update({
                "cobranca_autorizada": False,
                "revisao_humana_necessaria": True,
                "dados_oficiais_verificados": False
            })
    
            resposta_final += (
                "\n\n**Governanca — IPTU Social**\n"
                "- Cobranca individualizada nao autorizada.\n"
                "- Revisao humana necessaria.\n"
                "- Situacao cadastral nao verificada.\n"
                "- Resultados com finalidade analitica.\n"
                "- Indicadores territoriais nao comprovam "
                "elegibilidade individual."
            )
    
        # -------------------------------------------------
        # 8. Respostas parciais
        # -------------------------------------------------
    
        if falhas:
    
            resposta_final += (
                "\n\nConsulta parcial. "
                "Nao foi possivel obter resposta de: "
                + ", ".join(falhas)
                + "."
            )
    
        return finalizar(
            "parcial" if falhas else "ok",
            resposta_final,
            modo="consulta_especializada",
            dependencia_llm=True
        )
    
