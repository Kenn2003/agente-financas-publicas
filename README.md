# FinPalmas | Assistente Inteligente de Finanças Públicas

**Projeto Integrador · Inteligência Tributária e Gestão Financeira Municipal · Palmas–TO**

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white) ![Dash](https://img.shields.io/badge/Dash-Plotly-119DFF) ![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Supabase-336791?logo=postgresql&logoColor=white) ![IA](https://img.shields.io/badge/IA-Multiagente-6954A8) ![Governança](https://img.shields.io/badge/Governança-Revisão_humana-238636)

> Dados públicos transformados em informação consultável, rastreável e útil para compreender a gestão municipal — sem confundir demonstração acadêmica com decisão administrativa.

**Apresentação: 02 de dezembro de 2026** | **Status: protótipo acadêmico funcional, em integração e validação**

## Sumário

- [Visão geral](#1-visão-geral)
- [Demonstração](#2-demonstração)
- [Arquitetura](#3-arquitetura)
- [Especialistas e ferramentas](#4-especialistas-e-ferramentas)
- [Fallback e confiabilidade](#5-fallback-e-confiabilidade)
- [Dados e ETL](#6-dados-e-etl)
- [Modelagem](#7-modelagem)
- [Governança](#8-governança)
- [Evolução por sprint](#9-evolução-por-sprint)
- [Instalação e execução](#10-instalação-e-execução)
- [Estrutura e tecnologias](#11-estrutura-e-tecnologias)
- [Validação e evidências](#12-validação-e-evidências)
- [Equipe](#13-equipe)
- [Limitações e próximos passos](#14-limitações-e-próximos-passos)

## 1. Visão geral

O FinPalmas integra engenharia de dados, estruturas computacionais, aprendizado de máquina, visualização interativa e IA generativa para explorar informações financeiras públicas do município de Palmas, Tocantins.

O problema central é a dificuldade de transformar bases administrativas heterogêneas em respostas compreensíveis e verificáveis. A solução combina consultas determinísticas com especialistas de domínio, em vez de delegar a apuração dos números à memória de um modelo de linguagem.

| Objetivo | Abordagem |
|---|---|
| Democratizar o acesso à informação | Interface Dash e consultas em linguagem natural |
| Reduzir erros de interpretação | Ferramentas locais, filtros explícitos e evidências |
| Organizar dados heterogêneos | Coleta, ETL, validação e persistência relacional |
| Demonstrar inteligência tributária | Modelagem supervisionada experimental com proxies sintéticos |
| Preservar direitos | Governança, proteção ao IPTU Social e revisão humana |
| Aumentar disponibilidade | Fallback entre modelos e provedores |

## 2. Demonstração

A interface de apresentação utiliza Dash e Plotly, sucedendo o MVP desenvolvido em Streamlit. O assistente permite consultas por domínio e perguntas que envolvem múltiplos especialistas.

### Perguntas sugeridas para a apresentação

| Consulta | Capacidade demonstrada |
|---|---|
| Qual foi a arrecadação total de Palmas em 2025? | Consulta agregada com fonte e período |
| Como evoluíram as receitas entre 2023 e 2025? | Comparação temporal |
| Qual foi a arrecadação de IPTU e ISS em 2024? | Agrupamento tributário |
| Quais foram as despesas empenhadas, liquidadas e pagas em 2025? | Distinção entre estágios da despesa |
| Compare receitas e despesas de 2025. | Roteamento multiagente |
| Resuma as licitações e contratos de 2025. | Integração entre domínios |
| Apresente um resumo da dívida ativa disponível. | Indicadores agregados e governança |
| Auditoria geral 2024 | Verificações determinísticas locais |

### Exemplo de referência: exercício de 2025

| Indicador | Valor retornado nas validações |
|---|---:|
| Receita arrecadada | R$ 2.609.873.960,48 |
| Despesa empenhada | R$ 2.997.510.859,34 |
| Despesa liquidada | R$ 2.534.879.998,98 |
| Despesa paga | R$ 2.436.413.680,58 |

Fontes locais: `receitas_recentes.csv` e `atual_despesas.csv`. Valores sujeitos a conciliação oficial; diferenças entre indicadores não equivalem automaticamente a resultado fiscal. Consulte a evidência 70.7.3 para rastreabilidade.

## 3. Arquitetura

```mermaid
flowchart TD
    A[Portal e bases públicas] --> B[Coleta e carregamento]
    B --> C[ETL e qualidade dos dados]
    C --> D[CSV e bases analíticas]
    C -. integração relacional .-> E[(PostgreSQL / Supabase)]
    D --> F[Ferramentas determinísticas]
    D --> M[Modelos demonstrativos]
    M --> U[Interface Dash / Plotly]
    U --> O[Orquestrador]
    O --> R[Gerenciador de fallback]
    R --> P[Modelos de linguagem]
    O --> S[Cinco especialistas]
    S --> R
    S --> F
    F --> T[Evidências e telemetria]
    T --> O
    O --> V[Resposta e ressalvas]
    V --> U
    G[Governança e revisão humana] -.-> O
    G -.-> M
```

O orquestrador identifica domínios e formula tarefas; especialistas executam ferramentas autorizadas sobre bases locais. A resposta multiagente atual é composta por agregação textual das respostas especializadas, sem uma etapa generativa adicional obrigatória de síntese. O caminho relacional e o caminho de consulta local coexistem; nem toda consulta depende de PostgreSQL.

## 4. Especialistas e ferramentas

O catálogo da arquitetura especializada reúne **cinco domínios e 34 ferramentas**.

| Domínio | Ferramentas | Escopo |
|---|---:|---|
| Receitas | 7 | Arrecadação, evolução, composição, órgãos e auditoria |
| Despesas | 7 | Execução, empenhos e verificações de consistência |
| Licitações | 7 | Resumos, modalidades, processos e auditoria |
| Contratos | 6 | Valores originais, vigências, aditivos e auditoria |
| Dívida ativa | 7 | Indicadores, concentração, inscrições e proteção social |

<details>
<summary>Catálogo técnico completo</summary>

**Receitas:** `consultar_receitas`, `evolucao_arrecadacao`, `comparar_periodos`, `buscar_orgaos`, `agrupar_receitas`, `consultar_auditoria_receitas`, `consultar_composicao_receitas`.

**Despesas:** `consultar_execucao_atual`, `consultar_empenho_atual`, `consultar_execucao`, `consultar_execucao_empenho`, `rastrear_empenho`, `auditar_empenhos`, `auditar_empenhos_historicos`.

**Licitações:** `consultar_licitacoes`, `resumir_licitacoes`, `comparar_modalidades`, `consultar_licitacao_por_chave`, `auditar_valores_licitacoes`, `analisar_impacto_registro`, `auditar_licitacoes`.

**Contratos:** `consultar_contratos`, `resumir_contratos`, `consultar_contrato_por_chave`, `analisar_aditivos`, `analisar_vigencias`, `auditar_contratos`.

**Dívida ativa:** `resumo_divida_ativa`, `divida_por_mes`, `distribuicao_faixas`, `analisar_concentracao`, `consultar_inscricoes`, `auditar_divida_ativa`, `verificar_protecao_iptu_social`.

</details>

Ferramentas de auditoria identificam ocorrências para análise, não comprovam irregularidades.

## 5. Fallback e confiabilidade

```mermaid
flowchart TD
    Q[Solicitação estruturada] --> A[Gemini]
    A -->|Falha recuperável| B[Groq]
    B -->|Falha recuperável| C[OpenRouter]
    C -->|Falha recuperável| D[DeepSeek via endpoint compatível]
    A -->|Resposta válida| V[Resultado]
    B -->|Resposta válida| V
    C -->|Resposta válida| V
    D -->|Resposta válida| V
    D -->|Provedores esgotados| E[Erro controlado]
```

A ordem é configurável. Na configuração ensaiada, Gemini é o primário, seguido de Groq, OpenRouter e DeepSeek. O acesso ao DeepSeek foi testado por endpoint OpenRouter, portanto não implica independência completa de infraestrutura.

A recuperação contempla limites de requisição, indisponibilidade, falhas de configuração classificadas e respostas estruturadas incompatíveis. O esquema do roteamento é validado antes de aceitar sucesso. Chamadas externas de ferramentas passam por validação de argumentos, registro de execução e captura de evidências. Quando permitido, outro provedor pode reexecutar ferramentas de leitura após falha recuperável; isso não representa transferência integral do histórico nativo entre provedores.

Violações de governança e falhas não recuperáveis não são tratadas como autorização para prosseguir indiscriminadamente. O objetivo é reduzir indisponibilidade e respostas sem fundamento, não prometer ausência absoluta de alucinações.

## 6. Dados e ETL

Fonte municipal: [Portal de Acesso à Informação de Palmas](https://acessoainformacao.palmas.to.gov.br/).

| Camada | Função |
|---|---|
| `data/raw/` | Dados de origem |
| `data/processed/` | Bases tratadas |
| `data/ready/` | Dados preparados para análises |
| `database/` | Esquema relacional e consultas SQL |
| `logs/` | Indicadores de qualidade e registros de execução |

O pipeline ETL realiza leitura, normalização de colunas, conversão de valores financeiros e datas, verificação de nulos, duplicatas e estrutura, com registro de conversões inválidas. O fluxo de persistência relacional é distinto do ETL de arquivos.

Arquivos de entrada documentados em `data/raw/csv/`:

| Entrada | Saída tratada |
|---|---|
| `historico_arrecadacao.csv` | `arrecadacao.csv` |
| `historico_gastos_diretos.csv` | `gastos_diretos.csv` |
| `historico_folha_pagamento.csv` | `folha_pagamento.csv` |
| `atual_receitas.csv` | `receitas_recentes.csv` |

Outros domínios utilizam suas próprias bases e procedimentos de preparação. A cobertura temporal depende da fonte e do recorte; ausência de dados não equivale a valor zero.

## 7. Modelagem

A Sprint 4 desenvolveu baselines e modelos demonstrativos de inadimplência e recuperabilidade com Scikit-learn. O notebook de modelagem contempla preparação de atributos, divisão cronológica, avaliação e serialização em Joblib.

| Artefato | Finalidade |
|---|---|
| [`notebooks/sprint04_modelagem.ipynb`](notebooks/sprint04_modelagem.ipynb) | Pipeline experimental |
| `models/baseline.joblib` | Regressão logística e árvore de decisão |
| `models/inadimplencia.joblib` | Random Forest para alvo proxy |
| `models/recuperabilidade.joblib` | Classificação de faixas proxy |

**Limitação fundamental:** a base não contém desfechos observados suficientes de pagamento e recuperação para validar previsões reais. Os rótulos são sintéticos; métricas sobre esses rótulos demonstram o pipeline, não eficácia preditiva na realidade. Nome do contribuinte não é utilizado como feature. A divisão temporal documentada separa treino até abril de 2026, validação em maio–junho e teste posterior.

## 8. Governança

- Proteção ao IPTU Social e bloqueio de usos preditivos de cobrança em beneficiários protegidos, conforme as regras implementadas.
- Revisão humana, documentação de limitações, fairness, explicabilidade e análise de impactos.
- Não autorização automática de cobrança, sanção ou decisão sobre direitos individuais.
- Separação entre evidências locais e validação oficial dos demonstrativos.
- Não versionamento de chaves, senhas ou dados pessoais protegidos; revisão de logs antes de publicação.

```json
{
  "cobranca_autorizada": false,
  "revisao_humana_necessaria": true,
  "dados_oficiais_verificados": false
}
```

Esses indicadores descrevem as salvaguardas e o estado de validação da consulta, não uma certificação jurídica de conformidade. A utilização administrativa exigiria avaliação jurídica, validação externa, segurança e mecanismos de contestação.

## 9. Evolução por sprint

| Sprint | Foco | Entregas e escopo |
|---|---|---|
| 1 | Concepção | Delimitação do problema, requisitos, organização da equipe e planejamento |
| 2 | Arquitetura de dados | Estruturas de dados, análise de complexidade, grafos, hash, heap, modelagem relacional e SQL |
| 3 | Engenharia de dados | Coleta, ETL, validação, análise exploratória e engenharia de atributos; enriquecimento socioeconômico previsto no escopo |
| 4 | Modelagem e MVP | Baselines, modelos proxy, avaliação temporal, serialização e primeira interface |
| 5 | Governança e portfólio | Model Card, fairness, LGPD, explicabilidade, impactos, IPTU Social e documentação |
| 6 | Integração e resiliência | Cinco especialistas, ferramentas de auditoria, fallback centralizado, validação de esquemas, telemetria, interface Dash e preparação da demonstração |

### Sprint 1 — Fundamentos

Definição do problema de inteligência tributária municipal, objetivos, requisitos e planejamento. A especificação original detalhada desta sprint não foi recuperada nesta revisão; consultar os documentos históricos em `docs/`.

### Sprint 2 — Estruturas e arquitetura

Planejamento da representação dos dados com DataFrames, estruturas de busca e priorização, grafos e persistência relacional. A documentação contempla análise Big-O e normalização relacional.

### Sprint 3 — Dados e preparação

Organização das fontes, coleta automatizada, padronização, controles de qualidade e preparação para análises posteriores. O enriquecimento territorial deve respeitar a granularidade das fontes e não produzir inferências individuais indevidas.

### Sprint 4 — Pipeline de ML e MVP

Construção de modelos demonstrativos, avaliação com separação temporal e primeira integração com interface. O MVP histórico em Streamlit foi sucedido pela interface Dash.

### Sprint 5 — Responsabilidade, fairness e comunicação

| Frente | Responsável conforme documentação atual |
|---|---|
| IPTU Social | Kenneth |
| Portfólio e entrega | Karyne |
| Model Card | Arthur |
| Fairness | Rafael |
| RIA, LGPD e explicabilidade | Matheus |

### Sprint 6 — IA multiagente

Consolidação da orquestração, ferramentas especializadas, verificações determinísticas e recuperação de falhas. Foram realizados ensaios isolados e multiagente, com registro de evidências e limitações.

Documentação complementar: [`docs/`](docs/), [`docs/database_inventario.md`](docs/database_inventario.md), [`src/agents/README_agentes.md`](src/agents/README_agentes.md).

## 10. Instalação e execução

### Obter o projeto

```bash
git clone https://github.com/Kenn2003/agente-financas-publicas.git
cd agente-financas-publicas
```

Utilize a branch de integração indicada pela equipe para a apresentação. A disponibilidade dos recursos mais recentes depende da publicação e integração dos commits.

### Ambiente Conda

```bash
conda create -n finpalmas python=3.11 -y
conda activate finpalmas
python -m pip install -r requirements.txt
python -m pip check
```

### Configuração local

Windows (Anaconda Prompt):

```bat
copy .env.example .env
```

Linux/macOS:

```bash
cp .env.example .env
```

Preencha as credenciais localmente e confira se o exemplo acompanha a versão utilizada. Nunca publique o `.env`.

Configuração de referência da cadeia de fallback (sem segredos):

```dotenv
LLM_PROVIDER_ORDER=gemini,groq,openrouter,deepseek
LLM_DEEPSEEK_ENABLED=true
DEEPSEEK_BASE_URL=https://openrouter.ai/api/v1
SPECIALIST_EXTERNAL_FALLBACK_ENABLED=true
```

Os modelos, chaves e demais flags devem corresponder ao `src/llm/config.py` e aos serviços contratados. Provedores indisponíveis ou sem credenciais válidas não garantem recuperação.

### Preparar dados

Disponibilize os CSVs exigidos pelos módulos locais e execute, quando necessário:

```bash
python -m src.etl.etl_sefin
```

Para uma base específica:

```bash
python -m src.etl.etl_sefin --base receitas_recentes
```

### Assistente pela linha de comando

```bash
python -m src.main
```

### Interface Dash

Execute o ponto de entrada Dash da branch integrada. Para localizar o módulo quando o caminho variar entre branches:

```bash
git grep -n -E 'Dash\(|app\.run\(|app\.run_server\(' -- '*.py'
```

Execute o módulo identificado a partir da raiz do projeto e abra o endereço exibido pelo servidor. Confirme previamente as bases disponíveis e a configuração dos provedores.

### Consulta programática

```python
from src.agents.orchestrador import Orquestrador

assistente = Orquestrador()
resultado = assistente.executar(
    'Qual foi a arrecadação total de Palmas em 2025?'
)
print(resultado['resposta'])
print(resultado['status'])
print(resultado.get('evidencias', []))
```

## 11. Estrutura e tecnologias

```text
agente-financas-publicas/
├── app/                   # Interface histórica / módulos de aplicação
├── dash_app/              # Interface Dash na branch de integração
├── data/                  # Dados brutos, tratados e analíticos
├── database/              # SQL e modelagem relacional
├── docs/                  # Relatórios, requisitos e evidências
├── logs/                  # Registros de execução
├── models/                # Artefatos demonstrativos
├── notebooks/             # Análises e modelagem
├── src/
│   ├── agents/            # Orquestrador e especialistas
│   ├── llm/               # Configuração, provedores e fallback
│   ├── data/              # Carregamento e preparação
│   ├── database/          # Acesso relacional
│   ├── etl/               # Transformação e validação
│   ├── governance/        # Salvaguardas
│   ├── ml/                # Modelagem
│   ├── structures/        # Estruturas computacionais
│   └── main.py            # Assistente em terminal
├── tests/                 # Testes automatizados
├── .env.example
├── requirements.txt
└── README.md
```

Estrutura lógica; diretórios e entradas podem variar por branch. A interface histórica não deve ser confundida com o executável atual.

| Camada | Tecnologia |
|---|---|
| Linguagem e dados | Python, Pandas, NumPy |
| Interface | Dash, Plotly; componentes Bootstrap quando utilizados |
| Persistência | PostgreSQL, Supabase, Psycopg |
| ML | Scikit-learn 1.8.0, Joblib |
| Estruturas e gráficos | NetworkX, Matplotlib |
| IA | Google Gen AI SDK, OpenAI SDK compatível |
| Configuração e validação | python-dotenv, jsonschema, requests, httpx |
| Qualidade | Pytest, Ruff, Git |

## 12. Validação e evidências

Os resultados abaixo são observações de experimentos específicos, não uma estimativa estatística de confiabilidade em produção.

| Experimento | Resultado registrado |
|---|---|
| 70.7.1 | DeepSeek isolado: consulta real de receitas com ferramenta e evidência; 9/9 critérios selecionados |
| 70.7.2 | Continuidade após ferramenta: 12/12 critérios em simulação controlada de falha de provedor, com ferramenta local real |
| 70.7.3 | Receitas e despesas: 16/16 critérios operacionais e numéricos, 54,46 s; sem tabela comparativa única |
| 70.7.4 | Licitações e contratos: falha inicial de roteamento (`RespostaInvalida`) diagnosticada em 11,53 s |
| 70.7.4B | Revalidação após ajuste de esquema; consultar registro completo antes de certificar exatidão textual |

### Exemplo de recuperação observada — 70.7.3

```mermaid
flowchart LR
    A[Gemini: limite] --> B[Groq: roteamento OK]
    B --> C[Receitas]
    B --> D[Despesas]
    C --> E[Gemini e Groq: limite]
    D --> F[Gemini e Groq: limite]
    E --> G[OpenRouter: sucesso]
    F --> H[OpenRouter: sucesso]
    G --> I[Resposta com duas evidências]
    H --> I
```

O diagrama indica dependências lógicas, não paralelismo de execução. Foram obtidas duas evidências, duas ferramentas bem-sucedidas e zero falhas finais. A telemetria de tokens dos especialistas externos ainda não está completa.

Registros de auditoria: [`docs/evidencias/auditoria/`](docs/evidencias/auditoria/). Nomes de referência:

- `70_7_1_validacao_operacional_deepseek.txt`
- `70_7_2_continuidade_fallback_pos_ferramenta.txt`
- `70_7_3_validacao_multiagente_receitas_despesas.txt`
- `70_7_4_validacao_multiagente_licitacoes_contratos.txt`
- `70_7_4B_revalidacao_roteamento_multiagente.txt`

A disponibilidade desses registros no GitHub depende do commit de evidências; revise-os antes do compartilhamento.

### Verificações de código

```bash
python -m py_compile src/llm/config.py src/llm/fallback.py src/llm/providers/openai_compatible.py src/agents/orchestrador.py
ruff check src/llm/fallback.py src/llm/providers/openai_compatible.py src/agents/orchestrador.py --select E9,F,I
git diff --check
```

As verificações acima passaram na preparação da apresentação; isso não equivale à aprovação integral da suíte Pytest. Testes adicionais podem depender de bases e configurações específicas.

## 13. Equipe

Projeto desenvolvido colaborativamente no Bacharelado Interdisciplinar em Inteligência Artificial — UFT.

| Integrante | Principais frentes de contribuição |
|---|---|
| Arthur | Modelos serializados, experimentação e Model Card |
| Karyne | Banco relacional, interface, integração e portfólio |
| Kenneth | Especialistas, orquestração, fallback, auditoria e IPTU Social |
| Matheus | Coleta de dados, LGPD, explicabilidade e impactos |
| Rafael | Pipeline de ML, avaliação e fairness |

As frentes são complementares e não representam atribuição exclusiva de todas as entregas.

## 14. Limitações e próximos passos

- Dependência de atualização, cobertura e qualidade das bases públicas.
- Latência e limites de APIs externas; fallback não garante disponibilidade universal.
- Validação estrutural não assegura correção semântica do roteamento.
- Respostas compostas podem ser redundantes, mesmo quando os valores são corretos.
- Ausência de conciliação oficial e impossibilidade de inferir automaticamente irregularidade ou resultado fiscal.
- Necessidade de desfechos reais antes de qualquer validação preditiva administrativa.
- Evolução da integração Dash, testes de ponta a ponta, monitoramento e revisão da cobertura de telemetria.

---

**FinPalmas** — Engenharia de dados, inteligência artificial e responsabilidade pública.

[Repositório do projeto](https://github.com/Kenn2003/agente-financas-publicas) · [Documentação](docs/) · [Evidências](docs/evidencias/)
