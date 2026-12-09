# reports/

Material do relatório final da trilha de AM. Tudo aqui é versionado.

| Caminho | Conteúdo | Origem |
|---|---|---|
| `antecipa_recife.pdf` | relatório final entregue, no template da SBC | compilado de `relatorio/` |
| `relatorio/` | projeto LaTeX do relatório (`main.tex`, `sbc-template.sty`, `figuras/`); o `README.md` de lá explica como compilar | exportado do Overleaf |
| `resultados.md` | origem de cada número do relatório: arquivo em `resultados/` ou `experimentos/` e run no MLflow, mais as divergências entre o PDF e os arquivos que foram corrigidas no texto | escrito a partir dos CSVs desta pasta |
| `figuras/eda/` | figuras da análise exploratória (colunas por ano, prevalência, acidentes por local, horário, bairros) | `notebooks/01_eda_bootstrap.ipynb` e `02_preparacao_features.ipynb` |
| `figuras/<modelo>/` | figuras da investigação de cada modelo (`adaboost`, `arvore_decisao`, `knn`, `mlp`, `random_forest`) | `notebooks/modelo_<modelo>.ipynb` (`modelo_adaboost`, `modelo_arvore_decisao`, `modelo_knn`, `modelo_mlp`, `modelo_random_forest`) |
| `figuras/sistema/` | figura de arquitetura e prints do Airflow, MLflow, API e dashboard | `figuras/sistema/arquitetura.py` (arquitetura) e capturas de tela da solução no ar |
| `experimentos/` | tabelas dos notebooks de modelo: métricas por configuração (`marina_<modelo>.csv`) e trials do Optuna (`marina_<modelo>_trials_optuna.csv`), um par por modelo, incluindo `random_forest` | `notebooks/modelo_<modelo>.ipynb` |
| `resultados/` | números do treino oficial: `modelos.csv`, `campeao.csv` e gráficos do campeão de cada alvo | gerado por `src/modelagem/exportar.py` (`docker compose run --rm tooling python -m src.modelagem.exportar`) |
