# Roteiro da demonstração

Roteiro para apresentar a solução ao vivo em cerca de 15 minutos, seguindo o caminho do dado: do
módulo veicular ao dashboard. Os números citados vêm do relatório (`reports/antecipa_recife.pdf`) ou
de `reports/resultados/`; a origem de cada um está em [`reports/resultados.md`](../reports/resultados.md).

## Antes

### Quanto tempo leva

Medido numa máquina com Docker Desktop (8 CPUs, 7,7 GB de memória para o Docker), com as imagens já
construídas uma vez (camadas do `pip` em cache):

| Situação | Comando | Até o `make verify` passar |
|---|---|---|
| Stack já usada (volumes com dados, modelo registrado) | `make down && make up` | **56 s** (`make down` 9 s, `make up` 38 s, verify logo em seguida) |
| Clone limpo (volumes vazios: ingestão, treino e scoring do zero) | `make up` | **~40 min** (sem contar falhas de rede ou repouso do computador) |

Na subida limpa, os marcos foram:

| Etapa | Duração |
|---|---|
| `make up` (containers de pé, API respondendo sem modelo) | 0,8 min |
| `dag_ingestao_preparo` (download dos CSVs da CTTU, features, validação) | ~2 min |
| `dag_treino`: `carregar_features` a `treinar_baseline` | ~2 min |
| `dag_treino`: `comparar_modelos` | ~4 min |
| `dag_treino`: `otimizar` (Optuna) | ~8 min |
| `dag_treino`: `registrar_campeao` (retreino, teste de 2024 e importância por permutação dos dois alvos; o KNN de atropelamento é a parte lenta) | ~21 min |
| `dag_scoring` e `make verify` | ~1 min |

Sem cache de imagens, some o tempo de download e build das imagens (alguns minutos a mais, conforme
a rede). **Suba a stack pelo menos 1 hora antes** se ela não estiver de pé, e no máximo 5 minutos
antes se já foi usada.

**Não deixe o computador dormir durante o treino.** Na medição, o Mac entrou em repouso na bateria
no meio da `registrar_campeao`; o Airflow perdeu o heartbeat da tarefa e a marcou como falha. No
macOS, rode `caffeinate -i` num terminal à parte (a tela pode apagar; não feche a tampa) e, se
possível, deixe na tomada.

### Passo a passo até o `make verify` passar

1. `cp .env.example .env` (só na primeira vez) e troque as senhas. No macOS, `MLFLOW_PORT=5001`.
2. `make up` e espere. Acompanhe com `make ps` (todos `healthy` ou `Up`) e `make logs`.
3. `make verify` até aparecer `6 de 6 checagens passaram`. Enquanto o treino não termina, as
   checagens do Airflow, da API e da cobertura falham com a mensagem do que falta: é esperado.
4. Abra o dashboard e confira que a frase do topo e as 4 faixas têm números (sem "aquecendo").

### Abas do navegador, nesta ordem

1. Terminal com `mosquitto_sub` (passo 1 do roteiro), já digitado.
2. Terminal com `psql` (passo 2).
3. Airflow, http://localhost:8080 (login do `.env`), na lista de DAGs.
4. MLflow, http://localhost:5000 (ou 5001), no experimento `03_otimizacao_hiperparametros`.
5. API, http://localhost:8000/docs.
6. Dashboard, http://localhost:8501, na aba **Onde agir**.

### O que NÃO fazer

- **Não rode `make reset`** (nem `docker compose down -v`) no dia: apaga o banco e o MLflow, e a
  stack volta a precisar de 40 minutos para treinar de novo.
- Não dispare `make train` durante a apresentação: refaz ingestão, treino e scoring, e enquanto isso
  o dashboard mostra o modelo antigo.
- Não mude o `.env` com a stack de pé: o Postgres já foi criado com as senhas antigas, e o MLflow e o
  Airflow deixam de conectar.

## Roteiro

Cada passo tem o comando exato, o que mostrar e uma fala de 2 a 3 frases.

### 1. Embarcado → MQTT

```bash
docker compose exec mosquitto sh -c 'mosquitto_sub -u "$MQTT_USER" -P "$MQTT_PASSWORD" -t "viario/#" -v'
```

**Mostrar:** as mensagens de `viario/telemetria` chegando a cada 2 s (local, velocidade, frenagem
brusca) e os status retidos em `viario/status/<serviço>` e `viario/modelo/versao`.

**Fala:** "O módulo veicular do Projeto 6 é simulado: percorre uma rota de locais reais e publica,
a cada passagem, posição, velocidade e frenagem brusca no tópico `viario/telemetria`. O broker
exige usuário e senha e só escuta em 127.0.0.1; para o ESP32 físico, basta `MQTT_BIND=0.0.0.0`."

### 2. MQTT → PostgreSQL

```bash
docker compose exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT id, device_id, local_id, velocidade_kmh, frenagem_brusca, momento FROM telemetria ORDER BY id DESC LIMIT 5"'
```

Rode duas vezes, com alguns segundos de intervalo.

**Mostrar:** o `id` crescendo entre as duas consultas. Se sobrar tempo: `\dt` mostra `features`,
`scores`, `dim_local` e `indicadores_ano`.

**Fala:** "O serviço `ingestor` assina o tópico e grava cada mensagem no Postgres, com reconexão
automática. É o mesmo banco que guarda as features do modelo, os scores e os metadados do Airflow e
do MLflow."

### 3. Airflow

**Mostrar:** as três DAGs com a última execução verde; abrir o grafo da `dag_treino`
(`carregar_features` → `split_temporal` → `treinar_baseline` → `comparar_modelos` → `otimizar` →
`registrar_campeao`).

**Fala:** "Três DAGs encadeadas por assets: a ingestão baixa os CSVs da CTTU, monta o painel local ×
trimestre e só publica se a validação de dados (linhas, nulos, datas, vazamento) passar. A publicação
dispara o treino, e o novo campeão dispara o scoring, sem clique na interface."

### 4. MLflow

**Mostrar:** o experimento `03_otimizacao_hiperparametros` (um run por trial do Optuna) e, em
Models, `risco-viario` com o alias `@champion`.

**Fala:** "Cada run registra hiperparâmetros, métricas por fold e gráficos. O campeão de y_vitima é um
Random Forest com 200 árvores e profundidade 7: PR-AUC de 0,621 na validação cruzada temporal e de
0,695 no teste de 2024, contra 0,648 da heurística da CTTU. A inferência sempre carrega
`@champion`, então trocar o modelo em produção é mover o alias."

### 5. API

Em http://localhost:8000/docs, execute `GET /cobertura` com `alvo=y_vitima`. No terminal:

```bash
curl -s 'localhost:8000/cobertura?alvo=y_vitima' | python3 -c "import json,sys; d=json.load(sys.stdin); print([p for p in d['pontos'] if p['k'] in (50,100)])"
```

**Mostrar:** em k=50, recall 0,1168 e precisão 0,98; em k=100, 0,2273 e 0,9533. São os números de
`reports/resultados/campeao.csv`, recalculados ao vivo a partir do modelo carregado e do teste de 2024.

**Fala:** "A API em FastAPI valida entrada e saída com Pydantic e é a única porta do dashboard para os
dados. A rota de cobertura recalcula, com o modelo em produção, quantos acidentes com vítima uma
vistoria nos k primeiros locais teria alcançado em 2024: bate com o relatório até a 4ª casa."

### 6. Dashboard

1. **Faixa do topo:** "Para o próximo trimestre, N locais estão em risco alto." Os 4 números vêm da
   API e se atualizam sozinhos.
2. **Onde agir:** filtrar um bairro, clicar num local e mostrar a ficha (histórico e atributos).
   Clicar em **Calcular risco agora** (inferência ao vivo pelo `POST /score`) e em **Baixar lista de
   vistoria (CSV)**.
3. **Operação:** telemetria em tempo real, saúde dos serviços, última execução de cada DAG, modelo
   em uso e os indicadores do Projeto 6.
4. **Modelo e cobertura**, por último: o simulador.

**Fala (simulador):** "Esta é a pergunta da CTTU: se a equipe vistoriar só os 50 locais do topo, quanto
alcança? No teste de 2024, 49 dos 50 locais apontados tiveram acidente com vítima (precisão de 98%),
o que cobre 11,7% dos acidentes do trimestre. Parece pouco, mas o teto com 50 locais é 11,9%:
o modelo está praticamente no máximo possível. Arrastando até 100, a cobertura dobra para 22,7%."

Termine trocando o alvo para **y_atropelamento**: "No atropelamento, o campeão (KNN) fica abaixo
da heurística no teste (0,259 contra 0,280). Por isso o alvo principal mudou: o atropelamento é raro
demais por local e trimestre."

## Decisões técnicas para defender

| Decisão | Por quê | Número de apoio |
|---|---|---|
| **PR-AUC como métrica principal** | Classe positiva minoritária; a acurácia premia prever sempre 0 e o ROC-AUC é otimista em classes desbalanceadas. Recall@k e precisão@k traduzem para a vistoria. | Prevalência de 14,9% no treino e 25,1% no teste |
| **Painel local × trimestre** | A pergunta é "onde agir no próximo trimestre". Entram os locais com ≥ 3 acidentes até 2022Q4, contados só no treino para não escolher locais olhando o futuro. | 1.673 de 4.290 locais, 94% dos acidentes |
| **Validação temporal** | Treino 2021–2022, validação 2023, teste 2024Q1–Q3, e CV com 4 folds de janela crescente (2022Q1–Q4). O modelo nunca é avaliado num período anterior ao que viu. | Teste de 2024 usado só no fim |
| **Por que não Leave-One-Out** | Um ajuste por linha (mais de 13 mil no treino) e, como o k-fold embaralhado, treinaria com trimestres futuros. | 13.384 linhas de treino |
| **k-fold estratificado só como contraste** | Rodado uma vez, nunca escolhe modelo. Deu PR-AUC um pouco menor que a CV temporal, também na heurística: efeito da prevalência maior nos folds de 2022, não vazamento. | 15,6% contra 14,9% de prevalência (faixa de −0,017 a −0,025; só o MLP otimizado sai dela, com −0,048) |
| **Optuna com TPE** | Concentra os trials nas regiões promissoras; cada trial custa uma CV temporal de 4 folds. Semente 42. | RF 0,619 → 0,621; LR 0,597 → 0,604 |
| **Campeão Random Forest** | Único que supera a Regressão Logística nos 4 folds; finalistas RF e LR, desempate pela validação de 2023. | CV 0,621, validação 0,675, teste 0,695 (LR 0,682; heurística 0,648) |
| **Mudança de alvo** | Atropelamento tem 28 a 48 locais positivos por trimestre (~6 eventos por atributo); acidente com vítima tem 204 a 434. Atropelamento ficou como alvo secundário. | 2,3% das linhas |
| **Deploy via `@champion`** | A `dag_scoring` e a API carregam `models:/risco-viario@champion`; trocar o modelo é mover o alias, sem mexer em código. A API confere o alias a cada minuto. | `risco-viario@champion` v1 |

## Limitações (Seção 6 do relatório)

- **Chamados não são dados oficiais:** a base é de chamados da CTTU, não bate com o PSVR e não tem SAMU nem SDS.
- **Quebra de série em 2020:** os registros sem vítima quase somem; o corte em 2021Q1 e os atributos relativos reduzem o efeito.
- **Hora ausente em 2022:** o perfil horário fica incompleto nesse ano.
- **Local definido por texto:** uma avenida inteira num bairro vira um local, e grafias diferentes viram locais distintos.
- **Sem dados de exposição:** sem fluxo de veículos e pedestres, o modelo mede recorrência, não risco por viagem.
- **Locais sem histórico recente:** 315 dos 1.392 positivos da validação (23%) vêm de locais sem acidente nos 4 trimestres anteriores.
- **Módulo veicular simulado:** a rota pré-definida substitui o GPS.
- **Alvo diferente do Projeto 6:** acidente com vítima, não atropelamento, pelo volume de positivos.

## Plano B

Cada ação leva menos de 1 minuto.

| Sintoma | Ação |
|---|---|
| `baixar_csvs` falha com `RuntimeError: falha ao baixar <url> depois de 4 tentativas` (portal de dados abertos fora do ar; cada CSV já tem 3 novas tentativas, após 5, 15 e 45 s) | `make train` quando o portal voltar: a ingestão recomeça e só baixa os CSVs que faltam. |
| `registrar_campeao` falha com "task instance without a heartbeat" (computador dormiu) | `docker compose exec airflow-scheduler airflow dags trigger dag_treino` (a ingestão não precisa rodar de novo; ~35 min). |
| Dashboard mostra "aquecendo: a API não responde" | `docker compose start api` (ou `docker compose restart api`); a tela diz o comando para conferir. |
| MLflow ou `airflow-init` saem com `password authentication failed` | O `.env` mudou depois de o volume do Postgres ser criado: volte as senhas antigas do `.env`. (`make reset` resolve, mas obriga a treinar de novo.) |
| `mosquitto_sub` sem mensagens novas | `docker compose restart simulador ingestor`. |
| `make verify` falha só na telemetria | `docker compose logs --tail 20 ingestor`; em geral, `docker compose restart ingestor`. |
| Uma aba do dashboard travada ou com erro | Recarregue a página (F5); os dados ficam em cache na API. |
| Airflow ou MLflow não abrem no navegador | `make ps`; se estiver `unhealthy`, `docker compose restart <serviço>` e siga o roteiro pela API e pelo dashboard. |
| MLflow na porta 5000 abre o AirPlay (macOS) | Use `MLFLOW_PORT=5001` no `.env` e `docker compose up -d mlflow`. |
| Nada sobe a tempo | Mostre as capturas em [`docs/prints/`](prints/): as três abas (`01` a `03`, a Operação também no tema escuro), a tela de aquecendo (`04`) e o `make verify` com 6 de 6 (`05`). |

Nota: as mensagens retidas do MQTT (`viario/modelo/versao`, que alimenta o card "Última atualização
dos scores", e `viario/status/<serviço>`) ficam no volume `mosquitto_data` e sobrevivem a restart e
recriação do broker. Só depois de um `make reset` o card mostra "—" até a primeira `dag_scoring`, que
roda sozinha na subida limpa.
