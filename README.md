# Antecipa Recife

O nome vem da entrevista com a CTTU: o desafio apontado foi **antecipar o próximo sinistro**. A
solução prevê os locais de maior risco no trimestre seguinte para a prefeitura agir antes.

Solução de Aprendizado de Máquina (CESAR School, 2026.6) que prevê **quais locais do Recife têm
maior risco de acidente com vítima no próximo trimestre** e entrega esse ranking para a CTTU por
API e dashboard. A fonte é o dataset público de acidentes de trânsito da Prefeitura do Recife
(2015–2024). O desenho completo da solução está no [`ARCHITECTURE.md`](ARCHITECTURE.md), que é a
fonte da verdade da trilha de AM.

- **Site do projeto:** https://sites.google.com/cesar.school/seguranca-viaria-recife-g3?usp=sharing

## Integrantes

| Nome | GitHub |
|---|---|
| Guilherme Mourão Vieira Coelho | [guilhermemouraovc](https://github.com/guilhermemouraovc) |
| João Antonio Sampaio Ferreira | [Jooaosampaio](https://github.com/Jooaosampaio) |
| Lavínia Maranhão Faria Silva | [lavasilva](https://github.com/lavasilva) |
| Luiz Felipe Soriano | [lfelipesbs](https://github.com/lfelipesbs) |
| Maria Clara Neves | [claranevess](https://github.com/claranevess) |
| Marina Hoffmann Guimarães | [marinaghoffmann](https://github.com/marinaghoffmann) |
| Rodrigo de Barros Lima Tenório | [RodrigoBLT](https://github.com/RodrigoBLT) |
| Vinícius Bernardo da Silva | [Vinib80](https://github.com/Vinib80) |

## Estado atual

Tudo abaixo roda hoje e sobe com `make up` (ou `docker compose up --build -d`):

- **Ingestão e preparo** (`src/ingestao/`, `src/preparo/`): baixa os 10 CSVs anuais (2015–2024)
  do dataset `acidentes-de-transito-com-e-sem-vitimas` pela API CKAN do Portal de Dados Abertos
  do Recife, com proveniência em `data/manifest.jsonl` (SHA-256, data, origem); unifica o esquema
  dos 10 anos, limpa, identifica cada local por bairro + logradouro normalizados (`local_id`) e
  monta a tabela `features` (local × trimestre, com o alvo do trimestre seguinte) no Postgres e em
  Parquet. Um teste garante que nenhuma feature usa dado do futuro.
- **EDA** (`notebooks/01_eda_bootstrap.ipynb`, `02_preparacao_features.ipynb`), com as figuras em
  `reports/figuras/eda/`.
- **Modelagem com MLflow** (`src/modelagem/`): 6 modelos (Regressão Logística, KNN, Árvore de
  Decisão, Random Forest, AdaBoost e MLP) mais a heurística de recorrência, com validação temporal,
  Optuna e os três experimentos `01_baseline`, `02_comparacao_modelos` e
  `03_otimizacao_hiperparametros`. O campeão é o **Random Forest**, registrado como
  `risco-viario@champion`: **PR-AUC 0,695 no teste de 2024**, contra 0,682 da Regressão Logística
  e 0,648 da heurística. Os números do treino oficial estão em `reports/resultados/`, e a origem
  de cada número do relatório, em [`reports/resultados.md`](reports/resultados.md).
- **3 DAGs no Airflow 3** (`dags/`): `dag_ingestao_preparo`, `dag_treino` e `dag_scoring`.
- **Embarcado**: simulador do módulo veicular publicando em `viario/telemetria` (MQTT) e ingestor
  gravando a telemetria no Postgres (`embedded/`, `src/ingestao/telemetria.py`). O sketch do
  módulo ESP32, com o mesmo payload, está em `embedded/esp32/antecipa_modulo/` (opcional na
  demonstração).
- **API FastAPI** (`api/`), com OpenAPI em `/docs`, e **dashboard Streamlit** (`app/`), com 3 abas
  para o técnico da CTTU (veja [O dashboard](#o-dashboard)).
- **Empacotamento**: `Makefile` com os atalhos, `scripts/verify_e2e.py` (`make verify`) para
  conferir a solução ponta a ponta e CI no GitHub Actions (`.github/workflows/ci.yml`). O roteiro
  da apresentação final está em [`docs/DEMO.md`](docs/DEMO.md).

## Como executar

Pré-requisitos: Docker com Compose v2 (no Windows, Docker Desktop com WSL2) e **pelo menos 8 GB
de memória para o Docker** (no Docker Desktop: Settings > Resources). Com 4 GB, as tarefas de
preparo e treino são mortas por falta de memória. Não é preciso Python, venv nem nenhuma
biblioteca no host.

**1. Configure o `.env`** (uma vez):

```bash
cp .env.example .env              # PowerShell: Copy-Item .env.example .env
```

Troque `POSTGRES_PASSWORD`, `MQTT_PASSWORD`, `JUPYTER_TOKEN`, `AIRFLOW_ADMIN_PASSWORD` e
`AIRFLOW_JWT_SECRET`. A senha do Postgres entra na URI do MLflow, então evite `@ : / ? # %` nela.
No Linux, ponha em `AIRFLOW_UID` a saída de `id -u`, para os arquivos gravados em `data/` e
`notebooks/` ficarem com o seu usuário. No Windows e no macOS, deixe `50000`. No macOS, a porta
5000 costuma estar ocupada pelo AirPlay: troque `MLFLOW_PORT` para `5001`.

`MQTT_BIND` decide em que interface a porta do MQTT é publicada. O padrão, `127.0.0.1`, só aceita
conexões desta máquina, como todas as outras portas da solução. Para o ESP32 físico publicar pela
rede Wi-Fi, use `MQTT_BIND=0.0.0.0` (o broker continua exigindo `MQTT_USER` e `MQTT_PASSWORD`) e
rode `make up` de novo; detalhes em [`embedded/esp32/README.md`](embedded/esp32/README.md).

**2. Suba a solução:**

```bash
make up                           # monta as imagens e sobe todos os serviços em segundo plano
make ps                           # espere todos ficarem "healthy" (cerca de 1 min depois do build)
```

Na primeira vez, o `up` monta as imagens a partir do `requirements.txt`, o que leva alguns
minutos; as imagens Python compartilham a camada das dependências, então ela é instalada uma vez
só. Depois de mudar o `requirements.txt`, rode `docker compose build`. Mudanças em `src/`,
`dags/`, `api/`, `app/`, `tests/` e `notebooks/` não exigem rebuild, porque entram nos containers
por bind mount.

**3. Espere o pipeline.** As DAGs já nascem ativas e rodam sozinhas, nesta ordem, sem clique na
UI do Airflow (http://localhost:8080, login `AIRFLOW_ADMIN_USER` / `AIRFLOW_ADMIN_PASSWORD`):

1. `dag_ingestao_preparo` (cerca de 1 min) roda na subida, baixa os CSVs e publica a tabela
   `features`;
2. a publicação dispara a `dag_treino` (cerca de 35 min), que treina, compara, otimiza e registra o
   campeão no MLflow;
3. o registro do campeão dispara a `dag_scoring` (menos de 1 min), que grava os scores que a API e
   o dashboard mostram.

Na subida do zero, a `dag_scoring` também tem uma execução semanal agendada que roda antes de
existir modelo: ela falha de propósito, com a mensagem "Ainda não há modelo @champion no MLflow",
e o scoring de verdade vem logo depois do treino. Depois disso, a ingestão roda todo mês e o
scoring toda semana.

**4. Confira tudo de uma vez:**

```bash
make verify
```

O `scripts/verify_e2e.py` segue o caminho do dado e imprime PASS/FAIL por item: telemetria chegando
ao Postgres pelo MQTT, Airflow no ar e a última execução de cada DAG, MLflow com o `@champion` dos
dois alvos, API (`/health`, `GET /locais` e `POST /score` com um local real), `GET /cobertura` com
o mesmo Recall@50 de `reports/resultados/` e dashboard respondendo. Termina com "N de N checagens
passaram" e sai com código 1 se algo falhar. É o único comando que roda no host em Python (só
biblioteca padrão, Python 3.10 ou mais novo); os endereços vêm das portas do `.env` e podem ser
trocados por `API_URL`, `MLFLOW_URL`, `AIRFLOW_URL` e `DASHBOARD_URL`.

**5. Use:**

| O quê | Endereço | Acesso |
|---|---|---|
| Dashboard | http://localhost:8501 | livre |
| API (documentação OpenAPI) | http://localhost:8000/docs | livre |
| Airflow | http://localhost:8080 | `AIRFLOW_ADMIN_USER` / `AIRFLOW_ADMIN_PASSWORD` |
| MLflow | http://localhost:5000 (`MLFLOW_PORT`) | livre |
| JupyterLab (profile `dev`) | http://localhost:8888 | token `JUPYTER_TOKEN` |

**Atalhos do `Makefile`** (`make` sem alvo lista todos). No Windows sem `make`, use o comando da
segunda coluna no PowerShell:

| Alvo | Equivalente no Docker Compose | O que faz |
|---|---|---|
| `make up` | `docker compose up --build -d` | monta as imagens e sobe a solução |
| `make down` | `docker compose down` | derruba os containers e mantém os volumes |
| `make logs` | `docker compose logs -f --tail 50` | acompanha os logs |
| `make ps` | `docker compose ps` | estado e saúde de cada serviço |
| `make test` | `docker compose run --rm tooling pytest` | roda os testes |
| `make verify` | `python scripts/verify_e2e.py` | checagem ponta a ponta (passo 4) |
| `make train` | `docker compose exec airflow-scheduler airflow dags trigger dag_ingestao_preparo` | dispara ingestão → treino (cerca de 35 min) → scoring |
| `make check` | `docker compose config -q` | valida o `docker-compose.yml` com o `.env` |
| `make reset` | `docker compose down -v` | **apaga os volumes** (banco, MLflow, logs do Airflow): o próximo `up` refaz a ingestão e o treino |

**Outros comandos:**

```bash
docker compose --profile dev up jupyter                        # notebooks em http://localhost:8888
docker compose run --rm tooling python -m src.ingestao.fetch_datasets   # etapas do pipeline à mão, sem o Airflow:
docker compose run --rm tooling python -m src.preparo.clean_sinistros   #   baixa, limpa,
docker compose run --rm tooling python -m src.preparo.local_id          #   local_id e dim_local (staging),
docker compose run --rm tooling python -m src.preparo.features          #   tabela features (staging),
docker compose run --rm tooling python -m src.preparo.publicar          #   publica o staging,
docker compose run --rm tooling python -m src.modelagem.treino          #   treina e registra o campeão
docker compose run --rm tooling python -m src.modelagem.exportar        # exporta os números do treino para reports/resultados/
```

O banco `mlflow` e o banco `airflow` são criados só quando o volume `pgdata` nasce. Se você já
tinha subido o Postgres antes desta versão, rode `make reset` uma vez.

O `fetch_datasets` aceita `--force` para baixar de novo mesmo o que não mudou.

### O dashboard

Feito para o técnico da CTTU que decide onde agir no próximo trimestre: em vez de métricas soltas,
mostra a consequência ("quantos locais com acidente a vistoria cobre"). Ele consome só a API e o
MQTT, nunca o Postgres direto. No topo, acima das abas, uma frase-resumo e uma faixa com locais
monitorados, locais em risco alto, a cobertura dos 50 primeiros no teste de 2024 e a última
atualização dos scores, tudo vindo da API e atualizado a cada 10 s. Três abas:

1. **Onde agir**: ranking com filtro de alvo (acidente com vítima ou atropelamento) e de bairro,
   score como barra e marca de risco alto (o limiar escolhido na validação). Clicando numa linha,
   a ficha do local mostra o histórico trimestral, os principais atributos, o nº de acidentes na
   série e, se o módulo passou por ali nesta sessão, a velocidade média e as frenagens bruscas. O
   botão **Calcular risco agora** chama o `POST /score` e mostra os dois scores, a versão do modelo
   e o horário; **Baixar lista de vistoria (CSV)** exporta os k primeiros, com o k do simulador.
2. **Modelo e cobertura**: o **simulador de cobertura**. O controle "Quantos locais a CTTU consegue
   vistoriar?" (10 a 200, padrão 50) lê o `GET /cobertura` e mostra, no teste de 2024, quantos
   locais com acidente a vistoria cobriria, o recall@k, a precisão@k e o teto (o máximo possível com
   k vistorias), mais a curva recall@k × k. Com k = 50 em acidente com vítima: 49 dos cerca de 420
   locais com acidente por trimestre, recall@50 de 11,7%, precisão@50 de 98% e teto de 11,9%, os
   mesmos números do relatório. Abaixo, as métricas do campeão e os gráficos do MLflow.
3. **Operação**: saúde da API, do banco, do MLflow e do modelo, status MQTT de cada serviço, última
   execução de cada DAG, modelo em uso, telemetria ao vivo e os indicadores do Projeto 6. Os estados
   e a telemetria se atualizam sozinhos a cada 5 s.

Quando falta algo (API fora, modelo ainda treinando, ranking não gerado, telemetria parada), a tela
de "aquecendo" diz o que falta, qual etapa do pipeline cria e o comando para conferir. O tema claro
e escuro, a fonte e as cores estão em `.streamlit/config.toml` (com a validação de contraste e de
daltonismo no comentário do topo) e `app/style.css`.

### Serviços e portas

| Serviço | Imagem | Porta no host | Papel |
|---|---|---|---|
| `postgres` | `postgres:16` | `5433` (`POSTGRES_PORT`) | bancos `viario` (dados da solução), `mlflow` e `airflow`; volume nomeado `pgdata` |
| `mosquitto` | `eclipse-mosquitto:2` | `1883` (`MQTT_PORT`) | broker MQTT; login com `MQTT_USER`/`MQTT_PASSWORD`, sem acesso anônimo; mensagens retidas no volume nomeado `mosquitto_data` |
| `mlflow` | `docker/mlflow/Dockerfile` | `5000` (`MLFLOW_PORT`) | tracking server e Model Registry; artefatos no volume nomeado `mlflow_artifacts` |
| `airflow-init` | `docker/airflow/Dockerfile` | nenhuma | migra o banco do Airflow e termina |
| `airflow-api-server` | `docker/airflow/Dockerfile` | `8080` (`AIRFLOW_PORT`) | UI e API do Airflow 3.4.0 |
| `airflow-scheduler` | `docker/airflow/Dockerfile` | nenhuma | agenda e executa as tarefas (`LocalExecutor`) |
| `airflow-dag-processor` | `docker/airflow/Dockerfile` | nenhuma | lê os arquivos de `dags/` |
| `api` | `docker/api/Dockerfile` | `8000` (`API_PORT`) | FastAPI; documentação em `/docs` |
| `dashboard` | `docker/dashboard/Dockerfile` | `8501` (`DASHBOARD_PORT`) | Streamlit |
| `ingestor` | `docker/ingestor/Dockerfile` | nenhuma | assina `viario/telemetria` e grava no Postgres |
| `simulador` | `docker/simulador/Dockerfile` | nenhuma | módulo veicular simulado; publica em `viario/telemetria` |
| `jupyter` | `docker/jupyter/Dockerfile` | `8888` (`JUPYTER_PORT`) | JupyterLab para `notebooks/` (profile `dev`, não sobe no `up`) |
| `tooling` | `docker/python/Dockerfile` | nenhuma | pipeline à mão e testes via `docker compose run --rm` (profile `tooling`, não sobe no `up`) |

Todas as portas são publicadas só em `127.0.0.1`: os serviços não têm autenticação forte e não
devem ficar expostos na rede (na faculdade, por exemplo). A exceção é o MQTT, cuja interface vem de
`MQTT_BIND` no `.env`: `127.0.0.1` por padrão e `0.0.0.0` para aceitar o ESP32 físico pela rede
Wi-Fi (o broker continua exigindo usuário e senha; veja `embedded/esp32/README.md`). Os logs de
todos os serviços têm rotação (3 arquivos de 10 MB por container).

Dentro da rede do compose, os serviços se acham pelo nome: `postgres:5432`, `mosquitto:1883`,
`http://mlflow:5000`, `http://api:8000`, `http://airflow-api-server:8080`.

### O que cada etapa gera

| Caminho | Conteúdo | Versionado |
|---|---|---|
| `data/raw/cttu/acidentes-de-transito-com-e-sem-vitimas/*.csv` | os 10 CSVs anuais, como vieram do portal | não |
| `data/manifest.jsonl` | proveniência de cada download | sim |
| `data/processed/sinistros/sinistros_2015_2024.parquet` | uma linha por chamado de sinistro, esquema unificado | não |
| `data/processed/sinistros/colunas_por_ano.json` | colunas encontradas em cada CSV anual | não |
| `data/processed/sinistros/README.md` | ressalvas da fonte, contagens por ano e duplicados removidos | não |
| `data/processed/acidentes_local.parquet` | acidentes que contam (sem `CANCELADA`/`DUPLICIDADE`), com `local_id` e `trimestre` | não |
| `data/processed/dim_local.parquet` e tabela `dim_local` | um local por linha: `local_id`, bairro e logradouro legíveis | não |
| `data/processed/local_id_resumo.json` | exclusões, nº de locais e distribuição de acidentes por local | não |
| `data/processed/features.parquet` e tabela `features` | local × trimestre (locais com ≥ 3 acidentes), features e alvo `y` | não |
| `data/processed/modelagem/` | snapshot das features e estado de cada etapa do treino | não |
| `data/processed/scores.parquet` e tabela `scores` | score de cada local para o trimestre seguinte | não |
| `reports/resultados/` | métricas do treino oficial e gráficos do campeão | sim |

### Ressalvas da fonte que já estão tratadas

- A coluna `timestamp` do dicionário do portal não existe nos CSVs; o nome real é `data`
  (`DATA` em 2018–2019).
- `hora` está vazia em todo o CSV de 2022 e não é recuperável de outra coluna.
- `acidente_verificado` só existe de 2018 em diante. Não é usada como filtro: vira categórica
  com `DESCONHECIDO`.
- `endereco_cruzamento`, `numero_cruzamento` e `referencia_cruzamento` só existem de 2016 a 2019.
- As flags `DUPLICIDADE` e `CANCELADA` continuam na coluna `situacao`.

A lista completa sai no README gerado em `data/processed/sinistros/`.

## Estrutura do repositório

```
.
├── ARCHITECTURE.md          # desenho da solução de AM (fonte da verdade)
├── docker-compose.yml       # postgres, mosquitto, mlflow, airflow, api, dashboard, ingestor, simulador, jupyter e tooling
├── Makefile                 # atalhos: up, down, logs, reset, ps, test, verify, train, check
├── .env.example             # variáveis do compose (copie para .env)
├── .streamlit/config.toml   # tema do dashboard (claro e escuro, fonte, paleta validada)
├── .github/workflows/ci.yml # CI: compose config e pytest em push na master e em PR
├── requirements.txt         # dependências Python com versões travadas (ARCHITECTURE.md, seção 14)
├── docker/                  # um Dockerfile por serviço, mosquitto.conf e init do Postgres
├── notebooks/               # 01_eda_bootstrap, 02_preparacao_features e modelo_* (investigação de cada modelo)
├── src/
│   ├── ingestao/            # ckan_client, manifest, fetch_datasets, telemetria (ingestor MQTT)
│   ├── preparo/             # clean_sinistros, local_id, features
│   ├── modelagem/           # pipeline, validacao, metricas, treino (MLflow), scoring
│   └── comum/               # conexão com o Postgres e cliente MQTT
├── dags/                    # dag_ingestao_preparo, dag_treino, dag_scoring
├── api/                     # FastAPI
├── app/                     # dashboard Streamlit (dashboard.py e style.css)
├── scripts/                 # verify_e2e.py: checagem ponta a ponta (make verify)
├── docs/                    # DEMO.md (roteiro da apresentação) e prints/
├── embedded/
│   ├── simulador/           # módulo veicular simulado (publica em viario/telemetria)
│   └── esp32/               # sketch Arduino do módulo ESP32 (antecipa_modulo/) e README com payload e ligações
├── tests/                   # pytest
├── reports/                 # antecipa_recife.pdf, relatorio/ (LaTeX), resultados.md, figuras/, experimentos/ e resultados/
├── data/                    # raw/ e processed/ fora do git; manifest.jsonl versionado
├── legado/mvp-geocodificado/ # MVP anterior (Nominatim + PostGIS), fora da solução atual
└── legado/projeto6/         # docs/ e pesquisa-qualitativa/ do Projeto 6
```

## Legado e histórico

O MVP anterior, baseado em geocodificação (Nominatim + PostGIS e contrato de trechos lat/lon),
foi movido sem apagar para `legado/mvp-geocodificado/`. O README de lá explica o porquê.

O material do Projeto 6 que dividia este repositório (`docs/`, `pesquisa-qualitativa/`) foi
movido sem alteração para `legado/projeto6/`. As configurações de agentes de IA (as antigas de
`.github/`, `.agents`, `.codex`, `.cursor`, `.goose`, `.grok`, `.kimi-code`, `.omp`) foram removidas
e seguem só no histórico do git; hoje o `.github/` só tem o CI. `CLAUDE.md` e `.claude/`
são configuração local de quem usa o Claude Code e estão no `.gitignore`.

## Origem dos dados

Portal de Dados Abertos do Recife (CKAN), dataset
[`acidentes-de-transito-com-e-sem-vitimas`](https://dados.recife.pe.gov.br/dataset/acidentes-de-transito-com-e-sem-vitimas),
licença ODbL. São **chamados** registrados pela CTTU, que podem divergir dos números dos
relatórios anuais oficiais. 2015 só tem dados a partir de junho.
