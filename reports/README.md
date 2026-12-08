# reports/

Material do relatório final da trilha de AM. Tudo aqui é versionado.

| Caminho | Conteúdo | Origem |
|---|---|---|
| `relatorio_antecipa_recife.pdf` | relatório final, no template da SBC | escrito à parte, a partir das figuras e resultados abaixo |
| `figuras/eda/` | figuras da análise exploratória (colunas por ano, prevalência, acidentes por local, horário, bairros) | `notebooks/01_eda_bootstrap.ipynb` e `02_preparacao_features.ipynb` |
| `figuras/<modelo>/` | figuras da investigação de cada modelo (`adaboost`, `arvore_decisao`, `knn`, `mlp`) | `notebooks/modelo_<modelo>.ipynb` |
| `figuras/sistema/` | figura de arquitetura e prints do Airflow, MLflow, API e dashboard | `figuras/sistema/arquitetura.py` (arquitetura) e capturas de tela da solução no ar |
| `experimentos/` | tabelas dos notebooks de modelo: métricas por configuração e trials do Optuna | `notebooks/modelo_<modelo>.ipynb` |
| `resultados/` | números do treino oficial: `modelos.csv`, `campeao.csv` e gráficos do campeão de cada alvo | gerado por `src/modelagem/exportar.py` (`docker compose run --rm tooling python -m src.modelagem.exportar`) |
