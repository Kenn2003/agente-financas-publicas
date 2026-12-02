from uuid import uuid4

from dash_app.pages.assistente_sessions import RegistroSessoes


class OrquestradorSimulado:
    pass


def test_sessoes_isolam_orquestradores_e_reutilizam_mesmo_id():
    registro = RegistroSessoes(OrquestradorSimulado)
    primeira, segunda = str(uuid4()), str(uuid4())

    with registro.usar(primeira) as orquestrador_a:
        with registro.usar(segunda) as orquestrador_b:
            assert orquestrador_a is not orquestrador_b

    with registro.usar(primeira) as novamente:
        assert novamente is orquestrador_a


def test_ttl_expira_sessoes_ociosas():
    agora = [0.0]
    registro = RegistroSessoes(
        OrquestradorSimulado,
        ttl_s=10,
        relogio=lambda: agora[0],
    )
    with registro.usar(str(uuid4())):
        pass

    assert registro.tamanho() == 1
    agora[0] = 11.0
    assert registro.tamanho() == 0


def test_limite_lru_descarta_sessao_mais_antiga():
    registro = RegistroSessoes(OrquestradorSimulado, limite=1)
    primeira, segunda = str(uuid4()), str(uuid4())

    with registro.usar(primeira) as original:
        pass
    with registro.usar(segunda):
        pass
    with registro.usar(primeira) as recriada:
        assert recriada is not original
    assert registro.tamanho() == 1
