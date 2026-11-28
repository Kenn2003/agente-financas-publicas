from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ChamadaFerramenta:

    id: str
    nome: str

    argumentos: dict[str, Any] = field(
        default_factory=dict
    )


@dataclass
class SolicitacaoLLM:

    mensagens: list[dict[str, Any]]

    ferramentas: list[dict[str, Any]] = field(
        default_factory=list
    )

    temperatura: float = 0.1

    max_tokens: int = 4096

    resposta_json: bool = False

    esquema_resposta: dict | None = None


@dataclass
class RespostaLLM:

    provedor: str

    modelo: str

    texto: str = ""

    chamadas_ferramentas: list[ChamadaFerramenta] = field(
        default_factory=list
    )

    tokens_entrada: int | None = None

    tokens_saida: int | None = None

    tempo_execucao_s: float = 0.0

    motivo_encerramento: str | None = None

    fallback_utilizado: bool = False

    tentativas: list[dict[str, Any]] = field(
        default_factory=list
    )

    @property
    def possui_ferramentas(self) -> bool:

        return bool(self.chamadas_ferramentas)

    @property
    def valida(self) -> bool:

        return bool(
            self.texto.strip()
            or self.chamadas_ferramentas
        )

    @property
    def tokens_totais(self) -> int | None:

        if (
            self.tokens_entrada is None
            or self.tokens_saida is None
        ):
            return None

        return self.tokens_entrada + self.tokens_saida


class ProvedorLLM(ABC):

    nome: str

    modelo: str

    @abstractmethod
    def gerar(
        self,
        solicitacao: SolicitacaoLLM
    ) -> RespostaLLM:

        raise NotImplementedError

    @abstractmethod
    def disponivel(self) -> bool:

        raise NotImplementedError
