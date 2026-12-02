import dash

from dash_app.app import app
from dash_app.components.guia import PASSOS_GUIA


def test_acesso_demo_exibe_credencial_remove_pulo_e_carrega_favicon():
    app._setup_server()
    client = app.server.test_client()

    pagina = client.get("/")
    layout = client.get("/_dash-layout")
    icone = client.get("/assets/favicon.ico")

    assert pagina.status_code == 200
    assert layout.status_code == 200
    assert icone.status_code == 200
    assert 'href="/assets/favicon.ico"' in pagina.get_data(as_text=True)

    conteudo_layout = layout.get_data(as_text=True)
    assert "BIINAR" in conteudo_layout
    assert "access-skip-intro" not in conteudo_layout
    assert "demo-register-feedback" in conteudo_layout
    assert "demo-recovery-feedback" in conteudo_layout


def test_guia_da_divida_ativa_aponta_para_alvos_existentes():
    app._setup_server()
    pagina = dash.page_registry["pages.divida_ativa"]["layout"]()
    ids = set()

    def visitar(componente):
        identificador = getattr(componente, "id", None)
        if identificador:
            ids.add(identificador)
        filhos = getattr(componente, "children", None)
        if isinstance(filhos, (list, tuple)):
            for filho in filhos:
                visitar(filho)
        elif filhos is not None and not isinstance(filhos, (str, int, float)):
            visitar(filhos)

    visitar(pagina)
    passos = [
        passo for passo in PASSOS_GUIA
        if passo["pagina"] == "/divida-ativa" and passo["alvo"]
    ]

    assert len(passos) == 2
    assert all(passo["alvo"] in ids for passo in passos)
    assert "div-kpis" not in ids
    assert "div-mensal" not in ids
    assert "div-faixas" not in ids
    assert "guide-divida-simulador" in ids
    assert "guide-divida-curvas" in ids


def test_tela_divida_ativa_exibe_apenas_simulador_funcional():
    app._setup_server()
    pagina = dash.page_registry["pages.divida_ativa"]["layout"]()
    ids = set()
    textos = []

    def visitar(componente):
        identificador = getattr(componente, "id", None)
        if identificador:
            ids.add(identificador)
        filhos = getattr(componente, "children", None)
        if isinstance(filhos, (list, tuple)):
            for filho in filhos:
                visitar(filho)
        elif filhos is not None and not isinstance(filhos, (str, int, float)):
            visitar(filhos)
        elif isinstance(filhos, str):
            textos.append(filhos)

    visitar(pagina)

    assert "div-ml-valor" in ids
    assert "div-ml-data" in ids
    assert "div-ml-executar" in ids
    assert "div-ml-sensibilidade-valor" in ids
    assert "div-ml-sensibilidade-idade" in ids
    assert not {"div-kpis", "div-mensal", "div-faixas"} & ids
    assert not any("Não publicado" in texto for texto in textos)
