# Agentes — Evolução pós-Sprint 05

Sistema de Inteligência Tributária | Sprint 06 | Versão de entrega acadêmica — 30/11/2026

Este documento registra as implementações posteriores à Sprint 05, com foco nas auditorias determinísticas, integração com a interface, governança e tolerância a falhas. Não substitui o README principal.

## 1. Arquitetura

```mermaid
flowchart TD
    UI[Interface] --> O[Orquestrador]
    UI --> A[Auditoria determinística]
    O --> R[Roteamento com fallback]
    R --> E[Cinco especialistas]
    E --> G[Gemini principal e alternativo]
    E --> X[Fallback externo Groq e OpenRouter]
    G --> F
    X --> F
    F[34 ferramentas]
    F --> D[Bases municipais]
    O --> A
    A --> D
```

As auditorias podem ser consumidas diretamente pela interface, sem requisições a modelos de linguagem. Os especialistas preservam o function calling nativo do Gemini e dispõem de execução externa com conversão das declarações das ferramentas para JSON Schema. O orquestrador concentra roteamento, classificação de exceções, contexto, telemetria e controle de tentativas.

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

### Validação integrada e configuração de entrega — 30/11/2026

```dotenv
LLM_PROVIDER_ORDER=gemini,groq,openrouter,deepseek
LLM_GEMINI_ENABLED=true
LLM_GROQ_ENABLED=true
LLM_OPENROUTER_ENABLED=true
LLM_DEEPSEEK_ENABLED=false
GEMINI_MODEL=gemini-3.6-flash
GEMINI_FALLBACK_MODEL=gemini-3.1-flash-lite
GEMINI_MODEL_FALLBACK_ENABLED=true
SPECIALIST_EXTERNAL_FALLBACK_ENABLED=true
```

Configuração sem credenciais. As chaves devem permanecer no `.env` local, fora do Git. Groq utiliza `openai/gpt-oss-120b`; OpenRouter foi testado com `nvidia/nemotron-3.5-lightning:free`. A disponibilidade depende das contas, quotas e APIs.

O roteamento utiliza a ordem de provedores habilitados. Os especialistas utilizam Gemini, alternância de modelo quando permitida pela política de exceções e fallback externo prioritariamente para Groq, seguido de OpenRouter quando elegível. A troca não é incondicional: exige histórico restaurado, telemetria disponível e ausência de chamadas ou evidências observadas na tentativa malsucedida. No ciclo externo, a execução de ferramentas impede nova tentativa automática em outro provedor após falha. As declarações das 34 ferramentas foram convertidas para JSON Schema e os argumentos são validados antes da execução.

### Regressão integrada final (60A–60F)

Cinco consultas reais, uma por domínio, sem simulação de falhas:

| Domínio | Tempo (s) | Ferramenta | Status |
|---|---:|---|---|
| Receitas | 5,4507 | `consultar_receitas` | `ok` |
| Despesas | 11,0766 | `consultar_execucao_atual` | `ok` |
| Licitações | 4,0926 | `resumir_licitacoes` | `ok` |
| Contratos | 4,9889 | `resumir_contratos` | `ok` |
| Dívida ativa | 4,5033 | `resumo_divida_ativa` | `ok` |

Tempo total: 30,1121 s; média: 6,0224 s. Cinco consultas concluídas, dez recuperações de falhas reais do Gemini (cinco no roteamento e cinco nos especialistas), cinco ferramentas executadas com sucesso e cinco evidências finais. A conferência manual identificou 12/12 valores monetários e 23/23 indicadores quantitativos e datas corretos em relação aos retornos das ferramentas. Não houve falhas finais nem erros de telemetria registrados. Isso não equivale a validação contábil independente ou garantia de ausência de alucinações.

O benchmark 59G anterior concluiu 3/25 consultas; a regressão final concluiu 5/5. As amostras e condições são diferentes, portanto não permitem inferência causal ou estimativa de disponibilidade em produção. OpenRouter foi validado isoladamente em receitas (59G64), não em todos os domínios nem na cadeia integrada final.

### Consumo pela interface


O código lê `GEMINI_MODEL` e, quando `GEMINI_MODEL_FALLBACK_ENABLED=true`, considera `GEMINI_FALLBACK_MODEL` como modelo alternativo. A disponibilidade dos identificadores depende da API e da conta utilizada. No roteamento, provedores são usados conforme habilitação e ordem configuradas. Nos especialistas, o fallback depende da restauração do histórico, telemetria suficiente, classificação de erro recuperável e preservação das restrições de governança. Não deve repetir operações quando já houver ferramentas/evidências cuja execução não possa ser restaurada com segurança. Quotas compartilhadas e chamadas interrompidas ainda podem impedir ou atrasar a recuperação.

O fallback externo está condicionado a `SPECIALIST_EXTERNAL_FALLBACK_ENABLED=true` e credenciais/modelos válidos. A alternância entre provedores não garante resposta correta. A interface recebe campos como `status`, `resposta`, `agentes_acionados`, `evidencias`, `governanca`, `falhas`, métricas e informação de fallback; deve distinguir falha de execução de resposta concluída e manter as ressalvas.

As cinco consultas integradas reportadas concluíram em 30,1121 s acumulados (6,0224 s em média); a conferência manual encontrou 12/12 indicadores monetários e 23/23 quantitativos/datas corretos em relação às ferramentas, mas o registro 60F também aponta uma ocorrência temporal identificada como alucinação. Outra documentação resume cinco domínios como status `ok` e não identificou alucinação monetária. As amostras são pequenas e não equivalem a validação contábil independente, comparação controlada de provedores ou certificação. A resposta de despesas sobre exercício em andamento e afirmações textuais parcialmente não sustentadas permanecem ressalvas a acompanhar. OpenRouter foi validado isoladamente em receitas; DeepSeek está desabilitado na configuração registrada.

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
- Integração da interface com os retornos determinísticos e estruturados ainda requer confirmação.
- Limites de requisições do Gemini persistem; a disponibilidade futura de todos os provedores é incerta.
- A contagem de tokens dos especialistas permanece incompleta; a telemetria não garante observação de chamadas interrompidas.
- A regressão final cobre cinco consultas, não todas as combinações das 34 ferramentas.
- A resposta de despesas afirmou incorretamente que o exercício de 2025 estava em andamento. Nos cinco domínios houve afirmações textuais não integralmente sustentadas pelas evidências. Não foram identificadas alucinações monetárias na amostra.
- A validação contábil, documental e jurídica independente permanece pendente.
- OpenRouter possui validação isolada em receitas; DeepSeek está desabilitado.

A versão destina-se à integração e demonstração acadêmica, não à operação tributária em produção. O fallback melhora a tolerância a falhas, mas não garante a veracidade de toda resposta gerada. As evidências experimentais não constituem certificação do sistema.
