"""Armazena orquestradores isolados por sessão com expiração e limite LRU."""
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass, field
import threading
import time
from uuid import UUID, uuid4


@dataclass
class _Sessao:
    orquestrador: object
    ultimo_acesso: float
    em_uso: int = 0
    trava: threading.RLock = field(default_factory=threading.RLock)


class RegistroSessoes:
    def __init__(self, fabrica, limite=128, ttl_s=1800, relogio=time.monotonic):
        if limite < 1 or ttl_s <= 0:
            raise ValueError("Limite e TTL devem ser positivos.")
        self._fabrica = fabrica
        self._limite = limite
        self._ttl_s = ttl_s
        self._relogio = relogio
        self._sessoes = OrderedDict()
        self._trava = threading.RLock()

    @staticmethod
    def normalizar_id(session_id):
        try:
            return str(UUID(str(session_id)))
        except (TypeError, ValueError, AttributeError):
            return str(uuid4())

    def _expirar_e_limitar(self, agora):
        for session_id, sessao in list(self._sessoes.items()):
            if sessao.em_uso == 0 and agora - sessao.ultimo_acesso >= self._ttl_s:
                del self._sessoes[session_id]

        while len(self._sessoes) > self._limite:
            removida = False
            for session_id, sessao in self._sessoes.items():
                if sessao.em_uso == 0:
                    del self._sessoes[session_id]
                    removida = True
                    break
            if not removida:
                break

    @contextmanager
    def usar(self, session_id):
        session_id = self.normalizar_id(session_id)
        agora = self._relogio()
        with self._trava:
            self._expirar_e_limitar(agora)
            sessao = self._sessoes.get(session_id)
            if sessao is None:
                sessao = _Sessao(self._fabrica(), agora)
                self._sessoes[session_id] = sessao
            sessao.em_uso += 1
            sessao.ultimo_acesso = agora
            self._sessoes.move_to_end(session_id)

        sessao.trava.acquire()
        try:
            yield sessao.orquestrador
        finally:
            sessao.trava.release()
            with self._trava:
                sessao.em_uso -= 1
                sessao.ultimo_acesso = self._relogio()
                if self._sessoes.get(session_id) is sessao:
                    self._sessoes.move_to_end(session_id)
                self._expirar_e_limitar(sessao.ultimo_acesso)

    def tamanho(self):
        with self._trava:
            self._expirar_e_limitar(self._relogio())
            return len(self._sessoes)
