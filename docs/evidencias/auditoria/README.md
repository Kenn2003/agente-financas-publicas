# Agentes — Evolução pós-Sprint 05

Sistema de Inteligência Tributária | Sprint 06 | Versão preliminar — 28/11/2026

Este documento registra as implementações posteriores à Sprint 05, com foco nas auditorias determinísticas, integração com a interface, governança e tolerância a falhas. Não substitui o README principal.

## 1. Arquitetura

```mermaid
flowchart TD
    UI[Interface] --> O[Orquestrador]
    UI --> A[Auditoria determinística]
    O --> R[Roteamento com fallback]
    R --> E[Cinco especialistas Gemini]
    E --> F[34 ferramentas nativas]
    F --> D[Bases municipais]
    O --> A
    A --> D
```

As auditorias podem ser consumidas diretamente pela interface, sem requisições a modelos de linguagem. Os especialistas preservam o function calling nativo do Gemini. O orquestrador concentra roteamento, classificação de exceções, contexto, telemetria e controle de tentativas.

## 2. Pontos de integração

Caminhos relativos à raiz do repositório:

| Domínio | Módulo | Função |
|---|---|---|
| Receitas | `src/agents/receitas/auditoria.py` | `auditar_receitas` |
| Despesas | Módulos de auditoria de despesas | `auditar_despesas_atuais`, `auditar_historico` |
| Contratos | `src/agents/contratos/auditoria.py` | `executar_auditoria_contratos` |
| Licitações | `src/agents/licitacoes/auditoria.py` | `executar_auditoria_licitacoes` |
| Dívida ativa | `src/agents/divida_ativa/auditoria.py` | `executar_auditoria_divida_ativa` |
| Integração | `src/agents/auditoria_geral.py` | `executar_auditoria_geral` |
| Consultas | `src/agents/orchestrador.py` | `Orquestrador.executar` |
| Contexto | `src/agents/contexto.py` | `ContextoOrquestrador` |
| Fallback | `src/llm/fallback.py` | `GerenciadorFallback` |

### 2.1 Contratos

Análise de consistência temporal e documental dos registros contratuais, incluindo vigências e aditivos. O exercício segue o ano original informado na base.

```python
from src.agents.contratos.auditoria import executar_auditoria_contratos

resultado = executar_auditoria_contratos(ano=2024, limite=100)
```

### 2.2 Licitações

Análise de consistência de valores estimados e homologados e de relações temporais. Valores atípicos demandam verificação documental; simulações de impacto não alteram a base nem constituem correções oficiais.

```python
from src.agents.licitacoes.auditoria import executar_auditoria_licitacoes

resultado = executar_auditoria_licitacoes(ano=2024, limite=100)
```

### 2.3 Dívida ativa

Verificação de valores inválidos, negativos e datas inválidas. Coincidências de valor e data não comprovam duplicidade, especialmente na ausência de identificador individual confiável.

```python
from src.agents.divida_ativa.auditoria import executar_auditoria_divida_ativa

resultado = executar_auditoria_divida_ativa(ano=None, limite=100)
```

`ano=None` utiliza a base disponível sem filtro anual. A ausência de registros em determinado exercício deve ser distinguida da ausência de alertas.

### 2.4 Receitas e despesas

Receitas: reconciliação entre níveis hierárquicos, prevenção de dupla contagem e comparação de períodos equivalentes.

Despesas: auditoria de empenhos, liquidações e pagamentos, com distinção entre bases atuais e históricas e análise de movimentos interanuais. Os indicadores derivados não equivalem a saldos contábeis oficiais de restos a pagar.

### 2.5 Auditoria integrada

```python
from src.agents.auditoria_geral import executar_auditoria_geral

resultado = executar_auditoria_geral(
    ano=2024,
    dominios=["contratos", "licitacoes", "divida_ativa"],
    limite=100,
)
```

Omitir `dominios` executa a auditoria geral dos cinco domínios. A auditoria de despesas compreende duas rotinas, totalizando seis rotinas na execução geral.

Campos da resposta integrada úteis à interface:

| Campo | Utilização |
|---|---|
| `status` | Situação da execução |
| `resumo_dominios` | Indicadores por domínio |
| `resultados` | Resultados detalhados |
| `total_alertas` | Total de alertas |
| `alertas_por_regra` | Distribuição por regra |
| `ocorrencias` | Ocorrências apresentadas |
| `rotinas_executadas` | Quantidade de rotinas executadas |
| `rotinas_com_falha` | Quantidade de rotinas com falha |
| `falhas` | Informações sobre falhas |
| `governanca` | Restrições de utilização |
| `dependencia_llm` | Independência de modelos de linguagem |

O limite de apresentação não deve ser confundido com o total de alertas. Uma ocorrência pode acionar mais de uma regra. Para a interface, recomenda-se consumir os dicionários retornados pelas funções, sem interpretar texto gerado por LLM.

## 3. Resultados experimentais de referência

Resultados de execuções anteriores, não de uma nova regressão desta versão:

| Domínio | Recorte | Registros | Alertas |
|---|---|---:|---:|
| Contratos | 2024 | 934 | 4 |
| Licitações | 2024 | 1.353 | 10 |
| Dívida ativa | Base disponível | 38.596 | 0 |

Auditoria geral de 2024: seis rotinas, zero falhas de execução e 4.005 alertas, distribuídos em despesas (3.990), licitações (10), contratos (4) e receitas (1). A dívida ativa não apresentou dados para esse exercício na execução de referência.

## 4. Orquestração e fallback

```python
from src.agents.orchestrador import Orquestrador

orq = Orquestrador()
resultado = orq.executar("auditoria geral 2024")
```

O comando acima segue a rota determinística, sem LLM. Consultas em linguagem natural utilizam roteamento e especialistas.

### Implementado

- Fallback entre provedores no roteamento, conforme configuração disponível.
- Classificação centralizada de exceções dos especialistas.
- Controle centralizado de tentativas e restauração do histórico em caso de falha.
- Registro de métricas, chamadas e retornos observados no histórico nativo.
- Degradação controlada e preservação da auditoria determinística.
- Fallback externo dos especialistas por ferramentas compatíveis, condicionado à variável `SPECIALIST_EXTERNAL_FALLBACK_ENABLED=true` e à confirmação de que nenhuma ferramenta ou evidência foi executada na tentativa Gemini com falha.
- Até uma nova tentativa Gemini, controlada por `GEMINI_MAX_RETRIES` (valor padrão: `1`). O fallback externo só é considerado para falhas recuperáveis e telemetria/histórico restaurados.

### Validação de 28/11/2026

| Indicador | Resultado |
|---|---|
| Gemini no roteamento | Duas falhas simuladas |
| Groq (`openai/gpt-oss-120b`) | Sucesso real em 3,9622 s |
| Tokens do Groq | 1.727 |
| Especialista selecionado | Contratos |
| Execução do especialista | Falha real `ServerError`, classificada como `ProvedorIndisponivel` |
| Tempo do especialista | 1.199,8039 s |
| Tempo total | 1.204,8859 s |
| Restauração do histórico | Registrada como bem-sucedida |
| Chamadas de ferramentas observadas | 0 |
| Status final | `erro_execucao` |

O fallback do roteamento foi aprovado; a integração conversacional completa não foi aprovada neste teste. A causa da latência excessiva não foi determinada. A telemetria baseada em histórico não garante observação integral de chamadas interrompidas.

### Validação integrada de 30/11/2026

O registro `docs/evidencias/auditoria/60F_consolidacao_regressao_final.txt` reúne cinco consultas experimentais, uma por especialista. As cinco respostas foram concluídas após fallback para Groq em 30,1121 s acumulados (6,0224 s em média). A validação manual reportou 12/12 indicadores monetários e 23/23 indicadores não monetários corretos, mas também uma ocorrência temporal identificada como alucinação. A amostra é pequena, não compara provedores sob condições controladas e não equivale a uma avaliação de qualidade ou certificação. O próprio relatório registra ressalvas semânticas, contagem incompleta de tokens e ausência de conciliação contábil oficial.

### Configuração proposta para a próxima revisão

```dotenv
GEMINI_MODEL=gemini-3.6-flash
GEMINI_FALLBACK_MODEL=gemini-3.1-flash-lite
```

O código lê `GEMINI_MODEL` e, quando `GEMINI_MODEL_FALLBACK_ENABLED=true`, considera `GEMINI_FALLBACK_MODEL` como modelo alternativo. A disponibilidade dos identificadores depende da API e da conta utilizada.

No roteamento, o fluxo usa os provedores habilitados na configuração. Nos especialistas, pode usar Gemini principal → modelo Gemini alternativo (se habilitado) → provedor compatível (se o fallback externo estiver habilitado). A alternância respeita a classificação de exceções, a restauração do histórico e as restrições de governança. Não repetir operações quando houver ferramentas já observadas ou telemetria insuficiente. Quotas compartilhadas podem impedir a recuperação.

O fallback externo dos especialistas está implementado para Groq e OpenRouter, mas fica desativado por padrão e depende de credenciais/configuração. Ele só deve prosseguir quando a falha for recuperável, o histórico puder ser restaurado e não houver chamada de ferramenta ou evidência observada; não contorna bloqueios de governança. A duração de chamadas interrompidas pode continuar alta, e o uso de fallback não garante resposta correta.

## 5. Governança

- Alertas são indícios para análise, não comprovação de fraude, irregularidade ou prejuízo.
- Validação contábil e documental permanece necessária.
- Cobrança tributária individualizada não autorizada.
- Revisão humana obrigatória e situação cadastral oficial não verificada.
- Indicadores territoriais não comprovam elegibilidade individual ao IPTU Social.

## 6. Pendências e limites da entrega

- Avaliação controlada com amostras maiores e métricas de latência/qualidade comparáveis.
- Confirmar cobertura e precisão da telemetria em falhas e tentativas interrompidas.
- Rever limites de tempo efetivos dos especialistas e custo/quotas dos provedores.
- Regressão global da aplicação após a integração do fallback externo.

A versão preliminar destina-se à integração acadêmica, não à operação tributária em produção. As evidências experimentais anteriores não constituem certificação da versão atual.
