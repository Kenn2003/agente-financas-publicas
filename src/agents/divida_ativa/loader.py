from pathlib import Path
from functools import lru_cache

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[3]

CSV_PATH = PROJECT_ROOT / "relatorio_dívida_ativa.csv"
RESUMO_ANUAL_PATH = (
    PROJECT_ROOT / "data" / "ready" / "divida_ativa_resumo_anual.csv"
)


@lru_cache(maxsize=1)
def carregar_resumo_anual_divida_ativa() -> pd.DataFrame:
    """Carrega somente totais anuais agregados, seguros para o assistente público."""
    if not RESUMO_ANUAL_PATH.is_file():
        raise FileNotFoundError(
            "Resumo anual agregado de dívida ativa não encontrado: "
            f"{RESUMO_ANUAL_PATH}"
        )

    dados = pd.read_csv(RESUMO_ANUAL_PATH)
    colunas = {"ano_inscricao", "registros", "valor_total"}
    faltantes = sorted(colunas.difference(dados.columns))
    if faltantes:
        raise ValueError(
            "Resumo anual de dívida ativa sem colunas obrigatórias: "
            + ", ".join(faltantes)
        )

    dados = dados[["ano_inscricao", "registros", "valor_total"]].copy()
    dados["ano_inscricao"] = pd.to_numeric(
        dados["ano_inscricao"], errors="coerce"
    )
    dados["registros"] = pd.to_numeric(dados["registros"], errors="coerce")
    dados["valor_total"] = pd.to_numeric(
        dados["valor_total"], errors="coerce"
    )
    if dados.isna().any().any():
        raise ValueError("Resumo anual de dívida ativa contém valores inválidos.")
    if dados["ano_inscricao"].duplicated().any():
        raise ValueError("Resumo anual contém mais de uma linha por exercício.")

    dados["ano_inscricao"] = dados["ano_inscricao"].astype(int)
    dados["registros"] = dados["registros"].astype(int)
    if (dados["registros"] < 0).any() or (dados["valor_total"] < 0).any():
        raise ValueError("Resumo anual de dívida ativa contém totais negativos.")
    return dados.sort_values("ano_inscricao").reset_index(drop=True)


@lru_cache(maxsize=1)
def carregar_divida_ativa() -> pd.DataFrame:

    if not CSV_PATH.exists():
        raise FileNotFoundError(
            f"Base de dívida ativa não encontrada: {CSV_PATH}"
        )

    df = pd.read_csv(
        CSV_PATH,
        sep=";",
        encoding="utf-8-sig",
        usecols=[
            "Valor Total da Dívida",
            "Data da Inscrição"
        ]
    )

    df["valor_divida"] = pd.to_numeric(
        df["Valor Total da Dívida"]
        .astype(str)
        .str.replace("R$", "", regex=False)
        .str.strip()
        .str.replace(".", "", regex=False)
        .str.replace(",", ".", regex=False),
        errors="coerce"
    )

    df["data_inscricao"] = pd.to_datetime(
        df["Data da Inscrição"],
        dayfirst=True,
        errors="coerce"
    )

    df["ano"] = df["data_inscricao"].dt.year
    df["mes"] = df["data_inscricao"].dt.month

    return df[
        [
            "valor_divida",
            "data_inscricao",
            "ano",
            "mes"
        ]
    ].copy()
