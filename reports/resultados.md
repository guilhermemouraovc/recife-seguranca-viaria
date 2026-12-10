# De onde vem cada número do relatório

Origem dos números principais de [`antecipa_recife.pdf`](antecipa_recife.pdf), lidos dos arquivos
versionados (não do PDF). O relatório arredonda para 3 casas; a coluna "Arquivo" traz o valor como
está gravado (4 casas em `resultados/`, precisão cheia em `experimentos/`).

**Duas fontes:**

- **Treino oficial** (`resultados/`): o que a `dag_treino` (ou `python -m src.modelagem.treino`) gravou
  no MLflow e o `src/modelagem/exportar.py` exportou. `modelos.csv` tem uma linha por run dos
  experimentos `01_baseline`, `02_comparacao_modelos` e do melhor trial do Optuna em
  `03_otimizacao_hiperparametros`; `campeao.csv` tem o teste de 2024 do run do campeão de cada alvo,
  ao lado da Regressão Logística (`baseline_test_*`) e da heurística (`heuristica_test_*`).
- **Investigações por modelo** (`experimentos/marina_<modelo>.csv`): os notebooks
  `notebooks/modelo_<modelo>.ipynb`, com 40 trials do Optuna. A linha `<modelo>_padrao` foi registrada
  no experimento `02_comparacao_modelos` e a `<modelo>_otimizado` no `03_otimizacao_hiperparametros`,
  com o `run_id_mlflow` gravado no CSV. As linhas da heurística e da Regressão Logística repetem os
  pisos do treino oficial.

Os `run_id` são os do MLflow do grupo, onde o treino oficial rodou. Num MLflow novo, a `dag_treino`
cria runs com outros ids e os mesmos nomes e números: o retreino é determinístico (semente 42), e a
`GET /cobertura` reproduz o Recall@50 e o Recall@100 de `campeao.csv` até a 4ª casa (veja
`make verify`).

Abreviações: CV = validação cruzada temporal (média de 4 folds, `cv_temporal_pr_auc_mean`); val. =
validação de 2023 (`val_*`); teste = 2024Q1–Q3 (`test_*`); LR = Regressão Logística; RF = Random
Forest.

## Resumo e conclusão

| Número no relatório | Arquivo | Valor no arquivo | Run no MLflow |
|---|---|---|---|
| RF: CV 0,621 | `resultados/modelos.csv`, y_vitima, `random_forest_optuna` | 0.6212 | `03_otimizacao_hiperparametros`, run `9821fdf4…` |
| LR: CV 0,597 | `resultados/modelos.csv`, y_vitima, `regressao_logistica` | 0.5972 | `01_baseline`, run `39addd28…` |
| RF: PR-AUC 0,695 no teste de 2024 | `resultados/campeao.csv`, y_vitima, `test_pr_auc` | 0.6954 | run `campeao_random_forest` (`9cdbb5f1…`), `risco-viario@champion` v1 |
| LR: PR-AUC 0,682 no teste | `resultados/campeao.csv`, y_vitima, `baseline_test_pr_auc` | 0.682 | mesmo run do campeão (métrica `baseline_test_pr_auc`) |
| Heurística: PR-AUC 0,648 no teste | `resultados/campeao.csv`, y_vitima, `heuristica_test_pr_auc` | 0.6478 | mesmo run do campeão (métrica `heuristica_test_pr_auc`) |
| +0,048 sobre a heurística | `resultados/campeao.csv`, `ganho_test_pr_auc_sobre_heuristica` | 0.0476 | idem |
| +0,013 sobre a LR | `resultados/campeao.csv`, `ganho_test_pr_auc_sobre_baseline` | 0.0134 | idem |

## Teste de 2024 (Seção 4.2)

| Número no relatório | Arquivo (`resultados/campeao.csv`) | Valor no arquivo |
|---|---|---|
| y_vitima: prevalência 25,1% | `test_prevalencia` | 0.2508 |
| y_vitima: ROC-AUC 0,822 (LR 0,807; +0,015) | `test_roc_auc`, `baseline_test_roc_auc` | 0.8217, 0.8069 |
| y_vitima: Recall@50 0,117 (= heurística) | `test_recall_at_50`, `heuristica_test_recall_at_50` | 0.1168, 0.1168 |
| y_vitima: Recall@100 | `test_recall_at_100` (LR `baseline_test_recall_at_100`; heurística `heuristica_test_recall_at_100`) | 0.2273 (0.2256; 0.2265) |
| y_vitima: precisão@50 0,980 (LR 0,987; heurística 0,980) | `test_precisao_at_50`, `baseline_test_precisao_at_50`, `heuristica_test_precisao_at_50` | 0.98, 0.9867, 0.98 |
| y_vitima: precisão@100 | `test_precisao_at_100` | 0.9533 |
| y_atropelamento: KNN no teste 0,259 | `test_pr_auc` (linha y_atropelamento) | 0.2594 |
| y_atropelamento: heurística 0,280; LR 0,306 | `heuristica_test_pr_auc`, `baseline_test_pr_auc` | 0.2797, 0.3057 |
| y_atropelamento: Recall@50 e @100 | `test_recall_at_50`, `test_recall_at_100` | 0.3546, 0.5612 |
| y_atropelamento: precisão@50 e @100 | `test_precisao_at_50`, `test_precisao_at_100` | 0.2667, 0.21 |

Run do campeão de y_atropelamento: `campeao_knn` (`f3034154…`), `risco-viario-atropelamento@champion` v1.
Matriz de confusão, curvas PR e ROC e importância por permutação do teste (Figura 2):
`resultados/campeao_y_vitima/`.

## Finalistas e otimização (Seções 3.3 e 4.2)

Todos de `resultados/modelos.csv` (CV = `cv_temporal_pr_auc_mean`; val. = `val_pr_auc`).

| Número no relatório | Linha | Valor no arquivo | Run no MLflow |
|---|---|---|---|
| y_vitima: Optuna leva o RF de 0,619 para 0,621 | `random_forest` → `random_forest_optuna` | 0.6193 → 0.6212 | `02_comparacao_modelos` `2e5b98eb…` → `03_…` `9821fdf4…` |
| y_vitima: e a LR de 0,597 para 0,604 | `regressao_logistica` → `regressao_logistica_optuna` | 0.5972 → 0.6037 | `01_baseline` `39addd28…` → `03_…` `ba85ce73…` |
| y_atropelamento: RF de 0,322 para 0,338 | `random_forest` → `random_forest_optuna` | 0.3224 → 0.3379 | `02_…` `3ca62d05…` → `03_…` `39a9de1c…` |
| y_atropelamento: KNN de 0,313 para 0,324 | `knn` → `knn_optuna` | 0.3134 → 0.3238 | `02_…` `54d2519d…` → `03_…` `e27f024c…` |
| RF otimizado (campeão): n_estimators=200, max_depth=7, min_samples_leaf=14, max_features=0,5 | `random_forest_optuna`, `melhores_params` | igual | `03_…` `9821fdf4…` |
| Comparação padrão: RF 0,619; LR 0,597; KNN 0,597; MLP 0,596 | `cv_temporal_pr_auc_mean` | 0.6193, 0.5972, 0.5969, 0.5961 | `01_baseline` e `02_comparacao_modelos` |
| LR 0,0003 à frente do KNN | idem | 0.5972 − 0.5969 | idem |
| RF padrão sobre a LR: +0,022 (CV) e +0,016 (val.) | `cv_temporal_pr_auc_mean`, `val_pr_auc` | 0.0221, 0.0163 | idem |
| RF otimizado sobre o padrão: +0,002 (CV) e +0,001 (val.) | idem | 0.0019, 0.0007 | idem |
| y_atropelamento: KNN 0,317 contra RF 0,305 na validação | `knn_optuna`, `random_forest_optuna`, `val_pr_auc` | 0.3167, 0.3046 | `03_…` |
| Teto do Recall@50 na validação: 0,147 | `experimentos/marina_mlp.csv`, `val_teto_recall_at_50` | 0.14676 | — |

## Tabela 6: melhor configuração de cada modelo

| Modelo | y_vitima CV | y_vitima val. | y_atrop. CV | y_atrop. val. | Arquivo e linha |
|---|---|---|---|---|---|
| Heurística | 0,560 | 0,614 | 0,318 | 0,290 | `resultados/modelos.csv`, `heuristica_recorrencia` (0.5603, 0.6138, 0.3178, 0.2901); run `b71ea55a…` / `e8eb3e8f…` em `01_baseline` |
| LR | 0,597 | 0,658 | 0,303 | 0,278 | `resultados/modelos.csv`, `regressao_logistica` (0.5972, 0.658, 0.3031, 0.2782); `01_baseline` |
| AdaBoost | 0,542 | 0,614 | 0,190 | 0,141 | `experimentos/marina_adaboost.csv`, `adaboost_otimizado` (0.5420, 0.6139, 0.1900, 0.1405); runs `7f2070ad…` / `0d87f376…` em `03_…` |
| KNN (k = 221) | 0,605 | 0,654 | 0,332 | 0,309 | `experimentos/marina_knn.csv`, `knn_otimizado` (0.6050, 0.6536, 0.3318, 0.3093); runs `8538cc78…` / `83f94878…` |
| MLP (128-64) | 0,613 | 0,651 | 0,230 | 0,262 | `experimentos/marina_mlp.csv`, `mlp_otimizado` (0.6133, 0.6509, 0.2305, 0.2617); runs `586746a8…` / `bc9b9241…`. O "0,609 em 5 sementes" não tem arquivo (veja abaixo) |
| Árvore (8, 125) | 0,586 | 0,645 | 0,204 | 0,187 | `experimentos/marina_arvore_decisao.csv`, `arvore_decisao_otimizada` (0.5864, 0.6453, 0.2043, 0.1870); runs `fac4fb64…` / `fdb65d7a…` |
| RF (campeão) | 0,621 | 0,675 | 0,338 | 0,305 | `resultados/modelos.csv`, `random_forest_optuna` dos dois alvos (0.6212, 0.675, 0.3379, 0.3046); runs `9821fdf4…` / `39a9de1c…` |

## Tabelas 19 a 23: investigações (Apêndices D e E)

Todas de `experimentos/`, colunas `cv_temporal_pr_auc_mean` ± `cv_temporal_pr_auc_std`,
`cv_estratificado_pr_auc_mean`, `val_pr_auc`, `val_recall_at_50`, `val_precisao_at_50`,
`val_precisao_at_100` e `val_roc_auc`. Conferidas célula a célula: todas batem com o arquivo no
arredondamento de 3 casas.

| Tabela | Arquivo | Linhas (`configuracao`) | Runs no MLflow |
|---|---|---|---|
| 19. Árvore em y_vitima, com o RF padrão de referência | `marina_arvore_decisao.csv` | `heuristica_recorrencia`, `regressao_logistica`, `arvore_decisao_padrao`, `arvore_decisao_otimizada`, `random_forest_padrao_referencia` (alvo y_vitima) | padrão `7807c16d…` (`02_…`); otimizada `fac4fb64…` (`03_…`) |
| 20. Efeito de `min_samples_leaf` (max_depth=8) | **sem arquivo** | a grade de 9 valores (treino, CV, diferença) só existe no notebook `modelo_arvore_decisao.ipynb` | — |
| 21. Árvore em y_atropelamento | `marina_arvore_decisao.csv` | as mesmas, alvo y_atropelamento | otimizada `fdb65d7a…` |
| 22. RF em y_vitima | `marina_random_forest.csv` | `heuristica_recorrencia`, `regressao_logistica`, `random_forest_padrao`, `random_forest_otimizado` (y_vitima); parâmetros do otimizado em `params`: 250, 9, 46, 0.5 | padrão `89a86aff…`; otimizado `d22d5232…` |
| 23. RF em y_atropelamento | `marina_random_forest.csv` | as mesmas, alvo y_atropelamento | otimizado `84f14d95…` |

## Números sem arquivo de origem em `reports/`

Não são divergências: os valores estão só nas saídas dos notebooks, não num CSV versionado.

- Tabela 20 (grade de `min_samples_leaf` da árvore) e a Tabela 14 (PR-AUC por k do KNN).
- Tabela 17 e o "0,609 em 5 sementes" da Tabela 6 (sensibilidade do MLP à semente), e as amplitudes
  entre sementes dos Apêndices D.5 e E.5.

## Divergências corrigidas

Duas passagens do PDF não batiam com os arquivos. O texto foi corrigido em
`relatorio/main.tex` e o PDF foi gerado de novo; os arquivos de `resultados/` e `experimentos/`
não mudaram.

1. **Seção 3.1, k-fold estratificado × validação temporal.**
   - **Antes:** o k-fold deu PR-AUC "de −0,019 a −0,025" abaixo da validação temporal.
   - **Nos arquivos:** em y_vitima, a diferença vai de −0,017 a −0,024 no treino oficial
     (`resultados/modelos.csv`: Árvore e MLP −0,0167, KNN −0,0238) e de −0,017 a −0,025 nas
     investigações (`experimentos/`: `arvore_decisao_padrao` −0,0166, `adaboost_otimizado` −0,0249).
     O `mlp_otimizado` fica fora da faixa, em −0,0475 (0,6133 contra 0,5659, a Tabela 16).
   - **Agora:** "de −0,017 a −0,025; só o MLP otimizado sai da faixa, com −0,048".
2. **Seção 3.2 e Apêndice B.3, Recall@50 na validação.**
   - **Antes:** "todos os modelos ficam entre 0,139 e 0,141, com precisão@50 de 0,965"
     (no B.3: "a precisão@50 é 0,965 em qualquer dos modelos").
   - **Nos arquivos:** a faixa vale para a heurística, a LR, o KNN e o MLP. O RF padrão tem 0,142 e
     precisão@50 de 0,970 (`resultados/modelos.csv` e `experimentos/marina_random_forest.csv`, a
     Tabela 22), a Árvore padrão tem 0,136 e 0,935 (a Tabela 19), e o AdaBoost padrão tem 0,091
     (`resultados/modelos.csv`).
   - **Agora:** "os modelos ficam entre 0,136 e 0,142, com precisão@50 de 0,935 a 0,970 (em média
     47 a 48 dos 50 locais apontados por trimestre tiveram acidente com vítima); a exceção é o
     AdaBoost padrão, com 0,091". No B.3: "de 93% a 97% do teto", com a mesma faixa de precisão e a
     mesma exceção.

A versão corrigida também encurta o resumo e o abstract, sem alterar os números que ficaram (sai o
PR-AUC da heurística na validação cruzada), e troca o posicionamento das tabelas de `[H]` para
`[!htbp]`.
