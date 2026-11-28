from .auditoria_historica import auditar_historico
from .auditoria_atual import auditar_despesas_atuais


def auditar_empenhos(
    ano: int,
    orgao: int | None = None,
    limite: int = 100
) -> dict:
    """
    Audita despesas atuais entre 2022 e 2026,
    considerando movimentacoes anteriores ao
    exercicio consultado.

    Args:
        ano: Exercicio da movimentacao.
        orgao: Codigo do orgao de origem do empenho.
        limite: Quantidade maxima de alertas retornados.

    Returns:
        Alertas, indicadores financeiros e saldos
        interanuais estimados.
    """

    return auditar_despesas_atuais(
        ano=ano,
        orgao=orgao,
        limite=limite
    )


def auditar_empenhos_historicos(
    ano: int,
    codigo_unidade: int | None = None,
    limite: int = 100
) -> dict:
    """
    Audita a base historica de despesas publicas.

    Args:
        ano: Exercicio de referencia do empenho.
        codigo_unidade: Codigo da unidade orcamentaria.
        limite: Quantidade maxima de alertas retornados.

    Returns:
        Alertas de consistencia documental,
        temporal e financeira.
    """

    return auditar_historico(
        ano=ano,
        codigo_unidade=codigo_unidade,
        limite=limite
    )