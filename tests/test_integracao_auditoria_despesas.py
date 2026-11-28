from unittest.mock import patch

from src.agents.despesas import auditoria
from src.agents.despesas.agent import FERRAMENTAS


def test_integracao_auditoria_atual():

    esperado = {
        "status": "ok",
        "versao": "1.0.0",
        "total_alertas": 10
    }

    with patch.object(
        auditoria,
        "auditar_despesas_atuais",
        return_value=esperado
    ) as mock:

        resultado = auditoria.auditar_empenhos(
            ano=2024,
            orgao=3500,
            limite=20
        )

        mock.assert_called_once_with(
            ano=2024,
            orgao=3500,
            limite=20
        )

        assert resultado == esperado


def test_integracao_auditoria_historica():

    esperado = {
        "status": "ok",
        "versao": "1.1.0",
        "total_alertas": 2
    }

    with patch.object(
        auditoria,
        "auditar_historico",
        return_value=esperado
    ) as mock:

        resultado = auditoria.auditar_empenhos_historicos(
            ano=2001,
            codigo_unidade=3500,
            limite=20
        )

        mock.assert_called_once_with(
            ano=2001,
            codigo_unidade=3500,
            limite=20
        )

        assert resultado == esperado


def test_ferramenta_auditoria_atual_registrada():

    assert auditoria.auditar_empenhos in FERRAMENTAS


def test_ferramenta_auditoria_historica_registrada():

    assert (
        auditoria.auditar_empenhos_historicos
        in FERRAMENTAS
    )


def test_ferramentas_sem_nomes_repetidos():

    nomes = [
        ferramenta.__name__
        for ferramenta in FERRAMENTAS
    ]

    assert len(nomes) == len(set(nomes))