
import json

import pandas as pd
import pytest

from src.agents.contratos import auditoria as ac


def registro(**alteracoes):

    dados = {
        "id": "100-c",
        "chave_contrato": "100.2024.3500",
        "ano": 2024,
        "orgao_id": 3500,
        "tipo": "Contrato",
        "valor": 100000.0,
        "data_firmatura": "2024-01-10",
        "inicio_vigencia": "2024-01-10",
        "fim_vigencia": "2024-12-31",
        "data_publicacao": "2024-01-15",
        "fiscal_contrato": "FISCAL TESTE",
        "licitacao": 100.0
    }

    dados.update(alteracoes)

    return dados


def aditivo(**alteracoes):

    dados = registro(
        id="200-a",
        tipo="Aditivo",
        valor=None,
        data_firmatura="2024-06-01",
        inicio_vigencia="2024-06-01",
        fim_vigencia="2025-06-01",
        data_publicacao="2024-06-05",
        licitacao=None
    )

    dados.update(alteracoes)

    return dados


def executar(*registros, **kwargs):

    parametros = {
        "ano": 2024,
        "df": pd.DataFrame(registros)
    }

    parametros.update(kwargs)

    return ac.executar_auditoria_contratos(
        **parametros
    )


def regras(resultado):

    return resultado["alertas_por_regra"]


# ==============================================
# 1. INTEGRIDADE CADASTRAL
# ==============================================

def test_versao():

    assert ac.VERSAO == "1.0.0"


def test_contrato_regular():

    r = executar(registro())

    assert r["status"] == "ok"
    assert r["total_alertas"] == 0


def test_id_duplicado():

    r = executar(
        registro(),
        registro(
            chave_contrato="101.2024.3500"
        )
    )

    assert regras(r)["CTR-C01"] == 2


def test_evento_orfao():

    r = executar(aditivo())

    assert regras(r)["CTR-C02"] == 1


def test_chave_original_duplicada():

    r = executar(
        registro(),
        registro(id="101-c")
    )

    assert regras(r)["CTR-C03"] == 2


@pytest.mark.parametrize(
    "campo",
    ["id", "chave_contrato", "orgao_id"]
)
def test_identificador_ausente(campo):

    r = executar(
        registro(**{campo: None})
    )

    assert regras(r)["CTR-C04"] == 1


def test_tipo_desconhecido():

    r = executar(
        registro(tipo="Desconhecido")
    )

    assert regras(r)["CTR-C05"] == 1


def test_tipo_ausente():

    r = executar(
        registro(tipo=None)
    )

    assert regras(r)["CTR-C05"] == 1


def test_chave_compartilhada_legitima():

    r = executar(registro(), aditivo())

    assert r["total_alertas"] == 0


# ==============================================
# 2. CONSISTENCIA TEMPORAL
# ==============================================

def test_fim_anterior_inicio():

    r = executar(
        registro(
            fim_vigencia="2024-01-01"
        )
    )

    assert regras(r)["CTR-T01"] == 1


def test_data_invalida():

    r = executar(
        registro(
            data_firmatura="data invalida"
        )
    )

    assert regras(r)["CTR-T02"] == 1


def test_vigencia_atipica():

    r = executar(
        registro(
            fim_vigencia="2199-12-31"
        )
    )

    assert regras(r)["CTR-T02"] == 1


def test_aditivo_anterior_contrato():

    r = executar(
        registro(),
        aditivo(
            data_firmatura="2024-01-05"
        )
    )

    assert regras(r)["CTR-T03"] == 1


def test_publicacao_anterior_assinatura():

    r = executar(
        registro(
            data_publicacao="2024-01-05"
        )
    )

    assert regras(r)["CTR-T04"] == 1


def test_inicio_anterior_assinatura():

    r = executar(
        registro(
            inicio_vigencia="2024-01-01"
        )
    )

    assert r["total_alertas"] == 0

    assert r["indicadores"]["CTR-I01"][
        "inicio_anterior_assinatura_contratos"
    ] == 1


def test_movimentacao_interanual():

    r = executar(
        registro(),
        aditivo(
            data_firmatura="2025-01-01",
            inicio_vigencia="2025-01-01",
            fim_vigencia="2025-12-31",
            data_publicacao="2025-01-05"
        )
    )

    assert r["total_alertas"] == 0

    assert r["indicadores"]["CTR-I01"][
        "registros_interanuais"
    ] == 1


def test_vinculo_entre_exercicios():

    r = executar(
        registro(ano=2023),
        aditivo(ano=2024)
    )

    assert "CTR-C02" not in regras(r)


# ==============================================
# 3. REGRESSAO DOS CASOS REAIS
# ==============================================

@pytest.mark.parametrize(
    "ano,chave,id_evento,assinatura,original",
    [
        (
            2022,
            "059.2022.3500",
            "1611-a",
            "2022-02-25",
            "2022-05-27"
        ),
        (
            2024,
            "38.2024.3200",
            "1995-a",
            "2024-02-13",
            "2024-02-22"
        ),
        (
            2025,
            "11.2025.1201",
            "2116-a",
            "2025-01-06",
            "2025-06-02"
        )
    ]
)
def test_regressao_eventos_reais(
    ano,
    chave,
    id_evento,
    assinatura,
    original
):

    r = executar(
        registro(
            ano=ano,
            chave_contrato=chave,
            data_firmatura=original,
            inicio_vigencia=original,
            fim_vigencia=f"{ano + 1}-12-31",
            data_publicacao=original
        ),
        aditivo(
            ano=ano,
            id=id_evento,
            chave_contrato=chave,
            data_firmatura=assinatura,
            inicio_vigencia=assinatura,
            fim_vigencia=f"{ano + 1}-12-31",
            data_publicacao=assinatura
        ),
        ano=ano
    )

    assert regras(r)["CTR-T03"] == 1

    alerta = r["ocorrencias"][0]

    assert alerta["chave"]["id"] == id_evento

    assert alerta["evidencia"][
        "assinatura_original"
    ] == original


# ==============================================
# 4. CONSISTENCIA FINANCEIRA
# ==============================================

def test_contrato_sem_valor():

    r = executar(
        registro(valor=None)
    )

    assert regras(r)["CTR-F01"] == 1


def test_contrato_valor_infinito():

    r = executar(
        registro(valor=float("inf"))
    )

    assert regras(r)["CTR-F01"] == 1


def test_valor_negativo():

    r = executar(
        registro(valor=-1000.0)
    )

    assert regras(r)["CTR-F02"] == 1


def test_aditivo_sem_valor_legitimo():

    r = executar(registro(), aditivo())

    assert "CTR-F01" not in regras(r)

    assert r["indicadores"]["CTR-I02"][
        "aditivos_sem_valor"
    ] == 1


def test_distrato_sem_valor():

    r = executar(
        registro(),
        aditivo(tipo="Distrato")
    )

    assert r["total_alertas"] == 0


def test_nao_somar_contratos_e_aditivos():

    r = executar(
        registro(valor=100000.0),
        aditivo(valor=30000.0)
    )

    indicadores = r["indicadores"]["CTR-I02"]

    assert indicadores[
        "valor_total_original"
    ] == 100000.0

    assert indicadores[
        "soma_valores_informados_aditivos"
    ] == 30000.0


# ==============================================
# 5. COMPLETUDE E GOVERNANCA
# ==============================================

def test_fiscal_ausente_indicador():

    r = executar(
        registro(fiscal_contrato=None)
    )

    assert r["total_alertas"] == 0

    assert r["indicadores"]["CTR-I03"][
        "contratos_sem_fiscal_informado"
    ] == 1


def test_licitacao_ausente_indicador():

    r = executar(
        registro(licitacao=None)
    )

    assert r["total_alertas"] == 0

    assert r["indicadores"]["CTR-I04"][
        "contratos_sem_referencia_licitacao"
    ] == 1


def test_protecao_dados_pessoais():

    r = executar(
        registro(
            valor=None,
            fiscal_contrato="IDENTIFICADOR_PRIVADO",
            contratados="DADO_PRIVADO",
            objeto="TEXTO_PRIVADO"
        )
    )

    texto = json.dumps(r, ensure_ascii=False)

    assert "IDENTIFICADOR_PRIVADO" not in texto
    assert "DADO_PRIVADO" not in texto
    assert "TEXTO_PRIVADO" not in texto


def test_rastreabilidade():

    r = executar(
        registro(valor=None)
    )

    alerta = r["ocorrencias"][0]

    assert alerta["fonte"] == ac.FONTE
    assert alerta["versao_regra"] == ac.VERSAO
    assert alerta["validacao_contabil"] == "pendente"


# ==============================================
# 6. CONTRATO DE SAIDA
# ==============================================

def test_filtro_ano():

    r = executar(
        registro(),
        registro(
            ano=2025,
            id="101-c",
            chave_contrato="101.2025.3500"
        )
    )

    assert r["registros_analisados"] == 1


def test_sem_dados():

    r = executar(
        registro(ano=2025)
    )

    assert r["status"] == "sem_dados"
    assert r["total_alertas"] == 0


def test_limite_ocorrencias():

    r = executar(
        registro(
            valor=None,
            fim_vigencia="2199-12-31"
        ),
        limite=1
    )

    assert r["total_alertas"] == 2
    assert len(r["ocorrencias"]) == 1
    assert r["resultados_limitados"] is True


def test_alertas_sobrepostos():

    r = executar(
        registro(
            valor=None,
            fim_vigencia="2199-12-31"
        )
    )

    assert r["total_alertas"] == 2

    assert r["total_registros_com_alerta"] == 1


@pytest.mark.parametrize(
    "limite",
    [0, -1, 1.5, True, "10"]
)
def test_limite_invalido(limite):

    with pytest.raises(ValueError):

        executar(
            registro(),
            limite=limite
        )


def test_prioridade_alertas():

    r = executar(
        registro(
            valor=None,
            fim_vigencia="2199-12-31"
        )
    )

    assert r["ocorrencias"][0][
        "prioridade"
    ] == "alta"


def test_serializacao_json():

    r = executar(
        registro(valor=None)
    )

    json.dumps(r, allow_nan=False)


def test_preservacao_base_original():

    df = pd.DataFrame([
        registro(),
        aditivo()
    ])

    original = df.copy(deep=True)

    ac.executar_auditoria_contratos(
        ano=2024,
        df=df
    )

    pd.testing.assert_frame_equal(
        df,
        original
    )


# ==============================================
# 7. INTEGRACAO DA FERRAMENTA
# ==============================================

def test_wrapper_auditoria(monkeypatch):

    def auditoria_simulada(ano, limite):

        return {
            "ano": ano,
            "limite": limite,
            "status": "ok"
        }

    monkeypatch.setattr(
        ac,
        "executar_auditoria_contratos",
        auditoria_simulada
    )

    r = ac.auditar_contratos(
        ano=2024,
        limite=10
    )

    assert r["ano"] == 2024
    assert r["limite"] == 10


def test_ferramenta_registrada():

    from src.agents.contratos.agent import (
        FERRAMENTAS
    )

    nomes = [
        ferramenta.__name__
        for ferramenta in FERRAMENTAS
    ]

    assert nomes.count("auditar_contratos") == 1
