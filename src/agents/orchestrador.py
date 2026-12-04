import importlib
import json
import logging
import math
import os
import re
import time
import traceback
import unicodedata
from collections import Counter
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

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
logger = logging.getLogger(__name__)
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

    @staticmethod
    def _pergunta_e_continuacao_eliptica(pergunta):
        """Detecta seguimentos curtos que dependem do histórico da conversa."""
        import re

        texto = re.sub(r"\s+", " ", str(pergunta or "").strip().casefold())
        if len(texto) > 90 or not re.match(
            r"^(?:e\b|tamb[eé]m\b|nesse caso\b|nesse ano\b|qual deles\b|e quanto\b)",
            texto,
        ):
            return False
        verbo_novo = re.search(
            r"\b(?:compare|comparar|mostre|mostrar|informe|informar|calcule|calcular|"
            r"explique|explicar|analise|analisar|consulte|consultar|qual foi|como foi)\b",
            texto,
        )
        return verbo_novo is None
        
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


    def obter_agente_somente_fallback_externo(self, nome):
        """Prepara prompts e ferramentas sem exigir uma chave Gemini."""
        modulos = {
            "receitas": "src.agents.receitas.agent",
            "despesas": "src.agents.despesas.agent",
            "contratos": "src.agents.contratos.agent",
            "licitacoes": "src.agents.licitacoes.agent",
            "divida_ativa": "src.agents.divida_ativa.agent",
        }
        modulo = importlib.import_module(modulos[nome])
        return SimpleNamespace(
            client=None,
            modelo=os.getenv("GEMINI_MODEL", "gemini-indisponivel"),
            config=SimpleNamespace(
                system_instruction=modulo.SYSTEM_PROMPT,
                tools=modulo.FERRAMENTAS,
            ),
        )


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
    def rotear_fallback_local(pergunta):
        """Reconhece somente pedidos agregados que a auditoria determinística cobre."""
        texto = unicodedata.normalize("NFKD", pergunta.casefold())
        texto = "".join(char for char in texto if not unicodedata.combining(char))

        termos_individuais = (
            "cpf", "cnpj", "fornecedor", "contribuinte", "servidor",
            "nome de", "quem recebeu", "quem tem", "identifique", "individual",
            "cobranca", "cobrar", "elegibilidade", "priorize pessoas",
        )
        if any(termo in texto for termo in termos_individuais):
            return None

        intencao_tendencias = re.search(
            r"\b(tendenc\w*|evolu\w*|comportament\w*|historico|comparativo|variac\w*|mensal|mes\s+a\s+mes|serie\s+mensal)\b",
            texto,
        )
        intencao_auditoria = re.search(
            r"\b(auditoria|alertas?|padroes?|inconsistencias?|anomalias?|qualidade|divergencias?)\b",
            texto,
        )
        if not intencao_auditoria and not intencao_tendencias:
            return None

        dominios = []
        regras_dominios = (
            ("receitas", ("receita", "arrecad")),
            ("despesas", ("despesa", "gastos", "empenh", "pagament")),
            ("contratos", ("contrato", "aditivo", "distrato")),
            ("licitacoes", ("licitac", "pregao", "compra publica")),
            ("divida_ativa", ("divida ativa",)),
        )
        for dominio, termos in regras_dominios:
            if any(termo in texto for termo in termos):
                dominios.append(dominio)

        if not dominios:
            # Uma tendência mensal sem domínio explícito é interpretada como
            # receita, que possui série mensal publicada. Não misture domínios:
            # isso podia encaminhar a pergunta para despesas e devolver totais anuais.
            dominios = ["receitas"] if intencao_tendencias else [
                "despesas", "receitas", "contratos", "licitacoes"
            ]

        anos_mencionados = re.findall(r"\b20\d{2}\b", texto)
        # Sem ano explícito, o fallback de tendência pode usar a série
        # disponível. Para um ano isolado, nunca inventar um exercício padrão.
        ano = int(anos_mencionados[-1]) if anos_mencionados else None
        tipo_consulta = "tendencias" if intencao_tendencias else "auditoria"
        return ano, dominios, tipo_consulta

    def responder_fallback_local(self, pergunta):
        selecao = self.rotear_fallback_local(pergunta)
        if selecao is None:
            return None

        ano, dominios, tipo_consulta = selecao

        if tipo_consulta == "tendencias" and "receitas" in dominios:
            from src.agents.receitas import tools as receitas_tools

            base_receitas = receitas_tools.carregar_receitas()
            anos_disponiveis = sorted(
                int(ano_item)
                for ano_item in base_receitas["ano"].dropna().unique()
            )

            anos_solicitados = [
                int(item) for item in re.findall(r"\b20\d{2}\b", pergunta)
            ]
            texto_normalizado = unicodedata.normalize("NFKD", pergunta.casefold())
            texto_normalizado = "".join(
                char for char in texto_normalizado
                if not unicodedata.combining(char)
            )
            consulta_mensal = bool(re.search(
                r"\b(mes\s+a\s+mes|mensal|por\s+mes|meses)\b",
                texto_normalizado,
            ))

            def formatar_reais_receitas(valor):
                return f"R$ {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

            nomes_meses = {
                1: "Janeiro", 2: "Fevereiro", 3: "Março", 4: "Abril",
                5: "Maio", 6: "Junho", 7: "Julho", 8: "Agosto",
                9: "Setembro", 10: "Outubro", 11: "Novembro", 12: "Dezembro",
            }

            # Uma pergunta sobre a série mensal de um exercício deve usar a
            # ferramenta mensal daquele exercício, e não comparar anos.
            if consulta_mensal and anos_solicitados:
                ano_mensal = anos_solicitados[-1]
                serie = receitas_tools.evolucao_arrecadacao(ano_mensal)
                if serie.get("status") != "ok":
                    return None
                meses = serie.get("evolucao") or []
                if not meses:
                    return None
                linhas = [
                    f"## Evolução mensal das receitas — {ano_mensal}",
                    "Valores agregados por mês conforme os registros disponíveis:",
                    "",
                    "| Mês | Receita registrada |",
                    "|---|---:|",
                ]
                linhas.extend(
                    f"| {nomes_meses.get(item['mes'], item['mes'])} | {formatar_reais_receitas(item['valor'])} |"
                    for item in meses
                )
                linhas.extend([
                    "",
                    f"Meses com registros: {', '.join(nomes_meses.get(item['mes'], str(item['mes'])) for item in meses)}.",
                    "Os valores são nominais e não estão oficialmente conciliados. Meses sem registros não foram tratados como receita zero.",
                    "Fonte: receitas_recentes.csv; classificação de primeiro nível.",
                ])
                resposta_local = "\n".join(linhas)
                auditoria = {
                    "ano": ano_mensal,
                    "status": "ok",
                    "total_alertas": 0,
                    "resumo_dominios": {},
                }
                auditoria_resumida = {
                    "tipo": "evolucao_mensal_receitas",
                    "ano": ano_mensal,
                    "meses_consultados": [item["mes"] for item in meses],
                    "fonte": "receitas_recentes.csv",
                }
                return auditoria, auditoria_resumida, dominios, resposta_local

            # Para uma série anual, preserve o intervalo solicitado. Com um
            # único exercício, a leitura disponível é a série mensal dele.
            if len(anos_solicitados) == 1:
                ano_unico = anos_solicitados[0]
                serie = receitas_tools.evolucao_arrecadacao(ano_unico)
                if serie.get("status") != "ok" or not serie.get("evolucao"):
                    return None
                meses = serie["evolucao"]
                linhas = [
                    f"## Evolução mensal das receitas — {ano_unico}",
                    "A pergunta informa um único exercício; a base permite detalhar os valores por mês:",
                    "",
                    "| Mês | Receita registrada |",
                    "|---|---:|",
                ]
                linhas.extend(
                    f"| {nomes_meses.get(item['mes'], item['mes'])} | {formatar_reais_receitas(item['valor'])} |"
                    for item in meses
                )
                linhas.extend([
                    "",
                    "Os valores são nominais e não estão oficialmente conciliados. Meses sem registros não foram tratados como receita zero.",
                    "Fonte: receitas_recentes.csv; classificação de primeiro nível.",
                ])
                auditoria = {"ano": ano_unico, "status": "ok", "total_alertas": 0, "resumo_dominios": {}}
                auditoria_resumida = {"tipo": "evolucao_mensal_receitas", "ano": ano_unico, "meses_consultados": [item["mes"] for item in meses], "fonte": "receitas_recentes.csv"}
                return auditoria, auditoria_resumida, dominios, "\n".join(linhas)

            if len(anos_solicitados) >= 2:
                ano_inicial, ano_final = anos_solicitados[0], anos_solicitados[-1]
            else:
                ano_inicial, ano_final = anos_disponiveis[0], anos_disponiveis[-1]
            if ano_inicial not in anos_disponiveis or ano_final not in anos_disponiveis or ano_inicial >= ano_final:
                return None

            comparacao = receitas_tools.comparar_periodos(
                ano_inicial, ano_final
            )
            if comparacao.get("status") != "ok":
                return None

            meses = comparacao["meses_comparados"]
            nomes_meses = {
                1: "jan", 2: "fev", 3: "mar", 4: "abr",
                5: "mai", 6: "jun", 7: "jul", 8: "ago",
                9: "set", 10: "out", 11: "nov", 12: "dez",
            }
            janela = f"{nomes_meses.get(meses[0], meses[0])} a {nomes_meses.get(meses[-1], meses[-1])}"

            linhas = [
                "## Consulta determinística local — evolução das receitas",
                f"Comparei os exercícios disponíveis usando somente os meses comuns ({janela}) e as categorias de primeiro nível da base.",
                "",
                "| Exercício | Receita registrada | Variação sobre ano anterior |",
                "|---|---:|---:|",
            ]
            for item in comparacao["evolucao_anual"]:
                variacao = item["variacao_percentual"]
                variacao_formatada = "—" if variacao is None else f"{variacao:+.2f}%"
                linhas.append(
                    f"| {item['ano']} | {formatar_reais_receitas(item['valor'])} | {variacao_formatada} |"
                )
            variacao_total = comparacao["variacao_percentual"]
            linhas.extend([
                "",
                f"Variação acumulada entre {ano_inicial} e {ano_final}: "
                + (f"{variacao_total:+.2f}%." if variacao_total is not None else "não calculável."),
                "Os valores são nominais, não corrigidos pela inflação, e ainda dependem de validação oficial. A comparação usa a soma dos valores mensais; não soma categorias hierárquicas repetidas.",
                f"Fonte: receitas_recentes.csv. Os meses incluídos foram: {janela}.",
            ])

            resposta_local = "\n".join(linhas)
            auditoria = {
                "ano": ano_final,
                "status": "ok",
                "total_alertas": 0,
                "resumo_dominios": {},
            }
            auditoria_resumida = {
                "tipo": "evolucao_receitas",
                "anos_consultados": [item["ano"] for item in comparacao["evolucao_anual"]],
                "meses_comparados": meses,
                "fonte": "receitas_recentes.csv",
            }
            return auditoria, auditoria_resumida, dominios, resposta_local

        if tipo_consulta == "tendencias" and "despesas" in dominios:
            texto_normalizado = unicodedata.normalize("NFKD", pergunta.casefold())
            texto_normalizado = "".join(
                char for char in texto_normalizado
                if not unicodedata.combining(char)
            )
            if re.search(r"\b(mensal|mes a mes|por mes|meses)\b", texto_normalizado):
                resposta_local = (
                    "A base atual de despesas não oferece uma série mensal. "
                    "A ferramenta disponível apresenta totais agregados por exercício; "
                    "não vou usá-los como se fossem valores mensais."
                )
                auditoria = {
                    "ano": ano,
                    "status": "sem_dados",
                    "total_alertas": 0,
                    "resumo_dominios": {},
                }
                resumo = {
                    "tipo": "serie_mensal_indisponivel",
                    "ano": ano,
                    "fonte": "atual_despesas.csv",
                }
                return auditoria, resumo, dominios, resposta_local

            from src.agents.despesas.loader_atual import consultar_execucao_atual

            execucoes = [
                consultar_execucao_atual(ano_consultado)
                for ano_consultado in range(2022, 2027)
            ]
            execucoes = [item for item in execucoes if item.get("status") == "ok"]
            if not execucoes:
                return None

            def formatar_reais(valor):
                return f"R$ {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

            linhas = [
                "## Consulta determinística local — tendências da execução das despesas",
                "Consultei os totais agregados da base local de despesas. Valores preliminares; não são uma análise causal nem uma conciliação contábil.",
                "",
                "| Exercício | Empenhado | Liquidado | Pago |",
                "|---|---:|---:|---:|",
            ]
            for item in execucoes:
                linhas.append(
                    f"| {item['ano']} | {formatar_reais(item['empenhado'])} | "
                    f"{formatar_reais(item['liquidado'])} | {formatar_reais(item['pago'])} |"
                )

            anos_completos = [item for item in execucoes if item["ano"] <= 2025]
            if len(anos_completos) >= 2:
                primeiro, ultimo = anos_completos[0], anos_completos[-1]
                variacoes = []
                for campo, rotulo in (
                    ("empenhado", "empenhado"),
                    ("liquidado", "liquidado"),
                    ("pago", "pago"),
                ):
                    base = primeiro[campo]
                    if base:
                        variacao = (ultimo[campo] / base - 1) * 100
                        variacoes.append(f"{rotulo}: {variacao:+.1f}%")
                linhas.extend([
                    "",
                    f"De {primeiro['ano']} a {ultimo['ano']}, a variação acumulada foi "
                    + ", ".join(variacoes) + ".",
                ])
            linhas.extend([
                "",
                "2026 contém movimentos até 27/11/2026 na base consultada, portanto é um período parcial e não deve ser comparado diretamente com anos completos.",
                "Fonte: atual_despesas.csv. Os totais seguem o ano informado na base e podem ter limitações de estornos, cancelamentos e restos a pagar.",
            ])

            resposta_local = "\n".join(linhas)
            auditoria = {
                "ano": execucoes[-1]["ano"],
                "status": "ok",
                "total_alertas": 0,
                "resumo_dominios": {},
            }
            auditoria_resumida = {
                "tipo": "tendencias_despesas",
                "anos_consultados": [item["ano"] for item in execucoes],
                "fonte": "atual_despesas.csv",
            }
            return auditoria, auditoria_resumida, dominios, resposta_local

        auditoria = self.auditar(ano=ano, dominios=dominios, limite=100)
        nomes = {
            "despesas": "Despesas",
            "receitas": "Receitas",
            "contratos": "Contratos",
            "licitacoes": "Licitações",
            "divida_ativa": "Dívida ativa",
        }
        linhas = [
            f"## Fallback determinístico local — exercício {ano}",
            "Os provedores de IA não responderam. Usei as rotinas locais de auditoria; esta é uma triagem agregada, não uma resposta gerada por IA.",
            "",
        ]
        nomes_rotinas = {
            "despesas_atuais": "despesas atuais",
            "despesas_historicas": "despesas históricas",
            "receitas": "receitas",
            "contratos": "contratos",
            "licitacoes": "licitações",
            "divida_ativa": "dívida ativa",
        }
        for dominio in dominios:
            resumo = auditoria["resumo_dominios"].get(dominio, {})
            status_dominio = resumo.get("status", "não executada")
            rotinas_com_falha = [
                nomes_rotinas.get(rotina, rotina)
                for rotina in resumo.get("rotinas_com_falha", [])
            ]
            if status_dominio == "erro_execucao":
                detalhe = ", ".join(rotinas_com_falha) or "rotina não identificada"
                linhas.append(f"- **{nomes[dominio]}:** resultado indisponível; falha em {detalhe}.")
                continue
            if status_dominio == "sem_dados":
                linhas.append(
                    f"- **{nomes[dominio]}:** sem dados identificados no exercício {ano}; "
                    "isso não representa zero na base completa."
                )
                continue
            linhas.append(
                f"- **{nomes[dominio]}:** {resumo.get('total_alertas', 0)} ocorrência(s) de regras; "
                f"estado {status_dominio}."
            )
            if rotinas_com_falha:
                linhas.append(
                    "  - Resultado parcial; falha em: " + ", ".join(rotinas_com_falha) + "."
                )
            regras = []
            for chave, quantidade in auditoria.get("alertas_por_regra", {}).items():
                rotina, separador, codigo = chave.partition(":")
                info = auditoria.get("resultados", {}).get(rotina, {})
                if separador and info.get("dominio") == dominio:
                    regras.append((codigo, quantidade))
            for codigo, quantidade in sorted(regras, key=lambda item: (-item[1], item[0]))[:3]:
                linhas.append(f"  - {codigo}: {quantidade} ocorrência(s).")

        linhas.extend([
            "",
            "Os alertas são sinais para revisão documental e não comprovam irregularidades. Confirme os critérios e o período nas fontes oficiais.",
        ])
        auditoria_resumida = {
            "ano": auditoria.get("ano"),
            "status": auditoria.get("status"),
            "total_alertas": auditoria.get("total_alertas"),
            "rotinas_executadas": auditoria.get("rotinas_executadas"),
            "rotinas_com_falha": auditoria.get("rotinas_com_falha"),
            "resumo_dominios": auditoria.get("resumo_dominios"),
            "alertas_por_regra": auditoria.get("alertas_por_regra"),
        }
        return auditoria, auditoria_resumida, dominios, "\n".join(linhas)
    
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

            if not isinstance(historico, list):
                return telemetria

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
        historico = agente.chat.get_history(curated=True)
        return deepcopy(historico) if isinstance(historico, list) else []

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
            "true"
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
            "gemini-3.5-flash"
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

            historico_atual = agente.chat.get_history(curated=False)
            inicio_historico = len(historico_atual) if isinstance(historico_atual, list) else 0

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

        try:
            prazo_total_s = float(
                os.getenv("LLM_TOTAL_TIMEOUT_SECONDS", "90")
            )
        except ValueError:
            prazo_total_s = 90.0
        if not math.isfinite(prazo_total_s) or prazo_total_s <= 0:
            prazo_total_s = 90.0
        self.fallback.prazo_limite = time.monotonic() + prazo_total_s
    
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
                    resposta=texto,
                    status=status
                )
        
            return resultado

        def tentar_fallback_local(provedores_esgotados=True, prefixo_resposta=""):
            try:
                fallback_local = self.responder_fallback_local(pergunta)
            except Exception:
                logger.exception("Falha ao gerar fallback determinístico local do Assistente")
                return None

            if not fallback_local:
                return None

            auditoria, auditoria_resumida, dominios, resposta_local = fallback_local
            if prefixo_resposta:
                resposta_local = prefixo_resposta + "\n\n" + resposta_local
            selecionados.extend(dominios)
            self.contexto.atualizar_dominios(dominios)
            self.contexto.atualizar_filtros(ano=auditoria["ano"])
            return finalizar(
                auditoria["status"],
                resposta_local,
                modo="fallback_deterministico_local",
                dependencia_llm=False,
                fallback_local_utilizado=True,
                provedores_esgotados=provedores_esgotados,
                auditoria_fallback=auditoria_resumida,
            )
    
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

        # Perguntas mensais sem domínio explícito têm uma interpretação
        # determinística segura: a série de receitas. Evita que uma resposta
        # válida, porém semanticamente errada, do roteador selecione despesas.
        texto_normalizado = unicodedata.normalize("NFKD", pergunta.casefold())
        texto_normalizado = "".join(
            char for char in texto_normalizado if not unicodedata.combining(char)
        )
        menciona_dominio = any(
            termo in texto_normalizado
            for termo in (
                "receita", "arrecad", "despesa", "gasto", "empenh",
                "pagament", "contrato", "licitac", "divida ativa",
            )
        )
        menciona_mes = bool(re.search(
            r"\b(mensal|mes a mes|por mes|meses)\b", texto_normalizado
        ))
        tem_ano = bool(re.search(r"\b20\d{2}\b", texto_normalizado))
        consulta_mensal_despesas = menciona_mes and any(
            termo in texto_normalizado
            for termo in ("despesa", "gasto", "empenh", "pagament")
        )
        if consulta_mensal_despesas or (menciona_mes and tem_ano and not menciona_dominio):
            e_despesas = consulta_mensal_despesas
            resultado_local = tentar_fallback_local(
                provedores_esgotados=False,
                prefixo_resposta=(
                    "" if e_despesas else
                    "Interpretei a pergunta como evolução mensal das receitas, "
                    "pois o domínio não foi especificado. Para despesas, a base "
                    "disponível nesta consulta apresenta totais anuais, sem série mensal."
                ),
            )
            if resultado_local is not None:
                resultado_local["modo"] = (
                    "consulta_mensal_despesas_sem_serie"
                    if e_despesas else "consulta_mensal_deterministica"
                )
                resultado_local["fallback_local_utilizado"] = False
                return resultado_local
    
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

            resultado_local = tentar_fallback_local()
            if resultado_local is not None:
                return resultado_local
    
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

            if isinstance(erro, (RespostaInvalida, json.JSONDecodeError)):
                resultado_local = tentar_fallback_local()
                if resultado_local is not None:
                    return resultado_local
    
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
    
        gemini_disponivel = bool(os.getenv("GEMINI_API_KEY", "").strip()) and (
            os.getenv("LLM_GEMINI_ENABLED", "true").strip().lower()
            not in {"false", "0", "no", "nao"}
        )
        fallback_externo_habilitado = os.getenv(
            "SPECIALIST_EXTERNAL_FALLBACK_ENABLED", "false"
        ).strip().lower() in {"true", "1", "yes", "sim"}

        for tarefa in tarefas:
    
            nome = tarefa["agente"]
    
            try:
    
                agente = (
                    self.obter_agente(nome)
                    if gemini_disponivel
                    else self.obter_agente_somente_fallback_externo(nome)
                )
    
                if len(tarefas) == 1:
                    tem_historico_util = any(
                        interacao.get("status") in {"ok", "parcial"}
                        for interacao in self.contexto.historico
                    )
                    if (
                        tem_historico_util
                        and self._pergunta_e_continuacao_eliptica(pergunta)
                    ):
                        pergunta_isolada = (
                            "PERGUNTA ATUAL DO USUARIO:\n"
                            f"{pergunta}\n\n"
                            "TAREFA DO ESPECIALISTA COM O CONTEXTO DA CONVERSA:\n"
                            f"{tarefa['pergunta']}"
                        )
                    else:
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
                    "provedor": "gemini" if gemini_disponivel else "groq",
                    "modelo": (
                        getattr(agente, "modelo", None)
                        if gemini_disponivel
                        else os.getenv("GROQ_MODEL")
                    ),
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
                        if not gemini_disponivel:
                            if not fallback_externo_habilitado:
                                raise ErroConfiguracao(
                                    "Gemini indisponivel e fallback externo desativado."
                                )
                            try:
                                resultado, externas = (
                                    self.fallback.executar_especialista_externo(
                                        agente, pergunta_isolada, nome
                                    )
                                )
                            except Exception as erro_externo:
                                tentativas_especialista = deepcopy(
                                    getattr(erro_externo, "tentativas", [])
                                )
                                raise
                            else:
                                tentativas_especialista = deepcopy(externas)
                        else:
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
                                                    int(os.getenv("GEMINI_MAX_RETRIES", "1"))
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
                                    tentativa.get("erro_restauracao")
                                    for tentativa in tentativas_especialista
                                ):
                                    self.agentes.pop(nome, None)

                                if not fallback_externo_habilitado or not (
                                    self.fallback.permitir_fallback_especialista(
                                        erro_retry,
                                        tentativas_especialista,
                                        nome,
                                        pergunta_isolada,
                                    )
                                ):
                                    raise

                                try:
                                    evidencias_existentes = [
                                        evidencia
                                        for registro_tentativa in tentativas_especialista
                                        for evidencia in (
                                            (registro_tentativa.get("telemetria") or {})
                                            .get("evidencias", [])
                                        )
                                    ]
                                    resultado, externas = (
                                        self.fallback.executar_especialista_externo(
                                            agente,
                                            pergunta_isolada,
                                            nome,
                                            evidencias_preexistentes=(
                                                evidencias_existentes or None
                                            ),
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
                    chaves_evidencias_vistas = set()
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
                        for evidencia in retornos:
                            chave_evidencia = json.dumps(
                                evidencia,
                                ensure_ascii=False,
                                sort_keys=True,
                                default=str,
                            )
                            if chave_evidencia not in chaves_evidencias_vistas:
                                chaves_evidencias_vistas.add(chave_evidencia)
                                total_evidencias += 1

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

                # Se a ferramenta terminou, mas a síntese de todos os
                # provedores falhou, devolva as evidências estruturadas. Isso
                # mantém a consulta útil sem repetir ferramentas ou inventar
                # uma interpretação dos dados.
                evidencias_validas = []
                for tentativa in tentativas_especialista:
                    telemetria_tentativa = tentativa.get("telemetria") or {}
                    chamadas_tentativa = telemetria_tentativa.get("chamadas") or []
                    retornos_tentativa = telemetria_tentativa.get("evidencias") or []
                    if (
                        chamadas_tentativa
                        and len(chamadas_tentativa) == len(retornos_tentativa)
                        and all(item.get("status") == "ok" for item in chamadas_tentativa)
                    ):
                        evidencias_validas.extend(retornos_tentativa)
                if evidencias_validas and tentativas_especialista:
                    try:
                        resposta_estruturada = (
                            self.fallback.responder_com_evidencias_estruturadas(
                                pergunta, nome, evidencias_validas
                            )
                        )
                    except Exception:
                        resposta_estruturada = None
                    if resposta_estruturada:
                        respostas[nome] = resposta_estruturada
                        if metricas_especialistas and metricas_especialistas[-1]["dominio"] == nome:
                            metricas_especialistas[-1]["status"] = "resposta_estruturada"
                            metricas_especialistas[-1]["sintese_indisponivel"] = True
                        logger.warning(
                            "Síntese textual indisponível para %s; evidências estruturadas entregues",
                            nome,
                        )
                        continue

                logger.error(
                    "Falha na consulta do especialista %s: tipo=%s\n%s",
                    nome,
                    type(erro).__name__,
                    "".join(traceback.format_tb(erro.__traceback__)),
                )

                if (
                    metricas_especialistas
                    and metricas_especialistas[-1]["dominio"] == nome
                ):

                    metricas_especialistas[-1]["status"] = (
                        "base_indisponivel"
                        if isinstance(erro, FileNotFoundError)
                        else "erro"
                    )

                    metricas_especialistas[-1]["erro"] = (
                        type(erro).__name__
                    )

                if isinstance(erro, FileNotFoundError):
                    dominios_legiveis = {
                        "receitas": "receitas",
                        "despesas": "despesas",
                        "contratos": "contratos",
                        "licitacoes": "licitações",
                        "divida_ativa": "dívida ativa",
                    }
                    respostas[nome] = (
                        f"A base de {dominios_legiveis.get(nome, nome)} "
                        "não está disponível nesta publicação. "
                        "A consulta não foi executada; isso não significa "
                        "que o valor seja zero."
                    )

                falhas.append(nome)
    
        # -------------------------------------------------
        # 5. Degradacao controlada
        # -------------------------------------------------
    
        if not respostas:

            resultado_local = tentar_fallback_local()
            if resultado_local is not None:
                return resultado_local
    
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
    
