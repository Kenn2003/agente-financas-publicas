import json
import logging

from collections import Counter
from time import perf_counter
from datetime import datetime


VERSAO = "1.0.0"
logger = logging.getLogger(__name__)

DOMINIOS = (
    "despesas",
    "receitas",
    "contratos",
    "licitacoes",
    "divida_ativa"
)

PRIORIDADES = {
    "critica": 0,
    "alta": 1,
    "media": 2,
    "baixa": 3
}


# ==========================================
# ADAPTADORES DAS AUDITORIAS
# ==========================================

def _despesas_historicas(ano, limite):

    from src.agents.despesas.auditoria import (
        auditar_empenhos_historicos
    )

    return auditar_empenhos_historicos(
        ano=ano,
        limite=limite
    )


def _despesas_atuais(ano, limite):

    from src.agents.despesas.auditoria import (
        auditar_empenhos
    )

    return auditar_empenhos(
        ano=ano,
        limite=limite
    )


def _receitas(ano, limite):

    from src.agents.receitas.auditoria import (
        auditar_receitas
    )

    return auditar_receitas(
        ano=ano,
        limite=limite
    )


def _contratos(ano, limite):

    from src.agents.contratos.auditoria import (
        executar_auditoria_contratos
    )

    return executar_auditoria_contratos(
        ano=ano,
        limite=limite
    )


def _licitacoes(ano, limite):

    from src.agents.licitacoes.auditoria import (
        executar_auditoria_licitacoes
    )

    return executar_auditoria_licitacoes(
        ano=ano,
        limite=limite
    )


def _divida_ativa(ano, limite):

    from src.agents.divida_ativa.auditoria import (
        executar_auditoria_divida_ativa
    )

    return executar_auditoria_divida_ativa(
        ano=ano,
        limite=limite
    )


ROTINAS = {
    "despesas_historicas": {
        "dominio": "despesas",
        "funcao": _despesas_historicas
    },
    "despesas_atuais": {
        "dominio": "despesas",
        "funcao": _despesas_atuais
    },
    "receitas": {
        "dominio": "receitas",
        "funcao": _receitas
    },
    "contratos": {
        "dominio": "contratos",
        "funcao": _contratos
    },
    "licitacoes": {
        "dominio": "licitacoes",
        "funcao": _licitacoes
    },
    "divida_ativa": {
        "dominio": "divida_ativa",
        "funcao": _divida_ativa
    }
}


# ==========================================
# VALIDACAO
# ==========================================

def _validar_parametros(ano, dominios, limite):

    if type(ano) is not int or ano < 1900:
        raise ValueError("Ano invalido.")

    if type(limite) is not int or limite < 1:
        raise ValueError("Limite invalido.")

    if dominios is None:
        return list(DOMINIOS)

    if not isinstance(dominios, (list, tuple)):
        raise ValueError(
            "Dominios devem ser uma lista ou tupla."
        )

    if not dominios:
        raise ValueError(
            "Informe pelo menos um dominio."
        )

    if any(
        not isinstance(d, str) or d not in DOMINIOS
        for d in dominios
    ):
        raise ValueError("Dominio desconhecido.")

    return list(dict.fromkeys(dominios))


def _normalizar_resultado(resultado):

    if not isinstance(resultado, dict):
        raise TypeError(
            "Resultado da auditoria deve ser um dicionario."
        )

    obrigatorios = (
        "status",
        "total_alertas",
        "alertas_por_regra",
        "ocorrencias"
    )

    for campo in obrigatorios:

        if campo not in resultado:
            raise ValueError(
                f"Campo obrigatorio ausente: {campo}"
            )

    if resultado["status"] not in (
        "ok", "sem_dados"
    ):
        raise ValueError(
            "Status inesperado da auditoria."
        )

    total = resultado["total_alertas"]
    regras = resultado["alertas_por_regra"]
    ocorrencias = resultado["ocorrencias"]

    if type(total) is not int or total < 0:
        raise ValueError(
            "Quantidade de alertas invalida."
        )

    if not isinstance(regras, dict):
        raise TypeError(
            "Contagem por regra invalida."
        )

    if any(
        type(v) is not int or v < 0
        for v in regras.values()
    ):
        raise ValueError(
            "Contagem de regra invalida."
        )

    if sum(regras.values()) != total:
        raise ValueError(
            "Contagem de alertas inconsistente."
        )

    if not isinstance(ocorrencias, list):
        raise TypeError(
            "Ocorrencias devem ser uma lista."
        )

    if len(ocorrencias) > total:
        raise ValueError(
            "Quantidade de ocorrencias inconsistente."
        )

    if any(
        not isinstance(item, dict)
        for item in ocorrencias
    ):
        raise TypeError("Ocorrencia invalida.")

    json.dumps(resultado, allow_nan=False)

    return resultado


# ==========================================
# ORDENACAO DOS ALERTAS
# ==========================================

def _ordenar_alerta(alerta):

    prioridade = str(
        alerta.get("prioridade", "media")
    ).lower()

    diferenca = alerta.get("diferenca")

    if isinstance(diferenca, (int, float)):
        magnitude = abs(diferenca)
    else:
        magnitude = 0

    return (
        PRIORIDADES.get(prioridade, 4),
        -magnitude,
        str(alerta.get("regra", "")),
        str(alerta.get("rotina", ""))
    )


# ==========================================
# AUDITORIA INTEGRADA
# ==========================================

def executar_auditoria_geral(
    ano: int,
    dominios: list[str] | None = None,
    limite: int = 100
) -> dict:
    """
    Executa auditorias deterministicas por dominio.

    Nao utiliza modelos de linguagem.
    Nao autoriza medidas administrativas ou cobrancas.
    """

    selecionados = _validar_parametros(
        ano,
        dominios,
        limite
    )

    inicio = perf_counter()

    resultados = {}
    falhas = {}
    ocorrencias = []
    regras = Counter()

    total_alertas = 0
    truncamento_origem = False

    for nome, configuracao in ROTINAS.items():

        dominio = configuracao["dominio"]

        if dominio not in selecionados:
            continue

        inicio_rotina = perf_counter()

        try:

            resultado = configuracao["funcao"](
                ano,
                limite
            )

            resultado = _normalizar_resultado(
                resultado
            )

            resultados[nome] = {
                "dominio": dominio,
                "tempo_execucao_s": round(
                    perf_counter() - inicio_rotina,
                    4
                ),
                "resultado": resultado
            }

            total_alertas += resultado[
                "total_alertas"
            ]

            # Identifica a origem de cada regra.
            for regra, quantidade in resultado[
                "alertas_por_regra"
            ].items():

                regras[
                    f"{nome}:{regra}"
                ] += quantidade

            for alerta in resultado["ocorrencias"]:

                ocorrencias.append({
                    **alerta,
                    "rotina": nome,
                    "dominio": dominio
                })

            if (
                resultado.get("resultados_limitados")
                or len(resultado["ocorrencias"])
                < resultado["total_alertas"]
            ):
                truncamento_origem = True

        except Exception as erro:

            logger.exception(
                "Falha ao executar a rotina de auditoria %s (exercício %s)",
                nome,
                ano,
            )

            falhas[nome] = {
                "dominio": dominio,
                "tipo_erro": type(erro).__name__,
                "mensagem": (
                    "Nao foi possivel executar "
                    "esta rotina de auditoria."
                ),
                "tempo_execucao_s": round(
                    perf_counter() - inicio_rotina,
                    4
                )
            }

    ocorrencias.sort(key=_ordenar_alerta)

    if not resultados:
        status = "erro_execucao"

    elif falhas:
        status = "parcial"

    elif all(
        item["resultado"]["status"] == "sem_dados"
        for item in resultados.values()
    ):
        status = "sem_dados"

    else:
        status = "ok"

    resumo_dominios = {}

    for dominio in selecionados:

        rotinas_ok = [
            nome
            for nome, item in resultados.items()
            if item["dominio"] == dominio
        ]

        rotinas_falhas = [
            nome
            for nome, item in falhas.items()
            if item["dominio"] == dominio
        ]

        if not rotinas_ok:
            status_dominio = "erro_execucao"

        elif rotinas_falhas:
            status_dominio = "parcial"

        elif all(
            resultados[nome]["resultado"]["status"]
            == "sem_dados"
            for nome in rotinas_ok
        ):
            status_dominio = "sem_dados"

        else:
            status_dominio = "ok"

        resumo_dominios[dominio] = {
            "status": status_dominio,
            "rotinas_executadas": rotinas_ok,
            "rotinas_com_falha": rotinas_falhas,
            "total_alertas": sum(
                resultados[nome]["resultado"][
                    "total_alertas"
                ]
                for nome in rotinas_ok
            )
        }

    resultado_final = {
        "status": status,
        "versao": VERSAO,
        "ano": ano,
        "data_execucao": (
            datetime.now().astimezone().isoformat(
                timespec="seconds"
            )
        ),
        "dominios_solicitados": selecionados,
        "rotinas_executadas": len(resultados),
        "rotinas_com_falha": len(falhas),
        "resumo_dominios": resumo_dominios,
        "total_alertas": total_alertas,
        "alertas_por_regra": dict(regras),
        "resultados": resultados,
        "falhas": falhas,
        "ocorrencias": ocorrencias[:limite],
        "resultados_limitados": (
            truncamento_origem
            or len(ocorrencias) > limite
        ),
        "tempo_execucao_s": round(
            perf_counter() - inicio,
            4
        ),
        "dependencia_llm": False,
        "validacao_contabil": "pendente",
        "governanca": {
            "cobranca_autorizada": False,
            "revisao_humana_necessaria": True,
            "dados_oficiais_verificados": False
        },
        "observacao": (
            "Auditoria preliminar de bases publicas. "
            "Os alertas nao comprovam irregularidades. "
            "As contagens representam ocorrencias "
            "de regras, nao eventos unicos entre bases. "
            "Nao foram somados valores financeiros "
            "de dominios distintos. "
            "Os criterios temporais de cada fonte "
            "devem ser preservados. "
            "A ordenacao considera os alertas "
            "disponibilizados pelas rotinas individuais."
        )
    }

    json.dumps(
        resultado_final,
        allow_nan=False
    )

    return resultado_final
