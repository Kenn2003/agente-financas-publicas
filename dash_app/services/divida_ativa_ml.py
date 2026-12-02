"""Demonstração sintética de dívida ativa, sem ler dados de contribuintes."""
from datetime import date
import math

import numpy as np
import pandas as pd


DATA_REFERENCIA = date(2026, 10, 1)


def informacoes_modelos():
    """Descreve a fórmula educativa, sem carregar modelos treinados em dados reais."""
    return {
        "data_referencia": DATA_REFERENCIA,
        "features": ["log_valor_divida", "idade_divida_dias"],
        "aviso": (
            "Fórmulas ilustrativas com alvos sintéticos; não representam "
            "inadimplência nem recuperação observadas."
        ),
    }


def diagnosticos_modelos():
    """Não há métricas de validação: o serviço web não carrega artefatos treinados."""
    return None


def _entrada(valor_divida, data_inscricao):
    try:
        texto_valor = str(valor_divida).strip()
        if "," in texto_valor:
            texto_valor = texto_valor.replace(".", "").replace(",", ".")
        valor = float(texto_valor)
    except (TypeError, ValueError, OverflowError):
        raise ValueError("Informe um valor hipotético válido.") from None
    if not math.isfinite(valor) or valor < 0:
        raise ValueError("Informe um valor hipotético não negativo.")

    try:
        inscricao = pd.Timestamp(data_inscricao).date()
    except (TypeError, ValueError, OverflowError):
        raise ValueError("Informe uma data hipotética válida.") from None
    if inscricao > DATA_REFERENCIA:
        raise ValueError("A data não pode ser posterior à referência fixa da demonstração.")

    idade_dias = max(0, (DATA_REFERENCIA - inscricao).days)
    log_valor = math.log1p(valor)
    return valor, inscricao, idade_dias, log_valor


def simular(valor_divida, data_inscricao):
    """Calcula scores reproduzíveis a partir de uma entrada hipotética somente."""
    valor, inscricao, idade_dias, log_valor = _entrada(
        valor_divida, data_inscricao
    )
    logit_sintetico = -3.8 + 0.35 * log_valor + 0.35 * (idade_dias / 365)
    score_inadimplencia = 1 / (1 + math.exp(-logit_sintetico))
    score_recuperabilidade = (
        0.65 * math.exp(-(idade_dias / 365) / 3)
        + 0.35 * math.exp(-log_valor / 5)
    )
    return {
        "score_inadimplencia_sintetico": score_inadimplencia,
        "score_recuperabilidade_sintetico": score_recuperabilidade,
        "valor_hipotetico": valor,
        "data_hipotetica": inscricao,
        "idade_dias": idade_dias,
        "data_referencia": DATA_REFERENCIA,
    }


def curvas_sensibilidade(valor_divida, data_inscricao, pontos=25):
    """Varia uma entrada de cada vez; não abre base ou artefato de dívida ativa."""
    valor, inscricao, idade_dias, _ = _entrada(valor_divida, data_inscricao)
    valores = np.geomspace(max(0.01, valor / 4), max(0.04, valor * 4), pontos)
    idades = np.linspace(max(0, idade_dias - 730), min(idade_dias + 730, 36500), pontos).round().astype(int)

    scores_valor = [
        simular(float(quantia), inscricao)
        for quantia in valores
    ]
    datas_idade = [
        DATA_REFERENCIA - pd.Timedelta(days=int(dias))
        for dias in idades
    ]
    scores_idade = [
        simular(valor, data_ponto)
        for data_ponto in datas_idade
    ]
    return {
        "valor": {
            "valores": [float(item) for item in valores],
            "modelos": {
                "formula_sintetica": [
                    item["score_inadimplencia_sintetico"] for item in scores_valor
                ]
            },
            "recuperabilidade": {
                "score_sintetico": [
                    item["score_recuperabilidade_sintetico"] for item in scores_valor
                ]
            },
        },
        "idade": {
            "idades": [int(item) for item in idades],
            "modelos": {
                "formula_sintetica": [
                    item["score_inadimplencia_sintetico"] for item in scores_idade
                ]
            },
            "recuperabilidade": {
                "score_sintetico": [
                    item["score_recuperabilidade_sintetico"] for item in scores_idade
                ]
            },
        },
    }
