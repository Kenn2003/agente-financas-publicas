from dataclasses import dataclass, field
from collections import deque
from datetime import datetime
from uuid import uuid4
from copy import deepcopy

import json


VERSAO = "1.0.0"


@dataclass
class ContextoOrquestrador:

    id_sessao: str = field(
        default_factory=lambda: str(uuid4())
    )

    max_interacoes: int = 10

    historico: deque = field(
        default_factory=deque
    )

    dominios: list[str] = field(
        default_factory=list
    )

    filtros: dict = field(
        default_factory=dict
    )

    resultados: dict = field(
        default_factory=dict
    )

    execucoes: list[dict] = field(
        default_factory=list
    )

    governanca: dict = field(
        default_factory=lambda: {
            "cobranca_autorizada": False,
            "revisao_humana_necessaria": True,
            "dados_oficiais_verificados": False
        }
    )

    criado_em: str = field(
        default_factory=lambda:
        datetime.now().astimezone().isoformat()
    )

    def __post_init__(self):

        if (
            type(self.max_interacoes) is not int
            or self.max_interacoes < 1
        ):
            raise ValueError(
                "Limite de interacoes invalido."
            )

        self.historico = deque(
            self.historico,
            maxlen=self.max_interacoes
        )

    def registrar_interacao(
        self,
        pergunta: str,
        resposta: str,
        status: str = "ok"
    ):

        if not isinstance(pergunta, str):
            raise TypeError("Pergunta invalida.")

        if not isinstance(resposta, str):
            raise TypeError("Resposta invalida.")

        self.historico.append({
            "pergunta": pergunta,
            "resposta": resposta,
            "status": status,
            "data": (
                datetime.now()
                .astimezone()
                .isoformat()
            )
        })

    def atualizar_dominios(self, dominios):

        permitidos = {
            "receitas",
            "despesas",
            "contratos",
            "licitacoes",
            "divida_ativa"
        }

        if not isinstance(dominios, (list, tuple)):
            raise TypeError("Dominios invalidos.")

        if any(d not in permitidos for d in dominios):
            raise ValueError("Dominio desconhecido.")

        self.dominios = list(
            dict.fromkeys(dominios)
        )

    def atualizar_filtros(self, **filtros):

        json.dumps(filtros, allow_nan=False)

        self.filtros.update(
            deepcopy(filtros)
        )

    def limpar_filtros(self):

        self.filtros.clear()

    def registrar_resultado(
        self,
        identificador: str,
        resultado: dict
    ):

        json.dumps(resultado, allow_nan=False)

        self.resultados[identificador] = deepcopy(
            resultado
        )

    def registrar_execucao(
        self,
        provedor: str,
        modelo: str,
        status: str,
        tempo_s: float,
        fallback: bool = False,
        tokens_entrada: int | None = None,
        tokens_saida: int | None = None
    ):

        evento = {
            "provedor": provedor,
            "modelo": modelo,
            "status": status,
            "tempo_s": tempo_s,
            "fallback": fallback,
            "tokens_entrada": tokens_entrada,
            "tokens_saida": tokens_saida
        }

        json.dumps(evento, allow_nan=False)

        self.execucoes.append(evento)

    def obter_contexto(self):

        return deepcopy({
            "id_sessao": self.id_sessao,
            "versao": VERSAO,
            "dominios": self.dominios,
            "filtros": self.filtros,
            "historico": list(self.historico),
            "resultados_disponiveis": list(
                self.resultados.keys()
            ),
            "governanca": {
                "cobranca_autorizada": False,
                "revisao_humana_necessaria": True,
                "dados_oficiais_verificados": False
            }
        })

    def obter_resultado(self, identificador):

        return deepcopy(
            self.resultados.get(identificador)
        )

    def construir_mensagens(
        self,
        pergunta: str,
        system_prompt: str
    ):

        contexto = self.obter_contexto()

        # O historico sera enviado como mensagens
        # separadas, evitando duplicacao.
        historico = contexto.pop("historico")

        mensagens = [
            {
                "role": "system",
                "content": system_prompt
            }
        ]

        for interacao in historico:

            if interacao["status"] not in {"ok", "parcial"}:
                continue

            mensagens.extend([
                {
                    "role": "user",
                    "content": interacao["pergunta"]
                },
                {
                    "role": "assistant",
                    "content": interacao["resposta"]
                }
            ])

        mensagens.append({
            "role": "user",
            "content": json.dumps(
                {
                    "contexto_referencia": contexto,
                    "pergunta_atual": pergunta
                },
                ensure_ascii=False,
                allow_nan=False
            )
        })

        return mensagens

    def limpar(self):

        self.historico.clear()
        self.dominios.clear()
        self.filtros.clear()
        self.resultados.clear()
        self.execucoes.clear()

        self.governanca = {
            "cobranca_autorizada": False,
            "revisao_humana_necessaria": True,
            "dados_oficiais_verificados": False
        }
